import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import distribute  # noqa: E402

SOCIAL = {"date": "2026-12-02", "youtube": {"title": "Başlık", "description": "Açıklama"}}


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
            (d / "social.json").write_text(json.dumps({k: v for k, v in SOCIAL.items() if k != "youtube"}),
                                           encoding="utf-8")
            post = mock.Mock()
            with mock.patch.dict(distribute.POSTERS, {"youtube": (post, str)}):
                failed = distribute.run(Path(t), "2026-12-02", {"youtube"}, check=lambda r, d: None)
            post.assert_not_called()
            self.assertEqual(failed, [])

    def test_failure_is_reported(self):
        with tempfile.TemporaryDirectory() as t:
            episode(t)
            boom = mock.Mock(side_effect=RuntimeError("token abc"))
            with mock.patch.dict(distribute.POSTERS, {"youtube": (boom, str)}):
                failed = distribute.run(Path(t), "2026-12-02", {"youtube"}, check=lambda r, d: None)
            self.assertEqual(failed, ["youtube"])

    def test_http_failure_reports_status_and_error_codes_only(self):
        import io
        import urllib.error
        body = json.dumps({"error": {"message": "token abc leaked", "type": "OAuthException",
                                     "code": 190, "error_subcode": 463}}).encode()
        err = urllib.error.HTTPError("https://graph.facebook.com/v1/me?access_token=abc", 400,
                                     "Bad", {}, io.BytesIO(body))
        detail = distribute.error_detail(err)
        self.assertEqual(detail, "HTTPError 400 at graph.facebook.com/v1/me "
                                 "code=190 error_subcode=463 type=OAuthException")
        self.assertNotIn("abc", detail)

    def test_http_failure_with_non_object_error_body(self):
        import io
        import urllib.error
        for body in (b'{"error": "invalid grant abc"}', b'[1]', b'not json', b''):
            err = urllib.error.HTTPError("", 400, "Bad", {}, io.BytesIO(body))
            self.assertEqual(distribute.error_detail(err), "HTTPError 400")

    def test_oauth_token_error_names_endpoint_and_error_code(self):
        import io
        import urllib.error
        body = b'{"error": "invalid_grant", "error_description": "token abc expired"}'
        err = urllib.error.HTTPError("https://www.linkedin.com/oauth/v2/accessToken", 400, "Bad",
                                     {}, io.BytesIO(body))
        self.assertEqual(distribute.error_detail(err),
                         "HTTPError 400 at www.linkedin.com/oauth/v2/accessToken error=invalid_grant")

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


LINKEDIN = {"text": "Haber (önemli) #yapayzeka\n🎧 https://halimiz.derinbay.com/bolum/2026-12-02/",
            "title": "Başlık", "description": "Açıklama"}
URL = "https://halimiz.derinbay.com/bolum/2026-12-02/"


