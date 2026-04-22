# SIGNAL - Schedule Intelligence and Guidance for Noticing At-Risk Lines

**Challenge 6: Delivery Confidence**

---

## What is it?

A Python script that reads raw schedule and capacity CSVs and outputs two enhanced datasets ready for Power BI - no infrastructure, no setup, no servers. Run it once, get actionable intelligence.

## What does it do?

- **Risk scores every task** (0–100) using a weighted composite of baseline drift, commitment status, and schedule float
- **Detects invisible problems** - tasks sliding 3+ consecutive periods that nobody is watching
- **Classifies programmes** as STABLE, OPTIMIST, REALIST, or CHAOTIC based on their planning vs. delivery gap
- **Runs K-Means clustering** to discover natural risk groups and pressure profiles the rules might miss
- **Calculates exactly how many people** each overloaded work centre needs, and what utilisation would look like after

## What did we find?

| Insight | Detail |
|---------|--------|
| 24 of 68 tasks are CRITICAL right now | Over a third of active work needs immediate attention |
| 25 of 26 COMM tasks are at risk | Almost every committed promise is in danger |
| 17 of 20 work centres have sustained pressure | This is structural, not a spike |
| 11 extra people needed across the business | Adding them drops utilisation from 115% to 91% |
| Programmes 2 & 3 are CHAOTIC | Large unpredictable forecast swings - planning process needs review |

## Why this approach?

- **CSV in, CSV out** - works with data teams already have, outputs to tools they already use
- **Plain English** - every metric, category, and recommendation is written for people who are NOT data scientists
- **Hybrid ML** - rules for explainability, clustering for discovery. Best of both.
- **10 seconds to run** - no training, no deployment, no maintenance

Full technical details in the README.

*SIGNAL: See the problem before it becomes a crisis.*
