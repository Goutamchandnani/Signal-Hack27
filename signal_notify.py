# -*- coding: utf-8 -*-
"""
+============================================================================+
|  SIGNAL - Notification, Escalation & Reallocation Module                   |
|                                                                              |
|  Run AFTER signal_enhance.py has generated the enhanced CSVs.               |
|                                                                              |
|  Features:                                                                   |
|    1. Microsoft Teams webhook  -- formatted Adaptive Card to a channel       |
|    2. Automated Escalation Chains -- right alert to the right person         |
|    3. Resource Reallocation Recommender -- cross-match over/under-loaded WCs |
|                                                                              |
|  Project: Hack 27 - Challenge 6: Delivery Confidence                         |
|  Rolls-Royce, Derby | April 22-23 2026                                       |
+============================================================================+

QUICK SETUP
-----------
1. Teams Webhook:
   - In Teams: channel ... > Connectors > Incoming Webhook > Create
   - Paste the URL into TEAMS_WEBHOOK_URL below  (or set env var TEAMS_WEBHOOK_URL)

2. Email Escalation (optional):
   - Fill SMTP_* settings below  (or set env vars)
   - Leave SMTP_HOST empty to skip email and print-only

3. Run:
   python signal_notify.py

   Or pass --dry-run to preview everything without sending anything.
"""

import os
import sys
import json
import math
import smtplib
import argparse
import pandas as pd
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

try:
    import urllib.request as urlreq
except ImportError:
    urlreq = None

# Force UTF-8 output on Windows so emoji in log lines don't crash
if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

# =============================================================================
# CONFIGURATION  -- edit here or set environment variables
# =============================================================================

# --- Teams ---
TEAMS_WEBHOOK_URL = os.environ.get(
    "TEAMS_WEBHOOK_URL",
    "https://default5cc65e5af77a463ab23690cb76cf4a.38.environment.api.powerplatform.com:443/powerautomate/automations/direct/workflows/8337edb037de49999cffd7d42b267aa9/triggers/manual/paths/invoke?api-version=1&sp=%2Ftriggers%2Fmanual%2Frun&sv=1.0&sig=DdkQywkm1-NPpgzvVmMGh49e_9dvpYjQLZli22Dm0X8"
)

# Optional: a direct URL to your Power BI dashboard
POWERBI_URL = os.environ.get(
    "POWERBI_URL",
    "https://app.powerbi.com/YOUR_REPORT_URL"
)

# --- SMTP email (Gmail Configuration) ---
SMTP_HOST     = "smtp.gmail.com"
SMTP_PORT     = 587
SMTP_USER     = "tvkeliyehai1@gmail.com"
SMTP_PASSWORD = "otco jdds sibx ifzl"
EMAIL_FROM    = os.environ.get("EMAIL_FROM", SMTP_USER)

# --- Escalation contact map ---
# Map severity -> (role label, email address)
# Replace with real addresses before the demo
ESCALATION_CONTACTS = {
    "CRITICAL": ("Programme Director",   os.environ.get("EMAIL_PROGRAMME_DIRECTOR", "gautamchandnani4u@gmail.com")),
    "HIGH":     ("Project Manager",      os.environ.get("EMAIL_PROJECT_MANAGER",    "250365980@aston.ac.uk")),
    "MEDIUM":   ("Planner",              os.environ.get("EMAIL_PLANNER",            "250331848@aston.ac.uk")),
    "WC_LEAD": ("Work Centre Lead",     os.environ.get("EMAIL_WC_LEAD",            "techishboy26@gmail.com")),
}

# --- Input files (must exist after running signal_enhance.py) ---
ACTIVITY_FILE  = "activity_data_ENHANCED.csv"
CAPACITY_FILE  = "capacity_data_ENHANCED.csv"

# Utilisation threshold below which a work centre is considered "available"
REALLOC_AVAILABLE_THRESHOLD = 0.85   # <= 85% utilised
REALLOC_OVERLOADED_THRESHOLD = 1.0   # >= 100% utilised (Hours_Short > 0)

# =============================================================================
# HELPERS
# =============================================================================

def banner(text: str) -> None:
    width = 70
    print()
    print("=" * width)
    print(f"  >>  {text}")
    print("=" * width)


def step(text: str) -> None:
    print(f"  [OK]  {text}")


def warn(text: str) -> None:
    print(f"  [!!]  {text}")


def load_enhanced_csvs(base_dir: str):
    act_path = os.path.join(base_dir, ACTIVITY_FILE)
    cap_path = os.path.join(base_dir, CAPACITY_FILE)
    for path, label in [(act_path, "Activity ENHANCED"), (cap_path, "Capacity ENHANCED")]:
        if not os.path.isfile(path):
            print(f"  [ERROR]  {label} file not found: {path}")
            print("           Run signal_enhance.py first.")
            sys.exit(1)
    activity = pd.read_csv(act_path)
    capacity = pd.read_csv(cap_path)
    step(f"Loaded {len(activity)} activity rows")
    step(f"Loaded {len(capacity)} capacity rows")
    return activity, capacity


