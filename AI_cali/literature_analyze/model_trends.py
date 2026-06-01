"""
Count papers per year by model category (A–E) from paper_analysis.csv output.
Plot stacked bar chart of percent of studies per year by category.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# -----------------------------------------------------------------------------
# Config (edit these paths)
# -----------------------------------------------------------------------------
INPUT_CSV = Path(r"C:\Users\chenm\Documents\OU_Project\flood_paper\paper_analysis.csv")
OUTPUT_CSV = Path(r"C:\Users\chenm\Documents\OU_Project\flood_paper\model_trends.csv")
OUTPUT_FIG = Path(r"C:\Users\chenm\Documents\OU_Project\flood_paper\model_trends.png")
# Total number of papers (denominator for percent of studies)
TOTAL_PAPERS = 173

CATEGORIES = ["A", "B", "C", "D", "E"]
CATEGORY_LABELS = {
    "A": "P-threshold model",
    "B": "ML/AI model",
    "C": "Physical 1D model",
    "D": "Physical 2D/3D model",
    "E": "Lumped model",
}
# Colors for stacked bars (similar to reference: blue empirical, orange ML, green physical)
CATEGORY_COLORS = {
    "A": "#5B8DEE",   # blue
    "B": "#E8925E",   # orange
    "C": "#7BC67E",   # light green
    "D": "#2E7D32",   # dark green
    "E": "#9E7BBA",   # purple
}
# Optional: vertical lines for time periods (year, label); set to () to disable
PERIOD_MARKERS = (
    (2000, "Pre-2000"),
    (2010, "2000-2010"),
    (2020, "2010-2020"),
    (2025, "2020-2025"),
)


def load_and_clean(df_path: Path) -> pd.DataFrame:
    """Load paper_analysis CSV and keep rows with valid year and category."""
    df = pd.read_csv(df_path, encoding="utf-8")
    if "publishing_year" not in df.columns or "model_category" not in df.columns:
        raise ValueError(
            f"CSV must have columns 'publishing_year' and 'model_category'. Found: {list(df.columns)}"
        )
    # Drop rows with missing year or category; normalize category to uppercase letter
    df = df.dropna(subset=["publishing_year"]).copy()
    df["publishing_year"] = pd.to_numeric(df["publishing_year"], errors="coerce").astype("Int64")
    df = df.dropna(subset=["publishing_year"])
    df["publishing_year"] = df["publishing_year"].astype(int)
    df["model_category"] = df["model_category"].astype(str).str.strip().str.upper()
    df = df[df["model_category"].str.match(r"^[A-E]$", na=False)]
    return df


def count_by_year_and_category(df: pd.DataFrame) -> pd.DataFrame:
    """Count papers per year per category; return table with years as index, A–E as columns."""
    counts = (
        df.groupby(["publishing_year", "model_category"])
        .size()
        .reset_index(name="count")
    )
    pivot = counts.pivot(
        index="publishing_year",
        columns="model_category",
        values="count",
    )
    # Ensure all categories exist as columns (fill missing with 0)
    for c in CATEGORIES:
        if c not in pivot.columns:
            pivot[c] = 0
    pivot = pivot.reindex(columns=CATEGORIES).fillna(0).astype(int)
    pivot["Total"] = pivot.sum(axis=1)
    pivot = pivot.sort_index()
    # Fill missing years (no papers) with 0s
    if not pivot.empty:
        full_years = np.arange(pivot.index.min(), pivot.index.max() + 1, dtype=int)
        pivot = pivot.reindex(full_years).fillna(0).astype(int)
        pivot["Total"] = pivot[CATEGORIES].sum(axis=1)
    return pivot


def plot_trends(trends: pd.DataFrame) -> None:
    """Stacked bar chart: percent of total papers (out of TOTAL_PAPERS) per year by category (A–E)."""
    # Each bar segment = (count / TOTAL_PAPERS) * 100
    total_papers = TOTAL_PAPERS
    pct = trends[CATEGORIES] / total_papers * 100.0
    years = trends.index.values.astype(int)
    n_years = len(years)
    bar_width = 0.8

    fig, ax = plt.subplots(figsize=(12, 5))
    ax.set_ylabel("Percent of studies (%)")
    ax.set_xlabel("Year")
    # Y-axis: max is the highest yearly total as % of total papers (plus margin)
    yearly_total_pct = trends["Total"].values / total_papers * 100.0
    y_max = max(12.0, np.max(yearly_total_pct) * 1.1)
    ax.set_ylim(0, y_max)
    ax.set_xlim(years.min() - 0.5, years.max() + 0.5)

    bottoms = np.zeros(n_years)
    for i, cat in enumerate(CATEGORIES):
        heights = pct[cat].values
        color = CATEGORY_COLORS.get(cat, f"C{i}")
        label = f"{cat}: {CATEGORY_LABELS.get(cat, cat)}"
        ax.bar(
            years,
            heights,
            bar_width,
            bottom=bottoms,
            label=label,
            color=color,
            edgecolor="black",
            linewidth=0.5,
        )
        bottoms = bottoms + heights

    # Thin black line at top of stacked bars (percent of total papers per year)
    ax.plot(years, bottoms, color="black", linewidth=1, zorder=10)

    # Optional period markers (vertical lines + labels)
    if PERIOD_MARKERS:
        for year, label_text in PERIOD_MARKERS:
            if years.min() < year <= years.max():
                ax.axvline(x=year, color="black", linewidth=1.5, linestyle="-", zorder=5)
                ax.text(year, y_max * 0.98, f"  {label_text}", fontsize=7, rotation=90, va="top", ha="left")

    ax.legend(title="Categories", loc="upper left", fontsize=8)
    ax.set_title(f"Model category distribution by year (percent of total papers, n={total_papers})")
    fig.tight_layout()
    OUTPUT_FIG.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(OUTPUT_FIG, dpi=150, bbox_inches="tight")
    plt.close(fig)
    print(f"Plot saved to {OUTPUT_FIG}")


def main() -> None:
    if not INPUT_CSV.exists():
        print(f"ERROR: Input file not found: {INPUT_CSV}")
        return
    print(f"Reading: {INPUT_CSV}")
    df = load_and_clean(INPUT_CSV)
    if df.empty:
        print("No rows with valid publishing_year and model_category (A–E).")
        return
    trends = count_by_year_and_category(df)
    print("\n--- Papers per year by model category (A–E) ---\n")
    print(trends.to_string())
    OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    trends.to_csv(OUTPUT_CSV, encoding="utf-8")
    print(f"\nSaved to {OUTPUT_CSV}")
    plot_trends(trends)


if __name__ == "__main__":
    main()
