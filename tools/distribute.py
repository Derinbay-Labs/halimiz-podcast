"""Post today's episode to the API channels (ADR 0001): YouTube Shorts.

Standard library only. Takes today's Istanbul date and never a date argument, so a back-dated or
catch-up episode is never posted. Idempotent: a channel with an id in episodes/<date>/posts.json
is skipped, and YouTube's latest uploads are checked for today's title before uploading.

Environment: ENABLED_CHANNELS (comma list, default none), YOUTUBE_CLIENT_ID,
YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN, YOUTUBE_API_KEY, GITHUB_REPOSITORY, GH_TOKEN.
Usage: python tools/distribute.py [--dry-run]
"""
import json
import os
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ISTANBUL = timezone(timedelta(hours=3))  # no DST; zoneinfo needs tzdata on some runners
YOUTUBE_CHANNEL_ID = "UC2XMdwm1ir56RYxp6kAdtTA"
ORDER = ("youtube", "linkedin")
ASSETS = ("audiogram.mp4", "quote.png")


def today_istanbul():
    return datetime.now(ISTANBUL).date().isoformat()


def request(req, timeout=300):
    """The one HTTP seam; tests patch it. Returns (status, headers, body bytes)."""
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.headers, r.read()


def error_detail(exc):
    """Name a failure without echoing text that could carry a token: the exception class, and for
    an HTTP error its status and the error body's numeric code, subcode and type (never message)."""
    if not isinstance(exc, urllib.error.HTTPError):
        return type(exc).__name__
    parts = [f"HTTPError {exc.code}"]
    try:
        body = json.loads(exc.read() or b"{}")
    except (ValueError, OSError):
        body = {}
    err = body.get("error") if isinstance(body, dict) else None
    if not isinstance(err, dict):  # e.g. Google's token endpoint: {"error": "invalid_grant"}
        err = {}
    for key in ("code", "error_subcode", "type"):
        value = err.get(key)
        if isinstance(value, int) or (isinstance(value, str) and value.isidentifier()):
            parts.append(f"{key}={value}")
    return " ".join(parts)


def release_assets(date):
    """Return {name: updated_at} of the release `date`."""
    repo = os.environ["GITHUB_REPOSITORY"]
    out = subprocess.run(["gh", "api", f"repos/{repo}/releases/tags/{date}"],
                         check=True, capture_output=True, text=True).stdout
    return {a["name"]: a["updated_at"] for a in json.loads(out).get("assets", [])}


def clip_commit_time(root, date):
    out = subprocess.run(["git", "log", "-1", "--format=%cI", "--", f"episodes/{date}/clip.json"],
                         cwd=root, capture_output=True, text=True, check=True).stdout.strip()
    return datetime.fromisoformat(out) if out else None


def ready(root, date, assets=release_assets, clip_time=clip_commit_time):
    """Return None when the episode may be posted, else the reason it is skipped."""
    if not (root / "episodes" / date / "social.json").is_file():
        return f"no episodes/{date}/social.json"
    have = assets(date)
    missing = [a for a in ASSETS if a not in have]
    if missing:
        return f"release {date} lacks {', '.join(missing)}"
    if (root / "episodes" / date / "clip.json").is_file():
        committed = clip_time(root, date)
        if committed is not None:
            for name in ASSETS:
                updated = datetime.fromisoformat(have[name].replace("Z", "+00:00"))
                if updated < committed:
                    return f"{name} is older than clip.json, re-render pending"
    return None


def youtube_token():
    body = urllib.parse.urlencode({
        "client_id": os.environ["YOUTUBE_CLIENT_ID"],
        "client_secret": os.environ["YOUTUBE_CLIENT_SECRET"],
        "refresh_token": os.environ["YOUTUBE_REFRESH_TOKEN"],
        "grant_type": "refresh_token"}).encode()
    _, _, data = request(urllib.request.Request("https://oauth2.googleapis.com/token", data=body), 60)
    return json.loads(data)["access_token"]


