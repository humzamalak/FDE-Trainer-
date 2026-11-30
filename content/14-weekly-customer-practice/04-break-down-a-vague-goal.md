# Break down a vague goal
<!-- minutes: 10 -->

"Improve X" is not a task. Before you solve, split the problem into parts that do not overlap, and find out which part is the largest. This is the core of the decomposition interview, and of the job.

Say your answer aloud first, with a timer. Then write it. Then compare it with the model answer and note one thing to do better next week.

:::written Late reports
A manager says: "Our monthly sales report is always late. Fix it." Do not solve it. Write: (1) the question that defines 'late', (2) the steps the report goes through, as you guess them, (3) for each step, one reason it can cause a delay, (4) what you measure first.
--- rubric ---
- Defines 'late' with a question: late against what date, by how much, how often
- Lists the steps from data to delivered report (for example: data arrives, data is cleaned, numbers are calculated, someone reviews, it is sent)
- One possible cause per step; the causes do not overlap
- Proposes to measure the time per step before choosing a fix
- Does not jump to a tool or to automation
--- model ---
1. "When is it due, when does it arrive, and has that been true for the last 6 months?"
2. Steps (my guess, to check with the team): regions send their numbers; someone combines and cleans them; the report is calculated and formatted; a manager reviews it; it is sent.
3. Possible delays:
   - Regions send late or in different formats.
   - Cleaning is manual and finds errors that go back to the regions.
   - The calculation is done by one person in a spreadsheet; if they are away, it waits.
   - The review waits for a busy manager, or brings changes.
   - Sending waits for sign-off.
4. First, for the last 3 reports, I write down the date each step started and ended. This shows where the days go.

Often the answer is a surprise: the 'slow report' is 2 days of work and 6 days of waiting for one region. Then the fix is a deadline and a template, not software.
:::
