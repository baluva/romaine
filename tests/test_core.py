from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
import pytest

from smartstock.forecast import make_rows, next_delivery, order_quantity
from smartstock.weighing import ScaleTracker


def feed(t, values):
    return [d for d in map(t.push, values) if d is not None]


def test_a_withdrawal_is_counted_once_the_weight_is_stable():
    t = ScaleTracker(capacity_kg=20, tare_kg=1, net_kg=10)
    assert feed(t, [11, 11, 11, 9.2, 8.6, 8.0, 8.0, 8.0]) == [pytest.approx(-3)]


def test_lifting_the_bin_is_not_consumption():
    t = ScaleTracker(20, 1, 10)
    assert feed(t, [11, 11, 11, 0, 0, 0, 0]) == []
    assert t.lifted
    assert feed(t, [11, 11, 11]) == []


def test_noise_is_ignored_but_small_withdrawals_add_up():
    t = ScaleTracker(20, 1, 10)
    assert feed(t, [11.01, 10.99, 11.0, 11.02]) == []
    slow = [11 - 0.01 * i for i in range(30)]
    assert sum(feed(t, slow)) == pytest.approx(-0.28, abs=t.min_step)


def test_order_is_rounded_up_to_the_pack_and_counts_what_is_coming():
    assert order_quantity(10, 0, 30, 0, 25)[0] == 25
    assert order_quantity(10, 25, 30, 0, 25)[0] == 0


def test_perishables_are_capped_to_what_will_be_used():
    assert order_quantity(0, 0, 10, 20, 1, max_useful=12)[0] == 12


def test_next_delivery_covers_until_the_following_one():
    thursday = date(2022, 7, 7)
    assert next_delivery(thursday, 2, (0, 3)) == (date(2022, 7, 9), date(2022, 7, 13))


def test_features_never_see_the_future():
    days = pd.date_range("2021-01-01", periods=500)
    usage = pd.DataFrame({"a": np.random.default_rng(0).uniform(5, 9, 500)}, index=days)
    origin = days[450]
    changed = usage.copy()
    changed.loc[changed.index > origin] = 999
    cols = [c for c in make_rows(usage, [origin]).columns if c != "y"]
    pd.testing.assert_frame_equal(make_rows(usage, [origin])[cols], make_rows(changed, [origin])[cols])


# --- avec PostgreSQL -------------------------------------------------------------------------------

T0 = datetime(2022, 7, 7, 8, 0)


@pytest.fixture
def kitchen():
    from smartstock.db import Base, Lot, Product, Session, Supplier, engine
    from smartstock.ingest import Ingestor
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with Session() as s:
        s.add(Supplier(key="c", name="Crèmerie", email="a@b.example", lead_days=1, order_weekdays="0,3"))
        s.flush()
        s.add(Product(key="lait", name="Lait", zone="froid", supplier_key="c", pack_kg=6, price_kg=1, shelf_life=9,
                      barcode="123", rfid="AB", bin_kg=50, tare_kg=2, net_kg=20, weighed_at=T0))
        s.flush()
        s.add_all([Lot(product_key="lait", received_at=T0, expires_on=date(2022, 7, 12), received_kg=12, remaining_kg=12),
                   Lot(product_key="lait", received_at=T0, expires_on=date(2022, 7, 9), received_kg=8, remaining_kg=8)])
        s.flush()
        yield s, Ingestor(), Clock()
        s.rollback()


class Clock:
    def __init__(self):
        self.t, self.seq = T0, 0

    def send(self, s, ing, topic, minutes=1, seq=None, **body):
        self.t += timedelta(minutes=minutes)
        self.seq += 1
        ing.handle(s, f"smartstock/x/{topic}", {"device": topic, "boot": 1, "seq": seq or self.seq, "ts": self.t.isoformat(), **body})

    def weigh(self, s, ing, gross):
        for _ in range(3):
            self.send(s, ing, "weight/lait", value=gross)


def remaining(s):
    from smartstock.db import Lot
    from sqlalchemy import select
    return {l.expires_on.day: round(l.remaining_kg, 2) for l in s.scalars(select(Lot).order_by(Lot.expires_on))}


def test_oldest_lot_is_used_first(kitchen):
    s, ing, c = kitchen
    c.weigh(s, ing, 12)       # 22 kg brut -> 12 : 10 kg pris
    assert remaining(s) == {9: 0, 12: 10}


def test_duplicate_message_is_stored_once(kitchen):
    from smartstock.db import Reading
    from sqlalchemy import func, select
    s, ing, c = kitchen
    for _ in range(4):
        c.send(s, ing, "weight/lait", value=12, seq=1)
    assert s.scalar(select(func.count()).select_from(Reading)) == 1
    assert remaining(s) == {9: 8, 12: 12}


def test_scan_then_weight_receives_the_order_and_flags_what_is_missing(kitchen):
    from smartstock.db import Alert, Product, Supplier
    from smartstock.planning import place_order
    from sqlalchemy import select
    s, ing, c = kitchen
    order = place_order(s, s.get(Supplier, "c"), {"lait": 24}, T0)
    c.send(s, ing, "scan", code="123", mode="receive")
    c.weigh(s, ing, 22 + 18)
    assert order.lines[0].received_kg == pytest.approx(18) and order.status == "received"
    assert s.get(Product, "lait").net_kg == pytest.approx(38)
    assert [a.code for a in s.scalars(select(Alert))] == ["short"]


def test_unscanned_delivery_raises_an_alert_but_putting_back_does_not(kitchen):
    from smartstock.db import Alert, Movement
    from sqlalchemy import select
    s, ing, c = kitchen
    c.weigh(s, ing, 17)
    c.weigh(s, ing, 20)       # on remet 3 des 5 kg pris
    assert [m.kind for m in s.scalars(select(Movement).order_by(Movement.id))] == ["out", "return"]
    c.weigh(s, ing, 45)
    assert [a.code for a in s.scalars(select(Alert))] == ["unscanned"]


def test_open_door_is_tolerated_but_a_warm_room_is_not(kitchen):
    from smartstock.db import Alert
    from sqlalchemy import select
    s, ing, c = kitchen
    alerts = lambda: [(a.severity, a.closed_at is None) for a in s.scalars(select(Alert))]
    for v in (3, 5, 6, 3):
        c.send(s, ing, "temp/froid", minutes=4, value=v)
    assert alerts() == []
    for v in (5, 5.5, 6, 6, 6):
        c.send(s, ing, "temp/froid", minutes=4, value=v)
    assert alerts() == [("warning", True)]
    c.send(s, ing, "temp/froid", value=3)
    assert alerts() == [("warning", False)]
