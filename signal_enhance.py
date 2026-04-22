"""
+============================================================================+
|  SIGNAL - Schedule Intelligence and Guidance for Noticing At-Risk Lines    |
|  Data Enhancement Script                                                    |
|                                                                              |
|  Project:Hack 27 - Challenge 6: Delivery Confidence                         |
|  Rolls-Royce, Derby | April 22-23 2026                                      |
|                                                                              |
|  This script reads raw activity and capacity CSVs, calculates key risk       |
|  metrics, and exports two enhanced CSVs ready for Power BI dashboarding.     |
+============================================================================+
"""

import pandas as pd
import numpy as np
import math
import os
import sys
from datetime import datetime
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

# ---------------------------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------------------------

# Input file paths (adjust if your filenames differ)
ACTIVITY_FILE = "activity_data_synthetic_generic.csv"
CAPACITY_FILE = "capacity_data_synthetic_generic.csv"

# Output file paths
ACTIVITY_OUTPUT = "activity_data_ENHANCED.csv"
CAPACITY_OUTPUT = "capacity_data_ENHANCED.csv"

# Working hours per person per month (used to convert hours to headcount)
HOURS_PER_PERSON_PER_MONTH = 160

# ---------------------------------------------------------------------------
# HELPER FUNCTIONS
# ---------------------------------------------------------------------------

def print_banner(text: str) -> None:
    """Print a visible step banner to track progress."""
    width = 70
    print()
    print("=" * width)
    print(f"  >>  {text}")
    print("=" * width)


def print_step(text: str) -> None:
    """Print a sub-step message."""
    print(f"  [OK]  {text}")


def safe_parse_dates(series: pd.Series) -> pd.Series:
    """
    Parse a column of dates robustly.
    Tries standard ISO format first (YYYY-MM-DD), then falls back to
    flexible parsing. Returns NaT for anything unparseable.
    """
    return pd.to_datetime(series, errors="coerce", dayfirst=False)


def parse_snapshot_order(snapshot_series: pd.Series) -> pd.Series:
    """
    Convert Snapshot AP values like '2030-P01', '2030-P02' into a sortable
    integer so we can order snapshots chronologically.
    Format: 2030-P01 -> 203001, 2030-P12 -> 203012
    Falls back to string sort if format is unexpected.
    """
    def _to_sort_key(val):
        try:
            val_str = str(val).strip()
            # Handle format like '2030-P01'
            if "-P" in val_str:
                parts = val_str.split("-P")
                year = int(parts[0])
                period = int(parts[1])
                return year * 100 + period
            # Handle format like 'AP01'
            elif val_str.upper().startswith("AP"):
                return int(val_str[2:])
            else:
                # Try parsing as a date
                return int(pd.to_datetime(val_str).strftime("%Y%m"))
        except Exception:
            return 0

    return snapshot_series.apply(_to_sort_key)


# =============================================================================
# STEP 1: LOAD DATA
# =============================================================================

print_banner("STEP 1: Loading raw CSV data")

# Determine base directory (same folder as this script, or current directory)
base_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in dir() else os.getcwd()

activity_path = os.path.join(base_dir, ACTIVITY_FILE)
capacity_path = os.path.join(base_dir, CAPACITY_FILE)

# Verify files exist
for fpath, label in [(activity_path, "Activity"), (capacity_path, "Capacity")]:
    if not os.path.isfile(fpath):
        print(f"  [ERROR]  {label} file not found at: {fpath}")
        sys.exit(1)

activity = pd.read_csv(activity_path)
capacity = pd.read_csv(capacity_path)

print_step(f"Activity data loaded: {activity.shape[0]} rows x {activity.shape[1]} columns")
print_step(f"Capacity data loaded: {capacity.shape[0]} rows x {capacity.shape[1]} columns")
print_step(f"Unique Activity IDs: {activity['Activity ID'].nunique()}")
print_step(f"Snapshot periods: {sorted(activity['Snapshot AP'].unique())}")
print_step(f"Programmes: {sorted(activity['P6 Level 2 Org'].unique())}")
print_step(f"Work Centres: {capacity['Work Centre Code'].nunique()}")


# =============================================================================
# STEP 2: PARSE DATES AND SORT
# =============================================================================

print_banner("STEP 2: Parsing dates and sorting by Activity ID + Snapshot")

# Parse all date columns
date_columns = [
    "Baseline Finish Date",
    "Forecast Finish Date",
    "Forecast Finish Date Live Date",
    "Actual Finish Date Live Date",
]

for col in date_columns:
    if col in activity.columns:
        activity[col] = safe_parse_dates(activity[col])
        valid_count = activity[col].notna().sum()
        print_step(f"Parsed '{col}': {valid_count} valid dates out of {len(activity)}")

# Create a sort key for Snapshot AP so we process in chronological order
activity["_snapshot_order"] = parse_snapshot_order(activity["Snapshot AP"])
capacity["_snapshot_order"] = parse_snapshot_order(capacity["Snapshot AP"])

