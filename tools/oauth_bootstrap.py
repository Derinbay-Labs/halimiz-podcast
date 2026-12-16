"""One-time consent: store an OAuth client and its refresh token as repo secrets (ADR 0001).

Usage: python tools/oauth_bootstrap.py youtube <client_secret.json>
       python tools/oauth_bootstrap.py linkedin <client_id>
youtube: <client_secret.json> is the Desktop-app OAuth client downloaded from the GCP console;
needs the consent screen In production.
linkedin: <client_id> is the "HAL'imiz Publisher" app's Client ID; the Client Secret is asked
for without echo. The app's Auth tab must list the redirect URL http://localhost:8766/callback
(8765 is taken by the newtab helper, which always runs on kobe).
Sign in as an admin of the HAL'imiz page. The refresh token lives 365 days from this consent.
Client and tokens are read only inside this process and piped to `gh secret set` on stdin;
nothing is printed or written to disk.
"""
import getpass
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
LINKEDIN_PORT = 8766  # not 8765: the newtab helper listens there on kobe
LINKEDIN_SCOPE = "w_organization_social r_organization_social"


def set_secret(name, value):
    subprocess.run(["gh", "secret", "set", name, "--repo", REPO], input=value.encode(), check=True)


def listener(state, port=0):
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

    return http.server.HTTPServer(("127.0.0.1", port), Handler), Handler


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


def linkedin(client_id):
    client_secret = getpass.getpass("LinkedIn Client Secret: ")
    state = secrets.token_urlsafe(16)
    server, handler = listener(state, LINKEDIN_PORT)
    redirect = f"http://localhost:{LINKEDIN_PORT}/callback"
    webbrowser.open("https://www.linkedin.com/oauth/v2/authorization?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect,
        "state": state, "scope": LINKEDIN_SCOPE}))
    while handler.code is None:
        server.handle_request()
    body = urllib.parse.urlencode({
        "grant_type": "authorization_code", "code": handler.code, "client_id": client_id,
        "client_secret": client_secret, "redirect_uri": redirect}).encode()
    req = urllib.request.Request("https://www.linkedin.com/oauth/v2/accessToken", data=body,
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=60) as r:
        refresh = json.load(r).get("refresh_token")
    if not refresh:
        sys.exit("oauth_bootstrap: LinkedIn returned no refresh token; the app is not enabled "
                 "for programmatic refresh tokens")
    set_secret("LINKEDIN_CLIENT_ID", client_id)
    set_secret("LINKEDIN_CLIENT_SECRET", client_secret)
    set_secret("LINKEDIN_REFRESH_TOKEN", refresh)
    print("linkedin secrets stored")


MODES = {"youtube": youtube, "linkedin": linkedin}

if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in MODES:
        sys.exit(__doc__)
    MODES[sys.argv[1]](sys.argv[2])
