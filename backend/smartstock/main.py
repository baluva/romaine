"""API HTTP. En production elle sert aussi l'application web compilée."""
import json
import logging
import os
import threading
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import planning
from .catalog import ZONES
from .db import (Alert, Base, DailyUsage, Movement, Order, Product, Reading, Session, Supplier, engine)
from .ingest import clock, start_mqtt
from .stock import lots_of, scan

ROOT = Path(__file__).resolve().parents[2]
log = logging.getLogger("smartstock")
logging.basicConfig(level=logging.INFO)


def planner_loop(stop: threading.Event):
    """Recalcule les alertes en continu et la prévision une fois par jour (heure des capteurs)."""
    day = None
    while not stop.wait(5):
        try:
            with Session.begin() as s:
                now = clock(s)
                if s.scalar(select(func.count()).select_from(Product)) == 0:
                    continue
                if day != now.date():
                    planning.run_forecast(s, now.date())
                    day = now.date()
                planning.refresh_alerts(s, now)
        except Exception:
            log.exception("planification")


@asynccontextmanager
async def lifespan(_app):
    Base.metadata.create_all(engine)
    stop = threading.Event()
    threading.Thread(target=planner_loop, args=(stop,), daemon=True).start()
    client = start_mqtt(os.getenv("MQTT_HOST", "127.0.0.1"), int(os.getenv("MQTT_PORT", "1884")),
                        os.getenv("MQTT_USER"), os.getenv("MQTT_PASSWORD"))
    yield
    stop.set()
    client.loop_stop()


def write_access(x_api_key: str | None = Header(None)):
    expected = os.getenv("API_KEY")
    if expected and x_api_key != expected:
        raise HTTPException(401, "Clé d'accès manquante ou incorrecte.")


app = FastAPI(title="SmartStock", lifespan=lifespan)
WRITE = [Depends(write_access)]


def db():
    with Session.begin() as s:
        yield s


def product_json(s, p, now):
    o = planning.outlook(s, p, now)
    lots = lots_of(s, p.key)
    return {"key": p.key, "name": p.name, "zone": p.zone, "supplier": p.supplier_key, "net_kg": round(p.net_kg, 3),
            "bin_kg": p.bin_kg, "pack_kg": p.pack_kg, "price_kg": p.price_kg, "barcode": p.barcode,
            "weighed_at": p.weighed_at,
            "lots": [{"id": l.id, "expires_on": l.expires_on, "received_at": l.received_at,
                      "remaining_kg": round(l.remaining_kg, 3), "received_kg": round(l.received_kg, 3)} for l in lots],
            "runs_out": o["runs_out"], "on_order_kg": o["on_order_kg"], "on_order_due": o["on_order_due"],
            "suggested_kg": o["suggested_kg"], "need_kg": round(o["need_kg"], 2), "safety_kg": round(o["safety_kg"], 2),
            "arrives": o["arrives"], "covers_until": o["covers_until"], "can_order_today": o["can_order_today"],
            "forecast": [{"day": d, "kg": round(k, 3)} for d, k in o["forecast"].items()]}