# Sort activity data: by Activity ID first, then by snapshot period
# This is CRITICAL -- all time-series calculations depend on correct ordering
activity = activity.sort_values(["Activity ID", "_snapshot_order"]).reset_index(drop=True)
capacity = capacity.sort_values(["Work Centre Code", "_snapshot_order"]).reset_index(drop=True)

print_step("Data sorted chronologically by Activity ID and Snapshot AP")

# Fill missing numeric values with 0 for safety
numeric_fill_cols = [
    "Remaining Hours", "Total Float Live", "Achieved On Time",
    "Forecast On Time", "At Risk", "Miss - Delivered",
    "Miss - Outstanding", "Deleted"
]
for col in numeric_fill_cols:
    if col in activity.columns:
        activity[col] = pd.to_numeric(activity[col], errors="coerce").fillna(0)

print_step("Missing numeric values filled with 0")


# =============================================================================
# STEP 3: CALCULATE -- Days From Baseline
# =============================================================================

print_banner("STEP 3: Calculating Days From Baseline")

# Days_From_Baseline = Forecast Finish Date Live Date - Baseline Finish Date
# Positive means the task is slipping LATER than originally promised
# Negative means it's AHEAD of schedule
# This is THE single most important metric -- how far has the promise drifted?

activity["Days_From_Baseline"] = (
    activity["Forecast Finish Date Live Date"] - activity["Baseline Finish Date"]
).dt.days

# Fill NaN with 0 (if either date is missing, we can't calculate drift)
activity["Days_From_Baseline"] = activity["Days_From_Baseline"].fillna(0).astype(int)

positive = (activity["Days_From_Baseline"] > 0).sum()
negative = (activity["Days_From_Baseline"] < 0).sum()
zero = (activity["Days_From_Baseline"] == 0).sum()
print_step(f"Slipping late (positive): {positive} rows")
print_step(f"Ahead of schedule (negative): {negative} rows")
print_step(f"On baseline (zero): {zero} rows")
print_step(f"Max drift: {activity['Days_From_Baseline'].max()} days")


# =============================================================================
# STEP 4: CALCULATE -- Forecast Drift Total
# =============================================================================

print_banner("STEP 4: Calculating Forecast Drift Total (cumulative slippage)")

# For each Activity ID, measure total movement from the FIRST snapshot's
# forecast to the LATEST snapshot's forecast.
# This catches tasks where the forecast has been pushed out repeatedly
# -- each push might look small, but together they add up to a big problem.

def calc_forecast_drift(group: pd.DataFrame) -> pd.Series:
    """Calculate total drift from earliest to latest forecast for an activity."""
    forecasts = group["Forecast Finish Date"].sort_index()
    first_forecast = forecasts.iloc[0]

    # For each row, drift = current forecast minus the first forecast
    drift = (forecasts - first_forecast).dt.days.fillna(0).astype(int)
    return drift

activity["Forecast_Drift_Total"] = (
    activity.groupby("Activity ID", group_keys=False)
    .apply(calc_forecast_drift)
)

# Fallback if apply didn't align -- fill NaN with 0
activity["Forecast_Drift_Total"] = activity["Forecast_Drift_Total"].fillna(0).astype(int)

max_drift_idx = activity["Forecast_Drift_Total"].abs().idxmax()
max_drift_activity = activity.loc[max_drift_idx, "Activity ID"]
max_drift_val = activity.loc[max_drift_idx, "Forecast_Drift_Total"]
print_step(f"Largest cumulative drift: {max_drift_val} days (Activity {max_drift_activity})")


# =============================================================================
# STEP 5: CALCULATE -- Consecutive Movements
# =============================================================================

print_banner("STEP 5: Calculating Consecutive Forecast Movements")

# For each Activity ID, count how many CONSECUTIVE periods the forecast
# moved in the SAME direction (specifically: getting later).
# 3 or more consecutive upward movements is an EARLY WARNING FLAG.
# This is the "invisible problem" detector -- each individual move might
# look small, but a pattern of consistent slippage reveals systemic issues.

def calc_consecutive_movements(group: pd.DataFrame) -> pd.Series:
    """
    Count consecutive periods where forecast moved later (positive direction).
    Returns the running count of consecutive late moves at each snapshot.
    """
    forecasts = group["Forecast Finish Date"].sort_index()

    # Calculate period-over-period change in days
    changes = forecasts.diff().dt.days.fillna(0)

    # Track consecutive positive (late-moving) changes
    consecutive = pd.Series(0, index=group.index, dtype=int)
    running_count = 0

    for idx in group.index:
        if changes.loc[idx] > 0:
            # Forecast moved later -- increment the streak
            running_count += 1
        else:
            # Forecast stayed or moved earlier -- reset the streak
            running_count = 0
        consecutive.loc[idx] = running_count

    return consecutive

activity["Consecutive_Movements"] = (
    activity.groupby("Activity ID", group_keys=False)
    .apply(calc_consecutive_movements)
)

activity["Consecutive_Movements"] = activity["Consecutive_Movements"].fillna(0).astype(int)

