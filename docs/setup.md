# Setup

## What you need

- A Windows, macOS or Linux computer. Nothing else to install first: the [one-command install](#one-command-install-windows-macos-linux) gets Python 3.12+ when you do not have it.
- **Internet only for the install and the AI features.** Lessons, live examples, exercises, quizzes, drills and the Playground work offline: Pyodide, CodeMirror, KaTeX, marked, DOMPurify and highlight.js are bundled in `static/vendor/`.
- **For the AI features, one of:** a local model through [Ollama](https://ollama.com) (free, runs on your own graphics card or Apple Silicon Mac), an Anthropic API key, or Claude Code with a Claude subscription. The lessons, exercises and quizzes work without any of them. See [Choose where the AI runs](#choose-where-the-ai-runs).

## One-command install (Windows, macOS, Linux)

Windows, in PowerShell:
```powershell
irm https://raw.githubusercontent.com/humzamalak/FDE-Trainer-/main/install.ps1 | iex
```
macOS or Linux, in Terminal:
```bash
curl -fsSL https://raw.githubusercontent.com/humzamalak/FDE-Trainer-/main/install.sh | bash
```

What it does:
1. Puts the code in `~/FDE-Trainer` (Windows: `%USERPROFILE%\FDE-Trainer`). Set `FDE_DIR` to use another folder. With Git it clones (later: `git pull`); without Git it downloads the ZIP from GitHub.
2. Makes an **FDE Trainer** shortcut: on Windows on the desktop and in the Start menu; on a Mac, `FDE Trainer.command` on the desktop.
3. Starts the app with `run.ps1` / `run.sh`. The first start makes `.venv` with a Python 3.12+ it finds (`python`, `py -3.13`, `py -3.12`, `python3.13`, `python3.12`, `python3`). When there is none (for example a Mac with only the old Apple `python3`), it installs [uv](https://docs.astral.sh/uv/) for your user and lets uv download Python 3.12. No admin rights. Then it installs the packages and opens the browser.

**To update:** run the same command again. Your `data/`, `.env` and `learner_profile.md` are never touched. CI runs this install on clean Windows (also with no Git and no Python) and macOS machines (`.github/workflows/install.yml`).

## Windows installer

The easiest way on Windows. You do not need Python or Git.

1. Download **FDE-Trainer-Setup-<version>.exe** from the [Releases page](https://github.com/humzamalak/FDE-Trainer-/releases).
2. Run it. If Windows shows "Windows protected your PC", click **More info**, then **Run anyway** (the installer is not signed with a paid certificate). It installs for your user only, to `%LOCALAPPDATA%\Programs\FDE Trainer`, and needs no admin rights.
3. Start **FDE Trainer** from the Start menu or the desktop shortcut. A window shows the address and your data folder, and the browser opens http://127.0.0.1:8765. Keep the window open while you study. Close it to stop the app. If the app already runs, the shortcut only opens the browser.

| | |
|---|---|
| Your data and settings | `%LOCALAPPDATA%\FDE Trainer` (`data\`, `.env`, `learner_profile.md`). Start menu → FDE Trainer → **Your data folder** |
| Update | Download and run the new installer. Your data stays |
| Uninstall | Windows Settings → Apps → FDE Trainer. Your data folder stays; delete it yourself to remove everything |
| Move from the source-code version | Your progress is also kept by the browser, so it usually comes back. To be sure: in the old app, **Settings → Export all my data**; in the new app, import that file. Or copy the old `data` folder to `%LOCALAPPDATA%\FDE Trainer\data` before the first start |

Not in the installer: voice (microphone and spoken replies) and the scripts in `scripts/` (local model setup). For those, use the source-code install below. The AI features work as usual: set them in **Settings → Which AI answers**.

Who builds it: GitHub Actions (`.github/workflows/windows-installer.yml`) builds the installer on every push, installs it on a clean Windows machine, uses the app, and uninstalls it. A tag `v1.2.3` publishes it on the Releases page. To build it yourself on Windows: `pip install pyinstaller`, `pyinstaller packaging/windows/fde_trainer.spec`, then `iscc packaging\windows\installer.iss` (Inno Setup 6).

## Install and run on Windows from the source code (step by step)

### Step 1 — Install Python (optional: start.cmd gets one with uv if you have none)

1. Go to https://www.python.org/downloads/ and download Python 3.12 (or newer).
2. Run the installer. **Select "Add python.exe to PATH"** on the first screen.
3. Open **PowerShell** and type:
   ```powershell
   python --version
   ```
   You must see `Python 3.12.x` or newer.

### Step 2 — Install Git

1. Download Git from https://git-scm.com/download/win and install it with the default options.
2. Check it:
   ```powershell
   git --version
   ```

### Step 3 — Get the code

```powershell
mkdir $HOME\Documents\Code -Force
cd $HOME\Documents\Code
git clone https://github.com/humzamalak/FDE-Trainer-.git fde-trainer
cd fde-trainer
```

### Step 4 — First run

Double-click `start.cmd` in the `fde-trainer` folder. Or, in PowerShell:

```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1
```

The first run:
- creates a virtual environment in `.venv`,
- installs the packages from `requirements.txt` (and again automatically whenever that file changes after a `git pull`),
- creates a `.env` file from `.env.example`,
- opens the browser at http://127.0.0.1:8765 as soon as the server answers. If it does not open, open that address yourself.

**To stop the app:** close the window, or press `Ctrl+C` in it.
**To start it again later:** double-click `start.cmd` again. Setup does not repeat.

### Step 5 — Choose where the AI runs (optional)

The lessons, exercises and quizzes work without any AI. For the tutor, graded written tasks and mock interviews, open **Settings → Which AI answers** in the app and choose one:
- **Claude API**: get a key at https://console.anthropic.com/ (add credit in **Billing** and set a monthly limit, then **API keys → Create key**; it starts with `sk-ant-`). Paste it in Settings.
- **A local model** (free): see [Choose where the AI runs](#choose-where-the-ai-runs).

You do not need to edit `.env` or restart the app.

### Step 6 — Tell the tutor about you (optional)

Use **Get started** on the dashboard, or copy `learner_profile.example.md` to `learner_profile.md` and edit it: your role, what you are good at, what you are weak at, your goal. Git ignores this file.

## Install and run on macOS or Linux from the source code

The [one-command install](#one-command-install-windows-macos-linux) does all of this. By hand:

```bash
git clone https://github.com/humzamalak/FDE-Trainer-.git fde-trainer
cd fde-trainer
./run.sh            # first run: finds or gets Python 3.12+, creates .venv, installs packages, opens the browser
```

Then set up the AI in the app: **Settings → Which AI answers**. You do not need to edit `.env`. On a Mac you can also double-click `start.command` in Finder (if macOS blocks it the first time: right-click it and choose **Open**).

### An Apple Silicon Mac with a local model (for example an M4 Pro)

A Mac shares its memory between macOS and the model, so a model can use a little over half of it. On a 36 GB M4 Pro that is a model of up to about 20 GB: much larger and better than a 10 GB graphics card can run.

```bash
brew install ollama node        # or install both from ollama.com and nodejs.org
open -a Ollama                  # start Ollama
.venv/bin/python scripts/local_setup.py          # shows what your Mac can run
.venv/bin/python scripts/local_setup.py --run    # downloads the candidates, tests them, saves the best to .env
```

For 36 GB the script tests `qwen3.8:27b-mlx` and `gemma4:26b-mlx` (18 GB each) and `gemma4:12b-mlx` (7.7 GB, the fast one). These are MLX builds, which run faster on Apple Silicon. The three downloads are about 44 GB together; remove the ones that lose with `ollama rm`. Then set `AI_BACKEND=local` in `.env` and start the app. A model that passes the grading test can also take grading and mock interviews: leave out `AI_BACKEND_GRADING` and `AI_BACKEND_MOCK`.

For voice on a Mac: `.venv/bin/pip install -r requirements-voice.txt`. Replies are read with the macOS voices (System Settings → Accessibility → Spoken Content, to add better ones).

## Manual setup (without the run script)

Use this if you want to understand each step, or if the script does not work.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
Copy-Item .env.example .env           # macOS/Linux: cp .env.example .env
# edit .env and add your key
python -m uvicorn server.app:app --host 127.0.0.1 --port 8765
```

For development, add `--reload` so the server restarts when you change Python files. Lesson Markdown files reload without a restart.

## Choose where the AI runs

The tutor, grading, mock interviews and new exercises can each run on a different **backend**. Choose them in the app: **Settings → Which AI answers**. A change works at once, with no restart. You can also paste your API key and pick the local model there. (The app writes your choices to `.env`; you can edit that file by hand too, and then restart.) **Settings → Which AI answers** shows what is in use.

| Backend | `AI_BACKEND=` | Cost | Needs |
|---|---|---|---|
| Claude API | `api` (default) | Pay per use, with a monthly limit | `ANTHROPIC_API_KEY` |
| Local model | `local` | Free; nothing leaves your computer | Ollama and a downloaded model |
| Claude subscription | `claude-code` | Included in your Claude plan | Claude Code installed and signed in |

`AI_BACKEND` sets all four features. To move one feature, set `AI_BACKEND_TUTOR`, `AI_BACKEND_GRADING`, `AI_BACKEND_MOCK` or `AI_BACKEND_GENERATE`. A good mix when you have both a graphics card and a key: everyday tutoring and new exercises on the local model, and the work that gives you a score (grading, mock interviews) on Claude.

```ini
AI_BACKEND=local
AI_BACKEND_GRADING=api
AI_BACKEND_MOCK=api
LOCAL_MODEL=qwen3.5:9b
```

### Local model (Ollama)

1. Install [Ollama](https://ollama.com) and start it.
2. Download one or more models, for example `ollama pull qwen3.5:9b`. A model must fit in your graphics memory: with 10 GB, choose a download of about 8 GB or less.
3. Let the app choose the best one **for your computer**:
   ```powershell
   .\.venv\Scripts\python.exe scripts\bench_local.py qwen3.5:9b gemma4:12b lfm2.5:8b --write
   ```
   Not sure which models fit? `python scripts/local_setup.py` looks at your graphics card or Mac and lists candidates; with `--run` it also does steps 2 and 3.
   It measures speed, how much of the model is on the GPU, whether generated exercises really work, whether it follows the pointing format, whether it grades prepared answers sensibly, and the hard cases for a small model (questions about the end of the longest lessons, a prompt that must still fit, and recall in a long chat). `--write` saves the winner as `LOCAL_MODEL` in `.env`. The benchmark needs [Node.js](https://nodejs.org) to check exercises in the bundled Python sandbox.
4. Set `AI_BACKEND=local` (or one feature) in `.env` and restart the app.

A local model sees much less text at once than Claude (`LOCAL_CONTEXT`, 8192 tokens by default). The app makes each question fit: it sends the sections of the lesson that match your question, your code, and the newest part of the chat. So in a very long chat the local tutor forgets the oldest messages first. With more memory (for example a Mac with 36 GB or more), a larger `LOCAL_CONTEXT` lets it see more.

On an Apple Silicon Mac, see [the Mac section](#an-apple-silicon-mac-with-a-local-model-for-example-an-m4-pro): the script picks the `-mlx` builds and the right size for your memory.

### Claude subscription (Claude Code)

1. Install [Claude Code](https://claude.com/claude-code), run `claude` in a terminal and sign in with `/login`.
2. Set `AI_BACKEND=claude-code` (or one feature) in `.env` and restart the app.

The app starts Claude Code as a helper for each question, with **all its tools switched off** and in an empty temporary folder, so it can only write text. Your `ANTHROPIC_API_KEY` is not passed to it, so the call uses the subscription and not the key. If a reply says the login expired, run `claude` and `/login` again.

This backend is for **your own use on your own computer**. Anthropic does not allow developers to offer claude.ai login in their own products without approval, so do not ship an app to other people with this as its default: use `local` or `api`.

## Voice (optional)

You can ask the tutor by microphone and hear its replies. Both run on your own computer.

- **Hear replies:** click 🔊 in the tutor. Nothing to install: the browser reads with a voice that is installed on your computer (on Windows: Settings → Time & language → Speech, to add voices). Voices that send text to the internet are never used.
- **Ask by microphone:** install the speech-to-text package once, then restart the app:
  ```powershell
  .\.venv\Scripts\python.exe -m pip install -r requirements-voice.txt
  ```
  On macOS or Linux: `.venv/bin/pip install -r requirements-voice.txt`. A 🎤 button appears in the tutor. Click it, speak, click it again. The first time, the app downloads the speech model (about 150 MB). After that it works without internet. It runs on the processor, so it does not take graphics memory from a local model.

A question you ask by microphone gets a short answer that is read aloud. **Settings → Voice** shows what is ready.

### Settings in `.env`

The **Settings** page changes the most common ones for you: where each AI feature runs, the local model, the API key, the monthly limit, pointing, the microphone button and Clicky's autostart. The rest are in this table; after a change by hand, restart the app.

| Setting | Default | Meaning |
|---|---|---|
| `AI_BACKEND` | `api` | Where the AI features run: `api`, `local` or `claude-code` |
| `AI_BACKEND_TUTOR`, `_GRADING`, `_MOCK`, `_GENERATE` | (empty) | A different backend for one feature |
| `LOCAL_MODEL` | (empty) | The Ollama model for the `local` backend, for example `qwen3.5:9b` |
| `LOCAL_BASE_URL` | `http://127.0.0.1:11434` | Where Ollama listens |
| `LOCAL_CONTEXT` | `8192` | Tokens the local model sees at once. More needs more graphics memory |
| `LOCAL_MAX_TOKENS` | `1500` | Maximum length of one local reply |
| `LOCAL_THINK` | `off` | `on` lets a thinking-capable local model think first (slower) |
| `CLAUDE_CODE_MODEL` | (empty) | Model for the `claude-code` backend. Empty = Claude Code's default |
| `ANTHROPIC_API_KEY` | (empty) | Your API key. Required for the `api` backend |
| `ANTHROPIC_MODEL` | `claude-sonnet-5-5` | The model the tutor uses. A smaller model is cheaper; a larger model gives better feedback |
| `CLICKY_PATH` | *(a `clicky-windows` folder next to the project)* | Folder of the Clicky desktop buddy ([Clicky](clicky.md)) |
| `CLICKY_AUTOSTART` | `off` | `on` starts Clicky with the app |
| `FDE_PORT` | `8765` | Only if you start the server on another port by hand: Clicky's autostart needs to know it |
| `CLAUDE_CODE_PATH` | `claude` | Path of the Claude Code program, if it is not on your PATH |
| `VOICE_INPUT` | `on` | `off` hides the microphone button |
| `WHISPER_MODEL` | `base.en` | Speech-to-text model: `tiny.en` (fastest), `base.en`, `small.en` (most accurate, about 470 MB) |
| `TUTOR_POINTING` | `on` | `off` stops the tutor pointing at parts of the page |
| `TUTOR_MAX_TOKENS` | `8000` | Maximum length of one tutor reply, thinking included (you pay only for tokens used) |
| `MONTHLY_BUDGET_USD` | `10` | AI features stop when this month's estimated spend reaches it. `0` = no limit |
| `PRICE_INPUT_PER_MTOK` … `PRICE_CACHE_READ_PER_MTOK` | `2` / `10` / `2.50` / `0.10` | USD per million tokens (Claude Sonnet 5.5), used to estimate cost. Check the current prices for your model |
| `FDE_DATA_DIR` | `data/` | Where your progress and other data files are kept |

## Update to a new version

```powershell
cd $HOME\Documents\Code\fde-trainer
git pull
```

Then close the app's terminal window and double-click `start.cmd`. New packages install automatically. Your progress is kept: it is in `data/` (not in git) and in your browser.
