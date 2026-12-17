from __future__ import annotations

from typing import Any

from app.cities import normalize_city

SLOT_FIELDS = (
    "departure",
    "destination",
    "departure_date",
    "passengers",
    "preferred_time",
    "budget",
    "preferences",
)


def _prefs_set(value: Any) -> set[str]:
    if value is None or value == "":
        return set()

    if isinstance(value, list):
        return {str(item).strip().lower() for item in value if str(item).strip()}

    return {
        part.strip().lower()
        for part in str(value).split(",")
        if part.strip()
    }


def slot_matches(field: str, expected: Any, actual: Any) -> bool:
    if field in {"departure", "destination"}:
        return normalize_city(expected) == normalize_city(actual)

    if field == "preferences":
        return _prefs_set(expected) == _prefs_set(actual)

    if expected is None and actual in (None, "", []):
        return True

    if isinstance(expected, float) and actual is not None:
        try:
            return abs(float(actual) - expected) < 0.01
        except (TypeError, ValueError):
            return False

    if isinstance(expected, str) and isinstance(actual, str):
        return expected.lower().strip() == actual.lower().strip()

    return expected == actual


def extraction_accuracy(cases: list[dict[str, Any]]) -> dict[str, Any]:
    if not cases:
        return {
            "slot_accuracy": 0.0,
            "full_match_rate": 0.0,
            "exact_match_rate": 0.0,
            "per_field": {},
            "hallucination_rate": 0.0,
        }

    slot_hits = 0
    slot_total = 0
    full_hits = 0
    per_field = {
        field: {"tp": 0, "fp": 0, "fn": 0, "correct": 0, "total": 0}
        for field in SLOT_FIELDS
    }
    hallucinated_cases = 0

    for case in cases:
        expected = case["expected"]
        actual = case["actual"]
        matched = True
        case_hallucinated = False

        for field in SLOT_FIELDS:
            slot_total += 1
            exp = expected.get(field)
            act = actual.get(field)
            ok = slot_matches(field, exp, act)
            slot_hits += int(ok)
            matched = matched and ok
            stats = per_field[field]
            stats["total"] += 1
            stats["correct"] += int(ok)
            exp_empty = exp in (None, "", [])
            act_empty = act in (None, "", [])

            if not exp_empty and not act_empty and ok:
                stats["tp"] += 1
            elif exp_empty and not act_empty:
                stats["fp"] += 1
                case_hallucinated = True
            elif not exp_empty and act_empty:
                stats["fn"] += 1
            elif not exp_empty and not act_empty and not ok:
                stats["fp"] += 1
                stats["fn"] += 1

        full_hits += int(matched)
        hallucinated_cases += int(case_hallucinated)

    field_report: dict[str, dict[str, float]] = {}

    for field, stats in per_field.items():
        tp = stats["tp"]
        fp = stats["fp"]
        fn = stats["fn"]
        precision = tp / (tp + fp) if (tp + fp) else 1.0
        recall = tp / (tp + fn) if (tp + fn) else 1.0
        f1 = (
            2 * precision * recall / (precision + recall)
            if (precision + recall)
            else 0.0
        )
        field_report[field] = {
            "accuracy": stats["correct"] / stats["total"] if stats["total"] else 0.0,
            "precision": precision,
            "recall": recall,
            "f1": f1,
        }

    exact = full_hits / len(cases)
    return {
        "slot_accuracy": slot_hits / slot_total,
        "full_match_rate": exact,
        "exact_match_rate": exact,
        "per_field": field_report,
        "hallucination_rate": hallucinated_cases / len(cases),
    }


def recommendation_accuracy(cases: list[dict[str, Any]]) -> dict[str, float]:
    scored = [case for case in cases if case.get("expected_top_train")]

    if not scored:
        return {"top1_accuracy": 0.0, "scored_cases": 0}

    hits = sum(
        1
        for case in scored
        if case.get("actual_top_train") == case.get("expected_top_train")
    )
    return {
        "top1_accuracy": hits / len(scored),
        "scored_cases": len(scored),
    }


def channel_split(cases: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    result: dict[str, dict[str, Any]] = {}

    for channel in ("text", "voice"):
        subset = [case for case in cases if case.get("channel") == channel]
        metrics = extraction_accuracy(subset)
        metrics.update(recommendation_accuracy(subset))
        result[channel] = metrics

    return result


def difficulty_split(cases: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = {}

    for case in cases:
        key = str(case.get("difficulty") or "unspecified")
        buckets.setdefault(key, []).append(case)

    return {key: extraction_accuracy(items) for key, items in sorted(buckets.items())}
