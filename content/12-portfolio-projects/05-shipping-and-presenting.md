# Shipping and presenting your projects
<!-- minutes: 30 -->

A project nobody can understand in 2 minutes does not help you. This lesson turns each project into interview material.

## The README order

1. One sentence: what it does and for whom.
2. A screenshot or GIF, and a link to a 2-minute video.
3. Quick start: one command.
4. Results: the eval table or the key numbers.
5. Architecture diagram.
6. Design decisions (with alternatives and evidence).
7. Limits and what you would do next.

## A README template

Copy this into each project and replace every `<...>`. Delete a section only if it really does not apply. Use your **real** numbers, even if they are not impressive: honest numbers with a clear next step are a strong signal.

````markdown
# <Project name>

<One sentence: what it does, for whom.> For example: "Answers researchers' questions
from the public HPC documentation, with sources, and says when it does not know."

![screenshot](docs/screenshot.png)

[2-minute demo video](<link>) · ![CI](<badge link from GitHub Actions>)

## Quick start

```bash
git clone <repo url> && cd <folder>
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
cp .env.example .env                                # then add your ANTHROPIC_API_KEY
<one command that runs it>
```

## Results

| Run | Change | Answer acc. | Citation acc. | Refusal acc. | Cost / question |
|---|---|---|---|---|---|
| 1 | baseline: 500-word chunks, top 5 | <71%> | <80%> | <60%> | <$0.004> |
| 2 | <one change> | <...> | <...> | <...> | <...> |

<One sentence on what the numbers show.>

## Architecture

<A diagram (Mermaid, or an image), then 3–5 sentences on how a request flows.>

## Design decisions

- **<Decision>.** Chose <X> over <Y> because <reason>. Evidence: <eval result, or how you will measure it>.
- **<Decision>.** ...

## Limits and next steps

- <An honest limit, e.g. scanned PDFs are not read.> Next: <what you would do>.
- <...>
````

## The 2-minute demo video

Show the problem (15 s), the product working on a real example (60 s), the evals or the numbers (20 s), and one design decision (25 s). Record it with free screen-recording software. Do not edit too much: clear sound matters more than effects.

## The write-up

Write one short blog post or LinkedIn article per project: the problem, one hard decision, one number, one thing you learned. This gives recruiters something to find and gives you practice for the deep dive.

:::checklist Ship each project
- [ ] README in the order above, with real numbers
- [ ] Demo video linked at the top of the README
- [ ] CI is green and the badge is in the README
- [ ] A clean repo: no API keys in the history, no large data files, a licence
- [ ] One write-up published (blog or LinkedIn) with a link to the repo
- [ ] Practised the 5-minute presentation of this project out loud (see track 7, lesson "Project deep dive")
- [ ] Added the project to my CV with one line of impact
:::

:::quiz
Q: You find your API key in an old commit of a public repo. What do you do first?
- [ ] Delete the commit
- [x] Revoke the key in the provider's console immediately, then clean the history
> Once a key is public it must be treated as stolen. Removing it from git does not remove it from forks, caches and scanners.
:::

:::cards Shipping projects
Name the README order. :: One sentence, screenshot and video, quick start, results, architecture diagram, design decisions, limits and next steps.
How do you split the 2-minute demo video? :: Problem 15 s, product on a real example 60 s, evals or numbers 20 s, one design decision 25 s.
What goes in a project write-up? :: The problem, one hard decision, one number, and one thing you learned.
You find your API key in an old public commit. What do you do first? :: Revoke the key in the provider's console at once, then clean the history.
What makes a clean repo? :: No API keys in the history, no large data files, and a licence.
:::
