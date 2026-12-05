import numpy as np
import pandas as pd
import pytest

from f1strategy.data import estimate_pit_loss, normalize_fastf1_laps, pit_stops, representative_laps
from f1strategy.degradation import CompoundModel, fit_degradation
from f1strategy.report import build_report
from f1strategy.simulate import best_plans, enumerate_plans
from f1strategy.synthetic import IN_LAP_LOSS, OUT_LAP_LOSS, TRUE_DEG, TRUE_OFFSET, make_race
from f1strategy.undercut import evaluate_undercuts


@pytest.fixture(scope="module")
def race():
    return make_race(seed=11)


def test_representative_laps_drop_pit_and_lap_one(race):
    laps, _ = race
    clean = representative_laps(laps)
    assert not clean["IsPitInLap"].any()
    assert not clean["IsPitOutLap"].any()
    assert (clean["LapNumber"] > 1).all()
    assert (clean["TrackStatus"] == "1").all()


def test_safety_car_laps_excluded():
    laps, _ = make_race(seed=3, safety_car_lap=30)
    clean = representative_laps(laps)
    assert not clean["LapNumber"].between(30, 33).any()


def test_degradation_recovers_true_rates(race):
    laps, meta = race
    models = fit_degradation(representative_laps(laps), meta["total_laps"])
    for comp, true in TRUE_DEG.items():
        assert models[comp].deg_s_per_lap == pytest.approx(true, abs=0.012), comp


def test_compound_offsets_recovered(race):
    laps, meta = race
    models = fit_degradation(representative_laps(laps), meta["total_laps"])
    assert models["HARD"].offset_s == 0.0
    for comp in ("SOFT", "MEDIUM"):
        assert models[comp].offset_s == pytest.approx(TRUE_OFFSET[comp], abs=0.2), comp


def test_pit_loss_close_to_truth(race):
    laps, _ = race
    assert estimate_pit_loss(laps) == pytest.approx(IN_LAP_LOSS + OUT_LAP_LOSS, abs=2.0)


def test_pit_stops_one_row_per_stop(race):
    laps, _ = race
    stints = laps.groupby("Driver")["Stint"].max()
    assert len(pit_stops(laps)) == int((stints - 1).sum())


def _two_car_race(attacker_fresh_gain: float):
    """B leads A by 1.0 s. A pits on lap 10, B on lap 11. A's fresh tyres are
    ``attacker_fresh_gain`` seconds faster on lap 11."""
    rows = []
    for drv, offset in (("BBB", 0.0), ("AAA", 1.0)):
        t = offset
        for lap in range(1, 16):
            lt = 90.0
            stint = 1
            if drv == "AAA":
                if lap == 10:
                    lt += 4
                if lap == 11:
                    lt += 18 - attacker_fresh_gain
                stint = 1 if lap <= 10 else 2
            else:
                if lap == 11:
                    lt += 4
                if lap == 12:
                    lt += 18
                stint = 1 if lap <= 11 else 2
            t += lt
            rows.append({"Driver": drv, "Team": "X", "LapNumber": lap, "LapTimeS": lt, "RaceTimeS": t,
                         "Stint": stint, "Compound": "MEDIUM" if stint == 1 else "HARD", "TyreLife": lap,
                         "Position": 0, "IsPitInLap": False, "IsPitOutLap": False, "TrackStatus": "1"})
    return pd.DataFrame(rows)


def test_undercut_success_and_failure():
    worked = evaluate_undercuts(_two_car_race(attacker_fresh_gain=2.5))
    assert len(worked) == 1
    row = worked.iloc[0]
    assert (row["Attacker"], row["Defender"]) == ("AAA", "BBB")
    assert row["GapBefore"] == pytest.approx(1.0)
    assert row["Result"] == "Undercut worked"

    held = evaluate_undercuts(_two_car_race(attacker_fresh_gain=0.2))
    assert held.iloc[0]["Result"] == "Overcut held"


def test_simulator_splits_symmetric_race_evenly():
    m = {c: CompoundModel(c, 0.05, 0.0, 100, 5, 0.5) for c in ("MEDIUM", "HARD")}
    plans = enumerate_plans(m, total_laps=50, pit_loss=22.0)
    top = best_plans(plans).iloc[0]
    assert top["Stops"] == 1
    assert top["PitLaps"] == (25,)


