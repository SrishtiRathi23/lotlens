"""Draws docs/architecture.png (PRD 11): sources -> offline build -> backend <-> frontend.
Run: python ml/draw_architecture.py"""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "docs" / "architecture.png"

# LotLens "Daylight Lot" tokens (light theme, no blues)
CANVAS, SURFACE, LINE = "#f4f3ef", "#fbfaf8", "#e4e0d8"
INK, INK2, ASPHALT, AMBER, COPPER, OLIVE = "#1d1c1a", "#5c5850", "#2b2a27", "#e39b12", "#b5652b", "#7a8a3a"

COLUMNS = [
    ("Sources", COPPER, [
        ("Cars.com US listings", "real · 1.6M with VINs · CC BY 4.0"),
        ("Rebrowser CarGurus sample", "real · calibration only · CC BY-NC 4.0"),
        ("NHTSA vPIC", "real · VIN decode, cached"),
        ("US Census ZCTA gazetteer", "real · ZIP to latitude/longitude"),
        ("Simulator (seed 42)", "simulated · lot dates + shoppers"),
    ]),
    ("Offline build (ml/)", OLIVE, [
        ("build_dataset.py", "regional lot, peers, VIN features"),
        ("simulate.py", "dates, funnel, planted causes"),
        ("train.py", "Weibull AFT vs 3 baselines"),
        ("export_app_db.py", "compact DB + self-check"),
        ("evaluate.py", "every number the jury sees"),
        ("lotlens_app.db + results.json", "committed · read-only at runtime"),
    ]),
    ("Backend (FastAPI)", AMBER, [
        ("Diagnoser", "expected days + 5 journey steps"),
        ("Evidence checks", "listing, photos, price position"),
        ("Confidence + verdict", "earliest failing step wins"),
        ("REST API /api", "runtime copy of the DB for edits"),
        ("Fix drafts + chat", "cache, then Gemini, then template"),
        ("Gemini API", "optional, cached"),
    ]),
    ("Frontend (React)", ASPHALT, [
        ("Lot overview", "3D lot + KPI tiles"),
        ("Late-car list", "filters, sorted by cost"),
        ("Diagnosis card", "staircase, evidence, fixes"),
        ("Edit drawer", "change the listing, re-diagnose"),
        ("Evaluation page", "measured results + provenance"),
    ]),
]

X0, COL_W, GAP = 3.0, 25.0, 5.0
PANEL_BOTTOM, PANEL_TOP = 6.0, 60.0
ITEM_TOP, ITEM_H, ITEM_GAP = 53.5, 6.0, 1.6


def box(ax, x, y, w, h, face, edge, dashed=False):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.1", linewidth=1.1,
                                facecolor=face, edgecolor=edge, linestyle=(0, (4, 3)) if dashed else "-"))


def arrow(ax, start, end, both=False, colour=INK2, width=1.6):
    ax.add_patch(FancyArrowPatch(start, end, arrowstyle="<|-|>" if both else "-|>", mutation_scale=14,
                                 color=colour, linewidth=width, shrinkA=0, shrinkB=0))


def main() -> None:
    fig = plt.figure(figsize=(12, 6.75), dpi=150, facecolor=CANVAS)
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, 120)
    ax.set_ylim(0, 67.5)
    ax.axis("off")
    ax.text(3, 64, "LotLens architecture", fontsize=15, fontweight="bold", color=INK, va="center")
    ax.text(117, 64, "Explain before you discount", fontsize=9.5, color=INK2, va="center", ha="right", style="italic")

    for c, (title, accent, items) in enumerate(COLUMNS):
        x = X0 + c * (COL_W + GAP)
        box(ax, x, PANEL_BOTTOM, COL_W, PANEL_TOP - PANEL_BOTTOM, SURFACE, LINE)
        ax.add_patch(FancyBboxPatch((x + 1.2, PANEL_TOP - 3.6), 1.4, 1.4, boxstyle="round,pad=0,rounding_size=0.3",
                                    facecolor=accent, edgecolor="none"))
        ax.text(x + 3.4, PANEL_TOP - 2.9, title, fontsize=10, fontweight="bold", color=INK, va="center")
        for i, (name, sub) in enumerate(items):
            y = ITEM_TOP - i * (ITEM_H + ITEM_GAP) - ITEM_H
            is_db = name.startswith("lotlens_app.db")
            optional = name == "Gemini API"
            face = ASPHALT if is_db else "#ffffff"
            edge = ASPHALT if is_db else (INK2 if optional else LINE)
            box(ax, x + 1.2, y, COL_W - 2.4, ITEM_H, face, edge, dashed=optional)
            ax.text(x + 2.4, y + ITEM_H * 0.64, name, fontsize=8, fontweight="bold",
                    color="#ffffff" if is_db else INK, va="center")
            ax.text(x + 2.4, y + ITEM_H * 0.28, sub, fontsize=6.8, color="#e8e4dc" if is_db else INK2, va="center")
            if c == 1 and i < len(items) - 1:       # the build runs top to bottom
                arrow(ax, (x + COL_W / 2, y), (x + COL_W / 2, y - ITEM_GAP), width=1.0)
            if optional:                            # LLM service -> Gemini, optional at runtime
                prev_y = y + ITEM_H + ITEM_GAP
                ax.add_patch(FancyArrowPatch((x + COL_W - 4, prev_y), (x + COL_W - 4, y + ITEM_H), arrowstyle="-|>",
                                             mutation_scale=11, color=INK2, linewidth=1.0, linestyle=(0, (3, 2))))

    mid = (PANEL_BOTTOM + PANEL_TOP) / 2
    for c in range(3):
        left = X0 + c * (COL_W + GAP) + COL_W + 0.4
        arrow(ax, (left, mid), (left + GAP - 0.8, mid), both=(c == 2), colour=INK)
    ax.text(3, 2.6, "Dashed = optional at runtime. The deployed app only reads lotlens_app.db and evaluation_results.json; "
                    "it never retrains during the demo. Simulated values are badged in the UI.",
            fontsize=7.6, color=INK2, va="center")
    OUT.parent.mkdir(exist_ok=True)
    fig.savefig(OUT, facecolor=CANVAS)
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
