"""One-time YouTube consent: store the OAuth client and a refresh token as repo secrets.

Usage: python tools/oauth_bootstrap.py youtube <client_secret.json>
<client_secret.json> is the Desktop-app OAuth client downloaded from the GCP console. The client
and the refresh token are read only inside this process and piped to `gh secret set` on stdin;
nothing is printed or written to disk. Needs the consent screen In production (ADR 0001).
"""
import http.server
import json
import secrets
import subprocess
import sys
import urllib.parse
import urllib.request
import webbrowser

REPO = "Derinbay-Labs/halimiz-podcast"
SCOPE = "https://www.googleapis.com/auth/youtube.upload"


def set_secret(name, value):
    subprocess.run(["gh", "secret", "set", name, "--repo", REPO], input=value.encode(), check=True)


def listener(state):
    class Handler(http.server.BaseHTTPRequestHandler):
        code = None

        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get("state") == [state] and "code" in q:
                Handler.code = q["code"][0]
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"Done. You can close this tab.")

        def log_message(self, *args):
            pass

    return http.server.HTTPServer(("127.0.0.1", 0), Handler), Handler


def youtube(path):
    with open(path, encoding="utf-8") as f:
        client = json.load(f)["installed"]
    state = secrets.token_urlsafe(16)
    server, handler = listener(state)
    redirect = f"http://127.0.0.1:{server.server_port}"
    webbrowser.open("https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": client["client_id"], "redirect_uri": redirect, "response_type": "code",
        "scope": SCOPE, "access_type": "offline", "prompt": "consent", "state": state}))
    while handler.code is None:
        server.handle_request()
    body = urllib.parse.urlencode({
        "code": handler.code, "client_id": client["client_id"],
        "client_secret": client["client_secret"], "redirect_uri": redirect,
        "grant_type": "authorization_code"}).encode()
    with urllib.request.urlopen(urllib.request.Request(client["token_uri"], data=body), timeout=60) as r:
        refresh = json.load(r).get("refresh_token")
    if not refresh:
        sys.exit("oauth_bootstrap: no refresh token returned; revoke the app's access and retry")
    set_secret("YOUTUBE_CLIENT_ID", client["client_id"])
    set_secret("YOUTUBE_CLIENT_SECRET", client["client_secret"])
    set_secret("YOUTUBE_REFRESH_TOKEN", refresh)
    print("youtube secrets stored")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "youtube":
        sys.exit(__doc__)
    youtube(sys.argv[2])
