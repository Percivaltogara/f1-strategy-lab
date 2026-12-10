"""F1 Strategy Lab: Streamlit app.

    streamlit run streamlit_app.py

Four tabs: race review, pre-race strategy, qualifying, and model accuracy.
Saved reports open instantly; other races are built on request (downloads data).
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from f1strategy import app_data as D
from f1strategy import plots

HOW_SURE = {
    "race": "Race model: matched the most common strategy raced in 3 of 6 modelled 2025 races.",
    "prerace": "Pre-race: season medians called 8 of 22 strategies exactly in the 2026 back-test "
               "(practice blended in called 5).",
    "quali": "Qualifying: 7 of 21 poles right in the 2026 back-test, average error 2.1 places.",
}


def main():
    st.set_page_config(page_title="F1 Strategy Lab", page_icon=":material/sports_motorsports:", layout="wide")
    year, event, demo = sidebar()
    st.title("F1 Strategy Lab")
    st.caption("When should a car pit, and who will be fastest? Tyre-wear modelling and strategy optimisation "
               "on real Formula 1 timing data, with the same trade-off as hotel revenue management: pay a known "
               "cost now to stop a cost that grows every day you wait.")
    tabs = st.tabs(["Race review", "Pre-race strategy", "Qualifying", "Model accuracy"])
    with tabs[0]:
        race_tab(year, event, demo)
    with tabs[1]:
        prerace_tab(year, event, demo)
    with tabs[2]:
        quali_tab(year, event, demo)
    with tabs[3]:
        accuracy_tab()


# ---------------------------------------------------------------- sidebar

@st.cache_data(show_spinner=False)
def _events(year):
    return D.events(year)


@st.cache_data(ttl=600, show_spinner=False)
def _status(year, event):
    return D.session_status(year, event)


def sidebar():
    with st.sidebar:
        st.header("Choose a race")
        demo = st.toggle("Demo race (synthetic, offline)", help="A made-up race with known tyre wear, "
                         "for trying the app without an internet connection.")
        if demo:
            st.info("Showing a synthetic race. Pre-race and qualifying need real practice data.")
            return None, None, True
        year = st.selectbox("Season", [2026, 2025], index=0)
        names = _events(year)
        default = "Abu Dhabi Grand Prix" if "Abu Dhabi Grand Prix" in names else names[-1]
        event = st.selectbox("Grand Prix", names, index=names.index(default),
                             format_func=lambda e: e.replace(" Grand Prix", ""))
        st.subheader("Published sessions")
        for session, ok in _status(year, event).items():
            st.markdown(f":material/{'check_circle' if ok else 'schedule'}: {session}"
                        + ("" if ok else " (not yet)"))
        st.caption("Data: TracingInsights (free F1 timing data, Apache-2.0). Downloads are cached.")
    return year, event, False


# ---------------------------------------------------------------- shared pieces

def ensure_report(year, event, kind, label):
    """The saved report folder, or a button that builds it. Returns None until it exists."""
    folder = D.report_dir(year, event, kind)
    if folder is not None:
        return folder
    st.info(f"No {label} saved for {event} {year} yet.")
    if st.button(f"Build {label}", key=f"build-{kind}", type="primary"):
        with st.spinner("Downloading data and building (the first season download takes a minute or two)..."):
            try:
                D.build(year, event, kind)
            except D.NotReady as e:
                st.warning(str(e))
                return None
            except Exception as e:  # network trouble: say so plainly, no stack trace
                st.error(f"Couldn't build it: {e}. Check your internet connection and try again.")
                return None
        st.rerun()
    return None


def rebuild_button(year, event, kind):
    if st.button("Rebuild from the latest data", key=f"rebuild-{kind}"):
        with st.spinner("Rebuilding..."):
            try:
                D.build(year, event, kind)
            except D.NotReady as e:
                st.warning(str(e))
                return
        st.rerun()


def how_sure(kind):
    st.caption(f":material/info: {HOW_SURE[kind]} See the Model accuracy tab.")


def tiles(items):
    cols = st.columns(len(items))
    for col, (label, value) in zip(cols, items):
        col.metric(label, value)


# ---------------------------------------------------------------- race review

@st.cache_data(show_spinner=False)
def _demo_report():
    from f1strategy.report import build_report
    from f1strategy.synthetic import make_race

    laps, meta = make_race()
    D.APP_CACHE.mkdir(exist_ok=True)
    return str(build_report(laps, meta, D.APP_CACHE))


def race_tab(year, event, demo):
    from pathlib import Path

    if demo:
        folder = Path(_demo_report())
    else:
        if D.report_dir(year, event, "race") is None and not _status(year, event).get("Race"):
            st.info(f"The {year} {event.replace(' Grand Prix', ' GP')} hasn't been run yet. See the "
                    "Pre-race strategy and Qualifying tabs for predictions, or pick an earlier race.")
            how_sure("race")
            return
        folder = ensure_report(year, event, "race", "race report")
        if folder is None:
            how_sure("race")
            return
    summary = D.load_json(folder, "summary.json")
    best = (summary.get("best_plans") or [{}])[0]
    tiles([
        ("Model's best plan", f"{best.get('Stops', '-')}-stop {best.get('Plan', '')}" if best else "Not modelled"),
        ("Stints (laps)", best.get("Stints", "-")),
        ("Pit stop cost", f"{summary.get('pit_loss_s', float('nan')):.1f} s"),
        ("Undercuts that worked", _undercut_text(summary.get("undercut") or {})),
    ])
    for name, caption in (("strategy.png", "Tyre strategies raced"), ("degradation.png", "Tyre wear"),
                          ("pit_window.png", "Pit window"), ("undercuts.png", "Undercut battles")):
        if (folder / name).exists():
            st.image(str(folder / name), caption=caption, use_container_width=True)
    with st.expander("Full report"):
        st.markdown(D.report_markdown(folder))
    if not demo:
        rebuild_button(year, event, "race")
    how_sure("race")


def _undercut_text(u):
    if not u.get("attempts"):
        return "None scored"
    return f"{u['success_rate']:.0%} of {u['attempts']}"


# ---------------------------------------------------------------- pre-race strategy

@st.cache_data(show_spinner=False, max_entries=200)
def _what_if(folder: str, pit: float, scale: float):
    from pathlib import Path

    summary = D.load_json(Path(folder), "summary.json")
    plans, top, window = D.what_if(D.prerace_models(summary), summary["meta"]["total_laps"], pit, scale)
    return top, window, D.figure_png(plots.pit_window_chart, plans, summary["meta"])


@st.cache_data(show_spinner=False, max_entries=50)
def _requali(folder: str, weight: float):
    from pathlib import Path

    summary = D.load_json(Path(folder), "quali_summary.json")
    pred = D.requali(summary, weight)
    return pred, D.figure_png(plots.quali_chart, pred, summary["meta"])


def prerace_tab(year, event, demo):
    if demo:
        st.info("Pre-race predictions need real practice data: turn off the demo race in the sidebar.")
        return
    folder = ensure_report(year, event, "prerace", "pre-race prediction")
    if folder is None:
        how_sure("prerace")
        return
    summary = D.load_json(folder, "summary.json")
    meta = summary["meta"]

    left, right = st.columns([1.6, 1], gap="large")
    with right:
        st.subheader("What if...")
        scale = st.slider("Tyre wear vs predicted", 0.6, 1.5, 1.0, 0.05, format="%.2f",
                          help="1.00 = as predicted. Higher = tyres wear faster than expected.")
        pit = st.slider("Pit stop cost (s)", 15.0, 30.0, float(round(summary["pit_loss_s"], 1)), 0.5,
                        help=f"Measured: {summary['pit_loss_s']:.1f} s ({meta.get('pit_loss_source', '')}).")
        st.caption("The plan, tiles and chart update as you move the sliders.")
    top, window, chart = _what_if(str(folder), pit, scale)
    best = top.iloc[0]
    with left:
        tiles([
            ("Best plan", f"{best['Stops']}-stop {best['Plan']}"),
            ("Pit lap", ", ".join(map(str, best["PitLaps"]))),
            ("Window under 2 s", f"{window[0]}–{window[1]}" if window else "-"),
            ("Next best", f"{top.iloc[1]['Plan']} +{top.iloc[1]['DeltaS']:.1f} s" if len(top) > 1 else "-"),
        ])
        st.image(chart, use_container_width=True)
    c1, c2 = st.columns(2, gap="large")
    with c1:
        st.markdown("**Tyre wear used, with the practice cross-check**")
        if (folder / "wear.png").exists():
            st.image(str(folder / "wear.png"), use_container_width=True)
    with c2:
        st.markdown("**Best plan for each compound mix**")
        show = top.assign(DeltaS=top["DeltaS"].round(1), PitLaps=top["PitLaps"].map(lambda p: ", ".join(map(str, p))))
        st.dataframe(show.rename(columns={"DeltaS": "Slower by (s)", "PitLaps": "Pit laps"}),
                     hide_index=True, use_container_width=True)
    with st.expander("Full report"):
        st.markdown(D.report_markdown(folder))
    rebuild_button(year, event, "prerace")
    how_sure("prerace")


# ---------------------------------------------------------------- qualifying

def quali_tab(year, event, demo):
    if demo:
        st.info("The qualifying estimator needs real practice data: turn off the demo race in the sidebar.")
        return
    folder = ensure_report(year, event, "quali", "qualifying prediction")
    if folder is None:
        how_sure("quali")
        return
    summary = D.load_json(folder, "quali_summary.json")
    if not summary:
        st.warning("This report was saved by an older version. Rebuild it to use the controls.")
        rebuild_button(year, event, "quali")
        return
    if _status(year, event).get("Qualifying"):
        st.info("Qualifying has been run, so this is a check in hindsight rather than a prediction.")
    weight = st.slider("Weight on this weekend's practice (vs this season's history)", 0.0, 1.0, 0.5, 0.25,
                       help="0.5 is the default and did best in the 2026 back-test (7 of 21 poles).")
    pred, chart = _requali(str(folder), weight)
    tiles([(f"P{i + 1} · {pred['Team'].iloc[i]}", d) for i, d in enumerate(pred.index[:3])]
          + [("Gap P1 to P3", f"{pred['GapS'].iloc[2]:.3f} s")])
    left, right = st.columns([1.3, 1], gap="large")
    with left:
        st.image(chart, use_container_width=True)
    with right:
        st.markdown("**Fastest predicted in each sector**")
        for k in ("S1", "S2", "S3"):
            top = pred[k].sort_values().head(3)
            st.markdown(f"Sector {k[1]}: " + ", ".join(f"{d} (+{v:.2f}%)" for d, v in top.items()))
        if summary.get("profile"):
            st.markdown("**What each sector is like**")
            prof = pd.DataFrame(summary["profile"]).set_index("Sector")
            mix = (prof[["Straight", "Low", "Medium", "High"]] * 100).round(0).astype(int)
            mix.columns = ["Straight %", "Low-speed %", "Medium-speed %", "High-speed %"]
            st.dataframe(mix, use_container_width=True)
            st.markdown("**Most similar sectors elsewhere this season**")
            for r in summary.get("similar") or []:
                st.markdown(f"- {r['Sector']}: {r['Most similar']}")
    with st.expander("Full report"):
        st.markdown(D.report_markdown(folder))
    rebuild_button(year, event, "quali")
    how_sure("quali")


# ---------------------------------------------------------------- model accuracy

def accuracy_tab():
    st.markdown("Every model here is checked against what actually happened, predicting each race only from "
                "data available before it. The misses are reported too: knowing when not to trust a forecast "
                "matters as much in revenue management as in racing.")
    for title, body in D.accuracy_reports():
        with st.expander(title, expanded=True):
            st.markdown(body)


if __name__ == "__main__":
    main()
