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


# ---------------------------------------------------------------- pre-race prediction

from f1strategy.practice import (  # noqa: E402
    MIN_RUN_LAPS, Calibration, long_runs, practice_slopes, predict_models, weekend_rows)
from f1strategy.report import build_prerace_report  # noqa: E402
from f1strategy.synthetic import PRACTICE_FUEL, make_practice  # noqa: E402


@pytest.fixture(scope="module")
def practice():
    return make_practice(seed=5)


def test_long_runs_drop_push_and_cooldown_laps(practice):
    runs = long_runs(practice)
    assert not runs["IsPitInLap"].any() and not runs["IsPitOutLap"].any()
    # Short runs (one push lap) are never long runs: only one long run per driver per session.
    assert runs["Run"].nunique() == 2 * practice["Driver"].nunique()
    assert (runs.groupby("Run").size() >= MIN_RUN_LAPS).all()
    assert runs["LapTimeS"].max() < 90  # cool-down laps (about 119 s) are gone


def test_practice_slope_is_wear_minus_fuel(practice):
    slopes, _ = practice_slopes(practice)
    for comp in ("SOFT", "MEDIUM", "HARD"):
        assert slopes[comp].slope_s_per_lap == pytest.approx(TRUE_DEG[comp] - PRACTICE_FUEL, abs=0.02), comp


def test_calibration_recovers_practice_fuel_effect(practice, race):
    laps, _ = race
    cal = Calibration.from_rows(pd.DataFrame(weekend_rows(practice, laps, "demo")))
    assert cal.shift == pytest.approx(PRACTICE_FUEL, abs=0.02)
    assert cal.season_offset["HARD"] == 0.0


def test_prediction_blends_practice_and_season(practice):
    cal = Calibration(shift=PRACTICE_FUEL, season_wear={"SOFT": 0.1, "MEDIUM": 0.05, "HARD": 0.02},
                      season_offset={"SOFT": -0.6, "MEDIUM": -0.3, "HARD": 0.0})
    slopes, _ = practice_slopes(practice)
    models, table, _ = predict_models(practice, cal, weight=0.5)
    for comp in ("SOFT", "MEDIUM", "HARD"):
        expected = (slopes[comp].slope_s_per_lap + PRACTICE_FUEL + cal.season_wear[comp]) / 2
        assert models[comp].deg_s_per_lap == pytest.approx(expected, abs=1e-4)
        assert models[comp].offset_s == cal.season_offset[comp]
    default, table, _ = predict_models(practice, cal)  # default: season medians, practice as cross-check
    assert default["MEDIUM"].deg_s_per_lap == pytest.approx(0.05)
    assert table.set_index("compound").loc["MEDIUM", "practice_wear"] == pytest.approx(
        slopes["MEDIUM"].slope_s_per_lap + PRACTICE_FUEL, abs=1e-3)


def test_compound_with_few_long_runs_uses_season_median():
    practice = make_practice(seed=5, hard_runs=2)
    cal = Calibration(shift=0.0, season_wear={"SOFT": 0.1, "MEDIUM": 0.05, "HARD": 0.02},
                      season_offset={"SOFT": -0.6, "MEDIUM": -0.3, "HARD": 0.0})
    models, table, _ = predict_models(practice, cal, weight=0.5)
    assert models["HARD"].deg_s_per_lap == pytest.approx(0.02)
    assert table.set_index("compound").loc["HARD", "source"] == "season only (too few long runs)"


def test_long_runs_survive_empty_session(practice):
    empty = pd.DataFrame(columns=practice.columns)  # e.g. no FP2 on a sprint weekend
    combined = pd.concat([practice, empty], ignore_index=True).astype(object)
    assert len(long_runs(combined)) == len(long_runs(practice))


def test_prerace_report_end_to_end(tmp_path, practice):
    cal = Calibration(shift=PRACTICE_FUEL, season_wear={"SOFT": 0.09, "MEDIUM": 0.055, "HARD": 0.03},
                      season_offset={"SOFT": -0.6, "MEDIUM": -0.3, "HARD": 0.0}, races=["a", "b"])
    meta = {"year": "", "event": "Demo Grand Prix (synthetic data)", "total_laps": 53, "source": "synthetic"}
    out = build_prerace_report(practice, meta, cal, 22.0, tmp_path)
    text = (out / "README.md").read_text()
    assert "Predicted best plan" in text
    assert (out / "wear.png").exists() and (out / "pit_window.png").exists()


def test_negative_practice_wear_falls_back_to_season(practice):
    # A large negative shift makes every calibrated practice wear negative (tyres "improving").
    cal = Calibration(shift=-1.0, season_wear={"SOFT": 0.1, "MEDIUM": 0.05, "HARD": 0.02},
                      season_offset={"SOFT": -0.6, "MEDIUM": -0.3, "HARD": 0.0})
    models, table, _ = predict_models(practice, cal, weight=0.5)
    assert models["SOFT"].deg_s_per_lap == pytest.approx(0.1)
    assert table.set_index("compound").loc["SOFT", "source"] == "season only (practice wear below zero)"


