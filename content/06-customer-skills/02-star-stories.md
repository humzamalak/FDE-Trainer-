# STAR stories and your career story
<!-- minutes: 60 -->

Behavioural questions test **ownership, judgement and how you work with people**. Answer with **STAR**:

- **S**ituation (1–2 sentences): the context.
- **T**ask (1 sentence): what *you* had to do.
- **A**ction (most of the answer): what **you** did — say "I", not "we". Include the technical detail and the decisions.
- **R**esult (1–2 sentences): numbers if possible, and what you learned.

Keep each story to about 2 minutes. Expect 2 follow-up questions on every story.

## Build a story bank of 8

| Theme | Example of a story (use your own) |
|---|---|
| Ownership / delivery | A project you built and delivered from start to finish |
| Ambiguity | A task with no clear owner or process, where you defined the approach |
| Customer/stakeholder | Onboarding a user group or customer with unusual requirements |
| Technical depth | The most complex system you built or ran, with its numbers (scale, environments, services) |
| Security/compliance | Work under security or compliance rules (an audit, a certification, sensitive data) |
| Failure / learning | Something that went wrong and what you changed (be honest) |
| Conflict / disagreement | A time you disagreed with a colleague or customer and how it resolved |
| Influence / teaching | Training, documentation or a change you persuaded other people to adopt |

## Difficult CV questions (gaps, short roles)

Interviewers may ask about a gap or a short role on your CV. **Be short, true and forward-looking.** Do not over-explain or apologise. Practise until you can say it calmly in under 45 seconds.

Structure: **fact → what you learned → evidence of the change.**

> "Early in my career I had a short role that did not work out. I learned to agree expectations in the first weeks and to ask for feedback early. Since then I have done that, for example [evidence]. Last year I took a planned career break, then did independent projects before my current role."

Adapt this to what is true for you, and ask the tutor to stress-test it. Your written answers stay on your computer (in `data/`, which git ignores).

## Questions to ask them at the end

- "What does a great first 90 days look like in this role?"
- "How do FDEs and the product team work together on customer feedback?"
- "What is the hardest deployment the team did recently?"

:::written Write your first STAR story
Write a STAR story for "Tell me about a time you owned a project from start to finish." Use a real project from your work or studies. 200–300 words. Use "I". Include at least one number.
--- rubric ---
- Clear Situation and Task in a few sentences
- Action is the largest part, in first person, with specific technical decisions and why
- Shows ownership beyond the minimum (e.g. infrastructure as code, documentation, stakeholder communication)
- Result with at least one concrete number or measurable outcome, plus a learning
- Length within 200–300 words and easy to say aloud in about 2 minutes
--- model ---
An example with made-up details, to show the shape. Your story must be your own and true.

**Situation.** At my last company, the support team answered about 300 questions a week about our internal data platform. The answers were in old wiki pages, and each answer took about 15 minutes to find.

**Task.** Nobody owned the problem. I asked my manager for 4 weeks to build a search assistant, and I owned it from the idea to the handover.

**Action.** First I sat with two support engineers for a day and wrote down 50 real questions with the correct answers. That became my test set. I built a retrieval pipeline over the wiki. My first version found the right page for 31 of the 50 questions. I read the failures: most were exact command names, so I added keyword search next to vector search, and that gave 44 of 50. I added sources to each answer, because the engineers told me they would not trust an answer without them. I wrote the deployment as code, wrote a runbook, and trained the team in two sessions. I sent the sponsor a short update each Friday.

**Result.** After 6 weeks, the median time to answer went from 15 minutes to 4, measured on 200 tickets. The team still uses it. I learned to build the test set before the system: it told me what to fix, and it gave the sponsor a number to trust.
:::

:::written Practise the hard question
Write your honest answer to: "I see a gap and some short roles on your CV. Can you tell me about those?" Keep it under 100 words.
--- rubric ---
- Short, factual and calm; no over-explaining or blaming others
- Shows learning from the short roles and gives evidence of change since
- Explains the gap briefly and positively (career break, then independent projects)
- Ends forward-looking, linking back to current strengths or the role
- Under 100 words
--- model ---
An example with made-up details. Your answer must be your own and true.

"Yes. I had two roles of under a year. In the first, the team was closed in a reorganisation. I left the second by choice: the role was maintenance only and I wanted to build. I learned to ask harder questions about the work before I join. Then I took eight months out, by choice. For the last five of them I built and shipped three projects, which are on my GitHub. That work showed me that I do my best work close to users, and that is why I am here."
:::

:::quiz
Q: In the Action part of STAR, which is better?
- [ ] "We migrated the cluster."
- [x] "I wrote the Ansible playbook, chose X because Y, and tested it on…"
> Interviewers need to know what YOU did.
:::

:::cards STAR
STAR :: Situation, Task, Action, Result. Most of the time goes on Action, in the first person.
A strong result :: A number and what changed, plus what you learned.
Ownership signal :: Say "I" for what you did and "we" for the team.
:::
