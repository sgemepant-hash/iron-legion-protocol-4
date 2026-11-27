import os
import sys
import time
import requests

ACCESS_TOKEN = os.environ["IG_ACCESS_TOKEN"]
BASE_URL = "https://graph.facebook.com/v27.0"
IG_USER_ID = "17841451668197335"
BATCH_COUNT = int(sys.argv[1]) if len(sys.argv) > 1 else 2

FIXED_CAPTION = """ 🌸花粉の季節がやってきた！トムの新しい作戦は、まさかのワンちゃん変装⁉️

これで花粉対策はバッチリ…と思いきや、ジェリーには全然通用しないみたい😂🐶"""

FIXED_COVER_URL = (
    "https://github.com/sgemepant-hash/reel-vault/releases/download/batch-1/IMG_20261118_153032_039.jpg"
)


def publish_reel(entry: str) -> bool:
    video_url = entry.split("|", 1)[0].strip()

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
        return False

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
            return False
        time.sleep(10)
    else:
        print("Timed out waiting for processing.")
        return False

    pub = requests.post(
        f"{BASE_URL}/{IG_USER_ID}/media_publish",
        params={"creation_id": container_id, "access_token": ACCESS_TOKEN},
    ).json()
    if "id" not in pub:
        print(f"Publish failed: {pub}")
        return False

    print(f"Published Media ID: {pub['id']}")
    return True


with open("queue.txt", "r", encoding="utf-8") as f:
    entries = [line.strip() for line in f if line.strip()]

if not entries:
    print("Queue empty — nothing to post.")
    sys.exit(0)

to_post = entries[:BATCH_COUNT]
remaining = entries[BATCH_COUNT:]

for i, entry in enumerate(to_post, start=1):
    print(f"--- Posting {i}/{len(to_post)} ---")
    if not publish_reel(entry):
        remaining = to_post[i - 1 :] + remaining
        break
    if i < len(to_post):
        time.sleep(180)

with open("queue.txt", "w", encoding="utf-8") as f:
    f.write("\n".join(remaining) + ("\n" if remaining else ""))
