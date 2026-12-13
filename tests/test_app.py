import os

import pytest
from PyQt6.QtCore import QSettings
from PyQt6.QtWidgets import QApplication, QFileDialog, QPushButton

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


def test_non_latin_text_skips_provider_and_can_be_shown(window):
    window.editor.setPlainText("مَرْحَبًا؟")
    window.check_button.click()
    assert not window.client.requests
    assert window.rows[0].card.isHidden()
    window.show_unchanged.setChecked(True)
    assert not window.rows[0].card.isHidden()


def test_provider_settings_persist_without_environment_keys(window, monkeypatch):
    monkeypatch.setenv("TAHSIN_OPENAI_API_KEY", "test-secret-value")
    dialog = PreferencesDialog(window.preferences, window)
    dialog.backend.setCurrentIndex(dialog.backend.findData("openai"))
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
