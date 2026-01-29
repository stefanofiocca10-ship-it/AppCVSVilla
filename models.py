from __future__ import annotations

import datetime as dt
from typing import Any, Optional

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, Time
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Mezzo(Base):
    __tablename__ = "mezzi"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sigla: Mapped[str] = mapped_column(String(50), nullable=False, unique=True)
    targa: Mapped[str] = mapped_column(String(50), nullable=False)

    viaggi: Mapped[list["Viaggio"]] = relationship(
        "Viaggio", back_populates="mezzo", cascade="all, delete-orphan"
    )

    def display_name(self) -> str:
        return f"{self.sigla} - {self.targa}"


class Viaggio(Base):
    __tablename__ = "viaggi"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    mezzo_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("mezzi.id", ondelete="CASCADE"), nullable=False, index=True
    )

    data: Mapped[dt.date] = mapped_column(Date, nullable=False)
    registrazione: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tipo_servizio: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    ora_inizio_servizio: Mapped[Optional[dt.time]] = mapped_column(Time, nullable=True)
    ora_fine_servizio: Mapped[Optional[dt.time]] = mapped_column(Time, nullable=True)
    equipaggio: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    trasportato_da_a: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    km_uscita: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    km_entrata: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    registrato_gestionale: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    mezzo: Mapped["Mezzo"] = relationship("Mezzo", back_populates="viaggi")

    @property
    def km_servizio(self) -> Optional[int]:
        if self.km_uscita is None or self.km_entrata is None:
            return None
        return self.km_entrata - self.km_uscita

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "mezzo_id": self.mezzo_id,
            "data": self.data.isoformat() if self.data else None,
            "registrazione": self.registrazione,
            "tipo_servizio": self.tipo_servizio,
            "ora_inizio_servizio": self.ora_inizio_servizio.isoformat()
            if self.ora_inizio_servizio
            else None,
            "ora_fine_servizio": self.ora_fine_servizio.isoformat()
            if self.ora_fine_servizio
            else None,
            "equipaggio": self.equipaggio,
            "trasportato_da_a": self.trasportato_da_a,
            "km_uscita": self.km_uscita,
            "km_entrata": self.km_entrata,
            "km_servizio": self.km_servizio,
            "registrato_gestionale": self.registrato_gestionale,
        }


class LogOperazione(Base):
    __tablename__ = "log_operazioni"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[dt.datetime] = mapped_column(
        DateTime, nullable=False, default=lambda: dt.datetime.now(dt.timezone.utc)
    )
    operazione: Mapped[str] = mapped_column(String(10), nullable=False)  # INSERT/UPDATE/DELETE
    tabella: Mapped[str] = mapped_column(String(100), nullable=False)
    record_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    prima_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    dopo_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
