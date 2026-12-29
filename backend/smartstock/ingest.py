"""Point d'entrée unique des mesures, qu'elles viennent du MQTT ou du rejeu d'historique."""
import json
import logging
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from .catalog import ZONES
from .db import Product, Reading, Session, Setting
from .stock import apply_delta, close_alert, open_alert, scan
from .weighing import ScaleTracker

log = logging.getLogger("smartstock.ingest")
LOCAL = ZoneInfo("Europe/Paris")  # les capteurs envoient de l'UTC, la cuisine raisonne en heure locale
SUSTAINED = timedelta(minutes=15)


class Ingestor:
    def __init__(self):
        self.scales: dict[str, ScaleTracker] = {}
        self.hot_since: dict[str, datetime] = {}
        self.very_hot: dict[str, int] = {}
        self.bulk: list[dict] | None = None   # rejeu d'historique : mesures écrites par paquets

    def tracker(self, p: Product) -> ScaleTracker:
        if p.key not in self.scales:
            # au redémarrage on repart du dernier poids connu : ce qui a bougé entre-temps sera compté
            self.scales[p.key] = ScaleTracker(p.bin_kg, p.tare_kg, p.net_kg if p.weighed_at else None)
        return self.scales[p.key]

    def store(self, s, kind, target, msg, ts) -> bool:
        if self.bulk is not None:
            self.bulk.append(dict(device=msg["device"], boot=msg["boot"], seq=msg["seq"], ts=ts, kind=kind,
                                  target=target, value=msg["value"]))
            return True
        stmt = insert(Reading).values(device=msg["device"], boot=msg["boot"], seq=msg["seq"], ts=ts, kind=kind,
                                      target=target, value=msg["value"]).on_conflict_do_nothing().returning(Reading.id)
        return s.scalar(stmt) is not None

    def weight(self, s, key, msg, ts):
        p = s.get(Product, key)
        if p is None or not self.store(s, "weight", key, msg, ts):
            return
        t = self.tracker(p)
        first = t.net_kg is None
        delta = t.push(msg["value"])
        if first and t.net_kg is not None:
            p.net_kg, p.weighed_at = t.net_kg, ts
        if delta is not None:
            apply_delta(s, p, delta, ts)
        if t.net_kg is not None and not t.lifted:
            p.weighed_at = ts

    def temperature(self, s, zone, msg, ts):
        limits = ZONES.get(zone)
        if limits is None or not self.store(s, "temp", zone, msg, ts):
            return
        v = msg["value"]
        self.very_hot[zone] = self.very_hot.get(zone, 0) + 1 if v > limits["critical"] else 0
        if v <= limits["max"]:
            self.hot_since.pop(zone, None)
            close_alert(s, "temp", zone, ts)
            return
        since = self.hot_since.setdefault(zone, ts)
        minutes = int((ts - since).total_seconds() // 60)
        value = f"{v:.1f}".replace(".", ",")
        if self.very_hot[zone] >= 3:
            open_alert(s, "temp", zone, "critical",
                       f"{limits['name']} à {value} °C. Déplacez les produits et contrôlez-les.", ts)
        elif ts - since >= SUSTAINED:  # une porte ouverte deux minutes ne déclenche rien
            open_alert(s, "temp", zone, "warning",
                       f"{limits['name']} à {value} °C depuis {minutes} min (maximum {limits['max']:g} °C).", ts)

    def handle(self, s, topic: str, msg: dict):
        """Topics : smartstock/<site>/weight/<produit>, /temp/<zone>, /scan"""
        parts = topic.split("/")
        ts = datetime.fromisoformat(msg["ts"].replace("Z", "+00:00"))
        if ts.tzinfo:
            ts = ts.astimezone(LOCAL).replace(tzinfo=None)
        if parts[2] == "weight":
            self.weight(s, parts[3], msg, ts)
        elif parts[2] == "temp":
            self.temperature(s, parts[3], msg, ts)
        elif parts[2] == "scan":
            log.info(scan(s, str(msg["code"]), msg.get("mode", "receive"), ts)["message"])
        if self.bulk is None:
            set_clock(s, ts)


def set_clock(s, ts):
    """L'heure de l'application suit les capteurs : indispensable quand on rejoue un historique."""
    row = s.get(Setting, "clock")
    if row is None:
        s.add(Setting(key="clock", value=ts.isoformat()))
        s.flush()
    elif ts.isoformat() > row.value:
        row.value = ts.isoformat()


def clock(s) -> datetime:
    row = s.scalar(select(Setting).where(Setting.key == "clock"))
    return datetime.fromisoformat(row.value) if row else datetime.now()


def start_mqtt(host: str, port: int, user: str | None, password: str | None):
    import paho.mqtt.client as mqtt
    ingestor = Ingestor()
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="smartstock-api", clean_session=False)
    if user:
        client.username_pw_set(user, password)
    client.on_connect = lambda c, *_: c.subscribe("smartstock/+/#", qos=1)

    def on_message(_c, _u, m):
        try:
            with Session.begin() as s:
                ingestor.handle(s, m.topic, json.loads(m.payload))
        except Exception:  # un message abîmé ne doit pas arrêter les autres capteurs
            log.exception("message rejeté sur %s", m.topic)

    client.on_message = on_message
    client.connect_async(host, port)
    client.loop_start()
    return client
