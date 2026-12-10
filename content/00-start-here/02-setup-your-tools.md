# Set up your tools
<!-- minutes: 40 -->

**You do not need these tools to use this app.** The app already runs, and every exercise in it runs in your browser. Set up the tools now because real work and take-home tests use them. You do this lesson once.

At the end you have: Python 3.12 or newer, VS Code, a virtual environment that works, and Git.

Windows commands go in **PowerShell** (Start menu → type *PowerShell*). Mac commands go in **Terminal** (Spotlight → type *Terminal*).

## 0. Check the AI tutor (2 minutes)

Open **Settings → Which AI answers**. Each AI has a coloured dot:

| Dot | Meaning | What to do |
|---|---|---|
| Green | Ready | Nothing. |
| Orange | Set up, but it does not work now. Example: Ollama is not running, or the Claude Code sign-in expired. | Do the step that the text next to the dot gives. |
| Red | Not set up | Choose another AI for that feature, or set this one up. |

The lessons and exercises work without an AI. The tutor, grading and mock interviews need one green AI.

## 1. Python (10 minutes)

The app can have its own private copy of Python. That copy is only for the app. You need your own Python for your projects.

1. Check if you already have it:
   - Windows: `python --version`
   - Mac: `python3 --version`
2. If you see `Python 3.12` or newer, go to step 2 (VS Code).
3. If not, install Python from **python.org** → Downloads.
   - Windows: on the first screen of the installer, select **"Add python.exe to PATH"**.
   - Mac: open the `.pkg` file and click Continue until it is done.
4. Close the terminal, open it again, and do the check again.

If `python` on Windows opens the Microsoft Store, Python is not installed yet. Install it from python.org.

## 2. VS Code (10 minutes)

1. Install VS Code from **code.visualstudio.com**.
2. In VS Code, open **Extensions** (the four squares on the left). Install **Python** (by Microsoft). It also installs **Pylance**.
3. Make a folder for your code, for example `Documents\Code\hello` (Mac: `Documents/Code/hello`).
4. **File → Open Folder** and choose that folder.
5. Make a new file `hello.py`. Type `print("hello")`. Click the **▶** button at the top right.
6. You see `hello` in the terminal panel at the bottom.

If VS Code asks you to **Select Interpreter**, choose Python 3.12 or newer.

## 3. Virtual environments (10 minutes)

A virtual environment (venv) is a private set of packages for one project. Think of it like a separate AWS account per project: changes in one do not break another.

Windows (PowerShell):

```powershell
mkdir $HOME\Documents\Code\my-project
cd $HOME\Documents\Code\my-project
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install requests
```

Mac (Terminal):

```bash
mkdir -p ~/Documents/Code/my-project
cd ~/Documents/Code/my-project
python3 -m venv .venv
source .venv/bin/activate
pip install requests
```

When the venv is active, your prompt starts with `(.venv)`. Type `deactivate` to leave it.

If PowerShell says **"running scripts is disabled on this system"**, type this once, then activate again:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

## 4. Git (8 minutes)

1. Check if you have it: `git --version`.
2. If not: on Windows, install it from **git-scm.com** (keep the default options). On a Mac, type `xcode-select --install`.
3. Tell Git your name and email (once):

```bash
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
```

For coding practice, use this habit in your project folder:

```bash
git init                          # once per project
git checkout -b exercise/two-sum  # one branch per exercise
# write code, run tests
git add . && git commit -m "Solve two-sum with a hash map"
```

Commit small and often. Your GitHub history is part of your portfolio. The track *Engineering practice* teaches Git in more detail.

## Done when

- `python --version` (Mac: `python3 --version`) shows 3.12 or newer.
- `hello.py` runs in VS Code.
- Your prompt shows `(.venv)` after you activate the venv.
- `git --version` shows a version.

:::exercise Your first program
In Python, `print()` shows text, and `=` stores a value in a variable.

Create a variable called `greeting` that contains the text `Hello, FDE` (exactly). Then print it.
--- starter ---
# Make a variable called greeting below

--- tests ---
assert greeting == "Hello, FDE"
--- solution ---
greeting = "Hello, FDE"
print(greeting)
:::

:::quiz
Q: Why use a virtual environment?
- [ ] It makes Python run faster
- [x] It keeps each project's packages separate
- [ ] It is required to run print()
> Like separate AWS accounts: one project's packages cannot break another.

Q: In Settings, the AI you chose for the tutor has an orange dot. What does it mean?
- [ ] The AI is not set up at all
- [x] It is set up, but it does not work now (for example the sign-in expired)
- [ ] It is ready
> Orange means set up but not working now. Do the step in the text next to the dot. Red means not set up; green means ready.
:::

:::cards Tool setup
Check your Python version in PowerShell :: `python --version`. You need `Python 3.12` or newer.
What must you select when you install Python on Windows? :: **"Add python.exe to PATH"**.
What is a virtual environment (venv)? :: A private set of packages for one project, so one project cannot break another.
Create a venv in the folder `.venv` :: `python -m venv .venv`
Activate the venv in PowerShell :: `.\.venv\Scripts\Activate.ps1` (Mac: `source .venv/bin/activate`)
How do you know the venv is active? :: Your prompt starts with `(.venv)`.
Two VS Code extensions to install for Python :: **Python** (Microsoft) and **Pylance**.
A good git habit for coding practice :: One branch per exercise. Commit small and often.
PowerShell says "running scripts is disabled" when you activate a venv. What do you type once? :: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`
How do you leave a venv? :: Type `deactivate`.
:::
