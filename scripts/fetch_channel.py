"""Fetch posts from a Telegram channel into data/posts.jsonl.

Uses Telethon (user account, not a bot — bots cannot read arbitrary channel
history reliably). Supports incremental fetch: re-running only adds new posts.

Usage:
    python scripts/fetch_channel.py
    python scripts/fetch_channel.py --limit 500
    python scripts/fetch_channel.py --full        # re-fetch everything
    python scripts/fetch_channel.py --since 2025-01-01
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone

from _common import DATA_DIR, Config, ensure_data_dirs, get_env
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError
from telethon.tl.types import Message

POSTS_PATH = DATA_DIR / "posts.jsonl"


def serialize_message(msg: Message, channel: str) -> dict:
    """Convert a Telethon Message into a flat dict for JSONL."""
    text = (msg.message or "").strip()

    reactions: dict[str, int] = {}
    if msg.reactions and msg.reactions.results:
        for r in msg.reactions.results:
            emoji = getattr(r.reaction, "emoticon", None) or getattr(
                r.reaction, "document_id", "custom"
            )
            reactions[str(emoji)] = r.count

    link = (
        f"https://t.me/{channel.lstrip('@')}/{msg.id}"
        if not channel.startswith("-")
        else None
    )

    return {
        "id": msg.id,
        "date": msg.date.astimezone(timezone.utc).isoformat() if msg.date else None,
        "text": text,
        "char_count": len(text),
        "views": getattr(msg, "views", None),
        "forwards": getattr(msg, "forwards", None),
        "replies": (msg.replies.replies if msg.replies else None),
        "reactions": reactions,
        "has_media": bool(msg.media),
        "media_type": type(msg.media).__name__ if msg.media else None,
        "link": link,
    }


def load_existing_ids() -> set[int]:
    if not POSTS_PATH.exists():
        return set()
    ids: set[int] = set()
    with POSTS_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ids.add(json.loads(line)["id"])
            except (json.JSONDecodeError, KeyError):
                continue
    return ids


async def fetch(args: argparse.Namespace) -> None:
    cfg = Config.load()
    if not cfg.channel:
        sys.exit("config.yaml: 'channel' is empty. Set e.g. 'channel: \"@flow_questions\"'.")

    api_id = int(get_env("TG_API_ID"))
    api_hash = get_env("TG_API_HASH")
    phone = get_env("TG_PHONE")
    session_name = get_env("TG_SESSION_NAME", required=False) or "flow_questions"
    session_path = DATA_DIR / session_name

    ensure_data_dirs()

    existing_ids = set() if args.full else load_existing_ids()
    print(f"[fetch] channel={cfg.channel} existing_posts={len(existing_ids)}")

    since = None
    if args.since:
        since = datetime.fromisoformat(args.since).replace(tzinfo=timezone.utc)
        print(f"[fetch] since={since.isoformat()}")

    client = TelegramClient(
        str(session_path),
        api_id,
        api_hash,
        flood_sleep_threshold=120,
    )

    await client.connect()
    if not await client.is_user_authorized():
        print(f"[fetch] sending code to {phone} ...")
        await client.send_code_request(phone)
        code = input("Enter the code you received: ").strip()
        try:
            await client.sign_in(phone, code)
        except SessionPasswordNeededError:
            password = input("2FA password: ").strip()
            await client.sign_in(password=password)

    new_count = 0
    skipped = 0
    with POSTS_PATH.open("a", encoding="utf-8") as out:
        async for msg in client.iter_messages(cfg.channel, limit=args.limit):
            if not isinstance(msg, Message):
                continue
            if since and msg.date and msg.date < since:
                break
            if msg.id in existing_ids:
                skipped += 1
                continue
            if not (msg.message or msg.media):
                continue
            record = serialize_message(msg, cfg.channel)
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            new_count += 1
            if new_count % 50 == 0:
                print(f"[fetch] saved {new_count} new posts...")

    await client.disconnect()
    print(f"[fetch] done. new={new_count} skipped={skipped} total_in_file>={len(existing_ids) + new_count}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch Telegram channel posts via Telethon.")
    parser.add_argument("--limit", type=int, default=None, help="Max messages to iterate (None = all).")
    parser.add_argument("--full", action="store_true", help="Re-fetch everything (ignores existing posts.jsonl).")
    parser.add_argument("--since", type=str, default=None, help="Only fetch posts since this ISO date (YYYY-MM-DD).")
    args = parser.parse_args()
    asyncio.run(fetch(args))


if __name__ == "__main__":
    main()
