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
    "YOUR_TEAMS_WEBHOOK_URL_HERE"          # <-- paste your webhook URL
)

# Optional: a direct URL to your Power BI dashboard
POWERBI_URL = os.environ.get(
    "POWERBI_URL",
    "https://app.powerbi.com/YOUR_REPORT_URL"
)

# --- SMTP email (leave SMTP_HOST blank to skip email, print only) ---
SMTP_HOST     = os.environ.get("SMTP_HOST", "")         # e.g. smtp.office365.com
SMTP_PORT     = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER     = os.environ.get("SMTP_USER", "")
SMTP_PASSWORD = os.environ.get("SMTP_PASSWORD", "")
EMAIL_FROM    = os.environ.get("EMAIL_FROM", SMTP_USER)

# --- Escalation contact map ---
# Map severity -> (role label, email address)
# Replace with real addresses before the demo
ESCALATION_CONTACTS = {
    "CRITICAL": ("Programme Director",   os.environ.get("EMAIL_PROGRAMME_DIRECTOR", "director@example.com")),
    "HIGH":     ("Project Manager",      os.environ.get("EMAIL_PROJECT_MANAGER",    "pm@example.com")),
    "MEDIUM":   ("Planner",              os.environ.get("EMAIL_PLANNER",            "planner@example.com")),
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
    Build a Teams Adaptive Card payload.
    summary keys: critical, high, medium, total, red_lights,
                  overloaded_wcs, people_needed, snapshot
    """
    ts = datetime.now().strftime("%d %b %Y %H:%M")

    # Colour bar: red if any CRITICAL, amber if HIGH, green otherwise
    if summary["critical"] > 0:
        bar_colour = "attention"   # red in Teams
        headline_emoji = "🔴"
    elif summary["high"] > 0:
        bar_colour = "warning"     # amber
        headline_emoji = "🟠"
    else:
        bar_colour = "good"        # green
        headline_emoji = "🟢"

    card = {
        "type": "message",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "content": {
                    "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                    "type": "AdaptiveCard",
                    "version": "1.4",
                    "body": [
                        {
                            "type": "Container",
                            "style": bar_colour,
                            "items": [
                                {
                                    "type": "TextBlock",
                                    "text": f"{headline_emoji} SIGNAL Alert  |  {summary['snapshot']}",
                                    "weight": "Bolder",
                                    "size": "Large",
                                    "color": "Light"
                                }
                            ]
                        },
                        {
                            "type": "FactSet",
                            "facts": [
                                {"title": "🔴 CRITICAL tasks",    "value": str(summary["critical"])},
                                {"title": "🟠 HIGH tasks",        "value": str(summary["high"])},
                                {"title": "🟡 MEDIUM tasks",      "value": str(summary["medium"])},
                                {"title": "Total in scope",        "value": str(summary["total"])},
                                {"title": "Red traffic lights",    "value": str(summary["red_lights"])},
                                {"title": "Overloaded work centres","value": str(summary["overloaded_wcs"])},
                                {"title": "Extra people needed",   "value": str(summary["people_needed"])},
                            ]
                        },
                        {
                            "type": "TextBlock",
                            "text": f"Generated: {ts}",
                            "isSubtle": True,
                            "size": "Small"
                        }
                    ],
                    "actions": [
                        {
                            "type": "Action.OpenUrl",
                            "title": "Open Power BI Dashboard",
                            "url": POWERBI_URL
                        }
                    ]
                }
            }
        ]
    }
    return card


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
    """Return (subject, html_body) for an escalation email."""
    # ASCII-safe subject line for console/email headers (no emoji = no encoding crash)
    level_tag = {"CRITICAL": "[CRITICAL]", "HIGH": "[HIGH]", "MEDIUM": "[MEDIUM]"}.get(severity, "")
    emoji = {"CRITICAL": "🔴", "HIGH": "🟠", "MEDIUM": "🟡"}.get(severity, "")  # used in HTML body only
    subject = f"SIGNAL Escalation {level_tag} - {len(tasks)} task(s) require attention | {snapshot}"

    rows_html = ""
    for _, row in tasks.head(10).iterrows():
        rows_html += (
            f"<tr>"
            f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('Activity ID','')}</td>"
            f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('Activity Name', row.get('Activity Description',''))}</td>"
            f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('P6 Level 2 Org','')}</td>"
            f"<td style='padding:4px 8px;border:1px solid #ddd;color:#c00'><b>{row.get('Risk_Category','')}</b></td>"
            f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('ML_Risk_Score','')}</td>"
            f"<td style='padding:4px 8px;border:1px solid #ddd'>{row.get('Recommended_Action','')}</td>"
            f"</tr>"
        )

    more = ""
    if len(tasks) > 10:
        more = f"<p><i>...and {len(tasks)-10} more. See Power BI dashboard for full list.</i></p>"

    colour = {"CRITICAL": "#c00", "HIGH": "#e65c00", "MEDIUM": "#997700"}.get(severity, "#333")

    body = f"""
    <html><body style='font-family:Arial,sans-serif;color:#222'>
    <h2 style='color:{colour}'>{emoji} SIGNAL Escalation: {severity}</h2>
    <p>Dear {role},</p>
    <p>The SIGNAL delivery analytics pipeline has detected <b>{len(tasks)} {severity}</b>
    task(s) in snapshot period <b>{snapshot}</b> that require your attention.</p>

    <table style='border-collapse:collapse;width:100%'>
      <thead style='background:#f0f0f0'>
        <tr>
          <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Activity ID</th>
          <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Name</th>
          <th style='padding:4px 8px;border:1px solid #ddd;text-align:left'>Programme</th>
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
