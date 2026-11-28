import os
import smtplib
import requests
from datetime import datetime, timezone, timedelta
from email.mime.text import MIMEText

IG_TOKEN = os.environ["IG_ACCESS_TOKEN"]
IG_USER_ID = os.environ.get("IG_USER_ID", "").strip()
ALERT_EMAIL = os.environ["ALERT_EMAIL"]
GMAIL_PASS = os.environ["GMAIL_APP_PASSWORD"]
TO_EMAIL = os.environ.get("TO_EMAIL", ALERT_EMAIL)
JOB_STATUS = os.environ.get("JOB_STATUS", "unknown")

IST = timezone(timedelta(hours=5, minutes=30))
now_ist = datetime.now(IST)
timestamp_str = now_ist.strftime("%Y-%m-%d %I:%M %p IST")


def check_instagram_health():
    findings = []
    has_alert = False

    # 1. Resolve IG Account via graph.instagram.com/me (Instagram Login API)
    me_res = requests.get(
        "https://graph.instagram.com/v21.0/me",
        params={"fields": "user_id,username", "access_token": IG_TOKEN},
        timeout=15,
    ).json()

    if "user_id" in me_res or "id" in me_res:
        resolved_id = me_res.get("user_id") or me_res.get("id")
        username = me_res.get("username", "account")
        base_url = f"https://graph.instagram.com/v21.0/{resolved_id}"
        findings.append(f"✅ Token zinda hai (@{username}) | API ekdum makkhan!")
    elif IG_USER_ID:
        resolved_id = IG_USER_ID
        base_url = f"https://graph.facebook.com/v21.0/{resolved_id}"
        findings.append("✅ Using configured IG_USER_ID.")
    else:
        err = me_res.get("error", {})
        has_alert = True
        findings.append(
            f"🚨 L lag gaye bhai! Token invalid ya expired hai (Code {err.get('code')}): {err.get('message')}"
        )
        return has_alert, findings

    # 2. Check 24-Hour Publishing Quota & Restriction Status
    try:
        r = requests.get(
            f"{base_url}/content_publishing_limit",
            params={"fields": "config,quota_usage", "access_token": IG_TOKEN},
            timeout=15,
        ).json()

        if "error" in r:
            err = r["error"]
            has_alert = True
            findings.append(
                f"🚨 Meta API ne akad dikhayi (Code {err.get('code')}): {err.get('message')}"
            )
        else:
            usage = r.get("data", [{}])[0]
            used = usage.get("quota_usage", "?")
            total = usage.get("config", {}).get("quota_total", 50)
            findings.append(f"📊 24h Publishing Quota: {used}/{total} used")
    except Exception as e:
        has_alert = True
        findings.append(f"🚨 Quota check karte waqt error aa gaya: {e}")

    # 3. Verify Live Profile Media Access
    try:
        m = requests.get(
            f"{base_url}/media",
            params={"fields": "id,timestamp", "limit": 3, "access_token": IG_TOKEN},
            timeout=15,
        ).json()

        if "data" in m:
            findings.append(
                f"🎬 Profile check pass! Latest {len(m['data'])} reel(s) zinda hain feed pe."
            )
        else:
            has_alert = True
            findings.append("⚠️ Profile media nahi dikh raha bhai, token permissions check kar!")
    except Exception as e:
        has_alert = True
        findings.append(f"⚠️ Media check karte waqt bhasad hogayi: {e}")

    # 4. Check Remaining Queue Depth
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
