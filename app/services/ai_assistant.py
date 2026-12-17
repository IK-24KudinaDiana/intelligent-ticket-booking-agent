from __future__ import annotations
from dataclasses import dataclass, field
from app.booking_state import STAGE_COLLECT
from app.database import get_latest_order, get_order_with_train, get_trip_request
from app.date_format import format_ua_date
from app.services.llm_client import get_llm_client

MAX_HISTORY_MESSAGES = 12


@dataclass
class AiSession:
    return_stage: str = STAGE_COLLECT
    history: list[dict[str, str]] = field(default_factory=list)
_sessions: dict[int, AiSession] = {}


def start_ai_session(user_id: int, return_stage: str | None = None) -> AiSession:
    session = AiSession(return_stage=return_stage or STAGE_COLLECT, history=[])
    _sessions[user_id] = session
    return session


def get_ai_session(user_id: int) -> AiSession | None:
    return _sessions.get(user_id)


def end_ai_session(user_id: int) -> str:
    session = _sessions.pop(user_id, None)

    if session is None:
        return STAGE_COLLECT

    return session.return_stage or STAGE_COLLECT


def build_user_context(user_id: int) -> str:
    parts: list[str] = []
    saved = get_trip_request(user_id)

    if saved:
        departure, destination, departure_date, passengers = saved[:4]
        route = f"{departure or '…'} → {destination or '…'}"
        date_text = format_ua_date(departure_date) if departure_date else "дата не вказана"
        parts.append(
            f"Чернетка пошуку: {route}, {date_text}, пасажирів: {passengers or '—'}."
        )

    order = get_latest_order(user_id)

    if order:
        order_id = order[0]
        details = get_order_with_train(user_id, order_id)

        if details:
            train = details.train_number or "рейс не обрано"
            parts.append(
                f"Останнє замовлення №{details.id}: "
                f"{details.departure} → {details.destination}, "
                f"{format_ua_date(details.departure_date)}, "
                f"статус {details.status}, потяг {train}."
            )

    return "\n".join(parts)


def ask_assistant(user_id: int, question: str) -> str:
    session = _sessions.get(user_id)

    if session is None:
        session = start_ai_session(user_id)

    context = build_user_context(user_id)
    answer = get_llm_client().consult(
        question,
        history=list(session.history),
        context=context or None,
    )
    session.history.append({"role": "user", "content": question.strip()})
    session.history.append({"role": "assistant", "content": answer})

    if len(session.history) > MAX_HISTORY_MESSAGES:
        session.history = session.history[-MAX_HISTORY_MESSAGES:]

    return answer


def clear_ai_sessions() -> None:
    _sessions.clear()
