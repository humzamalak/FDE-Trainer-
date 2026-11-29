# Practice problems
<!-- minutes: 60 -->

Do one problem per day for a week. Use a 30-minute timer and talk out loud (record yourself on your phone if you can). Then submit a written summary for grading, or do the **Decomposition** mock interview, which gives you a new problem each time and pushes back like an interviewer.

A good answer covers the six steps. A great answer also:

- states assumptions out loud and moves on,
- chooses one thing to do first and defends it,
- names the data owner and the sensitivity of the data,
- has a first version measured against a control group or a baseline.

:::written Problem 1: the energy company
"An energy company gets 30,000 customer complaints a month about bills." Decompose the problem.
--- rubric ---
- Clarifies the goal (complaints per 1,000 customers? time to resolve? regulator penalties?) and the target
- Splits complaints by cause (estimated readings, price changes, payment problems, errors, unclear bills) before choosing a solution
- Names data (billing system, meter reads, complaints log with categories, call transcripts) and data quality issues
- Prioritises by size of cause and effort; a first version such as fixing the top cause (for example prompting customers for meter readings before an estimate)
- Mentions regulation, vulnerable customers and measuring against a baseline
--- model ---
**Goal.** Which number matters: complaints per 1,000 customers, time to resolve, or the cost of penalties from the regulator? I assume the target is to cut bill complaints by 30% in 12 months.

**Split by cause first.** Do not choose a solution yet.
1. Estimated readings that are wrong.
2. Price changes the customer did not expect.
3. Payment and direct debit problems.
4. Billing errors (wrong tariff, wrong meter).
5. Bills that are correct but not clear.

**Data.** The complaints log with categories (check how good the categories are: a sample of 200 read by hand), the billing system, meter readings, call transcripts.

**Prioritise.** Size of each cause against the effort to fix it. If estimated readings cause 40% of complaints, start there.

**First version.** Send customers a message to give a meter reading one week before a bill would be estimated. Run it for 10% of customers for two billing periods and compare complaints with the other 90%.

**Care.** Rules of the regulator on complaint handling. Vulnerable customers need a route to a person. Measure against a baseline, because complaints rise each winter.
:::

:::written Problem 2: the city council
"A city council wants to use AI to improve services for residents." (This is deliberately vague.) Decompose it.
--- rubric ---
- Refuses to start with AI; first narrows down which service and which outcome, and suggests how to choose (volume, pain, data availability)
- Picks one service area with a clear metric (for example housing repair requests: time to fix)
- Workflow and issue tree for that service
- Data and governance (public sector, personal data, equality impact)
- A small, measurable first version and how it could expand
--- model ---
**Do not start with AI.** "Improve services" is not a problem yet. First choose one service and one outcome.

**How to choose.** List the services with their yearly volume, the complaints and the data that exists: housing repairs, benefits claims, planning applications, missed bin collections, contact centre calls. Pick one with high volume, clear pain and usable data. Ask the sponsor which one the councillors hear about most.

**Example choice: housing repairs.** Metric: days from report to fix, and the share fixed at the first visit.

**Workflow.** The resident reports; the request is sorted; a job is booked; a contractor visits; the job is done or needs a second visit.

**Issue tree.** (1) Reports without enough detail. (2) Wrong trade or priority assigned. (3) Appointments missed. (4) Parts not on the van. (5) No status updates, so residents call again.

**Data and governance.** The repairs system, contractor records, call logs. Personal data of residents: a DPIA. An equality impact check: a new digital route must not make the service worse for people who phone.

**First version.** For one area: a guided report form (with photos) that sets the trade and priority, checked by staff. 8 weeks. Measure first-visit fixes against the other areas.

**Expand.** If it works: other areas, then the next service with the same method.
:::

:::written Problem 3: the bank's onboarding
"A bank loses 40% of business customers during account opening." Decompose it.
--- rubric ---
- Clarifies where in the funnel the 40% drop out and what "lost" means
- Splits by funnel step (application form, documents, identity and anti-money-laundering checks, waiting time, approval)
- Data: funnel events with timestamps, case notes, reasons for rejection
- First version targets the biggest drop-off step (for example document checklist and status updates, or faster review queue), measured with an A/B test or a pilot group
- Risks: regulatory checks cannot be skipped; fairness
--- model ---
**Clarify.** 40% of what: applications started, or submitted? What does "lost" mean: the customer stopped, or the bank rejected them? Over what period? What is the target?

**Split by funnel step.**
1. The application form (length, questions people cannot answer).
2. Documents (which ones, upload problems).
3. Identity and anti-money-laundering checks.
4. Waiting for review.
5. The decision and account set-up.

**Data.** Funnel events with time stamps for each application, so I can see the step and the waiting time where people stop. Case notes. Rejection reasons. Calls to support during onboarding.

**Choose with evidence.** Start with the step that has the largest drop. Example: if most customers stop after the document request, the causes can be an unclear list of documents or no news for days.

**First version.** A document checklist that fits the company type, shown before the customer starts, and status messages during the review. Test it on half of new applications for 6 weeks (an A/B test). Measure completion rate and days to open.

**Risks.** The legal checks cannot be shortened or skipped: speed comes from the waiting time and the rework, not from fewer checks. Fairness: check that completion improves for all company types, for example sole traders. Some loss is correct: applicants the bank must reject.
:::

:::written Problem 4: the logistics firm
"Deliveries in our van fleet are late 15% of the time." Decompose it.
--- rubric ---
- Defines late (against the promised slot? by how much?) and the target
- Splits by cause along the journey (loading at depot, route planning, traffic, failed delivery attempts, driver availability)
- Data: telematics/GPS, delivery scans, route plans, customer availability
- Chooses a first part with evidence and a small pilot (one depot), with a control group
- Risks: driver adoption, data quality, safety (do not push drivers to drive faster)
--- model ---
**Define late.** Late against the promised time slot? By how many minutes? Does a failed delivery count? What is the target: 15% down to 8%?

**Split along the journey.**
1. Loading at the depot starts or ends late.
2. Route plans that cannot be done in the time.
3. Traffic and road works.
4. Failed attempts: the customer is not there, or the address is wrong.
5. Not enough drivers or vans on the day.

**Data.** GPS from the vans, delivery scans with time stamps, the planned routes, depot departure times, failed-delivery reasons.

**Find the largest cause.** For each late delivery in the last 3 months, compare plan and actual at each step. Example result: half of the late deliveries are on routes that left the depot more than 20 minutes late.

**First version.** At one depot: change the loading order and the start times so that vans leave on time. 6 weeks. Compare the late rate with a similar depot (the control).

**Risks.** Drivers do not trust the change: include two drivers in the design. The data has gaps: check scan times against GPS. Safety: never set a target that pushes drivers to drive faster; fix the plan, not the driver.
:::

:::cards Great answers
Four things that make a decomposition answer great :: State assumptions and move on, pick one first thing and defend it, name data owner and sensitivity, measure against a baseline.
How do you practise a problem? :: One per day, 30-minute timer, talk out loud and record yourself if you can.
First move for a vague brief like 'use AI to improve council services' :: Do not start with AI: narrow to one service and outcome, chosen by volume, pain and data.
Before solving bill complaints, what do you split first? :: Complaints by cause: estimated readings, price changes, payment problems, errors, unclear bills.
A bank loses 40% of customers in onboarding. What do you find first? :: Where in the funnel they drop out, using funnel events with timestamps.
A safety risk to name when fixing late deliveries :: Do not push drivers to drive faster.
:::
