"""Compute simple numeric stats over data/posts.jsonl → data/stats.md.

No LLM. Just numbers: counts, lengths, top by views/reactions, time-of-day distribution.

Usage:
    python scripts/stats_channel.py
    python scripts/stats_channel.py --last-n 100
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from _common import DATA_DIR, ensure_data_dirs

POSTS_PATH = DATA_DIR / "posts.jsonl"
STATS_PATH = DATA_DIR / "stats.md"


def load_posts() -> list[dict]:
    if not POSTS_PATH.exists():
        sys.exit(f"{POSTS_PATH} not found. Run scripts/fetch_channel.py first.")
    posts: list[dict] = []
    with POSTS_PATH.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                posts.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return posts


def total_reactions(post: dict) -> int:
    rx = post.get("reactions") or {}
    return sum(int(v) for v in rx.values()) if isinstance(rx, dict) else 0


def fmt_post(post: dict, max_chars: int = 80) -> str:
    text = (post.get("text") or "").replace("\n", " ").strip()
    if len(text) > max_chars:
        text = text[: max_chars - 1] + "…"
    date = (post.get("date") or "")[:10]
    link = post.get("link") or f"#id{post.get('id')}"
    return f"[{date}]({link}) — {text}"


def quantiles(values: list[float], n: int = 4) -> list[float]:
    if len(values) < n:
        return []
    return statistics.quantiles(values, n=n)


def write_stats(posts: list[dict], out: Path) -> None:
    posts_with_text = [p for p in posts if (p.get("text") or "").strip()]
    char_counts = [p.get("char_count") or len(p.get("text") or "") for p in posts_with_text]
    views = [p.get("views") for p in posts_with_text if p.get("views") is not None]
    reactions = [total_reactions(p) for p in posts_with_text]

    by_views = sorted(
        (p for p in posts_with_text if p.get("views") is not None),
        key=lambda p: p["views"],
        reverse=True,
    )
    by_reactions = sorted(posts_with_text, key=total_reactions, reverse=True)

    hour_dist: Counter[int] = Counter()
    weekday_dist: Counter[str] = Counter()
    weekday_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    for p in posts_with_text:
        if not p.get("date"):
            continue
        dt = datetime.fromisoformat(p["date"].replace("Z", "+00:00"))
        hour_dist[dt.hour] += 1
        weekday_dist[weekday_names[dt.weekday()]] += 1

    lines: list[str] = []
    lines.append("# Stats — channel posts\n")
    lines.append(f"_Source: `{POSTS_PATH.relative_to(DATA_DIR.parent).as_posix()}`. Generated: {datetime.now().isoformat(timespec='seconds')}._\n")
    lines.append("## Counts\n")
    lines.append(f"- Total posts (with text): **{len(posts_with_text)}**")
    lines.append(f"- With media: **{sum(1 for p in posts_with_text if p.get('has_media'))}**")
    if posts_with_text:
        first = min(p.get("date") or "" for p in posts_with_text)
        last = max(p.get("date") or "" for p in posts_with_text)
        lines.append(f"- Period: **{first[:10]} → {last[:10]}**")
    lines.append("")

    if char_counts:
        lines.append("## Length (chars)\n")
        lines.append(f"- min/median/max: **{min(char_counts)} / {int(statistics.median(char_counts))} / {max(char_counts)}**")
        lines.append(f"- mean: **{int(statistics.mean(char_counts))}**")
        q = quantiles(char_counts, n=4)
        if q:
            lines.append(f"- quartiles (Q1, Q2, Q3): **{int(q[0])}, {int(q[1])}, {int(q[2])}**")
        lines.append("")

    if views:
        lines.append("## Views\n")
        lines.append(f"- min/median/max: **{min(views)} / {int(statistics.median(views))} / {max(views)}**")
        lines.append(f"- mean: **{int(statistics.mean(views))}**")
        lines.append("")

    if any(reactions):
        lines.append("## Reactions (total per post)\n")
        nz = [r for r in reactions if r > 0]
        if nz:
            lines.append(f"- posts with reactions: **{len(nz)} / {len(reactions)}**")
            lines.append(f"- mean among non-zero: **{statistics.mean(nz):.1f}**")
        lines.append("")

    if hour_dist:
        lines.append("## Time of day (UTC, post counts by hour)\n")
        lines.append("| Hour | Count |")
        lines.append("|------|-------|")
        for h in sorted(hour_dist):
            lines.append(f"| {h:02d}:00 | {hour_dist[h]} |")
        lines.append("")

    if weekday_dist:
        lines.append("## Day of week\n")
        lines.append("| Day | Count |")
        lines.append("|-----|-------|")
        for d in weekday_names:
            lines.append(f"| {d} | {weekday_dist.get(d, 0)} |")
        lines.append("")

    lines.append("## Top 10 by views\n")
    for p in by_views[:10]:
        lines.append(f"- **{p.get('views')}** views — {fmt_post(p)}")
    lines.append("")

    lines.append("## Top 10 by total reactions\n")
    for p in by_reactions[:10]:
        if total_reactions(p) == 0:
            break
        lines.append(f"- **{total_reactions(p)}** reactions — {fmt_post(p)}")
    lines.append("")

    out.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Compute numeric stats over channel posts.")
    parser.add_argument("--last-n", type=int, default=None, help="Only consider the last N posts (newest by date).")
    args = parser.parse_args()

    ensure_data_dirs()
    posts = load_posts()
    posts.sort(key=lambda p: p.get("date") or "", reverse=True)
    if args.last_n:
        posts = posts[: args.last_n]

    if not posts:
        sys.exit("posts.jsonl is empty. Run fetch_channel.py first.")

    write_stats(posts, STATS_PATH)
    print(f"[stats] wrote {STATS_PATH} (analyzed {len(posts)} posts)")


if __name__ == "__main__":
    main()
