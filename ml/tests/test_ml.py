"""Offline pipeline checks (PRD 12): the simulated descriptions say exactly what the car has,
the simulator is deterministic, and model names are tidied consistently."""
from __future__ import annotations

from datetime import date

import numpy as np
import pytest

import common as C
import describe
from app.core import simkernel as K
from app.core.features import canonical_features, features_in_text

CAR = {"year": 2021, "make": "Honda", "model": "CR-V", "trim": "EX", "mileage": 31200, "colour": "Gray"}


def test_every_phrase_names_its_feature_and_nothing_else():
    assert set(describe.FEATURE_PHRASES) <= set(canonical_features())
    for feature, phrases in describe.FEATURE_PHRASES.items():
        for phrase in phrases:
            assert features_in_text(f"It comes with {phrase}.") == {feature}, phrase


def test_filler_and_intros_make_no_feature_claims():
    for line in describe.FILLER:
        assert features_in_text(line) == set(), line
    for intro in describe.INTROS:
        text = intro.format(year=2021, make="Honda", model="CR-V", trim=" EX", miles="31,200", colour=" in gray")
        assert features_in_text(text) == set(), text


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_descriptions_mention_listed_features_and_omit_the_rest(seed):
    features = ["AWD", "Sunroof", "Apple CarPlay", "Backup camera", "Heated seats"]
    full = describe.write_description(CAR, features, 300, set(), np.random.default_rng(seed))
    assert features_in_text(full) == set(features)
    thin = describe.write_description(CAR, features, 32, set(features), np.random.default_rng(seed))
    assert features_in_text(thin) == set()
    some = describe.write_description(CAR, features, 300, {"AWD", "Sunroof"}, np.random.default_rng(seed))
    assert features_in_text(some) == {"Apple CarPlay", "Backup camera", "Heated seats"}


def _sim(seed):
    params = K.load_params()
    vehicle = {"year": 2020, "make": "Toyota", "body": "SUV", "price": 25000, "mileage": 40000,
               "demand_index": 1.0, "supply_rel": 1.0}
    return K.simulate_car(vehicle, {"few_photos"}, date(2026, 10, 1), date(2026, 12, 4), params, seed)


def test_simulator_is_deterministic():
    a, b, c = _sim(42), _sim(42), _sim(43)
    assert a["timeline"] == b["timeline"]
    for k in a["daily"]:
        assert np.array_equal(a["daily"][k], b["daily"][k])
    assert a["timeline"] != c["timeline"] or any(not np.array_equal(a["daily"][k], c["daily"][k]) for k in a["daily"])


def test_fault_multipliers_follow_the_prd():
    params = K.load_params()
    m = K.fault_multipliers({"few_photos", "thin_description"}, params)
    assert m["lead"] == pytest.approx(0.45 * 0.7)
    assert m["srp"] == 1.0
    assert K.fault_multipliers(set(), params) == {s: 1.0 for s in K.STAGES}


@pytest.mark.parametrize("raw,tidy", [
    ("TUCSON", "Tucson"), ("CR-V", "CR-V"), ("CX-5", "CX-5"), ("F-PACE", "F-PACE"), ("IONIQ 5", "Ioniq 5"),
    ("Grand Cherokee L", "Grand Cherokee L"), ("X3", "X3"), ("", ""), (None, ""),
])
def test_tidy_model(raw, tidy):
    assert C.tidy_model(raw) == tidy