def test_high_wear_prefers_two_stops():
    m = {c: CompoundModel(c, 0.30, 0.0, 100, 5, 0.5) for c in ("MEDIUM", "HARD")}
    plans = enumerate_plans(m, total_laps=60, pit_loss=20.0)
    assert plans.iloc[0]["Stops"] == 2


def test_normalize_fastf1_shape():
    raw = pd.DataFrame({
        "Driver": ["VER", "VER"], "Team": ["Red Bull", "Red Bull"], "LapNumber": [1.0, 2.0],
        "LapTime": pd.to_timedelta([95.1, 91.2], unit="s"), "Time": pd.to_timedelta([3700, 3791.2], unit="s"),
        "Stint": [1.0, 1.0], "Compound": ["MEDIUM", "MEDIUM"], "TyreLife": [1.0, 2.0], "Position": [1.0, 1.0],
        "PitInTime": [pd.NaT, pd.NaT], "PitOutTime": [pd.NaT, pd.NaT], "TrackStatus": ["1", "1"],
    })
    df = normalize_fastf1_laps(raw)
    assert df["LapTimeS"].tolist() == [95.1, 91.2]
    assert not df["IsPitInLap"].any()


def test_report_end_to_end(tmp_path, race):
    laps, meta = race
    out = build_report(laps, meta, tmp_path)
    for f in ("README.md", "summary.json", "strategy.png", "degradation.png", "pit_window.png"):
        assert (out / f).exists(), f
    assert "Key findings" in (out / "README.md").read_text()
    assert np.isfinite(pd.read_json(out / "summary.json", typ="series")["pit_loss_s"])


def test_thin_compound_flagged_and_excluded():
    laps, meta = make_race(seed=11)
    # Keep only a handful of soft laps: too little data to model.
    soft_keys = laps[laps["Compound"] == "SOFT"].groupby(["Driver", "Stint"]).ngroups
    assert soft_keys > 0
    soft_drivers = laps.loc[laps["Compound"] == "SOFT", "Driver"].unique()
    laps = laps[~((laps["Compound"] == "SOFT") & laps["Driver"].isin(soft_drivers[2:]))]
    models = fit_degradation(representative_laps(laps))
    assert not models["SOFT"].usable
    plans = enumerate_plans(models, meta["total_laps"], pit_loss=22.0)
    assert not plans["Plan"].str.contains("S").any()


def test_negative_wear_treated_as_zero_for_planning():
    m = CompoundModel("HARD", -0.02, 0.0, 100, 5)
    assert m.deg_for_planning == 0.0


def test_lap_effects_absorb_track_evolution():
    """Track getting 0.05 s/lap faster for everyone must not show up as negative wear."""
    laps, meta = make_race(seed=5)
    laps = laps.copy()
    laps["LapTimeS"] -= 0.05 * laps["LapNumber"]
    models = fit_degradation(representative_laps(laps))
    for comp, true in TRUE_DEG.items():
        assert models[comp].deg_s_per_lap == pytest.approx(true, abs=0.012), comp


def test_tracinginsights_normalize():
    from f1strategy.tracinginsights import event_name, normalize_ti_laps
    d = {
        "drv": ["NOR"] * 3, "team": ["McLaren"] * 3, "lap": [1, 2, 3], "time": [87.4, 83.9, "None"],
        "sesT": [3557.5, 3641.4, 3725.1], "stint": [1, 1, 2], "compound": ["MEDIUM", "MEDIUM", "HARD"],
        "life": [1, 2, 1], "pos": [2, 1, 1], "pin": ["None", 3700.0, "None"], "pout": ["None", "None", 3712.0],
        "status": ["1", "1", "12"],
    }
    df = normalize_ti_laps(d)
    assert df["IsPitInLap"].tolist() == [False, True, False]
    assert df["IsPitOutLap"].tolist() == [False, False, True]
    assert np.isnan(df.loc[2, "LapTimeS"])
    assert event_name("Monza") == "Italian Grand Prix"


def test_wet_race_report_does_not_crash(tmp_path):
    """Mostly-wet race: too little dry running to model, report must still build."""
    laps, meta = make_race(seed=2)
    laps = laps.copy()
    wet = laps["LapNumber"] <= 40
    laps.loc[wet, "Compound"] = "INTERMEDIATE"
    models = fit_degradation(representative_laps(laps))
    assert not any(m.usable for m in models.values())
    out = build_report(laps, meta, tmp_path)
    text = (out / "README.md").read_text()
    assert "No strategy model for this race" in text
    assert (out / "strategy.png").exists()
