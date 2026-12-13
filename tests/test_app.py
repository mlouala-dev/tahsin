import json
import os

import pytest
from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication, QFileDialog, QLabel, QPushButton

from tahsin.app import Preferences, PreferencesDialog, TahsinWindow


class FakeRequest:
    def __init__(self, config, messages, chunk, success, failure):
        self.config = config
        self.messages = messages
        self.chunk = chunk
        self.success = success
        self.failure = failure
        self.canceled = False

    def cancel(self):
        self.canceled = True


class FakeClient:
    def __init__(self):
        self.requests = []

    def request(self, *args):
        request = FakeRequest(*args)
        self.requests.append(request)
        return request


@pytest.fixture(scope="session")
def qt_app():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qt_app, tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = TahsinWindow(settings=settings, client=FakeClient())
    yield window
    window.editor.document().setModified(False)
    window.close()


def test_suggestions_apply_to_unicode_text_and_remain_undoable(window, qt_app):
    original = "😀 Bonjor ici!\nNous est là là.\u00a0"
    window.editor.setPlainText(original)
    window.check_button.click()
    first = window.client.requests[0]
    first.chunk("😀 Bon")
    assert "%" in window.rows[0].card.state.text()
    first.success("😀 Bonjour ici !")
    qt_app.processEvents()
    window.client.requests[1].success("Nous sommes là.")

    last_change = window.rows[0].card.actions.itemAt(1).widget().findChild(QPushButton)
    last_change.click()
    assert window.document_text() == "😀 Bonjor ici !\nNous est là là.\u00a0"

    window.rows[0].card.accept_all.click()
    window.rows[1].card.accept_all.click()
    assert window.document_text() == "😀 Bonjour ici !\nNous sommes là.\u00a0"

    window.editor.undo()
    assert window.document_text() == "😀 Bonjour ici !\nNous est là là.\u00a0"
    assert window.review is None
    assert not window.rows


def test_cancellation_retry_and_manual_edit_ignore_late_results(window):
    window.editor.setPlainText("Bonjor.")
    window.check_button.click()
    canceled = window.client.requests[0]
    window.cancel_button.click()
    assert canceled.canceled
    canceled.success("Bonjour.")
    assert window.rows[0].state == "canceled"

    window.rows[0].card.retry.click()
    failing = window.client.requests[1]
    assert failing.config.temperature == pytest.approx(0.2)
    failing.failure("The server rejected the API key.")
    assert window.rows[0].state == "failed"
    assert "rejected" in window.rows[0].card.state.text()

    window.rows[0].card.retry.click()
    pending = window.client.requests[2]
    window.editor.insertPlainText("Manual edit. ")
    assert pending.canceled
    pending.success("Bonjour.")
    assert window.review is None
    assert not window.rows
    assert window.document_text() == "Manual edit. Bonjor."


def test_open_save_and_copy_preserve_arabic_and_nonbreaking_spaces(window, qt_app, tmp_path, monkeypatch):
    original = "Bonjour\u00a0! مَرْحَبًا\nDeuxième ligne."
    source = tmp_path / "source.txt"
    target = tmp_path / "copy.txt"
    source.write_bytes(original.encode("utf-8-sig"))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(source), ""))
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (str(target), ""))

    window.open_text()
    assert window.document_text() == original
    assert not window.editor.document().isModified()
    window.copy_text()
    assert qt_app.clipboard().text() == original
    assert window.save_as()
    assert target.read_bytes() == original.encode("utf-8")


def test_protected_arabic_skips_provider_and_can_be_shown(window):
    window.editor.setPlainText("مَرْحَبًا؟")
    window.check_button.click()
    assert not window.client.requests
    assert "Protect Arabic script" in window.summary.text()
    assert window.rows[0].card.isHidden()
    window.show_unchanged.setChecked(True)
    assert not window.rows[0].card.isHidden()


def test_provider_settings_persist_without_environment_keys(window, monkeypatch):
    monkeypatch.setenv("TAHSIN_OPENAI_API_KEY", "test-secret-value")
    dialog = PreferencesDialog(window.preferences, window)
    assert dialog.layout().isRowVisible(dialog.ollama_url)
    assert not dialog.layout().isRowVisible(dialog.openai_url)
    dialog.backend.setCurrentIndex(dialog.backend.findData("openai"))
    assert not dialog.layout().isRowVisible(dialog.ollama_model)
    assert dialog.layout().isRowVisible(dialog.openai_model)
    assert "TAHSIN_OPENAI_API_KEY" in dialog.key_hint.text()
    dialog.openai_url.setText("https://api.example.test/v1")
    dialog.openai_model.setText("example-model")
    dialog.previous.setChecked(False)
    dialog.accept()
    dialog.preferences.save(window.settings)

    preferences = Preferences.load(window.settings)
    assert preferences.backend == "openai"
    assert preferences.openai_url == "https://api.example.test/v1"
    assert preferences.openai_model == "example-model"
    assert preferences.use_previous is False
    assert all("test-secret-value" not in str(window.settings.value(key)) for key in window.settings.allKeys())


def change_languages(window, monkeypatch, *, interface=None, proofreading=None, protect_arabic=None):
    def edit(dialog):
        if interface is not None:
            dialog.interface_language.setCurrentIndex(dialog.interface_language.findData(interface))
        if proofreading is not None:
            dialog.proofreading_language.setText(proofreading)
        if protect_arabic is not None:
            dialog.protect_arabic.setChecked(protect_arabic)
        dialog.accept()
        return dialog.result()

    monkeypatch.setattr(PreferencesDialog, "exec", edit)
    window.open_settings()


