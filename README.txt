SIGNAL
Schedule Intelligence and Guidance for Noticing At-Risk Lines

Project:Hack 27 - Challenge 6: Delivery Confidence
Rolls-Royce, Derby | April 22-23 2026


================================================================================
THE PROBLEM
================================================================================

Projects often know when something has gone wrong - but they don't always know
early enough to prevent it. Dates move, pressure builds in work centres, and
committed work quietly drifts until teams are left trying to recover late in
the day.

The challenge asked us to build a practical decision-support tool that helps
planners, project managers, and leaders make better choices - before problems
become crises.


================================================================================
OUR SOLUTION
================================================================================

SIGNAL is a data enhancement engine that reads raw schedule and capacity data,
applies a combination of rule-based logic and machine learning, and outputs
enriched datasets ready for Power BI dashboarding.

It doesn't replace existing tools. It sits on top of them, turning the data
organisations already collect into early warning signals they can act on.

What SIGNAL produces:

  activity_data_ENHANCED.csv
    860 rows x 39 columns - every task enriched with risk scores, drift
    metrics, behaviour clusters, traffic lights, and plain-English
    recommended actions.

  capacity_data_ENHANCED.csv
    120 rows x 18 columns - every work centre enriched with pressure status,
    staffing gap analysis, trend tracking, and ML-discovered pressure profiles.

One script. Two files. Ready for Power BI in under 10 seconds.


================================================================================
HOW IT WORKS
================================================================================

The Pipeline:

  Raw CSVs --> Date Parsing & Sorting --> Drift Calculations --> Risk Scoring
    --> Classification & Clustering --> Recommendations --> Enhanced CSVs
    --> Power BI

Step-by-step:

  Steps 1-2:  Load data, parse dates, sort by Activity ID + Snapshot AP.
              All time-series calculations depend on correct chronological
              ordering.

  Step 3:     Calculate Days From Baseline (forecast vs. original promise).
              The single most important metric - how far has the commitment
              drifted?

  Step 4:     Calculate Forecast Drift Total (cumulative slippage over time).
              Catches death-by-a-thousand-cuts - small moves that compound
              into big problems.

  Step 5:     Detect Consecutive Movements (3+ periods moving later).
              The "invisible problem" detector - reveals sustained negative
              trends.

  Step 6:     Compute ML Risk Score (0-100, weighted composite).
              Combines drift, commitment status, and schedule float into one
              actionable number.

  Step 7:     Assign Risk Categories (CRITICAL / HIGH / MEDIUM / LOW /
              ON TRACK). Translates numeric scores into language project
              managers already use.

  Step 8:     Estimate Slip Probability (0-100%).
              Answers "what's the chance this task will miss?" in terms
              everyone understands.

  Step 9:     Classify Programme Archetypes (STABLE / OPTIMIST / REALIST /
              CHAOTIC). Reveals whether a programme plans realistically or
              consistently over-promises.

  Step 10:    Assign Traffic Lights (RED / AMBER / GREEN).
              One-glance visual status for senior leader dashboards.

  Step 11:    Generate Recommended Actions.
              Plain-English next steps - no interpretation needed.

  Steps 12-16: Calculate capacity metrics: Pressure Status, Hours Short,
              People Needed, Sustained Pressure, Utilisation Trend, What-If
              analysis. Answers "where are we overloaded and what would
              fix it?"

  Step 17:    K-Means clustering on activity risk profiles (k=4).
              Discovers natural task behaviour groups that rule-based logic
              might miss.

  Step 18:    K-Means clustering on work centre pressure profiles (k=3).
              Groups teams facing similar challenges - enables shared
              solutions.

  Steps 19-20: Export enhanced CSVs + print full summary report.
              Ready for Power BI import with no manual transformation needed.


================================================================================
ANSWERING THE FOUR PERSONAS
================================================================================

The challenge document defined four personas. Here is how SIGNAL addresses
each one directly:


1. PROJECT MANAGER
   "I want to understand whether my programme is planning realistically or
   drifting over time."

   SIGNAL's answer: Programme Archetype classification

   We classify every programme as STABLE, OPTIMIST, REALIST, or CHAOTIC based
   on the gap between what they forecast and what they deliver. An OPTIMIST
   programme consistently predicts on-time delivery but repeatedly misses -
   that's a planning culture problem, not a task-level problem. SIGNAL
   surfaces it.


