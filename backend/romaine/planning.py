"""Relie la prévision au stock : entraînement, prévision du jour, propositions de commande, alertes."""
from datetime import date, datetime, timedelta

import pandas as pd
from sqlalchemy import delete, func, select

from .catalog import PRODUCTS
from .db import Closure, DailyUsage, Forecast, Order, OrderLine, Product, Supplier
from .forecast import HORIZON, Forecaster, demand_sigma, make_rows, next_delivery, order_quantity
from .stock import close_alert, lots_of, open_alert

_state: dict = {"model": None, "trained_on": None}
RETRAIN_DAYS = 28


def usage_frame(s, until: date) -> pd.DataFrame:
    rows = s.execute(select(DailyUsage.day, DailyUsage.product_key, DailyUsage.kg).where(DailyUsage.day <= until)).all()
    df = pd.DataFrame(rows, columns=["day", "product", "kg"])
    df["day"] = pd.to_datetime(df["day"])
    wide = df.pivot(index="day", columns="product", values="kg").reindex(columns=[p.key for p in PRODUCTS])
    wide = wide.reindex(pd.date_range(wide.index.min(), pd.Timestamp(until)))
    opened = wide.notna().any(axis=1)
    wide.loc[opened] = wide.loc[opened].fillna(0)
    return wide.astype(float)


def closures(s, start: date) -> set[date]:
    return set(s.scalars(select(Closure.day).where(Closure.day >= start)))


def run_forecast(s, today: date):
    """Prévoit à partir d'hier soir ; réentraîne toutes les quatre semaines."""
    origin = today - timedelta(1)
    usage = usage_frame(s, origin)
    if len(usage) < 90:
        return
    if _state["model"] is None or (today - _state["trained_on"]).days >= RETRAIN_DAYS or today < _state["trained_on"]:
        rows = make_rows(usage, usage.index[-420:], open_days=usage.notna().any(axis=1))
        _state.update(model=Forecaster().fit(rows), trained_on=today)
    closed = closures(s, today)
    opened = pd.Series({pd.Timestamp(today + timedelta(n)): (today + timedelta(n)) not in closed for n in range(HORIZON)})
    rows = make_rows(usage, [pd.Timestamp(origin)], open_days=opened)
    if rows.empty:
        return
    kg = _state["model"].predict(rows)
    s.execute(delete(Forecast).where(Forecast.origin == origin))
    s.add_all(Forecast(origin=origin, product_key=k, target=t.date(), kg=float(v))
              for k, t, v in zip(rows["product"], rows["target"], kg))
    s.flush()


def forecast_for(s, key: str, today: date) -> dict[date, float]:
    origin = s.scalar(select(func.max(Forecast.origin)).where(Forecast.product_key == key, Forecast.origin < today))
    if origin is None:
        return {}
    return dict(s.execute(select(Forecast.target, Forecast.kg).where(
        Forecast.product_key == key, Forecast.origin == origin).order_by(Forecast.target)).tuples().all())


def past_errors(s, key: str, today: date) -> list[tuple[float, float]]:
    q = (select(DailyUsage.kg, Forecast.kg).join(Forecast, (Forecast.product_key == DailyUsage.product_key)
                                                 & (Forecast.target == DailyUsage.day))
         .where(DailyUsage.product_key == key, DailyUsage.kg.is_not(None), DailyUsage.day < today,
                Forecast.origin == Forecast.target - 1).order_by(DailyUsage.day.desc()).limit(28))
    return [tuple(r) for r in s.execute(q)][::-1]


def on_order(s, key: str) -> tuple[float, date | None]:
    q = select(func.sum(OrderLine.ordered_kg), func.min(Order.due_on)).join(Order).where(
        OrderLine.product_key == key, OrderLine.received_kg.is_(None))
    kg, due = s.execute(q).one()
    return float(kg or 0), due


