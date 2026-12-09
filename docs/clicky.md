# Clicky: the tutor next to your cursor (Windows, optional)

Clicky is a small program that sits next to your mouse cursor on the whole screen. You hold a hotkey and ask a question out loud. It takes a screenshot, answers aloud and flies to the thing it talks about. It works in every program: this app, your editor, a terminal.

FDE Trainer uses the open-source Windows port [Bitshank-2338/clicky-windows](https://github.com/Bitshank-2338/clicky-windows) (MIT licence), a port of [farzaa/clicky](https://github.com/farzaa/clicky). It is a separate program by other people: read its README before you install it.

## What the app adds

Clicky alone only knows what it sees in the screenshot. Connected to the app, it is the course tutor:

- It follows the tutor's rules: the smallest useful hint first, and no full solution unless you ask.
- It knows your learner profile (`learner_profile.md`).
- It knows the lesson you have open, also the parts that are not on the screen.
- It knows the exercise you last worked on: the task, all of your code and the last result.

This happens when the app's browser tab is the window in front (or Clicky's own panel, for a typed question, within 15 minutes of study in the app). In any other program Clicky works as normal.

## Install

You need Windows 10 or 11, Python 3.11, 3.12 or 3.14 (not 3.15), a microphone, and the local model set up ([Setup](setup.md#local-model-ollama)). The model must be able to read images: `ollama show <model>` lists `vision`. `gemma4:12b` can.

Put Clicky in a folder named `clicky-windows` next to the `fde-trainer` folder:

```powershell
git clone https://github.com/Bitshank-2338/clicky-windows.git ..\clicky-windows
cd ..\clicky-windows
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt pywhispercpp
```

A different folder works too: set `CLICKY_PATH` in the app's `.env`.

## Use

1. Start the app. Open **Settings → Clicky (desktop buddy)** and click **Start Clicky**. To start it with the app every time, set `CLICKY_AUTOSTART=on` in `.env`.
2. A blue triangle follows your cursor. Hold **Ctrl + Win**, ask your question, and release. **Esc** stops a reply.
3. Ask about what you are doing: "Why does my test fail?", "Where do I click to check my code?", "What does this lesson say about slicing?"

The Settings card shows whether Clicky is connected and whether a question in the last 15 minutes got the tutor's rules.

## How it works

Clicky asks a local model through Ollama's API. The app gives Clicky its own address as the Ollama address (`http://127.0.0.1:8765/clicky`), so every question passes through the app (`server/clicky.py`):

- The page tells the server what you are studying, every few seconds when it changes (`static/js/clicky.js`).
- For a chat request whose active window is the app, the server adds the rules, your profile, your code and the matching sections of the lesson to Clicky's instructions, sized to fit the model's window. Then it sends the request to Ollama and streams the answer back.
- Other requests (the list of models, Clicky's pointing helper, questions about other windows) pass through unchanged. Requests to download models are refused.

Before the app starts Clicky, it makes sure Ollama answers, and starts Ollama if it is installed but stopped. While Clicky runs, the app also starts Ollama again if it stops (for example after an Ollama update). This matters: Clicky has the app's address as its `OLLAMA_HOST`, and an Ollama that Clicky starts gets that address too. Ollama then tries to listen on the app's port, cannot, and stops.

When the app starts Clicky, it writes five settings to `.env.local` in Clicky's folder (the model, the address, the context size) and keeps the other lines of that file. Clicky started by the app closes when the app closes. If the app's window is closed without stopping the server, Clicky stays open; the next start of the app replaces it.

The app does not give Clicky its API keys. This matters: with an Anthropic key, Clicky sends screenshots to Claude to find things on the screen.

## Privacy and limits

- Clicky takes a screenshot only when you press the hotkey. With these settings the screenshot and your voice go to the model on your own computer. This is the Clicky project's design; the FDE Trainer authors did not write or audit that program.
- If you add an API key in Clicky's own settings, Clicky talks to that provider directly and the app's bridge is not used: Clicky then does not know your lesson.
- A model small enough for a 10 GB graphics card reads screenshots less exactly than a large model, so the pointer can land beside the target.
- One model answers both the app and Clicky. While it answers one, the other waits.
- Windows only. On macOS or Linux, use the tutor panel in the app, which also points and talks.

## Troubleshooting

| Problem | Fix |
|---|---|
| Settings says "Clicky is not installed" | The folder must contain `main.py`. Check the folder name or `CLICKY_PATH` |
| "Thinking…" for a long time | The first question loads the model. Close programs that use the graphics card |
| Clicky answers but does not know the lesson | The app's tab must be the window in front, and Clicky must be started from the app (so it uses the app's address) |
| Clicky or the app says Ollama is missing, but it is installed | An Ollama that Clicky started can try to use the app's port (8765) and stop again and again. Quit Ollama from the tray icon and start it from the Start menu. The app now starts Ollama itself before it starts Clicky, so this does not happen again |
| Clicky cannot reach the model after you close the app | It asks through the app. Start the app, or delete the `OLLAMA_HOST` line from `.env.local` in Clicky's folder |
