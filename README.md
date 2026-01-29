# AppCVSVilla

## CVS VIAGGI (Desktop)

Applicazione desktop Python (PyQt5) per registrare i viaggi dei mezzi CVS, con:
- **Mezzi** (SV 26 iniziale) e **isolamento dati** per mezzo
- **KM servizio** autocalcolato
- **Recupera KM** (prende l’ultimo `KM in entrata` del mezzo selezionato)
- **Lock** anti-apertura simultanea (`data/app.lock`)
- **Audit log** `log_operazioni` (INSERT/UPDATE/DELETE con prima/dopo in JSON)
- **Backup circolare** (ultimi 30) in chiusura
- **Ripristino** con `PRAGMA integrity_check`
- **Export Excel** via Pandas

### Requisiti
- Python 3.10+ consigliato

Installa dipendenze:

```bash
pip install -r requirements.txt
```

### Logo / Branding
Metti il logo CVS in `assets/images.jpg` (usato per splash screen e nella finestra principale).

### Avvio

```bash
python main.py
```

### Build EXE (PyInstaller)
Esempio (da adattare):

```bash
pip install pyinstaller
pyinstaller --noconsole --onefile --add-data "assets;assets" main.py
```

Oppure usa lo script Python già pronto:

```bash
python build_exe.py
```