warning_flags = (activity["Consecutive_Movements"] >= 3).sum()
print_step(f"Rows with 3+ consecutive late moves (early warning): {warning_flags}")


# =============================================================================
# STEP 6: CALCULATE -- ML Risk Score
# =============================================================================

print_banner("STEP 6: Calculating ML Risk Score (0-100)")

# ML_Risk_Score is a composite score that answers:
# "How likely is this task to miss its deadline?"
#
# Components:
#   - Days drifted from baseline (40% weight) -- bigger drift = higher risk
#   - Is COMM status (30% weight) -- committed dates are promises, missing hurts more
#   - Total Float (30% weight) -- low/negative float = no room for error
#
# COMM tasks get a 1.3x multiplier because a committed miss has real consequences
# Score is capped at 100

def calculate_risk_score(row: pd.Series) -> float:
    """
    Calculate compound risk score from 0 to 100.
    Higher = more likely to slip.
    """
    # --- Component 1: Days drift (40% weight) ---
    # Normalise: every 7 days of drift adds ~14 points (40% of max)
    # 20+ days drift = max contribution from this component
    days_drift = abs(row["Days_From_Baseline"])
    drift_score = min(days_drift / 20.0, 1.0) * 40  # max 40 points

    # --- Component 2: COMM status (30% weight) ---
    # If the task is COMM (committed/promised), the stakes are higher
    is_comm = 1 if str(row.get("RR CAF Status", "")).strip().upper() == "COMM" else 0
    # COMM tasks start with baseline risk because they carry obligation
    comm_score = is_comm * 30  # 30 points if COMM, 0 if not

    # --- Component 3: Float (30% weight) ---
    # Total Float Live: zero or negative = task is on/past critical path
    # More negative = more dangerous
    float_val = row.get("Total Float Live", 0)
    if pd.isna(float_val):
        float_val = 0
    # Normalise: float of -10 or worse = max contribution
    if float_val <= 0:
        float_score = min(abs(float_val) / 10.0, 1.0) * 30  # max 30 points
    else:
        # Positive float = some buffer exists, reduce score proportionally
        float_score = max(0, (1 - float_val / 20.0)) * 15  # max 15 points

    # Combine
    raw_score = drift_score + comm_score + float_score

    # Apply COMM multiplier: committed tasks get 1.3x because
    # breaking a commitment is worse than missing a forecast
    if is_comm and days_drift > 0:
        raw_score *= 1.3

    # Cap at 100
    return min(round(raw_score, 1), 100.0)

activity["ML_Risk_Score"] = activity.apply(calculate_risk_score, axis=1)

print_step(f"Risk score range: {activity['ML_Risk_Score'].min()} to {activity['ML_Risk_Score'].max()}")
print_step(f"Mean risk score: {activity['ML_Risk_Score'].mean():.1f}")


# =============================================================================
# STEP 7: CALCULATE -- Risk Category
# =============================================================================

print_banner("STEP 7: Assigning Risk Categories")

# Plain English risk buckets based on the ML Risk Score
# These map directly to urgency of response:
#   CRITICAL -> stop and fix now
#   HIGH     -> weekly attention needed
#   MEDIUM   -> raise at next review
#   LOW      -> routine monitoring
#   ON TRACK -> no action needed

def assign_risk_category(score: float) -> str:
    if score > 70:
        return "CRITICAL"
    elif score > 50:
        return "HIGH"
    elif score > 30:
        return "MEDIUM"
    elif score > 0:
        return "LOW"
    else:
        return "ON TRACK"

activity["Risk_Category"] = activity["ML_Risk_Score"].apply(assign_risk_category)

for cat in ["CRITICAL", "HIGH", "MEDIUM", "LOW", "ON TRACK"]:
    count = (activity["Risk_Category"] == cat).sum()
    print_step(f"  {cat}: {count} rows")


# =============================================================================
# STEP 8: CALCULATE -- Slip Probability
# =============================================================================

print_banner("STEP 8: Calculating Slip Probability (0-100%)")

# Slip_Probability answers: "What is the chance this task will miss its deadline?"
# This uses a rule-based hierarchy -- the most severe signal wins:
#   95% if already outstanding (past deadline and not done)
#   80% if COMM task with 3+ consecutive late moves
#   70% if drifted more than 14 days from baseline
#   60% if flagged At Risk
#   Otherwise: proportional to drift amount

def calculate_slip_probability(row: pd.Series) -> float:
    # Already past deadline and not finished -- near certain miss
    if row.get("Miss - Outstanding", 0) == 1:
        return 95.0

    is_comm = str(row.get("RR CAF Status", "")).strip().upper() == "COMM"
    consec = row.get("Consecutive_Movements", 0)
    days_drift = abs(row.get("Days_From_Baseline", 0))

    # COMM task with sustained drift pattern -- very high risk
    if consec >= 3 and is_comm:
        return 80.0

    # Large drift from baseline -- strong signal of trouble
    if days_drift > 14:
        return 70.0

    # Flagged At Risk by the source system
    if row.get("At Risk", 0) == 1:
        return 60.0

    # Scale proportionally: every day of drift adds ~3.5% probability
    # (14 days -> ~49%, which smoothly connects to the 50% threshold above)
    scaled = min(days_drift * 3.5, 100)
    return round(scaled, 1)

