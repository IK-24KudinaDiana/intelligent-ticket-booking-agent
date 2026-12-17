import os
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal
from app.budget_parser import extract_budget
from app.date_parser import extract_date
from app.passenger_parser import extract_passengers
from app.preference_parser import extract_preferences
from app.services.llm_client import get_llm_client
from app.time_parser import choose_time_preference, extract_time_mentions
from app.trip_parser import extract_route

ExtractorMode = Literal["rules", "llm", "hybrid"]
VALID_EXTRACTOR_MODES = ("rules", "llm", "hybrid")


@dataclass
class SplitRequest:
    departure: str | None = None
    destination: str | None = None
    departure_date: date | None = None
    passengers: int | None = None
    preferred_time: str | None = None
    time_mentioned: bool = False
    budget: float | None = None
    budget_mentioned: bool = False
    preferences: list[str] = field(default_factory=list)
    preferences_mentioned: bool = False
    parts: list[str] = field(default_factory=list)
    route_confident: bool = False
    extractor_mode: str = "hybrid"
    used_llm: bool = False
_SPLIT_CACHE: dict[tuple[str, str, tuple[str, ...]], SplitRequest] = {}


def resolve_extractor_mode(mode: str | None = None) -> ExtractorMode:
    raw = (mode or os.getenv("SLOT_EXTRACTOR_MODE") or "hybrid").strip().lower()

    if raw in {"rule", "rules", "baseline"}:
        return "rules"

    if raw in {"llm", "ollama", "model"}:
        return "llm"

    return "hybrid"


def will_use_llm_slots(text: str, mode: str | None = None) -> bool:
    resolved = resolve_extractor_mode(mode)

    if resolved == "rules":
        return False

    client = get_llm_client()

    if not client.slots_enabled():
        return False

    if resolved == "llm" or _force_ollama_slots():
        return True

    rules = _from_rules(text)

    if rules.departure and rules.destination and rules.route_confident:
        return False

    return True


def split_request(
    text: str,
    history: list[str] | None = None,
    mode: str | None = None,
) -> SplitRequest:
    resolved = resolve_extractor_mode(mode)
    history_key = tuple(
        (item or "").strip() for item in (history or []) if (item or "").strip()
    )
    cache_key = ((text or "").strip(), resolved, history_key)
    cached = _SPLIT_CACHE.get(cache_key)

    if cached is not None:
        return cached

    rules = _from_rules(text)
    rules.extractor_mode = resolved
    rules.used_llm = False

    if resolved == "rules":
        _remember_split(cache_key, rules)
        return rules

    if resolved == "llm":
        llm_slots = get_llm_client().extract_slots(text, history)

        if not llm_slots:
            _remember_split(cache_key, rules)
            return rules

        result = _from_llm(llm_slots)
        result.extractor_mode = resolved
        result.used_llm = True
        _remember_split(cache_key, result)
        return result

    if (
        rules.departure
        and rules.destination
        and rules.route_confident
        and not _force_ollama_slots()
    ):
        _remember_split(cache_key, rules)
        return rules

    llm_slots = get_llm_client().extract_slots(text, history)

    if not llm_slots:
        _remember_split(cache_key, rules)
        return rules

    merged = _merge_slots(_from_llm(llm_slots), rules)
    merged.extractor_mode = resolved
    merged.used_llm = True
    _remember_split(cache_key, merged)
    return merged


def clear_split_cache() -> None:
    _SPLIT_CACHE.clear()


def _remember_split(
    key: tuple[str, str, tuple[str, ...]],
    value: SplitRequest,
) -> None:
    if len(_SPLIT_CACHE) >= 64:
        _SPLIT_CACHE.clear()

    _SPLIT_CACHE[key] = value


def _force_ollama_slots() -> bool:
    flag = (os.getenv("OLLAMA_SLOTS_ALWAYS") or "0").strip().lower()
    return flag in {"1", "true", "yes", "on"}


def describe_new_parts(slots: SplitRequest) -> str:
    if not slots.parts:
        return "У цьому повідомленні нових умов пошуку не знайдено."

    return "Нові вимоги:\n" + "\n".join(f"• {part}" for part in slots.parts)


