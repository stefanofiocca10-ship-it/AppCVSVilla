from __future__ import annotations

import atexit
import datetime as dt
import getpass
import json
import os
import socket
import sys
from pathlib import Path

import psutil
from PyQt5.QtCore import QDate, QTime, Qt
from PyQt5.QtGui import QBrush, QColor, QPixmap
from PyQt5.QtCore import QCoreApplication, QPoint
from PyQt5.QtWidgets import QApplication, QFileDialog, QMenu, QMessageBox, QSplashScreen, QTableWidgetItem

import backup_manager
from database import (
    app_base_dir,
    assets_dir,
    create_db_engine,
    db_path,
    ensure_app_structure,
    init_db,
    lock_path,
    make_session_factory,
    session_scope,
)
from database import integrity_check as db_integrity_check
from models import Mezzo, Viaggio
from ui_main import AddMezzoDialog, BrandColors, MainWindow, ManualeDialog, RestoreBackupDialog


BASE_DIR = app_base_dir()


def resource_path(relative: str) -> Path:
    """
    Percorso risorse compatibile con PyInstaller onefile.
    - In build: sys._MEIPASS punta alla cartella temporanea estratta.
    - In sviluppo: BASE_DIR.
    """
    base = Path(getattr(sys, "_MEIPASS", str(BASE_DIR))).resolve()
    return base / relative


LOGO_PATH = resource_path("assets/images.jpg")
MANUALE_PATH = resource_path("assets/manuale_uso.html")


def _now_iso() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def _lock_payload(pid: int) -> dict:
    return {
        "Utente": getpass.getuser(),
        "PC": socket.gethostname(),
        "PID": pid,
        "Ora": _now_iso(),
    }


def _is_pid_running(pid: int) -> bool:
    try:
        p = psutil.Process(pid)
        return p.is_running() and p.status() != psutil.STATUS_ZOMBIE
    except Exception:
        return False


def acquire_lock_or_exit() -> None:
    lp = lock_path()
    lp.parent.mkdir(parents=True, exist_ok=True)

    if lp.exists():
        try:
            data = json.loads(lp.read_text(encoding="utf-8"))
            pid = int(data.get("PID", -1))
        except Exception:
            pid = -1
            data = None

        if pid > 0 and _is_pid_running(pid):
            # App già in uso
            who = data or {}
            raise RuntimeError(
                "Applicazione già in uso.\n\n"
                f"Utente: {who.get('Utente','?')}\n"
                f"PC: {who.get('PC','?')}\n"
                f"PID: {who.get('PID','?')}\n"
                f"Ora: {who.get('Ora','?')}"
            )

        # lock stale -> rimuovi
        try:
            lp.unlink(missing_ok=True)
        except Exception:
            pass

    lp.write_text(json.dumps(_lock_payload(os.getpid()), ensure_ascii=False, indent=2), encoding="utf-8")


def release_lock() -> None:
    try:
        lock_path().unlink(missing_ok=True)
    except Exception:
        pass


