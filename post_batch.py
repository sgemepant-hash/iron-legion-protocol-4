import os
import subprocess
import sys
import tempfile
import time
import urllib.parse
import requests

ACCESS_TOKEN = os.environ["IG_ACCESS_TOKEN"]
VAULT_PAT = os.getenv("VAULT_PAT")
BASE_URL = "https://graph.facebook.com/v27.0"
IG_USER_ID = "17841451668197335"
BATCH_COUNT = int(sys.argv[1]) if len(sys.argv) > 1 else 2

VAULT_OWNER = "sgemepant-hash"
VAULT_REPO = "reel-vault"
VAULT_TAG = "batch-1"
OVERLAY_PATH = "follow_overlay.mp4"

FIXED_CAPTION = """トムの華麗なピアノ演奏! でも、ジェリーが邪魔
をして大騒動に! 🎹😂
エピソード: ピアノ・コンサート（1947年）"""

FIXED_COVER_URL = (
    "https://github.com/sgemepant-hash/reel-vault/releases/download/batch-1/IMG_20261118_153032_039.jpg"
)


def apply_follow_overlay(input_path: str, output_path: str) -> None:
    if not os.path.exists(OVERLAY_PATH):
        raise FileNotFoundError(f"Overlay file missing: {OVERLAY_PATH}")

    probe = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "a",
            "-show_entries", "stream=codec_type", "-of", "csv=p=0", input_path,
        ],
        capture_output=True,
        text=True,
    )
    has_audio = bool(probe.stdout.strip())

    filter_complex = (
        "[0:v]scale=1080:1920:force_original_aspect_ratio=decrease,"
        "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,"
        "eq=contrast=1.03:brightness=0.01:saturation=1.04,"
        "setpts=0.985*PTS[base];"
        "[1:v]crop=iw:ih*0.86:0:0,"
        "scale=520:-1,"
        "chromakey=0x127A2A:0.12:0.04,"
        "eq=brightness=0.12:contrast=1.25,"
        "format=yuva420p[fg];"
        "[base][fg]overlay=(W-w)/2:H-h-340:shortest=1[outv]"
    )

    cmd = [
        "ffmpeg", "-y",
        "-i", input_path,
        "-stream_loop", "-1", "-i", OVERLAY_PATH,
        "-filter_complex", filter_complex,
        "-map", "[outv]",
    ]

    if has_audio:
        cmd += ["-map", "0:a", "-af", "atempo=1.015", "-c:a", "aac", "-b:a", "128k"]
    else:
        cmd += ["-an"]

    cmd += [
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-map_metadata", "-1",
        output_path,
    ]
    subprocess.run(cmd, check=True)


def upload_edited_to_vault(local_path: str, asset_name: str) -> str:
    headers = {
        "Authorization": f"Bearer {VAULT_PAT}",
        "Accept": "application/vnd.github+json",
    }
    rel_url = f"https://api.github.com/repos/{VAULT_OWNER}/{VAULT_REPO}/releases/tags/{VAULT_TAG}"
    rel_resp = requests.get(rel_url, headers=headers, timeout=20)
    rel_resp.raise_for_status()
    upload_url = rel_resp.json()["upload_url"].split("{")[0]

    up_headers = {
        "Authorization": f"Bearer {VAULT_PAT}",
        "Content-Type": "video/mp4",
        "Accept": "application/vnd.github+json",
    }
    with open(local_path, "rb") as f:
        resp = requests.post(
            upload_url,
            headers=up_headers,
            params={"name": asset_name},
            data=f,
            timeout=120,
        )
    resp.raise_for_status()
    return resp.json()["browser_download_url"]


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


def prepare_edited_video(raw_url: str) -> str | None:
    filename = urllib.parse.unquote(urllib.parse.urlparse(raw_url).path.split("/")[-1])
    if filename.startswith("edited_"):
        return raw_url

    if not VAULT_PAT:
        raise RuntimeError("VAULT_PAT is required to upload edited videos to reel-vault.")

    with tempfile.TemporaryDirectory() as tmpdir:
        raw_mp4 = os.path.join(tmpdir, "raw.mp4")
        edited_mp4 = os.path.join(tmpdir, "edited.mp4")

        print(f"Downloading queued video for FFmpeg edit: {filename}")
        with requests.get(raw_url, stream=True, timeout=60) as r:
            if r.status_code == 404:
                print(f"[Skip] Asset no longer exists in vault (404): {filename}")
                return None
            r.raise_for_status()
            with open(raw_mp4, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 256):
                    f.write(chunk)

        print("Applying chroma-key Follow overlay...")
        apply_follow_overlay(raw_mp4, edited_mp4)

        edited_name = f"edited_{int(time.time())}_{filename}"
        edited_url = upload_edited_to_vault(edited_mp4, edited_name)
        print(f"Uploaded edited asset: {edited_name}")

    return edited_url


def publish_reel(entry: str) -> str:
    raw_video_url = entry.split("|", 1)[0].strip()
    video_url = prepare_edited_video(raw_video_url)
    if video_url is None:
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
        if video_url != raw_video_url:
            delete_release_asset(video_url)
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
            if video_url != raw_video_url:
                delete_release_asset(video_url)
            return "FAILED"
        time.sleep(10)
    else:
        print("Timed out waiting for processing.")
        if video_url != raw_video_url:
            delete_release_asset(video_url)
        return "FAILED"

    pub = requests.post(
        f"{BASE_URL}/{IG_USER_ID}/media_publish",
        params={"creation_id": container_id, "access_token": ACCESS_TOKEN},
    ).json()
    if "id" not in pub:
        print(f"Publish failed: {pub}")
        if video_url != raw_video_url:
            delete_release_asset(video_url)
        return "FAILED"

    print(f"Published Media ID: {pub['id']}")
    delete_release_asset(raw_video_url)
    if video_url != raw_video_url:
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
