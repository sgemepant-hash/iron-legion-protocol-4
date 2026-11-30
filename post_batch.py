import os
import sys
import time
import urllib.parse
import requests

ACCESS_TOKEN = os.environ["IG_ACCESS_TOKEN"].strip()
VAULT_PAT = os.getenv("VAULT_PAT")
BASE_URL = (
    "https://graph.instagram.com/v27.0"
    if ACCESS_TOKEN.startswith("IG")
    else "https://graph.facebook.com/v27.0"
)
IG_USER_ID = os.environ.get("IG_USER_ID", "17841410370486344").strip()
BATCH_COUNT = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].strip() else 2

FIXED_CAPTION = """トムの華麗なピアノ演奏! でも、ジェリーが邪魔
をして大騒動に! 🎹😂
エピソード: ピアノ・コンサート（1947年）"""

FIXED_COVER_URL = (
    "https://github.com/sgemepant-hash/reel-vault/releases/download/batch-1/IMG_20261118_153032_039.jpg"
)


def delete_release_asset(video_url: str) -> None:
    if not VAULT_PAT or "/releases/download/" not in video_url:
        return

    try:
        parts = urllib.parse.urlparse(video_url).path.strip("/").split("/")
        if len(parts) < 6:
            return

        owner, repo = parts[0], parts[1]
        tag = urllib.parse.unquote(parts[4])
        filename = urllib.parse.unquote(parts[5])

        headers = {
            "Authorization": f"Bearer {VAULT_PAT}",
            "Accept": "application/vnd.github+json",
        }

        rel_url = f"https://api.github.com/repos/{owner}/{repo}/releases/tags/{urllib.parse.quote(tag)}"
        rel_resp = requests.get(rel_url, headers=headers, timeout=15)
        if rel_resp.status_code != 200:
            return

        assets = rel_resp.json().get("assets", [])
        asset_id = next((a["id"] for a in assets if a["name"] == filename), None)
        if not asset_id:
            return

        del_url = f"https://api.github.com/repos/{owner}/{repo}/releases/assets/{asset_id}"
        del_resp = requests.delete(del_url, headers=headers, timeout=15)
        if del_resp.status_code == 204:
            print(f"[Vault Cleanup] Deleted {filename} from {repo} ({tag})")
    except Exception as e:
        print(f"[Vault Cleanup] Error: {e}")


def publish_reel(entry: str) -> str:
    video_url = entry.split("|", 1)[0].strip()

    head = requests.head(video_url, allow_redirects=True, timeout=20)
    if head.status_code == 404:
        print(f"[Skip] Asset no longer exists in vault (404): {video_url}")
        return "SKIPPED"

    params = {
        "media_type": "REELS",
        "video_url": video_url,
        "caption": FIXED_CAPTION,
        "cover_url": FIXED_COVER_URL,
        "share_to_feed": "true",
        "access_token": ACCESS_TOKEN,
    }

    res = requests.post(f"{BASE_URL}/{IG_USER_ID}/media", params=params).json()
    if "id" not in res:
        print(f"Container failed: {res}")
        return "FAILED"

    container_id = res["id"]
    for _ in range(20):
        status = requests.get(
            f"{BASE_URL}/{container_id}",
            params={"fields": "status_code,status", "access_token": ACCESS_TOKEN},
        ).json()
        code = status.get("status_code")
        if code == "FINISHED":
            break
        if code == "ERROR":
            print(f"Processing failed: {status}")
            return "FAILED"
        time.sleep(10)
    else:
        print("Timed out waiting for processing.")
        return "FAILED"

    pub = requests.post(
        f"{BASE_URL}/{IG_USER_ID}/media_publish",
        params={"creation_id": container_id, "access_token": ACCESS_TOKEN},
    ).json()
    if "id" not in pub:
        print(f"Publish failed: {pub}")
        return "FAILED"

    print(f"Published Media ID: {pub['id']}")
    delete_release_asset(video_url)
    return "SUCCESS"


with open("queue.txt", "r", encoding="utf-8") as f:
    entries = [line.strip() for line in f if line.strip()]

if not entries:
    print("Queue empty — nothing to post.")
    sys.exit(0)

to_post = entries[:BATCH_COUNT]
remaining = entries[BATCH_COUNT:]

for i, entry in enumerate(to_post, start=1):
    print(f"--- Posting {i}/{len(to_post)} ---")
    outcome = publish_reel(entry)
    if outcome == "FAILED":
        remaining = to_post[i - 1 :] + remaining
        break
    if outcome == "SUCCESS" and i < len(to_post):
        time.sleep(180)

with open("queue.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(remaining) + ("\n" if remaining else ""))
