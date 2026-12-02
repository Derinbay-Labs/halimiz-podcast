"""Post today's episode to the API channels (ADR 0001): YouTube Shorts and Instagram Reels.

Standard library only. Takes today's Istanbul date and never a date argument, so a back-dated or
catch-up episode is never posted. Idempotent: a channel with an id in episodes/<date>/posts.json
is skipped, and YouTube's latest uploads are checked for today's title before uploading.

Environment: ENABLED_CHANNELS (comma list, default none), YOUTUBE_CLIENT_ID,
YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN, YOUTUBE_API_KEY, INSTAGRAM_TOKEN (system-user
token, never expires), INSTAGRAM_USER_ID, GITHUB_REPOSITORY, GH_TOKEN.
Usage: python tools/distribute.py [--dry-run | --probe instagram]
--probe instagram creates the Reel container, waits for FINISHED and never publishes.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ISTANBUL = timezone(timedelta(hours=3))  # no DST; zoneinfo needs tzdata on some runners
YOUTUBE_CHANNEL_ID = "UC2XMdwm1ir56RYxp6kAdtTA"
GRAPH = "https://graph.facebook.com/v25.0"
ORDER = ("youtube", "instagram", "linkedin")
ASSETS = ("audiogram.mp4", "quote.png")


def today_istanbul():
    return datetime.now(ISTANBUL).date().isoformat()


def request(req, timeout=300):
    """The one HTTP seam; tests patch it. Returns (status, headers, body bytes)."""
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.headers, r.read()


def error_detail(exc):
    """Name a failure without echoing text that could carry a token: the exception class, and for
    an HTTP error its status and the Graph error's numeric code, subcode and type (never message)."""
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


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def resolve_redirect(url):
    """Return the Location a URL answers 302 with (the signed release asset URL)."""
    try:
        with urllib.request.build_opener(_NoRedirect).open(urllib.request.Request(url), timeout=60):
            return url
    except urllib.error.HTTPError as err:
        if err.code in (301, 302, 303, 307, 308) and err.headers.get("Location"):
            return err.headers["Location"]
        raise


def graph(path, token, params=None, post=False):
    """One Graph API call. The token travels in a header, never in the URL."""
    head = {"Authorization": f"Bearer {token}"}
    if post:
        req = urllib.request.Request(f"{GRAPH}/{path}", data=urllib.parse.urlencode(params or {}).encode(),
                                     headers=head, method="POST")
    else:
        req = urllib.request.Request(f"{GRAPH}/{path}?{urllib.parse.urlencode(params or {})}", headers=head)
    _, _, data = request(req, 120)
    return json.loads(data)


def instagram_already_posted(token, ig_id, caption):
    """Return (media id, permalink) when one of the account's latest media carries today's caption."""
    items = graph(f"{ig_id}/media", token, {"fields": "caption,permalink,timestamp", "limit": 5}).get("data", [])
    for item in items:
        if (item.get("caption") or "").strip() == caption.strip():
            return item["id"], item.get("permalink", "")
    return None


def instagram_container(token, ig_id, date, caption):
    """Create the Reels container from the release assets' freshly resolved signed URLs."""
    base = f"https://github.com/{os.environ['GITHUB_REPOSITORY']}/releases/download/{date}"
    return graph(f"{ig_id}/media", token, {
        "media_type": "REELS", "video_url": resolve_redirect(f"{base}/audiogram.mp4"),
        "cover_url": resolve_redirect(f"{base}/quote.png"), "caption": caption,
        "share_to_feed": "true"}, post=True)["id"]


def instagram_wait(token, container, sleep=time.sleep, tries=5):
    """Poll once a minute, up to `tries` minutes. Returns FINISHED, raises on ERROR/EXPIRED/timeout."""
    for attempt in range(tries + 1):
        status = graph(container, token, {"fields": "status_code"}).get("status_code")
        if status == "FINISHED":
            return status
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"instagram container {status}")
        if attempt < tries:
            sleep(60)
    raise TimeoutError("instagram container not FINISHED in time")


def post_instagram(root, date, social, dry_run, sleep=time.sleep):
    token, ig_id = os.environ.get("INSTAGRAM_TOKEN"), os.environ.get("INSTAGRAM_USER_ID")
    if not token or not ig_id:
        print("distribute: instagram skipped, INSTAGRAM_TOKEN or INSTAGRAM_USER_ID missing")
        return None
    caption = social["caption"]
    existing = instagram_already_posted(token, ig_id, caption)
    if existing:
        return existing
    if dry_run:
        print("dry-run: would publish instagram Reel")
        return None
    container = instagram_container(token, ig_id, date, caption)
    instagram_wait(token, container, sleep)
    media_id = graph(f"{ig_id}/media_publish", token, {"creation_id": container}, post=True)["id"]
    link = graph(media_id, token, {"fields": "permalink"}).get("permalink", "")
    return media_id, link


def probe_instagram(date, sleep=time.sleep):
    """Create a container and wait for FINISHED; never publishes. Prints only the status."""
    token, ig_id = os.environ.get("INSTAGRAM_TOKEN"), os.environ.get("INSTAGRAM_USER_ID")
    if not token or not ig_id:
        print("probe: INSTAGRAM_TOKEN or INSTAGRAM_USER_ID missing", file=sys.stderr)
        return 1
    try:
        print(f"probe: instagram {instagram_wait(token, instagram_container(token, ig_id, date, 'probe'), sleep)}")
        return 0
    except Exception as exc:  # status only: a message could echo a token
        print(f"probe: instagram failed ({error_detail(exc)}: {exc if isinstance(exc, RuntimeError) else ''})")
        return 1


POSTERS = {"youtube": (post_youtube, lambda vid: f"https://youtube.com/shorts/{vid}"),
           "instagram": (post_instagram, lambda mid: "")}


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
            post_id, link = post_id if isinstance(post_id, tuple) else (post_id, url(post_id))
            posts[name] = {"id": post_id, "url": link,
                           "at": datetime.now(ISTANBUL).isoformat(timespec="seconds")}
            posts_path.write_text(json.dumps(posts, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            commit(root, date)
            print(f"distribute: {name} posted")
        except Exception as exc:  # never the message: it could echo a token
            print(f"distribute: {name} failed ({error_detail(exc)})", file=sys.stderr)
            failed.append(name)
    return failed


def main(argv):
    if "--probe" in argv:
        if argv[argv.index("--probe") + 1:][:1] != ["instagram"]:
            print("usage: --probe instagram", file=sys.stderr)
            return 2
        return probe_instagram(today_istanbul())
    channels = {c.strip() for c in os.environ.get("ENABLED_CHANNELS", "").split(",") if c.strip()}
    failed = run(ROOT, today_istanbul(), channels, dry_run="--dry-run" in argv)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
