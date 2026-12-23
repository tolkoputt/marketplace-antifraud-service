"""Run the deterministic lexical baseline on the labeled dataset.

This baseline is intentionally simple and uses no model: it blocks a listing
when its title or description contains any keyword from a category list. It
exists to show what a non-model system achieves on the same examples before
comparing it with Jev.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from run_experiment import CATEGORIES, load_dataset, sha256, summarize


def load_baseline(path: Path) -> dict[str, Any]:
    baseline = json.loads(path.read_text(encoding="utf-8"))
    for category in CATEGORIES:
        patterns = baseline.get("categories", {}).get(category)
        if not isinstance(patterns, list) or not patterns:
            raise ValueError(f"missing patterns for {category}")
        if any(not isinstance(p, str) or not p for p in patterns):
            raise ValueError(f"bad pattern in {category}")
    return baseline


def predict(
    baseline: dict[str, Any],
    ad_input: dict[str, Any],
) -> dict[str, Any]:
    text = "\n".join(str(ad_input[field]) for field in baseline["fields"]).lower()
    matched: dict[str, list[str]] = {}
    for category in CATEGORIES:
        hits = [
            pattern
            for pattern in baseline["categories"][category]
            if pattern.lower() in text
        ]
        if hits:
            matched[category] = hits
    categories = [category for category in CATEGORIES if category in matched]
    if not categories:
        return {
            "decision": "allow",
            "reason_categories": [],
            "reason": None,
            "matched_patterns": {},
        }
    parts = [baseline["reason_parts"][category] for category in categories]
    reason = baseline["reason_template"].format(
        parts=baseline["reason_join"].join(parts)
    )
    return {
        "decision": "block",
        "reason_categories": categories,
        "reason": reason,
        "matched_patterns": matched,
    }


def run(args: argparse.Namespace) -> int:
    dataset_path = Path(args.dataset)
    baseline_path = Path(args.baseline)
    rows = load_dataset(dataset_path)
    baseline = load_baseline(baseline_path)
    split_rows = [row for row in rows if row["split"] == args.split]
    if not split_rows:
        raise SystemExit(f"no examples for split={args.split}")

    results: list[dict[str, Any]] = []
    for row in split_rows:
        predicted = predict(baseline, row["input"])
        result = {
            "id": row["id"],
            "split": row["split"],
            "expected": row["expected"],
            "predicted": predicted,
            "model": None,
            "usage": None,
            "latency_ms": 0.0,
            "error": None,
            "decision_match": (predicted["decision"] == row["expected"]["decision"]),
            "categories_match": (
                set(predicted["reason_categories"])
                == set(row["expected"]["reason_categories"])
            ),
        }
        results.append(result)

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    summary = summarize(results, {"policy_version": baseline["baseline_version"]})
    metadata = {
        "generated_at": datetime.now(UTC).isoformat(),
        "dataset": str(dataset_path),
        "dataset_sha256": sha256(dataset_path),
        "dataset_version": baseline.get("dataset_version"),
        "baseline": str(baseline_path),
        "baseline_sha256": hashlib.sha256(baseline_path.read_bytes()).hexdigest(),
        "baseline_version": baseline["baseline_version"],
        "baseline_snapshot": baseline,
        "split": args.split,
        "examples": len(split_rows),
    }
    (output_dir / "results.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in results),
        encoding="utf-8",
    )
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (output_dir / "run.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset",
        default="experiments/antifraud-jev/dataset.jsonl",
    )
    parser.add_argument(
        "--baseline",
        default=("experiments/antifraud-jev/baselines/baseline-lexical-ru-v1.json"),
    )
    parser.add_argument("--split", choices=("dev", "holdout"), default="dev")
    parser.add_argument("--output-dir", required=True)
    args = parser.parse_args()
    raise SystemExit(run(args))


if __name__ == "__main__":
    main()
