from __future__ import annotations

import argparse
import csv
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


WORD_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
ACRONYM_RE = re.compile(r"^[A-Z]{2,}[A-Z0-9]*$")
QUOTE_RE = re.compile(r'"([^"\\]*(?:\\.[^"\\]*)*)"|“([^”]*)”')
SYSTEM_HINT_RE = re.compile(
    r"\b(quest|system|notification|alert|you have learned|learned|skill|ability|spell|level up|hp|mp|npc)\b",
    re.IGNORECASE,
)
SKILL_HINT_RE = re.compile(
    r"\b(learned|casts?|casted|use[sd]?|unlocked|skill|ability|spell|technique)\b",
    re.IGNORECASE,
)

DEFAULT_INPUT = Path("output/full-cache")
DEFAULT_TSV = Path("output/term-glossary.tsv")
DEFAULT_MD = Path("output/term-glossary.md")

STOPWORDS = {
    "a",
    "about",
    "above",
    "after",
    "again",
    "against",
    "all",
    "am",
    "an",
    "and",
    "any",
    "are",
    "as",
    "at",
    "be",
    "because",
    "been",
    "before",
    "being",
    "below",
    "between",
    "both",
    "but",
    "by",
    "can",
    "did",
    "do",
    "does",
    "doing",
    "down",
    "during",
    "each",
    "few",
    "for",
    "from",
    "further",
    "had",
    "has",
    "have",
    "having",
    "he",
    "her",
    "here",
    "hers",
    "herself",
    "him",
    "himself",
    "his",
    "how",
    "i",
    "if",
    "in",
    "into",
    "is",
    "it",
    "its",
    "itself",
    "just",
    "me",
    "more",
    "most",
    "my",
    "myself",
    "no",
    "nor",
    "not",
    "now",
    "of",
    "off",
    "on",
    "once",
    "only",
    "or",
    "other",
    "our",
    "ours",
    "ourselves",
    "out",
    "over",
    "own",
    "same",
    "she",
    "should",
    "so",
    "some",
    "such",
    "than",
    "that",
    "the",
    "their",
    "theirs",
    "them",
    "themselves",
    "then",
    "there",
    "these",
    "they",
    "this",
    "those",
    "through",
    "to",
    "too",
    "under",
    "until",
    "up",
    "very",
    "was",
    "we",
    "were",
    "what",
    "when",
    "where",
    "which",
    "while",
    "who",
    "whom",
    "why",
    "will",
    "with",
    "would",
    "you",
    "your",
    "yours",
    "yourself",
    "yourselves",
}

PLACE_HINTS = {
    "forest",
    "tower",
    "temple",
    "city",
    "village",
    "kingdom",
    "empire",
    "island",
    "mountain",
    "valley",
    "river",
    "sea",
    "lake",
    "dungeon",
}

FACTION_HINTS = {
    "tribe",
    "guild",
    "order",
    "clan",
    "alliance",
    "legion",
    "church",
    "court",
    "house",
}

TITLE_NOISE = STOPWORDS | {"yes", "no", "okay", "ok", "oh", "ah", "hmm"}


