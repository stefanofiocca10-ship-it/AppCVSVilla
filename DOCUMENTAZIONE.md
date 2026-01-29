# CVS VIAGGI — Documentazione Applicazione

Applicazione desktop in Python (PyQt5) per la registrazione dei viaggi dei mezzi CVS, con database locale SQLite (SQLAlchemy), lock anti-aperture simultanee, log operazioni, backup circolare e ripristino, export Excel.

## Panoramica funzionale

- **Gestione Mezzi**
  - Tabella dedicata `mezzi` (Sigla, Targa).
  - Mezzo predefinito creato automaticamente al primo avvio: **SV 26 - FZ 103 RC** (sigla + targa).
  - Selezione del mezzo tramite **ComboBox**: tutti i viaggi mostrati/gestiti sono **isolati per mezzo**.
  - Aggiunta nuovo mezzo tramite dialog “Nuovo Mezzo”.

- **Gestione Viaggi**
  - **Salva (Nuovo)**: crea un **nuovo viaggio** (INSERT). Si usa quando non è selezionata alcuna riga nella tabella; il form viene compilato e il record viene aggiunto.
  - **Salva (Modifica)**: aggiorna il **viaggio selezionato** (UPDATE). Si usa dopo aver cliccato su una riga nella tabella: il form si riempie con i dati di quel viaggio; le modifiche aggiornano quel record.
  - Inserimento, modifica e cancellazione di un viaggio.
  - **Validazione bloccante** prima del salvataggio/modifica:
    - **KM**: se `KM in entrata < KM in uscita` → blocco con messaggio.
    - **Orari**: `Ora fine servizio` deve essere successiva a `Ora inizio servizio` (se impostati).
    - **Obbligatori**: Data, KM uscita, KM entrata, Targa Mezzo (tramite mezzo selezionato).
    - Evidenziazione campi errati con bordo rosso (stile Apple).
  - Calcolo automatico **KM servizio** come \(KM\ in\ entrata - KM\ in\ uscita\).
  - Pulsante **Recupera KM**: imposta `KM in uscita` leggendo l’ultimo `KM in entrata` del mezzo selezionato.
  - **Stato registrazione gestionale**: menu contestuale (tasto destro) sulla tabella con voce "Segna come registrato" (se non registrato) o "Segna come non registrato" (se già registrato); inverte (toggle) lo stato `registrato_gestionale` del viaggio, permettendo di correggere se premuto per sbaglio. Righe con viaggio registrato hanno sfondo azzurro pastello (#E1F5FE). Lo stato è persistito nel DB e visibile dopo riavvio/filtro per mezzo.

- **Export**
  - Esportazione tabella in Excel con Pandas/OpenPyXL.
  - Nome file: `Viaggi_[Mezzo]_[Data].xlsx`.
  - Nuova colonna **"Viaggio registrato"**: valore "SÌ" se il record è segnato come registrato, altrimenti cella vuota.
  - Auto-formattazione colonne: larghezza minima (22 unità) e adattamento al contenuto (fino a 50) tramite OpenPyXL per rendere visibili i testi (es. Equipaggio, Trasportato da/a).
  - Ordinamento righe uguale al database (data crescente, poi id crescente).
  - (Preferenza salvata) L’app ricorda l’ultima selezione del mezzo e la ripristina al riavvio.

- **Sicurezza/Robustezza**
  - Lock file `data/app.lock` per impedire aperture simultanee.
  - Log di audit in `log_operazioni` per INSERT/UPDATE/DELETE (stato prima/dopo in JSON).
  - Backup automatico in chiusura: mantiene **solo gli ultimi 30** in `backups/`.
  - Ripristino: backup DB con verifica integrità (`PRAGMA integrity_check`); **Ripristina da file Excel (.xlsx)** per disaster recovery (validazione colonne, mezzo da nome file, backup emergenza in `data/safety/`, gestione duplicati).
  - Gestione errori “anti-chiusura silenziosa”: popup critico in caso di problemi (dipendenze/DB/permessi).

## Struttura del progetto (file principali)

- `requirements.txt`  
  Dipendenze Python: PyQt5, SQLAlchemy, pandas, openpyxl, psutil. Per la build dell’eseguibile è richiesto anche Pillow (gestito da `build_exe.py`).

- `main.py`
  - Entry point dell’app.
  - Esegue i controlli di boot (permessi, cartelle, DB, dipendenze, integrità).
  - Gestisce lock, splash, avvio UI, e wiring del controller.
  - **Global exception hook** (`_install_global_exception_hook`): in caso di eccezione non gestita rilascia il file di lock e mostra un messaggio critico all’utente, evitando chiusure silenziose.
  - Gestisce la risoluzione dei percorsi risorse in modalità PyInstaller (`sys._MEIPASS`).
  - Imposta `QSettings` (Organization/Application) per persistere preferenze in modo uniforme tra sviluppo ed EXE.

- `ui_main.py`
  - Definisce l’interfaccia grafica (widget/layout) e lo stile QSS.
  - Contiene:
    - `MainWindow` (finestra principale)
    - `AddMezzoDialog` (dialog creazione mezzo)
    - `RestoreBackupDialog` (dialog ripristino backup)
    - **`ManualeDialog`** (finestra non modale che mostra il manuale d’uso HTML)
  - Animazioni fade-in per finestra e dialoghi.
  - Persistenza UI (QSettings): dimensioni finestra, stato finestra, colonne tabella, ultimo mezzo selezionato.

- `assets/manuale_uso.html`
  - **Manuale d’uso** completo per l’utente finale (HTML). Accessibile dal pulsante **“Manuale”** nell’header. Contiene: avvio, schermata principale, gestione mezzi e viaggi, validazione, Recupera KM, export Excel, chiusura e backup, ripristino, lock, dove sono i dati, persistenza. Incluso nell’eseguibile tramite `cvs_viaggi.spec` (datas).
  - **Allineamento:** il manuale deve restare **sempre allineato** alle modifiche dell’app. La regola di progetto **`.cursor/rules/manuale-uso.mdc`** richiede di aggiornare `assets/manuale_uso.html` ogni volta che si modificano funzionalità, interfaccia o flussi utente, così chi usa l’app trova sempre istruzioni aggiornate.

- `models.py`
  - Modelli SQLAlchemy:
    - `Mezzo`
    - `Viaggio`
    - `LogOperazione`
  - Proprietà calcolata `Viaggio.km_servizio`.

- `database.py`
  - Risoluzione directory base (cartella EXE in build / cwd in sviluppo).
  - Creazione cartelle applicative (`data/`, `backups/`, `assets/`).
  - Engine SQLite con PRAGMA richiesti:
    - `journal_mode = DELETE`
    - `synchronous = FULL`
    - `extra_checks = ON`
  - Inizializzazione DB (`Base.metadata.create_all`), **migrazione** `_migrate_viaggi_registrato_gestionale` (aggiunge colonna `registrato_gestionale` a `viaggi` se assente) e inserimento mezzo predefinito.
  - `integrity_check()` per verificare corruzione.
  - Session factory con `expire_on_commit=False`.
  - Aggancio automatico dell’audit log tramite eventi sessione.

- `backup_manager.py`
  - Creazione backup con naming `backup_YYYYMMDD_HHMMSS.db`.
  - Retention: mantiene solo gli ultimi 30.
  - Verifica integrità di un backup (`integrity_check_backup`).
  - Ripristino con copia di sicurezza del DB corrente (`data/safety/pre_restore_*.db`).

- `build_exe.py`
  - Script Python per generare l’eseguibile (PyInstaller onefile).
  - Converte `assets/images.jpg` in `assets/icon.ico` (Pillow) e la usa come icona dell’EXE; se il logo manca, crea un’icona placeholder.
  - Opzioni: `python build_exe.py`, `python build_exe.py --no-clean`.

- `debug_tester.py`
  - Script di test di robustezza senza UI (database, backup, lock, validazione, audit log).
  - Esegue 9 test (integrità DB, PRAGMA, validazione KM, KM servizio, Recupera KM, lock, backup retention, backup in chiusura, audit log, registrato_gestionale, ripristino da Excel: file finto, DB svuotato, cronologia ricostruita).
  - Opzione `--pause`: a fine report chiede “Premi INVIO per chiudere…” così la console non si chiude subito (utile con doppio click).

## Cartelle create automaticamente (zero-config)

Al primo avvio, nella directory di lavoro dell’app vengono create automaticamente:

- `assets/` (risorse grafiche, es. `assets/images.jpg`)
- `data/` (database e lock)
  - `data/app.db`
  - `data/app.lock`
  - `data/safety/` (copie pre-ripristino)
- `backups/` (backup circolari)

L’utente non deve creare manualmente nessun file o cartella.

## Flusso di avvio (boot) e controlli

All’avvio `main.py` esegue:

1. **Preflight (prima della UI)**
   - Verifica permessi di scrittura nella directory base (file “probe” temporaneo).
   - Crea cartelle richieste (`data/`, `backups/`, `assets/`).
   - Crea `data/app.db` se mancante e inizializza schema + mezzo predefinito.
   - Verifica la presenza delle dipendenze critiche (pandas, openpyxl, sqlalchemy).
   - Verifica integrità DB con `PRAGMA integrity_check`:
     - se diverso da `ok`, l’app mostra errore critico e non prosegue.

2. **Lock anti-concorrenza**
   - Crea `data/app.lock` con JSON: Utente/PC/PID/Ora.
   - Se esiste un lock valido (PID ancora in esecuzione), l’app non parte e mostra un messaggio con chi sta usando l’app.
   - Lock rimosso:
     - in chiusura normale
     - con `atexit`
     - nel **global exception hook** (`sys.excepthook`): in caso di eccezione non gestita il lock viene rilasciato e viene mostrato un messaggio di errore prima di uscire

3. **Splash**
   - Se presente `assets/images.jpg`, viene mostrato uno splash screen.
   - In modalità PyInstaller, il percorso usa `sys._MEIPASS` (funzione `resource_path()`) per accedere alle risorse estratte.

4. **Avvio UI e Controller**
   - Apertura `MainWindow`.
   - Caricamento mezzi in ComboBox e caricamento viaggi del mezzo selezionato.
   - Ripristino preferenze UI salvate (dimensione finestra, colonne, ultimo mezzo).

## Database: tabelle e regole

### `mezzi`
- `id` (PK)
- `sigla` (univoca)
- `targa`

### `viaggi` (integrità relazionale)
- `id` (PK)
- **`mezzo_id`** (Foreign Key su `mezzi.id`): collegamento tecnico al mezzo.
- In interfaccia (tabella e ComboBox) l’utente vede sempre **Sigla + Targa** (es. “SV 26 - FZ 103 RC”); il “Recupera KM” filtra esclusivamente per `mezzo_id` del mezzo selezionato.
- Campi applicativi (con le etichette esposte in UI):
  - **Data**
  - **Registrazione**
  - **Tipo servizio**
  - **Ora inizio servizio**
  - **Ora fine servizio**
  - **Equipaggio**
  - **Trasportato da / a**
  - **KM in uscita**
  - **KM in entrata**
  - **KM servizio** (calcolato, non salvato come colonna)
  - **registrato_gestionale** (boolean, default False): traccia se il viaggio è stato inserito nel gestionale esterno; modificabile dal menu contestuale "Segna come registrato" / "Segna come non registrato" sulla tabella (toggle in base allo stato).

### `log_operazioni`
Audit trail automatico:
- `operazione`: INSERT / UPDATE / DELETE
- `tabella`: `mezzi` o `viaggi`
- `record_id`
- `prima_json`, `dopo_json`
- timestamp UTC

## Backup e ripristino

- **Creazione backup**
  - **Backup obbligatorio in chiusura** (intercettato in `MainWindow.closeEvent`):
    - Alla richiesta di chiusura (X / Esci) viene mostrata una conferma con pulsanti **“Sì”** e **“No”** (testo in italiano, non “Yes”/“No”):  
      **"Stefano, vuoi confermare la chiusura dell'applicazione?"**
    - Se l’utente risponde **No**, la chiusura viene annullata e l’app resta aperta.
    - Se l’utente risponde **Sì**, prima di chiudere:
      - viene eseguito un **COMMIT** per chiudere eventuali transazioni pendenti
      - vengono **chiuse le connessioni DB** (`engine.dispose()`) per evitare residui `.db-journal`
      - viene creato il **backup completo** del database in **`backups/`**
    - Se il backup fallisce, la chiusura viene **bloccata** e compare un errore critico.
  - **Dove viene salvato il backup**: nella cartella **`backups/`** nella **directory di lavoro dell’app** (in sviluppo: cartella del progetto; con EXE: cartella dove si trova `CVS_VIAGGI.exe`). File: `backup_YYYYMMDD_HHMMSS.db`.
  - Retention: conservati solo gli ultimi 30.
  - Il backup viene creato **solo** quando l’utente conferma la chiusura (Sì); in caso di crash o terminazione forzata del processo non è garantita l’esecuzione.

- **Ripristino**
  - Dialog “Ripristino” mostra l’elenco backup disponibili.
  - “Verifica integrità”: esegue `PRAGMA integrity_check` sul backup selezionato.
  - “Ripristina selezionato”: prima salva il DB corrente in `data/safety/`, poi sostituisce `data/app.db`.
  - **"Ripristina da file Excel (.xlsx)"** (disaster recovery): file Excel esportato dall'app; validazione colonne; backup emergenza; mezzo dal nome file; duplicati → Sovrascrivi/Salta/Annulla; riepilogo; chiusura app.
  - Dopo ripristino l’app chiude per evitare connessioni SQLite rimaste aperte.

## UI / UX: com’è fatta la grafica

### Struttura della finestra principale

1. **Header (card bianca)**
   - Logo CVS (se presente) + titolo “CVS VIAGGI” + sottotitolo.
   - Selettore “Mezzo” (ComboBox).
   - Azioni principali: “Nuovo Mezzo”, “Ripristino”, “Export Excel”, **“Manuale”** (apre il manuale d’uso integrato).

2. **Card “Nuovo viaggio / Modifica”**
   - Form a griglia con spaziatura aumentata.
   - Campo data con calendario + pulsante “Oggi”.
   - Campi orari con `QTimeEdit`.
   - KM in uscita + pulsante “Recupera KM”; KM in entrata; KM servizio (read-only).
   - Pulsanti: Salva (Nuovo), Salva (Modifica), Elimina, Pulisci.
   - Il titolo “Nuovo viaggio / Modifica” è posizionato **dentro** la card (non “a cavallo” tra sfondo e card).

3. **Tabella viaggi**
   - Tabella con zebra striping e griglia disattivata (look più “pulito”).
   - Selezione per riga; click su una riga carica i valori nel form per modifica/elimina.

4. **Footer**
   - Stato (numero record) e dicitura “CVS Villadossola”.

### Stile (QSS)

Lo stile è definito via `setStyleSheet()` in `MainWindow._apply_style()` (ispirazione Apple macOS):
- Font: `Segoe UI` (Windows) con fallback, dimensioni leggibili (11pt testo, 16pt bold titoli)
- Palette: azzurro `#87CEEB`, bianco, nero, grigi neutri (gray_900, gray_700, gray_500, gray_200, gray_100) per un look premium
- Superfici: sfondo generale grigio chiaro, card bianche, bordi arrotondati (8–12px), sottili ombre
- Controlli: bordi arrotondati, focus accent (azzurro), bordo azzurro al focus
- Pulsanti con varianti (`variant` property):
  - `primary` (azzurro + testo bianco)
  - `secondary` (bianco + bordo grigio)
  - `danger` (neutro ma più “deciso” al hover)
- Header table scuro con testo bianco, righe alternate leggere
  - Evidenziazione errore: `error="true"` → bordo rosso `#FF3B30`

### Interazioni
- **Fade-in** su finestra principale e dialoghi.
- “Recupera KM” compila il valore senza cambiare mezzo.
- “Ripristino” chiude l’app dopo il ripristino per sicurezza connessioni DB.
- Persistenza: l’app ricorda dimensioni finestra, stato, colonne e ultimo mezzo selezionato.

## Persistenza impostazioni (QSettings)

L’app salva automaticamente (valido sia in sviluppo sia nell’EXE):

- **Finestra**
  - dimensione/posizione (geometry)
  - stato (massimizzata, ecc.)
- **Tabella**
  - larghezza colonne
  - ordine colonne (se spostate)
- **Preferenze UI**
  - ultimo mezzo selezionato

I dati sono gestiti tramite `QSettings` con:
- Organization: `CVS`
- Application: `CVS_VIAGGI`

## Build EXE (PyInstaller)

### File di configurazione
- **`cvs_viaggi.spec`**: build **onefile**, **icona EXE** da `assets/icon.ico`. Nella lista **`datas`** vanno elencati tutti i file usati a runtime (logo, manuale, ecc.); attualmente: `assets/images.jpg`, `assets/manuale_uso.html`.
- **`build_exe.py`** (script Python): installa dipendenze e Pillow (se necessario), genera **`assets/icon.ico`** dal logo **`assets/images.jpg`** (o crea un’icona placeholder se manca), poi lancia PyInstaller.
- Hidden imports nel .spec: PyQt5, SQLAlchemy, Pandas, OpenPyXL, psutil.

### Inclusione risorse nell'eseguibile

Ogni modifica che introduce un **nuovo file usato dall'app a runtime** (es. nuovo asset in `assets/`, nuovo manuale) **deve essere integrata in `cvs_viaggi.spec`**: aggiungere la coppia `(percorso_sorgente, cartella_destinazione)` alla lista **`datas`** nell'Analysis, altrimenti il file non sarà incluso nell'eseguibile. Nel .spec è presente un commento che ricorda questa regola.

### Icona dell’eseguibile
- L’icona del file `.exe` è generata a partire dal logo **`assets/images.jpg`**.
- Durante la build, `build_exe.py` converte il logo in **`assets/icon.ico`** (formato multi-size 16×16, 32×32, 48×48, 256×256) tramite Pillow e il `.spec` usa questo file come icona dell’EXE.
- Se `images.jpg` non esiste, viene creata un’icona placeholder azzurra così la build non fallisce.

### Comandi

**Consigliato (script Python):**

```bash
python build_exe.py
python build_exe.py --no-clean   # senza --clean
```

**Alternativa (PowerShell):** `.\build_exe.ps1`  
**Alternativa diretta:** `pyinstaller --clean --noconfirm cvs_viaggi.spec`

**Output:** `dist/CVS_VIAGGI.exe`

## Test di robustezza (debug_tester.py)

Lo script **`debug_tester.py`** esegue test senza aprire la UI (usa una directory temporanea, non modifica i dati reali):

1. **Integrità DB**: DB corrotto → `integrity_check()` restituisce errore; verifica PRAGMA `journal_mode=DELETE` e `synchronous=FULL`.
2. **Validazione**: regola KM (controller blocca se km_entrata < km_uscita); calcolo KM servizio su 100 inserimenti casuali.
3. **Recupero KM**: inserimento viaggi per SV 26 e altro mezzo; verifica che “Recupera KM” per SV 26 restituisca l’ultimo km_entrata di quel mezzo.
4. **Lock**: creazione `app.lock` con PID attivo; verifica che il boot rilevi il lock e mostri i dati dell’“occupante”.
5. **Backup retention**: 35 backup in sequenza; verifica che restino esattamente 30 file (5 più vecchi eliminati).
6. **Audit log**: UPDATE su un viaggio; verifica che `log_operazioni` contenga prima/dopo in JSON.
7. **Backup in chiusura**: simulazione della sequenza di chiusura (commit, dispose, backup); verifica che il backup creato sia completo (stesso size, integrità, stesso numero di righe in mezzi/viaggi).
8. **Colonna registrato_gestionale**: verifica che un nuovo viaggio abbia `registrato_gestionale=False` di default; imposta a `True`, rilegge e verifica persistenza; imposta a `False` e verifica di nuovo.
9. **Ripristino da Excel (disaster recovery)**: crea un file Excel finto con colonne esatte (3 viaggi), svuota il DB dai viaggi, esegue lettura/validazione Excel, backup safety, get/create mezzo dal nome file, inserimento righe; verifica che la cronologia sia ricostruita (3 viaggi, 1 nuovo mezzo).

**Esecuzione:**

```bash
python debug_tester.py
python debug_tester.py --pause   # a fine report: "Premi INVIO per chiudere..." (utile con doppio click)
```

Variabile d’ambiente opzionale: `CVS_TESTER_PAUSE=1` per abilitare la pausa senza passare `--pause`.

## Note operative

- Per cambiare logo: sostituire **`assets/images.jpg`**; alla prossima build l’icona EXE verrà rigenerata da `build_exe.py`.
- Il database e i backup rimangono nella directory di lavoro dell’app: utile per portabilità (chiavetta/PC diversi) ma richiede permessi di scrittura sulla cartella.
- **Salva (Nuovo)** = nuovo viaggio; **Salva (Modifica)** = aggiorna il viaggio della riga selezionata nella tabella.

## Dettagli implementativi e problemi risolti

Modifiche e correzioni applicate durante lo sviluppo:

- **Dipendenze**
  - `requirements.txt`: PyQt5, SQLAlchemy, pandas, openpyxl, psutil. Per la build dell’eseguibile `build_exe.py` installa/verifica anche **Pillow** (conversione logo → icona .ico). Hidden imports nel `.spec`: SQLAlchemy, Pandas, OpenPyXL, psutil.

- **Database e sessioni**
  - **`expire_on_commit=False`** nella session factory (in `database.py`): evita `DetachedInstanceError` quando si accede agli attributi degli oggetti dopo il commit (es. dopo INSERT/UPDATE in controller).

- **Robustezza e UX**
  - **Global exception hook**: in caso di eccezione non gestita il lock viene sempre rilasciato e viene mostrato un messaggio critico; l’app non si chiude in silenzio.
  - **Conferma chiusura**: il messaggio “Stefano, vuoi confermare la chiusura dell’applicazione?” usa pulsanti **“Sì”** e **“No”** in italiano (non le etichette di default Qt “Yes”/“No”), tramite `addButton(..., YesRole/NoRole)`.

- **UI**
  - Titolo **“Nuovo viaggio / Modifica”** posizionato **dentro** la card (non a cavallo tra sfondo e card), tramite stile QSS e layout.
  - Import esplicito di **`QTableWidgetItem`** in `main.py` per la compilazione delle celle della tabella viaggi.

- **Script di test (`debug_tester.py`)**
  - Opzione **`--pause`**: a fine esecuzione chiede “Premi INVIO per chiudere…”, così la console non si chiude subito (utile con doppio click su Windows).
  - **Test di retention backup**: tra la creazione dei 35 backup viene introdotto un breve ritardo per garantire timestamp unici nei nomi file e consentire il corretto ordinamento/retention (30 file mantenuti).
  - Variabile d’ambiente opzionale: `CVS_TESTER_PAUSE=1` per abilitare la pausa senza passare `--pause`.

