#!/usr/bin/env python3
"""BB84 satellite-pass animation.

Data: results/satellite_pass.csv from `bb84sim satellite`, commit 9004c4a (5 samples).
Real values are shown ONLY on the 5 sample frames (held for HOLD_S seconds each).
Between samples the satellite position is interpolated (uniform circular-orbit
motion: earth-central angle linear in time, R=6371 km, h=500 km, both recovered
from the file's geometry) and every such frame is labeled INTERPOLATED; HUD
numbers hold the last real sample and say so.

Beam opacity mapping (log scale): alpha = 0.20 + 0.80 * clip((log10(eta) + 3) / 2, 0, 1)
i.e. eta_system 1e-3 -> 0.20, 1e-1 -> 1.00.
Usage: python3 render_bb84_pass.py   (writes frames/, then run make_video.sh)
"""
import csv, math, os, sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import Circle, Polygon, FancyBboxPatch, Rectangle
from matplotlib.collections import LineCollection

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, os.pardir, os.pardir))
CSV = os.path.join(REPO, "results", "satellite_pass.csv")
FPS = 24
HOLD_S = 2.0      # seconds each real sample is held
MOVE_S = 2.5      # seconds of interpolated motion between samples
W, H, DPI = 12.8, 7.2, 100
R_E = 6371.0      # km
ALT = 500.0       # km (slant range at 90 deg elevation in the file)
ABORT_QBER = 0.11

for f in ["/usr/share/fonts/truetype/sand-box/google/Inter/Inter-VariableFont_opsz,wght.ttf"]:
    if os.path.exists(f):
        font_manager.fontManager.addfont(f)
plt.rcParams["font.family"] = ["Inter", "DejaVu Sans"]

# ---------- data ----------
rows = list(csv.DictReader(open(CSV)))
S = []
for r in rows:
    S.append(dict(
        i=int(r["sample_index"]), t=float(r["time_from_closest_approach_s"]),
        el=float(r["elevation_deg"]), slant=float(r["slant_range_m"]) / 1000.0,
        th=float(r["earth_central_angle_rad"]), eta=float(r["eta_system"]),
        qber=float(r["qber_model"]), key=int(r["final_key_length"]),
        abort=r["abort_reason"].strip()))
N = len(S)

def sat_xy(th):
    return ((R_E + ALT) * math.sin(th), (R_E + ALT) * math.cos(th) - R_E)

def beam_alpha(eta):
    return 0.20 + 0.80 * float(np.clip((math.log10(eta) + 3.0) / 2.0, 0, 1))

# sanity: geometry reproduces file slant/elevation
for s in S:
    x, y = sat_xy(s["th"])
    assert abs(math.hypot(x, y) - s["slant"]) < 0.01, s
# ---------- timeline ----------
timeline = []  # (kind, k, frac)
for k in range(N):
    timeline += [("sample", k, 0.0)] * int(HOLD_S * FPS)
    if k < N - 1:
        n = int(MOVE_S * FPS)
        timeline += [("interp", k, (j + 1) / (n + 1)) for j in range(n)]
# lead-in / tail: hold
timeline = [("sample", 0, 0.0)] * 6 + timeline + [("sample", N - 1, 0.0)] * 12

# ---------- static scene elements ----------
rng = np.random.default_rng(9004)
XL, YL = (-1800, 1800), (-1500, 1592)
stars_x = rng.uniform(*XL, 420); stars_y = rng.uniform(-300, YL[1], 420)
stars_s = rng.power(0.25, 420) * 0.04 + 0.2
stars_s = rng.uniform(0.2, 4.5, 420) ** 1.3 * 0.5
stars_a = rng.uniform(0.25, 0.95, 420)

BG = "#04070f"; TEAL = "#2fd4c4"; RED = "#ff4d5e"; GRAY = "#8a94a6"; TXT = "#e8eef7"