def used_today(s, key: str, today: date) -> float:
    row = s.get(DailyUsage, (today, key))
    return float(row.kg or 0) if row else 0.0


def outlook(s, p: Product, now: datetime) -> dict:
    """Date de rupture prévue si rien n'est livré, et quantité à commander."""
    today = now.date()
    fc = forecast_for(s, p.key, today)
    left_today = max(fc.get(today, 0) - used_today(s, p.key, today), 0)
    demand = {d: (left_today if d == today else kg) for d, kg in fc.items()}
    remaining, runs_out = p.net_kg, None
    for d, kg in demand.items():
        remaining -= kg
        if remaining < 0:
            runs_out = d
            break
    can_order = today.weekday() in p.supplier.weekdays
    arrives, following = next_delivery(today, p.supplier.lead_days, p.supplier.weekdays)
    need = sum(kg for d, kg in demand.items() if d <= following)
    useful = sum(kg for d, kg in demand.items() if d < arrives + timedelta(p.shelf_life))
    sigma = demand_sigma(past_errors(s, p.key, today), need, max((following - today).days, 1))
    pending, due = on_order(s, p.key)
    qty, safety = order_quantity(p.net_kg, pending, need, sigma, p.pack_kg,
                                 max_useful=useful if p.shelf_life < 14 else None)
    return {"runs_out": runs_out, "can_order_today": can_order, "arrives": arrives, "covers_until": following,
            "need_kg": need, "safety_kg": safety, "suggested_kg": qty if fc else 0.0,
            "on_order_kg": pending, "on_order_due": due, "forecast": demand}


def place_order(s, supplier: Supplier, lines: dict[str, float], now: datetime) -> Order:
    order = Order(supplier_key=supplier.key, created_at=now, due_on=now.date() + timedelta(supplier.lead_days),
                  status="sent", lines=[OrderLine(product_key=k, ordered_kg=kg) for k, kg in lines.items() if kg > 0])
    s.add(order)
    s.flush()
    return order


def refresh_alerts(s, now: datetime):
    today = now.date()
    for p in s.scalars(select(Product)):
        o = outlook(s, p, now)
        # livraison déjà en route, sinon la première qu'on pourrait obtenir
        d = today
        while d.weekday() not in p.supplier.weekdays:
            d += timedelta(1)
        rescue = o["on_order_due"] or d + timedelta(p.supplier.lead_days)
        if o["runs_out"] and o["runs_out"] < rescue:
            when = "aujourd'hui" if o["runs_out"] == today else f"le {o['runs_out']:%d/%m}"
            open_alert(s, "stockout", p.key, "critical",
                       f"{p.name} : rupture prévue {when}, avant la prochaine livraison possible ({rescue:%d/%m}).", now)
        else:
            close_alert(s, "stockout", p.key, now)
        expiring = [l for l in lots_of(s, p.key) if l.expires_on <= today + timedelta(2)]
        soon = sum(l.remaining_kg for l in expiring)
        usable = sum(kg for d, kg in o["forecast"].items() if d < (expiring[0].expires_on if expiring else today))
        lost = soon - usable
        if expiring and lost > max(0.01 * p.bin_kg, 0.1):
            first = expiring[0].expires_on
            if first <= today:
                open_alert(s, "expiry", p.key, "critical",
                           f"{p.name} : {soon:.1f} kg ont atteint leur date limite. À retirer.".replace(".", ",", 1), now)
            else:
                open_alert(s, "expiry", p.key, "warning",
                           f"{p.name} : {lost:.1f} kg risquent d'être perdus le {first:%d/%m}.".replace(".", ",", 1), now)
        else:
            close_alert(s, "expiry", p.key, now)
        if p.weighed_at and now - p.weighed_at > timedelta(hours=30):
            open_alert(s, "silent", p.key, "warning", f"Balance {p.name} : aucune mesure depuis plus d'un jour.", now)
        else:
            close_alert(s, "silent", p.key, now)
