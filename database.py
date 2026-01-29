from __future__ import annotations

import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from models import Base, LogOperazione, Mezzo, Viaggio


def app_base_dir() -> Path:
    """
    Directory di lavoro dell'app.

    - In PyInstaller (frozen): cartella dell'eseguibile.
    - In sviluppo: current working directory (dove l'utente lancia `python main.py`).
    """
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd().resolve()


def assets_dir() -> Path:
    d = app_base_dir() / "assets"
    d.mkdir(parents=True, exist_ok=True)
    return d


def app_data_dir() -> Path:
    data = app_base_dir() / "data"
    data.mkdir(parents=True, exist_ok=True)
    return data


def db_path() -> Path:
    return app_data_dir() / "app.db"


def backups_dir() -> Path:
    # richiesto: /backups (cartella dedicata, non sotto /data)
    d = app_base_dir() / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def lock_path() -> Path:
    return app_data_dir() / "app.lock"


def ensure_app_structure() -> None:
    """
    Primo avvio "zero-config":
    - crea /data, /backups, /assets
    - crea /data/app.db inizializzando tabelle e mezzo predefinito
    """
    assets_dir()
    app_data_dir()
    backups_dir()

    engine = create_db_engine(db_path())
    try:
        init_db(engine)
    finally:
        engine.dispose()


def create_db_engine(db_file: Optional[Path] = None) -> Engine:
    target = db_file or db_path()
    target.parent.mkdir(parents=True, exist_ok=True)

    engine = create_engine(
        f"sqlite:///{target.as_posix()}",
        future=True,
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, connection_record):  # noqa: ANN001
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode = DELETE;")
        cursor.execute("PRAGMA synchronous = FULL;")
        cursor.execute("PRAGMA extra_checks = ON;")
        cursor.close()

    return engine


def _migrate_viaggi_registrato_gestionale(engine: Engine) -> None:
    """Aggiunge la colonna registrato_gestionale a viaggi se assente (migrazione)."""
    with engine.connect() as conn:
        r = conn.execute(text("PRAGMA table_info(viaggi)"))
        columns = [row[1] for row in r]
        if "registrato_gestionale" not in columns:
            conn.execute(text("ALTER TABLE viaggi ADD COLUMN registrato_gestionale INTEGER NOT NULL DEFAULT 0"))
            conn.commit()


def init_db(engine: Engine) -> None:
    Base.metadata.create_all(engine)
    _migrate_viaggi_registrato_gestionale(engine)
    SessionLocal = sessionmaker(bind=engine, future=True, expire_on_commit=False)
    with SessionLocal() as s:
        exists = s.query(Mezzo).first()
        if not exists:
            s.add(Mezzo(sigla="SV 26", targa="FZ 103 RC"))
            s.commit()


def attach_audit_logging(SessionCls: sessionmaker) -> None:
    """
    Registra INSERT/UPDATE/DELETE su Viaggio e Mezzo in log_operazioni.

    Nota: per UPDATE salviamo un "prima" minimale preso da una copia di stato
    raccolta in before_flush (per l'istanza).
    """

    @event.listens_for(SessionCls, "before_flush")
    def _capture_before_flush(session: Session, flush_context, instances):  # noqa: ANN001
        # cache "prima" per i dirty
        for obj in session.dirty:
            if isinstance(obj, (Viaggio, Mezzo)):
                try:
                    if isinstance(obj, Viaggio):
                        session.info.setdefault("_before", {})[("Viaggio", obj.id)] = obj.to_dict()
                    else:
                        session.info.setdefault("_before", {})[("Mezzo", obj.id)] = {
                            "id": obj.id,
                            "sigla": obj.sigla,
                            "targa": obj.targa,
                        }
                except Exception:
                    # non bloccare il flush se qualcosa va storto
                    pass

    @event.listens_for(SessionCls, "after_flush")
    def _audit_after_flush(session: Session, flush_context):  # noqa: ANN001
        def add_log(
            operazione: str,
            tabella: str,
            record_id: Optional[int],
            prima: Optional[dict[str, Any]],
            dopo: Optional[dict[str, Any]],
        ) -> None:
            session.add(
                LogOperazione(
                    operazione=operazione,
                    tabella=tabella,
                    record_id=record_id,
                    prima_json=json.dumps(prima, ensure_ascii=False) if prima is not None else None,
                    dopo_json=json.dumps(dopo, ensure_ascii=False) if dopo is not None else None,
                )
            )

        # INSERT
        for obj in session.new:
            if isinstance(obj, Viaggio):
                add_log("INSERT", "viaggi", obj.id, None, obj.to_dict())
            elif isinstance(obj, Mezzo):
                add_log(
                    "INSERT",
                    "mezzi",
                    obj.id,
                    None,
                    {"id": obj.id, "sigla": obj.sigla, "targa": obj.targa},
                )

        # DELETE (dopo = None)
        for obj in session.deleted:
            if isinstance(obj, Viaggio):
                add_log("DELETE", "viaggi", obj.id, obj.to_dict(), None)
            elif isinstance(obj, Mezzo):
                add_log(
                    "DELETE",
                    "mezzi",
                    obj.id,
                    {"id": obj.id, "sigla": obj.sigla, "targa": obj.targa},
                    None,
                )

        # UPDATE
        before_cache: dict[tuple[str, Optional[int]], dict[str, Any]] = session.info.get("_before", {})
        for obj in session.dirty:
            if not session.is_modified(obj, include_collections=False):
                continue
            if isinstance(obj, Viaggio):
                prima = before_cache.get(("Viaggio", obj.id))
                add_log("UPDATE", "viaggi", obj.id, prima, obj.to_dict())
            elif isinstance(obj, Mezzo):
                prima = before_cache.get(("Mezzo", obj.id))
                add_log(
                    "UPDATE",
                    "mezzi",
                    obj.id,
                    prima,
                    {"id": obj.id, "sigla": obj.sigla, "targa": obj.targa},
                )

        # pulizia cache
        session.info.pop("_before", None)


def integrity_check(engine: Engine) -> str:
    with engine.connect() as conn:
        res = conn.execute(text("PRAGMA integrity_check;")).fetchone()
        return str(res[0]) if res else "unknown"


def make_session_factory(engine: Engine) -> sessionmaker:
    # expire_on_commit=False evita DetachedInstanceError quando usiamo oggetti ORM
    # fuori dal context manager (es. popolamento ComboBox dopo la query).
    SessionLocal = sessionmaker(bind=engine, future=True, expire_on_commit=False)
    attach_audit_logging(SessionLocal)
    return SessionLocal


@contextmanager
def session_scope(SessionLocal: sessionmaker) -> Iterator[Session]:
    s = SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
