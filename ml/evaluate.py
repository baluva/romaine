"""Évalue la prévision puis la politique de commande sur des mois jamais vus.

1. Prévision : chaque mois de test (avril -> septembre 2022), le modèle est réentraîné
   uniquement sur le passé, puis prédit de J+1 à J+7 depuis chaque jour.
2. Commande : on rejoue la cuisine jour par jour avec deux politiques, à fournisseurs égaux.
"""
import json
import warnings

import numpy as np
import pandas as pd

from data import ROOT, daily_usage
from smartstock.catalog import PRODUCTS, SUPPLIER_BY_KEY
from smartstock.forecast import Forecaster, demand_sigma, last_week, make_rows, next_delivery, order_quantity, weekday_mean

warnings.filterwarnings("ignore")
TEST_START, TEST_END = pd.Timestamp("2022-04-01"), pd.Timestamp("2022-09-30")


def wape(y, p):
    return float(np.abs(y - p).sum() / y.sum())


def forecast_all(usage):
    open_days = usage.iloc[:, 0].notna()
    rows = make_rows(usage, usage.index, open_days=open_days)
    parts = []
    for month in pd.date_range(TEST_START, TEST_END, freq="MS"):
        train = rows[rows.target < month]
        test = rows[(rows.origin >= month - pd.Timedelta(days=1)) & (rows.origin < month + pd.offsets.MonthEnd(1))].copy()
        test["lgbm"] = Forecaster().fit(train).predict(test)
        test["mean4"], test["last"] = weekday_mean(test), last_week(test)
        parts.append(test)
    out = pd.concat(parts)
    out["actual"] = out.y * out.level
    return out


def simulate(usage, fc, policy, factor=1.0):
    """Stock par lots (FEFO), livraison le matin, commande le matin avant le service."""
    days = pd.date_range(TEST_START, TEST_END)
    table = {k: g for k, g in fc.groupby("product")}
    res = []
    for p in PRODUCTS:
        s = SUPPLIER_BY_KEY[p.supplier]
        g = table[p.key]
        pred = g.pivot(index="origin", columns="target", values="lgbm")
        before = usage[p.key][: TEST_START - pd.Timedelta(days=1)]
        avg = before.dropna().mean()
        gap = max((next_delivery(d.date(), s.lead_days, s.order_weekdays)[1] - d.date()).days for d in days[:14])
        threshold = factor * avg * gap       # seuil fixe : une période moyenne d'avance
        lots, pipeline = [[threshold, TEST_START + pd.Timedelta(days=p.shelf_life)]], []
        short = waste = held = 0.0
        out_days = 0
        errors = []
        for d in days:
            lots += [[q, d + pd.Timedelta(days=p.shelf_life)] for q, a in pipeline if a == d]
            pipeline = [x for x in pipeline if x[1] > d]
            waste += sum(l[0] for l in lots if l[1] <= d)
            lots = sorted((l for l in lots if l[1] > d), key=lambda l: l[1])
            on_hand, on_order = sum(l[0] for l in lots), sum(q for q, _ in pipeline)
            if d.weekday() in s.order_weekdays:
                arrives, nxt = next_delivery(d.date(), s.lead_days, s.order_weekdays)
                if policy == "seuil":
                    q = 0.0
                    if on_hand + on_order < threshold:
                        q = np.ceil((2 * threshold - on_hand - on_order) / p.pack_kg) * p.pack_kg
                else:
                    origin = d - pd.Timedelta(days=1)
                    line = pred.loc[origin].dropna() if origin in pred.index else pd.Series(dtype=float)
                    # on commande pour tenir jusqu'à la livraison suivante, incluse
                    need = line[line.index <= pd.Timestamp(nxt)].sum()
                    useful = line[line.index < pd.Timestamp(arrives) + pd.Timedelta(days=p.shelf_life)].sum()
                    n = max((pd.Timestamp(nxt) - d).days, 1)
                    q, _ = order_quantity(on_hand, on_order, need, demand_sigma(errors, need, n), p.pack_kg,
                                          max_useful=useful if p.shelf_life < 14 else None)
                if q > 0:
                    pipeline.append((q, pd.Timestamp(arrives)))
            use = usage[p.key].get(d)
            if np.isfinite(use):
                origin = d - pd.Timedelta(days=1)
                if origin in pred.index and d in pred.columns and np.isfinite(pred.loc[origin, d]):
                    errors.append((use, pred.loc[origin, d]))
                left = use
                for l in lots:
                    take = min(l[0], left)
                    l[0] -= take
                    left -= take
                lots = [l for l in lots if l[0] > 1e-9]
                if left > 1e-6:
                    out_days += 1
                    short += left
            held += sum(l[0] for l in lots) * p.price_kg
        res.append(dict(product=p.key, stockout_days=out_days, missing_kg=short, waste_kg=waste,
                        waste_eur=waste * p.price_kg, avg_stock_eur=held / len(days)))
    return pd.DataFrame(res)


def main():
    usage = daily_usage()
    fc = forecast_all(usage)
    scored = fc.dropna(subset=["y"])
    scored = scored[(scored.h <= 7) & (scored.target <= TEST_END)]
    names = {"lgbm": "LightGBM", "mean4": "Moyenne des 4 mêmes jours", "last": "Même jour la semaine passée"}
    # chaque produit compte autant : WAPE par produit, puis moyenne
    per = {m: scored.groupby("product")[["actual", m]].apply(lambda g: wape(g.actual, g[m])) for m in names}
    result = {"test": [str(TEST_START.date()), str(TEST_END.date())], "n": len(scored),
              "wape": {names[m]: round(float(per[m].mean()), 4) for m in names},
              "wape_product": {m: per[m].round(4).to_dict() for m in names},
              "wape_month": {m: scored.groupby(scored.target.dt.strftime("%Y-%m")).apply(
                  lambda g: float(np.mean([wape(x.actual, x[m]) for _, x in g.groupby("product")]))).round(4).to_dict()
                             for m in names}}
    policies = {"prevision": simulate(usage, fc, "prevision")}
    for f in (1.0, 1.25, 1.5, 2.0):
        policies[f"seuil x{f}"] = simulate(usage, fc, "seuil", f)
    result["policies"] = {k: {c: round(float(v[c].sum()), 1) for c in v.columns[1:]} for k, v in policies.items()}
    result["policy_product"] = {k: v.round(2).to_dict("records") for k, v in policies.items()}
    result["open_days"] = int(usage.loc[TEST_START:TEST_END].iloc[:, 0].notna().sum())
    (ROOT / "ml" / "results.json").write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("n", "wape", "wape_month", "policies", "open_days")}, indent=1, ensure_ascii=False))
    print(pd.DataFrame(per).round(3)); print(policies["prevision"].round(2)); print(policies["seuil x1.25"].round(2))


if __name__ == "__main__":
    main()