activity["Slip_Probability"] = activity.apply(calculate_slip_probability, axis=1)

# Cap at 100%
activity["Slip_Probability"] = activity["Slip_Probability"].clip(upper=100)

high_slip = (activity["Slip_Probability"] >= 70).sum()
print_step(f"Tasks with >=70% slip probability: {high_slip}")


# =============================================================================
# STEP 9: CALCULATE -- Programme Archetype
# =============================================================================

print_banner("STEP 9: Classifying Programme Archetypes")

# This answers the Project Manager persona question:
# "Is my programme planning realistically or drifting over time?"
#
# Archetypes:
#   OPTIMIST -> consistently forecasts on time but delivers late
#               (the team thinks they'll make it, but never does)
#   REALIST  -> forecasts move but stabilise before deadline
#               (the team adjusts and meets revised targets)
#   STABLE   -> minimal drift, high on-time delivery rate
#               (steady, reliable execution)
#   CHAOTIC  -> constant large forecast movements both ways
#               (unpredictable -- could go either way every period)

def classify_programme(group: pd.DataFrame) -> str:
    """Classify a programme's planning behaviour based on its activity data."""
    # Calculate key indicators for the programme
    avg_forecast_on_time = group["Forecast On Time"].mean()
    avg_achieved_on_time = group["Achieved On Time"].mean()
    avg_drift = group["Days_From_Baseline"].abs().mean()

    # Calculate forecast volatility -- std dev of drift across all tasks
    drift_std = group["Forecast_Drift_Total"].std()
    if pd.isna(drift_std):
        drift_std = 0

    # STABLE: minimal drift (avg < 5 days) AND high on-time achievement
    if avg_drift < 5 and avg_achieved_on_time > 0.7:
        return "STABLE"

    # OPTIMIST: forecasts say on-time, but actual delivery says late
    # High forecast-on-time rate but low actual-on-time rate
    if avg_forecast_on_time > 0.5 and avg_achieved_on_time < 0.3:
        return "OPTIMIST"

    # CHAOTIC: high variability in forecast movements
    # Large standard deviation in drift AND large average drift
    if drift_std > 10 and avg_drift > 10:
        return "CHAOTIC"

    # REALIST: everything else -- forecasts do move, but outcomes are reasonable
    return "REALIST"

# Classify each programme
programme_archetypes = (
    activity.groupby("P6 Level 2 Org")
    .apply(classify_programme)
    .reset_index()
)
programme_archetypes.columns = ["P6 Level 2 Org", "Programme_Archetype"]

# Merge back to every row so Power BI can filter/slice by archetype
activity = activity.merge(programme_archetypes, on="P6 Level 2 Org", how="left")

print_step("Programme archetypes assigned:")
for _, row in programme_archetypes.iterrows():
    print_step(f"  {row['P6 Level 2 Org']}: {row['Programme_Archetype']}")


# =============================================================================
# STEP 10: CALCULATE -- Traffic Light
# =============================================================================

print_banner("STEP 10: Assigning Traffic Light Status (RED / AMBER / GREEN)")

# Traffic lights are the fastest visual signal for senior leaders.
# One glance tells you: do I need to worry about this?
#
# RED   = needs immediate attention (critical risk or already overdue)
# AMBER = needs watching closely (high risk or showing drift pattern)
# GREEN = on track, no action needed

def assign_traffic_light(row: pd.Series) -> str:
    if row["Risk_Category"] == "CRITICAL" or row.get("Miss - Outstanding", 0) == 1:
        return "RED"
    elif row["Risk_Category"] == "HIGH" or row.get("Consecutive_Movements", 0) >= 2:
        return "AMBER"
    else:
        return "GREEN"

activity["Traffic_Light"] = activity.apply(assign_traffic_light, axis=1)

for light in ["RED", "AMBER", "GREEN"]:
    count = (activity["Traffic_Light"] == light).sum()
    print_step(f"  {light}: {count} rows")


# =============================================================================
# STEP 11: CALCULATE -- Recommended Action
# =============================================================================

print_banner("STEP 11: Generating Recommended Actions")

# Plain English recommendations that project managers can act on immediately.
# No jargon -- just clear instructions on what to do next.

action_map = {
    "CRITICAL":  "Immediate escalation - review resources and recovery plan now",
    "HIGH":      "Weekly monitoring - identify and remove blockers this week",
    "MEDIUM":    "Flag for next programme review meeting",
    "LOW":       "Monitor at monthly cadence",
    "ON TRACK":  "No action needed - continue as planned",
}

activity["Recommended_Action"] = activity["Risk_Category"].map(action_map)

print_step("Recommended actions assigned based on risk category")


# =============================================================================
# STEP 12: CAPACITY -- Pressure Status
# =============================================================================

print_banner("STEP 12: Calculating Capacity Pressure Status")

