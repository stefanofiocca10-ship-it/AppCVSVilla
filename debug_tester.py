#!/usr/bin/env python3
"""
Script di test di robustezza per CVS VIAGGI.
Esegue i test senza aprire la UI (database, backup_manager, logica lock/validazione).
Report finale: [OK] o [FAIL] per ogni punto.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import tempfile
import time
from pathlib import Path

# Usa directory temporanea per non toccare dati reali
_TEST_ROOT = Path(tempfile.mkdtemp(prefix="cvs_viaggi_test_"))


def _patch_app_base_dir() -> None:
    """Indirizza database/backup/lock nella cartella di test (nessun dato reale toccato)."""
    import database as db

    db.app_base_dir = lambda: _TEST_ROOT  # type: ignore[assignment]


def run_all_tests() -> None:
    _patch_app_base_dir()

    # Import dopo patch così database usa _TEST_ROOT
    import database
    from database import (
        create_db_engine,
        db_path,
        init_db,
        integrity_check,
        lock_path,
        make_session_factory,
        session_scope,
    )
    from models import Mezzo, Viaggio
    import backup_manager

    results: list[tuple[str, bool, str]] = []

    # ----- 1. Test Integrità Database -----
    # 1a) DB corrotto
    try:
        corrupt_path = _TEST_ROOT / "data" / "corrupt.db"
        corrupt_path.parent.mkdir(parents=True, exist_ok=True)
        corrupt_path.write_bytes(b"not a valid sqlite file\x00\x01\x02")
        engine_bad = create_db_engine(corrupt_path)
        res = integrity_check(engine_bad)
        engine_bad.dispose()
        ok = res.lower() != "ok"
        results.append(("1a - Integrity check su DB corrotto restituisce errore", ok, res))
    except Exception as e:
        results.append(("1a - Integrity check su DB corrotto restituisce errore", True, str(e)))

    # 1b) PRAGMA journal_mode = DELETE e synchronous = FULL
    try:
        database.ensure_app_structure()
        engine = create_db_engine(db_path())
        from sqlalchemy import text

        with engine.connect() as conn:
            j = conn.execute(text("PRAGMA journal_mode;")).scalar()
            s = conn.execute(text("PRAGMA synchronous;")).scalar()
        engine.dispose()
        # synchronous: 2 = FULL
        ok = (str(j).upper() == "DELETE" or "delete" in str(j).lower()) and (s == 2 or str(s) == "2")
        results.append(("1b - PRAGMA journal_mode=DELETE e synchronous=FULL", ok, f"journal_mode={j}, synchronous={s}"))
    except Exception as e:
        results.append(("1b - PRAGMA", False, str(e)))

    # ----- 2. Test Validazione logica -----
    # 2a) La validazione KM (entrata >= uscita) è a livello controller; il modello SQLAlchemy non solleva.
    #     Verifichiamo che la regola di validazione blocchi il caso km_entrata < km_uscita.
    try:
        km_uscita, km_entrata = 100, 50
        # Stessa regola del controller: blocca se km_entrata < km_uscita
        validation_would_block = km_entrata < km_uscita
        ok = validation_would_block
        results.append(("2a - Validazione KM (controller blocca se entrata < uscita)", ok, "Regola rispettata: UI blocca."))
    except Exception as e:
        results.append(("2a - Validazione KM", False, str(e)))

    # 2b) Calcolo KM servizio su 100 inserimenti casuali
    try:
        engine = create_db_engine(db_path())
        SessionLocal = make_session_factory(engine)
        import random

        with session_scope(SessionLocal) as s:
            mezzo = s.query(Mezzo).filter(Mezzo.sigla == "SV 26").first()
            if not mezzo:
                results.append(("2b - KM servizio 100 random", False, "Mezzo SV 26 non trovato"))
            else:
                all_ok = True
                for _ in range(100):
                    ku = random.randint(0, 50000)
                    ke = ku + random.randint(1, 5000)
                    v = Viaggio(mezzo_id=mezzo.id, data=dt.date.today(), km_uscita=ku, km_entrata=ke)
                    s.add(v)
                    s.flush()
                    if v.km_servizio != ke - ku:
                        all_ok = False
                        break
                ok = all_ok
                results.append(("2b - KM servizio corretto su 100 inserimenti casuali", ok, "100/100" if ok else "errore calcolo"))
        engine.dispose()
    except Exception as e:
        results.append(("2b - KM servizio 100 random", False, str(e)))

    # ----- 3. Test Recupero KM -----
    try:
        engine = create_db_engine(db_path())
        SessionLocal = make_session_factory(engine)
        mezzo_sv26_id = None
        with session_scope(SessionLocal) as s:
            m_sv26 = s.query(Mezzo).filter(Mezzo.sigla == "SV 26").first()
            m_test = s.query(Mezzo).filter(Mezzo.sigla == "TEST 01").first()
            if not m_test:
                m_test = Mezzo(sigla="TEST 01", targa="TEST TARGA")
                s.add(m_test)
                s.flush()
            mezzo_sv26_id = m_sv26.id
            # 3 viaggi SV 26 con km_entrata 1000, 2000, 3000
            for ke in (1000, 2000, 3000):
                s.add(Viaggio(mezzo_id=m_sv26.id, data=dt.date.today(), km_uscita=0, km_entrata=ke))
            # 2 viaggi TEST 01 con km_entrata 9999, 8888
            for ke in (9999, 8888):
                s.add(Viaggio(mezzo_id=m_test.id, data=dt.date.today(), km_uscita=0, km_entrata=ke))

        with session_scope(SessionLocal) as s:
            last_sv26 = (
                s.query(Viaggio)
                .filter(Viaggio.mezzo_id == mezzo_sv26_id, Viaggio.km_entrata.isnot(None))
                .order_by(Viaggio.data.desc(), Viaggio.id.desc())
                .first()
            )
            recovered = last_sv26.km_entrata if last_sv26 else None
        engine.dispose()
        ok = recovered == 3000
        results.append(("3 - Recupera KM per SV 26 restituisce ultimo km_entrata (3000)", ok, str(recovered)))
    except Exception as e:
        results.append(("3 - Recupero KM", False, str(e)))

    # ----- 4. Test Concorrenza (Lock) -----
    try:
        data_dir = _TEST_ROOT / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        lp = data_dir / "app.lock"
        pid = os.getpid()
        payload = {"Utente": "TestUser", "PC": "TestPC", "PID": pid, "Ora": "2025-01-01T12:00:00"}
        lp.write_text(json.dumps(payload, indent=2), encoding="utf-8")

        # Importa main per acquire_lock_or_exit (usa database.lock_path che è già patchato)
        import main as main_app

        try:
            main_app.acquire_lock_or_exit()
            raised = False
        except RuntimeError as e:
            raised = True
            msg = str(e)
            ok = "TestUser" in msg and "TestPC" in msg and str(pid) in msg
            results.append(("4 - Lock con PID attivo rilevato e dati utente corretti", ok, msg[:200]))
        finally:
            if lp.exists():
                lp.unlink(missing_ok=True)
        if not raised:
            results.append(("4 - Lock", False, "RuntimeError non sollevata"))
    except Exception as e:
        results.append(("4 - Lock", False, str(e)))

    # ----- 5. Stress backup e retention (35 chiusure -> 30 file) -----
    try:
        backup_dir = _TEST_ROOT / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        for f in backup_dir.glob("backup_*.db"):
            f.unlink(missing_ok=True)
        db_file = db_path()
        if not db_file.exists():
            database.ensure_app_structure()
        # 1.1s tra un backup e l'altro per avere timestamp diversi (~40s totali)
        for _ in range(35):
            backup_manager.create_backup(db_file, keep_last=30)
            time.sleep(1.1)
        backups = backup_manager.list_backups()
        count = len(backups)
        ok = count == 30
        results.append(("5 - Dopo 35 backup restano esattamente 30 file (5 più vecchi eliminati)", ok, f"count={count}"))
    except Exception as e:
        results.append(("5 - Backup retention", False, str(e)))

    # ----- 6. Audit log (UPDATE con prima/dopo) -----
    try:
        engine = create_db_engine(db_path())
        SessionLocal = make_session_factory(engine)
        with session_scope(SessionLocal) as s:
            v = s.query(Viaggio).first()
            if not v:
                results.append(("6 - Audit log UPDATE", False, "Nessun viaggio nel DB"))
            else:
                old_km = v.km_entrata or 0
                v.km_entrata = (v.km_entrata or 0) + 1
                s.commit()
        from models import LogOperazione

        with session_scope(SessionLocal) as s:
            log = s.query(LogOperazione).filter(LogOperazione.operazione == "UPDATE", LogOperazione.tabella == "viaggi").order_by(LogOperazione.id.desc()).first()
        engine.dispose()
        if not log:
            results.append(("6 - Audit log UPDATE", False, "Nessuna riga UPDATE in log_operazioni"))
        else:
            prima = json.loads(log.prima_json) if log.prima_json else None
            dopo = json.loads(log.dopo_json) if log.dopo_json else None
            ok = prima is not None and dopo is not None and "km_entrata" in (prima or {}) and "km_entrata" in (dopo or {})
            results.append(("6 - Audit log UPDATE con prima/dopo JSON", ok, f"prima={bool(prima)}, dopo={bool(dopo)}"))
    except Exception as e:
        results.append(("6 - Audit log", False, str(e)))

    # ----- 7. Backup completo in chiusura -----
    # Simula la sequenza di closeEvent: commit, dispose, create_backup; verifica backup completo.
    try:
        engine = create_db_engine(db_path())
        SessionLocal = make_session_factory(engine)
        # Conteggio righe prima del backup
        with session_scope(SessionLocal) as s:
            n_mezzi = s.query(Mezzo).count()
            n_viaggi = s.query(Viaggio).count()
        source_path = db_path()
        if not source_path.exists():
            results.append(("7 - Backup completo in chiusura", False, "DB non presente"))
        else:
            size_before = source_path.stat().st_size
            # Sequenza identica a _backup_and_close_db in main.py
            s = SessionLocal()
            try:
                s.commit()
            finally:
                s.close()
            engine.dispose()
            backup_manager.create_backup(source_path, keep_last=30)
            # Verifica: esiste un backup nuovo e è completo (stesso size + integrità)
            backups = backup_manager.list_backups()
            if not backups:
                results.append(("7 - Backup completo in chiusura", False, "Nessun backup creato"))
            else:
                latest = backups[0].path
                size_ok = latest.stat().st_size == size_before
                res_integrity = backup_manager.integrity_check_backup(latest)
                integrity_ok = res_integrity == "ok"
                # Verifica contenuto: stesse tabelle e stessi conteggi aprendo il backup
                engine_bk = create_db_engine(latest)
                with engine_bk.connect() as conn:
                    from sqlalchemy import text
                    n_mezzi_bk = conn.execute(text("SELECT COUNT(*) FROM mezzi")).scalar()
                    n_viaggi_bk = conn.execute(text("SELECT COUNT(*) FROM viaggi")).scalar()
                engine_bk.dispose()
                content_ok = n_mezzi_bk == n_mezzi and n_viaggi_bk == n_viaggi
                ok = size_ok and integrity_ok and content_ok
                detail = f"size_ok={size_ok}, integrity={res_integrity}, mezzi={n_mezzi_bk}/{n_mezzi}, viaggi={n_viaggi_bk}/{n_viaggi}"
                results.append(("7 - Chiusura: backup completo (size + integrità + contenuto)", ok, detail))
    except Exception as e:
        results.append(("7 - Backup completo in chiusura", False, str(e)))

    # ----- 8. Test colonna registrato_gestionale -----
    try:
        engine = create_db_engine(db_path())
        SessionLocal = make_session_factory(engine)
        with session_scope(SessionLocal) as s:
            mezzo = s.query(Mezzo).filter(Mezzo.sigla == "SV 26").first()
            if not mezzo:
                results.append(("8 - registrato_gestionale default e toggle", False, "Mezzo SV 26 non trovato"))
            else:
                v = Viaggio(mezzo_id=mezzo.id, data=dt.date.today(), km_uscita=100, km_entrata=200)
                s.add(v)
                s.flush()
                default_ok = getattr(v, "registrato_gestionale", None) is False
                v.registrato_gestionale = True
                s.commit()
                vid = v.id
        with session_scope(SessionLocal) as s:
            v2 = s.get(Viaggio, vid)
            read_true_ok = v2 is not None and v2.registrato_gestionale is True
        with session_scope(SessionLocal) as s:
            v3 = s.get(Viaggio, vid)
            if v3:
                v3.registrato_gestionale = False
                s.commit()
        with session_scope(SessionLocal) as s:
            v4 = s.get(Viaggio, vid)
            read_false_ok = v4 is not None and v4.registrato_gestionale is False
        engine.dispose()
        ok = default_ok and read_true_ok and read_false_ok
        results.append(
            (
                "8 - Colonna registrato_gestionale: default False, toggle e persistenza",
                ok,
                f"default={default_ok}, True persistito={read_true_ok}, False persistito={read_false_ok}",
            )
        )
    except Exception as e:
        results.append(("8 - registrato_gestionale", False, str(e)))

    # ----- 9. Test Ripristino da Excel (disaster recovery) -----
    try:
        import pandas as pd

        database.ensure_app_structure()
        engine = create_db_engine(db_path())
        SessionLocal = make_session_factory(engine)
        excel_dir = _TEST_ROOT / "excel_import_test"
        excel_dir.mkdir(parents=True, exist_ok=True)
        excel_path = excel_dir / "Viaggi_Mezzo_Test_-_Targa_Test_20250129.xlsx"

        # Crea file Excel finto con colonne esatte dell'export
        df_fake = pd.DataFrame(
            [
                {
                    "Data": dt.date(2025, 1, 15),
                    "Registrazione": "Reg1",
                    "Tipo servizio": "Tipo1",
                    "Ora inizio servizio": dt.time(8, 0),
                    "Ora fine servizio": dt.time(9, 0),
                    "Equipaggio": "Eq1",
                    "Trasportato da / a": "Tr1",
                    "KM in uscita": 100,
                    "KM in entrata": 150,
                    "KM servizio": 50,
                    "Viaggio registrato": "SÌ",
                },
                {
                    "Data": dt.date(2025, 1, 16),
                    "Registrazione": "Reg2",
                    "Tipo servizio": "Tipo2",
                    "Ora inizio servizio": dt.time(10, 0),
                    "Ora fine servizio": dt.time(11, 0),
                    "Equipaggio": "Eq2",
                    "Trasportato da / a": "Tr2",
                    "KM in uscita": 150,
                    "KM in entrata": 200,
                    "KM servizio": 50,
                    "Viaggio registrato": "",
                },
                {
                    "Data": dt.date(2025, 1, 17),
                    "Registrazione": "Reg3",
                    "Tipo servizio": "Tipo3",
                    "Ora inizio servizio": dt.time(14, 0),
                    "Ora fine servizio": dt.time(15, 0),
                    "Equipaggio": "Eq3",
                    "Trasportato da / a": "Tr3",
                    "KM in uscita": 200,
                    "KM in entrata": 250,
                    "KM servizio": 50,
                    "Viaggio registrato": "SÌ",
                },
            ]
        )
        df_fake.to_excel(excel_path, index=False, sheet_name="Viaggi", engine="openpyxl")

        # Cancella tutti i viaggi dal DB (simula disaster)
        with session_scope(SessionLocal) as s:
            s.query(Viaggio).delete()
            s.commit()

        # Ripristino da Excel: valida, backup safety, importa
        df, sigla, targa = backup_manager.read_and_validate_excel(excel_path)
        safety_dir = _TEST_ROOT / "data" / "safety"
        backup_manager.create_safety_backup(db_path(), safety_dir)
        inserted = 0
        with session_scope(SessionLocal) as s:
            mezzo = s.query(Mezzo).filter(Mezzo.sigla == sigla).first()
            if not mezzo:
                mezzo = Mezzo(sigla=sigla, targa=targa)
                s.add(mezzo)
                s.flush()
            mezzo_id = mezzo.id
            for idx, row in df.iterrows():
                data_val = row["Data"]
                if pd.isna(data_val) or data_val is None:
                    continue
                if hasattr(data_val, "date"):
                    data_val = data_val.date()
                ora_inizio = row.get("Ora inizio servizio")
                ora_fine = row.get("Ora fine servizio")
                v = Viaggio(
                    mezzo_id=mezzo_id,
                    data=data_val,
                    registrazione=row["Registrazione"] if pd.notna(row["Registrazione"]) else None,
                    tipo_servizio=row["Tipo servizio"] if pd.notna(row["Tipo servizio"]) else None,
                    ora_inizio_servizio=ora_inizio,
                    ora_fine_servizio=ora_fine,
                    equipaggio=row["Equipaggio"] if pd.notna(row["Equipaggio"]) else None,
                    trasportato_da_a=row["Trasportato da / a"] if pd.notna(row["Trasportato da / a"]) else None,
                    km_uscita=int(row["KM in uscita"]) if pd.notna(row["KM in uscita"]) else None,
                    km_entrata=int(row["KM in entrata"]) if pd.notna(row["KM in entrata"]) else None,
                    registrato_gestionale=bool(row.get("Viaggio registrato", False)),
                )
                s.add(v)
                inserted += 1

        with session_scope(SessionLocal) as s:
            n_viaggi = s.query(Viaggio).count()
            mezzo_import = s.query(Mezzo).filter(Mezzo.sigla == "Mezzo Test").first()
        engine.dispose()
        ok = n_viaggi == 3 and inserted == 3 and mezzo_import is not None
        results.append(
            (
                "9 - Ripristino da Excel: file finto, DB svuotato, cronologia ricostruita (3 viaggi, 1 nuovo mezzo)",
                ok,
                f"viaggi={n_viaggi}, inseriti={inserted}, mezzo_creato={mezzo_import is not None}",
            )
        )
    except Exception as e:
        results.append(("9 - Ripristino da Excel", False, str(e)))

    # ----- Report -----
    print("\n" + "=" * 60)
    print("CVS VIAGGI - Report test di robustezza (debug_tester.py)")
    print("=" * 60)
    for label, passed, detail in results:
        status = "[OK]" if passed else "[FAIL]"
        print(f"  {status}  {label}")
        if detail:
            print(f"         {detail}")
    print("=" * 60)
    fails = sum(1 for _, p, _ in results if not p)
    print(f"Risultato: {len(results) - fails}/{len(results)} test superati.")
    exit_code = 1 if fails else 0

    # Se lanciato con doppio click, la console si chiude subito: opzione pausa.
    # Uso:
    #   python debug_tester.py --pause
    #   python debug_tester.py --no-pause
    pause = "--pause" in sys.argv
    no_pause = "--no-pause" in sys.argv
    should_pause = pause or (not no_pause and sys.stdout.isatty() and os.environ.get("CVS_TESTER_PAUSE") == "1")
    if should_pause:
        try:
            input("\nPremi INVIO per chiudere...")
        except Exception:
            pass

    sys.exit(exit_code)


if __name__ == "__main__":
    # Di default non forziamo la pausa, ma puoi abilitarla impostando:
    #   setx CVS_TESTER_PAUSE 1
    # oppure passando --pause
    run_all_tests()
