"""Command-line entry point for instaloader-suprsonic."""

from __future__ import annotations

import argparse
import json
import sys

from . import Instaloader, Post, __version__
from .exceptions import InstaloaderException


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="instaloader-suprsonic",
        description="Download or transcribe public Instagram Reels and videos on cloud servers without 401 blocks.",
    )
    parser.add_argument("target", help="Instagram Reel/Post URL, bare shortcode, or TikTok/YouTube/X/Facebook URL")
    parser.add_argument("-o", "--output", default=".", help="Output directory (default: current directory)")
    parser.add_argument("-q", "--quality", default="720", help="Video quality: 360, 480, 720, 1080, best (default: 720)")
    parser.add_argument("--audio", action="store_true", help="Download MP3 audio only (2 credits)")
    parser.add_argument("--info", action="store_true", help="Print JSON metadata only (1 credit)")
    parser.add_argument("--transcribe", action="store_true", help="Transcribe spoken audio directly from the URL (3 credits)")
    parser.add_argument("--subtitles", choices=("srt", "vtt"), help="Generate SRT or WebVTT subtitles directly from the URL (2 credits)")
    parser.add_argument("--language", default=None, help="Optional language hint for transcription or subtitles")
    parser.add_argument("--no-metadata", action="store_true", help="Do not write a sidecar .json file alongside the download")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")

    args = parser.parse_args(argv)
    loader = Instaloader(save_metadata=not args.no_metadata, quality=args.quality)
    try:
        if args.info:
            post = Post.from_url(loader.context, args.target)
            print(json.dumps(post.raw, indent=2))
            return 0
        if args.transcribe:
            result = loader.transcribe_post(args.target, by_speaker=True, language=args.language)
            print(json.dumps(result, indent=2))
            return 0
        if args.subtitles:
            print(loader.generate_subtitles(args.target, format=args.subtitles, language=args.language))
            return 0
        fmt = "mp3" if args.audio else "mp4"
        saved = loader.download_post(args.target, target=args.output, format=fmt, quality=args.quality)
        print(saved)
        return 0
    except InstaloaderException as err:
        print(f"error: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