def draw_scene(ax, sx, sy, beam_state, frame_no):
    ax.set_facecolor(BG); ax.set_xlim(*XL); ax.set_ylim(*YL); ax.set_aspect("equal")
    ax.axis("off")
    # stars (hidden behind earth later)
    ax.scatter(stars_x, stars_y, s=stars_s, c="white", alpha=stars_a, lw=0, zorder=1)
    # atmosphere glow rings
    for d, a in [(160, 0.05), (110, 0.07), (70, 0.10), (35, 0.16), (12, 0.25)]:
        ax.add_patch(Circle((0, -R_E), R_E + d, color="#3aa0ff", alpha=a, lw=0, zorder=2))
    # earth with radial-ish shading (concentric circles)
    cols = plt.get_cmap("Blues_r")
    for j, d in enumerate(np.linspace(0, 600, 14)):
        c = matplotlib.colors.to_rgb("#0b2a4a")
        c2 = matplotlib.colors.to_rgb("#1c5d8f")
        f = 1 - j / 13
        col = tuple(c[m] * f + c2[m] * (1 - f) for m in range(3))
        ax.add_patch(Circle((0, -R_E), R_E - d, color=col, lw=0, zorder=3))
    ax.add_patch(Circle((0, -R_E), R_E, fill=False, ec="#7fd0ff", lw=1.2, alpha=0.8, zorder=4))
    # orbit track
    th = np.linspace(-0.32, 0.32, 300)
    ox = (R_E + ALT) * np.sin(th); oy = (R_E + ALT) * np.cos(th) - R_E
    ax.plot(ox, oy, ls=(0, (4, 6)), color="#9fb3cc", lw=0.9, alpha=0.55, zorder=4)
    # sample markers on orbit
    for s in S:
        x, y = sat_xy(s["th"])
        c = RED if s["abort"] != "none" else TEAL
        ax.plot(x, y, "o", ms=5, mfc=BG, mec=c, mew=1.4, zorder=5)
        ax.text(x, y + 95, f"s{s['i']}", color=c, fontsize=8, ha="center", zorder=5)
    # local horizon line (10 deg elevation guide not drawn; horizon only)
    ax.plot([-900, 900], [0, 0], color="#5b7a99", lw=0.6, alpha=0.5, zorder=4)
    # beam
    if beam_state is not None:
        alpha, color, held = beam_state
        dx, dy = sx, sy; L = math.hypot(dx, dy); nx, ny = -dy / L, dx / L
        for wid, af in [(70, 0.10), (40, 0.22), (18, 0.5), (6, 1.0)]:
            poly = [(sx + nx * wid * 0.25, sy + ny * wid * 0.25), (sx - nx * wid * 0.25, sy - ny * wid * 0.25),
                    (-nx * wid, -ny * wid), (nx * wid, ny * wid)]
            ax.add_patch(Polygon(poly, closed=True, color=color, alpha=alpha * af, lw=0, zorder=6))
        # illustrative photon dots moving down the beam (not data)
        ph = (np.arange(8) / 8 + frame_no * 0.035) % 1.0
        ax.scatter(sx * (1 - ph), sy * (1 - ph), s=16, c="white", alpha=alpha * 0.9, lw=0, zorder=7)
    # ground station
    ax.add_patch(Polygon([(-38, 0), (38, 0), (0, 55)], color="#cfd8e3", zorder=8))
    ax.add_patch(Circle((0, 62), 22, color="#e8eef7", zorder=8))
    ax.text(0, -95, "Optical ground station", color=TXT, fontsize=9, ha="center", zorder=8)
    # satellite (body + panels, rotated to face ground)
    ang = math.atan2(-sy, -sx)
    SC = 1.7
    def rot(px, py):
        px, py = px * SC, py * SC
        ca, sa = math.cos(ang + math.pi / 2), math.sin(ang + math.pi / 2)
        return (sx + px * ca - py * sa, sy + px * sa + py * ca)
    for side in (-1, 1):
        pan = [rot(side * 40, -16), rot(side * 140, -16), rot(side * 140, 16), rot(side * 40, 16)]
        ax.add_patch(Polygon(pan, color="#2b6fd6", ec="#9cc3ff", lw=0.8, zorder=9))
    body = [rot(-38, -30), rot(38, -30), rot(38, 30), rot(-38, 30)]
    ax.add_patch(Polygon(body, color="#d9a441", ec="#fff1c9", lw=0.8, zorder=10))
    ax.add_patch(Circle(rot(0, -36), 16, color="#ffffff", zorder=10))

