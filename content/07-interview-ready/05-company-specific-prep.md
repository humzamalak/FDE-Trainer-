# Company-specific preparation
<!-- order: 2.7 -->
<!-- minutes: 40 -->

"Forward Deployed Engineer" means different jobs at different companies. Before each application, spend 2–3 hours finding out **which kind of FDE role it is** and **what their loop tests**, then adjust your practice for the last week.

## The main kinds of FDE employer

| Kind | What the job is | What the loop usually stresses |
|---|---|---|
| **Data/ops platform companies** (the original FDE model, for example Palantir) | Deploy and adapt a large platform inside government and enterprise customers | Decomposition of vague problems, practical coding, learning fast, customer judgement |
| **AI labs and AI platform companies** | Help enterprise customers build production LLM systems on the company's models | Coding, LLM system design, evals, customer communication, sometimes a take-home |
| **AI start-ups selling to enterprises** | Be the engineer who makes each new customer successful; often build product too | Practical coding (APIs, data), a take-home or pairing exercise, ownership, speed |
| **Consultancies and partners** (for example roles built on one platform such as Palantir Foundry or Salesforce) | Deliver projects on a specific platform for clients | The platform, client delivery, sometimes certifications |

These are patterns reported by candidates and job posts, not rules. Each company changes its loop. **Always check with the recruiter**: "Can you tell me the stages and what each one tests?" Recruiters usually answer, and it is not a strange question.

## Research checklist

:::checklist Before each application
- [ ] Read the job post twice; list the 5 skills it asks for and map each to my evidence (a project, a work example)
- [ ] Read the company's engineering blog, docs or customer stories; know 2 real customers and what they use the product for
- [ ] Used the product (free tier, demo, public docs) and wrote 3 observations or questions
- [ ] Found the interview stages (recruiter, the company careers page, candidate reports) and confirmed them with the recruiter
- [ ] Prepared "why this company" in 3 specific sentences (not "AI is exciting")
- [ ] Chose the portfolio project closest to their customers for the deep dive
- [ ] Did one mock of each round type they use, in the last week
- [ ] Prepared 5 questions for interviewers (see below)
:::

## Questions to ask them

- "What does a typical first 3 months look like for an FDE here?"
- "How is the time split between customer sites, remote work and building product?"
- "How much travel, and how much on-call?"
- "How do FDE learnings get back into the product?"
- "What separates an FDE who does well here from one who struggles?"

## Adjust the last week

- Decomposition-heavy loop → two Decomposition mocks and one Customer case.
- LLM-heavy loop → re-do lessons 4.3–4.5 and 4.10, one System design mock on an AI system.
- Take-home → lesson 7.2, and practise a 4-hour timed build with a README.
- Platform consultancy → learn the platform's basics from its public training.

:::written Company brief
Pick a real FDE job post. Write a one-page company brief: what the company sells and to whom, what the FDE does there, the likely interview stages (and how you will confirm them), your evidence for each required skill, your "why this company", and your plan for the last week.
--- rubric ---
- Specific about the product and customers (not generic AI language)
- Maps each required skill to concrete evidence, and names honest gaps with a plan
- Says how the interview stages will be confirmed (recruiter) rather than assuming
- A focused last-week practice plan that matches the loop
--- model ---
An example of the shape, for a made-up company. Use a real job post and real facts.

**What they sell, and to whom.** A platform that lets banks and insurers build document workflows with LLMs. Customers are regulated companies with 5,000 or more staff. They sell on security and audit, not on model quality.

**What the FDE does.** From the job post: works at the customer for the first 3 to 6 months, builds the first workflows, integrates with the customer's systems, and reports product gaps to engineering.

**Interview stages.** I expect: recruiter call, coding, a customer case, a system design round, behavioural. I do not know this. I will ask the recruiter in the first call: "Which rounds are there, and what does each one test?"

**Evidence for each skill.**

| They ask for | My evidence | Gap and plan |
|---|---|---|
| Python in production | Project 2, with tests and CI | none |
| Customer-facing work | Three years of user support | no sales experience: say so |
| LLM systems | Project 1, with evals | no fine-tuning: read their blog post |
| Regulated environments | Worked with restricted data | no banking: learn the main rules |

**Why this company.** They treat deployment as the product. Their public post about a failed rollout matches my experience.

**Last week.** Day 1 and 2: two coding mocks. Day 3: a customer case mock in a bank scenario. Day 4: a system design mock on audit and permissions. Day 5: deep-dive practice, aloud. Day 6: read their documentation and build a small workflow. Day 7: rest.
:::

:::cards Company prep
Name the four main kinds of FDE employer. :: Data/ops platform companies, AI labs and AI platforms, AI start-ups selling to enterprises, consultancies and partners.
What do you ask the recruiter about the loop? :: "Can you tell me the stages and what each one tests?"
How do you map a job post to your evidence? :: List the 5 skills it asks for and match each to a project or work example.
What makes a good "why this company" answer? :: Three specific sentences about its product or customers, not "AI is exciting".
Give three good questions to ask interviewers. :: What do the first 3 months look like? How is time split between customer sites and product? What separates FDEs who do well?
How do you adjust the last week for an LLM-heavy loop? :: Re-do the LLM lessons and do one system design mock on an AI system.
:::
