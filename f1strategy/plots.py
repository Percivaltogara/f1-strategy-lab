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

from .degradation import CompoundModel, fuel_correct  # noqa: E402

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
    df = clean.copy()
    df["T"] = fuel_correct(df, meta["total_laps"])
    # Remove each stint's own level so all drivers share one axis: shows tyre effect only.
    df["key"] = df["Driver"] + "#" + df["Stint"].astype(str)
    df["Rel"] = df["T"] - df.groupby("key")["T"].transform("min")
    fig, ax = plt.subplots(figsize=(10, 5.2), dpi=150)
    for comp in ("SOFT", "MEDIUM", "HARD"):
        if comp not in models:
            continue
        d, m, c = df[df["Compound"] == comp], models[comp], COMPOUND_COLORS[comp]
        g = d.groupby("TyreLife")["Rel"]
        med = g.median()[g.size() >= 3]  # skip tyre ages with too few laps to trust
        ax.scatter(d["TyreLife"], d["Rel"], s=9, color=c, alpha=0.18, linewidths=0)
        ax.plot(med.index, med.values, color=c, linewidth=2,
                label=f"{comp.title()}: +{m.deg_s_per_lap:.3f} s/lap")
        ax.text(med.index[-1] + 0.5, med.values[-1], comp.title(), color=INK, fontsize=9, va="center")
    ax.set_xlabel("Tyre age (laps)", color=MUTED, fontsize=9)
    ax.set_ylabel("Fuel-corrected time vs stint best (s)", color=MUTED, fontsize=9)
    ax.set_ylim(bottom=-0.2, top=np.nanpercentile(df["Rel"], 98) + 0.3)
    _style(ax, "How fast each compound wears out",
           "Dots are individual laps; lines are the median at each tyre age. Legend shows the fitted rate.")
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
