"""Unit tests for instaloader-suprsonic."""

from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import instaloader_suprsonic as il
from instaloader_suprsonic.cli import main as cli_main
from instaloader_suprsonic.exceptions import (
    InsufficientCredits,
    LoginRequiredException,
    NoKey,
)


class _FakeResponse:
    def __init__(self, body: bytes, headers: dict[str, str] | None = None):
        self._buf = io.BytesIO(body)
        self.headers = headers or {"Content-Length": str(len(body))}

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


class InstaloaderSuprsonicTests(unittest.TestCase):
    def test_shortcode_and_url_normalization(self) -> None:
        self.assertEqual(il.extract_shortcode("https://www.instagram.com/reel/ABC123xyz/"), "ABC123xyz")
        self.assertEqual(il.extract_shortcode("https://instagram.com/reels/XYZ_987/?igsh=123"), "XYZ_987")
        self.assertEqual(il.extract_shortcode("https://www.instagram.com/p/PostCode1/"), "PostCode1")
        self.assertEqual(il.extract_shortcode("C9AbCdEf123"), "C9AbCdEf123")
        self.assertEqual(
            il.normalize_instagram_url("C9AbCdEf123"),
            "https://www.instagram.com/reel/C9AbCdEf123/",
        )
        self.assertEqual(
            il.normalize_instagram_url("https://www.tiktok.com/@nasa/video/123"),
            "https://www.tiktok.com/@nasa/video/123",
        )

    def test_missing_api_key_raises_no_key(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            loader = il.Instaloader()
            with self.assertRaises(NoKey) as ctx:
                loader.context.resolve_key()
            self.assertIn("suprsonic.ai/get-api-key", str(ctx.exception))

    def test_post_from_shortcode_and_download_with_polling(self) -> None:
        calls: list[tuple[str, dict]] = []
        mp4_bytes = b"\x00\x00\x00\x18ftypmp42FAKEVIDEO"

        def fake_urlopen(req, timeout=None):  # type: ignore[no-untyped-def]
            url = req.full_url
            if url.endswith("/v1/video/info"):
                body = json.loads(req.data.decode())
                calls.append(("info", body))
                return _FakeResponse(
                    json.dumps(
                        {
                            "success": True,
                            "credits_used": 1,
                            "data": {
                                "title": "Demo Reel",
                                "uploader": "nasa",
                                "duration": 18.5,
                                "thumbnail": "https://cdn.example/thumb.jpg",
                            },
                        }
                    ).encode()
                )
            if url.endswith("/v1/video/download"):
                body = json.loads(req.data.decode())
                calls.append(("download", body))
                if "job_id" not in body:
                    return _FakeResponse(
                        json.dumps(
                            {
                                "success": True,
                                "data": {"status": "processing", "job_id": "job_42", "retry_after_seconds": 0.01},
                            }
                        ).encode()
                    )
                return _FakeResponse(
                    json.dumps(
                        {
                            "success": True,
                            "credits_used": 3,
                            "data": {
                                "status": "completed",
                                "title": "Demo Reel",
                                "duration": 18.5,
                                "download_url": "https://cdn.example/demo.mp4",
                            },
                        }
                    ).encode()
                )
            if url == "https://cdn.example/demo.mp4":
                return _FakeResponse(mp4_bytes)
            raise AssertionError(f"Unexpected URL: {url}")

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            loader = il.Instaloader(api_key="omk_test_key")
            post = il.Post.from_shortcode(loader.context, "C9DemoReel")
            self.assertEqual(post.shortcode, "C9DemoReel")
            self.assertEqual(post.owner_username, "nasa")
            self.assertEqual(post.video_duration, 18.5)

            with tempfile.TemporaryDirectory() as tmp:
                saved = loader.download_post(post, target=tmp)
                self.assertEqual(saved, Path(tmp) / "C9DemoReel.mp4")
                self.assertEqual(saved.read_bytes(), mp4_bytes)
                meta_file = Path(tmp) / "C9DemoReel.json"
                self.assertTrue(meta_file.exists())
                meta = json.loads(meta_file.read_text())
                self.assertEqual(meta["credits_used"], 3)

        self.assertEqual([c[0] for c in calls], ["info", "download", "download"])
        self.assertEqual(calls[2][1], {"job_id": "job_42"})

    def test_transcribe_and_subtitles(self) -> None:
        def fake_urlopen(req, timeout=None):  # type: ignore[no-untyped-def]
            if req.full_url.endswith("/v1/audio/transcribe"):
                return _FakeResponse(
                    json.dumps({"success": True, "credits_used": 3, "data": {"text": "Hello from reel"}}).encode()
                )
            if req.full_url.endswith("/v1/subtitles/generate"):
                return _FakeResponse(
                    json.dumps(
                        {"success": True, "credits_used": 2, "data": {"subtitle_content": "1\n00:00:00,000 --> 00:00:02,000\nHello"}}
                    ).encode()
                )
            raise AssertionError(req.full_url)

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            tr = il.transcribe_reel("C9DemoReel", api_key="omk_test_key")
            self.assertEqual(tr["text"], "Hello from reel")
            srt = il.generate_subtitles("C9DemoReel", format="srt", api_key="omk_test_key")
            self.assertIn("00:00:00,000 --> 00:00:02,000", srt)

    def test_402_and_private_errors(self) -> None:
        err_402 = io.BytesIO(
            json.dumps(
                {"success": False, "error": {"status": 402, "detail": "Not enough credits", "payment_url": "https://suprsonic.ai/pay"}}
            ).encode()
        )
        http_402 = il.urllib.error.HTTPError("https://suprsonic.ai/v1/video/download", 402, "Payment Required", {}, err_402)  # type: ignore[arg-type]

        with mock.patch("urllib.request.urlopen", side_effect=http_402):
            with self.assertRaises(InsufficientCredits) as ctx:
                il.download_reel("C9DemoReel", api_key="omk_test_key")
            self.assertEqual(ctx.exception.payment_url, "https://suprsonic.ai/pay")

        err_priv = io.BytesIO(
            json.dumps(
                {"success": False, "error": {"status": 422, "detail": "This account is private"}}
            ).encode()
        )
        http_priv = il.urllib.error.HTTPError("https://suprsonic.ai/v1/video/download", 422, "Unprocessable", {}, err_priv)  # type: ignore[arg-type]

        with mock.patch("urllib.request.urlopen", side_effect=http_priv):
            with self.assertRaises(LoginRequiredException):
                il.download_reel("C9PrivateReel", api_key="omk_test_key")

    def test_cli_subtitles(self) -> None:
        def fake_urlopen(req, timeout=None):  # type: ignore[no-untyped-def]
            return _FakeResponse(
                json.dumps({"success": True, "credits_used": 2, "data": {"subtitle_content": "WEBVTT\n\n00:00.000 --> 00:01.000\nHi"}}).encode()
            )

        with mock.patch.dict(os.environ, {"SUPRSONIC_API_KEY": "omk_test_key"}), mock.patch(
            "urllib.request.urlopen", side_effect=fake_urlopen
        ):
            buf = io.StringIO()
            with mock.patch("sys.stdout", buf):
                rc = cli_main(["C9DemoReel", "--subtitles", "vtt"])
            self.assertEqual(rc, 0)
            self.assertIn("WEBVTT", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
