# Importer dei dati

Codice che carica i dati nel database PostgreSQL/PostGIS
([database/README.md](../database/README.md)):

| File | Cosa importa | Destinazione |
| --- | --- | --- |
| `import_meteohub.py`, `meteo_catalog.py`, `catalogs/` | esportazioni MeteoHub (SIR) in JSON Lines | `staging.sir_*` |
| `import_sentinel2.py` | consegne Sentinel-2 L2A (CSV/gzip e JSON) | `uhai.satellite_*`, `uhai.sentinel2_observation` |
| `thermal_import.py`, `import_landsat.py`, `import_sentinel3.py` | consegne Landsat C2 L2SP e Sentinel-3 SLSTR LST | `uhai.satellite_*`, `uhai.landsat_observation`, `uhai.sentinel3_observation` |
| `import_qgis_reference.py`, `verify_qgis_reference.py` | riferimenti territoriali del progetto QGIS dell'area di studio | `uhai.territorial_*` |

I dati meteorologici delle altre reti (ITIS, AirQino, SkyTel) arrivano come
tabelle grezze in `staging`; il passaggio dallo staging al modello operativo
avviene con funzioni SQL (`staging.import_sir()` e simili, vedere
[database/README.md](../database/README.md#funzioni-di-importazione-da-staging)),
i cui test sono in `tests/`. Le importazioni si eseguono solo su richiesta
esplicita: l'inizializzazione del database non carica dati.

## Ambiente

Python 3.11. Gli importer MeteoHub e satellitari richiedono solo psycopg 3, e
i loro controlli offline (`--check-only`, `--validate-only`) la sola libreria
standard. Gli importer QGIS usano anche NumPy, rasterio, pyogrio, shapely e
pyproj, con le stesse versioni di `models/requirements.txt`; le loro wheel
includono GDAL, GEOS e PROJ. Dalla radice del repository:

```bash
python3 -m venv .venv
.venv/bin/pip install -r importers/requirements.txt
```

Connessione: variabili `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`,
`PGPASSWORD` (anche `UHAI_DB_PORT`, `UHAI_DB_PASSWORD`), con i valori
predefiniti del servizio di sviluppo. Gli importer satellitari leggono anche
il file `.env` del repository (`--env-file`); i valori già presenti
nell'ambiente prevalgono. Le password non si passano mai come argomenti.

## MeteoHub (SIR)

```bash
.venv/bin/python importers/import_meteohub.py --validate-only /path/to/export.json
.venv/bin/python importers/import_meteohub.py /path/to/export.json
.venv/bin/python importers/import_meteohub.py /path/to/exports/*.json
```

### Formato e significato

L'esportazione MeteoHub è in formato **JSON Lines** (un oggetto della
versione `0.1` per riga, nonostante il suffisso `.json`), letto in streaming e
caricato con COPY verso tabelle temporanee.

- `network`, `ident`, B01019 e B07030 corrispondono a rete, identificativo
  esterno, nome e quota in metri; la sorgente è `meteohub`.
- Longitudine e latitudine intere sono divise per 100000 e memorizzate come
  punti EPSG:4326; B05001/B06001 vengono controllati quando presenti.
- `date` con fuso orario è normalizzata in UTC; timestamp senza fuso sono
  rifiutati.
- Sono osservazioni solo le variabili nei contesti di misura; i metadati di
  stazione e di calendario non lo sono.
- I valori sono copiati **senza conversione di unità**: 305.35 K resta 305.35
  e i Pa non diventano hPa. I codici sono risolti con il
  [sottoinsieme verificato della WMO Table B](catalogs/README.md); descrittori
  sconosciuti o unità in conflitto interrompono il file.
- Entrambe le coppie di livelli e i tre elementi di `timerange` sono
  conservati invariati, quindi valori istantanei e cumulati restano distinti.
- Le misure nulle sono contate e scartate, mai sostituite con zero.
  L'affidabilità resta NULL (la sorgente non fornisce flag di qualità);
  attributi non vuoti generano un errore finché il loro significato non è
  mappato.

Le stazioni sono riconosciute per sorgente, rete e identificativo esterno,
oppure per sorgente, rete e coordinate quando `ident` è nullo, come in tutte
le stazioni SIR attuali: è un criterio interno, non un codice ufficiale del
fornitore. Nomi, quote o posizioni in conflitto generano un errore.

### Transazioni e ricevute

Ogni file è una transazione: un record non valido o un valore in conflitto
con quello memorizzato annulla l'intero file, mentre i file già confermati
restano. Le osservazioni identiche ripetute vengono saltate; valori diversi
per la stessa identità sono un errore, mai una sovrascrittura.

Ogni file confermato stampa una ricevuta JSON (percorso, SHA-256, ora di
importazione UTC, conteggi, SHA-256 e data del catalogo), da accumulare
accanto alle sorgenti, per esempio in `data/meteohub-import-receipts.jsonl`;
avanzamento ed errori vanno su stderr. Il file registra le esecuzioni: lo
stesso file può comparire più volte (`observations_inserted` e
`duplicates_skipped` distinguono una prima importazione da una riesecuzione).
I file grezzi vanno conservati in sola lettura, insieme alla richiesta di
estrazione e alla licenza del fornitore, che non sono nel file.

`--validate-only` controlla parsing e copertura del catalogo senza
connettersi al database. `--sync-catalog` completa unità e nomi delle
variabili già presenti nello staging senza toccare le osservazioni; unità in
conflitto o codici non supportati falliscono in modo atomico. `--catalog`
seleziona un'altra istantanea verificata del catalogo.

## Consegne satellitari

```bash
D="/path/to/delivery"   # the delivery folder
.venv/bin/python importers/import_sentinel2.py --input "$D" --provider SIGEO --check-only
.venv/bin/python importers/import_landsat.py --input "$D" --provider SIGEO --check-only
.venv/bin/python importers/import_sentinel3.py --input "$D" --provider SIGEO --check-only
```

Senza `--check-only` gli importer scrivono nel database; con l'opzione
eseguono una validazione offline completa senza connettersi. `--report`
scrive un nuovo file JSON e non ne sovrascrive mai uno esistente.

### Comportamento comune

- **Lettura diretta, senza staging.** I CSV (anche `.csv.gz`, letti
  direttamente) sono elaborati in streaming a batch limitati
  (`--batch-size`, predefinito 100000 per Sentinel-2 e 50000 per Landsat e
  Sentinel-3) e caricati con COPY nelle tabelle normalizzate.
- **Metadati.** Ogni consegna ha un JSON di metadati: un sidecar per file
  (`samples_*.json` per Sentinel-2, `<stem>_metadati.json` per Landsat e
  Sentinel-3) oppure un catalogo di periodo (`*_metadati.json`) che descrive
  tutti i file del periodo. Il JSON completo è conservato in ogni estrazione;
  `--metadata` lo indica esplicitamente per un singolo file.
- **Integrità.** Lo SHA-256 dei byte consegnati (il gzip, se compresso) è
  calcolato in un passaggio preliminare e ricalcolato durante la lettura, per
  rilevare modifiche. Gli hash dichiarati dal fornitore sono verificati quando
  presenti (`impronte_sha256.txt` o `--checksum-file` per i file termici);
  quando mancano, lo SHA-256 locale è un riferimento di integrità, non una
  prova della consegna, e lo si annota nei `validation_notes`.
- **Atomicità.** Ogni file è una transazione: acquisizioni, griglie, pixel,
  osservazioni e completamento vengono annullati insieme in caso di dati
  malformati, duplicati, hash o conteggi discordanti o errori del database. I
  file già confermati restano; non esiste la ripresa parziale di un file.
- **Riesecuzioni.** Una consegna completa identica viene saltata solo dopo
  aver verificato contenuto e metadati; consegne incomplete o metadati in
  conflitto sono un errore esplicito. Un advisory lock serializza le
  importazioni.
- **Nessuna elaborazione scientifica.** DN, valori calibrati, valori nulli,
  validità e flag di qualità sono conservati; calibrazioni, formule e
  contatori dichiarati sono verificati. Nessun filtro nubi, ricalibrazione,
  ricampionamento o allineamento con le stazioni. Gli importer non accettano
  mai scientificamente una consegna.
- **Versioni sostituite.** Le acquisizioni dichiarate come superate
  (`superseded`) generano un errore.

### Sentinel-2 (`import_sentinel2.py`)

- Contratto L2A a 10 e 20 m in EPSG:32632; `--resolution 10 20` seleziona le
  risoluzioni. Sono obbligatorie le mappe per risoluzione
  `native_resolution_m`/`resampling`, `resampling_source = native` e
  `nearest_tie = right-below`; la calibrazione è per acquisizione e SCL non è
  scalata.
- Con un catalogo di periodo, i file dichiarati si cercano per nome ovunque
  sotto la cartella del catalogo (nomi duplicati sono un errore); i file
  dichiarati ma assenti sono elencati come `missing` e fanno fallire
  l'esecuzione, salvo `--allow-missing`. Il catalogo non dichiara hash per
  file né `observation_id`, che si prende dal CSV (costante nel file).
- Sono accettati gli ID Planetary Computer e Element84
  (`S2C_32TQP_20260407_0_L2A`): gli Element84 hanno offset di calibrazione 0
  (DN già armonizzato), i Planetary −0.1. Le riflettanze calibrate sono
  confrontabili tra i due fornitori, i DN grezzi no.
- Le griglie sono i tile sorgenti completi: l'origine si ricava dalla
  trasformazione del ritaglio togliendo gli offset sorgenti; le dimensioni del
  tile non si deducono mai dal ritaglio. L'impronta SHA-256 della griglia usa
  srid, risoluzione, origine e rotazione. Ogni pixel è verificato rispetto al
  ritaglio dichiarato; i duplicati sono rilevati con una bitmap per ritagli
  fino a 200 milioni di celle.
- Stato di validazione: 10 m `pending`; 20 m `flagged`, finché il
  campionamento nearest «right-below» da 10 a 20 m dichiarato non è
  verificato in modo indipendente.

### Landsat e Sentinel-3 (`thermal_import.py`)

`import_landsat.py` e `import_sentinel3.py` condividono il motore
`thermal_import.py`. Un file può descrivere più acquisizioni; il sidecar è
`<stem>_metadati.json` sia per `x.csv` sia per `x.csv.gz`, e in una cartella
il gzip prevale sul file non compresso. Una consegna il cui JSON dichiara
l'altro prodotto viene saltata.

- **Landsat.** Le scene arrivano in EPSG:32632 o EPSG:32633 (path 191): le
  griglie mantengono il CRS nativo e il trigger dei pixel trasforma i centri
  in EPSG:32632; altri CRS sono un errore. Conversione kelvin/Celsius,
  coordinate affini dichiarate e ogni campo QA sono verificati rispetto al
  JSON; i valori non sono calibrati due volte.
- **Sentinel-3.** Si conservano riga e colonna locali e il centro nativo in
  EPSG:4326, senza griglia regolare né impronta. Le codifiche possono
  dipendere da `processing_baseline` (004/005); `swath_shape` è per granulo.
  Coordinate ripetute, riempimenti cosmetici, pixel duplicati o non riempiti,
  nubi e osservazioni notturne sono conservati; i codici grezzi di confidenza
  (compreso 40, terra non riempita) non sono mai sostituiti con zero. I
  duplicati riga/colonna sono rilevati per granulo.
- Stato di validazione: `pending`.

## Riferimenti territoriali QGIS

`import_qgis_reference.py` memorizza i layer del progetto QGIS dell'area di
studio come poligoni esatti nel CRS nativo, con gli hash delle sorgenti e gli
stati 0/1/NoData separati; `verify_qgis_reference.py` ricostruisce la maschera
rurale e la confronta pixel per pixel con la sorgente. Comandi e controlli
sono in [database/QGIS_REFERENCE.md](../database/QGIS_REFERENCE.md#importazione-e-verifica).

## Test

```bash
.venv/bin/python -m unittest discover -s importers/tests -v
UHAI_TEST_DB=1 .venv/bin/python -m unittest discover -s importers/tests -v
```

I test usano solo dati sintetici. Con `UHAI_TEST_DB=1` provano anche il
database: i test degli importer lavorano in transazioni annullate (consumano
valori delle sequenze ma non lasciano dati); quelli delle funzioni SQL di
promozione (`test_import_{sir,itis,airqino2,skytel}_sql.py`) e della
sincronizzazione del catalogo creano un database usa e getta da
`database/init/*.sql` e lo eliminano al termine. Richiedono il database di
sviluppo attivo e il permesso CREATE DATABASE.
