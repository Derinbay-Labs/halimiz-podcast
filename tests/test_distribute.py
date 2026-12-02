import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import distribute  # noqa: E402

SOCIAL = {"date": "2026-12-02", "youtube": {"title": "Başlık", "description": "Açıklama"},
          "instagram": {"caption": "Açıklama #a"}}


def episode(root, date="2026-12-02", posts=None):
    d = Path(root) / "episodes" / date
    d.mkdir(parents=True)
    (d / "social.json").write_text(json.dumps(SOCIAL), encoding="utf-8")
    if posts is not None:
        (d / "posts.json").write_text(json.dumps(posts), encoding="utf-8")
    return d


class Ready(unittest.TestCase):
    def test_backdated_episode_has_no_social_json_for_today(self):
        with tempfile.TemporaryDirectory() as t:
            episode(t, "2026-11-30")
            self.assertIn("no episodes/2026-12-02", distribute.ready(Path(t), "2026-12-02"))

    def test_missing_asset(self):
        with tempfile.TemporaryDirectory() as t:
            episode(t)
            why = distribute.ready(Path(t), "2026-12-02", assets=lambda d: {"quote.png": "x"})
            self.assertIn("audiogram.mp4", why)

    def test_stale_assets_wait_for_rerender(self):
        with tempfile.TemporaryDirectory() as t:
            d = episode(t)
            (d / "clip.json").write_text("{}")
            have = {a: "2026-12-02T04:00:00Z" for a in distribute.ASSETS}
            commit = distribute.datetime.fromisoformat("2026-12-02T07:40:00+03:00")
            self.assertIn("re-render", distribute.ready(
                Path(t), "2026-12-02", assets=lambda d: have, clip_time=lambda r, d: commit))
            fresh = {a: "2026-12-02T04:50:00Z" for a in distribute.ASSETS}
            self.assertIsNone(distribute.ready(
                Path(t), "2026-12-02", assets=lambda d: fresh, clip_time=lambda r, d: commit))


class Run(unittest.TestCase):
    def run_it(self, root, reason=None):
        commit = mock.Mock()
        with mock.patch.object(distribute, "post_youtube", return_value="VID") as post, \
                mock.patch.dict(distribute.POSTERS, {"youtube": (post, distribute.POSTERS["youtube"][1])}):
            failed = distribute.run(Path(root), "2026-12-02", {"youtube"}, commit=commit,
                                    check=lambda r, d: reason)
        return failed, post, commit

    def test_posts_today_and_records_id(self):
        with tempfile.TemporaryDirectory() as t:
            d = episode(t)
            failed, post, commit = self.run_it(t)
            self.assertEqual(failed, [])
            post.assert_called_once()
            rec = json.loads((d / "posts.json").read_text())["youtube"]
            self.assertEqual(rec["id"], "VID")
            self.assertEqual(rec["url"], "https://youtube.com/shorts/VID")
            commit.assert_called_once()

    def test_not_ready_posts_nothing(self):
        with tempfile.TemporaryDirectory() as t:
            episode(t)
            _, post, _ = self.run_it(t, reason="no social.json")
            post.assert_not_called()

    def test_already_posted_is_skipped(self):
        with tempfile.TemporaryDirectory() as t:
            episode(t, posts={"youtube": {"id": "OLD"}})
            _, post, commit = self.run_it(t)
            post.assert_not_called()
            commit.assert_not_called()

    def test_disabled_channel_is_skipped(self):
        with tempfile.TemporaryDirectory() as t:
            episode(t)
            post = mock.Mock()
            with mock.patch.dict(distribute.POSTERS, {"youtube": (post, str)}):
                distribute.run(Path(t), "2026-12-02", set(), check=lambda r, d: None)
            post.assert_not_called()

    def test_channel_missing_from_social_json_is_skipped(self):
        with tempfile.TemporaryDirectory() as t:
            d = episode(t)
            (d / "social.json").write_text(json.dumps({k: v for k, v in SOCIAL.items() if k != "instagram"}),
                                           encoding="utf-8")
            post = mock.Mock()
            with mock.patch.dict(distribute.POSTERS, {"instagram": (post, str)}):
                failed = distribute.run(Path(t), "2026-12-02", {"instagram"}, check=lambda r, d: None)
            post.assert_not_called()
            self.assertEqual(failed, [])

    def test_failure_is_reported(self):
        with tempfile.TemporaryDirectory() as t:
            episode(t)
            boom = mock.Mock(side_effect=RuntimeError("token abc"))
            with mock.patch.dict(distribute.POSTERS, {"youtube": (boom, str)}):
                failed = distribute.run(Path(t), "2026-12-02", {"youtube"}, check=lambda r, d: None)
            self.assertEqual(failed, ["youtube"])

    def test_http_failure_reports_status_and_graph_codes_only(self):
        import io
        import urllib.error
        body = json.dumps({"error": {"message": "token abc leaked", "type": "OAuthException",
                                     "code": 190, "error_subcode": 463}}).encode()
        err = urllib.error.HTTPError("https://x", 400, "Bad", {}, io.BytesIO(body))
        detail = distribute.error_detail(err)
        self.assertEqual(detail, "HTTPError 400 code=190 error_subcode=463 type=OAuthException")
        self.assertNotIn("abc", detail)

    def test_http_failure_with_non_object_error_body(self):
        import io
        import urllib.error
        for body in (b'{"error": "invalid_grant"}', b'[1]', b'not json', b''):
            err = urllib.error.HTTPError("https://x", 400, "Bad", {}, io.BytesIO(body))
            self.assertEqual(distribute.error_detail(err), "HTTPError 400")

    def test_non_http_failure_reports_class_only(self):
        self.assertEqual(distribute.error_detail(RuntimeError("token abc")), "RuntimeError")

    def test_today_is_istanbul_date(self):
        utc = distribute.datetime(2026, 12, 1, 22, 30, tzinfo=distribute.timezone.utc)
        with mock.patch.object(distribute, "datetime") as dt:
            dt.now.return_value = utc.astimezone(distribute.ISTANBUL)
            self.assertEqual(distribute.today_istanbul(), "2026-12-02")
            dt.now.assert_called_once_with(distribute.ISTANBUL)


