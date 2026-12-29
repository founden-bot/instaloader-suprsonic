# Instagram Reels download API for Python

`instaloader-suprsonic` downloads public Instagram Reels and video posts by link, as MP4 or only the sound as MP3. It is a Python client of a
hosted API, so it works from a server or a serverless function: no Instagram login, no cookies, no proxies, and nothing else to install.

```python
from instaloader_suprsonic import download_reel

path = download_reel("https://www.instagram.com/reel/EXAMPLE_SHORTCODE/", output_dir="reels")
```

Coming from [instaloader](https://github.com/instaloader/instaloader)? `Instaloader` and `Post.from_shortcode` are here under the same names. instaloader is free and
works well at home. On a cloud server Instagram answers it with these, and that is what this package is for:

```
HTTP Error 401: Please wait a few minutes before you try again.
instaloader.exceptions.LoginRequiredException: Login required to access this resource.
```

Not on Python? The same API takes the link with
[one POST request](https://suprsonic.ai/apis/video-download?utm_source=instaloader&utm_medium=readme) from any language.

## Install

```bash
pip install instaloader-suprsonic
export SUPRSONIC_API_KEY=omk_...
```

A key comes with **25 free credits** once your email is confirmed (no card, enough for 8 Reels): [get a free API key](https://suprsonic.ai/get-api-key?utm_source=instaloader&utm_medium=readme).

## Drop-in Python usage

```python
from instaloader_suprsonic import Instaloader, Post  # was: import instaloader

L = Instaloader()
post = Post.from_shortcode(L.context, "EXAMPLE_SHORTCODE")
saved_path = L.download_post(post, target="reels")
print("Saved:", saved_path)
```

Or download directly in one call from a full Instagram Reel URL (also works on TikTok, YouTube, X, and Facebook):

```python
from instaloader_suprsonic import download_reel

path = download_reel("https://www.instagram.com/reel/EXAMPLE_SHORTCODE/", output_dir="reels")
```

## Transcribe an Instagram Reel or generate SRT/WebVTT subtitles directly

Instagram Reels rarely expose caption tracks. Skip downloading the MP4 and running Whisper altogether by passing the Reel URL directly to `transcribe_reel` or `generate_subtitles`:

```python
from instaloader_suprsonic import transcribe_reel, generate_subtitles

transcript = transcribe_reel("https://www.instagram.com/reel/EXAMPLE_SHORTCODE/", by_speaker=True)
print(transcript["text"])

srt = generate_subtitles("https://www.instagram.com/reel/EXAMPLE_SHORTCODE/", format="srt")
```

## CLI

```bash
# Download MP4 (3 credits)
instaloader-suprsonic https://www.instagram.com/reel/EXAMPLE_SHORTCODE/ -o reels

# Download MP3 audio only (2 credits)
instaloader-suprsonic https://www.instagram.com/reel/EXAMPLE_SHORTCODE/ --audio -o audio

# Transcribe directly from the Reel URL (3 credits up to 10 min)
instaloader-suprsonic https://www.instagram.com/reel/EXAMPLE_SHORTCODE/ --transcribe

# Generate SRT or WebVTT subtitles (2 credits up to 10 min)
instaloader-suprsonic https://www.instagram.com/reel/EXAMPLE_SHORTCODE/ --subtitles srt
```

## Pricing

| Action | Credits | Notes |
|---|---|---|
| Download Reel / video as MP4 | 3 credits | Any length up to 12 hours |
| Download audio only as MP3 | 2 credits | Direct MP3 extraction |
| Fetch metadata (`Post.from_shortcode`) | 1 credit | Title, uploader, duration, thumbnail |
| Transcribe Reel directly from URL | 3 credits | First 10 min (+1 cr per extra 2 min), speaker labels & timestamps |
| Generate SRT / WebVTT subtitles | 2 credits | First 10 min (+1 cr per extra 2 min) |
| Private, deleted, or failed request | **0 credits** | Failed calls are never billed |

25 credits are free on email confirmation. After that, one-time packs, valid for 12 months, start at **$9 for 500 credits** (~166 MP4 Reels) and **$25 for 2,000 credits** (~666 MP4 Reels), with no monthly subscription required ([see plans and packs](https://suprsonic.ai/plans?utm_source=instaloader&utm_medium=readme)).

## Scope and disclaimer

Works on public Instagram Reels, video posts, TikTok, YouTube, X, and Facebook URLs. Private accounts, deleted posts, and login-only media cannot be downloaded and cost 0 credits.

Made by [Suprsonic](https://suprsonic.ai?utm_source=instaloader&utm_medium=readme), MIT licensed, and not affiliated with Instagram, Meta, or the instaloader project. Download only content you have the right to use.

## Live Browser Tools, Agent Skills & Hugging Face Spaces

Try Suprsonic capabilities directly in your browser (25 free credits on signup, no card; failed calls cost $0; keyless x402 & Stripe MPP available from `$0.01-$0.18/call`):

- **Video & Audio:** [TikTok Downloader](https://suprsonic.ai/tiktok-video-downloader), [Facebook Downloader](https://suprsonic.ai/facebook-video-downloader), [Video Clipper](https://suprsonic.ai/video-clipper), [SRT/VTT Subtitle Generator](https://suprsonic.ai/subtitle-generator), [Video to Frames](https://suprsonic.ai/video-to-frames), [Audio Transcriber](https://suprsonic.ai/audio-transcriber), [Ad Breakdown](https://suprsonic.ai/ad-breakdown)
- **Web Data & Enrichment:** [Email Verifier](https://suprsonic.ai/email-verifier), [Work Email Finder](https://suprsonic.ai/email-finder), [Phone Validator](https://suprsonic.ai/phone-validator), [Google Maps Scraper](https://suprsonic.ai/google-maps-scraper), [Company Enrichment](https://suprsonic.ai/company-enrichment), [Website Screenshot](https://suprsonic.ai/website-screenshot)
- **Document AI & Media:** [Invoice OCR Parser](https://suprsonic.ai/invoice-parser), [Background Remover](https://suprsonic.ai/background-remover), [File Converter](https://suprsonic.ai/file-converter), [JSON Extractor](https://suprsonic.ai/json-extractor)
- **Ecosystem:** [14 Agent Skills](https://github.com/founden-bot/suprsonic-skills) | [20 Live Hugging Face Spaces](https://huggingface.co/suprsonic) | [n8n Verified Node & 9 Blueprints](https://github.com/founden-bot/n8n-suprsonic-workflows)
