# Database

Il database PostgreSQL + PostGIS è l'unica fonte dei dati letti dai modelli e
dalla piattaforma Web GIS. Contiene le osservazioni meteorologiche (originali e
normalizzate), le osservazioni satellitari Sentinel-2, Landsat e Sentinel-3 e i
riferimenti territoriali dell'area di studio.

## Servizio di sviluppo

Il servizio usa l'immagine `imresamu/postgis:18-3.6-bookworm` (PostgreSQL 18,
PostGIS 3.6, ARM64 e AMD64). I dati sono nel volume `uhai-dev_postgis_data`,
montato in `/var/lib/postgresql`.

```bash
docker compose up -d --wait db
docker compose exec db psql -U uhai -d uhai
```

Connessione locale: `localhost:5432`, database e utente `uhai`, password di
sviluppo `uhai_dev_only` (sovrascrivibile con `UHAI_DB_PASSWORD`). La porta è
esposta solo sull'interfaccia di loopback. `docker compose down` conserva i
dati; eliminare il volume cancella definitivamente tutto, compresi i layer
importati dall'esterno come `uhai.comu_geom`.

## Inizializzazione

Compose monta la cartella `init/`; PostgreSQL esegue i file in ordine di nome,
ciascuno in una transazione. Insieme costituiscono la definizione canonica del
database:

| File | Contenuto |
| --- | --- |
| `init/01-schema.sql` | PostGIS, fuso orario UTC, schemi, tabelle, sequenze, vincoli, indici, commenti |
| `init/02-functions.sql` | Funzioni, trigger e viste, comprese le funzioni di importazione da staging |
| `init/03-data.sql` | Dati di riferimento fissi con semplici `INSERT INTO`: fornitori, reti, variabili, contesti, piattaforme satellitari |

L'inizializzazione crea solo schema e cataloghi: stazioni, osservazioni e
staging restano vuoti finché non si eseguono gli importer. I file valgono per
un database vuoto e non esiste una cronologia di migrazioni; per aggiornare
una funzione su un volume esistente si riesegue `init/02-functions.sql` (le
istruzioni sono `CREATE OR REPLACE`). Il codice SQL in
`backend/tests/fixtures/legacy_sql` è solo una fixture di test.

## Contenuto attuale

| Insieme | Contenuto |
| --- | --- |
| Osservazioni meteorologiche operative | 17.302.567 osservazioni, 280 stazioni (tabella sotto) |
| Staging meteorologico | SIR 10.780.529 osservazioni di 405 stazioni; ITIS 648.052 righe; AirQino 504.041; SkyTel 2.122.723 |
| Landsat 8/9 C2 L2 ST | 96 scene, 41.046.240 osservazioni |
| Sentinel-3 SLSTR L2 LST | 1.305 granuli (S3A 666, S3B 639), 453.343 osservazioni |
| Sentinel-2 L2A | 224 acquisizioni a 10 e 20 m (448 estrazioni), 1.077.305.600 osservazioni |
| Riferimenti territoriali | 5 layer: maschera rurale, confine comunale, poligono urbano, statistiche altimetriche urbane, griglia a 100 m (38.479 celle) |
| Confini comunali della Toscana | `uhai.comu_geom`, 1.322 parti |

Tutte le consegne satellitari (fornitore `SIGEO`, ottobre 2025 – ottobre 2026)
sono complete; nessuna è accettata scientificamente: Landsat, Sentinel-3 e
Sentinel-2 a 10 m sono `pending`, Sentinel-2 a 20 m è `flagged`.

| Rete | Variabile | Contesto | Osservazioni | Stazioni | Periodo (UTC) |
| --- | --- | --- | ---: | ---: | --- |
| SIR | AIR_TEMP | INSTANT_2M | 6.359.427 | 266 | 2025-12-17 – 2026-09-30 |
| SIR | REL_HUMIDITY | INSTANT_2M | 4.421.102 | 209 | 2025-12-17 – 2026-09-30 |
| AQ (AirQino) | AIR_TEMP | INSTANT_4M | 499.010 | 11 | 2026-06-01 – 2026-08-31 |
| AQ (AirQino) | REL_HUMIDITY | INSTANT_4M | 499.010 | 11 | 2026-06-01 – 2026-08-31 |
| STA (SkyTel) | AIR_TEMP | INSTANT_UNKNOWN_LEVEL | 2.121.773 | 2 | 2015-08-01 – 2026-10-12 |
| STA (SkyTel) | REL_HUMIDITY | INSTANT_UNKNOWN_LEVEL | 2.121.779 | 2 | 2015-08-01 – 2026-10-12 |
| ITIS | AIR_TEMP | INSTANT_UNKNOWN_LEVEL | 640.221 | 1 | 2013-12-31 – 2026-10-06 |
| ITIS | REL_HUMIDITY | INSTANT_UNKNOWN_LEVEL | 640.245 | 1 | 2013-12-31 – 2026-10-06 |

