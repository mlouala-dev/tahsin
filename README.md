# Tahsin

Tahsin is a standalone Python desktop app for proofreading in any language supported by your model. It proposes spelling, grammar, conjugation, punctuation and capitalization changes one sentence at a time. You decide which edits to apply, then copy or save the revised text.

![Tahsin editor and review panel showing French text, preserved Arabic and sample suggestions](docs/screenshots/review.png)

*The screenshots use demo text and sample provider responses. [See the French interface reviewing English text](docs/screenshots/review-fr.png).*

## Install and launch

You need Python 3.11 or newer and access to an Ollama or OpenAI-compatible chat server for proofreading. The editor itself also works as a plain-text editor. On Windows, the package selects the PyQt6 6.7 series for Qt runtime compatibility.

You can download the wheel from [GitHub Releases](https://github.com/mlouala-dev/tahsin/releases/latest) and install it in an activated virtual environment with `python -m pip install --upgrade <path-to-wheel>`. Launch it with `python -m tahsin`.

To install from source, clone the repository and run the installation commands for your platform from its directory.

```sh
git clone https://github.com/mlouala-dev/tahsin.git
cd tahsin
```

### Windows PowerShell

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\python.exe -m tahsin
```

### macOS and Linux

On minimal Debian or Ubuntu desktops, install Qt's graphics and X11 libraries if they are missing. [Qt for Linux requirements](https://doc.qt.io/qt-6/linux-requirements.html)

```sh
sudo apt-get update
sudo apt-get install libegl1 libgl1 libxkbcommon0 libxkbcommon-x11-0 libxcb-cursor0
```

Create the virtual environment and install Tahsin.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/python -m tahsin
```

You can also launch the app with `tahsin` from an activated environment.

## Choose your languages

Open **Settings** (**Paramètres** in French). The two language settings are independent and saved on this computer.

- **Interface language** defaults to **English**. Choose **Français** and press **OK** to switch immediately. Your text, undo history and current suggestions stay in place.
- **Proofreading language** defaults to French. Type a language or regional variant, such as `English (UK)`, `Português do Brasil` or `日本語`. Tahsin asks the model to correct the text in that language without translating it. Changing this field clears previous suggestions. Select **Check text** to start a new review.
- **Protect Arabic script** is on by default. To proofread Arabic or another language written in Arabic script, enter its name and uncheck this option. This allows the provider to receive and correct those passages.

## Connect a provider

Open **Settings** in Tahsin to select a provider, configure its base URL and model, and choose whether to include the previous sentence as context.

![Tahsin settings showing interface and proofreading languages, Arabic protection and provider options](docs/screenshots/providers.png)

### Native Ollama

Tahsin defaults to `http://127.0.0.1:11434` and the `gemma3` model. Install and start Ollama, then download the model. [Ollama downloads](https://ollama.com/download)

```sh
ollama pull gemma3
```

To use another model or an existing Ollama server, choose **Ollama** and update **Base URL** and **Model**. Use the server root as the base URL. Tahsin appends `/api/chat`. A key is optional for servers that accept unauthenticated requests. For an authenticated endpoint, set `TAHSIN_OLLAMA_API_KEY` before launching Tahsin.

### OpenAI-compatible API

Choose **OpenAI-compatible**, then enter the provider's API base URL and the exact model identifier it accepts. For OpenAI, use `https://api.openai.com/v1`. For another service, use its documented base URL, including any required version prefix such as `/v1`. Tahsin appends `/chat/completions` and requests a streaming response. [Chat Completions API reference](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)

Set `TAHSIN_OPENAI_API_KEY` if the server requires authentication.

### Set an API key

Tahsin reads credentials from the environment of the process you launch. Its settings store provider preferences such as URLs, model names and the context toggle. Git excludes local `.env` files. Set the key in the shell that will launch Tahsin.

In PowerShell, this prompt hides the characters as you type.

```powershell
$env:TAHSIN_OPENAI_API_KEY = [System.Net.NetworkCredential]::new(
    '', (Read-Host 'Provider API key' -AsSecureString)
).Password
.\.venv\Scripts\python.exe -m tahsin
```

In Bash, use a silent prompt.

```bash
read -r -s -p 'Provider API key: ' TAHSIN_OPENAI_API_KEY
printf '\n'
export TAHSIN_OPENAI_API_KEY
.venv/bin/python -m tahsin
```

For authenticated Ollama, replace `TAHSIN_OPENAI_API_KEY` with `TAHSIN_OLLAMA_API_KEY` in the relevant commands. If Tahsin is already open, close it and launch it again from the shell where you set the variable.

## Review and save text

1. Paste text into the editor or use **Open** to load a UTF-8 text file.
2. Select **Check text** to start a sentence-by-sentence review. The progress bar shows how many sentences Tahsin has processed. Use **Cancel check** to stop the queue.
3. Review the insertions, deletions and replacements in each card. Use **Accept** for one edit or **Accept sentence changes** for the whole sentence.
4. Use **Retry** on a sentence to request another response, or toggle **Show unchanged sentences** to include unchanged and skipped sentences.
5. Use **Copy text** to copy the document, or save it as a UTF-8 text file. Opening accepts UTF-8 files with or without a byte-order mark. Saved files use UTF-8 with LF line endings.

Each acceptance is an undoable editor action. If you type, paste or undo during review, run **Check text** again to refresh the suggestions for the edited document.

### Mixed text and Arabic protection

Tahsin skips sentences with no letters to check. With **Protect Arabic script** enabled, it skips Arabic-only sentences and substitutes markers for Arabic passages in mixed text. It checks for the same markers in the same order before presenting suggestions and applies edits around the original Arabic text. If a provider changes the markers, retry the sentence.

### What the provider receives

Selecting **Check text** or **Retry** sends the eligible sentence and proofreading language to the configured endpoint. Tahsin includes the preceding sentence from the same line when the context option is enabled. The Arabic protection setting applies to both the sentence and its context. With a remote provider, the text and optional context that Tahsin submits are processed by that service. With local Ollama, Tahsin sends requests to the loopback server by default.

## Troubleshooting

| What you see | What to check |
| --- | --- |
| Could not reach the provider, or the request timed out | Confirm the server is running and accessible from your machine. Check the URL and port in **Settings**. A local model can take time to load on its first request. |
| Endpoint or model unavailable | Confirm that you selected the right provider type and supplied its base URL. Check the exact model name. For Ollama, run `ollama list` and use `ollama pull <model>` if needed. |
| Authentication failed | Set the variable for the selected provider in the shell you use to launch Tahsin. Check that the key has access to the configured model. |
| The provider changed protected Arabic text or returned an incomplete correction | Retry the affected sentence. If the problem persists, try a different model. |
| Qt fails to load on Windows | Create a fresh virtual environment and reinstall the project so pip selects the supported PyQt6 release. |

## Development

From an activated virtual environment, install the test dependencies and run the suite.

```sh
python -m pip install -e ".[test]"
python -m pytest
```

The tests cover the editor, Unicode and Arabic protection, edit positions, and both streaming protocols against local test servers. GitHub Actions runs the suite on Windows and Linux.

To build an installable wheel in `dist/`, run the following commands.

```sh
python -m pip install build
python -m build --wheel
```

- [Desktop editor and settings](src/tahsin/app.py)
- [Provider adapters](src/tahsin/providers.py)
- [Sentence analysis, Arabic protection and edit application](src/tahsin/review.py)
- [Test suite](tests/)