def main():
    out = os.path.join(HERE, "frames"); os.makedirs(out, exist_ok=True)
    only = sys.argv[1:]  # optional frame indices
    t_all = [s["t"] for s in S]
    for fi, (kind, k, frac) in enumerate(timeline):
        if only and str(fi) not in only:
            continue
        s = S[k]
        if kind == "sample":
            th = s["th"]; t_now = s["t"]
        else:
            th = S[k]["th"] + frac * (S[k + 1]["th"] - S[k]["th"])
            t_now = S[k]["t"] + frac * (S[k + 1]["t"] - S[k]["t"])
        sx, sy = sat_xy(th)
        aborted = s["abort"] != "none"
        color = RED if aborted else TEAL
        fig = plt.figure(figsize=(W, H), dpi=DPI, facecolor=BG)
        ax = fig.add_axes([0.0, 0.0, 0.655, 1.0])
        draw_scene(ax, sx, sy, (beam_alpha(s["eta"]), color, kind != "sample"), fi)

        # title + status badge
        fig.text(0.02, 0.955, "BB84 QKD  ·  simulated LEO satellite pass", color=TXT, fontsize=17, weight="bold")
        if kind == "sample":
            badge, bc = f"REAL SAMPLE  s{s['i']}", TEAL
        else:
            badge, bc = f"INTERPOLATED  (s{k} → s{k+1}, motion only)", "#ffb347"
        fig.text(0.02, 0.905, badge, color=BG, fontsize=11, weight="bold",
                 bbox=dict(boxstyle="round,pad=0.35", fc=bc, ec="none"))
        if aborted:
            fig.text(0.02, 0.855, f"ABORT: {s['abort']}" + ("  (held from s%d)" % k if kind != "sample" else ""),
                     color="white", fontsize=10.5, weight="bold",
                     bbox=dict(boxstyle="round,pad=0.35", fc=RED, ec="none"))

        # ---------- HUD ----------
        fig.patches.append(FancyBboxPatch((0.655, 0.075), 0.335, 0.86, boxstyle="round,pad=0.005,rounding_size=0.012",
                           transform=fig.transFigure, fc="#0a1220", ec="#1f3550", lw=1.2, alpha=0.95, zorder=-10))
        hx = 0.675
        hdr = ("SAMPLE s%d  (real values)" % s["i"]) if kind == "sample" else ("HOLDING s%d  (last real sample)" % k)
        fig.text(hx, 0.895, hdr, color=bc, fontsize=12, weight="bold")
        lines = [("t from closest approach", f"{s['t']:+.1f} s"),
                 ("Elevation", f"{s['el']:.1f}°"),
                 ("Slant range", f"{s['slant']:,.0f} km"),
                 ("η_system", f"{s['eta']:.2e}"),
                 ("QBER (model)", f"{s['qber']*100:.2f} %"),
                 ("Final key length", f"{s['key']} bits"),
                 ("Abort reason", s["abort"])]
        for j, (a, b) in enumerate(lines):
            yy = 0.855 - j * 0.033
            fig.text(hx, yy, a, color=GRAY, fontsize=10)
            vc = RED if (a == "Abort reason" and aborted) else (TXT if kind == "sample" else "#c9b38a")
            fig.text(0.975, yy, b, color=vc, fontsize=(8.5 if a == "Abort reason" else 10), ha="right", family="DejaVu Sans Mono")
        # QBER chart
        a1 = fig.add_axes([0.70, 0.43, 0.27, 0.15], facecolor="#0a1220")
        ts = np.array(t_all); q = np.array([x["qber"] * 100 for x in S])
        a1.plot(ts, q, color="#4c6a8a", lw=0.8, ls=":")
        a1.scatter(ts, q, c=[RED if x["abort"] != "none" else TEAL for x in S], s=22, zorder=3)
        a1.axhline(ABORT_QBER * 100, color=RED, ls="--", lw=1.1)
        a1.text(ts[0], ABORT_QBER * 100 + 0.6, "11% abort threshold", color=RED, fontsize=7.5)
        a1.set_ylabel("QBER model (%)", color=GRAY, fontsize=8)
        a1.set_ylim(0, 16)
        # key length chart
        a2 = fig.add_axes([0.70, 0.205, 0.27, 0.15], facecolor="#0a1220")
        kl = [x["key"] for x in S]
        a2.bar(ts, kl, width=45, color=[RED if x["abort"] != "none" else TEAL for x in S], alpha=0.85)
        for tt, v in zip(ts, kl):
            a2.text(tt, v + 3, str(v), color=TXT, fontsize=7.5, ha="center")
        a2.set_ylabel("Final key length (bits)", color=GRAY, fontsize=8)
        a2.set_xlabel("Time from closest approach (s)", color=GRAY, fontsize=8)
        a2.set_ylim(0, 125)
        for a in (a1, a2):
            a.set_xlim(-260, 260)
            a.tick_params(colors=GRAY, labelsize=7)
            for sp in a.spines.values(): sp.set_color("#1f3550")
            cur_c = TXT if kind == "sample" else "#ffb347"
            a.axvline(t_now, color=cur_c, lw=0.9, alpha=0.7, ls="-" if kind == "sample" else "--")
        a1.set_xticklabels([])
        fig.text(0.70, 0.595, "Points = the 5 real samples (red = aborted).  Cursor: current time"
                 + ("" if kind == "sample" else " (interpolated)"), color=GRAY, fontsize=7)
        # legend: beam mapping
        lg = fig.add_axes([0.70, 0.095, 0.16, 0.014]); lg.axis("off")
        grad = np.linspace(0, 1, 200)[None, :]
        lg.imshow(grad, aspect="auto", cmap=matplotlib.colors.LinearSegmentedColormap.from_list(
            "b", [(0.18, 0.83, 0.77, 0.2), (0.18, 0.83, 0.77, 1.0)]), extent=(0, 1, 0, 1))
        fig.text(0.70, 0.118, "Beam opacity ∝ log10(η_system): 1e-3 → 1e-1  (red beam = aborted)",
                 color=GRAY, fontsize=7)
        fig.text(0.87, 0.095, "moving dots: illustrative", color=GRAY, fontsize=7)

        # caption + source (always)
        fig.patches.append(Rectangle((0, 0), 0.655, 0.065, transform=fig.transFigure, fc=BG, alpha=0.72, lw=0, zorder=5))
        fig.text(0.02, 0.035, "Simulated, single illustrative pass; not mission data", color=TXT, fontsize=11, weight="bold", zorder=6)
        fig.text(0.02, 0.012, "Source: bb84sim satellite, commit 9004c4a   ·   geometry R_Earth = 6371 km, h = 500 km (from file)",
                 color="#aab4c4", fontsize=8, zorder=6)
        fig.savefig(os.path.join(out, f"f{fi:04d}.png"), dpi=DPI, facecolor=BG)
        plt.close(fig)
    print("frames:", len(timeline))

if __name__ == "__main__":
    main()
