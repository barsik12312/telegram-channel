"""Walk the Obsidian vault and dump notes into data/vault.jsonl.

One note = one JSON line with: path, title, body, tags, links, created, modified, word_count.

Usage:
    python scripts/parse_vault.py
    python scripts/parse_vault.py --include-canvas
    python scripts/parse_vault.py --vault "C:\\Obsidian\\New-Life"
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml
from _common import DATA_DIR, Config, ensure_data_dirs

VAULT_PATH = DATA_DIR / "vault.jsonl"

WIKILINK_RE = re.compile(r"\[\[([^\[\]\|#]+)(?:#[^\[\]\|]*)?(?:\|[^\[\]]*)?\]\]")
TAG_RE = re.compile(r"(?:^|\s)#([\w\-/]+)")
FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)


def extract_title(path: Path, body: str) -> str:
    for line in body.splitlines():
        line = line.strip()
        if line.startswith("# "):
            return line[2:].strip()
    return path.stem


def extract_tags(body: str, frontmatter: dict) -> list[str]:
    tags: set[str] = set()
    for m in TAG_RE.finditer(body):
        tags.add(m.group(1))
    fm_tags = frontmatter.get("tags") or frontmatter.get("tag")
    if isinstance(fm_tags, list):
        tags.update(str(t).lstrip("#") for t in fm_tags)
    elif isinstance(fm_tags, str):
        for t in re.split(r"[,\s]+", fm_tags):
            if t:
                tags.add(t.lstrip("#"))
    return sorted(tags)


def extract_links(body: str) -> list[str]:
    return sorted({m.group(1).strip() for m in WIKILINK_RE.finditer(body)})


def parse_frontmatter(text: str) -> tuple[dict, str]:
    m = FRONTMATTER_RE.match(text)
    if not m:
        return {}, text
    raw = m.group(1)
    body = text[m.end():]
    try:
        fm = yaml.safe_load(raw) or {}
    except yaml.YAMLError:
        fm = {}
    if not isinstance(fm, dict):
        fm = {}
    return fm, body


def parse_canvas(path: Path) -> str:
    """Extract text nodes from an Obsidian .canvas file (JSON)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return ""
    parts: list[str] = []
    for node in data.get("nodes", []):
        if node.get("type") == "text" and node.get("text"):
            parts.append(str(node["text"]))
    return "\n\n".join(parts)


def is_skippable(path: Path) -> bool:
    parts = set(path.parts)
    skip = {".obsidian", ".trash", ".git", "node_modules"}
    return bool(parts & skip)


def iter_notes(vault: Path, include_canvas: bool) -> list[Path]:
    files: list[Path] = []
    for p in vault.rglob("*"):
        if not p.is_file() or is_skippable(p.relative_to(vault)):
            continue
        if p.suffix.lower() == ".md":
            files.append(p)
        elif include_canvas and p.suffix.lower() == ".canvas":
            files.append(p)
    return files


def parse_note(path: Path, vault: Path, include_canvas: bool) -> dict | None:
    rel = path.relative_to(vault).as_posix()
    try:
        if path.suffix.lower() == ".canvas":
            if not include_canvas:
                return None
            body = parse_canvas(path)
            fm: dict = {}
        else:
            text = path.read_text(encoding="utf-8")
            fm, body = parse_frontmatter(text)
    except (UnicodeDecodeError, OSError) as e:
        print(f"[parse_vault] skip {rel}: {e}", file=sys.stderr)
        return None

    body = body.strip()
    if not body:
        return None

    stat = path.stat()
    return {
        "path": rel,
        "title": extract_title(path, body),
        "body": body,
        "tags": extract_tags(body, fm),
        "links": extract_links(body),
        "created": datetime.fromtimestamp(stat.st_ctime, tz=timezone.utc).isoformat(),
        "modified": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
        "word_count": len(body.split()),
        "char_count": len(body),
        "frontmatter": fm,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse Obsidian vault into JSONL.")
    parser.add_argument("--vault", type=str, default=None, help="Override vault path (default: from .env / config.yaml).")
    parser.add_argument("--include-canvas", action="store_true", help="Include .canvas files (text nodes only).")
    args = parser.parse_args()

    if args.vault:
        vault = Path(args.vault).expanduser()
    else:
        cfg = Config.load()
        vault = cfg.vault_path

    if not vault.exists():
        sys.exit(f"vault not found at {vault}. Check OBSIDIAN_VAULT_PATH in .env.")
    if not vault.is_dir():
        sys.exit(f"vault path {vault} is not a directory.")

    ensure_data_dirs()

    notes = iter_notes(vault, include_canvas=args.include_canvas)
    print(f"[parse_vault] vault={vault} found_files={len(notes)}")

    written = 0
    skipped = 0
    with VAULT_PATH.open("w", encoding="utf-8") as out:
        for path in notes:
            rec = parse_note(path, vault, args.include_canvas)
            if rec is None:
                skipped += 1
                continue
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            written += 1

    print(f"[parse_vault] done. written={written} skipped_empty={skipped} → {VAULT_PATH}")


if __name__ == "__main__":
    main()