# ---------------------------------------------------------------- qualifying estimator

from f1strategy import quali as Q  # noqa: E402


def _quali_session(rows):
    """rows: (driver, team, s1, s2, s3, segment, deleted, in_out) -> raw TracingInsights-style dict."""
    d = {k: [] for k in ("drv", "team", "lap", "time", "s1", "s2", "s3", "compound", "del", "pin", "pout",
                         "status", "qs")}
    for i, (drv, team, s1, s2, s3, seg, deleted, inout) in enumerate(rows):
        d["drv"].append(drv); d["team"].append(team); d["lap"].append(i + 1)
        d["time"].append(s1 + s2 + s3); d["s1"].append(s1); d["s2"].append(s2); d["s3"].append(s3)
        d["compound"].append("SOFT"); d["del"].append(deleted); d["status"].append("1"); d["qs"].append(seg)
        d["pin"].append(1.0 if inout else "None"); d["pout"].append("None")
    return Q.normalize_sector_laps(d)


def test_sector_profile_splits_bands_at_sector_ends():
    t = np.linspace(0, 100, 1001)
    dist = t * 50  # 5,000 m lap at constant speed
    bands = [("Straight", 0, 20), ("Low", 20, 50), ("High", 50, 100)]
    prof = Q.sector_profile(t, dist, 20.0, 30.0, bands)
    assert prof.loc["S1", "Straight"] == pytest.approx(1.0)
    assert prof.loc["S2", "Low"] == pytest.approx(1.0)
    assert prof.loc["S3", "High"] == pytest.approx(1.0)
    assert prof["LengthM"].tolist() == [1000, 1500, 2500]


def test_similarity_bounds():
    a = pd.Series({"Straight": 1.0, "Low": 0.0, "Medium": 0.0, "High": 0.0})
    b = pd.Series({"Straight": 0.0, "Low": 0.0, "Medium": 0.0, "High": 1.0})
    assert Q.similarity(a, a) == pytest.approx(1.0)
    assert Q.similarity(a, b) == pytest.approx(0.0)


def test_best_sectors_ignore_deleted_and_in_laps():
    laps = _quali_session([
        ("AAA", "T1", 30.0, 30.0, 30.0, "Q1", False, False),
        ("AAA", "T1", 29.0, 29.0, 29.0, "Q1", True, False),   # deleted for track limits
        ("BBB", "T2", 30.5, 30.5, 30.5, "Q1", False, False),
        ("BBB", "T2", 29.5, 29.5, 29.5, "Q1", False, True),   # in-lap
    ])
    best = Q.best_sectors(laps)
    assert best.loc["AAA", "S1"] == 30.0 and best.loc["BBB", "S1"] == 30.5
    gaps = Q.sector_gaps(best)
    assert gaps.loc["AAA", "S1"] == 0.0 and gaps.loc["BBB", "S1"] == pytest.approx(30.5 / 30 * 100 - 100)


def test_quali_order_ranks_by_segment_reached():
    laps = _quali_session([
        ("AAA", "T1", 30.0, 30.0, 30.0, "Q1", False, False),  # fastest lap of the day, but out in Q1
        ("BBB", "T2", 30.4, 30.4, 30.4, "Q3", False, False),
        ("CCC", "T3", 30.3, 30.3, 30.3, "Q3", False, False),
        ("DDD", "T4", 30.1, 30.1, 30.1, "Q2", False, False),
    ])
    assert Q.quali_order(laps) == ["CCC", "BBB", "DDD", "AAA"]


def _history():
    """Driver FAST is quick on straights and slow in high-speed sectors; SLOW the opposite."""
    rows = []
    straight = {"Straight": 1.0, "Low": 0.0, "Medium": 0.0, "High": 0.0}
    high = {"Straight": 0.0, "Low": 0.0, "Medium": 0.0, "High": 1.0}
    for rnd in range(1, 6):
        for sector, shares, fast_gap, slow_gap in (("S1", straight, 0.0, 1.0), ("S2", high, 1.0, 0.0)):
            rows.append({"Event": f"E{rnd}", "Round": rnd, "Driver": "FAST", "Team": "T1", "Sector": sector,
                         "Gap": fast_gap, **shares})
            rows.append({"Event": f"E{rnd}", "Round": rnd, "Driver": "SLOW", "Team": "T2", "Sector": sector,
                         "Gap": slow_gap, **shares})
    return pd.DataFrame(rows)