def latest_snapshot(df: pd.DataFrame, col: str = "Snapshot AP") -> pd.DataFrame:
    """Return only rows from the most recent snapshot period."""
    return df[df[col] == df[col].max()].copy()


# =============================================================================
# MODULE 1 -- TEAMS WEBHOOK
# =============================================================================

def build_teams_card(summary: dict) -> dict:
    """
    Build a professional Markdown-formatted text payload for Teams.
    This ensures compatibility while looking great for a demo.
    """
    text = (
        f"### 🚨 **SIGNAL Delivery Alert** 🚨\n\n"
        f"**Snapshot Period**: `{summary['snapshot']}`\n"
        f"--- \n"
        f"🔴 **CRITICAL Tasks**: `{summary['critical']}`\n"
        f"🟠 **HIGH Risk Tasks**: `{summary['high']}`\n"
        f"🟡 **MEDIUM Risk Tasks**: `{summary['medium']}`\n"
        f"--- \n"
        f"🚥 **Red Traffic Lights**: `{summary['red_lights']}`\n"
        f"👷 **Extra Resource Needed**: `{summary['people_needed']} people`\n\n"
        f"🔗 **[Open Power BI Dashboard]({POWERBI_URL})**"
    )
    return {"text": text}


def post_teams_webhook(card: dict, dry_run: bool = False) -> bool:
    payload = json.dumps(card).encode("utf-8")
    if dry_run:
        print()
        print("  [DRY-RUN] Teams payload preview:")
        print(json.dumps(card, indent=2)[:1200], "...")
        return True

    if TEAMS_WEBHOOK_URL == "YOUR_TEAMS_WEBHOOK_URL_HERE" or not TEAMS_WEBHOOK_URL:
        warn("Teams webhook URL not configured. Set TEAMS_WEBHOOK_URL.")
        return False

    try:
        req = urlreq.Request(
            TEAMS_WEBHOOK_URL,
            data=payload,
            headers={"Content-Type": "application/json"}
        )
        with urlreq.urlopen(req, timeout=10) as resp:
            status = resp.getcode()
            if status == 200:
                step("Teams card posted successfully (HTTP 200)")
                return True
            else:
                warn(f"Teams returned HTTP {status}")
                return False
    except Exception as exc:
        warn(f"Teams POST failed: {exc}")
        return False


def run_teams_notification(activity_latest: pd.DataFrame,
                           capacity_latest: pd.DataFrame,
                           dry_run: bool = False) -> dict:
    banner("MODULE 1: Microsoft Teams Webhook")

    snapshot = activity_latest["Snapshot AP"].iloc[0] if len(activity_latest) else "Unknown"

    summary = {
        "snapshot":       snapshot,
        "critical":       int((activity_latest["Risk_Category"] == "CRITICAL").sum()),
        "high":           int((activity_latest["Risk_Category"] == "HIGH").sum()),
        "medium":         int((activity_latest["Risk_Category"] == "MEDIUM").sum()),
        "total":          len(activity_latest),
        "red_lights":     int((activity_latest["Traffic_Light"] == "RED").sum()),
        "overloaded_wcs": int((capacity_latest["Pressure_Status"] == "CRITICAL").sum()),
        "people_needed":  int(capacity_latest["People_Needed"].sum()),
    }

    step(f"Snapshot: {snapshot}")
    step(f"CRITICAL: {summary['critical']}  |  HIGH: {summary['high']}  |  MEDIUM: {summary['medium']}")
    step(f"RED traffic lights: {summary['red_lights']}")
    step(f"Overloaded work centres: {summary['overloaded_wcs']}  |  Extra people needed: {summary['people_needed']}")

    card = build_teams_card(summary)
    post_teams_webhook(card, dry_run=dry_run)
    return summary


# =============================================================================
# MODULE 2 -- AUTOMATED ESCALATION CHAINS
# =============================================================================

