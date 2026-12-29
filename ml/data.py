"""Télécharge les ventes (Kaggle, French bakery daily sales) et les convertit en consommation."""
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from smartstock.catalog import PRODUCTS, RECIPES  # noqa: E402

RAW = ROOT / "data" / "raw" / "Bakery sales.csv"
URL = "https://www.kaggle.com/api/v1/datasets/download/matthieugimbert/french-bakery-daily-sales"


def load_sales() -> pd.DataFrame:
    if not RAW.exists():
        RAW.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(URL) as r:
            zipfile.ZipFile(io.BytesIO(r.read())).extractall(RAW.parent)
    df = pd.read_csv(RAW, usecols=["date", "time", "article", "Quantity"], parse_dates=["date"])
    return df.rename(columns={"Quantity": "qty"})


def daily_usage() -> pd.DataFrame:
    """kg consommés par jour et par produit ; NaN les jours de fermeture."""
    sales = load_sales()
    per_day = sales.pivot_table(index="date", columns="article", values="qty", aggfunc="sum").fillna(0).clip(lower=0)
    out = pd.DataFrame(0.0, index=per_day.index, columns=[p.key for p in PRODUCTS])
    for article, recipe in RECIPES.items():
        for product, grams in recipe.items():
            out[product] += per_day[article] * grams / 1000
    return out.reindex(pd.date_range(out.index.min(), out.index.max(), name="date"))


if __name__ == "__main__":
    u = daily_usage()
    covered = load_sales().query("article in @RECIPES").qty.sum() / load_sales().qty.sum()
    print(u.describe().T[["mean", "max"]].round(2), f"\npart des unités vendues couverte par une recette : {covered:.1%}")
