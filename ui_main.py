from __future__ import annotations

from dataclasses import dataclass

from PyQt5.QtCore import QPropertyAnimation, Qt, QSettings, QUrl
from PyQt5.QtGui import QFont, QPixmap
from PyQt5.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QGraphicsDropShadowEffect,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QTimeEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)


@dataclass(frozen=True)
class BrandColors:
    # Accent
    azzurro: str = "#87CEEB"
    # Base
    bianco: str = "#FFFFFF"
    nero: str = "#000000"
    # Neutri (stile Apple)
    gray_900: str = "#1C1C1E"
    gray_700: str = "#3A3A3C"
    gray_500: str = "#8E8E93"
    gray_200: str = "#E5E5EA"
    gray_100: str = "#F2F2F7"


class AddMezzoDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Nuovo Mezzo")
        self.setModal(True)

        self.sigla = QLineEdit()
        self.targa = QLineEdit()

        form = QFormLayout()
        form.addRow("Sigla", self.sigla)
        form.addRow("Targa", self.targa)

        btns = QHBoxLayout()
        self.btn_ok = QPushButton("Crea")
        self.btn_cancel = QPushButton("Annulla")
        self.btn_ok.setProperty("variant", "primary")
        self.btn_cancel.setProperty("variant", "secondary")
        btns.addStretch(1)
        btns.addWidget(self.btn_ok)
        btns.addWidget(self.btn_cancel)

        root = QVBoxLayout()
        root.addLayout(form)
        root.addLayout(btns)
        self.setLayout(root)

        self.btn_ok.clicked.connect(self.accept)
        self.btn_cancel.clicked.connect(self.reject)
        self._fade_in()

    def _fade_in(self) -> None:
        self.setWindowOpacity(0.0)
        anim = QPropertyAnimation(self, b"windowOpacity")
        anim.setDuration(160)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.start()
        self._fade_anim = anim  # keep ref

    def get_values(self) -> tuple[str, str]:
        return self.sigla.text().strip(), self.targa.text().strip()


class RestoreBackupDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Ripristino Backup")
        self.setModal(True)

        self.list = QListWidget()
        self.lbl_integrity = QLabel("Integrità: -")

        self.btn_check = QPushButton("Verifica integrità")
        self.btn_restore = QPushButton("Ripristina selezionato")
        self.btn_restore_excel = QPushButton("Ripristina da file Excel (.xlsx)")
        self.btn_close = QPushButton("Chiudi")
        self.btn_check.setProperty("variant", "secondary")
        self.btn_restore.setProperty("variant", "primary")
        self.btn_restore_excel.setProperty("variant", "secondary")
        self.btn_close.setProperty("variant", "secondary")

        layout = QVBoxLayout()
        layout.addWidget(QLabel("Backup disponibili:"))
        layout.addWidget(self.list, 1)
        layout.addWidget(self.lbl_integrity)

        row = QHBoxLayout()
        row.addWidget(self.btn_check)
        row.addWidget(self.btn_restore)
        row.addWidget(self.btn_restore_excel)
        row.addStretch(1)
        row.addWidget(self.btn_close)
        layout.addLayout(row)
        self.setLayout(layout)

        self.btn_close.clicked.connect(self.reject)
        self._fade_in()

    def _fade_in(self) -> None:
        self.setWindowOpacity(0.0)
        anim = QPropertyAnimation(self, b"windowOpacity")
        anim.setDuration(160)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.start()
        self._fade_anim = anim  # keep ref

    def set_backups(self, backups: list[tuple[str, object]]) -> None:
        """
        backups: list of (label, userData)
        """
        self.list.clear()
        for label, data in backups:
            item = QListWidgetItem(label)
            item.setData(Qt.UserRole, data)
            self.list.addItem(item)

    def selected_backup(self):
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item else None


