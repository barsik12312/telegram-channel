"""Fetch public channel posts via t.me/s/<slug> (no Telegram API needed).

Use this when:
- You don't have TG_API_ID / TG_API_HASH / TG_PHONE in .env yet.
- You only need public-visible data (text, date, views, reactions).
- You want a quick fallback for first-time analytics.

Limitations vs scripts/fetch_channel.py (Telethon):
- No forwards count, no replies count, no media file IDs.
- Only ~30–50 most recent public posts (Telegram limits the public web view).
- Some posts may be hidden from public view by the channel owner.

Output: data/posts.jsonl (same schema as fetch_channel.py, missing some fields filled with None).

Usage:
  python scripts/fetch_public.py
  python scripts/fetch_public.py --pages 5

The script paginates backwards using ?before=<id> until it hits the oldest visible post
or runs out of pagination pages.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.request

import yaml
from _common import CONFIG_PATH, DATA_DIR

try:
    from bs4 import BeautifulSoup
except ImportError:
    print(
        "[fetch_public] beautifulsoup4 not installed. Run: pip install beautifulsoup4",
        file=sys.stderr,
    )
    sys.exit(2)

USER_AGENT = "Mozilla/5.0 (compatible; telegram-channel-tool/1.0)"


def read_channel_from_config() -> str:
    """Read just `channel` from config.yaml. Doesn't require OBSIDIAN_VAULT_PATH."""
    if not CONFIG_PATH.exists():
        print(f"[fetch_public] config.yaml not found at {CONFIG_PATH}", file=sys.stderr)
        sys.exit(2)
    with CONFIG_PATH.open("r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    channel = str(raw.get("channel", "")).strip()
    if not channel:
        print("[fetch_public] `channel` not set in config.yaml", file=sys.stderr)
        sys.exit(2)
    return channel


def http_get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="replace")


def parse_views(s: str) -> int | None:
    s = (s or "").strip().upper()
    if not s:
        return None
    if s.endswith("K"):
        try:
            return int(float(s[:-1]) * 1000)
        except ValueError:
            return None
    if s.endswith("M"):
        try:
            return int(float(s[:-1]) * 1_000_000)
        except ValueError:
            return None
    try:
        return int(s.replace(",", "").replace(" ", ""))
    except ValueError:
        return None


def parse_page(html: str, channel_slug: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    posts: list[dict] = []
    for msg in soup.select(".tgme_widget_message[data-post]"):
        data_post = msg.get("data-post", "")
        try:
            post_id = int(data_post.rsplit("/", 1)[1])
        except (ValueError, IndexError):
            continue

        text_div = msg.select_one(".tgme_widget_message_text.js-message_text")
        text = text_div.get_text("\n", strip=True) if text_div else ""

        time_el = msg.select_one(".tgme_widget_message_date time")
        date = time_el.get("datetime") if time_el else None

        views_el = msg.select_one(".tgme_widget_message_views")
        views = parse_views(views_el.get_text(strip=True)) if views_el else None

        reactions: dict[str, int] = {}
        for r in msg.select(".tgme_reaction"):
            emoji_el = r.select_one("b")
            emoji = emoji_el.get_text(strip=True) if emoji_el else ""
            full = r.get_text(" ", strip=True)
            count_str = full.replace(emoji, "", 1).strip() if emoji else full
            try:
                cnt = int(count_str)
            except ValueError:
                continue
            if emoji:
                reactions[emoji] = cnt

        has_photo = bool(msg.select_one(".tgme_widget_message_photo_wrap"))
        has_video = bool(msg.select_one(".tgme_widget_message_video"))
        has_doc = bool(msg.select_one(".tgme_widget_message_document"))

        media_type = None
        if has_photo:
            media_type = "photo"
        elif has_video:
            media_type = "video"
        elif has_doc:
            media_type = "document"

        posts.append({
            "id": post_id,
            "date": date,
            "text": text,
            "char_count": len(text),
            "views": views,
            "forwards": None,  # not available in public view
            "replies": None,  # not available
            "reactions": reactions,
            "has_media": media_type is not None,
            "media_type": media_type,
            "link": f"https://t.me/{data_post}",
            "_source": "t.me_public_web",
        })
    return posts


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--pages",
        type=int,
        default=10,
        help="Maximum number of pages to fetch (default: 10).",
    )
    ap.add_argument(
        "--sleep",
        type=float,
        default=0.5,
        help="Sleep between pages, seconds (default: 0.5).",
    )
    args = ap.parse_args()

    channel = read_channel_from_config()
    channel_slug = channel.lstrip("@")

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    out = DATA_DIR / "posts.jsonl"

    all_posts: dict[int, dict] = {}
    next_url = f"https://t.me/s/{channel_slug}"

    for page_idx in range(args.pages):
        print(f"[fetch_public] fetching page {page_idx + 1}: {next_url}")
        try:
            html = http_get(next_url)
        except Exception as e:
            print(f"[fetch_public] error: {e}", file=sys.stderr)
            break

        page_posts = parse_page(html, channel_slug)
        if not page_posts:
            print("[fetch_public] no posts on this page, stopping")
            break

        new_count = 0
        for p in page_posts:
            if p["id"] not in all_posts:
                all_posts[p["id"]] = p
                new_count += 1

        if new_count == 0:
            print("[fetch_public] no new posts, stopping pagination")
            break

        # Find earliest id on this page → use as `before` for next request
        earliest = min(p["id"] for p in page_posts)
        if earliest <= 1:
            print("[fetch_public] reached oldest post, stopping")
            break
        next_url = f"https://t.me/s/{channel_slug}?before={earliest}"
        time.sleep(args.sleep)

    sorted_posts = sorted(all_posts.values(), key=lambda x: x["id"], reverse=True)
    with out.open("w", encoding="utf-8") as f:
        for p in sorted_posts:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")

    print(f"[fetch_public] wrote {len(sorted_posts)} posts → {out}")
    print("[fetch_public] note: public web view is limited; for full data run scripts/fetch_channel.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
