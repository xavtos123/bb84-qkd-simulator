#!/usr/bin/env python3
"""Build README-ready PNG charts from one bb84sim satellite pass CSV.

Uses only the rows and columns in the source file. Does not interpolate
extra points or invent values. Connecting the five recorded samples with
line segments is for readability; every marker is a real row.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CSV = REPO_ROOT / "results" / "satellite_pass.csv"
DEFAULT_OUT = REPO_ROOT / "docs" / "img" / "bb84_satellite_pass.png"
SOURCE_LINE = "Source: bb84sim satellite, commit 9004c4a, results/satellite_pass.csv"
CAPTION = "Simulated, single illustrative pass; infinite-key bounds; not mission data."
GITHUB_RAW = (
    "https://raw.githubusercontent.com/xavtos123/bb84-qkd-simulator/"
    "9004c4abc9bc8841baa2f427f3e1b64f9d8dbecb/results/satellite_pass.csv"
)

# Colorblind-safe (Paul Tol bright), dark ink on white for GitHub light/dark.
C_ETA = "#0077BB"
C_QBER = "#EE7733"
C_THRESH = "#CC3311"
C_ASYM = "#009988"
C_DECOY = "#AA3377"
C_INK = "#222222"
C_MUTED = "#555555"
C_GRID = "#E0E0E0"
C_VLINE = "#B0B0B0"
ABORT_THRESHOLD_PCT = 11.0

REQUIRED_COLUMNS = (
    "time_from_closest_approach_s",
    "elevation_deg",
    "eta_system",
    "qber_model",
    "asymptotic_rate_per_pulse",
    "decoy_asymptotic_rate_per_pulse",
    "final_key_length",
    "abort_reason",
)


def load_csv(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(
            f"CSV not found at {path}. Fetch it with:\n  curl -fsSL {GITHUB_RAW} -o {path}"
        )
    df = pd.read_csv(path)
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(
            f"CSV is missing required columns: {missing}. Found: {list(df.columns)}"
        )
    if len(df) == 0:
        raise ValueError("CSV has no data rows.")
    return df


def style_axes(ax: plt.Axes) -> None:
    ax.set_facecolor("white")
    ax.grid(True, which="major", color=C_GRID, linewidth=0.7, linestyle="-")
    ax.grid(True, which="minor", color="#F0F0F0", linewidth=0.5, linestyle="-")
    ax.tick_params(colors=C_INK, labelsize=10, length=4, width=0.8)
    for spine in ax.spines.values():
        spine.set_color(C_INK)
        spine.set_linewidth(0.8)
    ax.set_axisbelow(True)


def format_elevation(elev: float) -> str:
    if np.isclose(elev, round(elev), atol=1e-9, rtol=0):
        return f"{elev:.0f}°"
    return f"{elev:.2f}°"


def format_key_length(value) -> str:
    number = int(value) if float(value) == int(value) else value
    return f"final_key_length = {number}"


def save_rgb_png(fig: plt.Figure, out_path: Path, dpi: int = 160) -> None:
    """Write an opaque RGB PNG (safer in GitHub READMEs than RGBA)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(
        out_path,
        dpi=dpi,
        facecolor="white",
        edgecolor="none",
        transparent=False,
    )
    with Image.open(out_path) as image:
        if image.mode == "RGB":
            return
        rgb = Image.new("RGB", image.size, (255, 255, 255))
        if image.mode == "RGBA":
            rgb.paste(image, mask=image.split()[-1])
        else:
            rgb.paste(image.convert("RGB"))
        rgb.save(out_path, format="PNG", dpi=(dpi, dpi))


