from app.services.llm_client import get_llm_client
from app.services.ranking import RankedTrain
from app.trip_request import TripRequest


def explain_recommendation(
    ranked: list[RankedTrain],
    request: TripRequest | None = None,
) -> str:
    if not ranked:
        return "Немає рейсів, з яких можна скласти рекомендацію."

    best = ranked[0]
    facts = {
        "train_number": best.train.train_number,
        "price": best.train.price,
        "departure_time": best.train.departure_time,
        "reasons": best.reasons,
        "budget": request.budget if request else None,
        "preferred_time": request.preferred_time if request else None,
        "preferences": request.preferences if request else None,
    }
    generated = get_llm_client().explain_choice(facts)

    if generated:
        return generated

    reason_text = "; ".join(best.reasons)
    return (
        f"Рекомендую потяг {best.train.train_number}: {reason_text}. "
        f"Далі в списку — ще {max(len(ranked) - 1, 0)} варіант(ів), "
        "упорядкованих за відповідністю вашим умовам."
    )
