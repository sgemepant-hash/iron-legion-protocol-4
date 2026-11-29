import os
import sys
import smtplib
from datetime import datetime, timezone, timedelta
from email.mime.text import MIMEText

ALERT_EMAIL = os.environ.get("ALERT_EMAIL", "").strip()
GMAIL_PASS = os.environ.get("GMAIL_APP_PASSWORD", "").strip()
TO_EMAIL = os.environ.get("TO_EMAIL", ALERT_EMAIL).strip()
JOB_STATUS = os.environ.get("JOB_STATUS", "unknown").strip()

IST = timezone(timedelta(hours=5, minutes=30))
now_ist = datetime.now(IST)
timestamp_str = now_ist.strftime("%Y-%m-%d %I:%M %p IST")


def check_system_health():
    findings = []
    has_alert = False

    # 1. Check Remaining Queue Depth
    try:
        with open("queue.txt", "r", encoding="utf-8") as f:
            links = [
                line.strip()
                for line in f
                if line.strip() and not line.strip().startswith("#")
            ]
        findings.append(f"📦 Backup Queue mein {len(links)} video(s) bache hain.")
        if len(links) < 5:
            has_alert = True
            findings.append("⚠️ Abe o aalsi, queue khatam hone wali hai! Telegram pe aur edits forward kar.")
    except FileNotFoundError:
        has_alert = True
        findings.append("🚨 Bhai queue.txt hi gayab hai repo se, kya kar diya tune?!")

    # 2. Check run.log for real publishing/ingestion errors
    if os.path.exists("run.log"):
        with open("run.log", "r", encoding="utf-8") as f:
            log_content = f.read()

        published_count = log_content.count("Published Media ID:")
        if published_count > 0:
            findings.append(f"🎬 {published_count} Reel(s) ekdum makkhan upload ho gayi hain!")

        if "traceback (most recent call last)" in log_content.lower() or "error publishing" in log_content.lower():
            has_alert = True
            findings.append("🚨 Script ke andar asli error aaya hai, neeche log tail check kar!")

    return has_alert, findings


def get_log_summary():
    if not os.path.exists("run.log"):
        return "Koi log nahi mila bhai, khali haath aaya hoon."

    with open("run.log", "r", encoding="utf-8") as f:
        lines = [line.rstrip() for line in f if line.strip()]

    highlights = [
        line
        for line in lines
        if any(
            key in line.lower()
            for key in [
                "fetched",
                "queued",
                "published",
                "error",
                "failed",
                "exception",
                "skipping",
                "empty",
                "holding",
            ]
        )
    ]

    summary_block = "\n".join(highlights[-15:]) if highlights else "Kuch khaas log event nahi mila."
    raw_tail = "\n".join(lines[-25:])
    return f"Main Kaand (Key Events):\n{summary_block}\n\nPoora Log Tail:\n{raw_tail}"


def send_email(subject, body):
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = ALERT_EMAIL
    msg["To"] = TO_EMAIL

    with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
        server.login(ALERT_EMAIL, GMAIL_PASS)
        server.send_message(msg)


if __name__ == "__main__":
    has_alert, findings = check_system_health()
    log_text = get_log_summary()
    workflow_failed = JOB_STATUS != "success"

    if has_alert or workflow_failed:
        subject = f"🚨 BHASAD HOGAYI BHAI — Check kar jaldi ({timestamp_str})"
        headline = "Abe o madarchod kuch toh phat gaya hai, jaldi logs dekh:"
    else:
        subject = f"✅ Abe o madarchod kaam hogaya hai tera — {timestamp_str}"
        headline = "Abe o madarchod kaam hogaya hai tera! Reels upload ho gayi, tu chill maar."

    body = (
        f"{headline}\n\n"
        f"Time: {timestamp_str}\n"
        f"GitHub Job Status: {JOB_STATUS.upper()}\n"
        f"{'=' * 48}\n"
        + "\n".join(findings)
        + f"\n{'=' * 48}\n"
        f"{log_text}\n"
    )

    if not ALERT_EMAIL or not GMAIL_PASS:
        print("Gmail secrets not configured — printing report to Actions log instead:\n")
        print(f"Subject: {subject}\n\n{body}")
        sys.exit(0)

    send_email(subject, body)
    print(f"Roast report sent from {ALERT_EMAIL} to {TO_EMAIL}.")