def _from_rules(text: str) -> SplitRequest:
    route = extract_route(text)
    time_mentions = extract_time_mentions(text)
    budget, budget_mentioned = extract_budget(text)
    preferences, preferences_mentioned = extract_preferences(text)
    departure_date = extract_date(text)
    passengers = extract_passengers(text, default=None)
    preferred_time = choose_time_preference(time_mentions)
    parts: list[str] = []

    if route["departure"] or route["destination"]:
        parts.append(
            "маршрут: "
            + (route["departure"] or "…")
            + " → "
            + (route["destination"] or "…")
        )

    if departure_date:
        parts.append("дата: " + departure_date.strftime("%d.%m.%Y"))

    if time_mentions:
        parts.append("час: " + ", ".join(dict.fromkeys(time_mentions)))

    if budget_mentioned:
        parts.append("бюджет: " + (f"до {budget:.0f} грн" if budget else "не обмежено"))

    if preferences_mentioned:
        parts.append(
            "побажання: " + (", ".join(preferences) if preferences else "без побажань")
        )

    if passengers is not None:
        parts.append(f"пасажири: {passengers}")

    return SplitRequest(
        departure=route["departure"],
        destination=route["destination"],
        departure_date=departure_date,
        passengers=passengers,
        preferred_time=preferred_time,
        time_mentioned=bool(time_mentions),
        budget=budget,
        budget_mentioned=budget_mentioned,
        preferences=preferences,
        preferences_mentioned=preferences_mentioned,
        parts=parts,
        route_confident=bool(route.get("confident")),
        extractor_mode="rules",
        used_llm=False,
    )


def _from_llm(slots: dict[str, Any]) -> SplitRequest:
    preferences = slots.get("preferences") or []

    if isinstance(preferences, str):
        preferences = [item.strip() for item in preferences.split(",") if item.strip()]

    departure_date = slots.get("departure_date")

    if isinstance(departure_date, str):
        departure_date = extract_date(departure_date)

    return SplitRequest(
        departure=slots.get("departure"),
        destination=slots.get("destination"),
        departure_date=departure_date,
        passengers=slots.get("passengers"),
        preferred_time=slots.get("preferred_time"),
        time_mentioned=bool(slots.get("preferred_time")),
        budget=slots.get("budget"),
        budget_mentioned=slots.get("budget") is not None,
        preferences=list(preferences),
        preferences_mentioned=bool(preferences),
        parts=["вимоги отримано від мовного модуля"],
        route_confident=bool(slots.get("departure") and slots.get("destination")),
        extractor_mode="llm",
        used_llm=True,
    )


def _merge_slots(primary: SplitRequest, fallback: SplitRequest) -> SplitRequest:
    preferences = fallback.preferences or primary.preferences
    preferred_time = fallback.preferred_time or primary.preferred_time

    if fallback.budget_mentioned:
        budget = fallback.budget
        budget_mentioned = True
    elif primary.budget_mentioned:
        budget = primary.budget
        budget_mentioned = True
    else:
        budget = None
        budget_mentioned = False

    parts = fallback.parts or primary.parts

    if primary.parts and fallback.parts and primary.parts != fallback.parts:
        parts = fallback.parts + [p for p in primary.parts if p not in fallback.parts]

    return SplitRequest(
        departure=fallback.departure or primary.departure,
        destination=fallback.destination or primary.destination,
        departure_date=fallback.departure_date or primary.departure_date,
        passengers=(
            fallback.passengers
            if fallback.passengers is not None
            else primary.passengers
        ),
        preferred_time=preferred_time,
        time_mentioned=bool(preferred_time) or fallback.time_mentioned or primary.time_mentioned,
        budget=budget,
        budget_mentioned=budget_mentioned,
        preferences=list(preferences),
        preferences_mentioned=(
            bool(preferences)
            or fallback.preferences_mentioned
            or primary.preferences_mentioned
        ),
        parts=parts,
        route_confident=fallback.route_confident or primary.route_confident,
        extractor_mode="hybrid",
        used_llm=True,
    )
