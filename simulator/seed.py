"""Remplit la base : historique de consommation, puis plusieurs semaines rejouées capteur par capteur.

    python simulator/seed.py --start 2022-04-25 --until 2022-07-07T10:40
Le rejeu passe par le même code d'ingestion que le MQTT. Chaque jour de commande,
les quantités proposées par SmartStock sont commandées telles quelles.
"""
import argparse
import sys
import warnings
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "ml"), str(ROOT / "simulator")]

from sqlalchemy import insert, select  # noqa: E402

from data import daily_usage  # noqa: E402
from kitchen import Kitchen  # noqa: E402
from smartstock import planning  # noqa: E402
from smartstock.catalog import PRODUCTS, SUPPLIERS  # noqa: E402
from smartstock.db import Alert, Base, Closure, DailyUsage, Lot, Order, Product, Reading, Session, Supplier, engine  # noqa: E402
from smartstock.ingest import Ingestor, set_clock  # noqa: E402
from smartstock.stock import lots_of  # noqa: E402

warnings.filterwarnings("ignore")


def day_context(s, day: date):
    """Ce que la cuisine sait le matin : livraisons attendues et produits périmés."""
    due = [(l.product_key, l.ordered_kg) for o in s.scalars(select(Order).where(Order.due_on <= day, Order.status == "sent"))
           for l in o.lines if l.received_kg is None]
    expired = {}
    for p in PRODUCTS:
        kg = sum(l.remaining_kg for l in lots_of(s, p.key) if l.expires_on <= day)
        if kg > 0.01 * p.bin_kg:
            expired[p.key] = kg
    return due, expired


def create_catalog(s, kitchen, usage, start):
    s.add_all(Supplier(key=x.key, name=x.name, email=x.email, lead_days=x.lead_days,
                       order_weekdays=",".join(map(str, x.order_weekdays))) for x in SUPPLIERS)
    s.flush()
    recent = usage[: start - timedelta(1)].iloc[-28:].mean()
    morning = datetime.combine(start, datetime.min.time())
    for i, p in enumerate(PRODUCTS):
        kg = min(float(recent[p.key]) * min(7, p.shelf_life - 2), 0.8 * p.bin_kg)
        kitchen.net[p.key] = kg
        s.add(Product(key=p.key, name=p.name, zone=p.zone, supplier_key=p.supplier, pack_kg=p.pack_kg, price_kg=p.price_kg,
                      shelf_life=p.shelf_life, barcode=p.barcode, rfid=f"04A2{i:02X}6B", bin_kg=p.bin_kg,
                      tare_kg=kitchen.tare[p.key], net_kg=kg))
        s.flush()
        s.add(Lot(product_key=p.key, received_at=morning, expires_on=start + timedelta(p.shelf_life), received_kg=kg, remaining_kg=kg))
    for day, row in usage[: start - timedelta(1)].iterrows():
        s.add_all(DailyUsage(day=day.date(), product_key=k, kg=None if v != v else float(v)) for k, v in row.items())
    s.add_all(Closure(day=d.date()) for d in usage.index[usage.iloc[:, 0].isna()])


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--start", type=date.fromisoformat, default=date(2022, 4, 25))
    a.add_argument("--until", type=datetime.fromisoformat, default=datetime(2022, 7, 7, 10, 40))
    args = a.parse_args()
    usage = daily_usage()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    kitchen, ingestor = Kitchen(usage, boot=1), Ingestor()
    with Session.begin() as s:
        create_catalog(s, kitchen, usage, usage.index[usage.index >= str(args.start)][0].date())
    day = args.start
    while day <= args.until.date():
        ingestor.bulk = []
        with Session.begin() as s:
            products = s.scalars(select(Product)).all()   # garde les objets en mémoire pendant la journée
            planning.run_forecast(s, day)
            closed = usage.iloc[:, 0].isna().get(str(day), False)
            if closed:
                s.add_all(DailyUsage(day=day, product_key=p.key, kg=None) for p in PRODUCTS)
                s.flush()
            kitchen.start_day(day, *day_context(s, day))
            t = datetime.combine(day, datetime.min.time())
            ordered = day == args.until.date()     # la commande du dernier jour reste à valider dans l'application
            while t < min(datetime.combine(day + timedelta(1), datetime.min.time()), args.until):
                for topic, msg in kitchen.tick(t, 10 if 4 <= t.hour < 16 else 60):
                    ingestor.handle(s, topic, msg)
                if not ordered and t.hour >= 9:
                    ordered = True
                    for sup in s.scalars(select(Supplier)):
                        if day.weekday() in sup.weekdays:
                            lines = {p.key: planning.outlook(s, p, t)["suggested_kg"]
                                     for p in s.scalars(select(Product).where(Product.supplier_key == sup.key))}
                            if any(lines.values()):
                                planning.place_order(s, sup, lines, t)
                t += timedelta(minutes=10 if 4 <= t.hour < 16 else 60)
            s.execute(insert(Reading), ingestor.bulk)
            set_clock(s, min(t, args.until))
            assert len(products) == len(PRODUCTS)
            planning.refresh_alerts(s, min(t, args.until))
            for al in s.scalars(select(Alert).where(Alert.closed_at.is_(None), Alert.code.in_(("short", "unscanned")),
                                                   Alert.opened_at < t - timedelta(days=2))):
                al.acked_at = al.closed_at = al.opened_at + timedelta(hours=3)   # l'équipe les a traitées
        print(day, flush=True)
        day += timedelta(1)


if __name__ == "__main__":
    main()