def _check_writable_dir(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    probe = root / ".__write_test__"
    try:
        probe.write_text("ok", encoding="utf-8")
    finally:
        try:
            probe.unlink(missing_ok=True)
        except Exception:
            pass


def preflight_or_raise() -> None:
    """
    Controlli di boot (prima della UI):
    - permessi scrittura nella directory di lavoro
    - crea /data, /backups, /assets
    - crea DB se manca
    - verifica dipendenze e integrità DB
    """
    # directory lavoro
    _check_writable_dir(BASE_DIR)

    # cartelle richieste + DB bootstrap
    ensure_app_structure()

    # dipendenze critiche (verifica esplicita)
    try:
        import pandas  # noqa: F401
        import openpyxl  # noqa: F401
        import sqlalchemy  # noqa: F401
    except Exception as e:
        raise RuntimeError(f"Dipendenze mancanti/non valide: {e}") from e

    # integrità DB (corruzione)
    engine = create_db_engine()
    try:
        res = db_integrity_check(engine)
        if res != "ok":
            raise RuntimeError(f"Database corrotto (integrity_check={res}).")
    finally:
        engine.dispose()


def _show_critical_and_exit(message: str) -> int:
    # serve un QApplication per QMessageBox
    app = QApplication.instance() or QApplication(sys.argv)
    QMessageBox.critical(None, "CVS VIAGGI - Errore", message)
    return 2


def _install_global_exception_hook() -> None:
    orig = sys.excepthook

    def hook(exc_type, exc, tb):  # noqa: ANN001
        try:
            release_lock()
        finally:
            try:
                app = QApplication.instance() or QApplication(sys.argv)
                QMessageBox.critical(
                    None,
                    "CVS VIAGGI - Errore",
                    f"Errore non gestito:\n\n{exc}",
                )
            except Exception:
                pass
            orig(exc_type, exc, tb)

    sys.excepthook = hook


class Controller:
    def __init__(self, win: MainWindow, SessionLocal) -> None:  # noqa: ANN001
        self.win = win
        self.SessionLocal = SessionLocal
        self._current_mezzo_id: int | None = None
        self._selected_viaggio_id: int | None = None

        self._wire()
        self._init_ui_state()
        self.reload_mezzi()

    def _wire(self) -> None:
        w = self.win

        w.btn_today.clicked.connect(self.set_today)
        w.km_uscita.valueChanged.connect(self._recalc_km_servizio)
        w.km_entrata.valueChanged.connect(self._recalc_km_servizio)

        w.btn_new_mezzo.clicked.connect(self.add_mezzo)
        w.cmb_mezzo.currentIndexChanged.connect(self.on_mezzo_changed)
        w.btn_recupera_km.clicked.connect(self.recupera_km)

        w.btn_add.clicked.connect(self.add_viaggio)
        w.btn_update.clicked.connect(self.update_viaggio)
        w.btn_delete.clicked.connect(self.delete_viaggio)
        w.btn_clear.clicked.connect(self.clear_form)

        w.table.itemSelectionChanged.connect(self.on_row_selected)
        w.table.setContextMenuPolicy(Qt.CustomContextMenu)
        w.table.customContextMenuRequested.connect(self.on_table_context_menu)

        w.btn_export.clicked.connect(self.export_excel)
        w.btn_restore.clicked.connect(self.open_restore_dialog)
        w.btn_manuale.clicked.connect(self.open_manuale_dialog)

    def _init_ui_state(self) -> None:
        self.set_today()
        self.win.ora_inizio.setTime(QTime(0, 0))
        self.win.ora_fine.setTime(QTime(0, 0))
        self._recalc_km_servizio()
        self._selected_viaggio_id = None
        self.win.btn_update.setEnabled(False)
        self.win.btn_update.setVisible(False)
        self.win.btn_delete.setEnabled(False)
        self.win.btn_delete.setVisible(False)
        self._clear_validation_marks()

    def _set_error(self, widget, is_error: bool) -> None:  # noqa: ANN001
        try:
            widget.setProperty("error", bool(is_error))
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()
        except Exception:
            pass

    def _clear_validation_marks(self) -> None:
        w = self.win
        for wid in (w.date, w.km_uscita, w.km_entrata, w.ora_inizio, w.ora_fine, w.cmb_mezzo):
            self._set_error(wid, False)

    def _validate_form_or_show(self) -> bool:
        """
        Validazione logica/UX prima del salvataggio:
        - KM entrata >= KM uscita
        - Ora fine > Ora inizio (se valorizzate)
        - Campi obbligatori: Data, KM uscita, KM entrata, Targa Mezzo
        """
        self._clear_validation_marks()
        w = self.win
        errors: list[str] = []

        # Mezzo selezionato + targa non vuota
        mezzo_id = self._current_mezzo_id
        mezzo_ok = True
        targa_ok = True
        if mezzo_id is None:
            mezzo_ok = False
            targa_ok = False
        else:
            with session_scope(self.SessionLocal) as s:
                m = s.get(Mezzo, mezzo_id)
            if not m:
                mezzo_ok = False
                targa_ok = False
            else:
                if not (m.targa and str(m.targa).strip()):
                    targa_ok = False

        if not mezzo_ok or not targa_ok:
            self._set_error(w.cmb_mezzo, True)
            errors.append("Errore: Targa Mezzo obbligatoria (seleziona un mezzo valido).")

        # Data (obbligatoria)
        try:
            qd = w.date.date()
            _ = dt.date(qd.year(), qd.month(), qd.day())
        except Exception:
            self._set_error(w.date, True)
            errors.append("Errore: la Data è obbligatoria.")

        # KM check
        kmu = int(w.km_uscita.value())
        kme = int(w.km_entrata.value())
        if kme < kmu:
            self._set_error(w.km_entrata, True)
            self._set_error(w.km_uscita, True)
            errors.append("Errore: i chilometri di entrata non possono essere inferiori a quelli di uscita")

        # Orari: se entrambi 00:00, consideriamo "non impostati"
        ti = w.ora_inizio.time()
        tf = w.ora_fine.time()
        start = dt.time(ti.hour(), ti.minute(), 0)
        end = dt.time(tf.hour(), tf.minute(), 0)
        if not (start == dt.time(0, 0) and end == dt.time(0, 0)):
            if end <= start:
                self._set_error(w.ora_inizio, True)
                self._set_error(w.ora_fine, True)
                errors.append("Errore: l' Ora fine servizio deve essere successiva all' Ora inizio servizio")

        if errors:
            w.show_error("Validazione dati", "\n".join(errors))
            return False
        return True

    def set_today(self) -> None:
        self.win.date.setDate(QDate.currentDate())

    def reload_mezzi(self) -> None:
        with session_scope(self.SessionLocal) as s:
            mezzi = s.query(Mezzo).order_by(Mezzo.sigla.asc()).all()

        self.win.cmb_mezzo.blockSignals(True)
        try:
            self.win.cmb_mezzo.clear()
            for m in mezzi:
                self.win.cmb_mezzo.addItem(m.display_name(), m.id)
        finally:
            self.win.cmb_mezzo.blockSignals(False)

        if mezzi:
            # ripristina ultimo mezzo selezionato (se presente)
            saved = None
            try:
                saved = self.win.get_saved_mezzo_id()
            except Exception:
                saved = None
            if saved is not None:
                for i in range(self.win.cmb_mezzo.count()):
                    if int(self.win.cmb_mezzo.itemData(i)) == int(saved):
                        self.win.cmb_mezzo.setCurrentIndex(i)
                        break

            self._current_mezzo_id = int(self.win.cmb_mezzo.currentData())
            self.reload_viaggi()

    def on_mezzo_changed(self) -> None:
        mezzo_id = self.win.cmb_mezzo.currentData()
        self._current_mezzo_id = int(mezzo_id) if mezzo_id is not None else None
        self._clear_validation_marks()
        self.clear_form()
        self.reload_viaggi()

    def reload_viaggi(self) -> None:
        if self._current_mezzo_id is None:
            self.win.table.setRowCount(0)
            return

        with session_scope(self.SessionLocal) as s:
            rows = (
                s.query(Viaggio)
                .filter(Viaggio.mezzo_id == self._current_mezzo_id)
                .order_by(Viaggio.data.asc(), Viaggio.id.asc())
                .all()
            )

        AZZURRO_PASTELLO = QColor("#E1F5FE")
        brush_registrato = QBrush(AZZURRO_PASTELLO)

        t = self.win.table
        t.setRowCount(0)
        for v in rows:
            r = t.rowCount()
            t.insertRow(r)

            def set_item(col: int, text: str) -> None:
                it = QTableWidgetItem(text)
                it.setData(Qt.UserRole, v.id)
                t.setItem(r, col, it)

            set_item(0, v.data.strftime("%Y-%m-%d"))
            set_item(1, v.registrazione or "")
            set_item(2, v.tipo_servizio or "")
            set_item(3, v.ora_inizio_servizio.strftime("%H:%M") if v.ora_inizio_servizio else "")
            set_item(4, v.ora_fine_servizio.strftime("%H:%M") if v.ora_fine_servizio else "")
            set_item(5, v.equipaggio or "")
            set_item(6, v.trasportato_da_a or "")
            set_item(7, "" if v.km_uscita is None else str(v.km_uscita))
            set_item(8, "" if v.km_entrata is None else str(v.km_entrata))
            set_item(9, "" if v.km_servizio is None else str(v.km_servizio))

            if getattr(v, "registrato_gestionale", False):
                for c in range(t.columnCount()):
                    item = t.item(r, c)
                    if item:
                        item.setBackground(brush_registrato)

        t.resizeColumnsToContents()
        self.win.lbl_status.setText(f"Record: {len(rows)}")

    def _recalc_km_servizio(self) -> None:
        kmu = self.win.km_uscita.value()
        kme = self.win.km_entrata.value()
        # se uno dei due è 0 ma l'utente non l'ha impostato? qui 0 è un valore valido.
        self.win.km_servizio.setText(str(kme - kmu))

    def _read_form(self) -> dict:
        qd = self.win.date.date()
        data = dt.date(qd.year(), qd.month(), qd.day())

        def time_or_none(qt: QTime):
            # consideriamo 00:00 come "non impostato" se i campi sono vuoti? PyQt5 non ha empty.
            # per semplicità: salva sempre l'orario (anche 00:00).
            return dt.time(qt.hour(), qt.minute(), 0)

        return {
            "data": data,
            "registrazione": self.win.registrazione.text().strip() or None,
            "tipo_servizio": self.win.tipo_servizio.text().strip() or None,
            "ora_inizio_servizio": time_or_none(self.win.ora_inizio.time()),
            "ora_fine_servizio": time_or_none(self.win.ora_fine.time()),
            "equipaggio": self.win.equipaggio.text().strip() or None,
            "trasportato_da_a": self.win.trasportato.text().strip() or None,
            "km_uscita": int(self.win.km_uscita.value()),
            "km_entrata": int(self.win.km_entrata.value()),
        }

    def clear_form(self) -> None:
        w = self.win
        self._selected_viaggio_id = None
        w.registrazione.clear()
        w.tipo_servizio.clear()
        w.equipaggio.clear()
        w.trasportato.clear()
        w.km_uscita.setValue(0)
        w.km_entrata.setValue(0)
        self._recalc_km_servizio()
        self._clear_validation_marks()
        w.btn_update.setEnabled(False)
        w.btn_update.setVisible(False)
        w.btn_delete.setEnabled(False)
        w.btn_delete.setVisible(False)
        w.btn_add.setEnabled(True)
        w.table.clearSelection()

    def on_row_selected(self) -> None:
        items = self.win.table.selectedItems()
        if not items:
            self.win.btn_add.setEnabled(True)
            self.win.btn_update.setEnabled(False)
            self.win.btn_update.setVisible(False)
            self.win.btn_delete.setEnabled(False)
            self.win.btn_delete.setVisible(False)
            self._selected_viaggio_id = None
            return
        viaggio_id = items[0].data(Qt.UserRole)
        if viaggio_id is None:
            self.win.btn_update.setEnabled(False)
            self.win.btn_update.setVisible(False)
            self.win.btn_delete.setEnabled(False)
            self.win.btn_delete.setVisible(False)
            return
        self._selected_viaggio_id = int(viaggio_id)

        with session_scope(self.SessionLocal) as s:
            v = s.get(Viaggio, self._selected_viaggio_id)
            if not v:
                return

        self.win.date.setDate(QDate(v.data.year, v.data.month, v.data.day))
        self.win.registrazione.setText(v.registrazione or "")
        self.win.tipo_servizio.setText(v.tipo_servizio or "")
        self.win.ora_inizio.setTime(QTime(v.ora_inizio_servizio.hour, v.ora_inizio_servizio.minute) if v.ora_inizio_servizio else QTime(0, 0))
        self.win.ora_fine.setTime(QTime(v.ora_fine_servizio.hour, v.ora_fine_servizio.minute) if v.ora_fine_servizio else QTime(0, 0))
        self.win.equipaggio.setText(v.equipaggio or "")
        self.win.trasportato.setText(v.trasportato_da_a or "")
        self.win.km_uscita.setValue(int(v.km_uscita or 0))
        self.win.km_entrata.setValue(int(v.km_entrata or 0))
        self._recalc_km_servizio()

        self.win.btn_add.setEnabled(False)
        self.win.btn_update.setEnabled(True)
        self.win.btn_update.setVisible(True)
        self.win.btn_delete.setEnabled(True)
        self.win.btn_delete.setVisible(True)

    def add_mezzo(self) -> None:
        dlg = AddMezzoDialog(self.win)
        if dlg.exec_() != dlg.Accepted:
            return
        sigla, targa = dlg.get_values()
        if not sigla or not targa:
            self.win.show_error("Errore", "Sigla e Targa sono obbligatorie.")
            return

        with session_scope(self.SessionLocal) as s:
            if s.query(Mezzo).filter(Mezzo.sigla == sigla).first():
                self.win.show_error("Errore", "Esiste già un mezzo con questa Sigla.")
                return
            s.add(Mezzo(sigla=sigla, targa=targa))

        self.reload_mezzi()

    def recupera_km(self) -> None:
        if self._current_mezzo_id is None:
            return
        with session_scope(self.SessionLocal) as s:
            last = (
                s.query(Viaggio)
                .filter(Viaggio.mezzo_id == self._current_mezzo_id, Viaggio.km_entrata.isnot(None))
                .order_by(Viaggio.data.desc(), Viaggio.id.desc())
                .first()
            )
        if last and last.km_entrata is not None:
            self.win.km_uscita.setValue(int(last.km_entrata))

    def add_viaggio(self) -> None:
        if self._current_mezzo_id is None:
            self.win.show_error("Errore", "Seleziona un mezzo.")
            return
        if not self._validate_form_or_show():
            return
        data = self._read_form()
        v = Viaggio(mezzo_id=self._current_mezzo_id, **data)
        with session_scope(self.SessionLocal) as s:
            s.add(v)
        self.reload_viaggi()
        self.clear_form()

    def update_viaggio(self) -> None:
        if self._selected_viaggio_id is None:
            return
        if not self._validate_form_or_show():
            return
        data = self._read_form()
        with session_scope(self.SessionLocal) as s:
            v = s.get(Viaggio, self._selected_viaggio_id)
            if not v:
                return
            for k, val in data.items():
                setattr(v, k, val)
        self.reload_viaggi()
        self.clear_form()

    def delete_viaggio(self) -> None:
        if self._selected_viaggio_id is None:
            return
        with session_scope(self.SessionLocal) as s:
            v = s.get(Viaggio, self._selected_viaggio_id)
            if v:
                s.delete(v)
        self.reload_viaggi()
        self.clear_form()

    def on_table_context_menu(self, pos: QPoint) -> None:
        idx = self.win.table.indexAt(pos)
        if not idx.isValid() or idx.row() < 0:
            return
        row = idx.row()
        item = self.win.table.item(row, 0)
        if not item:
            return
        viaggio_id = item.data(Qt.UserRole)
        if viaggio_id is None:
            return
        viaggio_id = int(viaggio_id)
        with session_scope(self.SessionLocal) as s:
            v = s.get(Viaggio, viaggio_id)
            is_registrato = v.registrato_gestionale if v else False
        menu = QMenu(self.win)
        label = "Segna come non registrato" if is_registrato else "Segna come registrato"
        action = menu.addAction(label)
        action.triggered.connect(lambda: self.toggle_registrato_gestionale(viaggio_id))
        menu.exec_(self.win.table.viewport().mapToGlobal(pos))

    def toggle_registrato_gestionale(self, viaggio_id: int) -> None:
        with session_scope(self.SessionLocal) as s:
            v = s.get(Viaggio, viaggio_id)
            if not v:
                return
            v.registrato_gestionale = not v.registrato_gestionale
        self.reload_viaggi()

    def export_excel(self) -> None:
        if self._current_mezzo_id is None:
            return
        import pandas as pd

        with session_scope(self.SessionLocal) as s:
            mezzo = s.get(Mezzo, self._current_mezzo_id)
            rows = (
                s.query(Viaggio)
                .filter(Viaggio.mezzo_id == self._current_mezzo_id)
                .order_by(Viaggio.data.asc(), Viaggio.id.asc())
                .all()
            )

        mezzo_name = (mezzo.display_name() if mezzo else "Mezzo").replace(" ", "_")
        today = dt.date.today().strftime("%Y%m%d")
        default_name = f"Viaggi_{mezzo_name}_{today}.xlsx"

        out, _ = QFileDialog.getSaveFileName(self.win, "Esporta Excel", default_name, "Excel (*.xlsx)")
        if not out:
            return

        df = pd.DataFrame(
            [
                {
                    "Data": v.data,
                    "Registrazione": v.registrazione,
                    "Tipo servizio": v.tipo_servizio,
                    "Ora inizio servizio": v.ora_inizio_servizio,
                    "Ora fine servizio": v.ora_fine_servizio,
                    "Equipaggio": v.equipaggio,
                    "Trasportato da / a": v.trasportato_da_a,
                    "KM in uscita": v.km_uscita,
                    "KM in entrata": v.km_entrata,
                    "KM servizio": v.km_servizio,
                    "Viaggio registrato": "SÌ" if getattr(v, "registrato_gestionale", False) else "",
                }
                for v in rows
            ]
        )
        from openpyxl.utils import get_column_letter

        with pd.ExcelWriter(out, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Viaggi")
            ws = writer.sheets["Viaggi"]
            min_width = 22
            for col_idx, column_cells in enumerate(ws.columns, start=1):
                cl = get_column_letter(col_idx)
                max_len = min_width
                for cell in column_cells:
                    try:
                        val_len = len(str(cell.value or ""))
                        if val_len > max_len:
                            max_len = min(val_len + 1, 50)
                    except Exception:
                        pass
                ws.column_dimensions[cl].width = max(max_len, min_width)
        self.win.show_info("Export", f"Esportazione completata:\n{out}")

    def _import_from_excel(self, excel_path: Path) -> None:
        """Ripristino disaster recovery da file Excel esportato dall'app."""
        import pandas as pd

        try:
            df, sigla, targa = backup_manager.read_and_validate_excel(excel_path)
        except ValueError as e:
            self.win.show_error("Errore", str(e))
            return
        except Exception as e:
            self.win.show_error("Errore", f"Impossibile leggere il file Excel:\n{e}")
            return

        if sigla is None or sigla == "":
            sigla = "Import"
        if targa is None or targa == "":
            targa = "Excel"

        safety_dir = BASE_DIR / "data" / "safety"
        safety_dir.mkdir(parents=True, exist_ok=True)
        safety_path = backup_manager.create_safety_backup(db_path(), safety_dir)
        self.win.show_info("Backup di emergenza", f"DB corrente salvato come:\n{safety_path}")

        inserted = 0
        updated = 0
        skipped = 0
        new_mezzi = 0
        duplicate_policy = None  # None = not yet asked, "overwrite", "skip"

        try:
            with session_scope(self.SessionLocal) as s:
                mezzo = s.query(Mezzo).filter(Mezzo.sigla == sigla).first()
                if not mezzo:
                    mezzo = Mezzo(sigla=sigla, targa=targa)
                    s.add(mezzo)
                    s.flush()
                    new_mezzi = 1
                mezzo_id = mezzo.id

                def _to_time(val):
                    if val is None or (hasattr(val, "__float__") and pd.isna(val)):
                        return None
                    if hasattr(val, "hour"):
                        return dt.time(val.hour, val.minute, val.second if hasattr(val, "second") else 0)
                    return None

                for idx, row in df.iterrows():
                    data_val = row["Data"]
                    if pd.isna(data_val) or data_val is None:
                        continue
                    if hasattr(data_val, "date"):
                        data_val = data_val.date()
                    ora_inizio = _to_time(row.get("Ora inizio servizio"))
                    ora_fine = _to_time(row.get("Ora fine servizio"))
                    candidates = (
                        s.query(Viaggio)
                        .filter(Viaggio.mezzo_id == mezzo_id, Viaggio.data == data_val)
                        .all()
                    )
                    existing = None
                    for c in candidates:
                        if c.ora_inizio_servizio == ora_inizio and c.ora_fine_servizio == ora_fine:
                            existing = c
                            break
                    if existing is not None:
                        if duplicate_policy is None:
                            # Chiedi una sola volta
                            box = QMessageBox(self.win)
                            box.setWindowTitle("Duplicati")
                            box.setText("Trovati duplicati (stessa data, ora e mezzo). Come procedere?")
                            btn_overwrite = box.addButton("Sovrascrivi tutti", QMessageBox.YesRole)
                            btn_skip = box.addButton("Salta tutti", QMessageBox.NoRole)
                            box.addButton("Annulla", QMessageBox.RejectRole)
                            box.exec_()
                            if box.clickedButton() == btn_overwrite:
                                duplicate_policy = "overwrite"
                            elif box.clickedButton() == btn_skip:
                                duplicate_policy = "skip"
                        else:
                            raise RuntimeError("Import annullato dall'utente")
                        if duplicate_policy == "skip":
                            skipped += 1
                            continue
                        # overwrite
                        existing.registrazione = row["Registrazione"] if pd.notna(row["Registrazione"]) else None
                        existing.tipo_servizio = row["Tipo servizio"] if pd.notna(row["Tipo servizio"]) else None
                        existing.ora_inizio_servizio = ora_inizio
                        existing.ora_fine_servizio = ora_fine
                        existing.equipaggio = row["Equipaggio"] if pd.notna(row["Equipaggio"]) else None
                        existing.trasportato_da_a = row["Trasportato da / a"] if pd.notna(row["Trasportato da / a"]) else None
                        existing.km_uscita = int(row["KM in uscita"]) if pd.notna(row["KM in uscita"]) else None
                        existing.km_entrata = int(row["KM in entrata"]) if pd.notna(row["KM in entrata"]) else None
                        existing.registrato_gestionale = bool(row.get("Viaggio registrato", False))
                        updated += 1
                        continue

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

        except RuntimeError as e:
            if "Import annullato" in str(e):
                self.win.show_info("Import Excel", "Import annullato. Nessuna modifica applicata.")
            else:
                raise
            return

        msg = f"Ripristino completato: inseriti {inserted} viaggi"
        if updated:
            msg += f", aggiornati {updated}"
        if skipped:
            msg += f", saltati {skipped} duplicati"
        msg += f". Creati {new_mezzi} nuovi mezzi."
        self.win.show_info("Ripristino da Excel", msg)
        QApplication.quit()

    def open_restore_dialog(self) -> None:
        dlg = RestoreBackupDialog(self.win)
        backups = backup_manager.list_backups()
        dlg.set_backups([(b.path.name, b.path) for b in backups])

        def on_check():
            p = dlg.selected_backup()
            if not p:
                return
            res = backup_manager.integrity_check_backup(Path(p))
            dlg.lbl_integrity.setText(f"Integrità: {res}")

        def on_restore():
            p = dlg.selected_backup()
            if not p:
                return
            p = Path(p)
            res = backup_manager.integrity_check_backup(p)
            if res != "ok":
                self.win.show_error("Errore", f"Backup non integro (integrity_check={res}).")
                return
            safety, restored = backup_manager.restore_backup(
                p, db_path(), safety_copy_dir=BASE_DIR / "data" / "safety"
            )
            self.win.show_info(
                "Ripristino completato",
                f"DB corrente salvato come:\n{safety}\n\nRipristinato da:\n{p}",
            )
            # Per sicurezza (connessioni SQLite aperte), forziamo il riavvio dell'app.
            from PyQt5.QtWidgets import QApplication

            QApplication.quit()

        def on_restore_excel():
            path, _ = QFileDialog.getOpenFileName(
                dlg, "Seleziona file Excel", "", "Excel (*.xlsx)"
            )
            if not path:
                return
            dlg.accept()
            self._import_from_excel(Path(path))

        dlg.btn_check.clicked.connect(on_check)
        dlg.btn_restore.clicked.connect(on_restore)
        dlg.btn_restore_excel.clicked.connect(on_restore_excel)
        dlg.exec_()

    def open_manuale_dialog(self) -> None:
        path = str(MANUALE_PATH) if MANUALE_PATH.exists() else ""
        dlg = ManualeDialog(path, self.win)
        dlg.show()


def build_splash(app: QApplication) -> QSplashScreen | None:
    if not LOGO_PATH.exists():
        return None
    pix = QPixmap(str(LOGO_PATH))
    if pix.isNull():
        return None
    splash = QSplashScreen(pix.scaledToWidth(420, Qt.SmoothTransformation))
    splash.show()
    app.processEvents()
    return splash


def main() -> int:
    try:
        # Boot checks PRIMA della UI
        preflight_or_raise()
    except Exception as e:
        return _show_critical_and_exit(str(e))

    app = QApplication(sys.argv)
    # QSettings: stessi nomi in sviluppo e in EXE
    QCoreApplication.setOrganizationName("CVS")
    QCoreApplication.setApplicationName("CVS_VIAGGI")

    # lock sempre rimosso anche su crash/exit
    atexit.register(release_lock)
    _install_global_exception_hook()

    try:
        acquire_lock_or_exit()
    except Exception as e:
        QMessageBox.critical(None, "CVS VIAGGI", str(e))
        return 2

    splash = build_splash(app)

    engine = create_db_engine()
    init_db(engine)
    SessionLocal = make_session_factory(engine)

    colors = BrandColors()
    win = MainWindow(colors=colors, logo_path=str(LOGO_PATH) if LOGO_PATH.exists() else None)
    controller = Controller(win, SessionLocal)

    def _backup_and_close_db() -> None:
        # 1) COMMIT esplicito (se ci sono transazioni pendenti)
        s = SessionLocal()
        try:
            s.commit()
        finally:
            s.close()

        # 2) Chiudi connessioni DB prima del backup (evita residui .db-journal)
        engine.dispose()

        # 3) Backup obbligatorio
        if db_path().exists():
            backup_manager.create_backup(db_path(), keep_last=30)

    win.on_close_callback = _backup_and_close_db

    if splash:
        splash.finish(win)

    win.show()

    exit_code = app.exec_()

    # Il backup è obbligatorio in closeEvent; qui non lo ripetiamo.

    release_lock()
    engine.dispose()
    return int(exit_code)


if __name__ == "__main__":
    raise SystemExit(main())