Le importazioni sono già state eseguite: non vanno ripetute né estese ad altre
sorgenti senza una richiesta esplicita del responsabile del progetto.

## Osservazioni meteorologiche

### Staging: dati originali

- `staging.sir_station`: sorgente, rete, ID esterno (NULL in tutte le
  stazioni attuali), etichetta leggibile, quota e geometria in EPSG:4326.
- `staging.sir_unit`: codice originale dell'unità, nome, URI WMO.
- `staging.sir_variable`: codice BUFR, FXY WMO e `fk_sir_unit`.
- `staging.sir_observation`: stazione, variabile, timestamp UTC, valore
  originale, entrambe le coppie di livello, intervallo temporale e
  affidabilità (`reliable`, NULL ovunque: la sorgente non fornisce flag di
  qualità).
- `staging.meteo_itis`, `staging.meteo_airqino2`, `staging.meteo_skytel`:
  testo grezzo esattamente come fornito.
- `staging.meteo_airqino`: un'estrazione AirQino aggregata, conservata solo
  come dato originale e mai letta da alcun importer.

Lo staging SIR conserva le unità WMO originali (kelvin, pascal). L'API non
legge mai lo staging; le importazioni vi aggiornano solo i marcatori `loaded`.

### Modello operativo

```text
meteo_source 1─N meteo_network 1─N meteo_station 1─N meteo_observation N─1 meteo_variable
                                                                       N─1 meteo_context
```

- `uhai.meteo_source`: `code` del fornitore in maiuscolo, `display_name`.
- `uhai.meteo_network`: `fk_meteo_source`, `code` (univoco nel fornitore),
  `display_name`. Il fornitore è quello attuale, non la cronologia delle
  importazioni.
- `uhai.meteo_station`: `fk_meteo_network`, `code` (univoco nella rete),
  `display_name`, `elevation` (metri), `geom` (Point, EPSG:4326).
- `uhai.meteo_variable`: le grandezze fisiche supportate — `code`,
  `display_name`, `unit`, `description`, `valid_min`/`valid_max` (limiti
  inclusivi di plausibilità fisica, non controlli di qualità) e `is_circular`
  (le grandezze angolari non vanno mai mediate né colorate con scale lineari).
- `uhai.meteo_context`: come è stato ottenuto un valore — `processing`
  (`instant`, `sum`, `mean`, `min`, `max`, `unknown`), `period_seconds`
  (intervallo che termina in `observed_at`), `level_type`
  (`height_above_ground`, `ground_surface`, `unknown`) e `level_height` (metri
  dal suolo).
- `uhai.meteo_observation`: `pkid` (int8), stazione, variabile, contesto,
  `observed_at`, `value`, `registered_at`. Un valore mancante non ha una riga
  (mai NULL, mai zero); gli zeri validi sì.

Il contesto distingue, per esempio, una temperatura istantanea a 2 m da una ad
altezza sconosciuta, o un accumulo di 15 minuti da un valore istantaneo, senza
reintrodurre l'intero modello BUFR di livelli e intervalli.

### Identità, vincoli e convenzioni

- Identità: `UNIQUE (fk_meteo_station, fk_meteo_variable, observed_at)`. Il
  contesto non fa parte dell'identità e le importazioni mantengono un solo
  contesto per serie stazione/variabile: un nuovo contesto per una serie
  esistente è un conflitto. Stazioni diverse dello stesso layer possono avere
  contesti diversi; l'API restituisce quello di ogni osservazione.
- `ck_meteo_observation_value_finite` rifiuta NaN e ±Infinity; il trigger
  `trg_meteo_observation_value` rifiuta valori fuori dai limiti della variabile.
- Indici: l'indice univoco serve le serie stazione/variabile/tempo;
  `idx_meteo_observation_variable_time (fk_meteo_variable, observed_at)` serve
  disponibilità e layer, che filtrano sempre prima la variabile.
