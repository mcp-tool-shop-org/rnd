"""Re-measure a generations file's thinking counts with the current rules, without rerunning anything.

  python -m mcptoolshop_rnd.localbuilders.recount <generations.jsonl> <out.jsonl>

Each line's `thinking_tokens` and `thinking_tokens_source` are recomputed from the reply it already stores (its
`upstream_response`, `tokens`, `reasoning_content` and `output_tokens`), so a record whose count was null before the
2026-10-17 fix (a reply cut off at the length limit, or a harmony-style template) gets its count. The original file is
never written; `<out.jsonl>` must not exist. A line whose count changes keeps its old value as `thinking_tokens_was`.
Prints a JSON summary: calls, null_before, null_after, changed, thinking_tokens, and output_tokens.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from mcptoolshop_rnd.localbuilders.proxy import _thinking_count


def recount(src: Path, dest: Path) -> dict:
    """Recompute thinking token counts from `src` JSONL into a new `dest` JSONL file."""
    if not src.is_file():
        raise ValueError(f"source generations file not found or not a regular file: {src}")
    if dest.is_symlink() or dest.exists():
        raise SystemExit(f"{dest} exists; recount never overwrites")
    if dest.resolve() == src.resolve():
        raise SystemExit("recount never rewrites its input")
    try:
        raw_text = src.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"failed to read {src}: {exc}") from exc
    out, summary = [], {"calls": 0, "null_before": 0, "null_after": 0, "changed": 0, "thinking_tokens": 0, "output_tokens": 0}
    for lineno, line in enumerate(raw_text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{src}:{lineno}: invalid JSON ({exc})") from exc
        if not isinstance(r, dict) or r.get("kind", "result") != "result":
            out.append(line)
            continue
        summary["calls"] += 1
        before = r.get("thinking_tokens")
        upstream = r.get("upstream_response") if isinstance(r.get("upstream_response"), dict) else {}
        reasoning = r.get("reasoning_content")
        raw_output_tokens = r.get("output_tokens")
        if raw_output_tokens is None:
            output_tokens = 0
        elif isinstance(raw_output_tokens, bool):
            raise ValueError(f"{src}:{lineno}: output_tokens must be an integer, got {raw_output_tokens!r}")
        else:
            try:
                output_tokens = int(raw_output_tokens)
            except (ValueError, TypeError) as exc:
                raise ValueError(f"{src}:{lineno}: invalid output_tokens {raw_output_tokens!r}: {exc}") from exc
        raw_tokens = r.get("tokens")
        if raw_tokens is None:
            tokens_list: list[str] = []
        elif isinstance(raw_tokens, list) and all(isinstance(t, str) for t in raw_tokens):
            tokens_list = list(raw_tokens)
        else:
            raise ValueError(
                f"{src}:{lineno}: tokens must be a list of strings or null, got {type(raw_tokens).__name__}"
            )
        n, source = _thinking_count(upstream, tokens_list, reasoning, output_tokens)
        if before is None:
            summary["null_before"] += 1
        if n is None:
            summary["null_after"] += 1
        if n != before:
            summary["changed"] += 1
            r["thinking_tokens_was"] = before
        r["thinking_tokens"], r["thinking_tokens_source"] = n, source
        if n is not None:
            r["thinking_words_estimate"] = None
            summary["thinking_tokens"] += n
        else:
            r["thinking_words_estimate"] = (
                len(reasoning.split()) if isinstance(reasoning, str) and reasoning.strip() else None
            )
        summary["output_tokens"] += output_tokens
        out.append(json.dumps(r, ensure_ascii=False))
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        with open(dest, "x", encoding="utf-8", newline="\n") as f:
            f.write("".join(x + "\n" for x in out))
    except FileExistsError as exc:
        raise SystemExit(f"{dest} exists; recount never overwrites") from exc
    return summary


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for recounting thinking tokens from a generations JSONL file."""
    parser = argparse.ArgumentParser(
        description="Re-measure a generations JSONL file's thinking token counts without rerunning anything.",
        epilog=(
            "Outputs a JSON summary with keys: calls, null_before, null_after, changed, "
            "thinking_tokens, output_tokens. Never overwrites dest."
        ),
    )
    parser.add_argument("src", type=Path, help="Input generations JSONL file")
    parser.add_argument("dest", type=Path, help="Output JSONL file path (must not already exist)")
    args = parser.parse_args(argv)
    try:
        summary = recount(args.src, args.dest)
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    except SystemExit as exc:
        if exc.code and not isinstance(exc.code, int):
            print(f"ERROR: {exc.code}", file=sys.stderr)
            return 1
        raise
    print(json.dumps(summary))
    return 0


if __name__ == "__main__":
    sys.exit(main())
