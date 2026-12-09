# Troubleshooting


| Problem | Fix |
|---|---|
| "Windows protected your PC" when you run the installer | The installer is not signed. Click **More info**, then **Run anyway** |
| The installed app says "Cannot start on port 8765" | Another program uses that port (often a second copy started from the source code with `start.cmd`). Close it and start FDE Trainer again |
| `run.ps1 cannot be loaded because running scripts is disabled` | Use `powershell -ExecutionPolicy Bypass -File .\run.ps1` |
| `python` is not recognised, or the Microsoft Store opens | Reinstall Python from python.org and select "Add python.exe to PATH". Then open a new window and run `start.cmd` again. If it still fails: Settings → Apps → Advanced app settings → App execution aliases, and turn off the two "python" items |
| The page shows "The AI tutor is off" | Open **Settings → Which AI answers**. Paste an API key, or choose a local model. The Status column says what is missing |
| "Local model error: cannot reach Ollama" | The app starts an installed Ollama by itself when a feature uses the local model; give it a few seconds. If it still fails, start Ollama from the Start menu (it has an icon in the system tray), then ask again |
| Ollama is installed, but Clicky says it is not found, and Ollama's log (`%LOCALAPPDATA%\Ollama\server.log`) says `bind: Only one usage of each socket address` | An Ollama started with Clicky's settings tried to use the app's port. Quit Ollama from its tray icon, start it again from the Start menu, then start the app. The app now starts Ollama itself, on Ollama's own address, so this does not happen again |
| The local tutor is very slow (a few words per second) | Another program is using the graphics card. Close games, 3D tools and animated wallpapers. A model that does not fit the card's memory is slow too: choose a smaller one in Settings |
| The local tutor forgets the start of a long chat | A local model sees less text at once. Click **Clear** in the tutor when you change topic |
| No microphone button in the tutor | Install the speech package (Setup, Voice), check **Settings → Options**, and allow the microphone for the page in the browser |
| Clicky does not start, or does not know the lesson | See [Clicky, Troubleshooting](clicky.md#troubleshooting) |
| Tutor says "The API key was rejected" | The key is wrong or deleted. Create a new key and paste it again, with no spaces or quotes |
| Tutor says "API error" | Check your internet connection and your Anthropic credit balance. A `429` error means rate limit: wait and try again |
| The page says "The app server is not answering" | The terminal window from `start.cmd` is closed or crashed. Double-click `start.cmd`. The page retries by itself |
| "Error 403 … Reload the page" | The app restarted, so the page's token is old. Press F5 |
| AI features say "Monthly budget reached" | Raise `MONTHLY_BUDGET_USD` in `.env` and restart the app |
| "Loading Python…" never finishes | Pyodide is bundled in `static/vendor/pyodide`. Check that the folder exists (run `git pull`), then reload the page with `Ctrl+F5` |
| "New exercise" says "Could not make a working exercise" | The model's exercise failed the automatic checks 3 times. Click again; try *Easier* |
| "Time limit (8s) reached" | Your code has an infinite loop (often a `while` loop whose condition never changes) |
| `address already in use` / port 8765 busy | The app is already running in another window, or change the port: `python -m uvicorn server.app:app --port 8766` |
| Package errors after a Python upgrade | Delete the `.venv` folder and run `run.ps1` again |
| You want to reset all progress | Stop the app, delete `data\progress.json` (and `data\chats.json` for tutor chats), and clear the browser's local storage for 127.0.0.1:8765 (F12 → Application → Local Storage → Clear). Otherwise the browser copy restores it |
| Every file shows as changed in `git status` on Windows | Line endings. Run `git config core.autocrlf true`, then `git add --renormalize .` |
