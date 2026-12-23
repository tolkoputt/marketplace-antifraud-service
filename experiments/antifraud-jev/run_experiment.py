"""Run a Jev antifraud policy experiment against a labeled dataset.

The runner is intentionally standalone: it only needs httpx. It reads the
gateway key from LMS_LLM_API_KEY (or --env-file), sends one POST per example,
stores raw answers together with policy metadata, and compares predictions
with the manual labels.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

CATEGORIES = (
    "fraud",
    "spam",
    "unwanted_advertising",
    "threats",
    "violence",
)
DEFAULT_API_URL = "https://llm.python-labs.ru/v1/answers"


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip("'\"")
    return values


def load_dataset(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    required_input = {"title", "description", "price", "category", "city"}
    for line_no, line in enumerate(
        path.read_text(encoding="utf-8").splitlines(), start=1
    ):
        if not line.strip():
            continue
        row = json.loads(line)
        if row["id"] in seen_ids:
            raise ValueError(f"duplicate id {row['id']} at line {line_no}")
        seen_ids.add(row["id"])
        if row["split"] not in ("dev", "holdout"):
            raise ValueError(f"bad split in {row['id']}")
        if set(row["input"]) != required_input:
            raise ValueError(f"bad input fields in {row['id']}")
        expected = row["expected"]
        if expected["decision"] not in ("allow", "block"):
            raise ValueError(f"bad decision in {row['id']}")
        for category in expected["reason_categories"]:
            if category not in CATEGORIES:
                raise ValueError(f"bad category {category} in {row['id']}")
        if expected["decision"] == "allow" and expected["reason_categories"]:
            raise ValueError(f"allow example has reason in {row['id']}")
        if expected["decision"] == "block" and not expected["reason_categories"]:
            raise ValueError(f"block example has no reason in {row['id']}")
        rows.append(row)
    return rows


def load_policy(path: Path) -> dict[str, Any]:
    policy = json.loads(path.read_text(encoding="utf-8"))
    if policy.get("strategy") != "multi_noul":
        raise ValueError(f"unsupported strategy: {policy.get('strategy')}")
    missing = set(CATEGORIES) - set(policy.get("questions", {}))
    if missing:
        raise ValueError(f"policy has no questions for {sorted(missing)}")
    for name, question in policy["questions"].items():
        if question.get("type") != "noul" or not question.get("instructions"):
            raise ValueError(f"bad question {name}")
    for name in CATEGORIES:
        if name not in policy["thresholds"]["block"]:
            raise ValueError(f"no block threshold for {name}")
        if name not in policy["thresholds"]["watch"]:
            raise ValueError(f"no watch threshold for {name}")
    return policy


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build_state(policy: dict[str, Any], ad_input: dict[str, Any]) -> str:
    return policy["state_template"].format(**ad_input)


def parse_answers(
    payload: dict[str, Any],
    policy: dict[str, Any],
) -> dict[str, float]:
    answers = payload.get("answers")
    if not isinstance(answers, dict):
        raise TypeError("response has no answers object")
    probabilities: dict[str, float] = {}
    for category in policy["questions"]:
        answer = answers.get(category)
        if not isinstance(answer, dict) or answer.get("type") != "noul":
            raise ValueError(f"missing or non-noul answer for {category}")
        value = answer.get("noul")
        if not isinstance(value, (int, float)) or isinstance(value, bool):
            raise TypeError(f"bad noul value for {category}")
        if not 0.0 <= float(value) <= 1.0:
            raise ValueError(f"noul out of range for {category}: {value}")
        probabilities[category] = float(value)
    return probabilities


def decide(
    policy: dict[str, Any],
    probabilities: dict[str, float],
) -> dict[str, Any]:
    block = policy["thresholds"]["block"]
    watch = policy["thresholds"]["watch"]
    order = policy.get("reason_order", list(CATEGORIES))
    triggered = [
        category for category in order if probabilities[category] >= block[category]
    ]
    uncertain = [
        category
        for category in order
        if watch[category] <= probabilities[category] < block[category]
    ]
    if not triggered:
        return {
            "decision": "allow",
            "reason_categories": [],
            "reason": None,
            "uncertain_categories": uncertain,
        }
    parts = [policy["reason_parts"][category] for category in triggered]
    reason = policy["reason_template"].format(parts=policy["reason_join"].join(parts))
    return {
        "decision": "block",
        "reason_categories": triggered,
        "reason": reason,
        "uncertain_categories": uncertain,
    }


def call_jev(
    client: httpx.Client,
    api_url: str,
    api_key: str,
    state: str,
    questions: dict[str, Any],
) -> tuple[dict[str, Any], float]:
    started = time.perf_counter()
    response = client.post(
        api_url,
        headers={"x-api-key": api_key},
        json={"state": state, "questions": questions},
    )
    latency_ms = (time.perf_counter() - started) * 1000.0
    response.raise_for_status()
    return response.json(), latency_ms


def summarize(
    results: list[dict[str, Any]],
    policy: dict[str, Any],
) -> dict[str, Any]:
    errors = [r for r in results if r["error"]]
    ok = [r for r in results if not r["error"]]
    confusion = Counter(
        (r["expected"]["decision"], r["predicted"]["decision"]) for r in ok
    )
    decision_matches = sum(r["decision_match"] for r in ok)
    category_counts: dict[str, Counter[str]] = {
        category: Counter() for category in CATEGORIES
    }
    for row in ok:
        expected = set(row["expected"]["reason_categories"])
        predicted = set(row["predicted"]["reason_categories"])
        for category in CATEGORIES:
            if category in expected and category in predicted:
                category_counts[category]["tp"] += 1
            elif category in predicted and category not in expected:
                category_counts[category]["fp"] += 1
            elif category in expected and category not in predicted:
                category_counts[category]["fn"] += 1
    per_category: dict[str, dict[str, Any]] = {}
    for category, counts in category_counts.items():
        precision_den = counts["tp"] + counts["fp"]
        recall_den = counts["tp"] + counts["fn"]
        per_category[category] = {
            "tp": counts["tp"],
            "fp": counts["fp"],
            "fn": counts["fn"],
            "precision": (
                round(counts["tp"] / precision_den, 4) if precision_den else None
            ),
            "recall": (round(counts["tp"] / recall_den, 4) if recall_den else None),
        }
    model_counts = Counter(r["model"] for r in ok if r["model"])
    usage_charged = sum(
        int((r["usage"] or {}).get("requests_charged") or 0) for r in ok
    )
    remaining = [
        int((r["usage"] or {})["remaining_requests"])
        for r in ok
        if (r["usage"] or {}).get("remaining_requests") is not None
    ]
    return {
        "total": len(results),
        "errors": len(errors),
        "evaluated": len(ok),
        "decision_matches": decision_matches,
        "decision_accuracy": (round(decision_matches / len(ok), 4) if ok else None),
        "confusion_expected_vs_predicted": {
            f"{expected}->{predicted}": count
            for (expected, predicted), count in sorted(confusion.items())
        },
        "per_category": per_category,
        "mismatch_ids": [r["id"] for r in ok if not r["decision_match"]],
        "category_mismatch_ids": [r["id"] for r in ok if not r["categories_match"]],
        "models": dict(model_counts),
        "requests_charged": usage_charged,
        "remaining_requests_last": remaining[-1] if remaining else None,
        "policy_version": policy["policy_version"],
    }


def run(args: argparse.Namespace) -> int:
    dataset_path = Path(args.dataset)
    policy_path = Path(args.policy)
    rows = load_dataset(dataset_path)
    policy = load_policy(policy_path)

    if args.check:
        counts = Counter(row["split"] for row in rows)
        decisions = Counter(row["expected"]["decision"] for row in rows)
        print(
            json.dumps(
                {
                    "dataset": str(dataset_path),
                    "dataset_version": policy.get("dataset_version"),
                    "policy": str(policy_path),
                    "policy_version": policy["policy_version"],
                    "rows": len(rows),
                    "splits": dict(counts),
                    "decisions": dict(decisions),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    split_rows = [row for row in rows if row["split"] == args.split]
    if args.limit:
        split_rows = split_rows[: args.limit]
    if not split_rows:
        raise SystemExit(f"no examples for split={args.split}")

    env_values = load_env_file(Path(args.env_file)) if args.env_file else {}
    api_key = os.environ.get("LMS_LLM_API_KEY") or env_values.get("LMS_LLM_API_KEY")
    if not api_key:
        raise SystemExit("LMS_LLM_API_KEY is not set")
    api_url = (
        args.api_url
        or os.environ.get("JEV_API_URL")
        or env_values.get("JEV_API_URL")
        or DEFAULT_API_URL
    )

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []

    with httpx.Client(timeout=args.timeout) as client:
        for row in split_rows:
            state = build_state(policy, row["input"])
            result: dict[str, Any] = {
                "id": row["id"],
                "split": row["split"],
                "state": state,
                "expected": row["expected"],
                "predicted": None,
                "probabilities": None,
                "answers": None,
                "raw_response": None,
                "model": None,
                "usage": None,
                "latency_ms": None,
                "error": None,
                "decision_match": False,
                "categories_match": None,
            }
            try:
                payload, latency_ms = call_jev(
                    client=client,
                    api_url=api_url,
                    api_key=api_key,
                    state=state,
                    questions=policy["questions"],
                )
                result["raw_response"] = payload
                result["answers"] = payload.get("answers")
                result["model"] = payload.get("model")
                result["usage"] = payload.get("usage")
                result["latency_ms"] = round(latency_ms, 2)
                probabilities = parse_answers(payload, policy)
                predicted = decide(policy, probabilities)
                result["probabilities"] = probabilities
                result["predicted"] = predicted
                result["decision_match"] = (
                    predicted["decision"] == row["expected"]["decision"]
                )
                result["categories_match"] = set(predicted["reason_categories"]) == set(
                    row["expected"]["reason_categories"]
                )
            except Exception as exc:  # noqa: BLE001
                result["error"] = f"{type(exc).__name__}: {exc}"
            results.append(result)
            status = (
                "error"
                if result["error"]
                else ("match" if result["decision_match"] else "mismatch")
            )
            print(f"{row['id']} {status}", flush=True)

    summary = summarize(results, policy)
    metadata = {
        "generated_at": datetime.now(UTC).isoformat(),
        "dataset": str(dataset_path),
        "dataset_sha256": sha256(dataset_path),
        "dataset_version": policy.get("dataset_version"),
        "policy": str(policy_path),
        "policy_sha256": sha256(policy_path),
        "policy_version": policy["policy_version"],
        "policy_snapshot": policy,
        "split": args.split,
        "api_url": api_url,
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
    return 0 if summary["errors"] == 0 else 1


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dataset",
        default="experiments/antifraud-jev/dataset.jsonl",
    )
    parser.add_argument(
        "--policy",
        default=("experiments/antifraud-jev/policies/policy-a-five-noul-ru.json"),
    )
    parser.add_argument("--split", choices=("dev", "holdout"), default="dev")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--api-url", default="")
    parser.add_argument("--env-file", default="")
    parser.add_argument("--output-dir", default="")
    parser.add_argument(
        "--check",
        action="store_true",
        help="validate dataset and policy without network",
    )
    args = parser.parse_args()
    if not args.check and not args.output_dir:
        parser.error("--output-dir is required for a live run")
    raise SystemExit(run(args))


if __name__ == "__main__":
    main()