def build_escalation_email(severity: str, role: str, tasks: pd.DataFrame,
                            snapshot: str) -> tuple[str, str]:
    """
    Return (subject, html_body) for an escalation email.
    Each role gets a tailored format suited to their decision-making needs:
      - Programme Director : KPI dashboard (big numbers, fast scan)
      - Project Manager    : Department breakdown table
      - Planner            : Full granular task table
      - Work Centre Lead   : Action list for their tasks only
    """
    level_tag = {"CRITICAL": "[CRITICAL]", "HIGH": "[HIGH]", "MEDIUM": "[MEDIUM]", "WC_LEAD": "[ACTION REQUIRED]"}.get(severity, "")
    emoji     = {"CRITICAL": "🔴", "HIGH": "🟠", "MEDIUM": "🟡", "WC_LEAD": "⚙️"}.get(severity, "")
    colour    = {"CRITICAL": "#c00", "HIGH": "#e65c00", "MEDIUM": "#997700", "WC_LEAD": "#1a5fa8"}.get(severity, "#333")
    subject   = f"SIGNAL {level_tag} - {len(tasks)} task(s) require your team's action | {snapshot}"

    wc_col = next((c for c in ["Work_Centre", "Work Centre", "WorkCentre",
                                "Resource", "P6 Level 2 Org"] if c in tasks.columns), None)

    ts = datetime.now().strftime("%d %b %Y %H:%M")

    # ============================================================
    # TEMPLATE A: Programme Director -- KPI Dashboard style
    # ============================================================
    if role == "Programme Director":
        crit  = int((tasks["Risk_Category"] == "CRITICAL").sum())
        high  = int((tasks["Risk_Category"] == "HIGH").sum())
        med   = int((tasks["Risk_Category"] == "MEDIUM").sum())
        total = len(tasks)

        dept_rows = ""
        if wc_col:
            for wc, grp in tasks.groupby(wc_col):
                dept_rows += (
                    f"<tr>"
                    f"<td style='padding:6px 12px;border:1px solid #ddd'><b>{wc}</b></td>"
                    f"<td style='padding:6px 12px;border:1px solid #ddd;text-align:center;color:#c00'><b>{len(grp)}</b></td>"
                    f"<td style='padding:6px 12px;border:1px solid #ddd'>Contact department lead immediately</td>"
                    f"</tr>"
                )

        body = f"""
        <html><body style='font-family:Arial,sans-serif;color:#222;max-width:700px;margin:auto'>
        <div style='background:#c00;color:white;padding:16px 24px;border-radius:6px 6px 0 0'>
          <h2 style='margin:0'>🔴 SIGNAL Executive Alert &nbsp;|&nbsp; {snapshot}</h2>
          <p style='margin:4px 0 0;font-size:13px'>Generated: {ts}</p>
        </div>
        <div style='display:flex;gap:12px;padding:16px;background:#fafafa;border:1px solid #eee'>
          <div style='flex:1;background:#fff;border:2px solid #c00;border-radius:6px;padding:12px;text-align:center'>
            <div style='font-size:36px;font-weight:bold;color:#c00'>{crit}</div>
            <div style='font-size:13px;color:#666'>CRITICAL Tasks</div>
          </div>
          <div style='flex:1;background:#fff;border:2px solid #e65c00;border-radius:6px;padding:12px;text-align:center'>
            <div style='font-size:36px;font-weight:bold;color:#e65c00'>{high}</div>
            <div style='font-size:13px;color:#666'>HIGH Risk Tasks</div>
          </div>
          <div style='flex:1;background:#fff;border:2px solid #997700;border-radius:6px;padding:12px;text-align:center'>
            <div style='font-size:36px;font-weight:bold;color:#997700'>{med}</div>
            <div style='font-size:13px;color:#666'>MEDIUM Tasks</div>
          </div>
          <div style='flex:1;background:#fff;border:2px solid #555;border-radius:6px;padding:12px;text-align:center'>
            <div style='font-size:36px;font-weight:bold;color:#555'>{total}</div>
            <div style='font-size:13px;color:#666'>Total In Scope</div>
          </div>
        </div>
        <div style='padding:16px;border:1px solid #eee;border-top:none'>
          <p>Dear Programme Director,</p>
          <p>SIGNAL has detected a significant number of at-risk tasks in the current snapshot period.
          <b>Immediate senior intervention is required.</b> The breakdown below shows which departments
          are in crisis. Please contact the relevant department leads and authorise any resource or
          schedule changes needed to protect the programme delivery date.</p>
          <h3 style='color:#c00;margin-top:16px'>📋 Departments That Need to Act Now</h3>
          <table style='border-collapse:collapse;width:100%'>
            <thead style='background:#f0f0f0'>
              <tr>
                <th style='padding:6px 12px;border:1px solid #ddd;text-align:left'>Department / Work Centre</th>
                <th style='padding:6px 12px;border:1px solid #ddd;text-align:center'>Tasks at Risk</th>
                <th style='padding:6px 12px;border:1px solid #ddd;text-align:left'>Action</th>
              </tr>
            </thead>
            <tbody>{dept_rows}</tbody>
          </table>
          <p style='margin-top:20px'>
            <a href='{POWERBI_URL}' style='background:#c00;color:#fff;padding:12px 28px;
               text-decoration:none;border-radius:4px;font-weight:bold;font-size:15px;
               letter-spacing:1px;text-transform:uppercase;display:inline-block;
               border:2px solid #8b0000;box-shadow:0 0 10px rgba(200,0,0,0.6)'>
               🚨 VIEW CRISIS DASHBOARD NOW</a>
          </p>
        </div>
        <p style='color:#aaa;font-size:11px;padding:8px 16px'>Sent automatically by SIGNAL | {ts}</p>
        </body></html>
        """
        return subject, body

    # ============================================================
    # TEMPLATE B: Project Manager -- Department breakdown + task table
    # ============================================================
    elif role == "Project Manager":
        dept_rows = ""
        if wc_col:
            for wc, grp in tasks.groupby(wc_col):
                dept_rows += (
                    f"<tr>"
                    f"<td style='padding:6px 12px;border:1px solid #ddd'><b>{wc}</b></td>"
                    f"<td style='padding:6px 12px;border:1px solid #ddd;text-align:center;color:#e65c00'><b>{len(grp)}</b></td>"
                    f"<td style='padding:6px 12px;border:1px solid #ddd'>Schedule recovery meeting with department lead</td>"
                    f"</tr>"
                )

        task_rows = ""
        for _, row in tasks.head(15).iterrows():
            wc_cell = f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get(wc_col,'')}</td>" if wc_col else ""
            task_rows += (
                f"<tr>"
                f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('Activity ID','')}</td>"
                f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('Activity Name', row.get('Activity Description',''))}</td>"
                f"{wc_cell}"
                f"<td style='padding:4px 8px;border:1px solid #ddd;color:#e65c00'><b>{row.get('Risk_Category','')}</b></td>"
                f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('Recommended_Action','')}</td>"
                f"</tr>"
            )
        wc_header = "<th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Work Centre</th>" if wc_col else ""
        more = f"<p><i>...and {len(tasks)-15} more. See dashboard for full list.</i></p>" if len(tasks) > 15 else ""

        body = f"""
        <html><body style='font-family:Arial,sans-serif;color:#222;max-width:750px;margin:auto'>
        <div style='background:#e65c00;color:white;padding:16px 24px;border-radius:6px 6px 0 0'>
          <h2 style='margin:0'>🟠 SIGNAL Project Manager Alert &nbsp;|&nbsp; {snapshot}</h2>
          <p style='margin:4px 0 0;font-size:13px'>{len(tasks)} HIGH risk tasks require your attention | {ts}</p>
        </div>
        <div style='padding:16px;border:1px solid #eee'>
          <p>Dear Project Manager,</p>
          <p>The SIGNAL analytics engine has flagged <b>{len(tasks)} HIGH risk tasks</b> across multiple
          work centres in snapshot <b>{snapshot}</b>. These tasks are showing signs of schedule slip
          and need recovery plans in place before the next reporting period.
          Please arrange recovery meetings with the relevant department leads listed below.</p>
          <h3 style='color:#e65c00;margin-top:16px'>📋 Departments Requiring Recovery Action</h3>
          <table style='border-collapse:collapse;width:100%;margin-bottom:20px'>
            <thead style='background:#f0f0f0'>
              <tr>
                <th style='padding:6px 12px;border:1px solid #ddd;text-align:left'>Department / Work Centre</th>
                <th style='padding:6px 12px;border:1px solid #ddd;text-align:center'>Tasks at Risk</th>
                <th style='padding:6px 12px;border:1px solid #ddd;text-align:left'>Recommended Action</th>
              </tr>
            </thead>
            <tbody>{dept_rows}</tbody>
          </table>
          <h3 style='color:#e65c00'>Full Task List</h3>
          <table style='border-collapse:collapse;width:100%'>
            <thead style='background:#f0f0f0'>
              <tr>
                <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Activity ID</th>
                <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Task Name</th>
                {wc_header}
                <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Risk</th>
                <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Action</th>
              </tr>
            </thead>
            <tbody>{task_rows}</tbody>
          </table>
          {more}
          <p style='margin-top:20px'>
            <a href='{POWERBI_URL}' style='background:#e65c00;color:#fff;padding:12px 28px;
               text-decoration:none;border-radius:4px;font-weight:bold;font-size:15px;
               letter-spacing:1px;text-transform:uppercase;display:inline-block;
               border:2px solid #a33d00;box-shadow:0 0 10px rgba(230,92,0,0.6)'>
               ⚠️ REVIEW AT-RISK TASKS IMMEDIATELY</a>
          </p>
        </div>
        <p style='color:#aaa;font-size:11px;padding:8px 16px'>Sent automatically by SIGNAL | {ts}</p>
        </body></html>
        """
        return subject, body

    # ============================================================
    # TEMPLATE C: Planner -- Full granular data table
    # ============================================================
    elif role == "Planner":
        task_rows = ""
        for _, row in tasks.iterrows():
            wc_cell = f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get(wc_col,'')}</td>" if wc_col else ""
            task_rows += (
                f"<tr>"
                f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('Activity ID','')}</td>"
                f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('Activity Name', row.get('Activity Description',''))}</td>"
                f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('P6 Level 2 Org','')}</td>"
                f"{wc_cell}"
                f"<td style='padding:4px 8px;border:1px solid #ddd;color:#997700'><b>{row.get('Risk_Category','')}</b></td>"
                f"<td style='padding:4px 8px;border:1px solid #ddd'>{round(row.get('ML_Risk_Score', 0), 1)}</td>"
                f"<td style='padding:4px 8px;border:1px solid #ddd'>{round(row.get('Slip_Probability', 0), 1)}%</td>"
                f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('Recommended_Action','')}</td>"
                f"</tr>"
            )
        wc_header = "<th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Work Centre</th>" if wc_col else ""

        body = f"""
        <html><body style='font-family:Arial,sans-serif;color:#222;max-width:900px;margin:auto'>
        <div style='background:#997700;color:white;padding:16px 24px;border-radius:6px 6px 0 0'>
          <h2 style='margin:0'>🟡 SIGNAL Planner Data Pack &nbsp;|&nbsp; {snapshot}</h2>
          <p style='margin:4px 0 0;font-size:13px'>Complete task data for schedule recovery | {ts}</p>
        </div>
        <div style='padding:16px;border:1px solid #eee'>
          <p>Dear Planner,</p>
          <p>The SIGNAL system has identified <b>{len(tasks)} MEDIUM risk tasks</b> in snapshot
          <b>{snapshot}</b> that require schedule adjustments. These tasks have drifted from their
          baseline but are still recoverable with early intervention. Please review the slip
          probability and risk scores below and update the schedule accordingly.</p>
          <table style='border-collapse:collapse;width:100%;font-size:13px'>
            <thead style='background:#f0f0f0'>
              <tr>
                <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Activity ID</th>
                <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Task Name</th>
                <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Programme</th>
                {wc_header}
                <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Risk</th>
                <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Score</th>
                <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Slip %</th>
                <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Action</th>
              </tr>
            </thead>
            <tbody>{task_rows}</tbody>
          </table>
          <p style='margin-top:20px'>
            <a href='{POWERBI_URL}' style='background:#997700;color:#fff;padding:12px 28px;
               text-decoration:none;border-radius:4px;font-weight:bold;font-size:15px;
               letter-spacing:1px;text-transform:uppercase;display:inline-block;
               border:2px solid #5c4700;box-shadow:0 0 10px rgba(153,119,0,0.6)'>
               📊 ACCESS SCHEDULE RECOVERY DATA</a>
          </p>
        </div>
        <p style='color:#aaa;font-size:11px;padding:8px 16px'>Sent automatically by SIGNAL | {ts}</p>
        </body></html>
        """
        return subject, body

    # ============================================================
    # TEMPLATE D: Work Centre Lead -- Action list for their tasks
    # ============================================================
    else:  # Work Centre Lead
        task_rows = ""
        for _, row in tasks.iterrows():
            task_rows += (
                f"<tr>"
                f"<td style='padding:8px 12px;border:1px solid #ddd'><b>{row.get('Activity ID','')}</b></td>"
                f"<td style='padding:8px 12px;border:1px solid #ddd'>{row.get('Activity Name', row.get('Activity Description',''))}</td>"
                f"<td style='padding:8px 12px;border:1px solid #ddd;text-align:center'>"
                f"<span style='background:#1a5fa8;color:white;padding:3px 8px;border-radius:4px;font-size:12px'>"
                f"{round(row.get('Slip_Probability',0),0):.0f}% slip risk</span></td>"
                f"<td style='padding:8px 12px;border:1px solid #ddd;color:#1a5fa8'><b>{row.get('Recommended_Action','Review and recover')}</b></td>"
                f"</tr>"
            )

        body = f"""
        <html><body style='font-family:Arial,sans-serif;color:#222;max-width:700px;margin:auto'>
        <div style='background:#1a5fa8;color:white;padding:16px 24px;border-radius:6px 6px 0 0'>
          <h2 style='margin:0'>⚙️ SIGNAL — Action Required for Your Team &nbsp;|&nbsp; {snapshot}</h2>
          <p style='margin:4px 0 0;font-size:13px'>{len(tasks)} task(s) in your work centre need attention | {ts}</p>
        </div>
        <div style='padding:16px;border:1px solid #eee'>
          <p>Dear Work Centre Lead,</p>
          <p>Your work centre has <b>{len(tasks)} task(s)</b> flagged as at-risk in the SIGNAL
          delivery analytics system for snapshot <b>{snapshot}</b>. Each task below has a slip
          risk score showing how likely it is to miss its target date. Please discuss these
          tasks with your team today and take the recommended action before the next snapshot.</p>
          <table style='border-collapse:collapse;width:100%'>
            <thead style='background:#f0f0f0'>
              <tr>
                <th style='padding:8px 12px;border:1px solid #ddd;text-align:left'>Activity ID</th>
                <th style='padding:8px 12px;border:1px solid #ddd;text-align:left'>Task</th>
                <th style='padding:8px 12px;border:1px solid #ddd;text-align:center'>Slip Risk</th>
                <th style='padding:8px 12px;border:1px solid #ddd;text-align:left'>Your Action</th>
              </tr>
            </thead>
            <tbody>{task_rows}</tbody>
          </table>
          <p style='margin-top:20px'>
            <a href='{POWERBI_URL}' style='background:#1a5fa8;color:#fff;padding:10px 20px;
               text-decoration:none;border-radius:4px;font-weight:bold'>View Your Tasks in Power BI</a>
          </p>
        </div>
        <p style='color:#aaa;font-size:11px;padding:8px 16px'>Sent automatically by SIGNAL | {ts}</p>
        </body></html>
        """
        return subject, body

    # ------------------------------------------------------------------
    # SECTION 1: Department breakdown (which team owns how many tasks)
    # ------------------------------------------------------------------
    wc_col = next((c for c in ["Work_Centre", "Work Centre", "WorkCentre",
                                "Resource", "P6 Level 2 Org"] if c in tasks.columns), None)

    dept_section = ""
    if wc_col:
        dept_counts = (
            tasks.groupby(wc_col)
                 .size()
                 .reset_index(name="Task Count")
                 .sort_values("Task Count", ascending=False)
        )
        dept_rows = ""
        for _, dr in dept_counts.iterrows():
            dept_rows += (
                f"<tr>"
                f"<td style='padding:6px 12px;border:1px solid #ddd'><b>{dr[wc_col]}</b></td>"
                f"<td style='padding:6px 12px;border:1px solid #ddd;text-align:center;"
                f"color:{colour}'><b>{dr['Task Count']}</b></td>"
                f"<td style='padding:6px 12px;border:1px solid #ddd'>Contact department lead immediately</td>"
                f"</tr>"
            )

        dept_section = f"""
        <h3 style='margin-top:24px;color:{colour}'>📋 Department Breakdown — Who Needs to Act</h3>
        <p>The following departments own the {severity} tasks. Contact each department lead directly:</p>
        <table style='border-collapse:collapse;width:100%;margin-bottom:16px'>
          <thead style='background:#f0f0f0'>
            <tr>
              <th style='padding:6px 12px;border:1px solid #ddd;text-align:left'>Department / Work Centre</th>
              <th style='padding:6px 12px;border:1px solid #ddd;text-align:center'>{severity} Tasks</th>
              <th style='padding:6px 12px;border:1px solid #ddd;text-align:left'>Action Required</th>
            </tr>
          </thead>
          <tbody>{dept_rows}</tbody>
        </table>
        """

    # ------------------------------------------------------------------
    # SECTION 2: Full task table (up to 10 rows)
    # ------------------------------------------------------------------
    wc_header = f"<th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Work Centre</th>" if wc_col else ""

    rows_html = ""
    for _, row in tasks.head(10).iterrows():
        wc_cell = f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get(wc_col,'')}</td>" if wc_col else ""
        rows_html += (
            f"<tr>"
            f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('Activity ID','')}</td>"
            f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('Activity Name', row.get('Activity Description',''))}</td>"
            f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('P6 Level 2 Org','')}</td>"
            f"{wc_cell}"
            f"<td style='padding:4px 8px;border:1px solid #ddd;color:{colour}'><b>{row.get('Risk_Category','')}</b></td>"
            f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('ML_Risk_Score','')}</td>"
            f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('Recommended_Action','')}</td>"
            f"</tr>"
        )

    more = ""
    if len(tasks) > 10:
        more = f"<p><i>...and {len(tasks)-10} more tasks. See Power BI dashboard for the full list.</i></p>"

    body = f"""
    <html><body style='font-family:Arial,sans-serif;color:#222'>
    <h2 style='color:{colour}'>{emoji} SIGNAL Escalation: {severity}</h2>
    <p>Dear {role},</p>
    <p>The SIGNAL delivery analytics pipeline has detected <b>{len(tasks)} {severity}</b>
    task(s) in snapshot period <b>{snapshot}</b> that require your immediate attention.</p>

    {dept_section}

    <h3 style='margin-top:24px'>Full Task List</h3>
    <table style='border-collapse:collapse;width:100%'>
      <thead style='background:#f0f0f0'>
        <tr>
          <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Activity ID</th>
          <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Name</th>
          <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Programme</th>
          {wc_header}
          <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Risk</th>
          <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Score</th>
          <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Recommended Action</th>
        </tr>
      </thead>
      <tbody>{rows_html}</tbody>
    </table>
    {more}

    <p>
      <a href="{POWERBI_URL}" style='background:{colour};color:#fff;padding:8px 16px;
         text-decoration:none;border-radius:4px'>Open Power BI Dashboard</a>
    </p>
    <p style='color:#888;font-size:12px'>
      Sent automatically by SIGNAL | {datetime.now().strftime("%d %b %Y %H:%M")}
    </p>
    </body></html>
    """
    return subject, body


