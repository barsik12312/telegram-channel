"""Compute simple numeric stats over data/posts.jsonl → data/stats.md.

No LLM. Just numbers: counts, lengths, top by views/reactions, time-of-day distribution.

If the repo has finalised posts in posts/<...>.md (committed, see posts/README.md),
the script also computes per-tag analytics: average views per tag, count per tag,
top tag by view-velocity. This helps decide what topics to double down on.

Usage:
    python scripts/stats_channel.py
    python scripts/stats_channel.py --last-n 100
    python scripts/stats_channel.py --no-tags          # skip tag analytics
    python scripts/stats_channel.py --posts-dir posts  # custom posts dir
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

import yaml
from _common import DATA_DIR, ensure_data_dirs

REPO_ROOT = DATA_DIR.parent
POSTS_PATH = DATA_DIR / "posts.jsonl"
STATS_PATH = DATA_DIR / "stats.md"
DEFAULT_POSTS_DIR = REPO_ROOT / "posts"
FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)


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


def parse_post_frontmatter(path: Path) -> dict | None:
    """Read frontmatter from a posts/<file>.md. Return dict or None if missing."""
    try:
        text = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None
    m = FRONTMATTER_RE.match(text)
    if not m:
        return None
    try:
        fm = yaml.safe_load(m.group(1)) or {}
    except yaml.YAMLError:
        return None
    if not isinstance(fm, dict):
        return None
    fm["_path"] = path.name
    return fm


def load_post_meta(posts_dir: Path) -> list[dict]:
    """Read frontmatter of all committed posts in posts/. Skip files starting with _."""
    if not posts_dir.exists() or not posts_dir.is_dir():
        return []
    out: list[dict] = []
    for path in sorted(posts_dir.glob("*.md")):
        if path.name.startswith("_") or path.name.lower() == "readme.md":
            continue
        fm = parse_post_frontmatter(path)
        if fm is None:
            continue
        out.append(fm)
    return out


def effective_views(post_fm: dict, channel_posts_by_id: dict[int, dict]) -> int | None:
    """Get views: first from frontmatter metrics.views, then by message_id lookup in posts.jsonl."""
    metrics = post_fm.get("metrics") or {}
    if isinstance(metrics, dict):
        v = metrics.get("views")
        if v is not None:
            try:
                return int(v)
            except (TypeError, ValueError):
                pass
    msg_id = post_fm.get("message_id")
    if msg_id is not None:
        try:
            cp = channel_posts_by_id.get(int(msg_id))
        except (TypeError, ValueError):
            cp = None
        if cp and cp.get("views") is not None:
            try:
                return int(cp["views"])
            except (TypeError, ValueError):
                pass
    return None


def write_tag_stats(
    posts_meta: list[dict],
    channel_posts: list[dict],
    out: Path,
) -> int:
    """Per-tag analytics from posts/. Returns number of tagged posts considered."""
    channel_by_id: dict[int, dict] = {}
    for cp in channel_posts:
        msg_id = cp.get("id")
        if msg_id is not None:
            try:
                channel_by_id[int(msg_id)] = cp
            except (TypeError, ValueError):
                continue

    tag_views: dict[str, list[int]] = defaultdict(list)
    tag_lengths: dict[str, list[int]] = defaultdict(list)
    tag_count: Counter[str] = Counter()
    tag_published: Counter[str] = Counter()
    total_with_tags = 0

    for fm in posts_meta:
        tags = fm.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        if not isinstance(tags, list) or not tags:
            continue
        total_with_tags += 1

        v = effective_views(fm, channel_by_id)
        length = fm.get("length_chars")
        try:
            length = int(length) if length is not None else None
        except (TypeError, ValueError):
            length = None
        is_published = (fm.get("status") or "").lower() == "published"

        for raw in tags:
            t = str(raw).lstrip("#").strip().lower()
            if not t:
                continue
            tag_count[t] += 1
            if is_published:
                tag_published[t] += 1
            if v is not None:
                tag_views[t].append(v)
            if length is not None:
                tag_lengths[t].append(length)

    lines: list[str] = []
    lines.append("# Tag analytics — posts/\n")
    lines.append(
        f"_Source: `posts/`. Generated: {datetime.now().isoformat(timespec='seconds')}._\n"
        f"_Posts considered (with at least one tag): **{total_with_tags}**._\n"
    )
    if not tag_count:
        lines.append(
            "_Ни один пост в `posts/` пока не имеет тегов во фронтматтере — "
            "добавь `tags: [obsidian, ai-tools, ...]` в `posts/<file>.md` и "
            "перезапусти `stats_channel.py`._\n"
        )
        out.write_text("\n".join(lines), encoding="utf-8")
        return 0

    lines.append("## По тегам (постов в каждом)\n")
    lines.append("| Tag | Posts | Published | Avg views | Median views | Avg length |")
    lines.append("|-----|-------|-----------|-----------|--------------|------------|")
    sorted_tags = sorted(tag_count.items(), key=lambda kv: kv[1], reverse=True)
    for tag, count in sorted_tags:
        v_list = tag_views.get(tag) or []
        l_list = tag_lengths.get(tag) or []
        avg_v = f"{int(statistics.mean(v_list))}" if v_list else "—"
        med_v = f"{int(statistics.median(v_list))}" if v_list else "—"
        avg_l = f"{int(statistics.mean(l_list))}" if l_list else "—"
        lines.append(
            f"| `{tag}` | {count} | {tag_published.get(tag, 0)} | {avg_v} | {med_v} | {avg_l} |"
        )
    lines.append("")

    tags_with_views = [(t, v) for t, v in tag_views.items() if v]
    if tags_with_views:
        ranked = sorted(
            tags_with_views, key=lambda kv: statistics.mean(kv[1]), reverse=True
        )
        lines.append("## Топ-теги по среднему охвату\n")
        for tag, vs in ranked[:10]:
            lines.append(
                f"- **{int(statistics.mean(vs))}** avg views — `{tag}` (n={len(vs)})"
            )
        lines.append("")

    lines.append("## Как использовать\n")
    lines.append(
        "- Теги с высоким средним охватом — копай в их сторону (больше постов этой темы)."
    )
    lines.append(
        "- Теги с низким охватом, но высоким count — возможно, формат выгорел. "
        "Смени угол или сделай паузу."
    )
    lines.append(
        "- Если в колонке 'Avg views' прочерки — frontmatter постов пустой (или "
        "`metrics.views: null` + `message_id` не найден в `posts.jsonl`). "
        "Запусти `fetch_channel.py` или выставь `metrics.views` вручную."
    )

    out.write_text("\n".join(lines), encoding="utf-8")
    return total_with_tags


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
    parser.add_argument("--no-tags", action="store_true", help="Skip per-tag analytics from posts/.")
    parser.add_argument("--posts-dir", type=str, default=None, help=f"Override posts directory (default: {DEFAULT_POSTS_DIR}).")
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

    if not args.no_tags:
        posts_dir = Path(args.posts_dir) if args.posts_dir else DEFAULT_POSTS_DIR
        posts_meta = load_post_meta(posts_dir)
        tag_out = DATA_DIR / "tag_stats.md"
        if not posts_meta:
            print(f"[stats] no .md files with frontmatter in {posts_dir} — skipping tag analytics")
        else:
            n = write_tag_stats(posts_meta, posts, tag_out)
            print(f"[stats] wrote {tag_out} (tagged posts: {n} / total in {posts_dir.name}: {len(posts_meta)})")


if __name__ == "__main__":
    main()
