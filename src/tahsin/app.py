"""Standalone Tahsin text editor and sentence review window."""

from __future__ import annotations

import sys
from collections import deque
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path

from PyQt6.QtCore import (
    QIODevice,
    QLibraryInfo,
    QSaveFile,
    QSettings,
    Qt,
    QTimer,
    QTranslator,
)
from PyQt6.QtGui import QAction, QKeySequence, QTextCursor
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from .i18n import translate
from .languages import (
    DEFAULT_PROOFREADING_LANGUAGE,
    INTERFACE_LANGUAGES,
    normalize_language,
)
from .providers import (
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_URL,
    ChatClient,
    ChatRequest,
    ProviderConfig,
    correction_messages,
)
from .review import Patch, PreparedSentence, ReviewDocument, ReviewError


@dataclass(frozen=True)
class Preferences:
    backend: str = "ollama"
    ollama_url: str = DEFAULT_OLLAMA_URL
    ollama_model: str = DEFAULT_OLLAMA_MODEL
    openai_url: str = ""
    openai_model: str = ""
    use_previous: bool = True
    interface_language: str = "en"
    proofreading_language: str = DEFAULT_PROOFREADING_LANGUAGE
    protect_arabic: bool = True

    @classmethod
    def load(cls, settings: QSettings) -> Preferences:
        backend = settings.value("provider", "ollama", type=str)
        interface = settings.value("interface_language", "en", type=str)
        return cls(
            backend=backend if backend in {"ollama", "openai"} else "ollama",
            ollama_url=settings.value("ollama/url", DEFAULT_OLLAMA_URL, type=str),
            ollama_model=settings.value("ollama/model", DEFAULT_OLLAMA_MODEL, type=str),
            openai_url=settings.value("openai/url", "", type=str),
            openai_model=settings.value("openai/model", "", type=str),
            use_previous=settings.value("use_previous", True, type=bool),
            interface_language=interface if interface in INTERFACE_LANGUAGES else "en",
            proofreading_language=normalize_language(settings.value("proofreading_language", "", type=str)),
            protect_arabic=settings.value("protect_arabic", True, type=bool),
        )

    def save(self, settings: QSettings) -> None:
        settings.setValue("provider", self.backend)
        settings.setValue("ollama/url", self.ollama_url)
        settings.setValue("ollama/model", self.ollama_model)
        settings.setValue("openai/url", self.openai_url)
        settings.setValue("openai/model", self.openai_model)
        settings.setValue("use_previous", self.use_previous)
        settings.setValue("interface_language", self.interface_language)
        settings.setValue("proofreading_language", self.proofreading_language)
        settings.setValue("protect_arabic", self.protect_arabic)
        settings.sync()

    def provider(self, temperature: float = 0.0) -> ProviderConfig:
        if self.backend == "openai":
            return ProviderConfig("openai", self.openai_url, self.openai_model)
        return ProviderConfig("ollama", self.ollama_url, self.ollama_model, temperature)


def plain_label(text: str = "") -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


