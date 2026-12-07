"""Journey-step rules at their thresholds (PRD 7.3, 12)."""
from datetime import date

from app.core import steps as S
from app.core.constants import FAILING, INSUFFICIENT, NOT_REACHED, OK, WEAK

PEER = {"level": 1, "n": 30, "srp_per_day": 60.0, "ctr": 0.2, "lead_rate": 0.02, "td_rate": 0.45,
        "srp_total": 50000, "ttl": 8, "repair_days": 4, "photo_days": 2}


def test_ratio_status_thresholds():
    assert S.ratio_status(0.59, 0.01) == FAILING
    assert S.ratio_status(0.60, 0.01) == WEAK          # 0.60 is not below 0.60
    assert S.ratio_status(0.59, 0.20) == WEAK          # a big gap without statistical support is only weak
    assert S.ratio_status(0.7999, 0.01) == WEAK
    assert S.ratio_status(0.80, 0.01) == OK


def test_step_live_rules():
    acquired = date(2026, 11, 1)
    tl = {"acquired_on": acquired, "listed_on": date(2026, 11, 13)}      # 12 days = 1.5 x 8: not slower
    assert S.step_live(tl, PEER, date(2026, 12, 4))["status"] == OK
    tl = {"acquired_on": acquired, "listed_on": date(2026, 11, 14)}      # 13 days > 12
    s = S.step_live(tl, PEER, date(2026, 12, 4))
    assert s["status"] == WEAK and s["value"] == 13 and s["peer"] == 8
    tl = {"acquired_on": acquired, "listed_on": None}
    assert S.step_live(tl, PEER, date(2026, 11, 13))["status"] == OK    # 12 days old, not live yet
    assert S.step_live(tl, PEER, date(2026, 11, 14))["status"] == FAILING
    assert S.step_live(tl, None, date(2026, 11, 14))["status"] == INSUFFICIENT


def test_minimum_data_boundaries():
    f = {"srp": 2000, "vdp": 79, "leads": 4, "test_drives": 0}
    assert S.step_seen(f, 6, PEER)["status"] == INSUFFICIENT
    assert S.step_seen(f, 7, PEER)["status"] != INSUFFICIENT
    assert S.step_clicked({"srp": 199, "vdp": 10}, PEER)["status"] == INSUFFICIENT
    assert S.step_clicked({"srp": 200, "vdp": 40}, PEER)["status"] == OK
    assert S.step_reached_out(f, PEER)["status"] == INSUFFICIENT
    assert S.step_reached_out({**f, "vdp": 80}, PEER)["status"] != INSUFFICIENT
    assert S.step_closed(f, PEER)["status"] == INSUFFICIENT
    assert S.step_closed({**f, "leads": 5}, PEER)["status"] != INSUFFICIENT


def test_thin_peer_srp_is_insufficient():
    assert S.step_seen({"srp": 500, "vdp": 0, "leads": 0, "test_drives": 0}, 10,
                       {**PEER, "srp_total": 199})["status"] == INSUFFICIENT


def test_deck_step4_binomial_p_value():
    """#4521: 2 leads from 410 listing views vs a peer lead rate giving 7 leads -> p = 0.022."""
    s = S.step_reached_out({"srp": 1850, "vdp": 410, "leads": 2, "test_drives": 0},
                           {**PEER, "lead_rate": 0.0179})
    assert s["status"] == FAILING and s["peer"] == 7 and s["p_value"] == 0.022


def test_not_live_blocks_later_steps():
    tl = {"acquired_on": date(2026, 11, 1), "listed_on": None, "recon_end": None}
    out = S.journey(tl, None, 0, PEER, date(2026, 11, 20))
    assert [s["status"] for s in out] == [FAILING, NOT_REACHED, NOT_REACHED, NOT_REACHED, NOT_REACHED]


def test_failing_step_marks_later_insufficient_steps_not_reached():
    tl = {"acquired_on": date(2026, 10, 1), "listed_on": date(2026, 10, 5)}
    funnel = {"srp": 300, "vdp": 20, "leads": 0, "test_drives": 0}   # step 3 fails; steps 4-5 lack data
    out = S.journey(tl, funnel, 10, {**PEER, "srp_per_day": 30.0}, date(2026, 10, 15))
    assert out[2]["status"] == FAILING
    assert out[3]["status"] == NOT_REACHED and out[4]["status"] == NOT_REACHED
