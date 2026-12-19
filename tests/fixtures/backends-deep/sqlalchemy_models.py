from sqlalchemy import text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, Session


class Base(DeclarativeBase):
    pass


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[str] = mapped_column(primary_key=True)


def load_orders(session: Session) -> None:
    session.execute(text("SELECT id FROM orders WHERE id = :id"), {"id": "1"})
    session.execute(text("UPDATE orders SET status = 'paid' WHERE id = :id"), {"id": "1"})