class Workflows(unittest.TestCase):
    root = Path(__file__).resolve().parent.parent / ".github" / "workflows"

    def test_distribute_dispatched_outside_commit_branch(self):
        text = (self.root / "transcribe.yml").read_text(encoding="utf-8")
        dispatch = text.index("gh workflow run distribute.yml")
        self.assertLess(text.index("--clobber"), dispatch)
        self.assertLess(dispatch, text.index("Commit transcripts"))

    def test_distribute_checks_out_master(self):
        text = (self.root / "distribute.yml").read_text(encoding="utf-8")
        self.assertIn("ref: master", text)


class YouTube(unittest.TestCase):
    def test_request_body_flags(self):
        body = distribute.video_resource(SOCIAL["youtube"])
        self.assertIs(body["status"]["selfDeclaredMadeForKids"], False)
        self.assertIs(body["status"]["containsSyntheticMedia"], True)
        self.assertEqual(body["status"]["privacyStatus"], "public")
        self.assertEqual(body["snippet"]["title"], "Başlık")

    def test_upload_sends_flags_over_resumable_session(self):
        calls = []

        def fake(req, timeout=300):
            calls.append(req)
            if req.get_method() == "POST":
                return 200, {"Location": "https://upload.example/session"}, b""
            return 200, {}, json.dumps({"id": "VID"}).encode()

        with mock.patch.object(distribute, "request", fake):
            vid = distribute.youtube_upload("tok", SOCIAL["youtube"], b"video")
        self.assertEqual(vid, "VID")
        sent = json.loads(calls[0].data)
        self.assertIs(sent["status"]["selfDeclaredMadeForKids"], False)
        self.assertIs(sent["status"]["containsSyntheticMedia"], True)
        self.assertEqual(calls[1].data, b"video")
        self.assertEqual(calls[1].full_url, "https://upload.example/session")

    def test_find_upload_matches_title(self):
        items = [{"snippet": {"title": "Başlık ", "resourceId": {"videoId": "A"}}}]
        self.assertEqual(distribute.find_upload(items, "Başlık"), "A")
        self.assertIsNone(distribute.find_upload(items, "Başka"))


class FakeGraph:
    """Fake Graph API: records (method, path, params); `statuses` feeds the status polls."""

    def __init__(self, statuses=("FINISHED",), media=()):
        self.calls, self.statuses, self.media = [], list(statuses), list(media)

    def __call__(self, path, token, params=None, post=False):
        self.calls.append(("POST" if post else "GET", path, params))
        if path.endswith("/media") and post:
            return {"id": "CONT"}
        if path.endswith("/media"):
            return {"data": self.media}
        if path == "CONT":
            return {"status_code": self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]}
        if path.endswith("/media_publish"):
            return {"id": "MEDIA"}
        return {"permalink": "https://instagram.com/reel/X/"}

    def published(self):
        return [c for c in self.calls if c[1].endswith("/media_publish")]


