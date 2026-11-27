import os
import time
import requests

TG_TOKEN = os.environ["TG_BOT_TOKEN"].strip()
ALLOWED_USER_IDS = {
    int(uid.strip())
    for uid in os.environ["TG_ALLOWED_USER_ID"].split(",")
    if uid.strip().isdigit()
}
VAULT_PAT = os.environ["VAULT_PAT"].strip()

VAULT_REPO = "sgemepant-hash/reel-vault"
RELEASE_TAG = "batch-1"
TG_API = f"https://api.telegram.org/bot{TG_TOKEN}"
TG_FILE_API = f"https://api.telegram.org/file/bot{TG_TOKEN}"

QUEUE_FILE = "queue.txt"
SEEN_FILE = "seen.txt"
OFFSET_FILE = "tg_offset.txt"


def load_lines(path: str) -> list[str]:
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [line.strip() for line in f if line.strip()]


def reply_tg(chat_id: int, text: str) -> None:
    try:
        requests.post(
            f"{TG_API}/sendMessage",
            json={"chat_id": chat_id, "text": text},
            timeout=15,
        )
    except Exception as e:
        print(f"sendMessage failed: {e}")


def get_release_info() -> tuple[int, set[str]]:
    headers = {
        "Authorization": f"Bearer {VAULT_PAT}",
        "Accept": "application/vnd.github+json",
    }
    res = requests.get(
        f"https://api.github.com/repos/{VAULT_REPO}/releases/tags/{RELEASE_TAG}",
        headers=headers,
        timeout=30,
    )
    if res.status_code == 404:
        res = requests.post(
            f"https://api.github.com/repos/{VAULT_REPO}/releases",
            headers=headers,
            json={"tag_name": RELEASE_TAG, "name": "Batch 1"},
            timeout=30,
        )
    res.raise_for_status()
    data = res.json()
    existing_names = {a["name"] for a in data.get("assets", [])}
    return data["id"], existing_names


def upload_to_vault(release_id: int, filename: str, filepath: str) -> str:
    headers = {
        "Authorization": f"Bearer {VAULT_PAT}",
        "Accept": "application/vnd.github+json",
        "Content-Type": "video/mp4",
    }
    upload_url = (
        f"https://uploads.github.com/repos/{VAULT_REPO}/releases/{release_id}/assets"
    )
    with open(filepath, "rb") as f:
        res = requests.post(
            upload_url,
            headers=headers,
            params={"name": filename},
            data=f,
            timeout=120,
        )
    res.raise_for_status()
    return res.json()["browser_download_url"]


print(f"Allowed IDs loaded: {ALLOWED_USER_IDS}")

offset = None
if os.path.exists(OFFSET_FILE):
    raw = open(OFFSET_FILE, "r", encoding="utf-8").read().strip()
    if raw.isdigit():
        offset = int(raw)

params = {"timeout": 5}
if offset is not None:
    params["offset"] = offset

updates_res = requests.get(f"{TG_API}/getUpdates", params=params, timeout=30).json()
if not updates_res.get("ok"):
    raise RuntimeError(f"Telegram getUpdates failed: {updates_res}")

updates = updates_res.get("result", [])
print(f"Fetched {len(updates)} Telegram update(s) from offset={offset}")
if not updates:
    print("No new Telegram messages.")
    raise SystemExit(0)

seen = set(load_lines(SEEN_FILE))
queue = load_lines(QUEUE_FILE)
release_id, existing_assets = get_release_info()

new_urls = []
max_update_id = offset or 0

for upd in updates:
    uid = upd["update_id"]
    if uid >= max_update_id:
        max_update_id = uid + 1

    msg = upd.get("message") or upd.get("channel_post") or {}
    sender = msg.get("from") or {}
    sender_id = sender.get("id")
    chat_id = (msg.get("chat") or {}).get("id")

    print(f"Update {uid}: sender_id={sender_id}, keys={list(msg.keys())}")

    if sender_id not in ALLOWED_USER_IDS:
        print(f"Skipping update {uid}: sender_id {sender_id} not in allowed list.")
        continue

    media = msg.get("video") or msg.get("document") or msg.get("animation")
    if not media:
        continue

    mime = media.get("mime_type", "")
    orig_name = media.get("file_name", "")
    if not (mime.startswith("video/") or orig_name.lower().endswith(".mp4") or "video" in msg):
        print(f"Skipping non-video media: mime={mime}, name={orig_name}")
        continue

    file_unique_id = media["file_unique_id"]
    if file_unique_id in seen:
        print(f"Skipping duplicate file_unique_id={file_unique_id}")
        continue

    file_size = media.get("file_size", 0)
    if file_size > 20 * 1024 * 1024:
        reply_tg(
            chat_id,
            f"⚠️ Skipped `{orig_name or file_unique_id}` — exceeds Telegram's 20 MB bot download limit ({file_size // (1024*1024)} MB).",
        )
        seen.add(file_unique_id)
        continue

    file_info = requests.get(
        f"{TG_API}/getFile", params={"file_id": media["file_id"]}, timeout=30
    ).json()
    if not file_info.get("ok"):
        print(f"getFile failed: {file_info}")
        continue

    file_path = file_info["result"]["file_path"]
    asset_name = f"tg_{int(time.time())}_{file_unique_id}.mp4"
    while asset_name in existing_assets:
        asset_name = f"tg_{int(time.time())}_{file_unique_id}_1.mp4"

    local_tmp = f"/tmp/{asset_name}"
    with requests.get(f"{TG_FILE_API}/{file_path}", stream=True, timeout=60) as r:
        r.raise_for_status()
        with open(local_tmp, "wb") as out:
            for chunk in r.iter_content(chunk_size=1024 * 256):
                out.write(chunk)

    download_url = upload_to_vault(release_id, asset_name, local_tmp)
    os.remove(local_tmp)

    existing_assets.add(asset_name)
    new_urls.append(download_url)
    seen.add(file_unique_id)
    reply_tg(chat_id, f"✅ Queued in reel-vault:\n{asset_name}")

with open(OFFSET_FILE, "w", encoding="utf-8") as f:
    f.write(str(max_update_id) + "\n")

with open(SEEN_FILE, "w", encoding="utf-8") as f:
    f.write("\n".join(sorted(seen)) + "\n")

if new_urls:
    # Put Telegram videos at the TOP of queue.txt ahead of backup links
    queue = new_urls + queue
    with open(QUEUE_FILE, "w", encoding="utf-8") as f:
        f.write("\n".join(queue) + "\n")
    print(f"Successfully hosted and queued {len(new_urls)} video(s) at top of queue.txt.")
else:
    print("Processed updates; 0 new videos queued.")
