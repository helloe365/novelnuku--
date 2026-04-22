from __future__ import annotations

import argparse
import csv
import re
from dataclasses import dataclass
from pathlib import Path


WORD_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
DEFAULT_INPUT = Path("output/full-cache")
DEFAULT_TSV = Path("output/phrase-candidates.tsv")
DEFAULT_MD = Path("output/phrase-candidates.md")


@dataclass(frozen=True)
class PhraseStat:
    phrase: str
    n: int
    count: int
    chapter_count: int
    first_chapter: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract frequent multi-word phrases from cached chapter markdown files."
    )
    parser.add_argument(
        "input",
        nargs="?",
        default=str(DEFAULT_INPUT),
        help="Input chapter directory or a single markdown file.",
    )
    parser.add_argument("--min-n", type=int, default=2, help="Minimum phrase length.")
    parser.add_argument("--max-n", type=int, default=8, help="Maximum phrase length.")
    parser.add_argument(
        "--min-count",
        type=int,
        default=10,
        help="Minimum total occurrences required for a phrase to be reported.",
    )
    parser.add_argument(
        "--min-chapters",
        type=int,
        default=2,
        help="Minimum number of chapters a phrase must appear in.",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=200000,
        help="Maximum number of phrases to keep after sorting.",
    )
    parser.add_argument(
        "--tsv",
        default=str(DEFAULT_TSV),
        help="Path for TSV output.",
    )
    parser.add_argument(
        "--markdown",
        default=str(DEFAULT_MD),
        help="Path for markdown output.",
    )
    parser.add_argument(
        "--no-markdown",
        action="store_true",
        help="Skip writing the markdown summary.",
    )
    return parser.parse_args()


def iter_markdown_files(input_path: Path) -> list[Path]:
    if input_path.is_file():
        return [input_path]
    if not input_path.exists():
        raise FileNotFoundError(f"Input path does not exist: {input_path}")

    files = sorted(path for path in input_path.glob("*.md") if path.is_file())
    if not files:
        raise FileNotFoundError(f"No markdown files found in: {input_path}")
    return files


def normalize_markdown(text: str) -> str:
    lines: list[str] = []
    in_code_block = False

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if line.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue
        if line.startswith("#"):
            continue
        if line.startswith(">"):
            continue
        if not line:
            continue
        lines.append(line)

    return " ".join(lines)


def tokenize(text: str) -> list[str]:
    return [match.group(0).lower() for match in WORD_RE.finditer(text)]


def iter_ngrams(tokens: list[str], min_n: int, max_n: int):
    token_count = len(tokens)
    for n in range(min_n, max_n + 1):
        if n > token_count:
            continue
        for index in range(token_count - n + 1):
            yield tuple(tokens[index : index + n])


def collect_phrase_statistics(
    files: list[Path],
    min_n: int,
    max_n: int,
) -> dict[tuple[str, ...], dict[str, object]]:
    stats: dict[tuple[str, ...], dict[str, object]] = {}

    for file_path in files:
        text = file_path.read_text(encoding="utf-8")
        tokens = tokenize(normalize_markdown(text))

        for phrase in iter_ngrams(tokens, min_n=min_n, max_n=max_n):
            entry = stats.setdefault(
                phrase,
                {"count": 0, "chapters": set(), "first_chapter": file_path.stem},
            )
            entry["count"] = int(entry["count"]) + 1
            chapters = entry["chapters"]
            assert isinstance(chapters, set)
            chapters.add(file_path.stem)

    return stats


def build_rows(
    stats: dict[tuple[str, ...], dict[str, object]],
    min_count: int,
    min_chapters: int,
    top: int,
) -> list[PhraseStat]:
    rows: list[PhraseStat] = []
    for phrase_tokens, payload in stats.items():
        count = int(payload["count"])
        chapters = payload["chapters"]
        assert isinstance(chapters, set)
        chapter_count = len(chapters)
        if count < min_count or chapter_count < min_chapters:
            continue

        rows.append(
            PhraseStat(
                phrase=" ".join(phrase_tokens),
                n=len(phrase_tokens),
                count=count,
                chapter_count=chapter_count,
                first_chapter=str(payload["first_chapter"]),
            )
        )

    rows.sort(key=lambda item: (-item.chapter_count, -item.count, item.n, item.phrase))
    return rows[:top]


def write_tsv(path: Path, rows: list[PhraseStat]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(["phrase", "n", "count", "chapter_count", "first_chapter"])
        for row in rows:
            writer.writerow([row.phrase, row.n, row.count, row.chapter_count, row.first_chapter])


def write_markdown(path: Path, source: Path, rows: list[PhraseStat]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Frequent Phrase Candidates",
        "",
        f"Source: {source}",
        "",
        "| Phrase | N | Count | Chapters | First chapter |",
        "| --- | ---: | ---: | ---: | --- |",
    ]
    for row in rows:
        lines.append(
            f"| {row.phrase} | {row.n} | {row.count} | {row.chapter_count} | {row.first_chapter} |"
        )
    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    args = parse_args()
    if args.min_n < 1:
        raise ValueError("--min-n must be at least 1")
    if args.max_n < args.min_n:
        raise ValueError("--max-n must be greater than or equal to --min-n")

    input_path = Path(args.input)
    files = iter_markdown_files(input_path)

    stats = collect_phrase_statistics(files, min_n=args.min_n, max_n=args.max_n)
    rows = build_rows(
        stats,
        min_count=args.min_count,
        min_chapters=args.min_chapters,
        top=args.top,
    )

    write_tsv(Path(args.tsv), rows)
    if not args.no_markdown:
        write_markdown(Path(args.markdown), input_path, rows)

    print(f"[INFO] scanned {len(files)} files")
    print(f"[INFO] wrote {len(rows)} phrase candidates")
    print(f"[INFO] tsv: {Path(args.tsv)}")
    if not args.no_markdown:
        print(f"[INFO] markdown: {Path(args.markdown)}")


if __name__ == "__main__":
    main()