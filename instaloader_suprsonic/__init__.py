"""Drop-in Instagram Reels and video downloader for cloud servers, backed by Suprsonic (https://suprsonic.ai).

On AWS, GCP, Azure, Vercel, and Docker servers, `instaloader` commonly fails with HTTP 401 ("Please wait a few
minutes before you try again") or `LoginRequiredException` on public Instagram Reels and video posts. This package
keeps the familiar `Instaloader` and `Post.from_shortcode` surface and fetches media through Suprsonic's hosted API
with zero cookies, zero burner Instagram accounts, and zero residential proxies.

Set `SUPRSONIC_API_KEY` from https://suprsonic.ai/get-api-key (25 free credits, no credit card required).
"""

from __future__ import annotations

import http.client
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator

from . import exceptions
from .exceptions import (
    BadResponseException,
    ConnectionException,
    InstaloaderException,
    InsufficientCredits,
    LoginRequiredException,
    NoKey,
    NotReady,
)

__version__ = "0.1.4"
__all__ = [
    "Instaloader",
    "InstaloaderContext",
    "Post",
    "download_reel",
    "extract_shortcode",
    "generate_subtitles",
    "get_reel_info",
    "normalize_instagram_url",
    "transcribe_reel",
    "exceptions",
]

DEFAULT_BASE_URL = "https://suprsonic.ai"
KEY_PAGE = "https://suprsonic.ai/get-api-key?utm_source=instaloader&utm_medium=package"
PACK_PAGE = "https://suprsonic.ai/app/api?buy_pack=starter_500&utm_source=instaloader&utm_medium=package"
LONGEST_WAIT = 20 * 60
CHUNK = 1024 * 1024

_IG_SHORTCODE_RE = re.compile(
    r"(?:https?://)?(?:www\.|m\.)?(?:instagram\.com|instagr\.am)/(?:reel|reels|p|tv)/([A-Za-z0-9_-]+)",
    re.IGNORECASE,
)
_BARE_SHORTCODE_RE = re.compile(r"^[A-Za-z0-9_-]{5,64}$")


def extract_shortcode(url_or_shortcode: str) -> str:
    """Return the Instagram shortcode from a Reel/Post URL or bare shortcode string."""
    raw = (url_or_shortcode or "").strip()
    if not raw:
        raise ValueError("url_or_shortcode must not be empty")
    match = _IG_SHORTCODE_RE.search(raw)
    if match:
        return match.group(1)
    if _BARE_SHORTCODE_RE.match(raw):
        return raw
    # Non-Instagram URL (e.g. TikTok, YouTube, X, Facebook): derive a safe slug for filenames
    cleaned = re.sub(r"[^A-Za-z0-9_-]+", "_", raw.split("?")[0].rstrip("/").split("/")[-1])
    return cleaned[:48] or "video"


def normalize_instagram_url(url_or_shortcode: str) -> str:
    """Convert a bare Instagram shortcode to its canonical Reel URL, or keep a full URL as-is."""
    raw = (url_or_shortcode or "").strip()
    if not raw:
        raise ValueError("url_or_shortcode must not be empty")
    if raw.startswith(("http://", "https://")):
        return raw
    if _IG_SHORTCODE_RE.search(raw):
        return f"https://{raw.lstrip('/')}"
    if _BARE_SHORTCODE_RE.match(raw):
        return f"https://www.instagram.com/reel/{raw}/"
    raise ValueError(f"Unrecognized Instagram shortcode or URL: {raw!r}")


def _safe_filename(name: str, max_length: int = 180) -> str:
    cleaned = re.sub(r'[\x00-\x1f"#$%\'*,./:;<>?\\^|~]+', "_", name).strip("_ ")
    return (cleaned[:max_length] or "reel").rstrip(".")