def test_history_weights_similar_sectors():
    target = pd.DataFrame({"Straight": [1.0, 0.0, 0.5], "Low": [0.0, 0.0, 0.0], "Medium": [0.0, 0.0, 0.0],
                           "High": [0.0, 1.0, 0.5]}, index=["S1", "S2", "S3"])
    drivers = pd.Series({"FAST": "T1", "SLOW": "T2", "ROOKIE": "T1"})
    hist = Q.history_gaps(_history(), target, 6, drivers)
    assert hist.loc["FAST", "S1"] == pytest.approx(0.0)   # straight sector: FAST's strength
    assert hist.loc["SLOW", "S2"] == pytest.approx(0.0)   # high-speed sector: SLOW's strength
    assert hist.loc["FAST", "S3"] == pytest.approx(0.5)   # half and half
    assert hist.loc["ROOKIE", "S1"] == hist.loc["FAST", "S1"]  # no history: team's history
    flat = Q.history_gaps(_history(), target, 6, drivers, sharpness=0)
    assert flat.loc["FAST", "S1"] == pytest.approx(0.5)   # all sectors equal: no layout signal


def test_predict_blends_and_orders():
    prac = pd.DataFrame({"S1": [0.0, 0.4], "S2": [0.2, 0.0], "S3": [0.0, 0.2], "Team": ["T1", "T2"]},
                        index=["AAA", "BBB"])
    hist = pd.DataFrame({"S1": [0.2, 0.0], "S2": [0.2, 0.0], "S3": [0.2, 0.0]}, index=["AAA", "BBB"])
    fastest = pd.Series({"S1": 30.0, "S2": 30.0, "S3": 30.0})
    pred = Q.predict(prac, hist, fastest, weight=0.5)
    # AAA: 0.1 + 0.2 + 0.1 = 0.4%; BBB: 0.2 + 0 + 0.1 = 0.3% -> BBB ahead by 0.1% of 30 s
    assert list(pred.index) == ["BBB", "AAA"]
    assert pred.loc["AAA", "GapS"] == pytest.approx(0.03)
    assert (pred[["S1", "S2", "S3"]].min() == 0).all()  # re-based to the fastest predicted car


def test_quali_score_perfect_order():
    s = Q.score(["A", "B", "C", "D"], ["A", "B", "C", "D"])
    assert s["PoleRight"] and s["MeanPosError"] == 0 and s["RankCorr"] == pytest.approx(1.0)


# ---------------------------------------------------------------- app data layer

from f1strategy import app_data as A  # noqa: E402


def test_app_what_if_reruns_optimiser_from_saved_report(tmp_path, practice):
    cal = Calibration(shift=PRACTICE_FUEL, season_wear={"SOFT": 0.09, "MEDIUM": 0.055, "HARD": 0.03},
                      season_offset={"SOFT": -0.6, "MEDIUM": -0.3, "HARD": 0.0}, races=["a"])
    meta = {"year": "", "event": "Demo Grand Prix (synthetic data)", "total_laps": 53, "source": "synthetic"}
    out = build_prerace_report(practice, meta, cal, 22.0, tmp_path)
    summary = A.load_json(out, "summary.json")
    models = A.prerace_models(summary)
    assert models["MEDIUM"].deg_s_per_lap == pytest.approx(0.055)
    _, top, window = A.what_if(models, 53, 22.0)
    assert top.iloc[0]["Plan"] == summary["best_plans"][0]["Plan"]  # same answer as the saved report
    assert window is None or window[0] <= top.iloc[0]["PitLaps"][0] <= window[1]
    _, fast_wear, _ = A.what_if(models, 53, 22.0, deg_scale=3.0)
    assert fast_wear.iloc[0]["Stops"] == 2  # much faster wear makes two stops pay
    assert "![" not in A.report_markdown(out)  # images are drawn by the app, not the markdown


def test_app_requali_weights_practice_against_history():
    summary = {
        "teams": {"AAA": "T1", "BBB": "T2"},
        "practice_gaps": {"AAA": {"S1": 0.0, "S2": 0.0, "S3": 0.0}, "BBB": {"S1": 0.3, "S2": 0.3, "S3": 0.3}},
        "history_gaps": {"AAA": {"S1": 0.5, "S2": 0.5, "S3": 0.5}, "BBB": {"S1": 0.0, "S2": 0.0, "S3": 0.0}},
        "fastest_s": {"S1": 30.0, "S2": 30.0, "S3": 30.0},
    }
    assert list(A.requali(summary, 1.0).index) == ["AAA", "BBB"]  # practice only
    assert list(A.requali(summary, 0.0).index) == ["BBB", "AAA"]  # history only
    assert A.requali(summary, 0.5)["Team"].to_dict() == {"BBB": "T2", "AAA": "T1"}


def test_app_module_imports():
    pytest.importorskip("streamlit")
    import f1strategy.app as app

    assert callable(app.main)
