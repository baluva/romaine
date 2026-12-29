"""Cuisine virtuelle : publie exactement les mêmes messages qu'un ESP32.

La consommation de chaque jour vient des vraies ventes ; le reste (heures de prélèvement,
bruit des balances, bac soulevé, porte ouverte, livraison incomplète) est simulé.
"""
import random
from datetime import date, datetime, time, timedelta

import pandas as pd

from smartstock.catalog import PRODUCTS, PRODUCT_BY_KEY, ZONES

SITE = "pilote"
AMBIENT = {"froid": 2.6, "gel": -20.5, "sec": 19.0}


class Kitchen:
    def __init__(self, usage: pd.DataFrame, boot: int, seed: int = 3):
        self.usage, self.boot = usage, boot
        self.rng = random.Random(seed)
        self.net: dict[str, float] = {}
        self.tare = {p.key: round(max(0.03 * p.bin_kg, 0.4), 2) for p in PRODUCTS}
        self.temp = dict(AMBIENT)
        self.seq: dict[str, int] = {}
        self.plan: list[tuple[datetime, str, str, float]] = []
        self.lifted: dict[str, datetime] = {}
        self.door: dict[str, datetime] = {}

    def start_day(self, day: date, deliveries: list[tuple[str, float]], expired: dict[str, float]):
        """Planifie prélèvements, livraisons et mises au rebut de la journée."""
        r, at = self.rng, lambda h, m=0: datetime.combine(day, time(h, m))
        self.plan = []
        for key, kg in deliveries:
            got = kg if r.random() > 0.03 else round(kg * 0.8, 1)
            t = at(6, 10) + timedelta(minutes=r.randrange(0, 20, 10))
            self.plan += [(t - timedelta(minutes=10), "scan_receive", key, 0), (t, "add", key, got)]
        for key, kg in expired.items():
            self.plan += [(at(15), "scan_discard", key, 0), (at(15, 10), "take", key, kg)]
        ts = pd.Timestamp(day)
        if ts in self.usage.index and pd.notna(self.usage.loc[ts].iloc[0]):
            for key, kg in self.usage.loc[ts].items():
                if kg <= 0:
                    continue
                n = 4
                w = [r.uniform(0.6, 1.4) for _ in range(n)]
                for i, x in enumerate(w):
                    t = at(4, 30) + timedelta(minutes=150 * i + r.randrange(0, 80, 10))
                    if r.random() < 0.15:
                        self.plan.append((t - timedelta(minutes=2), "lift", key, 0))
                    self.plan.append((t, "take", key, kg * x / sum(w)))
            for zone in ("froid", "gel"):
                for h in range(5, 14, 2):
                    self.plan.append((at(h, r.randrange(0, 50, 10)), "door", zone, r.choice((4, 6, 9))))
        self.plan.sort(key=lambda e: e[0])

    def message(self, device: str, ts: datetime, **body) -> dict:
        self.seq[device] = self.seq.get(device, 0) + 1
        return {"device": device, "boot": self.boot, "seq": self.seq[device], "ts": ts.isoformat(), **body}

    def tick(self, now: datetime, step_min: float) -> list[tuple[str, dict]]:
        out = []
        while self.plan and self.plan[0][0] <= now:
            _, what, key, x = self.plan.pop(0)
            if what.startswith("scan"):
                mode = what.split("_")[1]
                out.append((f"smartstock/{SITE}/scan", self.message("scanner-1", now, mode=mode, code=PRODUCT_BY_KEY[key].barcode)))
            elif what == "add":
                self.net[key] = self.net.get(key, 0) + x
            elif what == "take":
                self.net[key] = max(self.net.get(key, 0) - x, 0)
            elif what == "lift":
                self.lifted[key] = now + timedelta(minutes=max(4 * step_min, 5))
            elif what == "door":
                self.door[key] = now + timedelta(minutes=x)
        for p in PRODUCTS:
            gross = self.net.get(p.key, 0) + self.tare[p.key] + self.rng.gauss(0, 0.0003 * p.bin_kg)
            if self.lifted.get(p.key, now) > now:
                gross = self.rng.gauss(0, 0.0003 * p.bin_kg)
            out.append((f"smartstock/{SITE}/weight/{p.key}", self.message(f"scale-{p.key}", now, value=round(gross, 3))))
        for zone in ZONES:
            target = AMBIENT[zone] + (5 if self.door.get(zone, now) > now else 0)
            self.temp[zone] += (target - self.temp[zone]) * min(0.05 * step_min, 0.5) + self.rng.gauss(0, 0.06)
            out.append((f"smartstock/{SITE}/temp/{zone}", self.message(f"probe-{zone}", now, value=round(self.temp[zone], 2))))
        return out
