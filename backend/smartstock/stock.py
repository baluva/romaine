"""Règles métier : ce qu'un changement de poids ou un scan veut dire pour le stock."""
from datetime import datetime, timedelta

from sqlalchemy import func, select

from .db import Alert, DailyUsage, Intent, Lot, Movement, Order, OrderLine, Product

INTENT_TTL = timedelta(hours=2)
RETURN_WINDOW = timedelta(minutes=45)


def open_alert(s, code, target, severity, message, ts):
    a = s.scalar(select(Alert).where(Alert.code == code, Alert.target == target, Alert.closed_at.is_(None)))
    if a:
        a.severity, a.message = severity, message
    else:
        s.add(Alert(code=code, target=target, severity=severity, message=message, opened_at=ts))
        s.flush()


def close_alert(s, code, target, ts):
    for a in s.scalars(select(Alert).where(Alert.code == code, Alert.target == target, Alert.closed_at.is_(None))):
        a.closed_at = ts


def lots_of(s, product_key):
    """Lots encore en stock, premier périmé d'abord (FEFO)."""
    return s.scalars(select(Lot).where(Lot.product_key == product_key, Lot.remaining_kg > 1e-6)
                     .order_by(Lot.expires_on, Lot.id)).all()


def take_from_lots(s, product_key, kg):
    for lot in lots_of(s, product_key):
        used = min(lot.remaining_kg, kg)
        lot.remaining_kg -= used
        kg -= used
        if kg <= 1e-9:
            break


def pending_intent(s, product_key, kind, ts):
    return s.scalar(select(Intent).where(Intent.product_key == product_key, Intent.kind == kind,
                                         Intent.done_at.is_(None), Intent.ts >= ts - INTENT_TTL)
                    .order_by(Intent.id).limit(1))


def scan(s, code: str, mode: str, ts: datetime) -> dict:
    """mode : receive (livraison) ou discard (mise au rebut)."""
    p = s.scalar(select(Product).where((Product.barcode == code) | (Product.rfid == code)))
    if p is None:
        return {"ok": False, "message": f"Code {code} inconnu. Associez-le à un produit avant de le scanner."}
    line = None
    if mode == "receive":
        line = s.scalar(select(OrderLine).join(Order).where(
            OrderLine.product_key == p.key, OrderLine.received_kg.is_(None)).order_by(Order.due_on).limit(1))
    if not pending_intent(s, p.key, mode, ts):
        s.add(Intent(ts=ts, product_key=p.key, kind=mode, order_line_id=line.id if line else None))
        s.flush()
    action = "Posez la livraison sur la balance." if mode == "receive" else "Retirez du bac ce que vous jetez."
    return {"ok": True, "product": p.key, "message": f"{p.name} reconnu. {action}"}


def apply_delta(s, p: Product, delta: float, ts: datetime) -> str:
    """Interprète une variation stable et l'enregistre. Renvoie le type de mouvement."""
    p.net_kg = max(p.net_kg + delta, 0.0)
    if delta < 0:
        intent = pending_intent(s, p.key, "discard", ts)
        kind = "waste" if intent else "out"
        if intent:
            intent.done_at = ts
        take_from_lots(s, p.key, -delta)
    else:
        intent = pending_intent(s, p.key, "receive", ts)
        if intent:
            kind = "in"
            receive(s, p, delta, ts, intent)
        else:
            recent_out = -(s.scalar(select(func.sum(Movement.kg)).where(
                Movement.product_key == p.key, Movement.kind.in_(("out", "return")),
                Movement.ts >= ts - RETURN_WINDOW)) or 0)
            lots = lots_of(s, p.key)
            if lots and delta <= recent_out * 1.02:
                kind = "return"          # reste de préparation remis dans le bac
                lots[0].remaining_kg += delta
            else:
                kind = "in"
                s.add(Lot(product_key=p.key, received_at=ts, expires_on=ts.date() + timedelta(p.shelf_life),
                          received_kg=delta, remaining_kg=delta))
                open_alert(s, "unscanned", p.key, "warning",
                           f"{p.name} : {delta:.1f} kg posés sans scan. Date limite estimée, à vérifier.", ts)
    s.add(Movement(ts=ts, product_key=p.key, kind=kind, kg=delta, source="scale"))
    if kind in ("out", "return"):
        add_usage(s, p.key, ts.date(), -delta)
    s.flush()
    return kind


def add_usage(s, key, day, kg):
    row = s.get(DailyUsage, (day, key))
    if row is None:
        s.add(DailyUsage(day=day, product_key=key, kg=max(kg, 0)))
    else:
        row.kg = max((row.kg or 0) + kg, 0)


def receive(s, p, kg, ts, intent):
    intent.done_at = ts
    s.add(Lot(product_key=p.key, received_at=ts, expires_on=ts.date() + timedelta(p.shelf_life),
              received_kg=kg, remaining_kg=kg))
    if not intent.order_line_id:
        return
    line = s.get(OrderLine, intent.order_line_id)
    line.received_kg = kg
    s.flush()
    missing = line.ordered_kg - kg
    # 10 % : quelqu'un peut se servir pendant qu'on range, la balance ne voit que la différence
    if missing > max(0.1 * line.ordered_kg, 0.01 * p.bin_kg):
        open_alert(s, "short", p.key, "warning",
                   f"{p.name} : {kg:.1f} kg livrés sur {line.ordered_kg:g} commandés. À signaler au fournisseur.", ts)
    if all(l.received_kg is not None for l in line.order.lines):
        line.order.status = "received"
