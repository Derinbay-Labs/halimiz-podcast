"""Post today's episode to the API channels (ADR 0001): YouTube Shorts and the LinkedIn page post.

Standard library only. Takes today's Istanbul date and never a date argument, so a back-dated or
catch-up episode is never posted. Idempotent: a channel with an id in episodes/<date>/posts.json
is skipped, and each platform's latest posts are checked for today's post before posting.

Environment: ENABLED_CHANNELS (comma list, default none), YOUTUBE_CLIENT_ID,
YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN, YOUTUBE_API_KEY, LINKEDIN_CLIENT_ID,
LINKEDIN_CLIENT_SECRET, LINKEDIN_REFRESH_TOKEN, GITHUB_REPOSITORY, GH_TOKEN.
Usage: python tools/distribute.py [--dry-run]
"""
import json
import os
import re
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
LINKEDIN_ORG = "urn:li:organization:145420215"  # the HAL'imiz Ne Olacak? page
# LinkedIn sunsets each version about a year after release; Renovate does not bump it (ADR 0001).
LINKEDIN_VERSION = "202611"
LINKEDIN_API = "https://api.linkedin.com/rest"
# Little Text Format reserved characters (LinkedIn Posts API). "#" is left as is: a plain #tag
# becomes a hashtag, which is what the texts mean.
LITTLE_TEXT_RESERVED = '\\|{}@[]()<>*_~"'
ORDER = ("youtube", "linkedin")
ASSETS = ("audiogram.mp4", "quote.png")


def today_istanbul():
    return datetime.now(ISTANBUL).date().isoformat()


def request(req, timeout=300):
    """The one HTTP seam; tests patch it. Returns (status, headers, body bytes)."""
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.headers, r.read()


def safe_token(value):
    """True for an error code or field path: identifier characters, dots and slashes only."""
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_./-]{1,100}", value))


def error_detail(exc):
    """Name a failure without echoing text that could carry a token: the exception class, and for
    an HTTP error its status, the endpoint (host and path, never the query) and the error body's
    codes, type and failing field paths (never message or description)."""
    if not isinstance(exc, urllib.error.HTTPError):
        return type(exc).__name__
    parts = [f"HTTPError {exc.code}"]
    url = urllib.parse.urlsplit(exc.url or "")
    if url.netloc:
        parts.append(f"at {url.netloc}{url.path}")
    try:
        body = json.loads(exc.read() or b"{}")
    except (ValueError, OSError):
        body = {}
    if not isinstance(body, dict):
        body = {}
    # Graph nests the fields under "error"; LinkedIn puts them at the top level; an OAuth token
    # endpoint (Google, LinkedIn) answers {"error": "invalid_grant"}.
    if safe_token(body.get("error")):
        parts.append(f"error={body['error']}")
    err = body["error"] if isinstance(body.get("error"), dict) else body
    for key in ("code", "error_subcode", "type", "serviceErrorCode", "errorDetailType"):
        value = err.get(key)
        if isinstance(value, int) or safe_token(value):
            parts.append(f"{key}={value}")
    # A LinkedIn validation error lists each rejected field under errorDetails.inputErrors.
    details = err.get("errorDetails")
    for item in (details.get("inputErrors") if isinstance(details, dict) else None) or []:
        if not isinstance(item, dict):
            continue
        source = item.get("input")
        where = source.get("inputPath") if isinstance(source, dict) else None
        path = where.get("fieldPath") if isinstance(where, dict) else None
        named = [v for v in (path, item.get("code")) if safe_token(v)]
        if named:
            parts.append("input=" + ":".join(named))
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


def download_asset(date, name):
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["gh", "release", "download", date, "-p", name, "-D", tmp,
                        "--repo", os.environ["GITHUB_REPOSITORY"]], check=True)
        return (Path(tmp) / name).read_bytes()


def post_youtube(root, date, social, dry_run):
    title = social["title"]
    existing = youtube_already_posted(title)
    if existing:
        return existing
    if dry_run:
        print(f"dry-run: would upload youtube Short '{title}'")
        return None
    return youtube_upload(youtube_token(), social, download_asset(date, "audiogram.mp4"))


def episode_url(date):
    return f"https://halimiz.derinbay.com/bolum/{date}/"


def little_text(text):
    """Escape text for a LinkedIn commentary, which is parsed as Little Text Format."""
    return "".join("\\" + c if c in LITTLE_TEXT_RESERVED else c for c in text)


