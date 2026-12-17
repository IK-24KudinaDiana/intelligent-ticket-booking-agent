from __future__ import annotations
import argparse
import json
import os
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except ImportError:
    pass

from app.cities import display_city
from app.date_parser import extract_date
from app.services.contradictions import collect_contradictions
from app.services.mock_train_provider import MockTrainProvider
from app.services.ranking import rank_trains
from app.services.request_splitter import clear_split_cache, split_request
from app.services.speech_to_text import transcribe_ukrainian
from app.trip_request import TripRequest
from experiments.metrics import channel_split, difficulty_split, extraction_accuracy, recommendation_accuracy
DATA_PATH = Path(__file__).parent / "data" / "slot_corpus.json"
LEGACY_SCENARIOS = Path(__file__).parent / "data" / "scenarios.json"
VOICE_DIR = Path(__file__).parent / "data" / "voice"
RESULTS_DIR = Path(__file__).parent / "results"


def _normalize_expected(expected: dict) -> dict:
    value = dict(expected)
    raw_date = value.get("departure_date")

    if raw_date == "RELATIVE_TOMORROW":
        value["departure_date"] = (date.today() + timedelta(days=1)).isoformat()
    elif raw_date == "RELATIVE_TODAY":
        value["departure_date"] = date.today().isoformat()
    elif raw_date == "RELATIVE_DAY_AFTER_TOMORROW":
        value["departure_date"] = (date.today() + timedelta(days=2)).isoformat()
    elif raw_date == "RELATIVE_NEXT_SUNDAY":
        today = date.today()
        days = (6 - today.weekday()) % 7
        value["departure_date"] = (today + timedelta(days=days or 7)).isoformat()
    elif isinstance(raw_date, str) and raw_date and not raw_date.startswith("RELATIVE_"):
        parsed = extract_date(raw_date)

        if parsed:
            value["departure_date"] = parsed.isoformat()

    for key in ("departure", "destination"):
        if value.get(key):
            value[key] = display_city(value[key]) or value[key]

    return value


def _slots_to_dict(slots) -> dict:
    return {
        "departure": display_city(slots.departure) or slots.departure,
        "destination": display_city(slots.destination) or slots.destination,
        "departure_date": (
            slots.departure_date.isoformat() if slots.departure_date else None
        ),
        "passengers": slots.passengers,
        "preferred_time": slots.preferred_time if slots.time_mentioned else None,
        "budget": slots.budget if slots.budget_mentioned else None,
        "preferences": (
            ", ".join(slots.preferences) if slots.preferences_mentioned else None
        ),
    }


def _load_corpus(limit: int | None = None) -> list[dict]:
    if DATA_PATH.exists():
        cases = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    else:
        cases = json.loads(LEGACY_SCENARIOS.read_text(encoding="utf-8"))

    if limit is not None and limit > 0:
        return cases[:limit]

    return cases


def _resolve_utterance(case: dict, *, use_real_voice: bool) -> tuple[str, str | None]:
    utterance = case["utterance"]

    if case.get("channel") != "voice":
        return utterance, None

    audio_rel = case.get("audio_file")
    audio_path = Path(__file__).parent / "data" / audio_rel if audio_rel else None

    if use_real_voice and audio_path and audio_path.exists():
        audio_bytes = audio_path.read_bytes()
        result = transcribe_ukrainian(audio_bytes, mime="audio/ogg")

        if result.text:
            return result.text, str(audio_path)

        return utterance, str(audio_path)

    return utterance, None


def _build_rank_request(base: TripRequest, prefs: dict) -> TripRequest:
    return TripRequest(
        departure=base.departure,
        destination=base.destination,
        departure_date=base.departure_date,
        passengers=base.passengers or 1,
        preferred_time=prefs.get("preferred_time"),
        budget=prefs.get("budget"),
        preferences=prefs.get("preferences"),
    )