ENV = {"INSTAGRAM_TOKEN": "tok", "INSTAGRAM_USER_ID": "17", "GITHUB_REPOSITORY": "o/r"}


class Instagram(unittest.TestCase):
    def setUp(self):
        patches = [mock.patch.dict(distribute.os.environ, ENV),
                   mock.patch.object(distribute, "resolve_redirect", lambda u: "https://signed/" + u.rsplit("/", 1)[1])]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def post(self, fake, dry_run=False):
        sleeps = []
        with mock.patch.object(distribute, "graph", fake):
            out = distribute.post_instagram(Path("."), "2026-12-02", SOCIAL["instagram"], dry_run, sleeps.append)
        return out, sleeps

    def test_create_poll_publish(self):
        fake = FakeGraph(["IN_PROGRESS", "FINISHED"])
        out, sleeps = self.post(fake)
        self.assertEqual(out, ("MEDIA", "https://instagram.com/reel/X/"))
        self.assertEqual(sleeps, [60])
        create = next(c for c in fake.calls if c[0] == "POST" and c[1] == "17/media")[2]
        self.assertEqual(create["media_type"], "REELS")
        self.assertEqual(create["video_url"], "https://signed/audiogram.mp4")
        self.assertEqual(create["cover_url"], "https://signed/quote.png")
        self.assertEqual(create["share_to_feed"], "true")
        self.assertNotIn("is_ai_generated", create)
        self.assertEqual(fake.published()[0][2], {"creation_id": "CONT"})

    def test_error_status_never_publishes(self):
        fake = FakeGraph(["ERROR"])
        with self.assertRaises(RuntimeError):
            self.post(fake)
        self.assertEqual(fake.published(), [])

    def test_timeout_never_publishes(self):
        fake = FakeGraph(["IN_PROGRESS"])
        with self.assertRaises(TimeoutError):
            _, _ = self.post(fake)
        self.assertEqual(fake.published(), [])

    def test_already_posted_guard(self):
        fake = FakeGraph(media=[{"id": "OLD", "caption": "Açıklama #a ", "permalink": "https://p"}])
        out, _ = self.post(fake)
        self.assertEqual(out, ("OLD", "https://p"))
        self.assertEqual([c for c in fake.calls if c[0] == "POST"], [])

    def test_dry_run_creates_nothing(self):
        fake = FakeGraph()
        out, _ = self.post(fake, dry_run=True)
        self.assertIsNone(out)
        self.assertEqual([c for c in fake.calls if c[0] == "POST"], [])

    def test_missing_token_skips(self):
        fake = FakeGraph()
        with mock.patch.dict(distribute.os.environ, {"INSTAGRAM_TOKEN": ""}):
            out, _ = self.post(fake)
        self.assertIsNone(out)
        self.assertEqual(fake.calls, [])

    def test_probe_never_publishes_and_prints_status_only(self):
        fake = FakeGraph()
        with mock.patch.object(distribute, "graph", fake), mock.patch("builtins.print") as pr:
            code = distribute.probe_instagram("2026-12-02", lambda s: None)
        self.assertEqual(code, 0)
        self.assertEqual(fake.published(), [])
        pr.assert_called_once_with("probe: instagram FINISHED")

    def test_probe_fails_on_error_status(self):
        with mock.patch.object(distribute, "graph", FakeGraph(["ERROR"])):
            self.assertEqual(distribute.probe_instagram("2026-12-02", lambda s: None), 1)

    def test_run_records_id_and_permalink_once(self):
        with tempfile.TemporaryDirectory() as t:
            d = episode(t)
            poster = mock.Mock(return_value=("MEDIA", "https://p"))
            with mock.patch.dict(distribute.POSTERS, {"instagram": (poster, str)}):
                run = lambda: distribute.run(Path(t), "2026-12-02", {"instagram"},
                                             commit=mock.Mock(), check=lambda r, d: None)
                self.assertEqual(run(), [])
                self.assertEqual(run(), [])
            poster.assert_called_once()
            rec = json.loads((d / "posts.json").read_text())["instagram"]
            self.assertEqual((rec["id"], rec["url"]), ("MEDIA", "https://p"))


if __name__ == "__main__":
    unittest.main()
