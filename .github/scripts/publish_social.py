import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import requests


def get_all_release_assets(repo: str, tag: str, token: str) -> list[dict]:
    resp = requests.get(
        f"https://api.github.com/repos/{repo}/releases/tags/{tag}",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json().get("assets", [])


def get_release_assets(repo: str, tag: str, token: str) -> list[dict]:
    return [a for a in get_all_release_assets(repo, tag, token) if a["name"].endswith(".mp4")]


def download_asset(tag: str, name: str, out_dir: Path) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["gh", "release", "download", tag, "--pattern", name, "--dir", str(out_dir), "--clobber"],
        check=True,
    )
    return out_dir / name


def upload_youtube(
    file_path: Path,
    title: str,
    description: str,
    privacy: str,
    tags: list[str] | None = None,
    thumbnail_path: Path | None = None,
) -> None:
    client_id = os.environ.get("YOUTUBE_CLIENT_ID")
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET")
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN")
    if not (client_id and client_secret and refresh_token):
        print(
            "::error::Missing YouTube secrets. Add YOUTUBE_CLIENT_ID, YOUTUBE_CLIENT_SECRET, "
            "and YOUTUBE_REFRESH_TOKEN in Settings -> Secrets and variables -> Actions."
        )
        sys.exit(1)

    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=client_id,
        client_secret=client_secret,
        scopes=["https://www.googleapis.com/auth/youtube.upload"],
    )
    youtube = build("youtube", "v3", credentials=creds)

    snippet: dict = {
        "title": title[:100],
        "description": description,
        "categoryId": "22",
    }
    if tags:
        # YouTube enforces a 500-character total limit across all tags.
        clean_tags: list[str] = []
        total_len = 0
        for raw in tags:
            t = raw.strip().lstrip("#")
            if not t:
                continue
            cost = len(t) + (1 if clean_tags else 0)
            if total_len + cost > 480:
                break
            clean_tags.append(t)
            total_len += cost
        if clean_tags:
            snippet["tags"] = clean_tags

    body = {
        "snippet": snippet,
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(str(file_path), mimetype="video/mp4", resumable=True)
    req = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        _, response = req.next_chunk()
    video_id = response["id"]
    is_short = "#shorts" in description.lower()
    if is_short:
        print(f"Uploaded to YouTube: https://youtube.com/shorts/{video_id}")
    else:
        print(f"Uploaded to YouTube: https://youtu.be/{video_id}")

    if thumbnail_path and thumbnail_path.is_file():
        mime = "image/png" if thumbnail_path.suffix.lower() == ".png" else "image/jpeg"
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(str(thumbnail_path), mimetype=mime),
            ).execute()
            print(f"Uploaded custom thumbnail: {thumbnail_path.name}")
        except Exception as exc:
            print(f"::warning::Video uploaded, but custom thumbnail failed for {video_id}: {exc}")


def upload_instagram(video_url: str, caption: str) -> None:
    ig_user_id = os.environ.get("INSTAGRAM_USER_ID")
    access_token = os.environ.get("INSTAGRAM_ACCESS_TOKEN")
    if not (ig_user_id and access_token):
        print(
            "::error::Missing Instagram secrets. Add INSTAGRAM_USER_ID and "
            "INSTAGRAM_ACCESS_TOKEN in Settings -> Secrets and variables -> Actions."
        )
        sys.exit(1)

    # 1. Create Reel media container
    create_resp = requests.post(
        f"https://graph.facebook.com/v21.0/{ig_user_id}/media",
        data={
            "media_type": "REELS",
            "video_url": video_url,
            "caption": caption,
            "access_token": access_token,
        },
        timeout=60,
    )
    create_resp.raise_for_status()
    creation_id = create_resp.json()["id"]
    print(f"Created Instagram Reel container: {creation_id}")

    # 2. Wait until processing finishes
    for _ in range(30):
        status_resp = requests.get(
            f"https://graph.facebook.com/v21.0/{creation_id}",
            params={"fields": "status_code", "access_token": access_token},
            timeout=30,
        )
        status_resp.raise_for_status()
        status = status_resp.json().get("status_code")
        print(f"Instagram status: {status}")
        if status == "FINISHED":
            break
        if status == "ERROR":
            raise RuntimeError(f"Instagram processing failed: {status_resp.text}")
        time.sleep(10)

    # 3. Publish Reel
    pub_resp = requests.post(
        f"https://graph.facebook.com/v21.0/{ig_user_id}/media_publish",
        data={"creation_id": creation_id, "access_token": access_token},
        timeout=60,
    )
    pub_resp.raise_for_status()
    print(f"Published Instagram Reel ID: {pub_resp.json().get('id')}")