def send_email(to_addr: str, subject: str, html_body: str, dry_run: bool = False) -> bool:
    """Send an HTML email via SMTP. Falls back to console print if SMTP not configured."""
    if dry_run:
        print(f"  [DRY-RUN] Email to: {to_addr}")
        # subject is ASCII-safe -- print directly
        safe_subject = subject.encode("ascii", errors="replace").decode("ascii")
        print(f"            Subject:  {safe_subject}")
        return True

    if not SMTP_HOST:
        # No SMTP configured -- print to console (useful for demo)
        print(f"  [CONSOLE] To:      {to_addr}")
        print(f"  [CONSOLE] Subject: {subject}")
        return True

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"]    = EMAIL_FROM
        msg["To"]      = to_addr
        msg.attach(MIMEText(html_body, "html"))

        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.ehlo()
            server.starttls()
            server.login(SMTP_USER, SMTP_PASSWORD)
            server.sendmail(EMAIL_FROM, to_addr, msg.as_string())
        return True
    except Exception as exc:
        warn(f"Email send failed ({to_addr}): {exc}")
        return False


def run_escalation_chains(activity_latest: pd.DataFrame,
                          dry_run: bool = False) -> list[dict]:
    banner("MODULE 2: Automated Escalation Chains")

    snapshot = activity_latest["Snapshot AP"].iloc[0] if len(activity_latest) else "Unknown"
    escalations_sent = []

    for severity, (role, email) in ESCALATION_CONTACTS.items():
        # Work Centre Lead gets all CRITICAL + HIGH tasks (their team needs to act)
        if severity == "WC_LEAD":
            tasks = activity_latest[
                activity_latest["Risk_Category"].isin(["CRITICAL", "HIGH"])
            ].copy()
        else:
            tasks = activity_latest[activity_latest["Risk_Category"] == severity].copy()

        if tasks.empty:
            step(f"{severity}: 0 tasks -- no escalation needed")
            continue

        step(f"{severity} ({len(tasks)} tasks) -> {role} <{email}>")

        subject, html_body = build_escalation_email(severity, role, tasks, snapshot)
        ok = send_email(email, subject, html_body, dry_run=dry_run)

        escalations_sent.append({
            "severity":   severity,
            "role":       role,
            "email":      email,
            "task_count": len(tasks),
            "sent":       ok,
        })

    if escalations_sent:
        print()
        print("  Escalation summary:")
        print(f"  {'Severity':<12} {'Role':<25} {'Tasks':>5}  {'Sent'}")
        print(f"  {'-'*12} {'-'*25} {'-'*5}  {'-'*4}")
        for e in escalations_sent:
            tick = "YES" if e["sent"] else "FAIL"
            print(f"  {e['severity']:<12} {e['role']:<25} {e['task_count']:>5}  {tick}")

    return escalations_sent