def youtube_already_posted(title):
    """Return the video id when one of the channel's latest uploads carries today's title."""
    query = urllib.parse.urlencode({
        "part": "snippet", "maxResults": 10, "key": os.environ["YOUTUBE_API_KEY"],
        "playlistId": "UU" + YOUTUBE_CHANNEL_ID[2:]})
    _, _, data = request(urllib.request.Request(
        f"https://www.googleapis.com/youtube/v3/playlistItems?{query}"), 60)
    return find_upload(json.loads(data).get("items", []), title)


def find_upload(items, title):
    for item in items:
        if item["snippet"]["title"].strip() == title.strip():
            return item["snippet"]["resourceId"]["videoId"]
    return None


def video_resource(social):
    return {
        "snippet": {"title": social["title"], "description": social["description"],
                    "categoryId": "28"},
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False,
                   "containsSyntheticMedia": True}}


def youtube_upload(token, social, video):
    meta = json.dumps(video_resource(social)).encode()
    head = {"Authorization": f"Bearer {token}", "Content-Type": "application/json; charset=UTF-8",
            "X-Upload-Content-Type": "video/mp4", "X-Upload-Content-Length": str(len(video))}
    _, headers, _ = request(urllib.request.Request(
        "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
        data=meta, headers=head, method="POST"), 120)
    put = urllib.request.Request(headers["Location"], data=video, method="PUT",
                                 headers={"Content-Type": "video/mp4"})
    _, _, data = request(put, 900)
    return json.loads(data)["id"]


def post_youtube(root, date, social, dry_run):
    title = social["title"]
    existing = youtube_already_posted(title)
    if existing:
        return existing
    if dry_run:
        print(f"dry-run: would upload youtube Short '{title}'")
        return None
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["gh", "release", "download", date, "-p", "audiogram.mp4", "-D", tmp,
                        "--repo", os.environ["GITHUB_REPOSITORY"]], check=True)
        video = (Path(tmp) / "audiogram.mp4").read_bytes()
    return youtube_upload(youtube_token(), social, video)


POSTERS = {"youtube": (post_youtube, lambda vid: f"https://youtube.com/shorts/{vid}")}


def commit_posts(root, date):
    path = f"episodes/{date}/posts.json"
    git = ["git", "-c", "user.name=Derinbay Labs", "-c", "user.email=podcast@derinbay.com"]
    subprocess.run([*git, "add", path], cwd=root, check=True)
    subprocess.run([*git, "commit", "-qm", f"Dağıtım: {date}"], cwd=root, check=True)
    for _ in range(3):
        pulled = subprocess.run([*git, "pull", "-q", "--rebase", "origin", "master"], cwd=root)
        if pulled.returncode == 0 and subprocess.run(
                [*git, "push", "-q", "origin", "HEAD:master"], cwd=root).returncode == 0:
            return
    raise RuntimeError("could not push posts.json")


def run(root, date, channels, dry_run=False, commit=commit_posts, check=ready):
    """Post each enabled channel once. Returns the list of failed channels."""
    reason = check(root, date)
    if reason:
        print(f"distribute: skipped, {reason}")
        return []
    social = json.loads((root / "episodes" / date / "social.json").read_text(encoding="utf-8"))
    posts_path = root / "episodes" / date / "posts.json"
    posts = json.loads(posts_path.read_text(encoding="utf-8")) if posts_path.is_file() else {}
    failed = []
    for name in ORDER:
        if name not in channels or name not in POSTERS:
            continue
        if posts.get(name, {}).get("id"):
            print(f"distribute: {name} already posted")
            continue
        if name not in social:
            print(f"distribute: {name} skipped, no {name} entry in social.json")
            continue
        post, url = POSTERS[name]
        try:
            post_id = post(root, date, social[name], dry_run)
            if not post_id:
                continue
            posts[name] = {"id": post_id, "url": url(post_id),
                           "at": datetime.now(ISTANBUL).isoformat(timespec="seconds")}
            posts_path.write_text(json.dumps(posts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            commit(root, date)
            print(f"distribute: {name} posted")
        except Exception as exc:  # never the message: it could echo a token
            print(f"distribute: {name} failed ({error_detail(exc)})", file=sys.stderr)
            failed.append(name)
    return failed


def main(argv):
    channels = {c.strip() for c in os.environ.get("ENABLED_CHANNELS", "").split(",") if c.strip()}
    failed = run(ROOT, today_istanbul(), channels, dry_run="--dry-run" in argv)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