def run_mode(
    mode: str,
    corpus: list[dict],
    *,
    use_real_voice: bool = False,
    with_recommendations: bool = False,
) -> dict:
    clear_split_cache()

    if mode in {"llm", "hybrid"}:
        os.environ.setdefault("OLLAMA_SLOTS", "1")

    provider = MockTrainProvider() if with_recommendations else None
    cases: list[dict] = []
    total_latency = 0.0

    for scenario in corpus:
        utterance, audio_path = _resolve_utterance(
            scenario,
            use_real_voice=use_real_voice,
        )
        started = time.perf_counter()
        slots = split_request(utterance, mode=mode)
        latency = time.perf_counter() - started
        total_latency += latency
        expected = _normalize_expected(scenario["expected"])
        actual = _slots_to_dict(slots)
        request = TripRequest(
            departure=slots.departure,
            destination=slots.destination,
            departure_date=slots.departure_date,
            passengers=slots.passengers,
            preferred_time=slots.preferred_time if slots.time_mentioned else None,
            budget=slots.budget if slots.budget_mentioned else None,
            preferences=(
                ", ".join(slots.preferences) if slots.preferences_mentioned else None
            ),
        )
        contradictions = collect_contradictions(request, utterance)
        top_train = None

        if (
            with_recommendations
            and provider is not None
            and scenario.get("expected_top_train")
            and request.departure
            and request.destination
            and request.departure_date
        ):
            trains = [
                train
                for train in provider.search_trains(
                    request.departure,
                    request.destination,
                    request.departure_date,
                )
                if train.available_seats >= (request.passengers or 1)
            ]
            ranked = rank_trains(
                trains,
                _build_rank_request(
                    request,
                    scenario.get("recommendation_prefs") or {},
                ),
            )

            if ranked:
                top_train = ranked[0].train.train_number

        cases.append(
            {
                "id": scenario["id"],
                "channel": scenario.get("channel", "text"),
                "difficulty": scenario.get("difficulty"),
                "utterance": scenario["utterance"],
                "recognized_text": utterance,
                "audio_path": audio_path,
                "expected": expected,
                "actual": actual,
                "used_llm": bool(slots.used_llm),
                "latency_sec": round(latency, 4),
                "expected_top_train": scenario.get("expected_top_train"),
                "actual_top_train": top_train,
                "contradictions": contradictions,
                "expect_contradiction": bool(scenario.get("expect_contradiction")),
            }
        )

    report = {
        "mode": mode,
        "case_count": len(cases),
        "avg_latency_sec": round(total_latency / len(cases), 4) if cases else 0.0,
        "llm_call_share": (
            sum(1 for case in cases if case["used_llm"]) / len(cases) if cases else 0.0
        ),
        "overall": {
            **extraction_accuracy(cases),
            **recommendation_accuracy(cases),
        },
        "by_channel": channel_split(cases),
        "by_difficulty": difficulty_split(cases),
        "cases": cases,
    }
    return report


def _normalize_wer_tokens(text: str) -> list[str]:
    import re
    cleaned = (text or "").lower().replace("—", "-").replace("–", "-")
    cleaned = re.sub(r"[^\w\sа-яіїєґ'/-]", " ", cleaned, flags=re.IGNORECASE)
    skip = {"рік", "року", "р"}
    return [token for token in cleaned.split() if token and token not in skip]


def _wer(reference: str, hypothesis: str) -> float:
    ref = _normalize_wer_tokens(reference)
    hyp = _normalize_wer_tokens(hypothesis)

    if not ref:
        return 0.0 if not hyp else 1.0

    dp = [[0] * (len(hyp) + 1) for _ in range(len(ref) + 1)]

    for i in range(len(ref) + 1):
        dp[i][0] = i

    for j in range(len(hyp) + 1):
        dp[0][j] = j

    for i in range(1, len(ref) + 1):
        for j in range(1, len(hyp) + 1):
            cost = 0 if ref[i - 1] == hyp[j - 1] else 1
            dp[i][j] = min(
                dp[i - 1][j] + 1,
                dp[i][j - 1] + 1,
                dp[i - 1][j - 1] + cost,
            )

    return dp[-1][-1] / len(ref)


def _transcribe_with_retries(
    audio_path: Path,
    *,
    attempts: int = 3,
    pause_sec: float = 10.0,
):
    last = None

    for attempt in range(attempts):
        last = transcribe_ukrainian(audio_path.read_bytes(), mime="audio/ogg")
        text = (last.text or "").strip()

        if text:
            return last

        if attempt + 1 < attempts:
            print(f"    empty, sleep {pause_sec:.0f}s then retry…")
            time.sleep(pause_sec)

    return last


