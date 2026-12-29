"""Continue la journée en direct, par MQTT, comme le feraient les ESP32.

    python simulator/live.py --speed 60      (1 seconde réelle = 1 minute de cuisine)
    python simulator/live.py --incident      (porte de la chambre froide mal fermée)
"""
import argparse
import json
import os
import sys
import time
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "ml"), str(ROOT / "simulator")]

import paho.mqtt.client as mqtt  # noqa: E402
from sqlalchemy import select  # noqa: E402

from data import daily_usage  # noqa: E402
from kitchen import AMBIENT, Kitchen  # noqa: E402
from seed import day_context  # noqa: E402
from smartstock.db import Product, Session  # noqa: E402
from smartstock.ingest import clock  # noqa: E402


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--speed", type=float, default=60, help="minutes de cuisine par minute réelle")
    a.add_argument("--incident", action="store_true")
    a.add_argument("--minutes", type=int, default=0, help="s'arrête après N minutes de cuisine")
    args = a.parse_args()
    kitchen = Kitchen(daily_usage(), boot=int(time.time()), seed=11)
    with Session() as s:
        now = clock(s)
        kitchen.net = {p.key: p.net_kg for p in s.scalars(select(Product))}
        kitchen.start_day(now.date(), *day_context(s, now.date()))
    kitchen.plan = [e for e in kitchen.plan if e[0] > now]
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="cuisine-virtuelle")
    if os.getenv("MQTT_USER"):
        client.username_pw_set(os.environ["MQTT_USER"], os.getenv("MQTT_PASSWORD"))
    client.connect(os.getenv("MQTT_HOST", "127.0.0.1"), int(os.getenv("MQTT_PORT", "1884")))
    client.loop_start()
    step, start = 2, now
    while not args.minutes or now - start < timedelta(minutes=args.minutes):
        nxt = now + timedelta(minutes=step)
        if nxt.date() != now.date():
            with Session() as s:
                kitchen.start_day(nxt.date(), *day_context(s, nxt.date()))
        now = nxt
        if args.incident:   # porte mal fermée de la 30e à la 80e minute
            open_for = (now - start) / timedelta(minutes=1)
            AMBIENT["froid"] = 6.5 if 30 <= open_for < 80 else 2.6
        for topic, msg in kitchen.tick(now, step):
            client.publish(topic, json.dumps(msg), qos=1)
        time.sleep(step * 60 / args.speed)
    time.sleep(1)
    client.loop_stop()


if __name__ == "__main__":
    main()