def delete_asset(tag: str, name: str) -> None:
    subprocess.run(
        ["gh", "release", "delete-asset", tag, name, "--yes"],
        check=True,
    )
    print(f"Deleted uploaded clip from release '{tag}': {name}")


def _clip_sort_key(asset: dict) -> tuple[int, str]:
    match = re.match(r"(?:clip|part)_(\d+)_", asset["name"])
    return (int(match.group(1)), asset["name"]) if match else (10**9, asset["name"])


def main() -> None:
    repo = os.environ["GITHUB_REPOSITORY"]
    token = os.environ["GH_TOKEN"]
    tag = os.environ["CLIPS_TAG"]
    clip_file = os.environ.get("CLIP_FILE", "all").strip()
    platform = os.environ["PLATFORM"]
    base_title = os.environ["POST_TITLE"].strip()
    description = os.environ.get("POST_DESCRIPTION", "").strip()
    raw_tags = os.environ.get("POST_TAGS", "").strip()
    tags = [t.strip() for t in raw_tags.split(",") if t.strip()] if raw_tags else []
    privacy = os.environ.get("YOUTUBE_PRIVACY", "private")
    delete_after_upload = os.environ.get("DELETE_AFTER_UPLOAD", "false").lower() == "true"
    max_uploads = int(os.environ.get("MAX_UPLOADS", "0") or "0")

    all_assets = get_all_release_assets(repo, tag, token)
    asset_names = {a["name"] for a in all_assets}
    assets = sorted([a for a in all_assets if a["name"].endswith(".mp4")], key=_clip_sort_key)
    if delete_after_upload:
        assets = [a for a in assets if not a["name"].lower().startswith("videoplayback")]
    if clip_file and clip_file.lower() != "all":
        assets = [a for a in assets if a["name"] == clip_file]
    if not assets:
        if delete_after_upload:
            print(f"No remaining .mp4 clips in release '{tag}'. Nothing to publish.")
            return
        print(f"::error::No matching .mp4 clips found in release '{tag}'.")
        sys.exit(1)

    total_pending = len(assets)
    if max_uploads > 0:
        assets = assets[:max_uploads]

    dl_dir = Path("publish_tmp")
    uploaded_count = 0
    for idx, asset in enumerate(assets, start=1):
        name = asset["name"]
        stem = Path(name).stem
        video_url = asset["browser_download_url"]
        thumb_name = None
        for ext in (".jpg", ".jpeg", ".png"):
            candidate = f"{stem}{ext}"
            if candidate in asset_names:
                thumb_name = candidate
                break

        part_match = re.match(r"part_(\d+)_", name)
        clip_match = re.match(r"clip_(\d+)_", name)
        if max_uploads > 0 and part_match:
            title = f"{base_title} Part {int(part_match.group(1))}"
        elif max_uploads > 0 and clip_match:
            title = f"{base_title} #{int(clip_match.group(1))}"
        else:
            title = base_title if len(assets) == 1 else f"{base_title} #{idx}"
        caption = f"{title}\n\n{description}".strip()
        print(f"\n=== Processing {name} ({idx}/{len(assets)}, {total_pending} pending) ===")

        if platform in ("youtube", "both"):
            local_path = download_asset(tag, name, dl_dir)
            thumb_path = download_asset(tag, thumb_name, dl_dir) if thumb_name else None
            if thumb_path is None:
                for ext in (".jpg", ".jpeg", ".png"):
                    local_thumb = Path(".github/assets/thumbnails") / f"{stem}{ext}"
                    if local_thumb.is_file():
                        thumb_path = local_thumb
                        break
            try:
                upload_youtube(local_path, title, description, privacy, tags=tags, thumbnail_path=thumb_path)
            except Exception as exc:
                if "uploadLimitExceeded" in str(exc) and delete_after_upload:
                    remaining = total_pending - uploaded_count
                    print(
                        f"::warning::YouTube daily upload limit reached after uploading {uploaded_count} clip(s). "
                        f"{remaining} clip(s) remain in '{tag}' for the next scheduled run."
                    )
                    return
                raise

        if platform in ("instagram", "both"):
            upload_instagram(video_url, caption)

        uploaded_count += 1
        if delete_after_upload:
            delete_asset(tag, name)
            if thumb_name:
                delete_asset(tag, thumb_name)


if __name__ == "__main__":
    main()
