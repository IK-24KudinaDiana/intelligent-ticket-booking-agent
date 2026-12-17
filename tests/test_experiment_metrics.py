from experiments.metrics import extraction_accuracy, slot_matches


def test_slot_matches_normalizes_city_case():
    assert slot_matches("departure", "Київ", "київ")
    assert slot_matches("departure", "Києва", "Київ")
    assert not slot_matches("departure", "Київ", "Львів")


def test_slot_matches_preferences_as_set():
    assert slot_matches("preferences", "купе, плацкарт", "плацкарт, купе")
    assert not slot_matches("preferences", "купе", "плацкарт")


def test_extraction_accuracy_counts_hallucination():
    cases = [
        {
            "expected": {
                "departure": "Київ",
                "destination": "Львів",
                "departure_date": None,
                "passengers": None,
                "preferred_time": None,
                "budget": None,
                "preferences": None,
            },
            "actual": {
                "departure": "Київ",
                "destination": "Львів",
                "departure_date": "2026-12-15",
                "passengers": None,
                "preferred_time": None,
                "budget": None,
                "preferences": None,
            },
        }
    ]
    metrics = extraction_accuracy(cases)
    assert metrics["hallucination_rate"] == 1.0
    assert metrics["exact_match_rate"] == 0.0