def linkedin_token():
    body = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "refresh_token": os.environ["LINKEDIN_REFRESH_TOKEN"],
        "client_id": os.environ["LINKEDIN_CLIENT_ID"],
        "client_secret": os.environ["LINKEDIN_CLIENT_SECRET"]}).encode()
    _, _, data = request(urllib.request.Request(
        "https://www.linkedin.com/oauth/v2/accessToken", data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"}), 60)
    return json.loads(data)["access_token"]


def linkedin_headers(token, **extra):
    return {"Authorization": f"Bearer {token}", "Linkedin-Version": LINKEDIN_VERSION,
            "X-Restli-Protocol-Version": "2.0.0", **extra}


def linkedin_already_posted(token, url):
    """Return the post URN when one of the page's latest posts links today's episode page."""
    query = urllib.parse.urlencode({"q": "author", "author": LINKEDIN_ORG, "count": 10,
                                    "sortBy": "CREATED"})
    _, _, data = request(urllib.request.Request(
        f"{LINKEDIN_API}/posts?{query}",
        headers=linkedin_headers(token, **{"X-RestLi-Method": "FINDER"})), 60)
    return find_linkedin_post(json.loads(data).get("elements", []), url)


def find_linkedin_post(elements, url):
    for post in elements:
        article = (post.get("content") or {}).get("article") or {}
        if article.get("source") == url or url in post.get("commentary", "").replace("\\", ""):
            return post["id"]
    return None


def linkedin_upload_image(token, png, wait=2, tries=30, sleep=time.sleep):
    """Upload the card image for the page and return its URN once LinkedIn marks it AVAILABLE."""
    body = json.dumps({"initializeUploadRequest": {"owner": LINKEDIN_ORG}}).encode()
    _, _, data = request(urllib.request.Request(
        f"{LINKEDIN_API}/images?action=initializeUpload", data=body, method="POST",
        headers=linkedin_headers(token, **{"Content-Type": "application/json"})), 60)
    value = json.loads(data)["value"]
    # The upload takes the raw image bytes; without an explicit type urllib sends
    # application/x-www-form-urlencoded, which the upload endpoint rejects with 400.
    request(urllib.request.Request(value["uploadUrl"], data=png, method="PUT",
                                   headers={"Authorization": f"Bearer {token}",
                                            "Content-Type": "image/png"}), 120)
    urn = value["image"]
    for _ in range(tries):
        _, _, data = request(urllib.request.Request(
            f"{LINKEDIN_API}/images/{urllib.parse.quote(urn, safe='')}",
            headers=linkedin_headers(token)), 60)
        status = json.loads(data).get("status")
        if status == "AVAILABLE":
            return urn
        if status == "PROCESSING_FAILED":
            raise RuntimeError("linkedin image processing failed")
        sleep(wait)
    raise RuntimeError("linkedin image not available in time")


def linkedin_post_body(social, url, image):
    return {
        "author": LINKEDIN_ORG,
        "commentary": little_text(social["text"]),
        "visibility": "PUBLIC",
        "distribution": {"feedDistribution": "MAIN_FEED", "targetEntities": [],
                         "thirdPartyDistributionChannels": []},
        # The Posts API does not scrape links: the episode page card is set explicitly.
        "content": {"article": {"source": url, "thumbnail": image, "title": social["title"],
                                "description": social["description"]}},
        "lifecycleState": "PUBLISHED",
        "isReshareDisabledByAuthor": False}


def linkedin_create_post(token, social, url, image):
    body = json.dumps(linkedin_post_body(social, url, image)).encode()
    _, headers, _ = request(urllib.request.Request(
        f"{LINKEDIN_API}/posts", data=body, method="POST",
        headers=linkedin_headers(token, **{"Content-Type": "application/json"})), 60)
    return headers["x-restli-id"]


def post_linkedin(root, date, social, dry_run):
    token = linkedin_token()
    url = episode_url(date)
    existing = linkedin_already_posted(token, url)
    if existing:
        return existing
    if dry_run:
        print(f"dry-run: would post linkedin page post for {url}")
        return None
    image = linkedin_upload_image(token, download_asset(date, "quote.png"))
    return linkedin_create_post(token, social, url, image)


POSTERS = {"youtube": (post_youtube, lambda vid: f"https://youtube.com/shorts/{vid}"),
           "linkedin": (post_linkedin, lambda urn: f"https://www.linkedin.com/feed/update/{urn}/")}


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