class PreferencesDialog(QDialog):
    def __init__(self, preferences: Preferences, parent: QWidget):
        super().__init__(parent)
        self.t = partial(translate, preferences.interface_language)
        self.setWindowTitle(self.t("Tahsin settings"))
        self.preferences = preferences

        self.interface_language = QComboBox()
        for code, name in INTERFACE_LANGUAGES.items():
            self.interface_language.addItem(name, code)
        self.interface_language.setCurrentIndex(
            self.interface_language.findData(preferences.interface_language)
        )
        self.proofreading_language = QLineEdit(preferences.proofreading_language)
        self.proofreading_language.setPlaceholderText(self.t("e.g. Spanish or Brazilian Portuguese"))
        self.protect_arabic = QCheckBox(self.t("Protect Arabic script"))
        self.protect_arabic.setChecked(preferences.protect_arabic)

        self.backend = QComboBox()
        self.backend.addItem("Ollama", "ollama")
        self.backend.addItem(self.t("OpenAI-compatible"), "openai")
        self.backend.setCurrentIndex(self.backend.findData(preferences.backend))

        self.ollama_url = QLineEdit(preferences.ollama_url)
        self.ollama_model = QLineEdit(preferences.ollama_model)
        self.openai_url = QLineEdit(preferences.openai_url)
        self.openai_url.setPlaceholderText("https://api.openai.com/v1")
        self.openai_model = QLineEdit(preferences.openai_model)

        self.previous = QCheckBox(self.t("Include the previous sentence as context"))
        self.previous.setChecked(preferences.use_previous)
        self.error = plain_label()
        self.error.hide()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(self.t("Cancel"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QFormLayout(self)
        layout.addRow(self.t("Interface language"), self.interface_language)
        layout.addRow(self.t("Proofreading language"), self.proofreading_language)
        layout.addRow(self.protect_arabic)
        layout.addRow(plain_label(self.t(
            "Uncheck to send Arabic script to the provider for proofreading."
        )))
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        layout.addRow(separator)
        layout.addRow(self.t("Provider"), self.backend)
        for field in (self.ollama_url, self.openai_url):
            layout.addRow(self.t("Base URL"), field)
        for field in (self.ollama_model, self.openai_model):
            layout.addRow(self.t("Model"), field)
        self.key_hint = plain_label()
        layout.addRow(self.key_hint)
        layout.addRow(self.previous)
        layout.addRow(self.error)
        layout.addRow(buttons)
        self.backend.currentIndexChanged.connect(self._show_provider)
        self._show_provider()
        self.resize(560, layout.totalHeightForWidth(560))

    def _show_provider(self) -> None:
        ollama = self.backend.currentData() == "ollama"
        for field in (self.ollama_url, self.ollama_model):
            self.layout().setRowVisible(field, ollama)
        for field in (self.openai_url, self.openai_model):
            self.layout().setRowVisible(field, not ollama)
        key = "TAHSIN_OLLAMA_API_KEY" if ollama else "TAHSIN_OPENAI_API_KEY"
        self.key_hint.setText(self.t("API key environment variable  {key}").format(key=key))

    def accept(self) -> None:
        language = self.proofreading_language.text().strip()
        if not language or len(language.splitlines()) != 1:
            self.error.setText(self.t("Enter a proofreading language on one line."))
            self.error.show()
            self.proofreading_language.setFocus()
            return
        preferences = Preferences(
            backend=self.backend.currentData(),
            ollama_url=self.ollama_url.text().strip(),
            ollama_model=self.ollama_model.text().strip(),
            openai_url=self.openai_url.text().strip(),
            openai_model=self.openai_model.text().strip(),
            use_previous=self.previous.isChecked(),
            interface_language=self.interface_language.currentData(),
            proofreading_language=language,
            protect_arabic=self.protect_arabic.isChecked(),
        )
        try:
            preferences.provider().validated_url()
            for backend, url in (
                ("ollama", preferences.ollama_url), ("openai", preferences.openai_url)
            ):
                if url and backend != preferences.backend:
                    ProviderConfig(backend, url, "model").validated_url()
        except ValueError as exc:
            self.error.setText(self.t(str(exc)))
            self.error.show()
            return
        self.preferences = preferences
        super().accept()


class ReviewCard(QFrame):
    def __init__(self, retry):
        super().__init__()
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.source = plain_label()
        self.source.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.state = plain_label()
        self.retry = QPushButton()
        self.retry.clicked.connect(retry)
        self.accept_all = QPushButton()
        self.actions = QVBoxLayout()
        self.actions.setContentsMargins(0, 0, 0, 0)

        controls = QHBoxLayout()
        controls.addWidget(self.state, 1)
        controls.addWidget(self.accept_all)
        controls.addWidget(self.retry)

        layout = QVBoxLayout(self)
        layout.addWidget(self.source)
        layout.addLayout(self.actions)
        layout.addLayout(controls)

    def clear_actions(self) -> None:
        while self.actions.count():
            item = self.actions.takeAt(0)
            item.widget().hide()
            item.widget().deleteLater()


@dataclass
class ReviewRow:
    card: ReviewCard
    state: str
    temperature: float = 0.0
    error: str = ""


def qt_position(text: str, position: int) -> int:
    """Convert a Python code-point offset to a QTextCursor position."""
    return len(text[:position].encode("utf-16-le", errors="surrogatepass")) // 2


def describe_change(patch: Patch, language: str = "en") -> str:
    visible_spaces = str.maketrans({" ": "␠", "\u00a0": "⍽", "\t": "⇥"})
    before = patch.original.translate(visible_spaces) if patch.original.isspace() else patch.original
    after = patch.replacement.translate(visible_spaces) if patch.replacement.isspace() else patch.replacement
    if patch.kind == "insert":
        return translate(language, "Insert “{after}”").format(after=after)
    if patch.kind == "delete":
        return translate(language, "Delete “{before}”").format(before=before)
    return translate(language, "Replace “{before}” with “{after}”").format(before=before, after=after)


class TahsinWindow(QMainWindow):
    def __init__(self, *, settings: QSettings | None = None, client: ChatClient | None = None):
        super().__init__()
        self.settings = settings if settings is not None else QSettings("Tahsin", "Tahsin")
        self.preferences = Preferences.load(self.settings)
        self.qt_translator = QTranslator(self)
        self._menu_labels: list[tuple[QAction, str]] = []
        self._summary = "Suggestions appear after you check the text."
        self.client = client if client is not None else ChatClient(self)
        self.path: Path | None = None
        self.review: ReviewDocument | None = None
        self.rows: dict[int, ReviewRow] = {}
        self.waiting: deque[int] = deque()
        self.active_index: int | None = None
        self.request: ChatRequest | None = None
        self.generation = 0
        self.applying = False
        self.streamed = 0

        self.resize(1120, 720)
        self.setMinimumSize(720, 440)
        self.editor = QPlainTextEdit()
        self.editor.textChanged.connect(self._editor_changed)
        self.editor.document().modificationChanged.connect(self._document_title)

        self.check_button = QPushButton()
        self.check_button.clicked.connect(self.check_text)
        self.cancel_button = QPushButton()
        self.cancel_button.clicked.connect(self.cancel_check)
        self.show_unchanged = QCheckBox()
        self.show_unchanged.toggled.connect(self._filter_rows)
        self.summary = plain_label()
        self.progress = QProgressBar()

        cards = QWidget()
        self.card_layout = QVBoxLayout(cards)
        self.card_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(cards)

        review_controls = QHBoxLayout()
        review_controls.addWidget(self.check_button)
        review_controls.addWidget(self.cancel_button)
        review_controls.addStretch()
        review_controls.addWidget(self.show_unchanged)
        review_panel = QWidget()
        review_layout = QVBoxLayout(review_panel)
        review_layout.addLayout(review_controls)
        review_layout.addWidget(self.summary)
        review_layout.addWidget(scroll, 1)
        review_layout.addWidget(self.progress)

        self.open_button = QPushButton()
        self.open_button.clicked.connect(self.open_text)
        self.save_button = QPushButton()
        self.save_button.clicked.connect(self.save_text)
        self.copy_button = QPushButton()
        self.copy_button.clicked.connect(self.copy_text)
        text_controls = QHBoxLayout()
        text_controls.addWidget(self.open_button)
        text_controls.addWidget(self.save_button)
        text_controls.addWidget(self.copy_button)
        text_controls.addStretch()
        text_panel = QWidget()
        text_layout = QVBoxLayout(text_panel)
        text_layout.addLayout(text_controls)
        text_layout.addWidget(self.editor, 1)

        split = QSplitter()
        split.addWidget(text_panel)
        split.addWidget(review_panel)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 1)
        split.setCollapsible(0, False)
        split.setCollapsible(1, False)
        self.setCentralWidget(split)

        file_menu = self.menuBar().addMenu("")
        self._menu_labels.append((file_menu.menuAction(), "File"))
        file_menu.addAction(self._action("New", self.new_text, QKeySequence.StandardKey.New))
        file_menu.addAction(self._action("Open…", self.open_text, QKeySequence.StandardKey.Open))
        file_menu.addAction(self._action("Save", self.save_text, QKeySequence.StandardKey.Save))
        file_menu.addAction(self._action("Save As…", self.save_as, QKeySequence.StandardKey.SaveAs))
        edit_menu = self.menuBar().addMenu("")
        self._menu_labels.append((edit_menu.menuAction(), "Edit"))
        edit_menu.addAction(self._action("Undo", self.editor.undo))
        edit_menu.addAction(self._action("Redo", self.editor.redo))
        edit_menu.addAction(self._action("Copy selection", self.editor.copy))
        edit_menu.addAction(self._action("Paste", self.editor.paste))
        edit_menu.addAction(self._action("Copy all text", self.copy_text))
        self.settings_action = self._action("Settings…", self.open_settings)
        self.menuBar().addAction(self.settings_action)

        self._apply_language()

    def _apply_language(self) -> None:
        """Relabel the existing window without replacing the editor or its undo stack."""
        language = self.preferences.interface_language
        self.t = partial(translate, language)
        QApplication.removeTranslator(self.qt_translator)
        if language != "en":
            directory = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
            if self.qt_translator.load(f"qtbase_{language}", directory):
                QApplication.installTranslator(self.qt_translator)

        for action, label in self._menu_labels:
            action.setText(self.t(label))
        self.open_button.setText(self.t("Open"))
        self.save_button.setText(self.t("Save"))
        self.copy_button.setText(self.t("Copy text"))
        self.editor.setPlaceholderText(self.t("Paste or open text to check."))
        self.editor.setAccessibleName(self.t("Text to review"))
        self.check_button.setText(self.t("Check text"))
        self.cancel_button.setText(self.t("Cancel check"))
        self.show_unchanged.setText(self.t("Show unchanged sentences"))
        self.progress.setAccessibleName(self.t("Sentence check progress"))
        self._set_summary(self._summary)
        for index in self.rows:
            self._render_row(index)
        self._document_title()
        self._update_progress()

    def _action(self, label, slot, shortcut=None) -> QAction:
        action = QAction(self)
        self._menu_labels.append((action, label))
        action.triggered.connect(slot)
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut))
        return action

    def document_text(self) -> str:
        # toPlainText() also translates nonbreaking spaces and reserved characters.
        return self.editor.document().toRawText().replace("\u2029", "\n")

    def copy_text(self) -> None:
        QApplication.clipboard().setText(self.document_text())
        self.statusBar().showMessage(self.t("Text copied"), 2500)

    def _document_title(self) -> None:
        name = self.path.name if self.path is not None else self.t("Untitled")
        self.setWindowTitle(f"{name}[*] — Tahsin")
        self.setWindowModified(self.editor.document().isModified())

    def _confirm_save(self) -> bool:
        if not self.editor.document().isModified():
            return True
        response = QMessageBox.question(
            self,
            self.t("Unsaved text"),
            self.t("Save changes to this text?"),
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if response == QMessageBox.StandardButton.Save:
            return self.save_text()
        return response == QMessageBox.StandardButton.Discard

    def _load_document(self, text: str, path: Path | None) -> None:
        self._discard_review()
        self.path = path
        self.editor.setPlainText(text)
        self.editor.document().setModified(False)
        self._document_title()

    def new_text(self) -> None:
        if self._confirm_save():
            self._load_document("", None)

    def open_text(self) -> None:
        if not self._confirm_save():
            return
        filename, _ = QFileDialog.getOpenFileName(
            self, self.t("Open text"), "", self.t("Text files (*.txt)") + ";;" + self.t("All files (*)")
        )
        if not filename:
            return
        path = Path(filename)
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            QMessageBox.warning(self, self.t("Could not open text"), self.t("Choose a UTF-8 encoded text file."))
        except OSError:
            QMessageBox.warning(self, self.t("Could not open text"), self.t("Check that the file is readable."))
        else:
            self._load_document(text, path)

    def save_text(self) -> bool:
        if self.path is None:
            return self.save_as()
        return self._write_text(self.path)

    def save_as(self) -> bool:
        path = str(self.path) if self.path is not None else "tahsin.txt"
        filename, _ = QFileDialog.getSaveFileName(self, self.t("Save text"), path, self.t("Text files (*.txt)"))
        return bool(filename) and self._write_text(Path(filename))

    def _write_text(self, path: Path) -> bool:
        data = self.document_text().encode("utf-8")
        file = QSaveFile(str(path))
        if not file.open(QIODevice.OpenModeFlag.WriteOnly):
            QMessageBox.warning(self, self.t("Could not save text"), self.t("Choose a writable location."))
            return False
        if file.write(data) != len(data):
            file.cancelWriting()
            QMessageBox.warning(self, self.t("Could not save text"), self.t("Check the available disk space."))
            return False
        if not file.commit():
            QMessageBox.warning(self, self.t("Could not save text"), self.t("Check that the file can be replaced."))
            return False
        self.path = path
        self.editor.document().setModified(False)
        self._document_title()
        self.statusBar().showMessage(self.t("Text saved"), 2500)
        return True

    def open_settings(self) -> None:
        dialog = PreferencesDialog(self.preferences, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.preferences != self.preferences:
            previous = self.preferences
            self.preferences = dialog.preferences
            self.preferences.save(self.settings)
            if replace(previous, interface_language=self.preferences.interface_language) != self.preferences:
                self._discard_review("Settings updated. Check the text to generate suggestions.")
            if previous.interface_language != self.preferences.interface_language:
                self.statusBar().clearMessage()
                self._apply_language()

    def _editor_changed(self) -> None:
        if self.applying:
            return
        if self.review is not None:
            self._discard_review("Text edited. Check it again to refresh suggestions.")
        else:
            self._update_progress()

    def _stop_requests(self) -> None:
        self.generation += 1
        self.waiting.clear()
        self.active_index = None
        request, self.request = self.request, None
        if request is not None:
            request.cancel()

    def _discard_review(self, message: str = "Suggestions appear after you check the text.") -> None:
        self._stop_requests()
        for row in self.rows.values():
            self.card_layout.removeWidget(row.card)
            row.card.hide()
            row.card.deleteLater()
        self.rows.clear()
        self.review = None
        self._set_summary(message)
        self._update_progress()

    def _set_summary(self, text: str = "") -> None:
        self._summary = text
        self.summary.setText(self.t(text))
        self.summary.setVisible(bool(text))

    def check_text(self) -> None:
        review = ReviewDocument(
            self.document_text(),
            language=self.preferences.proofreading_language,
            protect_arabic=self.preferences.protect_arabic,
        )
        self._discard_review()
        if not review.sentences:
            self._set_summary("Enter some text to check.")
            return
        if any(sentence.eligible for sentence in review.sentences):
            try:
                self.preferences.provider().validated_url()
            except ValueError as exc:
                self._set_summary(str(exc))
                return

        self.review = review
        for sentence in review.sentences:
            index = sentence.index
            card = ReviewCard(lambda checked=False, row=index: self.retry_sentence(row))
            card.accept_all.clicked.connect(
                lambda checked=False, row=index: self.accept_changes(row)
            )
            state = "waiting" if sentence.eligible else "skipped"
            self.rows[index] = ReviewRow(card, state)
            self.card_layout.addWidget(card)
            self._render_row(index)
            if sentence.eligible:
                self.waiting.append(index)

        if self.waiting:
            self._set_summary()
        elif any(char.isalpha() for char in review.text):
            self._set_summary("To check Arabic script, uncheck “Protect Arabic script” in Settings.")
        else:
            self._set_summary("No letters to check.")
        self._update_progress()
        self._start_next()

    def cancel_check(self) -> None:
        interrupted = list(self.waiting)
        if self.active_index is not None:
            interrupted.append(self.active_index)
        self._stop_requests()
        for index in interrupted:
            self.rows[index].state = "canceled"
            self._render_row(index)
        self._set_summary("Check canceled.")
        self._update_progress()

    def retry_sentence(self, index: int) -> None:
        row = self.rows.get(index)
        if row is None or row.state in {"waiting", "checking", "skipped"}:
            return
        row.temperature = min(1.0, round(row.temperature + 0.2, 1))
        row.state = "waiting"
        row.error = ""
        self.review.sentences[index].patches = ()
        self.waiting.append(index)
        self._render_row(index)
        self._set_summary()
        self._update_progress()
        self._start_next()

    def _start_next(self) -> None:
        if self.active_index is not None or not self.waiting:
            return

        index = self.waiting.popleft()
        prepared = self.review.prepare(index)
        row = self.rows[index]
        self.active_index = index
        self.streamed = 0
        row.state = "checking"
        self._render_row(index)
        self._update_progress()

        generation = self.generation

        def chunk(content: str) -> None:
            if generation == self.generation and self.active_index == index:
                self.streamed += len(content)
                percent = min(99, self.streamed * 100 // len(prepared.text))
                row.card.state.setText(self.t("Checking… {percent}%").format(percent=percent))

        def success(result: str) -> None:
            if generation == self.generation and self.active_index == index:
                self._complete(index, prepared, result)

        def failure(message: str) -> None:
            if generation == self.generation and self.active_index == index:
                self._complete(index, prepared, error=message)

        self.request = self.client.request(
            self.preferences.provider(row.temperature),
            correction_messages(
                prepared.text,
                prepared.previous if self.preferences.use_previous else None,
                language=self.preferences.proofreading_language,
                protect_arabic=self.preferences.protect_arabic,
            ),
            chunk,
            success,
            failure,
        )

    def _complete(
        self, index: int, prepared: PreparedSentence, result: str = "", *, error: str = ""
    ) -> None:
        self.request = None
        self.active_index = None
        row = self.rows[index]
        if not error:
            try:
                patches = self.review.set_suggestions(index, prepared, result)
            except ReviewError as exc:
                error = str(exc)
            else:
                row.state = "ready" if patches else "unchanged"
        if error:
            row.state = "failed"
            row.error = error
        self._render_row(index)
        self._update_progress()
        if self.waiting:
            QTimer.singleShot(0, self._start_next)
        elif all(row.state in {"unchanged", "skipped"} for row in self.rows.values()):
            self._set_summary("No changes suggested.")

    def _render_row(self, index: int) -> None:
        row = self.rows[index]
        card = row.card
        sentence = self.review.sentences[index]
        statuses = {
            "waiting": "Waiting",
            "checking": "Checking…",
            "ready": "Review suggested changes",
            "unchanged": "No changes suggested",
            "skipped": "No letters to check",
            "canceled": "Canceled",
            "accepted": "Changes accepted",
        }
        if row.state == "skipped" and any(char.isalpha() for char in sentence.text):
            statuses["skipped"] = "Protected Arabic script"
        card.source.setText(sentence.text)
        card.state.setText(self.t(row.error if row.state == "failed" else statuses[row.state]))
        card.retry.setText(self.t("Retry"))
        card.accept_all.setText(self.t("Accept sentence changes"))
        card.retry.setVisible(row.state not in {"waiting", "checking", "skipped"})
        card.accept_all.setVisible(row.state == "ready")
        card.clear_actions()
        if row.state == "ready":
            for patch in sentence.patches:
                self._add_change(card, index, patch)
        card.setVisible(self.show_unchanged.isChecked() or row.state not in {"unchanged", "skipped"})

    def _add_change(self, card: ReviewCard, index: int, patch: Patch) -> None:
        description = describe_change(patch, self.preferences.interface_language)
        label = plain_label(description)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        accept = QPushButton(self.t("Accept"))
        accept.setAccessibleName(self.t("Accept change. {description}").format(description=description))
        accept.clicked.connect(lambda: self.accept_changes(index, patch))
        change = QWidget()
        layout = QHBoxLayout(change)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label, 1)
        layout.addWidget(accept)
        card.actions.addWidget(change)

    def _filter_rows(self) -> None:
        for row in self.rows.values():
            row.card.setVisible(
                self.show_unchanged.isChecked() or row.state not in {"unchanged", "skipped"}
            )

    def _update_progress(self) -> None:
        running = bool(self.waiting) or self.active_index is not None
        self.check_button.setEnabled(not running and not self.editor.document().isEmpty())
        self.cancel_button.setEnabled(running)
        self.settings_action.setEnabled(not running)
        self.progress.setVisible(bool(self.rows))
        if self.rows:
            finished = sum(row.state not in {"waiting", "checking", "canceled"} for row in self.rows.values())
            errors = sum(row.state == "failed" for row in self.rows.values())
            self.progress.setRange(0, len(self.rows))
            self.progress.setValue(finished)
            error_count = self.t(" · {errors} failed").format(errors=errors) if errors else ""
            self.progress.setFormat(self.t("%v / %m sentences processed") + error_count)

    def accept_changes(self, index: int, patch: Patch | None = None) -> None:
        row = self.rows.get(index)
        if row is None or row.state != "ready":
            return
        before = self.document_text()
        if before != self.review.text:
            self._discard_review("Text edited. Check it again to refresh suggestions.")
            return
        try:
            patches = self.review.accept(index, patch)
        except ReviewError:
            self._discard_review("This suggestion is out of date. Check the text again.")
            return

        self.applying = True
        cursor = QTextCursor(self.editor.document())
        cursor.beginEditBlock()
        try:
            for change in patches:
                cursor.setPosition(qt_position(before, change.start))
                cursor.setPosition(qt_position(before, change.end), QTextCursor.MoveMode.KeepAnchor)
                cursor.insertText(change.replacement)
        finally:
            cursor.endEditBlock()
            self.applying = False

        if not self.review.sentences[index].patches:
            row.state = "accepted"
        self._render_row(index)

    def closeEvent(self, event) -> None:
        if self._confirm_save():
            self._stop_requests()
            QApplication.removeTranslator(self.qt_translator)
            event.accept()
        else:
            event.ignore()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Tahsin")
    window = TahsinWindow()
    window.show()
    return app.exec()
