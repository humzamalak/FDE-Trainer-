# FDE Trainer

A local, self-contained learning app that takes you from **"I cannot code"** to **interview-ready for Forward Deployed Engineer (FDE) roles**.

- **15 tracks, 99 lessons**: Python from zero (including asyncio, messy data, regex and pandas), the maths interviews use (including business maths), coding interview patterns (including DP, backtracking, linked lists, tries, union-find), debugging unfamiliar code, SQL, JavaScript/TypeScript, LLM engineering (including fine-tuning trade-offs, latency and cost), guided portfolio projects, system design (including compliance architecture), decomposition, engineering practice (Git, code review, Docker, CI/CD, writing), customer skills (including hard conversations), interview and job-search preparation, and a 10-minute customer practice each week from week 2.
- **195 coding exercises** (Python, SQL, JavaScript) that run in your browser with tests, hints and solutions. Every code example in a lesson is live and editable. pandas is bundled and works offline.
- **AI tutor** that knows the lesson you are on, **unlimited new exercises** tested before you see them, quizzes, written tasks graded against rubrics (each with a model answer), and **8 kinds of mock interview** from a bank of 30 fixed scenarios, with voice, a hard time limit, verdicts, a readiness score and a full **loop day**.
- **You choose where the AI runs**, per feature, on the Settings page: a **local model** on your own graphics card or Apple Silicon Mac (free, private, through Ollama), the **Claude API** (pay per use, best grading), or a **Claude subscription** through Claude Code. A script picks and benchmarks local models for your computer.
- The tutor can **point** at the line or button it talks about, and you can **ask by microphone** and **hear replies**; speech runs on your computer. On Windows, the optional **Clicky** desktop buddy sits next to your cursor, sees your screen, talks and points, and knows the open lesson and your code.
- A **Today** page that gives the daily session in order: due reviews first, with a daily limit, then the next lesson.
- **Spaced repetition** for exercises, quiz questions and flashcards; a review queue; a **placement test** and **skill map**; a **24-week plan** that shows whether you are ahead or behind; project milestone checklists; a **job search tracker**; study streak and time. Progress is saved on disk and in the browser.
- Works **offline**: Python (Pyodide with pandas), SQLite, the editor and the maths renderer are bundled. Only the AI features use the internet, and with a local model they do not need it either.

## Install on Windows (easiest)

1. Download **FDE-Trainer-Setup-<version>.exe** from the [Releases page](https://github.com/humzamalak/FDE-Trainer-/releases).
2. Run it. Windows can show "Windows protected your PC", because the installer is not signed: click **More info**, then **Run anyway**. No admin rights are needed.
3. Start **FDE Trainer** from the Start menu. A small window opens (keep it open; close it to stop the app) and your browser opens the app.
4. Follow **Get started** on the dashboard (step 4 below).

Your progress and settings are in `%LOCALAPPDATA%\FDE Trainer` (Start menu → FDE Trainer → **Your data folder**). To update, run the new installer: your data stays. Uninstall (Windows Settings → Apps) also keeps your data. You do not need Python or Git. Details: [Windows installer](docs/setup.md#windows-installer).

## Quick start from the source code (Windows)


1. Install **Python 3.12+** from https://www.python.org/downloads/ (tick "Add python.exe to PATH") and **Git** from https://git-scm.com/download/win.
2. Get the code. In PowerShell:
   ```powershell
   mkdir $HOME\Documents\Code -Force
   cd $HOME\Documents\Code
   git clone https://github.com/humzamalak/FDE-Trainer-.git fde-trainer
   ```
   No Git? On GitHub click **Code → Download ZIP**, and extract it to a folder. To update later you must download the ZIP again, so Git is better.
3. Double-click **`start.cmd`** in the `fde-trainer` folder. The first run installs everything and opens the app at **http://127.0.0.1:8765**.
4. Follow **Get started** on the dashboard. Its first step sets up the AI in **Settings → Which AI answers**: paste an Anthropic API key (from https://console.anthropic.com/), or choose a local model. No file to edit and no restart. The lessons and exercises work without any AI.
5. Then tell the tutor about you, take the **placement test**, set your **study plan**, and start with **0. Start here → How to use this app**. After that, open **Today** each day.

macOS / Linux: `./run.sh` (on a Mac you can double-click `start.command`). To run the AI on your own graphics card or Apple Silicon Mac at no cost, see "Choose where the AI runs" in the setup guide. Details, manual setup and settings: [docs/setup.md](docs/setup.md).

## Documentation

| Document | Read it to… |
|---|---|
| [Setup](docs/setup.md) | install, run, update, choose where the AI runs (local model, API or subscription), voice, and every setting |
| [Using the app](docs/using-the-app.md) | learn every page and button |
| [Clicky](docs/clicky.md) | add the desktop buddy that sees your screen, talks and points (Windows, optional) |
| [How to study](docs/studying.md) | follow the daily routine and the 24-week plan, and know when you are interview-ready |
| [Costs, security and privacy](docs/costs-and-privacy.md) | understand API cost, the monthly budget, and what leaves your computer |
| [Troubleshooting](docs/troubleshooting.md) | fix common problems |
| [Architecture](docs/architecture.md) | understand how the code works |
| [Writing lessons](docs/content.md) | add your own lessons and exercises |
| [Development](docs/development.md) | run the tests, lint, CI, and practice projects to improve the app |

## Your data

Progress, chats, generated exercises, mock interviews and usage are in `data/` (ignored by git) and progress is also copied to your browser. **Settings → Profiles** gives you 3 separate save slots (profiles 2 and 3 are in `data/slots/`). **Settings → Export all my data** makes a backup file of the profile in use. `.env` (your settings and API key) and `learner_profile.md` (what you told the tutor about you) are ignored by git too — never commit your API key.