- PK `pkid` (int4 per cataloghi e stazioni, int8 per le osservazioni) con
  sequenze `<table>_seq` associate tramite ownership; FK `fk_<table>`. Nessuna
  tabella applicativa è in `public`.
- Non si usa mai `name` come nome di colonna o campo nei modelli e nei
  contratti del progetto: `display_name` è l'etichetta leggibile. Sono esclusi
  i campi grezzi conservati nello staging e i formati esterni.
- Nessun suffisso di unità nei nomi dei campi: le unità sono nel catalogo, nei
  commenti SQL e nella documentazione.

### Timestamp

- `observed_at`: l'istante in cui la stazione ha osservato l'evento; per le
  statistiche su intervalli, la **fine** dell'intervallo (convenzione DB-All.e).
- `registered_at`: quando il sistema sorgente ha registrato l'evento, mai
  l'istante di ingestione in UHAI. Ammette NULL, non ha valore predefinito e si
  copia solo se la sorgente lo fornisce; oggi è NULL ovunque.

Entrambi sono `timestamptz`, presentati in UTC.

### Catalogo delle variabili e dei contesti

Dati fissi caricati da `init/03-data.sql`. Le importazioni cercano le voci per
codice e falliscono se una manca; non creano né rinominano mai voci del
catalogo.

| Codice | Denominazione | Unità | Limiti | Circolare |
| --- | --- | --- | --- | --- |
| AIR_TEMP | Temperatura dell'aria | °C | ≥ −273.15 | no |
| REL_HUMIDITY | Umidità relativa | % | 0–100 | no |
| ATM_PRESSURE | Pressione atmosferica al livello della stazione, non ridotta al livello del mare | hPa | ≥ 0 | no |
| WIND_SPEED | Velocità del vento | m/s | ≥ 0 | no |
| WIND_DIRECTION | Direzione di provenienza del vento, rispetto al nord geografico | ° | 0–360 | sì |
| PRECIPITATION | Precipitazione, equivalente in acqua liquida, nel periodo del contesto | mm | ≥ 0 | no |

| Contesto | Elaborazione | Periodo | Livello |
| --- | --- | --- | --- |
| INSTANT_2M | instant | - | 2 m dal suolo |
| INSTANT_4M | instant | - | circa 4 m dal suolo (altezza approssimativa di installazione, AirQino) |
| INSTANT_10M | instant | - | 10 m dal suolo |
| INSTANT_SURFACE | instant | - | superficie del suolo o dell'acqua |
| SUM_900S_SURFACE | sum | 900 s con termine in `observed_at` | superficie del suolo o dell'acqua |
| INSTANT_UNKNOWN_LEVEL | instant | - | non documentato |
| UNSPECIFIED | non documentata | - | non documentato (definito, inutilizzato) |

Altre grandezze (raffica, radiazione, punto di rugiada, variabili del suolo) si
aggiungono solo quando una sorgente ne documenta significato e unità.

### Corrispondenza delle sorgenti

