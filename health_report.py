import os
import smtplib
import requests
from datetime import datetime, timezone, timedelta
from email.mime.text import MIMEText

IG_USER_ID = os.environ["IG_USER_ID"]
IG_TOKEN = os.environ["IG_ACCESS_TOKEN"]
ALERT_EMAIL = os.environ["ALERT_EMAIL"]          # Sender Gmail (Email A)
GMAIL_PASS = os.environ["GMAIL_APP_PASSWORD"]    # App Password for Email A
TO_EMAIL = os.environ.get("TO_EMAIL", ALERT_EMAIL)  # Receiver Email (Email B)
JOB_STATUS = os.environ.get("JOB_STATUS", "unknown")

IST = timezone(timedelta(hours=5, minutes=30))
now_ist = datetime.now(IST)
timestamp_str = now_ist.strftime("%Y-%m-%d %I:%M %p IST")


def check_instagram_health():
    findings = []
    has_alert = False

    # 1. Check 24-Hour Publishing Quota & API Restriction Status
    limit_url = f"https://graph.facebook.com/v21.0/{IG_USER_ID}/content_publishing_limit"
    try:
        r = requests.get(
            limit_url,
            params={"fields": "config,quota_usage", "access_token": IG_TOKEN},
            timeout=15,
        )
        data = r.json()

        if "error" in data:
            err = data["error"]
            has_alert = True
            findings.append(
                f"🚨 L lag gaye bhai! Meta API ne akad dikhayi (Code {err.get('code')}): {err.get('message')}"
            )
        else:
            usage = data.get("data", [{}])[0]
            used = usage.get("quota_usage", "?")
            total = usage.get("config", {}).get("quota_total", 50)
            findings.append(f"✅ API ekdum makkhan chal rahi hai | 24h Quota: {used}/{total}")
    except Exception as e:
        has_alert = True
        findings.append(f"🚨 Meta Graph API se contact hi nahi ho paaya bc: {e}")

    # 2. Verify Live Profile Media Access
    media_url = f"https://graph.facebook.com/v21.0/{IG_USER_ID}/media"
    try:
        m = requests.get(
            media_url,
            params={
                "fields": "id,timestamp,media_product_type",
                "limit": 3,
                "access_token": IG_TOKEN,
            },
            timeout=15,
        ).json()

        if "data" in m:
            latest_ids = [item.get("id") for item in m["data"]]
            findings.append(
                f"🎬 Profile check pass! Latest {len(latest_ids)} reel(s) zinda hain feed pe."
            )
        else:
            has_alert = True
            findings.append("⚠️ Profile media nahi dikh raha bhai, token ya account check kar!")
    except Exception as e:
        has_alert = True
        findings.append(f"⚠️ Media check karte waqt bhasad hogayi: {e}")

    # 3. Check Remaining Queue Depth
    try:
        with open("queue.txt", "r", encoding="utf-8") as f:
            links = [
                line.strip()
                for line in f
                if line.strip() and not line.strip().startswith("#")
            ]
        findings.append(f"📦 Backup Queue mein {len(links)} video(s) bache hain.")
        if len(links) < 5:
            findings.append("⚠️ Abe o aalsi, queue khatam hone wali hai! Telegram pe aur edits forward kar.")
    except FileNotFoundError:
        has_alert = True
        findings.append("🚨 Bhai queue.txt hi gayab hai repo se, kya kar diya tune?!")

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
    has_alert, findings = check_instagram_health()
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

    send_email(subject, body)
    print(f"Roast report sent from {ALERT_EMAIL} to {TO_EMAIL}.")