def test_language_defaults_validation_and_cancel(window, monkeypatch):
    assert window.preferences.interface_language == "en"
    assert window.preferences.proofreading_language == "French"
    assert window.preferences.protect_arabic
    dialog = PreferencesDialog(window.preferences, window)
    assert [dialog.interface_language.itemText(i) for i in range(2)] == ["English", "Français"]
    assert dialog.proofreading_language.text() == "French"
    dialog.proofreading_language.setText("   ")
    dialog.accept()
    assert not dialog.result() and "proofreading language" in dialog.error.text()

    def cancel(dialog):
        dialog.interface_language.setCurrentIndex(1)
        dialog.proofreading_language.setText("English")
        dialog.reject()
        return dialog.result()

    monkeypatch.setattr(PreferencesDialog, "exec", cancel)
    window.open_settings()
    assert window.preferences == Preferences()
    assert not window.settings.allKeys()
    window.settings.setValue("interface_language", "unknown")
    window.settings.setValue("proofreading_language", "   ")
    assert Preferences.load(window.settings) == Preferences()


def test_interface_switch_relabels_existing_review_and_preserves_undo(window, qt_app, monkeypatch):
    window.editor.insertPlainText("Bonjor. Suite.")
    window.check_button.click()
    window.client.requests[0].success("Bonjour.")
    qt_app.processEvents()
    window.client.requests[1].failure("The provider is unavailable. Try again later. (HTTP 503)")
    review = window.review
    change_languages(window, monkeypatch, interface="fr")
    assert window.review is review
    assert window.document_text() == "Bonjor. Suite."
    assert window.editor.document().isModified()
    assert window.editor.document().isUndoAvailable()
    assert len(window.client.requests) == 2
    assert window.preferences.proofreading_language == "French"
    assert Preferences.load(window.settings) == window.preferences
    assert [action.text() for action in window.menuBar().actions()] == [
        "Fichier", "Édition", "Paramètres…"
    ]
    assert window.windowTitle().startswith("Sans titre")
    assert window.check_button.text() == "Vérifier le texte"
    assert "traitées" in window.progress.format() and "Échecs" in window.progress.format()
    assert "indisponible" in window.rows[1].card.state.text()
    assert "(HTTP 503)" in window.rows[1].card.state.text()
    assert window.rows[1].card.retry.text() == "Réessayer"
    change = window.rows[0].card.actions.itemAt(0).widget()
    assert "Insérer" in change.findChild(QLabel).text()
    assert change.findChild(QPushButton).text() == "Accepter"
    dialog = PreferencesDialog(window.preferences, window)
    assert dialog.windowTitle() == "Paramètres de Tahsin"
    assert dialog.layout().labelForField(dialog.proofreading_language).text() == "Langue de correction"
    dialog.ollama_model.clear()
    dialog.accept()
    assert "nom de modèle" in dialog.error.text()
    change.findChild(QPushButton).click()
    assert window.document_text() == "Bonjour. Suite."
    change_languages(window, monkeypatch, interface="en")
    assert window.check_button.text() == "Check text"
    assert window.rows[0].card.state.text() == "Changes accepted"
    window.editor.undo()
    assert window.document_text() == "Bonjor. Suite."


def test_custom_language_persists_and_follows_checks_and_retries(window, monkeypatch, qt_app):
    change_languages(window, monkeypatch, interface="fr", proofreading="  日本語（関西弁）  ")
    settings = QSettings(window.settings.fileName(), QSettings.Format.IniFormat)
    restored = TahsinWindow(settings=settings, client=FakeClient())
    try:
        assert restored.check_button.text() == "Vérifier le texte"
        assert restored.preferences.proofreading_language == "日本語（関西弁）"
        restored.editor.setPlainText("昨日 مرحبا。きょうわ晴れ。")
        restored.check_button.click()
        first = restored.client.requests[0]
        fields = json.loads(first.messages[1]["content"])
        assert fields == {"language": "日本語（関西弁）", "sentence": "昨日 [[TAHSIN_ARABIC_1]]。"}
        first.success(fields["sentence"])
        qt_app.processEvents()
        second = restored.client.requests[1]
        assert json.loads(second.messages[1]["content"]) == {
            "language": "日本語（関西弁）",
            "context": "昨日 [[TAHSIN_ARABIC_PREVIOUS_1]]。",
            "sentence": "きょうわ晴れ。",
        }
        second.success("きょうは晴れ。")
        restored.rows[1].card.retry.click()
        retry = restored.client.requests[2]
        assert retry.messages == second.messages
        retry.success("きょうは晴れ。")
        change_languages(restored, monkeypatch, proofreading="Português do Brasil")
        assert restored.review is None and not restored.rows
        assert restored.document_text() == "昨日 مرحبا。きょうわ晴れ。"
        assert "Paramètres mis à jour" in restored.summary.text()
        assert restored.preferences.interface_language == "fr"
        assert len(restored.client.requests) == 3
    finally:
        restored.close()


def test_explicit_arabic_proofreading_from_settings(window, monkeypatch):
    change_languages(window, monkeypatch, proofreading="العربية", protect_arabic=False)
    assert not Preferences.load(window.settings).protect_arabic
    assert window.check_button.text() == "Check text"
    window.editor.setPlainText("هاذا كتاب.")
    window.check_button.click()
    request, = window.client.requests
    assert json.loads(request.messages[1]["content"]) == {"language": "العربية", "sentence": "هاذا كتاب."}
    request.success("هذا كتاب.")
    window.rows[0].card.accept_all.click()
    assert window.document_text() == "هذا كتاب."