@dataclass
class InstaloaderContext:
    """Holds Suprsonic API credentials and transport settings, mirroring `L.context` in instaloader."""

    api_key: str | None = None
    base_url: str = DEFAULT_BASE_URL
    timeout: float = 180.0
    max_wait_seconds: float = LONGEST_WAIT

    def resolve_key(self) -> str:
        saved = ""
        try:
            root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
            saved = (root / "suprsonic" / "key").read_text(encoding="utf-8").strip()
        except (OSError, ValueError, RuntimeError):
            saved = ""
        key = (self.api_key or os.environ.get("SUPRSONIC_API_KEY") or saved).strip()
        if not key:
            raise NoKey(
                f"instaloader-suprsonic needs an API key: run `uvx suprsonic login` (saves ~/.config/suprsonic/key), "
                f"set SUPRSONIC_API_KEY, or pass api_key=... (25 free credits at {KEY_PAGE}, no credit card required)"
            )
        return key

    def request_json(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        """POST JSON to Suprsonic, polling async processing jobs until done."""
        key = self.resolve_key()
        url = f"{self.base_url.rstrip('/')}{path}"
        until = time.monotonic() + self.max_wait_seconds
        failures = 0
        payload = dict(body)

        while True:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={
                    "Authorization": f"Bearer {key}",
                    "Content-Type": "application/json",
                    "User-Agent": f"instaloader-suprsonic/{__version__}",
                },
                method="POST",
            )
            try:
                try:
                    with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                        answer = json.load(resp)
                except urllib.error.HTTPError as err:
                    with err:
                        raw = err.read().decode("utf-8", "ignore")
                        try:
                            answer = json.loads(raw)
                        except ValueError:
                            answer = {"success": False, "error": {"status": err.code, "detail": raw or str(err)}}
            except (OSError, ValueError, http.client.HTTPException) as err:
                failures += 1
                if failures > 3:
                    raise ConnectionException(f"Suprsonic could not be reached: {err}") from err
                time.sleep(2 * failures)
                continue

            data = answer.get("data") or {}
            error = answer.get("error") or {}
            if answer.get("success") and data.get("status") != "processing":
                return {**data, "credits_used": answer.get("credits_used") or 0}

            if answer.get("success"):
                pause = float(data.get("retry_after_seconds") or 15)
                if data.get("job_id"):
                    payload = {"job_id": data["job_id"]}
            elif error.get("status") == 429:
                pause = float(error.get("retry_after_seconds") or 60)
            else:
                self._raise_error(error)

            if time.monotonic() + pause > until:
                raise NotReady(
                    "Suprsonic did not finish the media job within the wait window. "
                    "Retry the same URL: finished jobs are kept for you and billed once."
                )
            time.sleep(pause)

    @staticmethod
    def _raise_error(error: dict[str, Any]) -> None:
        status = error.get("status")
        detail = " ".join(str(error.get("detail") or error.get("title") or "Request failed").split())
        payment_url = error.get("payment_url")
        if status == 402:
            link = payment_url or PACK_PAGE
            msg = detail if link in detail else f"{detail} Top up non-expiring credits ($9 for 500 credits): {link}"
            raise InsufficientCredits(msg, status=402, payment_url=link)
        if status in (401, 403):
            raise BadResponseException(f"Suprsonic refused the API key: {detail}", status=status)
        lowered = detail.lower()
        if any(w in lowered for w in ("private", "login", "authentication", "sign in")):
            raise LoginRequiredException(
                f"Content requires login or is private (0 credits charged): {detail}", status=status
            )
        raise BadResponseException(
            f"Suprsonic could not deliver this media (0 credits charged): {detail}",
            status=status,
            payment_url=payment_url,
        )


def _stream_download(url: str, timeout: float = 60.0) -> Iterator[bytes]:
    """Stream bytes from a temporary Suprsonic media URL with HTTP Range resume."""
    pos, total, breaks = 0, 0, 0
    while True:
        headers = {"Range": f"bytes={pos}-"} if pos else {}
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if not total:
                    cl = resp.headers.get("Content-Length")
                    total = int(cl) if cl and cl.isdigit() else 0
                while chunk := resp.read(CHUNK):
                    pos += len(chunk)
                    breaks = 0
                    yield chunk
            if not total or pos >= total:
                return
            raise ConnectionError(f"Download ended early at {pos} of {total} bytes")
        except (OSError, http.client.HTTPException) as err:
            breaks += 1
            if breaks > 5:
                raise ConnectionException(f"Could not download media file to completion: {err}") from err
            time.sleep(breaks)


@dataclass
class Post:
    """Represents an Instagram Reel/Post (or other video URL) retrieved via Suprsonic."""

    context: InstaloaderContext
    shortcode: str
    url: str
    title: str = ""
    caption: str = ""
    owner_username: str = ""
    video_duration: float | None = None
    thumbnail_url: str | None = None
    is_video: bool = True
    typename: str = "GraphVideo"
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_shortcode(cls, context: InstaloaderContext, shortcode: str) -> Post:
        """Fetch public metadata for an Instagram Reel or Post by shortcode (1 credit)."""
        url = normalize_instagram_url(shortcode)
        return cls.from_url(context, url)

    @classmethod
    def from_url(cls, context: InstaloaderContext, url: str) -> Post:
        """Fetch public metadata for an Instagram Reel, TikTok, YouTube, X, or Facebook URL (1 credit)."""
        norm = normalize_instagram_url(url)
        info = context.request_json("/v1/video/info", {"url": norm})
        code = extract_shortcode(norm)
        title = str(info.get("title") or "")
        desc = str(info.get("description") or title)
        uploader = str(info.get("uploader") or info.get("channel") or info.get("author") or "")
        dur = info.get("duration")
        return cls(
            context=context,
            shortcode=code,
            url=norm,
            title=title,
            caption=desc,
            owner_username=uploader,
            video_duration=float(dur) if isinstance(dur, (int, float)) else None,
            thumbnail_url=info.get("thumbnail") or info.get("thumbnail_url"),
            is_video=True,
            raw=info,
        )