# =============================================================================
# MODULE 3 -- RESOURCE REALLOCATION RECOMMENDER
# =============================================================================

def run_reallocation_recommender(capacity_latest: pd.DataFrame) -> list[dict]:
    banner("MODULE 3: Resource Reallocation Recommender")

    overloaded  = capacity_latest[
        capacity_latest["Utilisation"] >= REALLOC_OVERLOADED_THRESHOLD
    ].copy().sort_values("Hours_Short", ascending=False)

    available   = capacity_latest[
        capacity_latest["Utilisation"] <= REALLOC_AVAILABLE_THRESHOLD
    ].copy().sort_values("Utilisation", ascending=True)

    step(f"Overloaded work centres (>= {REALLOC_OVERLOADED_THRESHOLD:.0%}): {len(overloaded)}")
    step(f"Available work centres  (<= {REALLOC_AVAILABLE_THRESHOLD:.0%}): {len(available)}")

    recommendations = []

    if overloaded.empty:
        step("No overloaded work centres -- no reallocation needed.")
        return recommendations

    if available.empty:
        warn("All work centres are at or above capacity -- no reallocation possible.")
        return recommendations

    print()
    print("  REALLOCATION RECOMMENDATIONS")
    print("  " + "-" * 66)

    for _, o_row in overloaded.iterrows():
        wc_over    = o_row["Work Centre Code"]
        hrs_short  = o_row["Hours_Short"]
        ppl_needed = o_row["People_Needed"]
        util_over  = o_row["Utilisation"]

        if hrs_short <= 0:
            continue

        # Find the best available match: lowest utilisation first
        matched = []
        hrs_remaining = hrs_short

        for _, a_row in available.iterrows():
            wc_avail   = a_row["Work Centre Code"]
            util_avail = a_row["Utilisation"]

            # Headroom = spare capacity in hours
            cap_hrs    = a_row.get("Forecast Capacity Hrs", 0)
            headroom   = cap_hrs * (REALLOC_AVAILABLE_THRESHOLD - util_avail)
            headroom   = max(headroom, 0)

            if headroom <= 0:
                continue

            contribute = min(headroom, hrs_remaining)
            ppl        = math.ceil(contribute / 160)  # 160 hrs ~= 1 person/month

            matched.append({
                "from_wc":      wc_avail,
                "from_util":    util_avail,
                "contribute_hrs": contribute,
                "people":       ppl,
            })

            hrs_remaining -= contribute
            if hrs_remaining <= 0:
                break

        # Print recommendation block
        print()
        print(f"  [OVERLOADED]  {wc_over}")
        print(f"    Utilisation: {util_over:.0%}  |  Short by: {hrs_short:.0f} hrs  "
              f"|  Needs: {ppl_needed} people")

        if matched:
            print(f"  [SUGGESTS]")
            for m in matched:
                print(f"    <- {m['from_wc']:<30}  "
                      f"(currently {m['from_util']:.0%} util)  "
                      f"contribute ~{m['people']} person(s) / {m['contribute_hrs']:.0f} hrs")
            if hrs_remaining > 0:
                ppl_still = math.ceil(hrs_remaining / 160)
                print(f"    <- Remaining gap: {hrs_remaining:.0f} hrs "
                      f"({ppl_still} person(s)) -- recruit or contract")
        else:
            print(f"    No available work centres found -- consider external resource.")

        recommendations.append({
            "overloaded_wc": wc_over,
            "hours_short":   hrs_short,
            "people_needed": ppl_needed,
            "matches":       matched,
        })

    print()
    print("  " + "-" * 66)
    step(f"Generated {len(recommendations)} reallocation recommendation(s)")
    return recommendations