2. SENIOR LEADER
   "I want a clearer picture of which parts of the business are stable, which
   are struggling, and what action is worth taking."

   SIGNAL's answer: Traffic Lights + Risk Categories + Recommended Actions

   RED/AMBER/GREEN at a glance. Risk categories that map to response urgency.
   And concrete next steps: "Immediate escalation - review resources and
   recovery plan now" vs. "Monitor at monthly cadence." No ambiguity.


3. PLANNER
   "I want to see which tasks are most likely to slip, so I can focus
   attention where it matters most."

   SIGNAL's answer: ML Risk Score + Slip Probability + Consecutive Movements

   The ML Risk Score ranks every task by danger level. Slip Probability
   translates that into a percentage. And the Consecutive Movements metric
   catches the tasks that are quietly sliding - the ones no one is watching
   because each individual move looks small.


4. WORK CENTRE LEAD
   "I want to see where demand and capacity are out of balance, so I can
   protect priority work and manage pressure."

   SIGNAL's answer: Pressure Status + People Needed + What-If Utilisation

   Every work centre gets a clear pressure status. The People Needed metric
   converts abstract hours into headcount: "You need 2 more people." And the
   What-If column shows exactly what utilisation would become if those people
   were added - a powerful persuasion tool for resource requests.


================================================================================
WHY WE CHOSE THIS APPROACH
================================================================================

Design Philosophy: Practical over Impressive