@app.get("/api/overview")
def overview(s=Depends(db)):
    now = clock(s)
    zones = []
    for key, z in ZONES.items():
        last = s.scalar(select(Reading).where(Reading.kind == "temp", Reading.target == key).order_by(Reading.ts.desc()).limit(1))
        series = s.execute(select(Reading.ts, Reading.value).where(
            Reading.kind == "temp", Reading.target == key, Reading.ts >= now - timedelta(hours=24)).order_by(Reading.ts)).all()
        step = max(len(series) // 144, 1)
        zones.append({"key": key, **z, "temp": last.value if last else None, "measured_at": last.ts if last else None,
                      "series": [{"ts": t, "v": round(v, 2)} for t, v in series[::step]]})
    products = [product_json(s, p, now) for p in s.scalars(select(Product).order_by(Product.zone, Product.bin_kg.desc()))]
    return {"clock": now, "zones": zones, "products": products, "alerts": alerts_json(s, True)}


def alerts_json(s, only_open):
    q = select(Alert).order_by(Alert.closed_at.is_not(None), Alert.severity, Alert.opened_at.desc()).limit(60)
    if only_open:
        q = q.where(Alert.closed_at.is_(None))
    return [{c.name: getattr(a, c.name) for c in Alert.__table__.columns} for a in s.scalars(q)]


@app.get("/api/alerts")
def alerts(s=Depends(db)):
    return alerts_json(s, False)


@app.post("/api/alerts/{alert_id}/ack", dependencies=WRITE)
def ack(alert_id: int, s=Depends(db)):
    a = s.get(Alert, alert_id) or not_found("Alerte")
    a.acked_at = clock(s)
    if a.code in ("unscanned", "short"):  # rien à mesurer : la lecture suffit à les clore
        a.closed_at = a.acked_at
    return {"ok": True}


def not_found(what):
    raise HTTPException(404, f"{what} introuvable.")


@app.get("/api/products/{key}")
def product(key: str, s=Depends(db)):
    p = s.get(Product, key) or not_found("Produit")
    now = clock(s)
    since = now - timedelta(days=28)
    usage = s.execute(select(DailyUsage.day, DailyUsage.kg).where(
        DailyUsage.product_key == key, DailyUsage.day >= since.date(), DailyUsage.day <= now.date()).order_by(DailyUsage.day)).all()
    moves = s.scalars(select(Movement).where(Movement.product_key == key).order_by(Movement.ts.desc()).limit(12)).all()
    return {**product_json(s, p, now), "usage": [{"day": d, "kg": k} for d, k in usage],
            "movements": [{"ts": m.ts, "kind": m.kind, "kg": round(m.kg, 3), "source": m.source} for m in moves]}


@app.get("/api/movements")
def movements(s=Depends(db)):
    q = select(Movement, Product.name).join(Product, Product.key == Movement.product_key).order_by(Movement.ts.desc()).limit(80)
    return [{"id": m.id, "ts": m.ts, "product": m.product_key, "name": n, "kind": m.kind, "kg": round(m.kg, 3),
             "source": m.source} for m, n in s.execute(q)]


class SupplierIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+$")
    lead_days: int = Field(ge=0, le=10)
    order_weekdays: list[int] = Field(min_length=1)


@app.get("/api/suppliers")
def suppliers(s=Depends(db)):
    return [{"key": x.key, "name": x.name, "email": x.email, "lead_days": x.lead_days, "order_weekdays": x.weekdays,
             "products": s.scalars(select(Product.name).where(Product.supplier_key == x.key)).all()}
            for x in s.scalars(select(Supplier).order_by(Supplier.name))]


@app.put("/api/suppliers/{key}", dependencies=WRITE)
def update_supplier(key: str, body: SupplierIn, s=Depends(db)):
    x = s.get(Supplier, key) or not_found("Fournisseur")
    if any(d not in range(7) for d in body.order_weekdays):
        raise HTTPException(422, "Jour de commande invalide.")
    x.name, x.email, x.lead_days = body.name, body.email, body.lead_days
    x.order_weekdays = ",".join(map(str, sorted(set(body.order_weekdays))))
    return {"ok": True}


class OrderIn(BaseModel):
    supplier: str
    lines: dict[str, float]


@app.get("/api/orders")
def orders(s=Depends(db)):
    return [{"id": o.id, "supplier": o.supplier.name, "created_at": o.created_at, "due_on": o.due_on, "status": o.status,
             "lines": [{"product": l.product_key, "ordered_kg": l.ordered_kg, "received_kg": l.received_kg} for l in o.lines]}
            for o in s.scalars(select(Order).order_by(Order.id.desc()).limit(20))]


@app.post("/api/orders", dependencies=WRITE)
def create_order(body: OrderIn, s=Depends(db)):
    x = s.get(Supplier, body.supplier) or not_found("Fournisseur")
    own = set(s.scalars(select(Product.key).where(Product.supplier_key == x.key)))
    lines = {k: v for k, v in body.lines.items() if v > 0}
    if not lines or set(lines) - own:
        raise HTTPException(422, "La commande doit contenir au moins un produit de ce fournisseur.")
    return {"id": planning.place_order(s, x, lines, clock(s)).id}


class ScanIn(BaseModel):
    code: str = Field(min_length=1, max_length=20)
    mode: str = Field(pattern="^(receive|discard)$")


@app.post("/api/scan", dependencies=WRITE)
def do_scan(body: ScanIn, s=Depends(db)):
    return scan(s, body.code.strip(), body.mode, clock(s))


@app.get("/api/evaluation")
def evaluation():
    return json.loads((ROOT / "ml" / "results.json").read_text(encoding="utf-8"))


@app.get("/api/health")
def health(s=Depends(db)):
    return {"ok": True, "readings": s.scalar(select(func.count()).select_from(Reading)), "clock": clock(s)}


if (ROOT / "web" / "dist").exists():
    app.mount("/", StaticFiles(directory=ROOT / "web" / "dist", html=True))
