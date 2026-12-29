"""Prévision de consommation par produit et quantité à commander.

Modèle direct : une ligne = (produit, jour d'origine, horizon). On prédit la consommation
rapportée au niveau récent du produit, ce qui permet un seul modèle pour la farine (40 kg/j)
et les amandes (100 g/j).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from math import ceil

import numpy as np
import pandas as pd

HORIZON = 14
FEATURES = ["h", "dow", "doy_sin", "doy_cos", "summer", "holiday", "eve", "same_dow_4", "last_dow", "trend",
            "ly_ratio", "pid"]


def french_holidays(year: int) -> set[date]:
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (a + 11 * h) // 319
    r = (2 * e + 2 * i - k - h + m + 32) % 7
    month = (h - m + r + 90) // 25
    easter = date(year, month, (h - m + r + month + 19) % 32)
    fixed = [(1, 1), (5, 1), (5, 8), (7, 14), (8, 15), (11, 1), (11, 11), (12, 25)]
    return {date(year, *f) for f in fixed} | {easter + timedelta(n) for n in (0, 1, 39, 50)}


_HOL = set().union(*(french_holidays(y) for y in range(2019, 2032)))


def _calendar(day: pd.Timestamp) -> tuple:
    d = day.date()
    angle = 2 * np.pi * day.day_of_year / 365.25
    return (day.weekday(), np.sin(angle), np.cos(angle), int(day.month in (7, 8)),
            int(d in _HOL), int(d + timedelta(1) in _HOL))


def make_rows(usage: pd.DataFrame, origins, horizon: int = HORIZON, open_days: pd.Series | None = None) -> pd.DataFrame:
    """usage : index = tous les jours, colonnes = produits, NaN = fermé.

    Tout ce qui est lu est strictement antérieur ou égal au jour d'origine.
    """
    values, index = usage.to_numpy(dtype=float), usage.index
    pos = {d: i for i, d in enumerate(index)}
    rows = []
    for origin in origins:
        o = pos[origin]
        if o < 34:
            continue
        past = values[: o + 1]
        level = np.nanmean(past[-28:], axis=0)
        week = np.nanmean(past[-7:], axis=0) if np.isfinite(past[-7:, 0]).any() else level
        for h in range(1, horizon + 1):
            target = origin + pd.Timedelta(days=h)
            t = o + h
            if open_days is not None and not open_days.get(target, True):
                continue
            cal = _calendar(target)
            back = [i for i in range(t - 7 * ceil(h / 7), -1, -7)][:4]
            same = past[back]
            seen = np.isfinite(same).any(axis=0)
            same_mean = np.where(seen, np.nanmean(np.where(np.isfinite(same), same, np.nan), axis=0) if seen.any() else level, level)
            last = np.where(np.isfinite(same[0]), same[0], same_mean)
            # Même période l'an dernier : le niveau autour de la cible / le niveau autour de l'origine.
            ly = np.full(values.shape[1], np.nan)
            if t - 364 - 3 >= 0 and o - 364 - 27 >= 0:
                base = np.nanmean(values[o - 391: o - 363], axis=0)
                ly = np.nanmean(values[t - 367: t - 360], axis=0) / np.where(base > 0, base, np.nan)
            for p, key in enumerate(usage.columns):
                if not level[p] > 0:
                    continue
                y = values[t, p] / level[p] if t < len(values) else np.nan
                rows.append((key, origin, target, level[p], y, h, *cal, same_mean[p] / level[p],
                             last[p] / level[p], week[p] / level[p], ly[p], p))
    return pd.DataFrame(rows, columns=["product", "origin", "target", "level", "y", *FEATURES])


@dataclass
class Forecaster:
    """LightGBM : la médiane pour l'affichage, plus l'erreur observée pour la marge de sécurité."""
    model: object = None

    def fit(self, rows: pd.DataFrame) -> "Forecaster":
        import lightgbm as lgb
        train = rows.dropna(subset=["y"])
        self.model = lgb.LGBMRegressor(objective="l1", n_estimators=350, learning_rate=0.04, num_leaves=15,
                                       min_child_samples=80, subsample=0.8, subsample_freq=1,
                                       colsample_bytree=0.8, reg_lambda=5, random_state=7, verbose=-1)
        self.model.fit(train[FEATURES], train["y"])
        return self

    def predict(self, rows: pd.DataFrame) -> np.ndarray:
        return np.clip(self.model.predict(rows[FEATURES]), 0, None) * rows["level"].to_numpy()


def weekday_mean(rows: pd.DataFrame) -> np.ndarray:
    return (rows["same_dow_4"] * rows["level"]).to_numpy()


def last_week(rows: pd.DataFrame) -> np.ndarray:
    return (rows["last_dow"] * rows["level"]).to_numpy()


def next_delivery(today: date, lead_days: int, order_weekdays: tuple) -> tuple[date, date]:
    """(livraison si je commande aujourd'hui, livraison d'après). C'est l'intervalle à couvrir."""
    following = today + timedelta(1)
    while following.weekday() not in order_weekdays:
        following += timedelta(1)
    return today + timedelta(lead_days), following + timedelta(lead_days)


def demand_sigma(history: list[tuple[float, float]], need: float, days: int) -> float:
    """Écart-type attendu sur la demande cumulée, d'après les 28 derniers (réel, prévu à J+1).

    L'erreur est rapportée à la somme prévue, pas jour par jour : un produit presque
    à l'arrêt (fraises en hiver) donnerait sinon des ratios infinis.
    """
    recent = history[-28:]
    total = sum(p for _, p in recent)
    rel = 0.25
    if len(recent) >= 10 and total > 0:
        rel = min(1.25 * sum(abs(a - p) for a, p in recent) / total, 1.0)
    # Les erreurs de jours voisins se ressemblent : facteur 1,5 par rapport à l'indépendance.
    return 1.5 * rel * need / max(days, 1) ** 0.5


def order_quantity(on_hand: float, on_order: float, demand_until_next: float, sigma: float,
                   pack: float, z: float = 1.65, max_useful: float | None = None) -> tuple[float, float]:
    """Quantité arrondie au conditionnement et marge de sécurité utilisée.

    max_useful plafonne le stock visé à ce qui sera consommé avant la date limite.
    """
    safety = z * sigma
    target = demand_until_next + safety
    if max_useful is not None:
        target = min(target, max(max_useful, demand_until_next))
    missing = target - on_hand - on_order
    if missing <= 0:
        return 0.0, safety
    return round(ceil(missing / pack - 1e-9) * pack, 3), safety