def plot_figure(df: pd.DataFrame, out_path: Path) -> Path:
    t = df["time_from_closest_approach_s"].to_numpy(dtype=float)
    elev = df["elevation_deg"].to_numpy(dtype=float)
    eta = df["eta_system"].to_numpy(dtype=float)
    qber_pct = df["qber_model"].to_numpy(dtype=float) * 100.0
    asym = df["asymptotic_rate_per_pulse"].to_numpy(dtype=float)
    decoy = df["decoy_asymptotic_rate_per_pulse"].to_numpy(dtype=float)
    key_len = df["final_key_length"].to_numpy()
    reasons = df["abort_reason"].astype(str)
    aborted = reasons.ne("none").to_numpy()
    ok = ~aborted

    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["DejaVu Sans", "Liberation Sans", "Arial", "Helvetica"],
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.facecolor": "white",
            "savefig.edgecolor": "none",
            "text.color": C_INK,
            "axes.labelcolor": C_INK,
            "axes.edgecolor": C_INK,
            "xtick.color": C_INK,
            "ytick.color": C_INK,
        }
    )

    # 10 in × 160 dpi = 1600 px wide. Extra height reserved for caption.
    fig, (ax_a, ax_b) = plt.subplots(
        2,
        1,
        figsize=(10.0, 9.25),
        dpi=160,
        sharex=True,
        gridspec_kw={"height_ratios": [1.08, 1.0]},
    )
    fig.patch.set_facecolor("white")
    fig.subplots_adjust(left=0.11, right=0.895, top=0.90, bottom=0.145, hspace=0.38)

    # ----- Panel A: eta_system (log) + qber_model (%) -----
    ax_a.plot(t, eta, color=C_ETA, linewidth=1.8, zorder=3)
    ax_a.scatter(
        t[ok],
        eta[ok],
        s=64,
        color=C_ETA,
        marker="o",
        edgecolors="white",
        linewidths=0.6,
        zorder=5,
        label=r"System transmittance $\eta_{\mathrm{system}}$",
    )
    ax_a.scatter(
        t[aborted],
        eta[aborted],
        s=86,
        color=C_ETA,
        marker="X",
        linewidths=1.6,
        zorder=6,
        label="Aborted sample (abort_reason ≠ 'none')",
    )
    ax_a.set_yscale("log")
    ax_a.set_ylabel(r"System transmittance $\eta_{\mathrm{system}}$", color=C_ETA, fontsize=11)
    # Padding around the recorded range ~1.78e-3 to 2.33e-2. Upper bound is
    # set so the 10^-2 tick does not sit on top of the 11% QBER line.
    ax_a.set_ylim(8.0e-4, 8.0e-2)
    style_axes(ax_a)
    ax_a.tick_params(axis="y", colors=C_ETA)
    ax_a.spines["left"].set_color(C_ETA)

    ax_q = ax_a.twinx()
    ax_q.plot(t, qber_pct, color=C_QBER, linewidth=1.8, zorder=3)
    ax_q.scatter(
        t[ok],
        qber_pct[ok],
        s=64,
        color=C_QBER,
        marker="o",
        edgecolors="white",
        linewidths=0.6,
        zorder=5,
        label="Model QBER",
    )
    ax_q.scatter(
        t[aborted],
        qber_pct[aborted],
        s=86,
        color=C_QBER,
        marker="X",
        linewidths=1.6,
        zorder=6,
    )
    ax_q.axhline(
        ABORT_THRESHOLD_PCT,
        color=C_THRESH,
        linestyle="--",
        linewidth=1.4,
        zorder=2,
        label="11% abort threshold",
    )
    ax_q.text(
        t.max() - 6,
        ABORT_THRESHOLD_PCT + 0.45,
        "11% abort threshold",
        color=C_THRESH,
        fontsize=8.5,
        ha="right",
        va="bottom",
        fontweight="medium",
        zorder=7,
    )
    ax_q.set_ylabel("Model QBER (%)", color=C_QBER, fontsize=11)
    ax_q.set_ylim(0.0, 17.0)
    ax_q.tick_params(axis="y", colors=C_QBER, labelsize=10, length=4, width=0.8)
    ax_q.spines["right"].set_color(C_QBER)
    ax_q.spines["right"].set_linewidth(0.8)
    ax_q.spines["left"].set_visible(False)
    ax_q.spines["top"].set_visible(False)
    ax_q.spines["bottom"].set_visible(False)
    ax_q.set_axisbelow(True)

    # Closest approach guide (t = 0 in the file).
    ax_a.axvline(0.0, color=C_VLINE, linestyle=":", linewidth=1.1, zorder=1)
    ax_b.axvline(0.0, color=C_VLINE, linestyle=":", linewidth=1.1, zorder=1)

    # Elevation at each sample, labeled above the frame. Elevation is not the
    # x-axis because inbound and outbound samples share the same elevations.
    for ti, ei in zip(t, elev):
        ax_a.text(
            ti,
            1.015,
            format_elevation(ei),
            transform=ax_a.get_xaxis_transform(),
            ha="center",
            va="bottom",
            fontsize=7.5,
            color=C_MUTED,
            clip_on=False,
        )
    ax_a.text(
        -0.01,
        1.015,
        "elevation",
        transform=ax_a.transAxes,
        ha="right",
        va="bottom",
        fontsize=7.5,
        color=C_MUTED,
        clip_on=False,
    )

    # Abort-reason annotations on Panel A, using the exact CSV strings.
    # Manual offsets keep the three labels inside the axes and off the traces.
    abort_offsets = {
        0: (16, 12),
        3: (28, -10),
        4: (-14, 12),
    }
    abort_align = {0: "left", 3: "left", 4: "right"}
    abort_valign = {0: "bottom", 3: "center", 4: "bottom"}
    for i, (ti, qi, reason) in enumerate(zip(t, qber_pct, reasons)):
        if reason == "none":
            continue
        dx, dy = abort_offsets.get(i, (10, 12))
        ax_q.annotate(
            reason,
            xy=(ti, qi),
            xytext=(dx, dy),
            textcoords="offset points",
            fontsize=7.5,
            color=C_INK,
            ha=abort_align.get(i, "left"),
            va=abort_valign.get(i, "bottom"),
            arrowprops={"arrowstyle": "-", "color": C_INK, "lw": 0.7},
            bbox={
                "boxstyle": "round,pad=0.22",
                "facecolor": "white",
                "edgecolor": "#CCCCCC",
                "linewidth": 0.6,
            },
            zorder=8,
        )

    ax_a.set_title("A", loc="left", fontsize=13, fontweight="bold", pad=20)
    handles_a, labels_a = ax_a.get_legend_handles_labels()
    handles_q, labels_q = ax_q.get_legend_handles_labels()
    # Place the legend between the panels so it does not cover traces.
    ax_a.legend(
        handles_a + handles_q,
        labels_a + labels_q,
        loc="upper center",
        bbox_to_anchor=(0.5, -0.055),
        ncol=2,
        fontsize=8.0,
        frameon=True,
        fancybox=False,
        edgecolor="#DDDDDD",
        framealpha=1.0,
        borderpad=0.45,
        handletextpad=0.5,
        columnspacing=1.2,
    )

    # ----- Panel B: asymptotic vs decoy_asymptotic rate per pulse -----
    # Linear y-axis: several recorded rates are exactly 0, and the nonzero
    # values do not span orders of magnitude, so a log axis would hide those
    # zeros or require a misleading workaround.
    ax_b.plot(t, asym, color=C_ASYM, linewidth=1.8, zorder=3)
    ax_b.scatter(
        t[ok],
        asym[ok],
        s=64,
        color=C_ASYM,
        marker="o",
        edgecolors="white",
        linewidths=0.6,
        zorder=5,
        label="Asymptotic rate per pulse",
    )
    ax_b.scatter(
        t[aborted],
        asym[aborted],
        s=86,
        color=C_ASYM,
        marker="X",
        linewidths=1.6,
        zorder=6,
        label="Aborted sample (abort_reason ≠ 'none')",
    )
    ax_b.plot(t, decoy, color=C_DECOY, linewidth=1.8, zorder=3)
    ax_b.scatter(
        t[ok],
        decoy[ok],
        s=58,
        color=C_DECOY,
        marker="s",
        edgecolors="white",
        linewidths=0.6,
        zorder=5,
        label="Decoy asymptotic rate per pulse",
    )
    ax_b.scatter(
        t[aborted],
        decoy[aborted],
        s=80,
        color=C_DECOY,
        marker="X",
        linewidths=1.6,
        zorder=6,
    )
    ax_b.set_ylabel("Key rate per pulse", fontsize=11)
    ax_b.set_xlabel("Time from closest approach (s)", fontsize=11)
    ax_b.set_ylim(-0.00035, 0.0106)
    style_axes(ax_b)

    # final_key_length at every sample, including exact zeros from the file.
    # Labels are anchored to the asymptotic-rate marker for that sample.
    key_offsets = {
        0: (10, 9),
        1: (14, 8),
        2: (0, 10),
        3: (12, 8),
        4: (-10, 9),
    }
    key_align = {0: "left", 1: "left", 2: "center", 3: "left", 4: "right"}
    for i, (ti, ai, k) in enumerate(zip(t, asym, key_len)):
        dx, dy = key_offsets[i]
        ax_b.annotate(
            format_key_length(k),
            xy=(ti, ai),
            xytext=(dx, dy),
            textcoords="offset points",
            fontsize=7.5,
            color=C_MUTED,
            ha=key_align[i],
            va="bottom",
            zorder=8,
        )

    ax_b.set_title("B", loc="left", fontsize=13, fontweight="bold", pad=8)
    ax_b.legend(
        loc="upper left",
        fontsize=8.0,
        frameon=True,
        fancybox=False,
        edgecolor="#DDDDDD",
        framealpha=0.96,
        borderpad=0.45,
        handletextpad=0.5,
    )

    t_pad = 28.0
    ax_b.set_xlim(t.min() - t_pad, t.max() + t_pad)

    fig.text(
        0.5,
        0.055,
        CAPTION,
        ha="center",
        va="center",
        fontsize=9.0,
        color=C_INK,
    )
    fig.text(
        0.5,
        0.028,
        SOURCE_LINE,
        ha="center",
        va="center",
        fontsize=7.5,
        color=C_MUTED,
    )

    save_rgb_png(fig, out_path, dpi=160)
    plt.close(fig)
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV, help="Input satellite_pass.csv")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Output PNG path")
    args = parser.parse_args(argv)

    df = load_csv(args.csv)
    out = plot_figure(df, args.out)
    print(f"Wrote {out}")
    print(f"rows={len(df)} columns={list(df.columns)}")
    print("x-axis: time_from_closest_approach_s")
    index_col = "sample_index" if "sample_index" in df.columns else None
    for i, row in df.iterrows():
        sample = int(row[index_col]) if index_col else i
        print(
            f"  sample {sample}: "
            f"t={row['time_from_closest_approach_s']} s, "
            f"elev={row['elevation_deg']} deg, "
            f"abort_reason={row['abort_reason']!r}, "
            f"final_key_length={row['final_key_length']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