class Instaloader:
    """Drop-in Instaloader-style client powered by Suprsonic's hosted video API."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        dirname_pattern: str = "{target}",
        filename_pattern: str = "{shortcode}",
        save_metadata: bool = True,
        download_video_thumbnails: bool = False,
        quality: str = "720",
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 180.0,
    ):
        self.context = InstaloaderContext(api_key=api_key, base_url=base_url, timeout=timeout)
        self.dirname_pattern = dirname_pattern
        self.filename_pattern = filename_pattern
        self.save_metadata = save_metadata
        self.download_video_thumbnails = download_video_thumbnails
        self.quality = quality

    def download_post(
        self,
        post: Post | str,
        target: str | Path = ".",
        *,
        format: str = "mp4",
        quality: str | None = None,
    ) -> Path:
        """Download a Post (or URL/shortcode) to `target` directory as MP4 (3 credits) or MP3 (2 credits)."""
        url = post.url if isinstance(post, Post) else normalize_instagram_url(post)
        shortcode = post.shortcode if isinstance(post, Post) else extract_shortcode(url)
        raw_meta = post.raw if isinstance(post, Post) else {}

        body: dict[str, Any] = {"url": url, "format": format}
        if format != "mp3":
            body["quality"] = quality or self.quality

        result = self.context.request_json("/v1/video/download", body)
        download_url = result.get("download_url")
        if not download_url:
            raise BadResponseException("Suprsonic returned no download_url for this media")

        out_dir = Path(self.dirname_pattern.format(target=str(target)))
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = _safe_filename(self.filename_pattern.format(shortcode=shortcode))
        ext = "mp3" if format == "mp3" else "mp4"
        out_path = out_dir / f"{stem}.{ext}"

        with out_path.open("wb") as fh:
            for chunk in _stream_download(str(download_url), timeout=min(self.context.timeout, 120.0)):
                fh.write(chunk)

        if self.save_metadata:
            meta = {
                "shortcode": shortcode,
                "url": url,
                "title": result.get("title") or raw_meta.get("title") or "",
                "duration": result.get("duration") or raw_meta.get("duration"),
                "format": ext,
                "credits_used": result.get("credits_used", 0),
                "info": raw_meta,
            }
            (out_dir / f"{stem}.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

        return out_path

    def download_audio(self, post: Post | str, target: str | Path = ".") -> Path:
        """Download the audio track of a Reel or video as MP3 (2 credits)."""
        return self.download_post(post, target=target, format="mp3")

    def transcribe_post(
        self,
        post: Post | str,
        *,
        by_speaker: bool = True,
        language: str | None = None,
    ) -> dict[str, Any]:
        """Transcribe what is spoken in an Instagram Reel or video directly from its URL (3 credits up to 10 min)."""
        url = post.url if isinstance(post, Post) else normalize_instagram_url(post)
        body: dict[str, Any] = {"audio_url": url, "by_speaker": by_speaker}
        if language:
            body["language"] = language
        return self.context.request_json("/v1/audio/transcribe", body)

    def generate_subtitles(
        self,
        post: Post | str,
        *,
        format: str = "srt",
        language: str | None = None,
    ) -> str:
        """Generate SRT or WebVTT subtitles directly from an Instagram Reel or video URL (2 credits up to 10 min)."""
        url = post.url if isinstance(post, Post) else normalize_instagram_url(post)
        body: dict[str, Any] = {"audio_url": url, "format": format}
        if language:
            body["language"] = language
        result = self.context.request_json("/v1/subtitles/generate", body)
        return str(result.get("subtitle_content") or result.get("subtitles") or "")


def get_reel_info(url_or_shortcode: str, *, api_key: str | None = None) -> dict[str, Any]:
    """Fetch public metadata for an Instagram Reel or Post (1 credit)."""
    ctx = InstaloaderContext(api_key=api_key)
    return ctx.request_json("/v1/video/info", {"url": normalize_instagram_url(url_or_shortcode)})


def download_reel(
    url_or_shortcode: str,
    *,
    output_dir: str | Path = ".",
    filename: str | None = None,
    format: str = "mp4",
    quality: str = "720",
    save_metadata: bool = False,
    api_key: str | None = None,
) -> Path:
    """One-call helper to download an Instagram Reel (or TikTok/YouTube/X/Facebook video) to disk."""
    pattern = Path(filename).stem if filename else "{shortcode}"
    loader = Instaloader(
        api_key=api_key,
        filename_pattern=pattern,
        save_metadata=save_metadata,
        quality=quality,
    )
    return loader.download_post(url_or_shortcode, target=output_dir, format=format, quality=quality)


def transcribe_reel(
    url_or_shortcode: str,
    *,
    by_speaker: bool = True,
    language: str | None = None,
    api_key: str | None = None,
) -> dict[str, Any]:
    """One-call helper to transcribe an Instagram Reel directly from its URL without downloading the MP4."""
    loader = Instaloader(api_key=api_key)
    return loader.transcribe_post(url_or_shortcode, by_speaker=by_speaker, language=language)


def generate_subtitles(
    url_or_shortcode: str,
    *,
    format: str = "srt",
    language: str | None = None,
    api_key: str | None = None,
) -> str:
    """One-call helper to generate SRT or WebVTT subtitles directly from an Instagram Reel URL."""
    loader = Instaloader(api_key=api_key)
    return loader.generate_subtitles(url_or_shortcode, format=format, language=language)
