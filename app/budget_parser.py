import re

def extract_budget(text: str) -> tuple[float | None, bool]:
    normalized = text.lower().replace("’", "'")

    if "без бюджету" in normalized or "бюджет не важливий" in normalized:
        return None, True

    patterns = (
        r"не дорожче(?:\s+ніж)?\s+(\d+(?:[.,]\d+)?)",
        r"бюджет(?:у)?(?:\s+до)?\s+(\d+(?:[.,]\d+)?)",
        r"до\s+(\d+(?:[.,]\d+)?)\s*(?:грн|гривень|гривні|₴)",
    )

    for pattern in patterns:
        match = re.search(pattern, normalized)

        if match:
            return float(match.group(1).replace(",", ".")), True

    return None, False