# This answers the Work Centre Lead persona question:
# "Where are demand and capacity out of balance?"
#
# Utilisation > 1.0 means the team has more work than capacity
# We grade severity so leaders know which teams need help NOW

def assign_pressure_status(util: float) -> str:
    if util > 1.05:
        return "CRITICAL"     # > 105% utilised -- overloaded, work will slip
    elif util > 0.95:
        return "HIGH"         # 95-105% -- at the edge, no margin for surprises
    elif util > 0.85:
        return "MODERATE"     # 85-95% -- busy but manageable
    else:
        return "HEALTHY"      # <= 85% -- comfortable headroom

capacity["Pressure_Status"] = capacity["Utilisation"].apply(assign_pressure_status)

for status in ["CRITICAL", "HIGH", "MODERATE", "HEALTHY"]:
    count = (capacity["Pressure_Status"] == status).sum()
    print_step(f"  {status}: {count} rows")


# =============================================================================
# STEP 13: CAPACITY -- Hours Short and People Needed
# =============================================================================

print_banner("STEP 13: Calculating Hours Short and People Needed")

# Hours_Short: the exact GAP in hours when demand exceeds capacity
# If demand <= capacity, the gap is zero (no shortage)

capacity["Hours_Short"] = (
    capacity["Forecast Demand Hrs"] - capacity["Forecast Capacity Hrs"]
).clip(lower=0)

# People_Needed: how many additional people would close the gap?
# 160 hours = approximately one full-time person for one month
# Round UP because you can't hire half a person
capacity["People_Needed"] = capacity["Hours_Short"].apply(
    lambda hrs: math.ceil(hrs / HOURS_PER_PERSON_PER_MONTH)
)

total_hours_short = capacity["Hours_Short"].sum()
total_people = capacity["People_Needed"].sum()
print_step(f"Total hours short across all work centres: {total_hours_short:.0f}")
print_step(f"Total additional people needed: {total_people}")


# =============================================================================
# STEP 14: CAPACITY -- Sustained Pressure
# =============================================================================

print_banner("STEP 14: Detecting Sustained Pressure (chronic overload)")

# Sustained_Pressure tells the difference between a temporary spike and
# a chronic problem. If a work centre has been above 95% utilisation for
# 3 or more consecutive periods, this is a structural issue -- not a one-off.

def calc_sustained_pressure(group: pd.DataFrame) -> pd.Series:
    """Track consecutive periods above 95% utilisation for a work centre."""
    result = pd.Series(False, index=group.index, dtype=bool)
    consecutive = 0

    for idx in group.index:
        if group.loc[idx, "Utilisation"] > 0.95:
            consecutive += 1
        else:
            consecutive = 0
        # Mark current and all subsequent rows if we've hit 3+ consecutive
        if consecutive >= 3:
            result.loc[idx] = True

    # If any period hit 3+, backfill the entire group so the whole
    # work centre gets flagged (useful for Power BI filtering)
    if result.any():
        result[:] = True

    return result

capacity["Sustained_Pressure"] = (
    capacity.groupby("Work Centre Code", group_keys=False)
    .apply(calc_sustained_pressure)
)

sustained_centres = capacity[capacity["Sustained_Pressure"]]["Work Centre Code"].unique()
print_step(f"Work centres with sustained pressure: {len(sustained_centres)}")
for wc in sustained_centres:
    print_step(f"  [!] {wc}")


# =============================================================================
# STEP 15: CAPACITY -- Utilisation Trend
# =============================================================================

print_banner("STEP 15: Calculating Utilisation Trend")

# Is the situation getting WORSE, STABLE, or IMPROVING?
# Compares each period's utilisation to the previous period
# A change > 0.05 in either direction is considered meaningful

def calc_utilisation_trend(group: pd.DataFrame) -> pd.Series:
    """Compare utilisation to previous period for each work centre."""
    util = group["Utilisation"].sort_index()
    diff = util.diff()  # Current minus previous

    trend = pd.Series("STABLE", index=group.index)
    trend[diff > 0.05] = "WORSE"
    trend[diff < -0.05] = "IMPROVING"
    # First period has no previous -- mark as STABLE
    trend.iloc[0] = "STABLE"

    return trend

capacity["Utilisation_Trend"] = (
    capacity.groupby("Work Centre Code", group_keys=False)
    .apply(calc_utilisation_trend)
)

for trend in ["WORSE", "STABLE", "IMPROVING"]:
    count = (capacity["Utilisation_Trend"] == trend).sum()
    print_step(f"  {trend}: {count} rows")


# =============================================================================
# STEP 16: CAPACITY -- Utilisation After Resources
# =============================================================================

print_banner("STEP 16: Calculating 'What-If' Utilisation After Adding Resources")

# This powers the before/after comparison:
# "If we added the people we need, what would utilisation become?"
# This is a powerful persuasion tool for resource requests --
# it shows senior leaders the concrete impact of investment.

capacity["Utilisation_After_Resources"] = (
    capacity["Forecast Demand Hrs"] /
    (capacity["Forecast Capacity Hrs"] + capacity["People_Needed"] * HOURS_PER_PERSON_PER_MONTH)
)

