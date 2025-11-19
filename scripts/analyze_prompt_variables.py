#!/usr/bin/env python3
"""
Analyze system prompt documents for templated variables that appear as {{...}}.

The script walks the workspace, collects all prompt-like text files, extracts any
double-curly placeholders, categorizes them semantically, and emits a JSON
summary that includes per-file proportions and aggregated statistics.
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Sequence


ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER_PATTERN = re.compile(r"\{\{([^{}]+)\}\}")
TEXT_SUFFIXES: Sequence[str] = (".txt", ".md", ".mkd", ".markdown", ".rst")
EXCLUDED_FILENAMES = {"README.md", "LICENSE"}
EXCLUDED_TOP_LEVEL_DIRS = {"scripts", "reports", ".git", ".cursor", "__pycache__", ".cache"}
SEMANTIC_BUCKETS: Sequence[tuple[str, Sequence[str]]] = (
    ("temporal/current_time", ("date", "time", "today", "now", "utc", "timezone")),
    ("user_profile", ("user", "customer", "client", "name", "profile")),
    ("locale/language", ("locale", "language", "lang", "country")),
    ("conversation_context", ("conversation", "message", "history", "thread")),
    ("search_query_template", ("query", "queries", "search")),
    ("task_schedule", ("schedule", "rrule", "dtstart", "offset")),
    ("persona/style", ("persona", "tone", "style", "voice")),
)


@dataclass
class FileResult:
    path: str
    total_chars: int
    placeholder_count: int
    unique_placeholders: List[str]
    placeholder_char_share: float
    bucket_counts: Dict[str, int]


def find_prompt_files(root: Path) -> List[Path]:
    files: List[Path] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root)
        if any(part.startswith(".") for part in rel.parts):
            continue
        if path.name in EXCLUDED_FILENAMES:
            continue
        if rel.parts and rel.parts[0] in EXCLUDED_TOP_LEVEL_DIRS:
            continue
        if rel.parent == Path(".") and path.suffix.lower() not in TEXT_SUFFIXES:
            # Skip miscellaneous root files that are not obvious prompt docs.
            continue
        files.append(path)
    return sorted(files)


def categorize_placeholder(placeholder: str) -> str:
    text = placeholder.lower()
    for bucket, keywords in SEMANTIC_BUCKETS:
        if any(keyword in text for keyword in keywords):
            return bucket
    return "other/uncategorized"


def analyze_file(path: Path) -> FileResult:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    matches = PLACEHOLDER_PATTERN.findall(raw)
    total_chars = len(raw)
    placeholder_chars = sum(len(m) + 4 for m in matches)  # include braces
    share = (placeholder_chars / total_chars) if total_chars else 0.0
    bucket_counts: Dict[str, int] = {}
    for match in matches:
        bucket = categorize_placeholder(match)
        bucket_counts[bucket] = bucket_counts.get(bucket, 0) + 1
    return FileResult(
        path=str(path.relative_to(ROOT)),
        total_chars=total_chars,
        placeholder_count=len(matches),
        unique_placeholders=sorted(set(match.strip() for match in matches)),
        placeholder_char_share=share,
        bucket_counts=bucket_counts,
    )


def aggregate(results: Sequence[FileResult]) -> dict:
    total_chars = sum(r.total_chars for r in results)
    total_placeholder_chars = sum(
        r.placeholder_char_share * r.total_chars for r in results
    )
    bucket_counts: Dict[str, int] = {}
    unique_placeholders: set[str] = set()
    total_placeholders = 0
    files_with_placeholders = 0
    for res in results:
        total_placeholders += res.placeholder_count
        if res.placeholder_count:
            files_with_placeholders += 1
            unique_placeholders.update(res.unique_placeholders)
        for bucket, count in res.bucket_counts.items():
            bucket_counts[bucket] = bucket_counts.get(bucket, 0) + count
    return {
        "total_files": len(results),
        "files_with_placeholders": files_with_placeholders,
        "total_placeholders": total_placeholders,
        "unique_placeholders": sorted(unique_placeholders),
        "overall_placeholder_char_share": (
            (total_placeholder_chars / total_chars) if total_chars else 0.0
        ),
        "bucket_counts": bucket_counts,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Scan system prompt documents for {{variable}} placeholders."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="Workspace root to scan.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "reports" / "prompt_variable_report.json",
        help="Path to write the JSON report.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    global ROOT  # type: ignore  # pylint: disable=global-statement
    ROOT = args.root.resolve()
    prompt_files = find_prompt_files(ROOT)
    results = [analyze_file(path) for path in prompt_files]
    payload = {
        "meta": {"root": str(ROOT)},
        "summary": aggregate(results),
        "files": [asdict(result) for result in results],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(payload, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