# =============================================================================
# MAIN
# =============================================================================

def parse_args():
    p = argparse.ArgumentParser(
        description="SIGNAL Notify: Teams webhook, escalation chains, reallocation recommender"
    )
    p.add_argument(
        "--dry-run", action="store_true",
        help="Preview all output without sending any webhooks or emails"
    )
    p.add_argument(
        "--skip-teams", action="store_true",
        help="Skip Teams webhook"
    )
    p.add_argument(
        "--skip-escalation", action="store_true",
        help="Skip escalation emails"
    )
    p.add_argument(
        "--skip-reallocation", action="store_true",
        help="Skip reallocation recommender"
    )
    return p.parse_args()


def main():
    args = parse_args()

    print()
    print("+" + "=" * 70 + "+")
    print("|" + "  SIGNAL -- NOTIFICATION & ESCALATION MODULE".center(70) + "|")
    if args.dry_run:
        print("|" + "  *** DRY-RUN MODE -- nothing will be sent ***".center(70) + "|")
    print("+" + "=" * 70 + "+")

    banner("Loading enhanced CSV data")
    base_dir = os.path.dirname(os.path.abspath(__file__)) if "__file__" in dir() else os.getcwd()
    activity, capacity = load_enhanced_csvs(base_dir)

    activity_latest = latest_snapshot(activity)
    capacity_latest = latest_snapshot(capacity)
    step(f"Latest snapshot: {activity_latest['Snapshot AP'].iloc[0]}")
    step(f"Activities in scope: {len(activity_latest)}")
    step(f"Work centres in scope: {capacity_latest['Work Centre Code'].nunique()}")

    # -- Module 1: Teams --
    if not args.skip_teams:
        run_teams_notification(activity_latest, capacity_latest, dry_run=args.dry_run)

    # -- Module 2: Escalation --
    if not args.skip_escalation:
        run_escalation_chains(activity_latest, dry_run=args.dry_run)

    # -- Module 3: Reallocation --
    if not args.skip_reallocation:
        run_reallocation_recommender(capacity_latest)

    # -- Final summary --
    print()
    print("=" * 72)
    print("  SIGNAL notify complete.")
    print("  Run with --dry-run to preview without sending.")
    print("  Set TEAMS_WEBHOOK_URL env var to activate live Teams posting.")
    print("=" * 72)
    print()


if __name__ == "__main__":
    main()