def run_voice_wer(corpus: list[dict]) -> dict:
    voice_cases = [c for c in corpus if c.get("channel") == "voice"]
    checkpoint_path = RESULTS_DIR / "voice_wer_checkpoint.json"
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    done_by_id: dict[str, dict] = {}

    if checkpoint_path.exists():
        try:
            prev = json.loads(checkpoint_path.read_text(encoding="utf-8"))

            for row in prev.get("cases") or []:
                if row.get("status") == "ok" and row.get("id"):
                    done_by_id[str(row["id"])] = row

            print(f"  checkpoint: {len(done_by_id)} уже готових кейсів")
        except (json.JSONDecodeError, OSError):
            pass

    rows: list[dict] = []

    for index, case in enumerate(voice_cases):
        case_id = str(case["id"])

        if case_id in done_by_id:
            rows.append(done_by_id[case_id])
            print(
                f"  [{index + 1}/{len(voice_cases)}] "
                f"{case.get('voice_id') or case_id}… skip (checkpoint)"
            )
            continue

        audio_rel = case.get("audio_file")
        audio_path = Path(__file__).parent / "data" / audio_rel if audio_rel else None

        if not audio_path or not audio_path.exists():
            row = {
                "id": case["id"],
                "voice_id": case.get("voice_id"),
                "status": "missing_audio",
                "reference": case["utterance"],
                "hypothesis": None,
                "wer": None,
            }
            rows.append(row)
            continue

        if rows or done_by_id:
            time.sleep(9.5)

        print(f"  [{index + 1}/{len(voice_cases)}] {case.get('voice_id') or case_id}…")
        result = _transcribe_with_retries(audio_path)
        hyp = ((result.text if result else None) or "").strip()
        row = {
            "id": case["id"],
            "voice_id": case.get("voice_id"),
            "status": "ok" if hyp else "empty_transcript",
            "reference": case["utterance"],
            "hypothesis": hyp or None,
            "wer": _wer(case["utterance"], hyp) if hyp else 1.0,
        }
        rows.append(row)

        if row["status"] == "ok":
            done_by_id[case_id] = row
            checkpoint_path.write_text(
                json.dumps(
                    {"cases": list(done_by_id.values())},
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

    scored = [row for row in rows if row["wer"] is not None and row["status"] == "ok"]
    avg_wer = (
        sum(row["wer"] for row in scored) / len(scored) if scored else None
    )
    return {
        "recorded_ok": len(scored),
        "missing_or_failed": len(rows) - len(scored),
        "avg_wer": avg_wer,
        "cases": rows,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Експеримент слот-екстракції")
    parser.add_argument(
        "--modes",
        default="rules,hybrid",
        help="Список режимів через кому: rules,llm,hybrid",
    )
    parser.add_argument("--limit", type=int, default=None, help="Обрізати корпус")
    parser.add_argument(
        "--voice-wer",
        action="store_true",
        help="Окремо порахувати WER по experiments/data/voice/*.ogg",
    )
    parser.add_argument(
        "--with-recommendations",
        action="store_true",
        help="Також міряти top-1 рекомендацій (потрібні expected_top_train)",
    )
    parser.add_argument(
        "--real-voice",
        action="store_true",
        help="Для channel=voice спочатку ганяти Whisper по .ogg",
    )
    args = parser.parse_args(argv)

    if not DATA_PATH.exists():
        from experiments.generate_corpus import main as generate_main
        generate_main()

    corpus = _load_corpus(args.limit)
    modes = [item.strip() for item in args.modes.split(",") if item.strip()]
    comparison: dict = {
        "corpus_size": len(corpus),
        "modes": {},
    }

    for mode in modes:
        print(f"▶ Режим: {mode} ({len(corpus)} кейсів)…")
        report = run_mode(
            mode,
            corpus,
            use_real_voice=args.real_voice,
            with_recommendations=args.with_recommendations,
        )
        comparison["modes"][mode] = {
            "avg_latency_sec": report["avg_latency_sec"],
            "llm_call_share": report["llm_call_share"],
            "overall": report["overall"],
            "by_difficulty": report["by_difficulty"],
            "by_channel": {
                key: {
                    "slot_accuracy": val.get("slot_accuracy"),
                    "exact_match_rate": val.get("exact_match_rate"),
                    "hallucination_rate": val.get("hallucination_rate"),
                }
                for key, val in report["by_channel"].items()
            },
        }
        mode_path = RESULTS_DIR / f"results_{mode}.json"
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        mode_path.write_text(
            json.dumps(report, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        overall = report["overall"]
        print(
            f"  slots={overall['slot_accuracy']:.2%} | "
            f"EM={overall['exact_match_rate']:.2%} | "
            f"halluc={overall['hallucination_rate']:.2%} | "
            f"latency={report['avg_latency_sec']:.3f}s | "
            f"llm_share={report['llm_call_share']:.2%}"
        )

    if args.voice_wer:
        print("▶ Whisper WER…")
        comparison["voice_wer"] = run_voice_wer(corpus)
        avg = comparison["voice_wer"]["avg_wer"]
        print(
            f"  recorded_ok={comparison['voice_wer']['recorded_ok']} | "
            f"avg_wer={avg if avg is not None else 'n/a'}"
        )

    out_path = RESULTS_DIR / "comparison_latest.json"
    out_path.write_text(
        json.dumps(comparison, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (RESULTS_DIR / "latest_results.json").write_text(
        json.dumps(comparison, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"Звіт: {out_path}")


if __name__ == "__main__":
    main()
