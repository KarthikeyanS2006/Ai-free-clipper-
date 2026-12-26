# Simple GitHub Actions Setup

Go to the **Actions** tab in this repository. There are 3 simple workflows you can run with one click (**Run workflow**):

---

## 1. Download Videos to Release (`1. Download Videos to Release`)
- Paste one or more video links (comma-separated or space-separated).
- Set the Release tag (default: `video-input`).
- It downloads the videos as `.mp4` and saves them in that GitHub Release.
- *Note: If YouTube asks to sign in on GitHub's cloud runner, upload the `.mp4` directly to the `video-input` Release manually.*

## 2. Generate Clips & Upload to GitHub (`2. Generate Clips & Upload to GitHub`)
- Choose the input Release tag (`video-input`), number of clips (default: `5`), length (`30` seconds), and caption language (`English`, `Hindi`, `Urdu`, or `same`).
- It unzips `free-ai-clipper-kit.zip`, generates the vertical 1080×1920 MP4 clips with captions, and uploads them to:
  - the **`clips-output`** GitHub Release (direct downloads)
  - the workflow's **Artifacts** (`generated-clips`, 14-day retention)

## 3. Publish Clips to YouTube / Instagram (`3. Publish Clips to YouTube / Instagram`)
- Choose the clips Release tag (`clips-output`), which clip (`all` or a filename), platform (`youtube`, `instagram`, or `both`), title, description/hashtags, and YouTube privacy (`private` by default).

### Required Secrets (only for Workflow 3)
Add these in **Settings → Secrets and variables → Actions → New repository secret**:

- **For YouTube Shorts:**
  - `YOUTUBE_CLIENT_ID`
  - `YOUTUBE_CLIENT_SECRET`
  - `YOUTUBE_REFRESH_TOKEN`
- **For Instagram Reels** *(requires a public repo so the Release URL is publicly reachable by Meta)*:
  - `INSTAGRAM_USER_ID`
  - `INSTAGRAM_ACCESS_TOKEN`