# Round for readability
capacity["Utilisation_After_Resources"] = capacity["Utilisation_After_Resources"].round(3)

# Handle edge case: if capacity + extra = 0 (shouldn't happen, but be safe)
capacity["Utilisation_After_Resources"] = capacity["Utilisation_After_Resources"].replace(
    [np.inf, -np.inf], np.nan
).fillna(0)

avg_before = capacity["Utilisation"].mean()
avg_after = capacity["Utilisation_After_Resources"].mean()
print_step(f"Average utilisation BEFORE resources: {avg_before:.1%}")
print_step(f"Average utilisation AFTER resources:  {avg_after:.1%}")
print_step(f"Improvement: {(avg_before - avg_after):.1%} reduction")


# =============================================================================
# STEP 17: ML CLUSTERING -- Activity Behaviour Clusters
# =============================================================================

print_banner("STEP 17: ML Clustering -- Activity Behaviour Profiles")

# K-Means clustering finds NATURAL groupings in the data that humans might miss.
# Instead of applying fixed rules, we let the algorithm discover which tasks
# behave similarly based on their risk profile.
#
# This answers the success criteria: "Meaningful groupings or archetypes
# that show different planning and delivery styles"
#
# We cluster on 4 features that capture task health:
#   1. Days_From_Baseline  -- how far has it drifted?
#   2. Consecutive_Movements -- is it in a sustained slide?
#   3. Total Float Live -- does it have any buffer left?
#   4. ML_Risk_Score -- composite risk signal

cluster_features_act = ["Days_From_Baseline", "Consecutive_Movements",
                        "Total Float Live", "ML_Risk_Score"]

# Prepare feature matrix (fill NaN, scale to unit variance so no feature dominates)
X_act = activity[cluster_features_act].fillna(0).copy()
scaler_act = StandardScaler()
X_act_scaled = scaler_act.fit_transform(X_act)

# Use 4 clusters -- enough to be meaningful, few enough to be actionable
# A senior leader can hold 4 groups in their head during a review meeting
N_CLUSTERS_ACT = 4
kmeans_act = KMeans(n_clusters=N_CLUSTERS_ACT, random_state=42, n_init=10)
activity["_cluster_id"] = kmeans_act.fit_predict(X_act_scaled)

# Auto-label clusters with plain English names based on centroid characteristics
# We look at each cluster's average values to assign an interpretable name
cluster_labels_act = {}
centroids = pd.DataFrame(
    scaler_act.inverse_transform(kmeans_act.cluster_centers_),
    columns=cluster_features_act
)

# Sort clusters by risk score (highest risk first) and assign distinct labels
# This rank-based approach guarantees unique, meaningful names even when
# the data is skewed heavily toward one end of the risk spectrum
rank_order = centroids["ML_Risk_Score"].sort_values(ascending=False).index.tolist()
label_sequence = [
    "Drifting Critical",    # Highest risk cluster
    "Sustained Slide",      # Second highest
    "Emerging Risk",        # Third
    "Stable On Track",      # Lowest risk cluster
]

for rank, cid in enumerate(rank_order):
    cluster_labels_act[cid] = label_sequence[rank]

activity["Activity_Cluster"] = activity["_cluster_id"].map(cluster_labels_act)
activity = activity.drop(columns=["_cluster_id"])

print_step("K-Means clustering applied to activity risk profiles (k=4)")
print_step("Cluster assignments:")
for cid, label in sorted(cluster_labels_act.items()):
    count = (activity["Activity_Cluster"] == label).sum()
    c = centroids.iloc[cid]
    print_step(f"  {label:20s}: {count:4d} tasks  "
               f"(avg drift={c['Days_From_Baseline']:+.0f}d, "
               f"risk={c['ML_Risk_Score']:.0f}, "
               f"float={c['Total Float Live']:.0f})")


# =============================================================================
# STEP 18: ML CLUSTERING -- Work Centre Pressure Clusters
# =============================================================================

print_banner("STEP 18: ML Clustering -- Work Centre Pressure Profiles")

# Same approach for capacity data -- find natural pressure groupings
# across work centres. This helps identify which teams face similar
# challenges and could benefit from shared solutions.
#
# We cluster on 4 features that capture capacity health:
#   1. Utilisation -- current load level
#   2. Hours_Short -- magnitude of the gap
#   3. Capacity Variance Hrs -- structural balance
#   4. Forecast Demand Hrs -- absolute workload volume

cluster_features_cap = ["Utilisation", "Hours_Short",
                        "Capacity Variance Hrs", "Forecast Demand Hrs"]

X_cap = capacity[cluster_features_cap].fillna(0).copy()
scaler_cap = StandardScaler()
X_cap_scaled = scaler_cap.fit_transform(X_cap)

N_CLUSTERS_CAP = 3
kmeans_cap = KMeans(n_clusters=N_CLUSTERS_CAP, random_state=42, n_init=10)
capacity["_cluster_id"] = kmeans_cap.fit_predict(X_cap_scaled)

