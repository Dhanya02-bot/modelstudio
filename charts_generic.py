# -*- coding: utf-8 -*-
"""Generic chart factory for any company model (matplotlib, BytesIO output)."""
import io
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

NAVY = "#0B2545"; MID = "#1355A0"; LIGHT = "#8FBCE6"; AMBER = "#E8A33D"
GREEN = "#1E8449"; RED = "#C0392B"; GRAY = "#6B7280"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 10,
    "axes.edgecolor": "#D1D5DB", "axes.linewidth": 0.8,
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.titlecolor": NAVY,
    "axes.grid": True, "grid.color": "#E5E7EB", "grid.linewidth": 0.7,
    "axes.axisbelow": True, "figure.facecolor": "white",
})


def _buf(fig):
    b = io.BytesIO()
    fig.tight_layout()
    fig.savefig(b, dpi=150, format="png")
    plt.close(fig)
    b.seek(0)
    return b


def _style(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)


def chart_rev_margin(m):
    yrs = [y.replace("FY20", "FY") for y in m["years"]] + [r["yr"] for r in m["proj"]["Base"]]
    rev = list(m["sales"]) + [r["rev"] for r in m["proj"]["Base"]]
    marg = list(m["opm"]) + [r["opm"] for r in m["proj"]["Base"]]
    marg = [x if x is not None else np.nan for x in marg]
    n_hist = len(m["years"])
    fig, ax = plt.subplots(figsize=(10.2, 4.2))
    colors = [NAVY] * n_hist + [LIGHT] * (len(yrs) - n_hist)
    bars = ax.bar(yrs, rev, color=colors, width=0.62, zorder=3, edgecolor="white")
    ax.axvline(n_hist - 0.5, color=GRAY, lw=1.1, ls="--")
    ymax = max(rev) * 1.18
    ax.set_ylim(0, ymax)
    ax.annotate("Historical", xy=(n_hist / 2 - 0.5, ymax * 0.94), ha="center",
                fontsize=10, color=NAVY, fontweight="bold")
    ax.annotate("Projected (Base)", xy=(n_hist + 2, ymax * 0.94), ha="center",
                fontsize=10, color=MID, fontweight="bold")
    for b_, v in zip(bars, rev):
        ax.annotate(f"{v/1000:,.0f}K", (b_.get_x() + b_.get_width() / 2, v + ymax * 0.012),
                    ha="center", fontsize=7.8, color="#374151",
                    bbox=dict(facecolor="white", alpha=0.7, pad=1.0, edgecolor="none"))
    ax2 = ax.twinx()
    ax2.plot(yrs, marg, color=AMBER, lw=2.6, marker="o", ms=5, zorder=5)
    ax2.set_ylim(0, max(30, np.nanmax(marg) * 1.35))
    ax2.grid(False)
    ax.set_ylabel("Revenue (₹ '000 Cr)"); ax2.set_ylabel("Operating Margin (%)", color="#B07514")
    ax.set_title(f"{m['name']} — Revenue & Operating Margin (₹ Cr)")
    ax.yaxis.set_major_formatter(lambda x, p: f"{x/1000:,.0f}")
    _style(ax); ax2.spines["top"].set_visible(False)
    plt.setp(ax.get_xticklabels(), rotation=30, ha="right", fontsize=8.5)
    return _buf(fig)


def chart_fcf(m):
    fig, ax = plt.subplots(figsize=(10.2, 4.0))
    yrs = [r["yr"] for r in m["proj"]["Base"]]
    for name, col, lw in (("Bull", GREEN, 2.2), ("Base", MID, 2.8), ("Bear", RED, 2.2)):
        vals = [r["fcff"] for r in m["proj"][name]]
        ax.plot(yrs, vals, color=col, lw=lw, marker="o", ms=5, label=name)
        ax.annotate(f"₹{vals[-1]/1000:.1f}K Cr", (4.12, vals[-1]), color=col,
                    fontsize=9, fontweight="bold", va="center")
    ax.fill_between(yrs, [r["fcff"] for r in m["proj"]["Bear"]],
                    [r["fcff"] for r in m["proj"]["Bull"]], color=MID, alpha=0.08)
    ax.axhline(0, color="#9CA3AF", lw=0.9)
    ax.set_ylabel("Free Cash Flow to Firm (₹ Cr)")
    ax.set_title("FCFF Trajectory — Bear / Base / Bull (5-year forecast)")
    ax.legend(loc="best", frameon=False, fontsize=9)
    ax.set_xlim(-0.3, 5.2)
    _style(ax)
    return _buf(fig)


def chart_sensitivity(m):
    v = m["val"]
    if not v.get("grid"):
        return None
    arr = np.array([[x if x is not None else np.nan for x in row] for row in v["grid"]])
    fig, ax = plt.subplots(figsize=(8.8, 4.0))
    im = ax.imshow(arr, cmap="RdYlGn", aspect="auto",
                   vmin=np.nanmin(arr) - (np.nanmax(arr) - np.nanmin(arr)) * 0.15,
                   vmax=np.nanmax(arr) + (np.nanmax(arr) - np.nanmin(arr)) * 0.15)
    xlabels = [f"{x:.1f}" for x in v["tgs"]]
    ylabels = [f"{x:.1f}" for x in v["waccs"]]
    ax.set_xticks(range(len(xlabels))); ax.set_xticklabels(xlabels)
    ax.set_yticks(range(len(ylabels))); ax.set_yticklabels(ylabels)
    ax.set_xlabel(v.get("grid_x", "Terminal growth (%)"))
    ax.set_ylabel(v.get("grid_y", "WACC (%)"))
    for i in range(arr.shape[0]):
        for j in range(arr.shape[1]):
            if not np.isnan(arr[i, j]):
                ax.text(j, i, f"₹{arr[i, j]:,.0f}", ha="center", va="center",
                        fontsize=9, fontweight="bold", color=NAVY)
    ax.add_patch(plt.Rectangle((2 - 0.5, 2 - 0.5), 1, 1, fill=False, edgecolor=NAVY, lw=2.4))
    ax.set_title("Valuation Sensitivity — Implied Share Price (₹)")
    ax.grid(False)
    fig.colorbar(im, ax=ax, shrink=0.85)
    return _buf(fig)