class LinkedIn(unittest.TestCase):
    def test_little_text_escapes_reserved_but_keeps_hashtags(self):
        self.assertEqual(distribute.little_text('a (b) [c] @d *e_ ~f| {g} <h> "i" \\ #tag'),
                         'a \\(b\\) \\[c\\] \\@d \\*e\\_ \\~f\\| \\{g\\} \\<h\\> '
                         '\\"i\\" \\\\ #tag')

    def test_post_body_is_org_article_with_card_image(self):
        body = distribute.linkedin_post_body(LINKEDIN, URL, "urn:li:image:I")
        self.assertEqual(body["author"], "urn:li:organization:145420215")
        self.assertEqual(body["visibility"], "PUBLIC")
        self.assertEqual(body["lifecycleState"], "PUBLISHED")
        self.assertEqual(body["content"]["article"],
                         {"source": URL, "thumbnail": "urn:li:image:I", "title": "Başlık",
                          "description": "Açıklama"})
        self.assertIn("Haber \\(önemli\\) #yapayzeka", body["commentary"])

    def test_find_post_by_article_source_or_link_in_text(self):
        by_card = [{"id": "urn:li:share:1", "commentary": "x",
                    "content": {"article": {"source": URL}}}]
        by_text = [{"id": "urn:li:share:2", "commentary": "a \\(b\\) " + URL}]
        other = [{"id": "urn:li:share:3", "commentary": "https://halimiz.derinbay.com/bolum/2026-12-01/"}]
        self.assertEqual(distribute.find_linkedin_post(by_card, URL), "urn:li:share:1")
        self.assertEqual(distribute.find_linkedin_post(by_text, URL), "urn:li:share:2")
        self.assertIsNone(distribute.find_linkedin_post(other, URL))

    def test_upload_waits_for_available_image(self):
        calls, states = [], iter(["PROCESSING", "AVAILABLE"])

        def fake(req, timeout=300):
            calls.append(req)
            if "initializeUpload" in req.full_url:
                return 200, {}, json.dumps({"value": {"uploadUrl": "https://up.example/x",
                                                      "image": "urn:li:image:I"}}).encode()
            if req.get_method() == "PUT":
                return 201, {}, b""
            return 200, {}, json.dumps({"status": next(states)}).encode()

        with mock.patch.object(distribute, "request", fake):
            urn = distribute.linkedin_upload_image("tok", b"png", sleep=lambda s: None)
        self.assertEqual(urn, "urn:li:image:I")
        init = json.loads(calls[0].data)
        self.assertEqual(init["initializeUploadRequest"]["owner"], "urn:li:organization:145420215")
        self.assertEqual(calls[0].get_header("Linkedin-version"), distribute.LINKEDIN_VERSION)
        self.assertEqual(calls[1].data, b"png")
        self.assertEqual(calls[1].get_header("Content-type"), "image/png")
        self.assertTrue(calls[2].full_url.endswith("/images/urn%3Ali%3Aimage%3AI"))
        self.assertEqual(len(calls), 4)

    def test_create_post_returns_restli_id(self):
        sent = []

        def fake(req, timeout=300):
            sent.append(req)
            return 201, {"x-restli-id": "urn:li:share:9"}, b""

        with mock.patch.object(distribute, "request", fake):
            urn = distribute.linkedin_create_post("tok", LINKEDIN, URL, "urn:li:image:I")
        self.assertEqual(urn, "urn:li:share:9")
        self.assertEqual(sent[0].full_url, "https://api.linkedin.com/rest/posts")

    def test_already_posted_skips_upload(self):
        with mock.patch.object(distribute, "linkedin_token", return_value="tok"), \
                mock.patch.object(distribute, "linkedin_already_posted", return_value="urn:li:share:1"), \
                mock.patch.object(distribute, "download_asset") as dl:
            self.assertEqual(distribute.post_linkedin(None, "2026-12-02", LINKEDIN, False),
                             "urn:li:share:1")
            dl.assert_not_called()

    def test_post_url(self):
        self.assertEqual(distribute.POSTERS["linkedin"][1]("urn:li:share:9"),
                         "https://www.linkedin.com/feed/update/urn:li:share:9/")

    def test_linkedin_error_reports_codes_not_message(self):
        import io
        import urllib.error
        body = json.dumps({"status": 403, "serviceErrorCode": 100, "code": "ACCESS_DENIED",
                           "message": "token abc"}).encode()
        err = urllib.error.HTTPError("https://api.linkedin.com/rest/posts?q=author", 403,
                                     "Forbidden", {}, io.BytesIO(body))
        self.assertEqual(distribute.error_detail(err), "HTTPError 403 at api.linkedin.com/rest/posts "
                                                       "code=ACCESS_DENIED serviceErrorCode=100")

    def test_linkedin_validation_error_names_rejected_fields(self):
        import io
        import urllib.error
        body = json.dumps({
            "status": 400, "message": "token abc",
            "errorDetailType": "com.linkedin.common.error.BadRequest",
            "errorDetails": {"inputErrors": [
                {"description": "abc too long", "code": "FIELD_LENGTH_TOO_LONG",
                 "input": {"inputPath": {"fieldPath": "/content/article/title"}}},
                {"code": "has space abc", "input": "x"}, "junk"]}}).encode()
        err = urllib.error.HTTPError("https://api.linkedin.com/rest/posts", 400, "Bad", {},
                                     io.BytesIO(body))
        detail = distribute.error_detail(err)
        self.assertEqual(detail, "HTTPError 400 at api.linkedin.com/rest/posts "
                                 "errorDetailType=com.linkedin.common.error.BadRequest "
                                 "input=/content/article/title:FIELD_LENGTH_TOO_LONG")
        self.assertNotIn("abc", detail)


if __name__ == "__main__":
    unittest.main()