# Auto-label capacity clusters
cluster_labels_cap = {}
centroids_cap = pd.DataFrame(
    scaler_cap.inverse_transform(kmeans_cap.cluster_centers_),
    columns=cluster_features_cap
)

# Sort by utilisation (highest first) and assign distinct labels
rank_order_cap = centroids_cap["Utilisation"].sort_values(ascending=False).index.tolist()
label_sequence_cap = [
    "Severely Overloaded",   # Highest utilisation cluster
    "At Capacity Limit",     # Middle
    "Manageable Load",       # Lowest utilisation cluster
]

for rank, cid in enumerate(rank_order_cap):
    cluster_labels_cap[cid] = label_sequence_cap[rank]

capacity["Capacity_Cluster"] = capacity["_cluster_id"].map(cluster_labels_cap)
capacity = capacity.drop(columns=["_cluster_id"])

print_step("K-Means clustering applied to work centre pressure profiles (k=3)")
print_step("Cluster assignments:")
for cid, label in sorted(cluster_labels_cap.items()):
    count = (capacity["Capacity_Cluster"] == label).sum()
    c = centroids_cap.iloc[cid]
    print_step(f"  {label:22s}: {count:3d} rows  "
               f"(avg util={c['Utilisation']:.0%}, "
               f"hrs short={c['Hours_Short']:.0f})")


# =============================================================================
# STEP 19: CLEAN UP AND EXPORT
# =============================================================================

print_banner("STEP 19: Cleaning up and exporting enhanced CSV files")

# Drop internal helper columns
activity = activity.drop(columns=["_snapshot_order"], errors="ignore")
capacity = capacity.drop(columns=["_snapshot_order"], errors="ignore")

# Export
activity_out_path = os.path.join(base_dir, ACTIVITY_OUTPUT)
capacity_out_path = os.path.join(base_dir, CAPACITY_OUTPUT)

activity.to_csv(activity_out_path, index=False)
capacity.to_csv(capacity_out_path, index=False)

print_step(f"Activity enhanced -> {activity_out_path}")
print_step(f"  {activity.shape[0]} rows x {activity.shape[1]} columns")
print_step(f"Capacity enhanced -> {capacity_out_path}")
print_step(f"  {capacity.shape[0]} rows x {capacity.shape[1]} columns")


# =============================================================================
# STEP 20: FINAL SUMMARY REPORT
# =============================================================================

print()
print("+" + "=" * 70 + "+")
print("|" + "  SIGNAL -- ENHANCEMENT COMPLETE -- SUMMARY REPORT".center(70) + "|")
print("+" + "=" * 70 + "+")
print()

# -- Activity Overview -----------------------------------------------------
print("-- ACTIVITY DATA OVERVIEW -----------------------------------------")
print(f"   Total activity rows:            {activity.shape[0]}")
print(f"   Unique activities:              {activity['Activity ID'].nunique()}")
print(f"   Time periods (snapshots):       {activity['Snapshot AP'].nunique()}")
print(f"   Programmes:                     {activity['P6 Level 2 Org'].nunique()}")
print()

# -- Critical Findings -----------------------------------------------------
print("-- CRITICAL FINDINGS ----------------------------------------------")

# Latest snapshot only for point-in-time stats
latest_snap = activity["Snapshot AP"].max()
latest = activity[activity["Snapshot AP"] == latest_snap]

critical_latest = latest[latest["Risk_Category"] == "CRITICAL"]
print(f"   CRITICAL tasks (latest period): {len(critical_latest)} of {len(latest)}")

# COMM tasks at risk
comm_tasks = latest[latest["RR CAF Status"] == "COMM"]
comm_at_risk = comm_tasks[comm_tasks["ML_Risk_Score"] > 50]
print(f"   COMMITTED tasks at risk:        {len(comm_at_risk)} of {len(comm_tasks)} COMM tasks")

# Early warning flags
early_warnings = latest[latest["Consecutive_Movements"] >= 3]
print(f"   Early warning flags (3+ moves): {len(early_warnings)} tasks")

# Red traffic lights
red_lights = latest[latest["Traffic_Light"] == "RED"]
print(f"   RED traffic lights:             {len(red_lights)} tasks")

# High slip probability
high_prob = latest[latest["Slip_Probability"] >= 70]
print(f"   Slip probability >= 70%%:        {len(high_prob)} tasks")
print()

# -- Programme Archetypes --------------------------------------------------
print("-- PROGRAMME ARCHETYPES -------------------------------------------")
for _, row in programme_archetypes.iterrows():
    archetype = row["Programme_Archetype"]
    prog = row["P6 Level 2 Org"]
    explanations = {
        "STABLE":   "Reliable execution, minimal drift",
        "OPTIMIST": "Forecasts optimistically, often delivers late",
        "REALIST":  "Adjusts forecasts, meets revised targets",
        "CHAOTIC":  "Unpredictable -- large swings in forecast",
    }
    desc = explanations.get(archetype, "")
    print(f"   {prog:25s} -> {archetype:10s}  ({desc})")
print()

