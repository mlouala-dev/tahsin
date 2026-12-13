"""Standalone Tahsin text editor and sentence review window."""

from __future__ import annotations

import sys
from collections import deque
from dataclasses import dataclass
from pathlib import Path

from PyQt6.QtCore import QIODevice, QSaveFile, QSettings, Qt, QTimer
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
    QStackedWidget,
    QVBoxLayout,
    QWidget,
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

    @classmethod
    def load(cls, settings: QSettings) -> Preferences:
        backend = settings.value("provider", "ollama", type=str)
        return cls(
            backend=backend if backend in {"ollama", "openai"} else "ollama",
            ollama_url=settings.value("ollama/url", DEFAULT_OLLAMA_URL, type=str),
            ollama_model=settings.value("ollama/model", DEFAULT_OLLAMA_MODEL, type=str),
            openai_url=settings.value("openai/url", "", type=str),
            openai_model=settings.value("openai/model", "", type=str),
            use_previous=settings.value("use_previous", True, type=bool),
        )

    def save(self, settings: QSettings) -> None:
        settings.setValue("provider", self.backend)
        settings.setValue("ollama/url", self.ollama_url)
        settings.setValue("ollama/model", self.ollama_model)
        settings.setValue("openai/url", self.openai_url)
        settings.setValue("openai/model", self.openai_model)
        settings.setValue("use_previous", self.use_previous)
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
        self.setWindowTitle("Tahsin settings")
        self.resize(540, 230)
        self.preferences = preferences

        self.backend = QComboBox()
        self.backend.addItem("Ollama", "ollama")
        self.backend.addItem("OpenAI-compatible", "openai")
        self.backend.setCurrentIndex(self.backend.findData(preferences.backend))

        self.ollama_url = QLineEdit(preferences.ollama_url)
        self.ollama_model = QLineEdit(preferences.ollama_model)
        self.openai_url = QLineEdit(preferences.openai_url)
        self.openai_url.setPlaceholderText("https://api.openai.com/v1")
        self.openai_model = QLineEdit(preferences.openai_model)
        self.providers = QStackedWidget()
        self.providers.addWidget(self._provider_fields(
            self.ollama_url, self.ollama_model, "TAHSIN_OLLAMA_API_KEY"
        ))
        self.providers.addWidget(self._provider_fields(
            self.openai_url, self.openai_model, "TAHSIN_OPENAI_API_KEY"
        ))
        self.providers.setCurrentIndex(self.backend.currentIndex())
        self.backend.currentIndexChanged.connect(self.providers.setCurrentIndex)

        self.previous = QCheckBox("Include the previous sentence as context")
        self.previous.setChecked(preferences.use_previous)
        self.error = plain_label()
        self.error.hide()
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QFormLayout(self)
        layout.addRow("Provider", self.backend)
        layout.addRow(self.providers)
        layout.addRow(self.previous)
        layout.addRow(self.error)
        layout.addRow(buttons)

    @staticmethod
    def _provider_fields(url: QLineEdit, model: QLineEdit, key_name: str) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow("Base URL", url)
        form.addRow("Model", model)
        form.addRow(plain_label(f"API key environment variable  {key_name}"))
        return page

    def accept(self) -> None:
        preferences = Preferences(
            backend=self.backend.currentData(),
            ollama_url=self.ollama_url.text().strip(),
            ollama_model=self.ollama_model.text().strip(),
            openai_url=self.openai_url.text().strip(),
            openai_model=self.openai_model.text().strip(),
            use_previous=self.previous.isChecked(),
        )
        try:
            preferences.provider().validated_url()
            for backend, url in (
                ("ollama", preferences.ollama_url), ("openai", preferences.openai_url)
            ):
                if url and backend != preferences.backend:
                    ProviderConfig(backend, url, "model").validated_url()
        except ValueError as exc:
            self.error.setText(str(exc))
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
        self.retry = QPushButton("Retry")
        self.retry.clicked.connect(retry)
        self.accept_all = QPushButton("Accept sentence changes")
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


def describe_change(patch: Patch) -> str:
    visible_spaces = str.maketrans({" ": "␠", "\u00a0": "⍽", "\t": "⇥"})
    before = patch.original.translate(visible_spaces) if patch.original.isspace() else patch.original
    after = patch.replacement.translate(visible_spaces) if patch.replacement.isspace() else patch.replacement
    if patch.kind == "insert":
        return f"Insert “{after}”"
    if patch.kind == "delete":
        return f"Delete “{before}”"
    return f"Replace “{before}” with “{after}”"


