"""Draw the README's charts from the published results.

    pip install -e ".[figures]"
    python scripts/figures.py
"""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

ROOT = Path(__file__).parents[1]
OUT = ROOT / "docs" / "images"
INK, INK_2, RULE = "#1b2a36", "#51616d", "#d3dbde"
BETTER, WORSE = "#1b5fae", "#b5302f"
QUESTIONS = {
    "metro": "A new metro station",
    "school": "Another school start",
    "service": "A new service centre",
    "waiting": "Same buses, less waiting",
    "closure": "A closed bridge",
}

INSTALLED = {font.name for font in font_manager.fontManager.ttflist}
FONTS = ("Inter", "Liberation Sans", "Arial", "Helvetica", "DejaVu Sans")

plt.rcParams.update({
    "font.family": next(name for name in FONTS if name in INSTALLED),
    "font.size": 12, "text.color": INK, "axes.edgecolor": RULE, "axes.labelcolor": INK_2,
    "xtick.color": INK_2, "ytick.color": INK, "savefig.dpi": 200, "savefig.facecolor": "white",
})


def signed(value: float, digits: int = 1) -> str:
    if round(value, digits) == 0:
        return f"{0:.{digits}f}"
    return f"{value:+.{digits}f}".replace("-", "\N{MINUS SIGN}")


def bare(ax) -> None:
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(length=0)


def effects() -> None:
    study = json.loads((ROOT / "results/study.json").read_text("utf-8"))
    rows: list[tuple[str, dict | None]] = []
    for key, title in QUESTIONS.items():
        rows.append((title, None))
        rows += [(c["title"]["en"], c["change"]["scalars"]["person_cost"])
                 for c in study["cases"] if c["question"] == key]
    fig, ax = plt.subplots(figsize=(10, 7.4))
    y = 0.0
    for label, change in rows:
        if change is None:
            y += 0.45
            ax.text(-9.6, y, label, weight="bold", va="center")
        else:
            clear = change["high"] < 0 or change["low"] > 0
            color = INK_2 if not clear else BETTER if change["mean"] < 0 else WORSE
            ax.plot([0, change["mean"]], [y, y], color=color, lw=1.4, alpha=0.35, zorder=1)
            ax.plot([change["low"], change["high"]], [y, y], color=color, lw=5, zorder=2,
                    solid_capstyle="round", alpha=0.4)
            ax.plot(change["mean"], y, "o", ms=7, color=color, zorder=3)
            ax.text(-9.35, y, label, va="center", color=INK)
            ax.text(6.9, y, signed(change["mean"]), va="center", ha="right", color=INK)
            ax.text(9.05, y, f"{signed(change['low'])} to {signed(change['high'])}",
                    va="center", ha="right", color=INK_2, fontsize=11)
        y += 1
    ax.axvline(0, color=INK_2, lw=1, zorder=0)
    ax.set(xlim=(-9.7, 9.1), ylim=(y - 0.2, -1.1), yticks=[], xticks=[-4, -2, 0, 2, 4])
    ax.set_xticklabels([signed(t, 0) if t else "0" for t in (-4, -2, 0, 2, 4)])
    ax.spines["bottom"].set_bounds(-4.3, 5.3)
    ax.text(-0.25, -0.75, "easier", ha="right", color=BETTER, weight="bold")
    ax.text(0.25, -0.75, "harder", ha="left", color=WORSE, weight="bold")
    ax.text(6.9, -0.75, "mean", ha="right", color=INK_2, fontsize=11)
    ax.text(9.05, -0.75, "95% interval", ha="right", color=INK_2, fontsize=11)
    bare(ax)
    ax.set_xlabel("Change in travel burden, minutes per person per day (today: "
                  f"{study['baseline']['person_cost']['mean']:.0f})", x=0.545)
    fig.tight_layout()
    fig.savefig(OUT / "effects.png")
    plt.close(fig)


def placebo() -> None:
    data = json.loads((ROOT / "results/placebo.json").read_text("utf-8"))
    panels = [
        ("placebo", "Placebo: nothing changed"),
        ("scenario", "Real change: a new service centre"),
    ]
    rows = [("people", "Count people"), ("areas", "Count areas")]
    reach = 100 * max(data[arm][f"{kind}_{side}"]["high"]
                      for arm, _ in panels for kind, _ in rows for side in ("better", "worse"))
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.3), sharey=True)
    for ax, (arm, title) in zip(axes, panels, strict=True):
        for y, (kind, _) in enumerate(rows):
            for side, direction, color in (("better", -1, BETTER), ("worse", 1, WORSE)):
                v = {k: 100 * x for k, x in data[arm][f"{kind}_{side}"].items()}
                ax.barh(y, direction * v["mean"], height=0.46, color=color, alpha=0.8)
                ax.plot([direction * v["low"], direction * v["high"]], [y, y], color=INK, lw=1.4)
                ax.text(direction * (max(v["high"], v["mean"]) + 1), y, f"{v['mean']:.0f}%",
                        va="center", ha="left" if direction > 0 else "right")
        ax.axvline(0, color=INK_2, lw=1)
        change = data[arm]["average_change"]["mean"]
        ax.set_title(title, loc="left", weight="bold", fontsize=13, pad=26)
        ax.text(0, 1.06, f"Average change: {signed(change, 2)} minutes per person",
                transform=ax.transAxes, color=INK_2)
        ax.set(xlim=(-reach - 9, reach + 9), ylim=(1.75, -0.6), xticks=[],
               yticks=range(len(rows)), yticklabels=[label for _, label in rows])
        ax.text(-1, 1.55, "look better off", ha="right", color=BETTER, weight="bold")
        ax.text(1, 1.55, "look worse off", ha="left", color=WORSE, weight="bold")
        bare(ax)
        ax.spines["bottom"].set_visible(False)
    fig.tight_layout(w_pad=3)
    fig.savefig(OUT / "placebo.png")
    plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    effects()
    placebo()
