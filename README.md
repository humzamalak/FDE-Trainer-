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

## Install

Pick one. Each way takes about 5 minutes, and you never edit a file: the app's **Get started** guide does the rest.

### Windows: the installer

1. Download **FDE-Trainer-Setup-<version>.exe** from the [Releases page](https://github.com/humzamalak/FDE-Trainer-/releases).
2. Run it. If Windows shows "Windows protected your PC" (the installer is not signed): click **More info**, then **Run anyway**. No admin rights are needed.
3. Start **FDE Trainer** from the Start menu. Keep its small window open while you study; close it to stop the app.

You do not need Python or Git. Your data is in `%LOCALAPPDATA%\FDE Trainer`. To update, run the new installer: your data stays. Not in the installer: voice and the local-model scripts (use the one-command install for those).

### Windows, macOS or Linux: one command

**Windows** (PowerShell):
```powershell
irm https://raw.githubusercontent.com/humzamalak/FDE-Trainer-/main/install.ps1 | iex
```

**macOS / Linux** (Terminal):
```bash
curl -fsSL https://raw.githubusercontent.com/humzamalak/FDE-Trainer-/main/install.sh | bash
```

It puts the code in `FDE-Trainer` in your home folder, makes an **FDE Trainer** shortcut on your desktop (and in the Windows Start menu), and starts the app. You do not need to install anything first: if you have no Python 3.12+, it gets one with [uv](https://docs.astral.sh/uv/) (no admin rights). Git is used when you have it. **To update, run the same command again**; your data stays. Read [install.ps1](install.ps1) / [install.sh](install.sh) first if you like: they are short.

### Then, in the app

Follow **Get started** on the dashboard:
1. **Set up the AI tutor**: in **Settings → Which AI answers**, paste an Anthropic API key (from https://console.anthropic.com/) or choose a free local model. The lessons and exercises work without any AI.
2. Tell the tutor about you, take the **placement test**, set your **study plan**, and open the first lesson. After that, open **Today** each day.

Already cloned the repo? Double-click `start.cmd` (Windows) or `start.command` (Mac), or run `./run.sh`. Details, manual setup and every setting: [docs/setup.md](docs/setup.md).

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