Definizioni: WMO BUFR Table B tramite il catalogo verificato in
`importers/catalogs/` (<https://codes.wmo.int/bufr4/b>); livelli DB-All.e
(<https://arpa-simc.github.io/dballe/general_ref/ltypes.html>: 1 = superficie,
103 = altezza dal suolo in mm) e intervalli temporali
(<https://arpa-simc.github.io/dballe/general_ref/tranges.html>: 254 =
istantaneo, 1 = accumulo su P2 secondi, validità alla fine dell'intervallo).
Unità e significati non documentati dalle sorgenti sono stati confermati dal
responsabile del progetto o dal proprietario dei dati.

| Campo sorgente | Variabile | Unità originale | Conversione | Significato temporale e verticale | Stato |
| --- | --- | --- | --- | --- | --- |
| SIR B12101, livello 103/2000, [254,0,0] | AIR_TEMP | K | − 273.15 | istantaneo, 2 m (INSTANT_2M) | supportato |
| SIR B13003, livello 103/2000, [254,0,0] | REL_HUMIDITY | % | nessuna | istantaneo, 2 m | supportato |
| SIR B10004, livello 1, [254,0,0] | ATM_PRESSURE | Pa | ÷ 100 | istantaneo, alla stazione (non ridotta al livello del mare) | supportato |
| SIR B11001, livello 103/10000, [254,0,0] | WIND_DIRECTION | degree true | nessuna | istantaneo, 10 m | supportato |
| SIR B11002, livello 103/10000, [254,0,0] | WIND_SPEED | m/s | nessuna | istantaneo, 10 m | supportato |
| SIR B13011, livello 1, [1,0,900] | PRECIPITATION | kg m-2 | nessuna (1 kg m-2 = 1 mm) | somma sui 900 s con termine in `observed_at` | supportato |
| SIR B13012 | - | m | - | neve fresca «accumulata» su 900 s: valori speciali non documentati | sospeso |
| AirQino `temperature`, `humidity` | AIR_TEMP, REL_HUMIDITY | °C, % | nessuna | istantaneo, circa 4 m (INSTANT_4M) | supportato |
| SkyTel `temperature`, `humidity` | AIR_TEMP, REL_HUMIDITY | °C, % | nessuna | istantaneo, altezza non documentata (INSTANT_UNKNOWN_LEVEL) | supportato |
| ITIS `outtemp`, `outhumidity` | AIR_TEMP, REL_HUMIDITY | °C, % | nessuna | istantaneo (`dataora` è l'istante della misura), altezza non documentata | supportato |
| Altre colonne ITIS | - | - | - | significato, unità o intervallo non documentati, valori sentinella o assenti | sospese |

Lo staging SIR attuale contiene solo B12101 e B13003; le altre corrispondenze
SIR sono supportate dalle funzioni ma oggi non hanno dati. I valori non
mappati restano nello staging e le importazioni li riportano come
`measurements_unsupported`. Un campo non si mappa mai dal solo nome.

### Funzioni di importazione da staging

Ogni importazione richiede una chiamata esplicita:

```sql
SELECT * FROM staging.import_sir();                       -- MH / SIR
SELECT * FROM staging.import_itis(
    11.8733125, 43.4648125, 'Europe/Rome', '%', true);    -- ITIS / ITIS
SELECT * FROM staging.import_airqino2();                  -- CNR / AQ
SELECT * FROM staging.import_skytel();                    -- SKYTEL / STA
-- Rebuild without touching staging: add p_replay => true, e.g.
SELECT * FROM staging.import_sir(p_replay => true);
```

Regole comuni, applicate in modo set-based:

- valore assente (NULL, vuoto, stringa `NULL`): nessuna misura;
- testo non interpretabile, NaN, ±Infinity o valore fuori dai limiti: `invalid`;
- righe sorgenti con valori diversi per la stessa stazione/variabile/istante:
  `conflict` per tutte, senza preferirne alcuna;
- valore e contesto già memorizzati identici: `duplicate`; diversi, o serie
  con un altro contesto: `conflict`. I valori memorizzati non vengono mai
  sovrascritti;
- altrimenti `inserted`.

Problemi a livello di riga (timestamp non interpretabile o ambiguo, codice o
coordinate non validi, metadati di stazione in conflitto, nessun valore
supportato) rifiutano l'intera riga. Gli errori imprevisti del database
interrompono la chiamata e la transazione. Non restano stazioni senza
osservazioni.

Colonne restituite, uguali per le quattro funzioni: `rows_read`,
`rows_loaded`, `rows_rejected`, `measurements_inserted`,
`measurements_duplicate`, `measurements_invalid`, `measurements_conflict`,
`measurements_unsupported`, `stations_inserted`, `coordinates_updated`,
`coordinate_conflicts`.

**Marcatori `loaded` e replay.** La chiamata predefinita legge le righe con
`loaded = 0` e incrementa `loaded` solo se ogni misura supportata della riga è
`inserted` o `duplicate`; le altre restano a 0 e una nuova esecuzione è
idempotente. `p_replay => true` rilegge tutte le righe, non scrive marcatori e
non modifica lo staging: serve a ricostruire le osservazioni. Ogni chiamata
analizza l'intera tabella sorgente per individuare righe discordanti.

#### SIR (`staging.import_sir`)

Fornitore `MH` / MeteoHub, rete `SIR` / SIR Toscana. Sono supportate le
stazioni di staging `meteohub` / `sir-toscana` e le corrispondenze di
`staging.sir_measurement_mapping()`; una variabile mappata con unità diversa è
`invalid`. Poiché la sorgente non fornisce identificativi, il codice di
stazione è `SIR-` seguito dall'MD5 dell'EWKB del punto EPSG:4326 (ordine dei
byte XDR): è un identificativo interno, non un codice SIR ufficiale. Stazioni
coincidenti con metadati diversi vengono rifiutate per una risoluzione
manuale. Nessun filtro di affidabilità.

#### ITIS (`staging.import_itis`)

`staging.import_itis(p_longitude, p_latitude, p_timezone, p_humidity_unit,
p_is_observation_time DEFAULT false, p_replay DEFAULT false)`. Fornitore
`ITIS` / ITIS G. Galileo Arezzo, rete e stazione `ITIS`. Posizione: centro
della cella Plus Code `8FMHFV7F+W8` (longitudine 11.8733125, latitudine
43.4648125, EPSG:4326; centro di una cella, non posizione rilevata del
sensore), senza quota. `dataora` è l'ora locale `Europe/Rome`: gli orari
inesistenti o ambigui al cambio dell'ora legale vengono rifiutati, senza mai
sostituire un offset fisso.

#### AirQino (`staging.import_airqino2`)

Fornitore `CNR`, rete `AQ` / AirQino. `smart_id` è il codice della stazione;
le stazioni mancanti vengono create senza quota. `timestamp_utc` è UTC.
Letture istantanee in °C e %, sensori a circa 4 m dal suolo per tutta la rete.

Le coordinate vengono ricavate a ogni chiamata dall'intera tabella di
staging, così importazioni incrementali e replay convergono:

- **lettura ammissibile**: riga non rifiutata con almeno una misura valida e
  nessuna misura in conflitto;
- **posizione**: le coordinate del più recente `observed_at` in cui tutte le
  letture ammissibili concordano;
- **conflitto**: letture discordanti all'istante più recente; nessuna viene
  preferita, il conflitto è contato in `coordinate_conflicts` e la stazione
  resta all'ultima posizione non ambigua;
- **nessuna posizione risolvibile**: una stazione esistente conserva la sua
  geometria; una nuova non viene creata.

Due istanti di SMART270 (2026-07-01, 13:35 e 19:21 UTC) hanno righe sorgenti
discordanti e restano conflitti.

#### SkyTel (`staging.import_skytel`)

Fornitore `SKYTEL`, rete `STA` / SkyTel Arezzo. `station` è l'ID Weather
Underground della stazione; nessuna quota. `observedat` è UTC; letture
istantanee ogni 5 minuti in °C e %, altezza non documentata.

| Codice | Etichetta | Riferimenti |
| --- | --- | --- |
| IARAREZZ2 | SkyTel - Via Fiorentina 218/A, Arezzo | <https://meteo.skytel.it/>, <https://www.wunderground.com/dashboard/pws/IARAREZZ2> |
| ITOSCANA327 | Località Stroppiello | <https://www.wunderground.com/dashboard/pws/ITOSCANA327> |

- Una riga con temperatura **e** umidità entrambe pari a 0 è un segnaposto
  per valori mancanti e viene rifiutata; un singolo zero è una misura valida.
- Coordinate: stessa regola di AirQino.
- Il resto è importato come fornito, comprese anomalie entro i limiti fisici
  (per esempio −29.1 °C il 2016-04-20 su IARAREZZ2, umidità sotto il 5%).

Importare una nuova estrazione nella stessa tabella è sicuro: i nuovi istanti
vengono inseriti, quelli identici sono duplicati, quelli diversi conflitti.
Per **sostituire** l'estrazione attuale, solo su richiesta esplicita del
responsabile e in un'unica transazione:

```sql
BEGIN;
DELETE FROM uhai.meteo_observation o
    USING uhai.meteo_station s, uhai.meteo_network n
    WHERE o.fk_meteo_station = s.pkid AND s.fk_meteo_network = n.pkid AND n.code = 'STA';
-- replace staging.meteo_skytel rows here (keep a copy of the old extract)
SELECT * FROM staging.import_skytel();
COMMIT;
```

## Osservazioni satellitari

Le osservazioni satellitari si importano direttamente dai file delle consegne
con gli importer Python ([importers/README.md](../importers/README.md)),
senza staging.

### Cataloghi condivisi

- `uhai.satellite_platform`: S2A/S2B/S2C, LANDSAT_8/9, S3A/S3B
  (`init/03-data.sql`).
- `uhai.satellite_acquisition`: prodotti sorgenti versionati.
- `uhai.satellite_extraction`: i file consegnati, identificati da fornitore,
  SHA-256, acquisizione e griglia (`NULLS NOT DISTINCT`); conserva il JSON
  originale completo dei metadati. La stessa consegna non si registra due
  volte; prodotti o consegne corretti creano nuovi record, mai sovrascritture.
- `uhai.satellite_grid`: tile sorgenti completi (non i ritagli), proiettati
  in metri, non ruotati, nord in alto, nel CRS nativo (EPSG:32632 o 32633).
  L'impronta SHA-256 usa la definizione spaziale canonica (srid, risoluzione,
  origine, rotazione) senza le dimensioni, che possono restare NULL se non
  note. Le griglie referenziate sono immutabili.
- `uhai.satellite_pixel`: identità `(grid, row, col)` con indici a partire da
  zero; il centro è calcolato da un trigger e trasformato esplicitamente in
  EPSG:32632.

### Tabelle delle osservazioni

- `uhai.sentinel2_observation`: una riga per estrazione e pixel; DN (int4),
  riflettanze calibrate e indici (real), validità e flag di qualità. Validità
  false implica riflettanza NULL ma conserva il DN; validità NULL indica una
  banda assente; B03/B04/B08 sono obbligatorie. Un valore mancante non è mai
  zero.
- `uhai.landsat_observation`: ST_B10/ST_QA grezzi, LST in °C (float8),
  incertezza in kelvin, QA_PIXEL grezzo e campi QA decodificati generati.
  ST_B10 pari a 0 o −9999 è mancante; ST_QA −9999 è mancante, mentre
  un'incertezza pari a zero è valida. Il campionamento di consegna a 30 m e la
  risoluzione termica di 100 m sono distinti nei metadati.
- `uhai.sentinel3_observation`: riga e colonna locali all'acquisizione, centro
  nativo in EPSG:4326, `row_reference_at`, LST e incertezza grezze, LST in °C,
  incertezza in kelvin, `confidence_in` e flag booleani generati. Non esistono
  una griglia regolare né un'impronta dei pixel: si conservano solo i centri.
  DN −32768 corrisponde a valori calibrati NULL; i codici grezzi di confidenza
  sono conservati. `row_reference_at` si riferisce al punto sub-satellitare del
  produttore, non all'istante esatto del pixel.

Chiavi esterne composte impongono la coerenza tra osservazione, estrazione e
griglia; trigger verificano la compatibilità dei prodotti. Non esiste una FK
verso le stazioni meteorologiche: stazioni e satelliti si associano con regole
spaziali e temporali esplicite, e LST e temperatura dell'aria restano
grandezze distinte.

### Completamento e accettazione

Completamento dell'importazione e accettazione scientifica sono indipendenti.
Le viste `sentinel2_observation_completed`, `landsat_observation_completed` e
`sentinel3_observation_completed` escludono le estrazioni incomplete; le viste
`..._accepted` richiedono anche l'accettazione scientifica, che nessun
importer assegna. Le viste non scelgono tra versioni, non filtrano nubi o
acqua e non costruiscono dataset: la selezione è compito dei modelli.

## Riferimenti territoriali

`uhai.territorial_layer` / `territorial_feature` conservano, nel CRS nativo
EPSG:3003, i layer del progetto QGIS dell'area di studio (maschera rurale,
confine comunale, poligono urbano, statistiche altimetriche) e la griglia
statica a 100 m dei modelli. La vista `uhai.suhi_rural_reference` è il
riferimento rurale adottato: la maschera rurale intersecata con il Comune di
Arezzo (82 feature, 2,7664946777 km²). Vedere
[QGIS_REFERENCE.md](QGIS_REFERENCE.md) e, per la disponibilità delle
osservazioni termiche sul riferimento, [SUHI_THERMAL_COVERAGE.md](SUHI_THERMAL_COVERAGE.md).

## Test

Dalla radice del repository, con il database di sviluppo attivo:

```bash
UHAI_TEST_DB=1 .venv/bin/python -m unittest discover -s importers/tests -v
```

I test delle funzioni SQL (`test_import_sir_sql.py`, `test_import_itis_sql.py`,
`test_import_airqino2_sql.py`, `test_import_skytel_sql.py`) creano ed
eliminano database temporanei dai file `init/*.sql`, con soli dati sintetici;
quelli degli importer satellitari lavorano in transazioni annullate.