We made deliberate choices to maximise real-world usefulness over technical
showmanship:

  Python script, not a web app
    Runs anywhere Python exists. No servers, no deployment, no authentication,
    no maintenance. A planner can run this on their laptop.

  CSV output, not a database
    CSVs load directly into Power BI, Excel, Tableau - the tools teams already
    use. Zero integration friction.

  Rule-based + ML hybrid
    Rules provide explainability ("this task is CRITICAL because drift > 20
    days and it's COMM"). ML clustering discovers patterns humans miss.
    Best of both worlds.

  Plain English everywhere
    Every metric has a name that makes sense to a non-technical person. No
    acronyms, no jargon, no "p-values."

  Enhancement, not replacement
    We don't ask anyone to change their workflow. We add value on top of data
    they already collect.


Why a Composite Risk Score?

Single metrics lie. A task might have moderate drift but zero float - it's
about to become critical. Another might have large drift but plenty of buffer
- it's ugly but safe. The ML Risk Score combines three independent signals:

  - Days from Baseline (40% weight) - how far has the promise moved?
  - Commitment status (30% weight) - is this a COMM task with real consequences?
  - Schedule Float (30% weight) - does it have any buffer left?

COMM tasks receive a 1.3x multiplier because breaking a commitment to a
customer is categorically worse than missing an internal forecast.


Why K-Means Clustering?

Programme Archetypes and Risk Categories are rule-based - they're interpretable
and deterministic. But rules can only find what you're looking for.

K-Means clustering finds what you didn't think to look for. It groups tasks
and work centres by behavioural similarity, revealing natural patterns in
the data:

  Activity clusters (k=4):
    Discovered groups like "Drifting Critical", "Sustained Slide", "Emerging
    Risk", and "Stable On Track" based on drift, float, consecutive movements,
    and risk score.

  Capacity clusters (k=3):
    Discovered groups like "Severely Overloaded", "At Capacity Limit", and
    "Manageable Load" based on utilisation, hours short, variance, and demand
    volume.

These become Power BI slicers - a leader can filter the dashboard to show only
"Sustained Slide" tasks and instantly see the common characteristics.


Why Consecutive Movements Matters

This is possibly our most important metric. A task that drifts 3 days in one
period is unremarkable. A task that drifts 3 days for five consecutive periods
is a systemic problem that will continue unless someone intervenes.

Most schedule monitoring tools show point-in-time status. SIGNAL shows
trajectory. Three or more consecutive periods of late movement triggers an
early warning flag - potentially weeks before the task would show up as
critical in traditional reporting.


================================================================================
KEY FINDINGS FROM THE DATA
================================================================================

SIGNAL's analysis of the synthetic dataset revealed:

  24 of 68 tasks in the latest period are CRITICAL
    Over a third of active work is in immediate danger.

  25 of 26 COMM tasks have risk scores above 50
    Almost every committed promise is at risk.

  17 of 20 work centres have sustained pressure
    This is not a resource spike - it's a structural imbalance.

  13 work centres are overloaded right now
    65% of the workforce is running above capacity.

  11 additional people needed across the business
    Specific, actionable headcount request.

  Adding those people drops average utilisation from 115% to 91%
    Concrete before/after impact for resource conversations.

  Programmes 2 and 3 are CHAOTIC
    Unpredictable forecast behaviour - investigate planning process.

  Programmes 1, 4, and 5 are REALIST
    Forecasts move but outcomes are reasonable.


================================================================================
TECHNICAL DETAILS
================================================================================

Requirements:
  Python 3.8+
  pandas
  numpy
  scikit-learn

Running the Script:
  cd /path/to/project
  python signal_enhance.py

The script expects two files in the same directory:
  - activity_data_synthetic_generic.csv
  - capacity_data_synthetic_generic.csv

It outputs:
  - activity_data_ENHANCED.csv  (39 columns)
  - capacity_data_ENHANCED.csv  (18 columns)


New Columns - Activity Data:

  Column                  Type            Description
  ---------------------   -------------   -------------------------------------------
  Days_From_Baseline      Integer         Days between original promise and current
                                          forecast. Positive = slipping late.
  Forecast_Drift_Total    Integer         Total cumulative slippage from first
                                          forecast to latest.
  Consecutive_Movements   Integer         Count of consecutive periods where forecast
                                          moved later. 3+ = early warning.
  ML_Risk_Score           Float (0-100)   Composite risk score. Higher = more likely
                                          to slip.
  Risk_Category           String          CRITICAL / HIGH / MEDIUM / LOW / ON TRACK
  Slip_Probability        Float (0-100%)  Estimated chance this task will miss its
                                          deadline.
  Programme_Archetype     String          STABLE / OPTIMIST / REALIST / CHAOTIC -
                                          programme planning behaviour.
  Traffic_Light           String          RED / AMBER / GREEN - at-a-glance status.
  Recommended_Action      String          Plain English next step for project managers.
  Activity_Cluster        String          ML-discovered behaviour group (K-Means, k=4).


New Columns - Capacity Data:

  Column                        Type      Description
  ----------------------------  --------  -----------------------------------------
  Pressure_Status               String    CRITICAL / HIGH / MODERATE / HEALTHY based
                                          on utilisation level.
  Hours_Short                   Float     Exact hours gap when demand exceeds
                                          capacity. 0 = no shortage.
  People_Needed                 Integer   Additional headcount to close the gap
                                          (1 person = approx 160 hrs/month).
  Sustained_Pressure            Boolean   TRUE if overloaded for 3+ consecutive
                                          periods - chronic, not temporary.
  Utilisation_Trend             String    WORSE / STABLE / IMPROVING compared to
                                          previous period.
  Utilisation_After_Resources   Float     What utilisation would become if extra
                                          people were added.
  Capacity_Cluster              String    ML-discovered pressure group (K-Means, k=3).


================================================================================
COMMERCIAL APPLICATION
================================================================================

SIGNAL is designed for immediate pickup:

  1. No infrastructure required - runs on any machine with Python installed.
  2. No data format changes - reads the CSVs the organisation already produces.
  3. No training needed - output is plain English with traffic lights and
     recommended actions.
  4. Repeatable - run monthly alongside each accounting period snapshot for
     trend tracking.
  5. Extensible - new rules, new features, new clustering dimensions can be
     added without rebuilding.
  6. Power BI ready - outputs plug directly into existing BI tooling with no
     transformation.

The script could be scheduled to run automatically as part of the monthly
reporting cycle, turning raw schedule data into actionable intelligence with
zero manual effort.


================================================================================
TEAM
================================================================================

Project:Hack 27 - Challenge 6: Delivery Confidence


================================================================================

SIGNAL: See the problem before it becomes a crisis.