class ManualeDialog(QDialog):
    """Dialog che mostra il manuale d'uso (HTML) in un QTextBrowser."""

    def __init__(self, manuale_path: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Manuale d'uso - CVS VIAGGI")
        self.setModal(False)
        self.resize(780, 560)

        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(True)
        if manuale_path:
            self.browser.setSource(QUrl.fromLocalFile(manuale_path))
        else:
            self.browser.setPlainText(
                "Manuale non trovato. Verificare che il file assets/manuale_uso.html sia presente."
            )

        self.btn_close = QPushButton("Chiudi")
        self.btn_close.setProperty("variant", "primary")

        layout = QVBoxLayout()
        layout.addWidget(self.browser, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.btn_close)
        layout.addLayout(row)
        self.setLayout(layout)

        self.btn_close.clicked.connect(self.accept)
        self._fade_in()

    def _fade_in(self) -> None:
        self.setWindowOpacity(0.0)
        anim = QPropertyAnimation(self, b"windowOpacity")
        anim.setDuration(160)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.start()
        self._fade_anim = anim


class MainWindow(QMainWindow):
    def __init__(self, colors: BrandColors, logo_path: str | None = None) -> None:
        super().__init__()
        self.colors = colors
        self.logo_path = logo_path
        self.on_close_callback = None  # callable | None
        self.settings = QSettings()
        self.setWindowTitle("CVS VIAGGI")

        central = QWidget()
        self.setCentralWidget(central)

        # Header (logo + titolo + azioni)
        header = QWidget()
        header.setObjectName("Header")
        header_l = QHBoxLayout()
        header_l.setContentsMargins(16, 14, 16, 14)
        header_l.setSpacing(12)

        self.lbl_logo = QLabel()
        self.lbl_logo.setObjectName("HeaderLogo")
        if self.logo_path:
            pix = QPixmap(self.logo_path)
            if not pix.isNull():
                self.lbl_logo.setPixmap(pix.scaledToHeight(28, Qt.SmoothTransformation))

        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        self.lbl_title = QLabel("CVS VIAGGI")
        self.lbl_title.setObjectName("Title")
        self.lbl_subtitle = QLabel("Registrazione viaggi mezzi")
        self.lbl_subtitle.setObjectName("Subtitle")
        title_box.addWidget(self.lbl_title)
        title_box.addWidget(self.lbl_subtitle)

        header_l.addWidget(self.lbl_logo)
        header_l.addLayout(title_box, 1)

        mezzo_box = QHBoxLayout()
        mezzo_box.setSpacing(8)
        lbl_mezzo = QLabel("Mezzo")
        lbl_mezzo.setObjectName("FieldLabel")
        self.cmb_mezzo = QComboBox()
        self.cmb_mezzo.setMinimumWidth(240)
        mezzo_box.addWidget(lbl_mezzo)
        mezzo_box.addWidget(self.cmb_mezzo)
        header_l.addLayout(mezzo_box)

        self.btn_new_mezzo = QPushButton("Nuovo Mezzo")
        self.btn_restore = QPushButton("Ripristino")
        self.btn_export = QPushButton("Export Excel")
        self.btn_manuale = QPushButton("Manuale")
        self.btn_new_mezzo.setProperty("variant", "secondary")
        self.btn_restore.setProperty("variant", "secondary")
        self.btn_export.setProperty("variant", "primary")
        self.btn_manuale.setProperty("variant", "secondary")
        header_l.addWidget(self.btn_new_mezzo)
        header_l.addWidget(self.btn_restore)
        header_l.addWidget(self.btn_export)
        header_l.addWidget(self.btn_manuale)

        header.setLayout(header_l)

        # Form gruppo
        form_group = QGroupBox("Nuovo viaggio / Modifica")
        form_group.setObjectName("Card")
        form = QGridLayout()
        form.setContentsMargins(16, 14, 16, 14)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(12)

        self.date = QDateEdit()
        self.date.setCalendarPopup(True)
        self.btn_today = QToolButton()
        self.btn_today.setText("Oggi")
        self.btn_today.setProperty("variant", "secondary")

        self.registrazione = QLineEdit()
        self.tipo_servizio = QLineEdit()
        self.ora_inizio = QTimeEdit()
        self.ora_fine = QTimeEdit()
        self.equipaggio = QLineEdit()
        self.trasportato = QLineEdit()
        self.km_uscita = QSpinBox()
        self.km_uscita.setRange(0, 2_000_000)
        self.btn_recupera_km = QPushButton("Recupera KM")
        self.btn_recupera_km.setProperty("variant", "secondary")
        self.km_entrata = QSpinBox()
        self.km_entrata.setRange(0, 2_000_000)
        self.km_servizio = QLineEdit()
        self.km_servizio.setReadOnly(True)

        self.btn_add = QPushButton("Salva (Nuovo)")
        self.btn_update = QPushButton("Salva (Modifica)")
        self.btn_delete = QPushButton("Elimina")
        self.btn_clear = QPushButton("Pulisci")
        self.btn_add.setProperty("variant", "primary")
        self.btn_update.setProperty("variant", "primary")
        self.btn_delete.setProperty("variant", "danger")
        self.btn_clear.setProperty("variant", "secondary")
        # "Salva (Modifica)" e "Elimina" visibili solo con riga selezionata
        self.btn_update.setVisible(False)
        self.btn_delete.setVisible(False)

        # Row 0
        form.addWidget(QLabel("Data"), 0, 0)
        drow = QHBoxLayout()
        drow.addWidget(self.date, 1)
        drow.addWidget(self.btn_today)
        w_d = QWidget()
        w_d.setLayout(drow)
        form.addWidget(w_d, 0, 1)
        form.addWidget(QLabel("Registrazione"), 0, 2)
        form.addWidget(self.registrazione, 0, 3)

        # Row 1
        form.addWidget(QLabel("Tipo servizio"), 1, 0)
        form.addWidget(self.tipo_servizio, 1, 1)
        form.addWidget(QLabel("Ora inizio servizio"), 1, 2)
        form.addWidget(self.ora_inizio, 1, 3)

        # Row 2
        form.addWidget(QLabel("Ora fine servizio"), 2, 0)
        form.addWidget(self.ora_fine, 2, 1)
        form.addWidget(QLabel("Equipaggio"), 2, 2)
        form.addWidget(self.equipaggio, 2, 3)

        # Row 3
        form.addWidget(QLabel("Trasportato da / a"), 3, 0)
        form.addWidget(self.trasportato, 3, 1, 1, 3)

        # Row 4
        form.addWidget(QLabel("KM in uscita"), 4, 0)
        kmu = QHBoxLayout()
        kmu.addWidget(self.km_uscita, 1)
        kmu.addWidget(self.btn_recupera_km)
        w_kmu = QWidget()
        w_kmu.setLayout(kmu)
        form.addWidget(w_kmu, 4, 1)

        form.addWidget(QLabel("KM in entrata"), 4, 2)
        form.addWidget(self.km_entrata, 4, 3)

        # Row 5
        form.addWidget(QLabel("KM servizio"), 5, 0)
        form.addWidget(self.km_servizio, 5, 1)

        # Buttons row
        btnrow = QHBoxLayout()
        btnrow.addWidget(self.btn_add)
        btnrow.addWidget(self.btn_update)
        btnrow.addWidget(self.btn_delete)
        btnrow.addStretch(1)
        btnrow.addWidget(self.btn_clear)
        w_btn = QWidget()
        w_btn.setLayout(btnrow)
        form.addWidget(w_btn, 6, 0, 1, 4)

        form_group.setLayout(form)

        # Table
        self.table = QTableWidget(0, 10)
        self.table.setObjectName("Table")
        self.table.setHorizontalHeaderLabels(
            [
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
            ]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)

        # Footer
        footer = QHBoxLayout()
        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("Status")
        footer.addWidget(self.lbl_status)
        footer.addStretch(1)
        self.lbl_footer = QLabel("CVS Villadossola")
        self.lbl_footer.setObjectName("Footer")
        footer.addWidget(self.lbl_footer)

        root = QVBoxLayout()
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(12)
        root.addWidget(header)
        root.addWidget(form_group)
        root.addWidget(self.table, 1)
        root.addLayout(footer)
        central.setLayout(root)

        self._apply_style()
        self._apply_effects()
        self._fade_in()
        self._restore_ui_state()
        self._wire_persistence()

    def _wire_persistence(self) -> None:
        # Salva modifiche utente alle colonne
        hdr = self.table.horizontalHeader()
        hdr.sectionResized.connect(lambda *_: self._save_table_state())  # type: ignore[attr-defined]
        hdr.sectionMoved.connect(lambda *_: self._save_table_state())  # type: ignore[attr-defined]

        # Salva selezione mezzo
        self.cmb_mezzo.currentIndexChanged.connect(lambda *_: self._save_mezzo_selection())  # type: ignore[attr-defined]

    def _settings_key(self, key: str) -> str:
        return f"main/{key}"

    def _restore_ui_state(self) -> None:
        # Geometria e stato finestra
        geo = self.settings.value(self._settings_key("geometry"))
        if geo is not None:
            try:
                self.restoreGeometry(geo)
            except Exception:
                pass

        state = self.settings.value(self._settings_key("windowState"))
        if state is not None:
            try:
                self.restoreState(state)
            except Exception:
                pass

        # Stato colonne tabella
        self._restore_table_state()

    def _restore_table_state(self) -> None:
        hdr_state = self.settings.value(self._settings_key("tableHeaderState"))
        if hdr_state is not None:
            try:
                self.table.horizontalHeader().restoreState(hdr_state)
                return
            except Exception:
                pass

        # fallback: larghezze salvate
        widths = self.settings.value(self._settings_key("tableColWidths"))
        if isinstance(widths, (list, tuple)) and len(widths) == self.table.columnCount():
            for i, w in enumerate(widths):
                try:
                    self.table.setColumnWidth(i, int(w))
                except Exception:
                    pass

    def _save_table_state(self) -> None:
        try:
            self.settings.setValue(self._settings_key("tableHeaderState"), self.table.horizontalHeader().saveState())
        except Exception:
            pass
        try:
            widths = [self.table.columnWidth(i) for i in range(self.table.columnCount())]
            self.settings.setValue(self._settings_key("tableColWidths"), widths)
        except Exception:
            pass

    def _save_mezzo_selection(self) -> None:
        mezzo_id = self.cmb_mezzo.currentData()
        if mezzo_id is not None:
            self.settings.setValue(self._settings_key("lastMezzoId"), int(mezzo_id))

    def get_saved_mezzo_id(self) -> int | None:
        v = self.settings.value(self._settings_key("lastMezzoId"))
        try:
            return int(v) if v is not None else None
        except Exception:
            return None

    def save_ui_state(self) -> None:
        # Chiamabile dal controller dopo che la tabella è stata popolata.
        try:
            self.settings.setValue(self._settings_key("geometry"), self.saveGeometry())
            self.settings.setValue(self._settings_key("windowState"), self.saveState())
        except Exception:
            pass
        self._save_table_state()
        self._save_mezzo_selection()

    def _apply_effects(self) -> None:
        # Ombra leggera (stile “card”)
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(22)
        shadow.setOffset(0, 8)
        shadow.setColor(Qt.black)
        # Qt5 non espone sempre l'opacità; il blur/offset bastano per un effetto soft.
        self.findChild(QGroupBox, "Card").setGraphicsEffect(shadow)  # type: ignore[union-attr]

    def _fade_in(self) -> None:
        self.setWindowOpacity(0.0)
        anim = QPropertyAnimation(self, b"windowOpacity")
        anim.setDuration(180)
        anim.setStartValue(0.0)
        anim.setEndValue(1.0)
        anim.start()
        self._fade_anim = anim  # keep ref

    def _apply_style(self) -> None:
        self.setStyleSheet(
            f"""
            * {{
                font-family: "Segoe UI", "SF Pro Display", "San Francisco", "Helvetica Neue", Arial;
                font-size: 11pt;
            }}

            QMainWindow {{
                background: {self.colors.gray_100};
                color: {self.colors.gray_900};
            }}

            /* Header */
            QWidget#Header {{
                background: {self.colors.bianco};
                border: 1px solid {self.colors.gray_200};
                border-radius: 12px;
            }}
            QLabel#Title {{
                font-size: 16pt;
                font-weight: 700;
                color: {self.colors.nero};
            }}
            QLabel#Subtitle {{
                font-size: 11pt;
                color: {self.colors.gray_700};
            }}
            QLabel#FieldLabel {{
                color: {self.colors.gray_700};
                font-weight: 600;
            }}

            /* Card */
            QGroupBox#Card {{
                background: {self.colors.bianco};
                border: 1px solid {self.colors.gray_200};
                border-radius: 12px;
                margin-top: 10px;
                padding-top: 12px; /* spazio per il titolo dentro la card */
            }}
            QGroupBox#Card::title {{
                subcontrol-origin: content; /* titolo dentro l'area bianca */
                subcontrol-position: top left;
                padding: 4px 8px;
                color: {self.colors.gray_700};
                font-weight: 700;
            }}

            /* Inputs */
            QLineEdit, QDateEdit, QTimeEdit, QComboBox, QSpinBox, QListWidget {{
                background: {self.colors.bianco};
                color: {self.colors.gray_900};
                border: 1px solid {self.colors.gray_200};
                border-radius: 8px;
                padding: 8px 10px;
            }}
            QLineEdit:focus, QDateEdit:focus, QTimeEdit:focus, QComboBox:focus, QSpinBox:focus, QListWidget:focus {{
                border: 1px solid {self.colors.azzurro};
            }}
            QLineEdit[error="true"], QDateEdit[error="true"], QTimeEdit[error="true"], QComboBox[error="true"], QSpinBox[error="true"] {{
                border: 1px solid #FF3B30; /* Apple system red */
            }}

            /* Buttons */
            QPushButton {{
                border-radius: 10px;
                padding: 8px 12px;
                font-weight: 600;
            }}
            QPushButton[variant="primary"] {{
                background: {self.colors.azzurro};
                color: {self.colors.bianco};
                border: 1px solid {self.colors.azzurro};
            }}
            QPushButton[variant="primary"]:hover {{
                border: 1px solid {self.colors.gray_700};
            }}
            QPushButton[variant="secondary"] {{
                background: {self.colors.bianco};
                color: {self.colors.gray_900};
                border: 1px solid {self.colors.gray_200};
            }}
            QPushButton[variant="secondary"]:hover {{
                background: {self.colors.gray_100};
                border: 1px solid {self.colors.gray_500};
            }}
            QPushButton[variant="danger"] {{
                background: {self.colors.bianco};
                color: {self.colors.nero};
                border: 1px solid {self.colors.gray_500};
            }}
            QPushButton[variant="danger"]:hover {{
                background: {self.colors.gray_100};
                border: 1px solid {self.colors.nero};
            }}
            QToolButton {{
                border-radius: 10px;
                padding: 6px 10px;
                background: {self.colors.bianco};
                border: 1px solid {self.colors.gray_200};
                font-weight: 600;
            }}
            QToolButton:hover {{
                background: {self.colors.gray_100};
                border: 1px solid {self.colors.gray_500};
            }}

            /* Table */
            QTableWidget#Table {{
                background: {self.colors.bianco};
                border: 1px solid {self.colors.gray_200};
                border-radius: 12px;
                selection-background-color: {self.colors.azzurro};
                selection-color: {self.colors.bianco};
                alternate-background-color: {self.colors.gray_100};
            }}
            QHeaderView::section {{
                background: {self.colors.gray_700};
                color: {self.colors.bianco};
                border: none;
                padding: 8px 10px;
                font-weight: 700;
            }}

            /* Footer */
            QLabel#Status {{
                color: {self.colors.gray_700};
            }}
            QLabel#Footer {{
                color: {self.colors.gray_500};
            }}
            """
        )

        f = QFont()
        f.setPointSize(11)
        self.setFont(f)

    def show_error(self, title: str, message: str) -> None:
        QMessageBox.critical(self, title, message)

    def show_info(self, title: str, message: str) -> None:
        QMessageBox.information(self, title, message)

    def closeEvent(self, event):  # noqa: N802, ANN001
        # Conferma chiusura + backup obbligatorio
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Question)
        box.setWindowTitle("Conferma chiusura")
        box.setText("Stefano, vuoi confermare la chiusura dell'applicazione?")
        btn_si = box.addButton("Sì", QMessageBox.YesRole)
        btn_no = box.addButton("No", QMessageBox.NoRole)
        box.setDefaultButton(btn_no)

        # Stile pulito (coerente col tema)
        box.setStyleSheet(
            f"""
            QMessageBox {{
                background: {self.colors.bianco};
                color: {self.colors.gray_900};
                font-family: "Segoe UI", "SF Pro Display", "San Francisco", "Helvetica Neue", Arial;
                font-size: 11pt;
            }}
            QPushButton {{
                border-radius: 10px;
                padding: 8px 12px;
                font-weight: 600;
                background: {self.colors.bianco};
                color: {self.colors.gray_900};
                border: 1px solid {self.colors.gray_200};
                min-width: 90px;
            }}
            QPushButton:hover {{
                background: {self.colors.gray_100};
                border: 1px solid {self.colors.gray_500};
            }}
            """
        )

        box.exec_()
        if box.clickedButton() is not btn_si:
            event.ignore()
            return

        # Se l'utente conferma, backup obbligatorio PRIMA della chiusura
        try:
            self.save_ui_state()
            cb = getattr(self, "on_close_callback", None)
            if callable(cb):
                cb()  # deve sollevare eccezione se il backup fallisce
        except Exception as e:
            # Backup obbligatorio: se fallisce blocchiamo la chiusura
            self.show_error("Errore backup", f"Impossibile chiudere: backup non riuscito.\n\nDettaglio:\n{e}")
            event.ignore()
            return

        return super().closeEvent(event)