@dataclass(frozen=True)
class TermRow:
    term: str
    category: str
    count: int
    chapter_count: int
    score: int
    tier: str
    forms: str
    first_chapter: str


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Extract translatable glossary terms (names, skills, world terms) from chapter markdown files."
    )
    parser.add_argument(
        "input",
        nargs="?",
        default=str(DEFAULT_INPUT),
        help="Input chapter directory or a single markdown file.",
    )
    parser.add_argument(
        "--min-count",
        type=int,
        default=2,
        help="Minimum total occurrences required for a term before score filtering.",
    )
    parser.add_argument(
        "--min-score",
        type=int,
        default=6,
        help="Minimum score required for high-confidence glossary output.",
    )
    parser.add_argument(
        "--must-score",
        type=int,
        default=10,
        help="Score threshold for must-translate terms.",
    )
    parser.add_argument(
        "--top",
        type=int,
        default=10000,
        help="Maximum number of terms to keep after sorting.",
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


def split_sentences(text: str) -> list[str]:
    chunks = [chunk.strip() for chunk in SENTENCE_SPLIT_RE.split(text)]
    return [chunk for chunk in chunks if chunk]


def is_capitalized(word: str) -> bool:
    return len(word) > 0 and word[0].isupper() and word[1:].islower()


def canonical_title(text: str) -> str:
    words = text.split()
    fixed: list[str] = []
    for word in words:
        lower = word.lower()
        if lower in {"of", "the"}:
            fixed.append(lower)
        elif ACRONYM_RE.match(word):
            fixed.append(word.upper())
        else:
            fixed.append(word[:1].upper() + word[1:].lower())
    return " ".join(fixed)


def normalize_common_word(token: str) -> str:
    word = token.lower()

    if len(word) >= 6 and word.endswith("ing"):
        word = word[:-3]
    elif len(word) >= 5 and word.endswith("ied"):
        word = word[:-3] + "y"
    elif len(word) >= 5 and word.endswith("ed"):
        word = word[:-2]

    if len(word) >= 5 and word.endswith("ies"):
        word = word[:-3] + "y"
    elif len(word) >= 4 and word.endswith("es") and not word.endswith(("ses", "xes", "zes")):
        word = word[:-2]
    elif len(word) >= 4 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        word = word[:-1]

    return word


def classify_title_phrase(phrase: str, in_quote: bool, sentence_text: str) -> str:
    words = phrase.split()
    lower_words = [word.lower() for word in words]
    joined = " ".join(lower_words)

    if len(words) == 2 and all(is_capitalized(word) for word in words):
        escaped = re.escape(phrase)
        context_re = re.compile(
            rf"\b(learned|unlock(?:ed)?|cast(?:s|ing|ed)?|use(?:s|d)?|activat(?:e|es|ed|ing))\b[^.!?]*\b{escaped}\b|\b{escaped}\b[^.!?]*\b(skill|ability|spell|technique)\b",
            re.IGNORECASE,
        )
        if in_quote and SKILL_HINT_RE.search(sentence_text):
            return "skill"
        if context_re.search(sentence_text):
            return "skill"

    if any(word in PLACE_HINTS for word in lower_words):
        return "place"
    if any(word in FACTION_HINTS for word in lower_words):
        return "faction"
    if " of " in joined or " the " in joined:
        return "proper_noun"

    return "proper_noun"


def quote_ranges(text: str) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    for match in QUOTE_RE.finditer(text):
        ranges.append((match.start(), match.end()))
    return ranges


def in_ranges(start: int, end: int, ranges: list[tuple[int, int]]) -> bool:
    for left, right in ranges:
        if start >= left and end <= right:
            return True
    return False


def collect_phrase_spans(words: list[str]) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    index = 0
    token_count = len(words)

    while index < token_count:
        if not is_capitalized(words[index]):
            index += 1
            continue

        j = index + 1
        capitalized_count = 1
        while j < token_count:
            if is_capitalized(words[j]):
                capitalized_count += 1
                j += 1
                continue
            if (
                words[j].lower() in {"of", "the"}
                and j + 1 < token_count
                and is_capitalized(words[j + 1])
            ):
                capitalized_count += 1
                j += 2
                continue
            break

        if capitalized_count >= 2:
            # Sentence-start stopword capitalization often produces false entity phrases.
            if index == 0 and words[index].lower() in STOPWORDS:
                index += 1
                continue
            spans.append((index, j))
            index = j
        else:
            index += 1

    return spans


def make_term_key(category: str, term: str) -> str:
    return f"{category}\t{term}"


def update_term(
    stats: dict[str, dict[str, object]],
    *,
    category: str,
    term: str,
    file_stem: str,
    sentence_start: bool,
    in_quote_text: bool,
    in_system_text: bool,
    form: str,
) -> None:
    key = make_term_key(category, term)
    entry = stats.setdefault(
        key,
        {
            "term": term,
            "category": category,
            "count": 0,
            "chapters": set(),
            "first_chapter": file_stem,
            "start_count": 0,
            "mid_count": 0,
            "quote_count": 0,
            "system_count": 0,
            "forms": set(),
        },
    )
    entry["count"] = int(entry["count"]) + 1

    chapters = entry["chapters"]
    assert isinstance(chapters, set)
    chapters.add(file_stem)

    forms = entry["forms"]
    assert isinstance(forms, set)
    forms.add(form)

    if sentence_start:
        entry["start_count"] = int(entry["start_count"]) + 1
    else:
        entry["mid_count"] = int(entry["mid_count"]) + 1

    if in_quote_text:
        entry["quote_count"] = int(entry["quote_count"]) + 1
    if in_system_text:
        entry["system_count"] = int(entry["system_count"]) + 1


def iter_words_with_spans(sentence: str) -> list[tuple[str, int, int]]:
    return [(m.group(0), m.start(), m.end()) for m in WORD_RE.finditer(sentence)]


def collect_term_statistics(files: list[Path]) -> dict[str, dict[str, object]]:
    stats: dict[str, dict[str, object]] = {}

    for file_path in files:
        text = file_path.read_text(encoding="utf-8")
        normalized = normalize_markdown(text)
        sentences = split_sentences(normalized)

        for sentence in sentences:
            words_with_spans = iter_words_with_spans(sentence)
            if not words_with_spans:
                continue

            words = [item[0] for item in words_with_spans]
            ranges = quote_ranges(sentence)
            in_system_text = bool(SYSTEM_HINT_RE.search(sentence))

            used_indices: set[int] = set()

            for left, right in collect_phrase_spans(words):
                phrase_tokens = words[left:right]
                content_tokens = [
                    token.lower()
                    for token in phrase_tokens
                    if token.lower() not in {"of", "the"}
                ]
                if any(token in TITLE_NOISE for token in content_tokens):
                    continue
                phrase = canonical_title(" ".join(phrase_tokens))
                in_quote_text = in_ranges(
                    words_with_spans[left][1], words_with_spans[right - 1][2], ranges
                )
                category = classify_title_phrase(
                    phrase=phrase,
                    in_quote=in_quote_text,
                    sentence_text=sentence,
                )
                update_term(
                    stats,
                    category=category,
                    term=phrase,
                    file_stem=file_path.stem,
                    sentence_start=left == 0,
                    in_quote_text=in_quote_text,
                    in_system_text=in_system_text,
                    form=" ".join(phrase_tokens),
                )
                for idx in range(left, right):
                    used_indices.add(idx)

            for idx, (word, start, end) in enumerate(words_with_spans):
                if idx in used_indices:
                    continue

                in_quote_text = in_ranges(start, end, ranges)

                if ACRONYM_RE.match(word):
                    update_term(
                        stats,
                        category="acronym",
                        term=word.upper(),
                        file_stem=file_path.stem,
                        sentence_start=idx == 0,
                        in_quote_text=in_quote_text,
                        in_system_text=in_system_text,
                        form=word,
                    )
                    continue

                if is_capitalized(word):
                    category = "person_or_name"
                    low = word.lower()
                    if low in PLACE_HINTS:
                        category = "place"
                    elif low in FACTION_HINTS:
                        category = "faction"
                    update_term(
                        stats,
                        category=category,
                        term=canonical_title(word),
                        file_stem=file_path.stem,
                        sentence_start=idx == 0,
                        in_quote_text=in_quote_text,
                        in_system_text=in_system_text,
                        form=word,
                    )
                    continue

                lower = word.lower()
                if len(lower) < 4:
                    continue
                if lower in STOPWORDS:
                    continue

                lemma = normalize_common_word(lower)
                if len(lemma) < 4 or lemma in STOPWORDS:
                    continue

                update_term(
                    stats,
                    category="world_term",
                    term=lemma,
                    file_stem=file_path.stem,
                    sentence_start=idx == 0,
                    in_quote_text=in_quote_text,
                    in_system_text=in_system_text,
                    form=lower,
                )

    return stats


def score_term(payload: dict[str, object]) -> int:
    term = str(payload["term"])
    category = str(payload["category"])
    count = int(payload["count"])
    start_count = int(payload["start_count"])
    mid_count = int(payload["mid_count"])
    quote_count = int(payload["quote_count"])
    system_count = int(payload["system_count"])

    words = term.split()
    score = 0

    if category in {"acronym", "proper_noun", "person_or_name", "place", "faction", "skill"}:
        score += 3
    if len(words) == 2:
        score += 4
    elif len(words) >= 3:
        score += 6
    if count >= 10:
        score += 5
    if quote_count > 0:
        score += 2
    if system_count > 0:
        score += 3
    if category == "world_term":
        score += 1
    if start_count > 0 and mid_count == 0:
        score -= 3

    return score


def build_rows(
    stats: dict[str, dict[str, object]],
    min_count: int,
    min_score: int,
    must_score: int,
    top: int,
) -> list[TermRow]:
    rows: list[TermRow] = []

    for payload in stats.values():
        count = int(payload["count"])
        if count < min_count:
            continue

        chapters = payload["chapters"]
        assert isinstance(chapters, set)
        chapter_count = len(chapters)

        score = score_term(payload)
        if score < min_score:
            continue

        forms = payload["forms"]
        assert isinstance(forms, set)
        form_list = sorted(forms)

        tier = "must_translate" if score >= must_score else "high_confidence"

        rows.append(
            TermRow(
                term=str(payload["term"]),
                category=str(payload["category"]),
                count=count,
                chapter_count=chapter_count,
                score=score,
                tier=tier,
                forms=", ".join(form_list[:8]),
                first_chapter=str(payload["first_chapter"]),
            )
        )

    rows.sort(
        key=lambda item: (
            -item.score,
            -item.chapter_count,
            -item.count,
            item.category,
            item.term,
        )
    )
    return rows[:top]


def write_tsv(path: Path, rows: list[TermRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter="\t")
        writer.writerow(
            [
                "term",
                "category",
                "count",
                "chapter_count",
                "score",
                "tier",
                "forms",
                "first_chapter",
            ]
        )
        for row in rows:
            writer.writerow(
                [
                    row.term,
                    row.category,
                    row.count,
                    row.chapter_count,
                    row.score,
                    row.tier,
                    row.forms,
                    row.first_chapter,
                ]
            )


def summarize_by_tier(rows: Iterable[TermRow], tier: str) -> int:
    return sum(1 for row in rows if row.tier == tier)


def write_markdown(path: Path, source: Path, rows: list[TermRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)

    must_count = summarize_by_tier(rows, "must_translate")
    high_count = summarize_by_tier(rows, "high_confidence")

    lines = [
        "# Translation Glossary Candidates",
        "",
        f"Source: {source}",
        "",
        f"- Total terms: {len(rows)}",
        f"- Must-translate terms: {must_count}",
        f"- High-confidence terms: {high_count}",
        "",
        "| Term | Category | Count | Chapters | Score | Tier | Forms | First chapter |",
        "| --- | --- | ---: | ---: | ---: | --- | --- | --- |",
    ]

    for row in rows:
        lines.append(
            f"| {row.term} | {row.category} | {row.count} | {row.chapter_count} | {row.score} | {row.tier} | {row.forms} | {row.first_chapter} |"
        )

    lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    args = parse_args()
    if args.min_count < 1:
        raise ValueError("--min-count must be at least 1")
    if args.must_score < args.min_score:
        raise ValueError("--must-score must be greater than or equal to --min-score")

    input_path = Path(args.input)
    files = iter_markdown_files(input_path)

    stats = collect_term_statistics(files)
    rows = build_rows(
        stats,
        min_count=args.min_count,
        min_score=args.min_score,
        must_score=args.must_score,
        top=args.top,
    )

    write_tsv(Path(args.tsv), rows)
    if not args.no_markdown:
        write_markdown(Path(args.markdown), input_path, rows)

    must_translate = sum(1 for row in rows if row.tier == "must_translate")

    print(f"[INFO] scanned {len(files)} files")
    print(f"[INFO] wrote {len(rows)} glossary terms")
    print(f"[INFO] must-translate terms: {must_translate}")
    print(f"[INFO] tsv: {Path(args.tsv)}")
    if not args.no_markdown:
        print(f"[INFO] markdown: {Path(args.markdown)}")


if __name__ == "__main__":
    main()
