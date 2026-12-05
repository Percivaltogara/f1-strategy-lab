"""Charts. Static PNGs sized for a GitHub README.

Compound colours follow the F1 convention (soft red, medium yellow, hard
white/grey). They are darkened for contrast on a white background, and
every chart also names the compound in text, so colour is never the only cue.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from .degradation import CompoundModel, tyre_effect  # noqa: E402

COMPOUND_COLORS = {"SOFT": "#D7263D", "MEDIUM": "#C99400", "HARD": "#4B5563",
                   "INTERMEDIATE": "#2E8B57", "WET": "#1F6FB2"}
INK, MUTED, GRID = "#1F2937", "#6B7280", "#E5E7EB"


def title(meta: dict) -> str:
    return f"{meta['event']} {meta['year']}".strip()


def _style(ax, title: str, subtitle: str | None = None):
    ax.set_title(title, loc="left", fontsize=13, fontweight="bold", color=INK, pad=22 if subtitle else 10)
    if subtitle:
        ax.text(0, 1.025, subtitle, transform=ax.transAxes, fontsize=9.5, color=MUTED)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def strategy_chart(laps: pd.DataFrame, meta: dict, path: Path) -> Path:
    final = laps.sort_values("LapNumber").groupby("Driver").last().sort_values("Position")
    order = list(final.index)
    stints = (laps.groupby(["Driver", "Stint", "Compound"])["LapNumber"]
              .agg(["min", "max"]).reset_index())
    fig, ax = plt.subplots(figsize=(10, 0.32 * len(order) + 1.6), dpi=150)
    for _, s in stints.iterrows():
        y = order.index(s["Driver"])
        ax.barh(y, s["max"] - s["min"] + 1, left=s["min"] - 1, height=0.72,
                color=COMPOUND_COLORS.get(s["Compound"], MUTED), edgecolor="white", linewidth=2)
    ax.set_yticks(range(len(order)), order)
    ax.invert_yaxis()
    ax.set_xlim(0, meta["total_laps"])
    ax.set_xlabel("Lap", color=MUTED, fontsize=9)
    _style(ax, f"Tyre strategies: {title(meta)}", "Sorted by finishing order; each bar is one stint")
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    used = [c for c in COMPOUND_COLORS if c in set(stints["Compound"])]
    handles = [plt.Rectangle((0, 0), 1, 1, color=COMPOUND_COLORS[c]) for c in used]
    ax.legend(handles, [c.title() for c in used], loc="upper center", bbox_to_anchor=(0.5, -0.1),
              ncol=len(used), frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


def degradation_chart(clean: pd.DataFrame, models: dict[str, CompoundModel], meta: dict, path: Path) -> Path:
    df = tyre_effect(clean, models)
    fig, ax = plt.subplots(figsize=(10, 5.2), dpi=150)
    for comp in ("SOFT", "MEDIUM", "HARD"):
        if comp not in models:
            continue
        d, m, c = df[df["Compound"] == comp], models[comp], COMPOUND_COLORS[comp]
        g = d.groupby("TyreLife")["Rel"]
        med = g.median()[g.size() >= 3]  # skip tyre ages with too few laps to trust
        if med.empty:
            continue
        ax.scatter(d["TyreLife"], d["Rel"], s=9, color=c, alpha=0.18, linewidths=0)
        ax.plot(med.index, med.values, color=c, linewidth=2,
                label=f"{comp.title()}: " + (f"{m.deg_s_per_lap:+.3f} s/lap" if m.usable else "too little data"))
        ax.text(med.index[-1] + 0.5, med.values[-1], comp.title(), color=INK, fontsize=9, va="center")
    ax.set_xlabel("Tyre age (laps)", color=MUTED, fontsize=9)
    ax.set_ylabel("Time vs start of stint, same-lap adjusted (s)", color=MUTED, fontsize=9)
    ax.set_ylim(np.nanpercentile(df["Rel"], 2) - 0.3, np.nanpercentile(df["Rel"], 98) + 0.3)
    ax.axhline(0, color=MUTED, linewidth=1)
    _style(ax, "How fast each compound wears out",
           "Each lap compared with all cars on the same lap. Lines: median by tyre age. Legend: fitted wear rate.")
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


def undercut_chart(table: pd.DataFrame, meta: dict, path: Path) -> Path | None:
    t = table[~table["Neutralised"]].sort_values("GainedS")
    if t.empty:
        return None
    fig, ax = plt.subplots(figsize=(10, 0.34 * len(t) + 2.2), dpi=150)
    labels = [f"{r.Attacker} on {r.Defender}  (L{r.AttackerPitLap}, +{r.LapsDelay})" for r in t.itertuples()]
    colors = ["#1F6FB2" if r == "Undercut worked" else "#B0B7C3" for r in t["Result"]]
    ax.barh(range(len(t)), t["GainedS"], color=colors, height=0.7, edgecolor="white", linewidth=2)
    for i, (g, res) in enumerate(zip(t["GainedS"], t["Result"])):
        ax.text(g + (0.08 if g >= 0 else -0.08), i, f"{g:+.2f}s  {res.lower()}", va="center",
                ha="left" if g >= 0 else "right", fontsize=8, color=INK)
    ax.axvline(0, color=MUTED, linewidth=1)
    ax.set_yticks(range(len(t)), labels, fontsize=8.5)
    ax.set_xlabel("Time gained by the car that pitted first (s)", color=MUTED, fontsize=9)
    _style(ax, f"Undercut battles: {title(meta)}",
           "Attacker pitted first from within 3.5 s; '+n' = laps until the defender responded")
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    lo, hi = t["GainedS"].min(), t["GainedS"].max()
    pad = (hi - lo) * 0.45 + 0.5
    ax.set_xlim(min(lo - pad, -0.5), max(hi + pad, 0.5))
    ax.set_ylim(-0.6, len(t) - 0.2)
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


def pit_window_chart(plans: pd.DataFrame, meta: dict, path: Path) -> Path:
    one = plans[plans["Stops"] == 1].copy()
    one["Lap"] = one["PitLaps"].map(lambda p: p[0])
    best_two = plans[plans["Stops"] == 2]["DeltaS"].min()
    fig, ax = plt.subplots(figsize=(10, 5), dpi=150)
    # Mirror plans (M-H vs H-M) cost the same in a linear model: draw softer-first only.
    rank = {"S": 0, "M": 1, "H": 2}
    one = one[one["Plan"].map(lambda p: rank[p[0]] < rank[p[-1]])]
    for plan, d in one.groupby("Plan"):
        d = d.sort_values("Lap")
        first = {"S": "SOFT", "M": "MEDIUM", "H": "HARD"}[plan[0]]
        style = "--" if plan == "S-M" else "-"
        ax.plot(d["Lap"], d["DeltaS"], linewidth=2, linestyle=style,
                color=COMPOUND_COLORS[first], label=f"One stop {plan.replace('-', ' then ')}")
        b = d.loc[d["DeltaS"].idxmin()]
        ax.scatter([b["Lap"]], [b["DeltaS"]], s=40, color=COMPOUND_COLORS[first], edgecolor="white", zorder=3)
        ax.annotate(f"{plan}: lap {int(b['Lap'])}, +{b['DeltaS']:.1f}s", (b["Lap"], b["DeltaS"]),
                    xytext=(0, -14), textcoords="offset points", ha="center", fontsize=8.5, color=INK)
    ax.axhline(best_two, color=MUTED, linestyle=":", linewidth=1.5)
    ax.text(one["Lap"].min(), best_two, "  best two-stop", va="bottom", fontsize=8.5, color=MUTED)
    ax.set_ylim(-3, max(best_two, 0) + 25)
    ax.set_xlabel("Pit lap", color=MUTED, fontsize=9)
    ax.set_ylabel("Seconds slower than the optimal plan", color=MUTED, fontsize=9)
    _style(ax, "When to pit: modelled race-time cost of each pit lap",
           "From the fitted wear rates and measured pit loss. Starting order is interchangeable in this model.")
    ax.legend(frameon=False, fontsize=8.5, ncol=3, loc="upper center")
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


def prerace_wear_chart(table: pd.DataFrame, meta: dict, path: Path, weight: float = 0.0) -> Path:
    """Per compound: practice estimate (with 95% interval), season median, and the wear used."""
    t = table[table["predicted_wear"].notna()].reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(10, 1.1 * len(t) + 2.2), dpi=150)
    for i, r in t.iterrows():
        c = COMPOUND_COLORS[r["compound"]]
        if np.isfinite(r["practice_wear"]):
            ax.errorbar(r["practice_wear"], i, xerr=1.96 * r["practice_se"], fmt="o", ms=8, mfc="white",
                        mec=c, mew=2, ecolor=c, elinewidth=2, capsize=0, zorder=3)
        else:
            why = r["source"].split("(")[-1].rstrip(")")
            ax.annotate(f"no practice figure: {why}", (r["predicted_wear"], i), xytext=(12, 0),
                        textcoords="offset points", va="center", fontsize=8.5, color=MUTED)
        if weight > 0:  # with season medians only, the diamond would sit under the filled dot
            ax.scatter(r["season_wear"], i, marker="D", s=60, color=MUTED, edgecolor="white", linewidth=2, zorder=3)
        ax.scatter(r["predicted_wear"], i, s=150, color=c, edgecolor="white", linewidth=2, zorder=4)
        ax.annotate(f"{r['predicted_wear']:.3f} s/lap", (r["predicted_wear"], i), xytext=(0, 11),
                    textcoords="offset points", ha="center", fontsize=9, color=INK, fontweight="bold")
    ax.set_yticks(range(len(t)), [f"{c.title()}\n{n} long runs" for c, n in zip(t["compound"], t["long_runs"])],
                  fontsize=9.5)
    ax.invert_yaxis()
    ax.set_ylim(len(t) - 0.4, -0.7)
    ax.axvline(0, color=MUTED, linewidth=1)
    ax.set_xlabel("Tyre wear: seconds lost per lap of tyre age", color=MUTED, fontsize=9)
    _style(ax, f"Predicted tyre wear before the race: {title(meta)}",
           "Filled: season median from earlier races, used for the plan. "
           "Hollow: calibrated practice long runs (line = 95% range)." if weight == 0 else
           f"Filled: blend used ({weight:.0%} practice). Hollow: practice. Diamond: season median.")
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    handles = [plt.Line2D([], [], marker="o", ls="", ms=8, mfc="white", mec=INK, mew=2,
                          label="Practice (calibrated)" + (", cross-check" if weight == 0 else ""))]
    if weight > 0:
        handles.append(plt.Line2D([], [], marker="D", ls="", ms=7, color=MUTED, label="Season median"))
    handles.append(plt.Line2D([], [], marker="o", ls="", ms=11, color=INK,
                              label="Season median, used for the plan" if weight == 0 else "Blend used for the plan"))
    ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.16), ncol=3, frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


def quali_chart(pred: pd.DataFrame, meta: dict, path: Path) -> Path:
    """Predicted gap to the fastest car in each sector, drivers in predicted order."""
    from matplotlib.colors import LinearSegmentedColormap

    sectors = ["S1", "S2", "S3"]
    vals = pred[sectors].to_numpy(float)
    cmap = LinearSegmentedColormap.from_list("gap", ["#EAF2FB", "#1F6FB2", "#0B2E59"])  # one hue, light = fast
    fig, ax = plt.subplots(figsize=(8.5, 0.3 * len(pred) + 1.9), dpi=150)
    ax.imshow(vals, cmap=cmap, aspect="auto", vmin=0, vmax=max(np.nanmax(vals), 0.5))
    for i in range(vals.shape[0]):
        for j in range(3):
            v = vals[i, j]
            ax.text(j, i, f"{v:.2f}%", ha="center", va="center", fontsize=7.5,
                    color="white" if v > 0.55 * np.nanmax(vals) else INK)
        ax.text(3, i, f"+{pred['GapS'].iloc[i]:.3f}s", ha="center", va="center", fontsize=8, color=INK)
    ax.set_xticks(range(4), ["Sector 1", "Sector 2", "Sector 3", "Lap gap"], fontsize=9)
    ax.xaxis.tick_top()
    ax.set_yticks(range(len(pred)), [f"P{p}  {d}  ({t})" for p, d, t in zip(pred["Pos"], pred.index, pred["Team"])],
                  fontsize=8)
    ax.set_xlim(-0.5, 3.5)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(length=0, colors=MUTED)
    fig.text(0.02, 0.985, f"Predicted qualifying: {title(meta)}", fontsize=13, fontweight="bold", color=INK, va="top")
    fig.text(0.02, 0.985 - 0.32 / fig.get_figheight(),
             "Predicted gap to the fastest car in each sector (lighter = faster), and predicted lap gap.",
             fontsize=9, color=MUTED, va="top")
    fig.tight_layout(rect=(0, 0, 1, 1 - 0.75 / fig.get_figheight()))
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path
