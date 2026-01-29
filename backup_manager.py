from __future__ import annotations

import datetime as dt
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from database import backups_dir, create_db_engine

# Colonne attese per import da Excel (stesso ordine/nomi dell'export)
EXCEL_IMPORT_COLUMNS = [
    "Data",
    "Registrazione",
    "Tipo servizio",
    "Ora inizio servizio",
    "Ora fine servizio",
    "Equipaggio",
    "Trasportato da / a",
    "KM in uscita",
    "KM in entrata",
    "KM servizio",
    "Viaggio registrato",
]


@dataclass(frozen=True)
class BackupInfo:
    path: Path
    created_at: dt.datetime


def _parse_backup_ts(name: str) -> dt.datetime | None:
    # backup_YYYYMMDD_HHMMSS.db
    if not name.startswith("backup_") or not name.endswith(".db"):
        return None
    core = name.removeprefix("backup_").removesuffix(".db")
    try:
        return dt.datetime.strptime(core, "%Y%m%d_%H%M%S")
    except ValueError:
        return None


def list_backups() -> list[BackupInfo]:
    items: list[BackupInfo] = []
    for p in backups_dir().glob("backup_*.db"):
        ts = _parse_backup_ts(p.name)
        if ts is None:
            continue
        items.append(BackupInfo(path=p, created_at=ts))
    items.sort(key=lambda b: b.created_at, reverse=True)
    return items


def create_backup(db_file: Path, keep_last: int = 30) -> Path:
    backups = backups_dir()
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    target = backups / f"backup_{ts}.db"
    target.parent.mkdir(parents=True, exist_ok=True)

    # Copia "atomica": prima in tmp, poi rename
    tmp = target.with_suffix(".db.tmp")
    shutil.copy2(db_file, tmp)
    tmp.replace(target)

    # Retention: tieni solo gli ultimi keep_last
    all_bk = list_backups()
    for old in all_bk[keep_last:]:
        try:
            old.path.unlink(missing_ok=True)
        except Exception:
            pass

    return target


def integrity_check_backup(backup_file: Path) -> str:
    engine = create_db_engine(backup_file)
    try:
        from database import integrity_check

        return integrity_check(engine)
    finally:
        engine.dispose()


def restore_backup(
    backup_file: Path, current_db_file: Path, safety_copy_dir: Path
) -> tuple[Path, Path]:
    """
    Ripristina il backup sovrascrivendo il DB corrente.
    Prima crea sempre una copia di sicurezza del DB corrente in safety_copy_dir.

    Ritorna: (safety_copy_path, restored_to_path)
    """
    safety_copy_dir.mkdir(parents=True, exist_ok=True)
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    safety = safety_copy_dir / f"pre_restore_{ts}.db"

    if current_db_file.exists():
        shutil.copy2(current_db_file, safety)

    tmp = current_db_file.with_suffix(".db.restore.tmp")
    shutil.copy2(backup_file, tmp)
    tmp.replace(current_db_file)

    return safety, current_db_file


def create_safety_backup(db_path: Path, safety_dir: Path) -> Path:
    """
    Copia di emergenza del DB in safety_dir (es. prima di ripristino da Excel).
    Nome file: pre_excel_restore_YYYYMMDD_HHMMSS.db
    Ritorna il path della copia creata.
    """
    safety_dir.mkdir(parents=True, exist_ok=True)
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    safety = safety_dir / f"pre_excel_restore_{ts}.db"
    if db_path.exists():
        shutil.copy2(db_path, safety)
    return safety


def _parse_mezzo_from_filename(excel_path: Path) -> tuple[str, str]:
    """
    Estrae sigla e targa dal nome file esportato: Viaggi_Sigla_Targa_YYYYMMDD.xlsx
    Es. Viaggi_SV_26_-_FZ_103_RC_20250129.xlsx -> ("SV 26", "FZ 103 RC")
    """
    name = excel_path.stem  # Viaggi_SV_26_-_FZ_103_RC_20250129
    if not name.startswith("Viaggi_"):
        return ("", "")
    rest = name[7:]  # SV_26_-_FZ_103_RC_20250129
    # Ultimo segmento se è 8 cifre = data
    parts = rest.split("_")
    if parts and len(parts[-1]) == 8 and parts[-1].isdigit():
        display = " ".join(parts[:-1])  # SV 26 - FZ 103 RC (se c'era _ tra le parti)
    else:
        display = " ".join(parts)
    if " - " in display:
        sigla, _, targa = display.partition(" - ")
        return (sigla.strip(), targa.strip())
    return (display.strip(), "")


def read_and_validate_excel(excel_path: Path) -> tuple[Any, str, str]:
    """
    Legge l'Excel e valida le colonne. Converte tipi (data, ora, int, bool).
    Ritorna: (df con colonne parseate, sigla, targa).
    Solleva ValueError("File Excel non compatibile o corrotto") se le colonne non corrispondono.
    """
    import pandas as pd

    df = pd.read_excel(excel_path, sheet_name="Viaggi", engine="openpyxl")
    if list(df.columns) != EXCEL_IMPORT_COLUMNS:
        raise ValueError("File Excel non compatibile o corrotto")

    # Parse Data
    def to_date(val):
        if pd.isna(val):
            return None
        if hasattr(val, "date"):
            return val.date()
        if isinstance(val, str):
            try:
                return dt.datetime.strptime(val[:10], "%Y-%m-%d").date()
            except Exception:
                return None
        return None

    def to_time(val):
        if pd.isna(val):
            return None
        if hasattr(val, "time"):
            return val.time()
        if isinstance(val, str) and val.strip():
            try:
                parts = val.strip().split(":")
                if len(parts) >= 2:
                    h, m = int(parts[0]), int(parts[1])
                    return dt.time(h, m, 0)
            except Exception:
                pass
        return None

    def to_int(val):
        if pd.isna(val):
            return None
        try:
            return int(float(val))
        except (ValueError, TypeError):
            return None

    df["Data"] = df["Data"].map(to_date)
    df["Ora inizio servizio"] = df["Ora inizio servizio"].map(to_time)
    df["Ora fine servizio"] = df["Ora fine servizio"].map(to_time)
    df["KM in uscita"] = df["KM in uscita"].map(to_int)
    df["KM in entrata"] = df["KM in entrata"].map(to_int)
    df["KM servizio"] = df["KM servizio"].map(to_int)
    df["Viaggio registrato"] = df["Viaggio registrato"].fillna("").astype(str).str.strip().str.upper() == "SÌ"

    sigla, targa = _parse_mezzo_from_filename(excel_path)
    return df, sigla, targa
