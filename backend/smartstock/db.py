"""Schéma PostgreSQL. Le poids mesuré fait foi ; les lots expliquent à qui appartient ce poids."""
import os
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Float, ForeignKey, Index, Integer, String, UniqueConstraint, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg://smartstock:smartstock@127.0.0.1:5433/smartstock")
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
Session = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


class Supplier(Base):
    __tablename__ = "supplier"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200))
    lead_days: Mapped[int]
    order_weekdays: Mapped[str] = mapped_column(String(20))  # "0,3" = lundi et jeudi

    @property
    def weekdays(self) -> tuple[int, ...]:
        return tuple(int(x) for x in self.order_weekdays.split(",") if x != "")


class Product(Base):
    __tablename__ = "product"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    zone: Mapped[str] = mapped_column(String(10))
    supplier_key: Mapped[str] = mapped_column(ForeignKey("supplier.key"))
    pack_kg: Mapped[float]
    price_kg: Mapped[float]
    shelf_life: Mapped[int]
    barcode: Mapped[str] = mapped_column(String(20), unique=True)
    rfid: Mapped[str | None] = mapped_column(String(20), unique=True)
    bin_kg: Mapped[float]
    tare_kg: Mapped[float] = mapped_column(Float, default=0)
    net_kg: Mapped[float] = mapped_column(Float, default=0)   # dernier poids stable, tare déduite
    weighed_at: Mapped[datetime | None] = mapped_column(DateTime)
    supplier: Mapped[Supplier] = relationship(lazy="joined")


class Reading(Base):
    """Mesure brute. La contrainte unique rend l'ingestion idempotente (MQTT QoS 1 peut livrer deux fois)."""
    __tablename__ = "reading"
    id: Mapped[int] = mapped_column(primary_key=True)
    device: Mapped[str] = mapped_column(String(60))
    boot: Mapped[int]
    seq: Mapped[int]
    ts: Mapped[datetime] = mapped_column(DateTime)
    kind: Mapped[str] = mapped_column(String(10))             # weight | temp
    target: Mapped[str] = mapped_column(String(40))           # produit ou zone
    value: Mapped[float]
    __table_args__ = (UniqueConstraint("device", "boot", "seq"), Index("ix_reading_target_ts", "kind", "target", "ts"))


class Lot(Base):
    __tablename__ = "lot"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_key: Mapped[str] = mapped_column(ForeignKey("product.key"), index=True)
    received_at: Mapped[datetime] = mapped_column(DateTime)
    expires_on: Mapped[date] = mapped_column(Date)
    received_kg: Mapped[float]
    remaining_kg: Mapped[float]


class Movement(Base):
    __tablename__ = "movement"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime, index=True)
    product_key: Mapped[str] = mapped_column(ForeignKey("product.key"), index=True)
    kind: Mapped[str] = mapped_column(String(10))             # out | in | waste | return | adjust
    kg: Mapped[float]                                         # signé
    source: Mapped[str] = mapped_column(String(10))           # scale | manual


class Intent(Base):
    """Un scan annonce ce qui va se passer ; la balance dit combien."""
    __tablename__ = "intent"
    id: Mapped[int] = mapped_column(primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime)
    product_key: Mapped[str] = mapped_column(ForeignKey("product.key"))
    kind: Mapped[str] = mapped_column(String(10))             # receive | discard
    order_line_id: Mapped[int | None] = mapped_column(ForeignKey("order_line.id"))
    done_at: Mapped[datetime | None] = mapped_column(DateTime)


class Alert(Base):
    __tablename__ = "alert"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20))
    target: Mapped[str] = mapped_column(String(40))
    severity: Mapped[str] = mapped_column(String(10))         # critical | warning
    message: Mapped[str] = mapped_column(String(300))
    opened_at: Mapped[datetime] = mapped_column(DateTime)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime)
    acked_at: Mapped[datetime | None] = mapped_column(DateTime)


class Order(Base):
    __tablename__ = "purchase_order"
    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_key: Mapped[str] = mapped_column(ForeignKey("supplier.key"))
    created_at: Mapped[datetime] = mapped_column(DateTime)
    due_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10), default="sent")  # sent | received
    supplier: Mapped[Supplier] = relationship(lazy="joined")
    lines: Mapped[list["OrderLine"]] = relationship(back_populates="order", lazy="selectin")


class OrderLine(Base):
    __tablename__ = "order_line"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("purchase_order.id"), index=True)
    product_key: Mapped[str] = mapped_column(ForeignKey("product.key"))
    ordered_kg: Mapped[float]
    received_kg: Mapped[float | None] = mapped_column(Float)
    order: Mapped[Order] = relationship(back_populates="lines")


class DailyUsage(Base):
    """Consommation par jour, matière première du modèle. kg NULL = fermé."""
    __tablename__ = "daily_usage"
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    product_key: Mapped[str] = mapped_column(String(40), primary_key=True)
    kg: Mapped[float | None] = mapped_column(Float)


class Closure(Base):
    __tablename__ = "closure"
    day: Mapped[date] = mapped_column(Date, primary_key=True)


class Forecast(Base):
    __tablename__ = "forecast"
    origin: Mapped[date] = mapped_column(Date, primary_key=True)
    product_key: Mapped[str] = mapped_column(String(40), primary_key=True)
    target: Mapped[date] = mapped_column(Date, primary_key=True)
    kg: Mapped[float]


class Setting(Base):
    __tablename__ = "setting"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(String(200))
    version: Mapped[int] = mapped_column(Integer, default=0)