# -- Capacity Overview -----------------------------------------------------
print("-- CAPACITY / WORK CENTRE OVERVIEW --------------------------------")

latest_cap_snap = capacity["Snapshot AP"].max()
latest_cap = capacity[capacity["Snapshot AP"] == latest_cap_snap]

overloaded = latest_cap[latest_cap["Pressure_Status"] == "CRITICAL"]
print(f"   Work centres (total):           {latest_cap['Work Centre Code'].nunique()}")
print(f"   Overloaded (CRITICAL):          {len(overloaded)}")
print(f"   Total hours short:              {latest_cap['Hours_Short'].sum():.0f} hrs")
print(f"   Total people needed:            {latest_cap['People_Needed'].sum()}")

print()
print("   SUSTAINED PRESSURE (chronic overload -- 3+ consecutive periods):")
if len(sustained_centres) > 0:
    for wc in sustained_centres:
        wc_data = latest_cap[latest_cap["Work Centre Code"] == wc]
        if len(wc_data) > 0:
            util = wc_data["Utilisation"].values[0]
            print(f"   [!]  {wc:30s}  Utilisation: {util:.0%}")
else:
    print("   [OK]  None -- no work centres have sustained pressure")

print()
print("   OVERLOADED WORK CENTRES (latest period):")
if len(overloaded) > 0:
    for _, wc_row in overloaded.iterrows():
        wc = wc_row["Work Centre Code"]
        util = wc_row["Utilisation"]
        ppl = wc_row["People_Needed"]
        util_after = wc_row["Utilisation_After_Resources"]
        print(f"   [!]  {wc:30s}  {util:.0%} -> {util_after:.0%} with +{ppl} people")
else:
    print("   [OK]  None -- all work centres within capacity")

print()
print("=" * 72)
print("  DONE  Enhanced files saved and ready for Power BI import")
print(f"     -> {ACTIVITY_OUTPUT}")
print(f"     -> {CAPACITY_OUTPUT}")
print("=" * 72)
print()

# -- New columns added (for documentation / data dictionary) ---------------
print("-- NEW COLUMNS ADDED ----------------------------------------------")
print()
print("  ACTIVITY DATA:")
print("  +-------------------------+--------------------------------------+")
print("  | Column                  | What it means (plain English)        |")
print("  +-------------------------+--------------------------------------+")
print("  | Days_From_Baseline      | Days between promise and current    |")
print("  |                         | forecast. Positive = slipping.      |")
print("  | Forecast_Drift_Total    | Total cumulative slippage from      |")
print("  |                         | first forecast to now.              |")
print("  | Consecutive_Movements   | How many periods in a row the       |")
print("  |                         | forecast moved later. 3+ = warning. |")
print("  | ML_Risk_Score           | Composite risk score 0-100.         |")
print("  |                         | Higher = more likely to slip.       |")
print("  | Risk_Category           | CRITICAL / HIGH / MEDIUM / LOW /    |")
print("  |                         | ON TRACK                            |")
print("  | Slip_Probability        | % chance this task will miss its    |")
print("  |                         | deadline (0-100%).                  |")
print("  | Programme_Archetype     | Planning style: STABLE / OPTIMIST / |")
print("  |                         | REALIST / CHAOTIC                   |")
print("  | Traffic_Light           | RED / AMBER / GREEN -- at-a-glance  |")
print("  |                         | status for dashboards.              |")
print("  | Recommended_Action      | Plain English next step for PMs.    |")
print("  | Activity_Cluster        | ML-discovered behaviour group:      |")
print("  |                         | Drifting Critical / Sustained Slide |")
print("  |                         | / Buffer Exhausted / Emerging Risk  |")
print("  |                         | / Ahead of Plan / Stable On Track   |")
print("  +-------------------------+--------------------------------------+")
print()
print("  CAPACITY DATA:")
print("  +------------------------------+---------------------------------+")
print("  | Column                       | What it means (plain English)   |")
print("  +------------------------------+---------------------------------+")
print("  | Pressure_Status              | CRITICAL / HIGH / MODERATE /   |")
print("  |                              | HEALTHY based on utilisation.   |")
print("  | Hours_Short                  | Exact hours gap when demand >  |")
print("  |                              | capacity. 0 = no shortage.     |")
print("  | People_Needed                | Headcount to close the gap     |")
print("  |                              | (1 person = ~160 hrs/month).   |")
print("  | Sustained_Pressure           | TRUE if overloaded 3+ periods  |")
print("  |                              | in a row -- chronic problem.   |")
print("  | Utilisation_Trend            | WORSE / STABLE / IMPROVING     |")
print("  |                              | compared to previous period.   |")
print("  | Utilisation_After_Resources  | What utilisation WOULD be if   |")
print("  |                              | extra people were added.       |")
print("  | Capacity_Cluster             | ML-discovered pressure group:  |")
print("  |                              | Severely Overloaded /          |")
print("  |                              | At Capacity Limit /            |")
print("  |                              | Manageable Load                |")
print("  +------------------------------+---------------------------------+")
print()
print("  SIGNAL data enhancement complete. Good luck at the hackathon!")
print()
