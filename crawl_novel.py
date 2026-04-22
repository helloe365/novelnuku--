from __future__ import annotations

import argparse
import random
import re
import time
from pathlib import Path
from typing import Iterable

import requests
from lxml import html


TITLE_XPATH = "/html/body/div[1]/div[2]/div/div[1]/article/div[2]/div/div[1]/h1"
CONTENT_XPATHS = (
    "/html/body/div[1]/div[2]/div/div[1]/article/div[2]/div/div[1]/div[1]",
    "/html/body/div[1]/div[2]/div/div[1]/article/div[2]/div/div[4]",
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Crawl novelnuku chapters and export title/content to one markdown file."
    )
    parser.add_argument(
        "--base-url",
        default="https://novelnuku.com/surviving-the-game-as-a-barbarian-en-chapter-{chapter}/",
        help="Chapter URL template. Must include {chapter} placeholder.",
    )
    parser.add_argument("--start", type=int, default=0, help="Start chapter number.")
    parser.add_argument("--end", type=int, default=739, help="End chapter number.")
    parser.add_argument(
        "--output",
        default="output/surviving-the-game-as-a-barbarian-en.md",
        help="Final merged markdown file.",
    )
    parser.add_argument(
        "--cache-dir",
        default="output/chapters",
        help="Per-chapter cache directory for resume support.",
    )
    parser.add_argument("--timeout", type=float, default=20.0, help="Request timeout seconds.")
    parser.add_argument("--retries", type=int, default=3, help="Retries for each chapter.")
    parser.add_argument(
        "--delay",
        type=float,
        default=0.8,
        help="Base delay in seconds between chapter requests.",
    )
    parser.add_argument(
        "--jitter",
        type=float,
        default=0.5,
        help="Random jitter upper bound in seconds added to delay.",
    )
    parser.add_argument(
        "--user-agent",
        default=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        ),
        help="HTTP User-Agent header.",
    )
    return parser.parse_args()


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.strip() for line in text.split("\n")]

    cleaned: list[str] = []
    for line in lines:
        if not line:
            if cleaned and cleaned[-1] != "":
                cleaned.append("")
            continue

        # Remove obvious navigation/share noise that may leak from top content container.
        if line.lower() in {"prev", "next", "list chapter", "read settings"}:
            continue
        if line.startswith("Share on "):
            continue

        cleaned.append(line)

    while cleaned and cleaned[-1] == "":
        cleaned.pop()

    return "\n".join(cleaned)


def collect_node_text(tree: html.HtmlElement, xpath_expr: str) -> str:
    nodes = tree.xpath(xpath_expr)
    if not nodes:
        return ""

    parts: list[str] = []
    for node in nodes:
        if isinstance(node, str):
            parts.append(node)
        else:
            parts.append(node.text_content())

    return normalize_text("\n".join(parts))


def markdown_escape_heading(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def chapter_cache_path(cache_dir: Path, chapter: int) -> Path:
    return cache_dir / f"chapter-{chapter:04d}.md"


def fetch_chapter(
    session: requests.Session,
    chapter: int,
    base_url: str,
    timeout: float,
    retries: int,
) -> tuple[str, str]:
    url = base_url.format(chapter=chapter)
    last_error: Exception | None = None

    for attempt in range(1, retries + 1):
        try:
            response = session.get(url, timeout=timeout)
            response.raise_for_status()

            tree = html.fromstring(response.text)
            title = collect_node_text(tree, TITLE_XPATH)
            content_parts = [collect_node_text(tree, xp) for xp in CONTENT_XPATHS]
            content = normalize_text("\n\n".join(part for part in content_parts if part))

            if not title:
                raise ValueError(f"Title not found for chapter {chapter} at {url}")
            if not content:
                raise ValueError(f"Content not found for chapter {chapter} at {url}")

            return title, content
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if attempt < retries:
                backoff = min(12.0, 2.0 ** (attempt - 1))
                print(
                    f"[WARN] chapter {chapter} attempt {attempt}/{retries} failed: {exc}; "
                    f"retrying after {backoff:.1f}s"
                )
                time.sleep(backoff)
            else:
                break

    assert last_error is not None
    raise last_error


def write_chapter_markdown(path: Path, title: str, content: str) -> None:
    section = f"# {markdown_escape_heading(title)}\n\n{content}\n"
    path.write_text(section, encoding="utf-8")


def iter_chapter_numbers(start: int, end: int) -> Iterable[int]:
    if end < start:
        raise ValueError("--end must be greater than or equal to --start")
    return range(start, end + 1)


def merge_chapters(cache_dir: Path, output_path: Path, start: int, end: int) -> None:
    merged_sections: list[str] = []
    missing: list[int] = []

    for chapter in iter_chapter_numbers(start, end):
        cache_path = chapter_cache_path(cache_dir, chapter)
        if not cache_path.exists():
            missing.append(chapter)
            continue
        merged_sections.append(cache_path.read_text(encoding="utf-8").strip())

    if missing:
        missing_preview = ", ".join(str(x) for x in missing[:20])
        extra = "..." if len(missing) > 20 else ""
        raise RuntimeError(
            f"Cannot merge, missing {len(missing)} chapters: {missing_preview}{extra}"
        )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_text = "\n\n---\n\n".join(merged_sections) + "\n"
    output_path.write_text(output_text, encoding="utf-8")


def main() -> None:
    args = parse_args()

    cache_dir = Path(args.cache_dir)
    output_path = Path(args.output)
    cache_dir.mkdir(parents=True, exist_ok=True)

    session = requests.Session()
    session.headers.update(
        {
            "User-Agent": args.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        }
    )

    failed: list[tuple[int, str]] = []
    total = args.end - args.start + 1
    done = 0

    print(f"[INFO] start crawling {total} chapters: {args.start}..{args.end}")

    for chapter in iter_chapter_numbers(args.start, args.end):
        cache_path = chapter_cache_path(cache_dir, chapter)
        if cache_path.exists():
            done += 1
            if done % 50 == 0 or done == total:
                print(f"[INFO] progress {done}/{total} (cached)")
            continue

        try:
            title, content = fetch_chapter(
                session=session,
                chapter=chapter,
                base_url=args.base_url,
                timeout=args.timeout,
                retries=args.retries,
            )
            write_chapter_markdown(cache_path, title, content)
            done += 1
            print(f"[OK] chapter {chapter} saved")
        except Exception as exc:  # noqa: BLE001
            failed.append((chapter, str(exc)))
            print(f"[ERROR] chapter {chapter} failed: {exc}")

        sleep_s = max(0.0, args.delay + random.random() * max(0.0, args.jitter))
        if sleep_s:
            time.sleep(sleep_s)

    if failed:
        failed_path = output_path.parent / "failed-chapters.txt"
        failed_path.parent.mkdir(parents=True, exist_ok=True)
        failed_report = "\n".join(f"{ch}\t{err}" for ch, err in failed)
        failed_path.write_text(failed_report + "\n", encoding="utf-8")
        print(f"[WARN] failed chapters: {len(failed)}; report: {failed_path}")

    merge_chapters(cache_dir=cache_dir, output_path=output_path, start=args.start, end=args.end)
    print(f"[INFO] merged markdown written: {output_path}")

    if failed:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
