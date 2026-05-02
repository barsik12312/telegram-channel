"""Publish an approved post to the Telegram channel.

Reads a markdown file from posts/ (or data/drafts/), shows a preview, asks for
explicit confirmation, and posts via Telethon (user account). Updates the file's
front-matter on success: status -> published, plus published_at and message_id.

Usage:
    python scripts/publish.py --draft posts/2026-05-02_01_slug.md
    python scripts/publish.py --draft data/drafts/2026-05-02_01_slug.md
    python scripts/publish.py --draft <path> --yes      # skip interactive confirm
"""
from __future__ import annotations

import argparse
import asyncio
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from _common import DATA_DIR, Config, get_env
from telethon import TelegramClient
from telethon.errors import SessionPasswordNeededError

FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)
AGENT_NOTES_RE = re.compile(r"\n---\n\s*##\s*Заметки агента.*", re.DOTALL)


def parse_draft(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    m = FRONTMATTER_RE.match(text)
    if not m:
        sys.exit(f"draft {path} has no YAML front-matter")
    raw_fm = m.group(1)
    body = text[m.end():]

    fm: dict = {}
    for line in raw_fm.splitlines():
        if ":" in line:
            k, _, v = line.partition(":")
            fm[k.strip()] = v.strip()

    body = AGENT_NOTES_RE.sub("", body).strip()
    return fm, body


def write_draft(path: Path, fm: dict, body_pure: str, original_text: str) -> None:
    """Update only the front-matter; preserve the rest of the file (incl. agent notes)."""
    parts = original_text.split("---", 2)
    if len(parts) < 3:
        sys.exit(f"cannot rewrite front-matter for {path}")
    new_fm_lines = [f"{k}: {v}" for k, v in fm.items()]
    new_text = "---\n" + "\n".join(new_fm_lines) + "\n---\n" + parts[2]
    path.write_text(new_text, encoding="utf-8")


async def publish(args: argparse.Namespace) -> None:
    draft_path = Path(args.draft).resolve()
    if not draft_path.exists():
        sys.exit(f"draft not found: {draft_path}")

    cfg = Config.load()
    if not cfg.channel:
        sys.exit("config.yaml: 'channel' is empty")

    fm, body = parse_draft(draft_path)
    if fm.get("status") == "published":
        sys.exit(f"draft already published (message_id={fm.get('message_id')})")

    print("=" * 60)
    print(f"DRAFT: {draft_path.name}")
    print(f"CHANNEL: {cfg.channel}")
    print(f"LENGTH: {len(body)} chars")
    print("-" * 60)
    print(body)
    print("=" * 60)

    if not args.yes:
        ans = input("Publish to channel? [y/N]: ").strip().lower()
        if ans != "y":
            print("aborted by user")
            return

    api_id = int(get_env("TG_API_ID"))
    api_hash = get_env("TG_API_HASH")
    phone = get_env("TG_PHONE")
    session_name = get_env("TG_SESSION_NAME", required=False) or "flow_questions"
    session_path = DATA_DIR / session_name

    client = TelegramClient(str(session_path), api_id, api_hash, flood_sleep_threshold=120)
    await client.connect()
    if not await client.is_user_authorized():
        print(f"[publish] sending code to {phone} ...")
        await client.send_code_request(phone)
        code = input("Enter the code you received: ").strip()
        try:
            await client.sign_in(phone, code)
        except SessionPasswordNeededError:
            password = input("2FA password: ").strip()
            await client.sign_in(password=password)

    msg = await client.send_message(cfg.channel, body, link_preview=False)
    await client.disconnect()

    fm["status"] = "published"
    fm["published_at"] = datetime.now(tz=timezone.utc).isoformat(timespec="seconds")
    fm["message_id"] = str(msg.id)
    original = draft_path.read_text(encoding="utf-8")
    write_draft(draft_path, fm, body, original)

    link = f"https://t.me/{cfg.channel.lstrip('@')}/{msg.id}"
    print(f"[publish] OK — message_id={msg.id} link={link}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish an approved draft to the Telegram channel.")
    parser.add_argument("--draft", required=True, help="Path to the draft markdown file.")
    parser.add_argument("--yes", action="store_true", help="Skip interactive confirmation.")
    args = parser.parse_args()
    asyncio.run(publish(args))


if __name__ == "__main__":
    main()