class TahsinWindow(QMainWindow):
    def __init__(self, *, settings: QSettings | None = None, client: ChatClient | None = None):
        super().__init__()
        self.settings = settings if settings is not None else QSettings("Tahsin", "Tahsin")
        self.preferences = Preferences.load(self.settings)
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
        self.editor.setPlaceholderText("Paste or open French text to check.")
        self.editor.setAccessibleName("Text to review")
        self.editor.textChanged.connect(self._editor_changed)
        self.editor.document().modificationChanged.connect(self._document_title)

        self.check_button = QPushButton("Check text")
        self.check_button.clicked.connect(self.check_text)
        self.cancel_button = QPushButton("Cancel check")
        self.cancel_button.clicked.connect(self.cancel_check)
        self.show_unchanged = QCheckBox("Show unchanged sentences")
        self.show_unchanged.toggled.connect(self._filter_rows)
        self.summary = plain_label("Suggestions appear after you check the text.")
        self.progress = QProgressBar()
        self.progress.setAccessibleName("Sentence check progress")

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

        open_button = QPushButton("Open")
        open_button.clicked.connect(self.open_text)
        save_button = QPushButton("Save")
        save_button.clicked.connect(self.save_text)
        copy_button = QPushButton("Copy text")
        copy_button.clicked.connect(self.copy_text)
        text_controls = QHBoxLayout()
        text_controls.addWidget(open_button)
        text_controls.addWidget(save_button)
        text_controls.addWidget(copy_button)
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

        file_menu = self.menuBar().addMenu("File")
        file_menu.addAction(self._action("New", self.new_text, QKeySequence.StandardKey.New))
        file_menu.addAction(self._action("Open…", self.open_text, QKeySequence.StandardKey.Open))
        file_menu.addAction(self._action("Save", self.save_text, QKeySequence.StandardKey.Save))
        file_menu.addAction(self._action("Save As…", self.save_as, QKeySequence.StandardKey.SaveAs))
        edit_menu = self.menuBar().addMenu("Edit")
        edit_menu.addAction(self._action("Undo", self.editor.undo))
        edit_menu.addAction(self._action("Redo", self.editor.redo))
        edit_menu.addAction(self._action("Copy selection", self.editor.copy))
        edit_menu.addAction(self._action("Paste", self.editor.paste))
        edit_menu.addAction(self._action("Copy all text", self.copy_text))
        self.settings_action = self.menuBar().addAction("Settings…", self.open_settings)

        self._document_title()
        self._update_progress()

    def _action(self, label, slot, shortcut=None) -> QAction:
        action = QAction(label, self)
        action.triggered.connect(slot)
        if shortcut is not None:
            action.setShortcut(QKeySequence(shortcut))
        return action

    def document_text(self) -> str:
        # toPlainText() also translates nonbreaking spaces and reserved characters.
        return self.editor.document().toRawText().replace("\u2029", "\n")

    def copy_text(self) -> None:
        QApplication.clipboard().setText(self.document_text())
        self.statusBar().showMessage("Text copied", 2500)

    def _document_title(self) -> None:
        name = self.path.name if self.path is not None else "Untitled"
        self.setWindowTitle(f"{name}[*] — Tahsin")
        self.setWindowModified(self.editor.document().isModified())

    def _confirm_save(self) -> bool:
        if not self.editor.document().isModified():
            return True
        response = QMessageBox.question(
            self,
            "Unsaved text",
            "Save changes to this text?",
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
            self, "Open text", "", "Text files (*.txt);;All files (*)"
        )
        if not filename:
            return
        path = Path(filename)
        try:
            text = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            QMessageBox.warning(self, "Could not open text", "Choose a UTF-8 encoded text file.")
        except OSError:
            QMessageBox.warning(self, "Could not open text", "Check that the file is readable.")
        else:
            self._load_document(text, path)

    def save_text(self) -> bool:
        if self.path is None:
            return self.save_as()
        return self._write_text(self.path)

    def save_as(self) -> bool:
        path = str(self.path) if self.path is not None else "tahsin.txt"
        filename, _ = QFileDialog.getSaveFileName(self, "Save text", path, "Text files (*.txt)")
        return bool(filename) and self._write_text(Path(filename))

    def _write_text(self, path: Path) -> bool:
        data = self.document_text().encode("utf-8")
        file = QSaveFile(str(path))
        if not file.open(QIODevice.OpenModeFlag.WriteOnly):
            QMessageBox.warning(self, "Could not save text", "Choose a writable location.")
            return False
        if file.write(data) != len(data):
            file.cancelWriting()
            QMessageBox.warning(self, "Could not save text", "Check the available disk space.")
            return False
        if not file.commit():
            QMessageBox.warning(self, "Could not save text", "Check that the file can be replaced.")
            return False
        self.path = path
        self.editor.document().setModified(False)
        self._document_title()
        self.statusBar().showMessage("Text saved", 2500)
        return True

    def open_settings(self) -> None:
        dialog = PreferencesDialog(self.preferences, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.preferences != self.preferences:
            self.preferences = dialog.preferences
            self.preferences.save(self.settings)
            self._discard_review("Settings updated. Check the text to generate suggestions.")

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
        self.summary.setText(text)
        self.summary.setVisible(bool(text))

    def check_text(self) -> None:
        review = ReviewDocument(self.document_text())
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

        self._set_summary("" if self.waiting else "No sentences with Latin text to check.")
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
                row.card.state.setText(f"Checking… {percent}%")

        def success(result: str) -> None:
            if generation == self.generation and self.active_index == index:
                self._complete(index, prepared, result)

        def failure(message: str) -> None:
            if generation == self.generation and self.active_index == index:
                self._complete(index, prepared, error=message)

        self.request = self.client.request(
            self.preferences.provider(row.temperature),
            correction_messages(prepared.text, prepared.previous if self.preferences.use_previous else None),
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
            "skipped": "No Latin text",
            "canceled": "Canceled",
            "accepted": "Changes accepted",
        }
        card.source.setText(sentence.text)
        card.state.setText(row.error if row.state == "failed" else statuses[row.state])
        card.retry.setVisible(row.state not in {"waiting", "checking", "skipped"})
        card.accept_all.setVisible(row.state == "ready")
        card.clear_actions()
        if row.state == "ready":
            for patch in sentence.patches:
                self._add_change(card, index, patch)
        card.setVisible(self.show_unchanged.isChecked() or row.state not in {"unchanged", "skipped"})

    def _add_change(self, card: ReviewCard, index: int, patch: Patch) -> None:
        description = describe_change(patch)
        label = plain_label(description)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        accept = QPushButton("Accept")
        accept.setAccessibleName(f"Accept change. {description}")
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
            error_count = f" · {errors} failed" if errors else ""
            self.progress.setFormat(f"%v / %m sentences processed{error_count}")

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
            event.accept()
        else:
            event.ignore()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("Tahsin")
    window = TahsinWindow()
    window.show()
    return app.exec()
