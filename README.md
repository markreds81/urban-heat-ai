# Urban Heat AI (UHAI)

**Urban Heat AI** stima la temperatura della superficie terrestre (Land
Surface Temperature, LST) a 100 m nei giorni in cui manca un'immagine Landsat,
combinando il dato termico quasi quotidiano di Sentinel-3 con informazioni fini
sul territorio. Dalla LST ricava l'isola di calore urbana superficiale (Surface
Urban Heat Island, SUHI) e pubblica le mappe in una piattaforma Web GIS.

Il repository accompagna la tesi del Master in AI Engineering «Urban Heat AI:
identificazione e previsione delle isole di calore urbane mediante Machine
Learning e dati geospaziali», con area di studio il Comune di Arezzo e periodo
ottobre 2025 – ottobre 2026. Contiene il database dei dati, gli importer, i
modelli, i risultati riproducibili e la piattaforma Web GIS. Lo studio è la
base di partenza per sviluppi applicativi con Sigeo.

## Il problema

Le mappe termiche a scala di quartiere servono a individuare le zone più
calde di una città e a progettare interventi di adattamento climatico.
Landsat 8/9 fornisce la LST con un dettaglio di 100 m, ma passa sull'area ogni
8–16 giorni e trova spesso le nubi: ad Arezzo, su 96 scene del periodo solo 33
hanno un dato valido su almeno l'80% del comune. Sentinel-3 misura la LST quasi
ogni giorno, ma con pixel di circa 1 km.

Lo studio si chiede **in quale misura covariate territoriali e un modello di
Machine Learning migliorino, rispetto a una semplice calibrazione tra i
sensori, la stima della LST a scala fine in date non usate per
l'addestramento**.

## Metodo

- **Compito.** Regressione supervisionata su coppie cella-data: 38.479 celle
  da 100 m (EPSG:32632) e 33 date con Landsat e Sentinel-3 insieme, per
  1.176.628 righe. Il target è la LST Landsat; i predittori sono 3 variabili
  derivate da Sentinel-3 e 28 covariate di terreno, copertura del suolo,
  geometria solare, indici Sentinel-2 e contesto.
- **Ipotesi 1 (baseline).** M0, calibrazione lineare tra la LST di Sentinel-3
  e la media della LST Landsat sullo stesso pixel da 1 km.
- **Ipotesi 2.** Modelli con le covariate fini, di complessità crescente:
  M1 Ridge, M2 Random Forest, M3 XGBoost e M4, XGBoost sui residui di M0.
- **Validazione.** Validazione incrociata spazio-temporale a cinque fold
  (blocchi di 8 giorni e di 3 × 3 km, fascia di 500 m, embargo di 24 ore) e
  test esterno su 16 scene parzialmente nuvolose mai usate da alcun modello.
  Metrica: MAE per data. Verdetti con bootstrap a blocchi e correzione di
  Holm, fissati in un [protocollo](models/lst_fusion/PROTOCOLLO_IPOTESI_2.md)
  scritto prima dell'addestramento.
- **SUHI.** È un prodotto derivato:
  `SUHI(x,t) = LST(x,t) − LST_rurale(t)`, dove il riferimento rurale è la
  media pesata per area della LST su terreni agricoli del comune ad almeno
  500 m dall'edificato e tra 230 e 270 m di quota (2,77 km²).

## Risultati

- **Le covariate migliorano la stima.** M1 (Ridge) ha un errore medio
  assoluto per data di 2,78 °C in validazione incrociata e di 2,45 °C nel test
  esterno, contro 3,32 e 3,84 °C della calibrazione M0: conferma in entrambi.
- **La non linearità dei modelli ad alberi la peggiora** (M2 e M3 contro M1:
  smentita). Gli alberi descrivono bene la struttura spaziale della scena ma
  sbagliano il livello termico della giornata, che apprendono da predittori
  costanti entro la data.
- Le mappe di M1 portano da 33 a **205** i giorni con una mappa della LST a
  100 m nel periodo di studio.

Tutti i modelli, i verdetti e gli intervalli sono in
[Risultati del modello principale](#risultati-del-modello-principale); analisi
degli errori, interpretazione e limiti sono nella tesi.

## Dati

| Dato | Ruolo | Risoluzione | Licenza |
| --- | --- | --- | --- |
| Landsat 8/9 C2 L2 ST | Target (LST) | 30 m (termico 100 m) | USGS, pubblico dominio |
| Sentinel-3 SLSTR L2 LST | Ingresso termico | circa 1 km | Copernicus, libera |
| Sentinel-2 L2A | Bande e indici spettrali | 10/20 m | Copernicus, libera |
| ESA WorldCover 2021 v200 | Copertura del suolo, riferimento rurale | 10 m | CC BY 4.0 |
| DTM Regione Toscana | Quota, pendenza, esposizione | 10 m | CC BY 3.0 IT |
| Confine comunale ISTAT | Area di studio e griglia | vettoriale | CC BY 4.0 |
| ISPRA consumo di suolo; DSM 2021 Regione Toscana | Solo analisi esplorative | 10 m; 1 m | CC BY 4.0 IT; CC BY 4.0 |
| Stazioni ITIS, SkyTel, AirQino, SIR | Solo analisi esplorative e Web GIS | puntuale | condizioni dei fornitori |

Le stazioni misurano la temperatura dell'aria, una grandezza diversa dalla
LST: non sono ingressi del modello principale. Per le loro dimensioni i dati
originali non sono inclusi nel repository.

## Architettura

```text
consegne satellitari, esportazioni meteo,     PostgreSQL + PostGIS
progetto QGIS dell'area di studio   ── importers/ ──►  (provenienza, CRS,
                                                       unità dichiarate)
                                                              │
                                    models/ (dataset, addestramento, validazione,
                                    mappe esportate in data/reports/)
                                                              │
                                    backend/ (API FastAPI di sola lettura)
                                                              │
                                    frontend/ (Web GIS React + OpenLayers)
```

Il database è l'unica fonte dei modelli e della piattaforma. Le mappe dei
modelli sono file prodotti una volta, con verifica SHA-256, e il Web GIS li
mostra senza eseguire inferenza.

## Organizzazione del repository

| Cartella | Contenuto | Documentazione |
| --- | --- | --- |
| `database/` | Schema PostgreSQL/PostGIS (`database/init/`), test SQL dei riferimenti territoriali | [Database](#database) |
| `importers/` | Importazione delle esportazioni MeteoHub (SIR), delle consegne Sentinel-2, Landsat e Sentinel-3 e dei layer QGIS; catalogo WMO | [Importazione dei dati](#importazione-dei-dati) |
| `audits/` | Verifiche riproducibili in sola lettura sui dati del database | [Verifiche in sola lettura](#verifiche-in-sola-lettura) |
| `models/` | Modelli della tesi: `lst_fusion/` (modello principale), `direct/` e `ab/` (analisi esplorative), `shared/`, `thesis/` (figure e tabelle), `tests/`; il protocollo dell'ipotesi 2 | [Modelli](#modelli) |
| `backend/` | API FastAPI di sola lettura | [API del backend](#api-del-backend) |
| `frontend/` | Web GIS React + TypeScript + OpenLayers | [Web GIS](#web-gis) |
| `docker-compose.yaml` | Servizio PostGIS di sviluppo con volume persistente (e profilo facoltativo per il backend) | [Servizio di sviluppo](#servizio-di-sviluppo) |
| `AGENTS.md` | Regole per chi contribuisce al progetto, anche tramite agenti AI | — |

Oltre a questo README, il repository contiene solo due documenti Markdown:
`AGENTS.md` e il protocollo sperimentale
[`models/lst_fusion/PROTOCOLLO_IPOTESI_2.md`](models/lst_fusion/PROTOCOLLO_IPOTESI_2.md),
che è registrato con il suo SHA-256 e non va modificato.

## Avvio e ambienti

Requisiti: Docker, Python 3.11, Node.js ≥ 20.19 con npm 10+, un browser
moderno e l'accesso a Internet per i tile OpenStreetMap.

Il progetto usa tre ambienti separati:

| Ambiente | Serve a | Installazione |
| --- | --- | --- |
| `.venv` | importer, verifiche e backend | `make setup` (backend), più `.venv/bin/pip install -r importers/requirements.txt` per gli importer |
| `models/.venv` | tutti i modelli | `python3.11 -m venv models/.venv && models/.venv/bin/python -m pip install -r models/requirements.txt` |
| `frontend/node_modules` | Web GIS | `cd frontend && npm install` |

Le librerie geospaziali Python (rasterio, pyogrio, shapely, pyproj) includono
le proprie GDAL, GEOS e PROJ: non servono un GDAL di sistema né il Python di
un'applicazione GIS. XGBoost richiede un runtime OpenMP (libomp), che su
alcuni sistemi va installato a parte.

```bash
make setup                                # once: .venv with backend dependencies and backend/.env
make dev                                  # PostGIS + FastAPI on http://127.0.0.1:8000 (docs at /docs)
cd frontend && npm install && npm run dev # Web GIS on http://localhost:5173
```

`make setup` crea `.venv` e `backend/.env` solo se mancano; `make dev` avvia
PostGIS, attende che sia pronto e avvia FastAPI con ricaricamento automatico
(Ctrl+C ferma FastAPI, PostGIS resta attivo; `docker compose stop db` lo ferma
senza perdere dati). In alternativa il profilo Compose `backend` avvia l'API in
un container: `docker compose --profile backend up -d --wait --build`.

**Connessione al database.** Importer, verifiche, modelli e backend usano le
stesse variabili: `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`
(anche `UHAI_DB_PORT` e `UHAI_DB_PASSWORD`), con i valori predefiniti del
servizio di sviluppo; importer satellitari e modelli leggono anche il file
`.env` della radice (`--env-file`), senza sovrascrivere le variabili già
presenti. Le password non si passano mai come argomenti.

**Frontend.** L'URL del backend si imposta con `VITE_UHAI_API_BASE_URL`
(`frontend/.env.example`, da copiare in `.env.local`); il valore predefinito
`http://127.0.0.1:8000` coincide con quello di `make dev`. Altri comandi:

```bash
npm run typecheck   # TypeScript checking (tsc -b)
npm run lint        # oxlint
npm run test        # vitest: pure-logic tests, plus jsdom-rendered *.integration.test.tsx ones
npm run build       # type check + Vite production build into frontend/dist
npm run preview     # serve the production build locally
```

Un volume dati nuovo contiene solo schema e cataloghi: le osservazioni si
caricano con gli [importer](#importazione-dei-dati). Le mappe termiche del Web
GIS richiedono le cartelle dei run indicate in `backend/.env`
(`UHAI_LST_MAPS_DIR`, `UHAI_SUHI_MAPS_DIR`).

## Principi

- **LST e temperatura dell'aria sono grandezze diverse**, e una mappa di LST
  non è di per sé una mappa dell'isola di calore: la SUHI richiede un
  riferimento rurale dichiarato.
- **Dati osservati, derivati, stime dei modelli e spiegazioni** sono distinti
  nel codice, nell'API e nell'interfaccia.
- **Nessuna imputazione**: dove manca un ingresso obbligatorio non viene
  prodotta alcuna stima.
- **Provenienza e riproducibilità**: ogni importazione è atomica e conserva
  file, hash e sistema di riferimento; ogni esecuzione dei modelli scrive in
  una cartella nuova con codice, parametri, versioni delle librerie e hash.

## Database

Il database PostgreSQL + PostGIS è l'unica fonte dei dati letti dai modelli e
dalla piattaforma Web GIS: osservazioni meteorologiche (originali e
normalizzate), osservazioni satellitari Sentinel-2, Landsat e Sentinel-3 e
riferimenti territoriali dell'area di studio.

### Servizio di sviluppo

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

### Inizializzazione

Compose monta la cartella `database/init/`; PostgreSQL esegue i file in ordine di nome,
ciascuno in una transazione. Insieme costituiscono la definizione canonica del
database:

| File | Contenuto |
| --- | --- |
| `database/init/01-schema.sql` | PostGIS, fuso orario UTC, schemi, tabelle, sequenze, vincoli, indici, commenti |
| `database/init/02-functions.sql` | Funzioni, trigger e viste, comprese le funzioni di importazione da staging |
| `database/init/03-data.sql` | Dati di riferimento fissi con semplici `INSERT INTO`: fornitori, reti, variabili, contesti, piattaforme satellitari |

L'inizializzazione crea solo schema e cataloghi: stazioni, osservazioni e
staging restano vuoti finché non si eseguono gli importer. I file valgono per
un database vuoto e non esiste una cronologia di migrazioni; per aggiornare
una funzione su un volume esistente si riesegue `database/init/02-functions.sql` (le
istruzioni sono `CREATE OR REPLACE`).

### Contenuto attuale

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

### Osservazioni meteorologiche

#### Staging: dati originali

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

#### Modello operativo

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

#### Identità, vincoli e convenzioni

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

#### Timestamp

- `observed_at`: l'istante in cui la stazione ha osservato l'evento; per le
  statistiche su intervalli, la **fine** dell'intervallo (convenzione DB-All.e).
- `registered_at`: quando il sistema sorgente ha registrato l'evento, mai
  l'istante di ingestione in UHAI. Ammette NULL, non ha valore predefinito e si
  copia solo se la sorgente lo fornisce; oggi è NULL ovunque.

Entrambi sono `timestamptz`, presentati in UTC.

#### Catalogo delle variabili e dei contesti

Dati fissi caricati da `database/init/03-data.sql`. Le importazioni cercano le voci per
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

#### Corrispondenza delle sorgenti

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

#### Funzioni di importazione da staging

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

##### SIR (`staging.import_sir`)

Fornitore `MH` / MeteoHub, rete `SIR` / SIR Toscana. Sono supportate le
stazioni di staging `meteohub` / `sir-toscana` e le corrispondenze di
`staging.sir_measurement_mapping()`; una variabile mappata con unità diversa è
`invalid`. Poiché la sorgente non fornisce identificativi, il codice di
stazione è `SIR-` seguito dall'MD5 dell'EWKB del punto EPSG:4326 (ordine dei
byte XDR): è un identificativo interno, non un codice SIR ufficiale. Stazioni
coincidenti con metadati diversi vengono rifiutate per una risoluzione
manuale. Nessun filtro di affidabilità.

##### ITIS (`staging.import_itis`)

`staging.import_itis(p_longitude, p_latitude, p_timezone, p_humidity_unit,
p_is_observation_time DEFAULT false, p_replay DEFAULT false)`. Fornitore
`ITIS` / ITIS G. Galileo Arezzo, rete e stazione `ITIS`. Posizione: centro
della cella Plus Code `8FMHFV7F+W8` (longitudine 11.8733125, latitudine
43.4648125, EPSG:4326; centro di una cella, non posizione rilevata del
sensore), senza quota. `dataora` è l'ora locale `Europe/Rome`: gli orari
inesistenti o ambigui al cambio dell'ora legale vengono rifiutati, senza mai
sostituire un offset fisso.

##### AirQino (`staging.import_airqino2`)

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

##### SkyTel (`staging.import_skytel`)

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

### Osservazioni satellitari

Le osservazioni satellitari si importano direttamente dai file delle consegne
con gli [importer Python](#consegne-satellitari), senza staging.

#### Cataloghi condivisi

- `uhai.satellite_platform`: S2A/S2B/S2C, LANDSAT_8/9, S3A/S3B
  (`database/init/03-data.sql`).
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

#### Tabelle delle osservazioni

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
spaziali e temporali esplicite.

#### Completamento e accettazione

Completamento dell'importazione e accettazione scientifica sono indipendenti.
Le viste `sentinel2_observation_completed`, `landsat_observation_completed` e
`sentinel3_observation_completed` escludono le estrazioni incomplete; le viste
`..._accepted` richiedono anche l'accettazione scientifica, che nessun
importer assegna. Le viste non scelgono tra versioni, non filtrano nubi o
acqua e non costruiscono dataset: la selezione è compito dei modelli.

### Riferimenti territoriali

Il progetto QGIS dell'area di studio (`Arezzo/Arezzo.qgz` e relativi file di
dati) fornisce la maschera del riferimento rurale, il confine comunale, il
poligono urbano e le statistiche altimetriche urbane. I layer sono conservati
nel database senza modificare gli originali, con la loro provenienza completa.

#### Riferimento rurale e area di studio

Nella SUHI (`SUHI(x,t) = LST(x,t) − LST_rurale(t)`, vedere [Metodo](#metodo))
`LST_rurale(t)` è la media pesata per area della LST, nella stessa
acquisizione, sul riferimento rurale. La maschera rurale è spaziale e statica:
seleziona le celle a 10 m che sono **terreno agricolo** (classe 40 di ESA
WorldCover 2021), ad **almeno 500 m dall'edificato** (classe 50) e con quota
del DTM tra **230 e 270 m**, la fascia altimetrica della città.

L'area di studio e il riferimento rurale sono **limitati al Comune di
Arezzo**. Il raster QGIS si estende oltre il confine solo come margine di
preparazione: la parte esterna è conservata per provenienza ma non entra mai
nel riferimento. Il riferimento operativo è la vista `uhai.suhi_rural_reference`.

#### Layer

| Codice | Sorgente |
| --- | --- |
| AREZZO_RURAL_MASK_QGIS | `worldcover_rural_elevation_filtered_arezzo.tif` |
| AREZZO_MUNICIPAL_BOUNDARY_QGIS | `comune_arezzo.shp` e file accessori |
| AREZZO_URBAN_AREA_QGIS | `arezzo_urban_area.gpkg` (poligono urbano, 19,45 km²) |
| AREZZO_URBAN_ELEVATION_QGIS | `arezzo_urban_elevation_stats.gpkg` |

`uhai.territorial_layer` memorizza versione e provenienza (percorsi relativi
originali, hash dei file e del progetto, CRS, attributi; per lo shapefile
l'hash copre tutti i file accessori). `uhai.territorial_feature` memorizza i
poligoni esatti e gli attributi nel CRS nativo **EPSG:3003**, senza
semplificazioni, snapping o riproiezioni. Le versioni si identificano per
codice e SHA-256 della sorgente, mai per ID numerico.

La maschera categoriale è poligonizzata sulla griglia originale
(quattro-connessione, `GDALPolygonize`), mantenendo distinti gli stati 0, 1 e
NoData: geometrie, metadati della griglia e classi permettono di ricostruire
ogni pixel sorgente senza una tabella di 12,5 milioni di righe né l'estensione
raster di PostGIS.

Per associare questi layer ai pixel satellitari (EPSG:32632) o ai centri
Sentinel-3 (EPSG:4326) si usa sempre `ST_Transform` esplicito. Appartenenza del
centro di un pixel e ponderazione per area dell'impronta sono operazioni
diverse, da scegliere esplicitamente.

#### Verifica della maschera

- Griglia: 3.976 colonne × 3.151 righe, celle di 10 m; angolo superiore
  sinistro (1715839.2274681781, 4829659.096305499), EPSG:3003.
- 55.325 celle selezionate (5,5325 km²), 11.290.928 celle valide escluse,
  1.182.123 celle NoData; 303 poligoni, di cui 214 componenti rurali.
- NoData Float32 della sorgente: circa −3.4028234663852886e38, conservato nei
  metadati.
- SHA-256 della maschera:
  `967c74803b97442bd5f5bd8551d511aa677768d03f01a73d0e5c4c211200a27e`.

Le celle selezionate coincidono esattamente con la regola classe 40, distanza
dall'edificato ≥500 m e quota in [230, 270] m, verificata su tutte le celle
rispetto ai tre raster che contribuiscono alla selezione (di cui sono
registrati gli hash). È una verifica di equivalenza a livello di pixel: i
limiti di quota sono dedotti dal raster fornito, non da un registro
dell'elaborazione originale.

Rispetto al confine comunale QGIS, 27.667 celle rurali hanno il centro
all'interno e 27.658 all'esterno. Il confine QGIS proviene dal layer comunale
regionale, quello della consegna satellitare da ISTAT 2026: riguardano lo
stesso comune, ma la loro equivalenza geometrica non è certificata.

Statistiche altimetriche urbane conservate da QGIS: 96.323 celle, media
252,9095338 m, mediana 250,3057098 m, minimo 223,9701385 m, massimo
316,8137817 m.

#### Raster intermedi da non usare

- `dtm_arezzo_aligned_v2.tif` dichiara EPSG:3857 e contiene solo NoData.
- `dtm_arezzo_aligned.tif` ha una colonna in più e valori −99 non dichiarati
  come NoData.
- `dtm_builtup_arezzo_valid.tif` contiene valori sentinella Float32 diversi
  dal NoData −9999 dichiarato.

Il DTM verificato è `dtm_arezzo_aligned_v3.tif` (EPSG:3003, allineato alla
maschera, NoData −9999). I mosaici intermedi del progetto, alcuni di circa
10 GB, non sono copiati nel database.

#### Riferimento rurale operativo

`uhai.suhi_rural_reference` interseca i poligoni rurali di classe 1 con il
confine comunale: 82 poligoni, **2,7664946777 km²**, nessuna porzione esterna
al comune. È una vista ordinaria (nessun raster o tabella di pixel
aggiuntivi) e un ritaglio poligonale esatto, che comprende le porzioni di
cella sul confine.

```sql
SELECT fk_territorial_feature, geom
FROM uhai.suhi_rural_reference;
```

Se venissero importate più versioni della maschera o del confine, la vista non
sceglie implicitamente: va prima definita la regola. Non si usa la parte
esterna della maschera e non si considera rurale l'intero territorio comunale.
Le varianti del riferimento esaminate nella tesi sono
[analisi di sensibilità](#sensibilità-del-riferimento-rurale), non alternative operative.

#### Griglia statica a 100 m

Il layer derivato `AREZZO_STATIC_COVARIATES_100M` (38.479 celle) è la griglia
di analisi di tutti i modelli: celle da 100 m in EPSG:32632 il cui centro cade
nel comune, con le covariate statiche del modello diretto come proprietà e
geometria poligonale in EPSG:3003. Le impronte delle celle di bordo possono
superare il confine. È prodotto una sola volta da
`models.direct.prepare_static`, con gli hash delle sorgenti e del GeoPackage
derivato; la media per area usa il warp di GDAL (`average`) tramite rasterio, e
`--check-only` ricalcola la griglia e la confronta con quella registrata senza
scrivere nel database.

### Disponibilità delle osservazioni termiche sul riferimento rurale

Verifica in sola lettura della disponibilità di LST Landsat e Sentinel-3 sul
riferimento rurale comunale (`uhai.suhi_rural_reference`, 2,7664946777 km²) e
sul poligono urbano QGIS ritagliato sul comune (19,4515713524 km²), nel periodo
ottobre 2025 – ottobre 2026. Descrive quante osservazioni valide esistono; non
calcola temperature rurali, target SUHI o modelli e non modifica il database.

Le regole di qualità e copertura effettivamente usate dai [modelli](#modelli)
(incertezza ≤3 K, ≥80% delle celle comunali valide, 33 scene della coorte)
sono diverse: le soglie riportate qui sono scenari di sensibilità. La verifica
si riesegue con gli [script di audit](#verifiche-in-sola-lettura).

#### Copertura geometrica

Le 96 scene Landsat coprono tra il 99,9068% e il 99,9133% del riferimento
rurale; ciascuna lo interseca con circa 3.829–3.854 celle della griglia di
consegna a 30 m. Le piccole lacune sono dovute al campionamento ai bordi.

#### Landsat: qualità e incertezza

Controlli di qualità di base: LST presente, flag clear pari a 1, nessun
riempimento, nube, cirro, ombra, fascia dilatata delle nubi, neve o acqua.

| Scenario | Almeno un'osservazione rurale | Area rurale ≥80% | Aree rurale e urbana entrambe ≥80% |
| --- | ---: | ---: | ---: |
| Solo controlli di qualità | 66 | 52 | 49 |
| Controlli di qualità e incertezza ≤2 K | 20 | 6 | 3 |
| Controlli di qualità e incertezza ≤3 K | 61 | 42 | 30 |

L'incertezza è quella dichiarata dal prodotto. La soglia dell'80% è uno
scenario di completezza; i CSV della verifica riportano anche gli scenari al
50% e al 90%. Una copertura parziale del riferimento non ne garantisce la
rappresentatività.

##### Copertura mensile (controlli di qualità e incertezza ≤3 K)

| Mese | Scene | Area rurale ≥80% | Aree rurale e urbana entrambe ≥80% |
| --- | ---: | ---: | ---: |
| 2025-10 | 6 | 2 | 0 |
| 2025-11 | 7 | 1 | 0 |
| 2025-12 | 7 | 1 | 0 |
| 2026-01 | 8 | 0 | 0 |
| 2026-02 | 7 | 2 | 1 |
| 2026-03 | 7 | 2 | 1 |
| 2026-04 | 8 | 6 | 6 |
| 2026-05 | 8 | 2 | 2 |
| 2026-06 | 8 | 7 | 5 |
| 2026-07 | 8 | 6 | 5 |
| 2026-08 | 7 | 7 | 7 |
| 2026-09 | 7 | 2 | 2 |
| 2026-10 | 8 | 4 | 1 |

La disponibilità del riferimento rurale e quella di una mappa urbana completa
sono requisiti distinti: il 27 dicembre 2025, per esempio, il riferimento è
coperto al 98,12% ma il poligono urbano per nulla; l'11 gennaio 2026 il
riferimento è coperto solo al 22,32%.

##### Pixel misti

La copertura interseca i rettangoli dei pixel a 30 m con i poligoni di
riferimento, trasformando esplicitamente EPSG:32632/32633 in EPSG:3003; conta
solo l'area di intersezione e usa sempre come denominatore l'intera area del
riferimento. Richiedendo anche che ogni pixel sia rurale per almeno l'80%
(regola usata nel modello diretto), restano 30 scene nello scenario ≤3 K (48
con i soli controlli di qualità); la copertura rurale massima con questa
purezza è circa l'87,74%. I pixel a 30 m sono campioni di consegna: la
risoluzione termica nominale di Landsat è 100 m, quindi la purezza sulla
griglia di consegna non certifica quella dell'impronta termica.

#### Sentinel-3

Sono verificati i 1.305 granuli, confrontando i centri nativi con la maschera
rurale senza ipotizzare impronte di 1 km. Controlli di qualità: LST terrestre
presente, nessun oceano o acqua interna, nessun flag unfilled, cosmetic,
duplicate, twilight, snow, cloud o pointing.

- Di giorno: 297 granuli in 238 date UTC hanno almeno un centro rurale valido
  con incertezza ≤3 K.
- Di notte: 284 granuli in 221 date UTC.

Un pixel di circa 1 km con il centro in una piccola area rurale osserva anche
altre coperture: questi conteggi non dimostrano misure di superfici rurali
omogenee e non sono date di SUHI validate. Più granuli nella stessa data non
sono date indipendenti.

## Importazione dei dati

Il codice in `importers/` carica i dati nel [database](#database):

| File | Cosa importa | Destinazione |
| --- | --- | --- |
| `import_meteohub.py`, `meteo_catalog.py`, `catalogs/` | esportazioni MeteoHub (SIR) in JSON Lines | `staging.sir_*` |
| `import_sentinel2.py` | consegne Sentinel-2 L2A (CSV/gzip e JSON) | `uhai.satellite_*`, `uhai.sentinel2_observation` |
| `thermal_import.py`, `import_landsat.py`, `import_sentinel3.py` | consegne Landsat C2 L2SP e Sentinel-3 SLSTR LST | `uhai.satellite_*`, `uhai.landsat_observation`, `uhai.sentinel3_observation` |
| `import_qgis_reference.py`, `verify_qgis_reference.py` | riferimenti territoriali del progetto QGIS dell'area di studio | `uhai.territorial_*` |

I dati meteorologici delle altre reti (ITIS, AirQino, SkyTel) arrivano come
tabelle grezze in `staging`; il passaggio dallo staging al modello operativo
avviene con le [funzioni SQL di importazione da staging](#funzioni-di-importazione-da-staging).
Le importazioni si eseguono solo su richiesta esplicita: l'inizializzazione
del database non carica dati. Ambiente e connessione sono descritti in
[Avvio e ambienti](#avvio-e-ambienti).

### MeteoHub (SIR)

```bash
.venv/bin/python importers/import_meteohub.py --validate-only /path/to/export.json
.venv/bin/python importers/import_meteohub.py /path/to/export.json
.venv/bin/python importers/import_meteohub.py /path/to/exports/*.json
```

#### Formato e significato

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
  [catalogo WMO](#catalogo-wmo-bufr-table-b); descrittori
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

#### Transazioni e ricevute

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

#### Catalogo WMO BUFR Table B

`importers/catalogs/wmo-bufr-table-b.json` è il catalogo dell'importer, separato dal parsing e
dal codice SQL. Contiene solo i sette descrittori di misura presenti
nell'esportazione MeteoHub attuale. È un'istantanea verificata del **WMO Codes
Registry**, recuperata il 2026-09-28: non è una tabella BUFR completa e non
dichiara la versione della master table BUFR del file sorgente (che il JSONL
non riporta).

| MeteoHub | FXY | Grandezza WMO | Codice dell'unità memorizzata |
| --- | --- | --- | --- |
| B10004 | 010004 | Pressure | Pa |
| B11001 | 011001 | Wind direction | degree true |
| B11002 | 011002 | Wind speed | m/s |
| B12101 | 012101 | Temperature/air temperature | K |
| B13003 | 013003 | Relative humidity | % |
| B13011 | 013011 | Total precipitation/total water equivalent | kg m-2 |
| B13012 | 013012 | Depth of fresh snow | m |

Ogni descrittore ha l'URL `source` esatto del registro e il riferimento
all'unità. Ogni unità ha un URI WMO e un nome; i codici usano la notazione del
registro quando disponibile. `degree true` mantiene l'etichetta e l'URI
dell'unità del descrittore nel registro. Qui la WMO definisce le precipitazioni
in kg m-2 e l'altezza della neve fresca in m: nessuna delle due viene
rietichettata silenziosamente in mm. Temperatura e pressione sono
rispettivamente in K e Pa.

Fonti autorevoli:

- [Registro della Table B](https://codes.wmo.int/bufr4/b)
- [Temperatura](https://codes.wmo.int/bufr4/b/12/101)
- [Pressione](https://codes.wmo.int/bufr4/b/10/004)
- [Direzione del vento](https://codes.wmo.int/bufr4/b/11/001)
- [Velocità del vento](https://codes.wmo.int/bufr4/b/11/002)
- [Umidità relativa](https://codes.wmo.int/bufr4/b/13/003)
- [Precipitazioni](https://codes.wmo.int/bufr4/b/13/011)
- [Neve fresca](https://codes.wmo.int/bufr4/b/13/012)

Il registro offre formati leggibili da macchina, per esempio l'URL di un
descrittore con `?_format=ttl`. Un futuro programma di aggiornamento del
catalogo potrebbe scaricare i descrittori selezionati, validarli e produrre lo
stesso schema JSON, senza riscrivere il parser o la memorizzazione delle
osservazioni. Lo scaricamento automatico non è implementato e l'importazione
non richiede mai l'accesso a internet. La ricevuta registra lo SHA-256 esatto
del catalogo e la data di recupero usati, per la riproducibilità. Conservare la
versione del catalogo insieme alle ricevute di importazione e ai file sorgente
invariati.

Per estendere il catalogo: verificare il descrittore nel registro,
aggiungere o riusare la sua unità, aggiungere la voce FXY/nome/sorgente
corrispondente, aggiornare la data di revisione, esaminare le differenze ed
eseguire i test. `--catalog /path/to/catalog.json` seleziona un'altra
istantanea verificata. Vengono inserite solo le unità delle variabili
effettivamente importate o già presenti. I codici sconosciuti, compresi i
descrittori di misura con valore nullo, generano un errore esplicito. Nessun
ripiego automatico deduce un'unità dai valori numerici.

Scala e valore di riferimento BUFR descrivono la codifica binaria. Il JSON
MeteoHub contiene valori numerici già decodificati: l'importer non applica né
quelle trasformazioni di codifica né conversioni di unità. Per esempio, 305.35
resta 305.35 K.

Il contenuto del registro è attribuito al WMO Codes Registry; le sue pagine
indicano che si applica la
[Open Government Licence](https://www.nationalarchives.gov.uk/doc/open-government-licence/)
salvo diversa indicazione. Questo non stabilisce la licenza del dataset
MeteoHub, che va conservata separatamente.

### Consegne satellitari

```bash
D="/path/to/delivery"   # the delivery folder
.venv/bin/python importers/import_sentinel2.py --input "$D" --provider SIGEO --check-only
.venv/bin/python importers/import_landsat.py --input "$D" --provider SIGEO --check-only
.venv/bin/python importers/import_sentinel3.py --input "$D" --provider SIGEO --check-only
```

Senza `--check-only` gli importer scrivono nel database; con l'opzione
eseguono una validazione offline completa senza connettersi. `--report`
scrive un nuovo file JSON e non ne sovrascrive mai uno esistente.

#### Comportamento comune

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
  ricampionamento o allineamento con le stazioni; l'accettazione scientifica
  resta indipendente ([Completamento e accettazione](#completamento-e-accettazione)).
- **Versioni sostituite.** Le acquisizioni dichiarate come superate
  (`superseded`) generano un errore.

#### Sentinel-2 (`import_sentinel2.py`)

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
- L'origine della [griglia del tile](#cataloghi-condivisi) si ricava dalla
  trasformazione del ritaglio togliendo gli offset sorgenti. Ogni pixel è
  verificato rispetto al ritaglio dichiarato; i duplicati sono rilevati con
  una bitmap per ritagli fino a 200 milioni di celle.
- Stato di validazione: 10 m `pending`; 20 m `flagged`, finché il
  campionamento nearest «right-below» da 10 a 20 m dichiarato non è
  verificato in modo indipendente.

#### Landsat e Sentinel-3 (`thermal_import.py`)

`import_landsat.py` e `import_sentinel3.py` condividono il motore
`thermal_import.py`. Un file può descrivere più acquisizioni; il sidecar è
`<stem>_metadati.json` sia per `x.csv` sia per `x.csv.gz`, e in una cartella
il gzip prevale sul file non compresso. Una consegna il cui JSON dichiara
l'altro prodotto viene saltata.

- **Landsat.** Le scene arrivano in EPSG:32632 o EPSG:32633 (path 191);
  altri CRS sono un errore. Conversione kelvin/Celsius,
  coordinate affini dichiarate e ogni campo QA sono verificati rispetto al
  JSON; i valori non sono calibrati due volte.
- **Sentinel-3.** Le codifiche possono
  dipendere da `processing_baseline` (004/005); `swath_shape` è per granulo.
  Coordinate ripetute, riempimenti cosmetici, pixel duplicati o non riempiti,
  nubi e osservazioni notturne sono conservati; i codici grezzi di confidenza
  (compreso 40, terra non riempita) non sono mai sostituiti con zero. I
  duplicati riga/colonna sono rilevati per granulo.
- Stato di validazione: `pending`.

### Riferimenti territoriali QGIS

`import_qgis_reference.py` memorizza i layer del progetto QGIS dell'area di
studio come poligoni esatti nel CRS nativo, con gli hash delle sorgenti e gli
stati 0/1/NoData separati; `verify_qgis_reference.py` ricostruisce la maschera
rurale e la confronta pixel per pixel con la sorgente (vedere
[Riferimenti territoriali](#riferimenti-territoriali)).

```sh
.venv/bin/python importers/import_qgis_reference.py --project-dir /path/to/Arezzo --check-only
.venv/bin/python importers/import_qgis_reference.py --project-dir /path/to/Arezzo
.venv/bin/python importers/verify_qgis_reference.py --project-dir /path/to/Arezzo
```

`--check-only` valida senza PostgreSQL; `--report` scrive un nuovo file JSON.
L'importazione dei quattro layer è atomica. Una riesecuzione confronta
metadati (esclusa `gdal_version`, dato di provenienza dell'esecuzione) e ogni
geometria e attributo memorizzati, poi salta il caricamento; metadati in
conflitto o elementi modificati causano un errore, mai una sovrascrittura.
`verify_qgis_reference.py` ricostruisce la maschera dai poligoni memorizzati e
la confronta pixel per pixel con la sorgente: 12.528.376 celle, nessuna
differenza. Le dipendenze sono in `importers/requirements.txt` (rasterio e
pyogrio includono la propria libreria GDAL). I controlli SQL di copertura sono
in `database/tests/territorial_reference.sql`.

## Verifiche in sola lettura

La cartella `audits/` contiene analisi riproducibili che **leggono** il database
senza modificarlo. Non importano dati, non costruiscono target e non
addestrano modelli; i rapporti generati vanno in `data/reports/`, esclusa da
Git.

| File | Cosa verifica |
| --- | --- |
| `analyze_temperatures.py` | confrontabilità delle temperature SIR (B12101) in staging |
| `audit_suhi_thermal_coverage.py` | copertura termica Landsat/SLSTR sul riferimento rurale e urbano |
| `verify_suhi_thermal_coverage.py` | controllo indipendente dei rapporti dell'audit precedente |

Usano l'ambiente `.venv` degli importer. `audit_suhi_thermal_coverage.py`
riusa `load_env` di `importers/import_sentinel2.py`; i modelli riusano a loro
volta `WEIGHTS_SQL` di questo audit.

### Audit di confrontabilità delle temperature

`analyze_temperatures.py` legge B12101 in un'unica istantanea in sola lettura
e repeatable read. Produce un rapporto HTML in italiano per la discussione,
più esportazioni JSON e CSV in `data/reports/temperature-audit/` (esclusa da
Git). Non interpola, non modifica il database e non classifica le osservazioni
come validate.

```bash
.venv/bin/python audits/analyze_temperatures.py
# Explicit UTC window and optional raw-export reconciliation:
.venv/bin/python audits/analyze_temperatures.py \
  --start 2026-08-01T00:00:00Z --end 2026-08-08T00:00:00Z \
  --source-jsonl /absolute/path/to/meteohub.json
```

Nessuna credenziale viene scritta nel rapporto. Gli
estremi temporali predefiniti coprono giorni UTC interi, dalla prima all'ultima
osservazione di temperatura. La fine è esclusa. Finestre più lunghe di 366
giorni vanno suddivise esplicitamente.

I risultati separano ogni contesto di misura completo. La cadenza è dedotta
dalla moda delle differenze tra timestamp consecutivi, non da un calendario di
acquisizione dichiarato. La copertura usa quella cadenza modale e la sua fase
sull'intera finestra richiesta, compresi gli intervalli mancanti iniziali e
finali. È una diagnostica, non la completezza ufficiale della rete. Le mode a
pari merito sono segnalate; si usa in modo deterministico la minore. Gli array
dei timestamp restano in memoria per la finestra di temperatura selezionata; le
osservazioni sono lette con un cursore lato server.

I confronti esatti orari e triorari usano i confini delle ore UTC. Le
tolleranze di 15 e 60 minuti sono scenari diagnostici separati e rivolti
all'indietro, non valori scientificamente simultanei. La riconciliazione
opzionale con il file JSONL legge in streaming il file originale e confronta i
conteggi non nulli per ogni timestamp; non afferma un'identità a livello di
stazione o di valore. Vengono registrate le impronte delle osservazioni, dello
script e dei metadati delle stazioni, insieme a Git HEAD e all'hash del file
sorgente quando fornito.

L'interpretazione del livello 103 e del timerange 254 segue la documentazione
DB-All.e collegata. L'unità K segue il catalogo WMO verificato del progetto.
L'elaborazione del sensore da parte del fornitore, i metadati di qualità, la
classificazione urbano/rurale e il riferimento rurale per la temperatura
dell'aria richiedono ancora approfondimenti.

### Disponibilità termica sul riferimento rurale

`audit_suhi_thermal_coverage.py` misura la disponibilità di LST Landsat e
Sentinel-3 sul riferimento rurale e sul poligono urbano; i risultati sono
descritti in [Disponibilità delle osservazioni termiche sul riferimento rurale](#disponibilità-delle-osservazioni-termiche-sul-riferimento-rurale).

```sh
.venv/bin/python audits/audit_suhi_thermal_coverage.py --output data/reports/NEW_AUDIT
python3 audits/verify_suhi_thermal_coverage.py data/reports/NEW_AUDIT
```

La verifica usa un'unica istantanea in sola lettura (repeatable read, UTC,
limite di 180 s per istruzione e 512 MB di file temporanei) e considera solo
le consegne complete, senza modificarne lo stato di accettazione. Versioni
ripetute o ambigue interrompono la verifica. Il verificatore indipendente
controlla hash, calcoli di copertura, monotonicità rispetto all'incertezza e
totali; un controllo spaziale separato, che unisce le impronte dei pixel prima
dell'intersezione, concorda entro 1,2·10⁻¹⁴. Esecuzione di riferimento:
`data/reports/suhi-thermal-coverage-20261108-run02`.

## Modelli

La cartella `models/` contiene tutto il codice di Machine Learning della tesi.
Ogni pipeline legge i dati
normalizzati del [database](#database) e scrive i risultati in una cartella
nuova di `data/reports/`, esclusa da Git: nessuna esecuzione sovrascrive le
precedenti e nessuna scrive nelle tabelle delle osservazioni.

### Organizzazione

| Cartella | Contenuto | Ruolo nella tesi |
| --- | --- | --- |
| [`lst_fusion/`](#modello-principale-stima-della-lst) | Stima della LST a 100 m da Sentinel-3 e covariate: calibrazione intersensore M0 (**ipotesi 1**, baseline) e modelli M1–M4 (**ipotesi 2**), validazione incrociata, test esterno, mappe del Web GIS | Modello principale (capitoli 4, 5, 6 e 8). M1 (Ridge) è il modello operativo |
| [`ab/`](#scomposizione-della-suhi-in-due-componenti-a--b) | Scomposizione della SUHI in componente spaziale A e intensità di scena B, sensibilità al riferimento rurale, ablazioni con ISPRA e DSM, mappe esplorative | Analisi esplorative (paragrafi 7.2–7.4) |
| [`direct/`](#modello-diretto-della-suhi) | Modello diretto della SUHI con ingressi completi (satellitari, meteo urbano, statici); prepara anche la griglia statica a 100 m registrata nel database | Analisi esplorativa (paragrafo 7.1) |
| `shared/` | Connessione al database, log, hash, JSON | Comune a tutte le pipeline |
| `thesis/` | Pacchetti di figure e tabelle in italiano letti dai run verificati con SHA-256 | `pack_hypothesis2.py` (capitoli 5–6), `pack_exploratory.py` (capitolo 7) |
| `tests/` | Test unitari delle regole che, se sbagliate, invaliderebbero i risultati in silenzio | Paragrafo 3.3 |

#### Dipendenze tra le pipeline

```text
direct/prepare_static ──► layer AREZZO_STATIC_COVARIATES_100M (griglia a 100 m, registrata una volta)
                              │
ab/spatial_static ──► ab/spatial_dataset ──► ab/spatial_train ──► ab/intensity_dataset
                              │                                        │
                              ├──► lst_fusion/fusion_phase0           ├──► ab/intensity_train ◄── direct/train
                              ├──► lst_fusion/fusion_dataset ◄────────┘
                              │        └──► lst_fusion/fusion_train ──► lst_fusion/fusion_external_test
                              └──► lst_fusion/fusion_external_dataset ◄── direct/train (date escluse)
```

- La griglia di 38.479 celle è la stessa per tutti i modelli; delle covariate
  statiche del layer registrato le pipeline A + B e ipotesi 2 usano solo la
  geometria delle celle e ricalcolano le proprie covariate dai raster originali.
- Il test esterno dell'ipotesi 2 esclude le date usate dal modello diretto
  (scene «mai usate da alcun modello», paragrafo 4.6); il confronto di A + B
  con il modello diretto è nel paragrafo 7.2.

### Riprodurre tutti i risultati

[`models/run_all.sh`](models/run_all.sh) riesegue l'intera catena nell'ordine delle
dipendenze; ogni passo scrive una cartella `data/reports/<nome>-<tag>`:

```bash
UHAI_PROJECT_DIR="/percorso/del/progetto/QGIS/Arezzo" sh models/run_all.sh 20261212
models/.venv/bin/python -m models.thesis.pack_hypothesis2 --tag 20261212 --output data/reports/tesi-ipotesi2-20261212
models/.venv/bin/python -m models.thesis.pack_exploratory --tag 20261212 --output data/reports/tesi-esplorative-20261212
```

`UHAI_PROJECT_DIR` è la cartella del progetto QGIS originale (raster
WorldCover e DTM, carta ISPRA, fogli del DSM 2021): gli script ne verificano
gli hash prima di usarli. Si può eseguire una sola parte con il secondo
argomento (`direct`, `ab` o `lst`), purché i run da cui dipende esistano già
con lo stesso tag.

Gli script si eseguono come moduli dalla radice del repository, nell'ambiente
`models/.venv`, per esempio
`models/.venv/bin/python -m models.lst_fusion.fusion_train --help`. La
[griglia statica](#griglia-statica-a-100-m) è già registrata e non fa parte
della catena.

I risultati della tesi provengono dai run con tag `20261212`; i pacchetti
`tesi-ipotesi2-20261212` (capitoli 5–6, `models.thesis.pack_hypothesis2`) e
`tesi-esplorative-20261212` (capitolo 7, `models.thesis.pack_exploratory`)
ne raccolgono figure e tabelle in italiano, leggendo solo run verificati con
SHA-256 senza ricalcolare nulla.

### Modello principale: stima della LST

Codice in `models/lst_fusion/`. Modello principale della tesi (capitoli 4, 5, 6 e 8). Nelle date con Landsat
e Sentinel-3 insieme si apprende la relazione tra la LST grossolana di
Sentinel-3 (pixel di circa 1 km), le covariate fini del territorio e la LST
Landsat a 100 m; la relazione si applica poi ai giorni senza Landsat. La SUHI
è un prodotto derivato: LST stimata meno il riferimento rurale stimato. Le
ipotesi e i modelli M0–M4 sono descritti in [Metodo](#metodo); **M1 è il
modello operativo**.

Le regole sono fissate nel [protocollo](models/lst_fusion/PROTOCOLLO_IPOTESI_2.md), scritto prima
dell'esecuzione.

#### Script

| Script | Cosa fa | Tesi |
| --- | --- | --- |
| `fusion_phase0.py` | Verifica di fattibilità: granuli Sentinel-3 entro ±60 minuti, copertura delle celle, regola di prosecuzione (≥20 date su 33 sopra l'80%) | 4.2, 5.1 |
| `fusion_dataset.py` | Dataset della coorte: celle della componente A più i tre predittori Sentinel-3 (`s3_lst`, `s3_distance`, `s3_offset_s`) | 2.1, 4.2–4.3 |
| `fusion_train.py` | Validazione incrociata spazio-temporale a 5 fold diagonali di M0–M4 e delle baseline banali, verdetti con bootstrap a blocchi e correzione di Holm, SUHI ricavata, SHAP e importanza per permutazione | 4.4–4.8, 5.2, 5.4, 6 |
| `fusion_mappable_days.py` | Conteggio dei giorni mappabili senza Landsat (solo copertura, nessun modello) | 2.5 |
| `fusion_external_dataset.py` | Scene del test esterno: parzialmente nuvolose, mai usate da alcun modello, oltre 24 ore da ogni data della coorte | 4.6 |
| `fusion_external_test.py` | Test esterno: modelli addestrati una volta sulle 33 date e applicati senza modifiche | 5.3, 6.2 |
| `export_lst_maps.py` | Mappe di LST e SUHI stimate da M1 per il Web GIS (raccolta `lst-sentinel3`) | 8 |

#### Protocollo

[`PROTOCOLLO_IPOTESI_2.md`](models/lst_fusion/PROTOCOLLO_IPOTESI_2.md) fissa domanda di ricerca,
coorte, regole di assegnazione di Sentinel-3, modelli e iperparametri,
validazione, metrica e regole di decisione. È registrato con il suo SHA-256 in
ogni run e non va modificato. Come descritto nel paragrafo 3.2 della tesi, le
sue versioni nella cronologia Git documentano l'ordine delle decisioni:

| Commit | Contenuto |
| --- | --- |
| `19c1538` | Protocollo, prima di qualsiasi esecuzione |
| `14c4b64` | Chiarimenti dopo la sola verifica di fattibilità, prima dell'addestramento |
| `e20e25e` | Paragrafo 13, test esterno, prima di leggere le scene di test |
| `4d90da9` | Allineamento della numerazione delle ipotesi alla tesi |

I percorsi `suhi/...` citati nel protocollo indicano la cartella che oggi si
chiama `models/`.

#### Risultati del modello principale

Coorte: 33 date, 1.176.628 coppie cella-data (31 predittori); fase 0
superata (33 date su 33 con Sentinel-3 su almeno l'80% delle celle).
Validazione incrociata su 237.144 righe di test; test esterno su 16 scene e
200.800 celle mai usate da alcun modello. MAE per data in °C.

| Modello | Validazione incrociata | Test esterno | SUHI ricavata (validazione) |
| --- | ---: | ---: | ---: |
| M0 Calibrazione (ipotesi 1) | 3,32 | 3,84 | 3,17 |
| **M1 Ridge** | **2,78** | **2,45** | 2,71 |
| M2 Random Forest | 4,47 | 4,31 | 1,97 |
| M3 XGBoost | 5,38 | 4,93 | 2,19 |
| M4 XGBoost sui residui | 4,58 | 3,75 | 2,53 |
| LST Sentinel-3 grezza | 5,07 | 4,50 | 4,37 |
| Media di addestramento | 7,73 | 12,16 | 6,16 |

Verdetti (bootstrap a blocchi di 8 giorni, correzione di Holm), identici
nella validazione incrociata e nel test esterno:

| Confronto | Δ validazione [intervallo] | Δ test esterno [intervallo] | Esito |
| --- | --- | --- | --- |
| M0 → M1 (covariate, Q1) | +0,54 [+0,19; +0,87] | +1,38 [+0,85; +2,18] | conferma |
| M1 → M2 (non linearità, Q2) | −1,69 [−2,82; −0,69] | −1,86 [−3,40; −0,32] | smentita |
| M1 → M3 (non linearità, Q2) | −2,60 [−4,02; −1,20] | −2,48 [−4,41; −0,57] | smentita |

Δ = MAE del modello di partenza meno quello del più complesso (positivo: il
più complesso è migliore). Diagnosi a posteriori, errori per stagione e vicino
alle nubi, SHAP e importanza per permutazione sono nei capitoli 5–6 della tesi
e nel pacchetto `tesi-ipotesi2-20261212`.

**Mappe (`lst-maps-20261212`).** 205 giorni: le 33 date della coorte (stima
fuori fold) e 172 giorni senza Landsat utilizzabile in cui Sentinel-3 copre
almeno l'80% delle celle comunali entro ±60 minuti dall'ora nominale del
passaggio Landsat (09:53 UTC), stimati con M1 addestrato una volta sulle 33
date. I giorni con Sentinel-3 valido sono 325; quelli mappabili senza Landsat
utilizzabile, senza vincolo orario, 179.

### Modello diretto della SUHI

Analisi esplorativa della tesi (paragrafo 7.1), codice in `models/direct/`:
stima direttamente la SUHI di ogni cella nelle date con Landsat osservato. La
sua analisi degli errori ha motivato la [scomposizione A + B](#scomposizione-della-suhi-in-due-componenti-a--b).
`prepare_static.py` prepara anche la [griglia statica a 100 m](#griglia-statica-a-100-m)
usata da tutti i modelli.

#### Target

La SUHI osservata della cella, `SUHII(x,t) = LST(x,t) − LST_rurale(t)` in °C,
con il [riferimento rurale operativo](#riferimento-rurale-operativo). Le
anomalie con segno, comprese quelle negative, sono conservate.

#### Contratto dei dati

Sono state valutate tutte le 96 acquisizioni Landsat importate. L'etichetta
usa i pixel chiari, non d'acqua e non innevati, con incertezza dichiarata
≤3 K. La media rurale della stessa acquisizione è pesata per la
sovrapposizione esatta dell'impronta con la maschera rurale comunale; ogni
pixel consegnato a 30 m che contribuisce deve essere rurale per almeno l'80% e
i pixel validi devono coprire almeno l'80% del riferimento. Le etichette sono
mediate per area su una griglia fissa a 100 m in EPSG:32632 con supporto
valido ≥80%; le griglie sorgente EPSG:32632/32633 sono trasformate in modo
esplicito. I 100 m seguono la risoluzione nominale della banda termica di
Landsat (30 m è il passo di consegna). Né i 100 m né le soglie di qualità sono
ottimi dimostrati: sono scelte provvisorie dello studio, fissate prima di
calcolare i punteggi. Nessun flag di accettazione scientifica delle sorgenti è
stato modificato.

Predittori obbligatori del contratto `core`:

- Sentinel-2 B03/B04/B08/B11/B12, NDVI/NDMI e frazione vegetata: l'ultima
  acquisizione completa entro 72 ore prima di Landsat, SCL 4/5 e supporto
  ≥80%. Gli indici sono calcolati dalle medie delle riflettanze sulla griglia
  comune, non mediando gli indici.
- Una LST Sentinel-3 SLSTR diurna valida da 60 secondi a un'ora prima della
  scena, entro 1.500 m dalla cella: il centro nativo rappresenta un'impronta
  mista ed è un predittore ausiliario, mai una verità rurale.
- Temperatura e umidità appaiate della stessa stazione, istante e contesto,
  da AirQino, ITIS o SkyTel: la coppia precedente più recente per stazione
  entro 30 minuti, poi la stazione disponibile più vicina entro 5 km. Rete,
  età e distanza sono predittori; il contesto a 4 m di AirQino e le altezze
  ignote di ITIS e SkyTel restano distinti.
- Quota statica, distanza dall'edificato, frazioni delle classi WorldCover e
  fase annuale (seno e coseno).

`contract.py` definisce l'elenco ordinato dei predittori e la policy. LST
Landsat, temperatura rurale ed etichetta SUHI non sono mai predittori. Il contratto separato `with_sir` richiede in più temperatura e umidità
SIR a 2 m appaiate entro 30 km e 30 minuti; non è un ripiego automatico al
posto delle reti urbane.

#### Addestramento e valutazione

Blocchi interi di 8 giorni, ancorati al 2025-10-07, sono assegnati in modo
deterministico (seme 20261108, embargo di 24 ore) ad addestramento,
validazione e test. Date e osservazioni sorgente sono disgiunte tra le parti,
e ogni data di addestramento ha lo stesso peso totale. La sola validazione
sceglie tra un Ridge standardizzato e un gradient boosting a istogrammi con 15
o 31 foglie; gli stimatori sono addestrati solo sulle righe di addestramento.
Non c'è una divisione casuale dei pixel né una separazione spaziale. Il test,
ormai ispezionato, non può essere riusato come test intatto per ulteriori
ottimizzazioni.

#### Risultati del modello diretto

Il dataset completo `core` conta **380.536 celle su 30 date** (non 380.536
esempi temporali indipendenti). Tutte e tre le reti urbane contribuiscono
all'addestramento: SkyTel 79.348 righe, AirQino 67.169, ITIS 25.598.

| Contratto | Algoritmo scelto | Date addestr./valid./test | MAE per data (test) | IC 95% bootstrap a blocchi | Baseline |
| --- | --- | --- | ---: | --- | ---: |
| `core` | gradient boosting, 31 foglie | 16 / 7 / 7 | 2,022 °C | 1,20–3,46 °C | mediana di addestramento 4,467 °C; anomalia zero 4,106 °C |
| `with_sir` | Ridge | 12 / 5 / 6 | 1,556 °C | 1,46–1,70 °C | anomalia zero 4,143 °C |

Altri valori del test `core`: MAE 2,044 °C, RMSE 2,673 °C, R² 0,740; MAE sul
poligono urbano 2,069 °C (13.369 celle), R² urbano 0,565.

- **Il test copre solo aprile, giugno e luglio 2026** (sette date, cinque
  blocchi): nessuna prestazione invernale o autunnale né generalizzazione a
  un anno futuro è dimostrata.
- **SIR non migliora il modello.** Il valore più basso di `with_sir` esclude
  il 4 giugno, la data peggiore di `core`, per cui mancano le osservazioni SIR.
  Sulle stesse 102.449 celle e sei date il MAE per data di `core` è 1,473 °C
  contro 1,556 °C con SIR. `core` resta il contratto principale.
- Il 4 giugno `core` ha MAE 5,319 °C e bias −5,316 °C; per SUHI osservata
  ≥5 °C il MAE è 3,799 °C con bias −3,618 °C: le anomalie positive forti sono
  sottostimate.
- Il 74% dell'errore quadratico del test è uno scarto costante per data: il
  modello sbaglia soprattutto il livello di ciascuna scena (paragrafo 7.1
  della tesi). Questa diagnosi ha orientato i modelli successivi.

Delle 96 acquisizioni valutate, 30 hanno ingressi completi. Prima causa di
esclusione registrata: riferimento rurale insufficiente (35), nessuna SLSTR
precedente valida (22), nessuna SLSTR precedente (2), nessun Sentinel-2 di
qualità (3), nessun meteo urbano appaiato (4).

Run di riferimento: `suhi-training-inputs-20261212` e `suhi-model-20261212`.

#### Verifica e inferenza

`verify.py --retrain` controlla in modo indipendente le medie rurali pesate,
le identità delle etichette SUHI, la provenienza dei valori osservati, le
finestre di copertura e di tempo, la completezza dei predittori, la
separazione di date e sorgenti, la scelta del modello e le metriche, e
ricostruisce i due modelli scelti usando solo le righe di addestramento
dichiarate. L'inferenza (`predict.py`) è stata provata dopo aver rimosso le
colonne di etichetta e di temperatura: una banda Sentinel-2 mancante esclude la
riga; il contratto SIR rifiuta le righe senza SIR invece di imputarle.

Applicare un modello a una tabella di predittori verificata:

```bash
models/.venv/bin/python -m models.direct.predict --model data/reports/suhi-model-20261212/suhi_core.joblib \
  --input data/reports/suhi-training-inputs-20261212/scenes/1489.parquet \
  --provenance data/reports/suhi-training-inputs-20261212/extraction.json --output data/reports/suhi-predictions-NEW.parquet
```

Il manifesto di provenienza deve corrispondere all'hash dell'input e alla
policy del modello. La CLI restituisce `predicted` oppure
`missing_or_invalid_required_inputs` con stima nulla, e non richiede le
etichette osservate.

#### Limiti del modello diretto

- La validazione usa la SUHI derivata da Landsat, non una verità a terra
  indipendente della temperatura superficiale.
- Una sola regione e un solo ciclo annuale; il test a blocchi temporali non
  valida anni futuri o altre città.
- L'incertezza della media rurale contiene effetti correlati e sistematici.

### Scomposizione della SUHI in due componenti (A + B)

Analisi esplorativa della tesi (paragrafi 7.2–7.4). Caratterizza le anomalie
termiche nelle 33 date con Landsat osservato, separando la struttura spaziale
della scena dal suo livello rispetto al riferimento rurale. La cartella `models/ab/`
contiene anche l'analisi di sensibilità al riferimento rurale, le ablazioni con
i dati ISPRA e DSM e le mappe esplorative del Web GIS. Il modello principale
riusa celle, covariate e validazione della componente A.

#### Scomposizione del target

```text
SUHI(x,t) = A(x,t) + B(t)
A(x,t)    = LST(x,t) − mediana_comunale LST(t)        componente spaziale
B(t)      = mediana_comunale LST(t) − LST_rurale(t)   intensità della scena
```

- **A** indica quali parti del comune sono più calde o più fredde della
  mediana comunale e non dipende dal riferimento rurale.
- **B** è un solo valore per acquisizione e contiene tutta la dipendenza dal
  riferimento rurale adottato (`uhai.suhi_rural_reference`).

La scomposizione nasce dalla diagnosi del [modello diretto](#modello-diretto-della-suhi):
il 74% del suo errore quadratico sul test era uno scarto costante per data.

#### Regole della scomposizione

- **Griglia.** La [griglia statica a 100 m](#griglia-statica-a-100-m).
- **Etichetta Landsat.** Media d'area della LST dei pixel chiari (senza
  riempimento, nubi, cirri, ombre, neve o acqua) con incertezza ≤3 K, se
  coprono almeno l'80% della cella; riproiezione esplicita da EPSG:32632/32633.
- **Scene.** Almeno l'80% delle celle comunali con etichetta valida:
  **33 scene su 96**.
- **Riferimento rurale per B.** Media pesata per area dei pixel a 30 m validi
  e rurali per almeno l'80%, che coprano almeno l'80% del riferimento:
  disponibile in 40 scene, e in tutte le 33 della coorte.
- **Sentinel-2.** Composito mediano delle acquisizioni chiare (SCL 4/5) entro
  ±15 giorni dalla scena: B03/B04/B08 dalla consegna a 10 m, B11/B12 dalla
  consegna a 20 m (risoluzione nativa di queste bande). I pixel sono aggregati
  esattamente nelle celle da 100 m. La costruzione del dataset si ferma se
  Sentinel-2 copre meno del 95% delle celle comunali (oggi il 99,97%).
- **Covariate statiche.** Calcolate con rasterio dai raster originali del
  progetto QGIS, con hash verificati.
#### Componente A

##### Predittori (28, solo superficie e terreno)

| Gruppo | Feature |
| --- | --- |
| Terreno | `elevation` (m), `slope` (gradi), `northness`, `eastness` |
| Copertura del suolo | `builtup_distance` (m), frazioni WorldCover 10/20/30/40/50/60/80/90 |
| Geometria solare | `solar_elevation`, `cos_incidence` |
| Spettrali | `ndvi`, `ndbi`, `mndwi`, `brightness` |
| Contesto | medie focali a 300 e 900 m di NDVI, NDBI, edificato e alberi; acqua a 900 m |

- **Terreno.** Gradiente di Horn sul DTM a 10 m (EPSG:3003); le normali sono
  ruotate al nord geografico (convergenza −2,002°) e mediate a 100 m.
  `cos_incidence` usa la posizione del sole (equazioni NOAA); le ombre portate
  non sono modellate.
- **Esclusioni.** NDMI coincide con −NDBI e non è aggiunto. Manca la banda
  B02, quindi l'albedo non è calcolabile: `brightness` è solo un indicatore
  di luminosità ottica.

##### Validazione di A

Validazione incrociata spazio-temporale a 5 fold diagonali, la stessa del
modello principale:

1. blocchi di 8 giorni assegnati ai fold temporali in base a un ordinamento
   SHA-256;
2. blocchi di 3 × 3 km assegnati allo stesso modo ai fold spaziali;
3. il test del fold k contiene le righe con fold temporale e spaziale k;
4. l'addestramento esclude tutto il fold temporale k, le celle entro 500 m
   dai blocchi spaziali di k e le acquisizioni entro 24 ore da una data di
   test.

Iperparametri fissi: Ridge; Random Forest (200 alberi, foglia minima 20);
XGBoost (600 iterazioni, profondità 6). Ogni data ha lo stesso peso totale.

##### Risultati di A

Dataset: 1.187.114 coppie cella-data su 33 date; 239.490 valutate fuori fold.

| Modello | MAE | MAE per data | RMSE | R² | R² mediano per data | MAE celle urbane |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Anomalia zero | 3,743 | 3,703 | 4,530 | −0,004 | −0,016 | — |
| Ridge | 1,363 | 1,369 | 1,755 | 0,849 | 0,876 | 1,566 |
| Random Forest | 1,150 | **1,145** | 1,466 | 0,895 | 0,872 | **1,171** |
| XGBoost | 1,239 | 1,233 | 1,571 | 0,879 | 0,871 | 1,420 |

Valori in °C. L'errore per data del Random Forest va da 0,66 a 1,88 °C; per
classe dominante è 1,08 °C sugli alberi, 1,37 °C sull'agricolo e 1,31 °C
sull'edificato.

##### Interpretazione (SHAP su XGBoost)

| Gruppo | Media \|SHAP\|, tutte le celle (°C) | Celle urbane (°C) |
| --- | ---: | ---: |
| Vegetazione | 2,41 | **3,51** |
| Terreno | 0,93 | 0,97 |
| Geometria solare | 0,66 | 0,92 |
| Edificato | 0,62 | 0,97 |
| Luminosità ottica | 0,23 | 0,31 |
| Acqua | 0,08 | 0,09 |
| Agricolo/suolo nudo | 0,04 | 0,03 |

I predittori principali sono `tree_ctx900`, `elevation`, `ndvi_ctx300` e
`tree_ctx300`: pesa la vegetazione del vicinato più di quella della singola
cella. L'importanza per permutazione dà lo stesso ordine (vegetazione ≫
edificato: +1,82 e +0,38 °C sul Random Forest). Sono associazioni apprese dal
modello, non effetti causali.

#### Componente B

##### Predittori di scena

- **Sentinel-2**, dallo stesso composito: NDVI e NDBI medi del riferimento
  rurale (pesati per frazione rurale della cella), mediane comunali di NDVI e
  NDBI e il loro contrasto.
- **Tempo e sole**: elevazione solare e fase annuale (seno e coseno del giorno
  dell'anno).
- **Meteo urbano**, solo per l'ablazione: temperatura e umidità di ITIS e
  SkyTel, lettura appaiata più recente entro 30 minuti prima
  dell'acquisizione, mediana tra le stazioni (AirQino copre solo l'estate).

Nessuna temperatura Landsat è usata come predittore.

##### Validazione e risultati di B

Leave-one-block-out su blocchi di 8 giorni con embargo di 24 ore; candidati
fissati a priori. Il modello primario è il migliore senza meteo.

| Coorte | Modello | Scene | MAE | RMSE | R² |
| --- | --- | ---: | ---: | ---: | ---: |
| Sentinel-2 | Media di addestramento | 33 | 3,443 | 3,918 | −0,111 |
| Sentinel-2 | Contrasto NDVI (OLS) | 33 | 1,768 | 2,395 | 0,585 |
| Sentinel-2 | **Ridge S2** | 33 | **1,305** | 1,717 | 0,787 |
| Con meteo | Ridge S2 | 30 | 1,299 | 1,732 | 0,799 |
| Con meteo | Ridge S2 + meteo | 30 | 1,341 | 1,716 | 0,803 |

Essendo scelto tra più varianti sulla stessa validazione, il MAE di 1,31 °C
è ottimistico.

- **B è quasi sempre negativo**: da circa 0 °C a marzo–aprile fino a −11 °C
  ad agosto. Il riferimento rurale (campi tra 230 e 270 m) è più caldo della
  mediana comunale quando i campi sono mietuti e secchi.
- **B segue lo stato dei campi**: correlazione 0,85 con l'NDVI del
  riferimento, −0,84 con il suo NDBI, −0,80 con il contrasto NDVI.
- **Il meteo urbano non aggiunge informazione** a parità di scene (1,34
  contro 1,30 °C).
- **Il 4 giugno 2026 è anomalo**: B osservato +1,17 °C, previsto −4,92 °C;
  il riferimento rurale è insolitamente fresco (27,3 °C contro 31–35 °C delle
  date vicine), forse per pioggia o irrigazione, che nessun predittore
  descrive. È anche la data peggiore del modello diretto.

#### Ricomposizione A + B

`SUHI_hat = A_hat + B_hat` su ogni cella fuori fold: A_hat non ha mai visto
la data, B_hat il blocco di 8 giorni.

| Variante (239.490 celle, 33 date) | MAE | MAE per data | MAE urbano |
| --- | ---: | ---: | ---: |
| SUHI = 0 | 6,267 | 6,194 | 2,751 |
| A_hat + media di B | 3,791 | 3,776 | 3,735 |
| **A_hat + B_hat** | **1,622** | **1,602** | **1,688** |
| A_hat + B osservato | 1,150 | 1,145 | 1,171 |
| A osservato + B_hat | 1,319 | 1,305 | 1,359 |

Le righe con una componente osservata mostrano che A e B contribuiscono
all'errore in misura simile.

##### Confronto con il modello diretto

Sulle stesse 20.027 celle e 6 date di test del modello diretto (target
identici):

| Modello | MAE | MAE per data | MAE urbano |
| --- | ---: | ---: | ---: |
| Diretto (contratto `core`) | 1,991 | 2,087 | 3,120 |
| **A + B** | **1,482** | **1,616** | **1,659** |

| Data | Diretto | A + B |
| --- | ---: | ---: |
| 2026-04-09 | 0,90 | 0,72 |
| 2026-04-10 | 1,10 | 0,74 |
| 2026-06-04 | 5,31 | 5,31 |
| 2026-06-20 | 1,48 | 0,85 |
| 2026-07-15 | 2,06 | 0,93 |
| 2026-07-31 | 1,68 | 1,13 |

Cautele:

1. le date di test del modello diretto erano già state esaminate, e quella
   diagnosi ha motivato la scomposizione: non è una prova su dati nuovi;
2. il composito Sentinel-2 di A + B comprende immagini successive alla scena,
   mentre il modello diretto usava solo dati precedenti;
3. il modello diretto era addestrato su 16 date, A + B su 25–27 per fold;
4. le date sono solo 6, e il 4 giugno è un fallimento identico per entrambi.

#### Sensibilità del riferimento rurale

Varianti del riferimento, tutte interne al comune e ricavate dai raster
originali con hash verificati (`reference_sensitivity.py`):

| Variante | Definizione | Area (km²) |
| --- | --- | ---: |
| `cropland` | WorldCover 40 | 49,02 |
| `cropland_500m` | WorldCover 40 e distanza dall'edificato ≥500 m | 2,82 |
| `adopted` | come sopra e quota 230–270 m (riferimento adottato) | 2,77 |
| `nonurban_nonwater` | ogni classe tranne edificato (50) e acqua (80) | 364,11 |
| `nonurban_500m_230_270` | come sopra, a ≥500 m dall'edificato e a quota 230–270 m | 3,63 |

Ogni variante usa la stessa regola di aggregazione del riferimento adottato
(pixel puri all'80%, copertura ≥80%), con media e mediana pesate per area; la
variante adottata ricostruita dai raster differisce dal riferimento ufficiale
al massimo di 0,008 °C. La componente A non cambia; il modello B (Ridge S2) è
riaddestrato per ogni variante con i descrittori Sentinel-2 della sua maschera.

| Variante | Statistica | Copertura massima | Scene | SUHII urbana estate (°C) | SUHII urbana primavera (°C) | Scene con SUHII > 0 | MAE di B (°C) | MAE SUHI ricomposta per data (°C) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| cropland | media/mediana | 0,768 | 0 | — | — | — | — | — |
| cropland_500m | media | 0,863 | 33 | −0,75 | 4,05 | 42% | 1,39 | 1,63 |
| cropland_500m | mediana | 0,863 | 33 | −1,39 | 4,94 | 42% | 1,75 | 1,88 |
| adopted | media | 0,872 | 33 | −0,84 | 4,03 | 42% | 1,41 | 1,64 |
| adopted | mediana | 0,872 | 33 | −1,42 | 4,93 | 42% | 1,76 | 1,88 |
| nonurban_nonwater | media | 0,974 | 32 | +7,11 | 5,34 | 100% | 0,18 | 1,12 |
| nonurban_nonwater | mediana | 0,974 | 32 | +7,86 | 5,57 | 100% | 0,11 | 1,15 |
| nonurban_500m_230_270 | media | 0,908 | 33 | +0,15 | 4,16 | 48% | 1,19 | 1,50 |
| nonurban_500m_230_270 | mediana | 0,908 | 33 | −0,67 | 4,88 | 42% | 1,51 | 1,71 |

La SUHII urbana è la LST media del poligono urbano QGIS meno il riferimento;
estate giugno–agosto, primavera marzo–maggio. Ricomponendo con i descrittori
della maschera di ciascuna variante, il MAE della variante adottata è 1,64 °C
invece di 1,60 °C.

- **In primavera** tutte le varianti concordano: la città è più calda di
  4–5 °C.
- **In estate il segno dipende dal riferimento.** Rispetto ai campi la città
  è in media più fresca (−0,84 °C), perché i campi mietuti e secchi si
  scaldano molto; rispetto all'intero territorio non urbano è più calda di
  7,11 °C. Quel riferimento è però boscato per il 68,7% e comprende rilievi
  fino a circa 1000 m: confronta la città soprattutto con boschi collinari.
- **La variante intermedia**, nella stessa fascia di quota e lontana
  dall'edificato, è agricola per il 76,3% e resta vicina allo zero (+0,15 °C).
- Il filtro di quota sposta la SUHII di circa 0,1 °C, la scelta tra media e
  mediana di circa 0,6 °C: decide il tipo di superficie scelto come
  riferimento.
- `cropland` non raggiunge la copertura dell'80% per la frammentazione dei
  campi (massimo 76,8%).
- Un B più facile da stimare non rende migliore un riferimento: con
  `nonurban_nonwater` il riferimento coincide quasi con il comune e B ≈ 0.

Il riferimento adottato resta quello operativo, perché confronta la città con
superfici agricole della stessa fascia di quota; le altre varianti sono
analisi di sensibilità.

#### Dati urbanistici aggiuntivi

Due ablazioni verificano se dati urbanistici dedicati migliorino la
componente A, sulle stesse 1.187.114 righe, con la stessa validazione, lo
stesso sottocampione e gli stessi iperparametri; intervalli bootstrap a
blocchi di 8 giorni. Differenze in °C, valori negativi = miglioramento.

##### Consumo di suolo ISPRA

Fonte: ISPRA, *Carta nazionale del consumo di suolo* 2025 (`SC_2025_RDN_v8.tif`,
10 m, EPSG:7794, CC BY 4.0 IT, SHA-256
`0c1314d64db572ab4b0da4936b765c973b45adc9ce6cf0746c42ec5c4d07df28`), classi della
legenda ufficiale `Legenda_QGIS_2025_v8.qml`:

| Feature | Codici ISPRA |
| --- | --- |
| `consumed_soil` | 1, 11, 12, 111–118, 121–126 |
| `buildings_share` | 111 (edifici) |
| `paved_share` | 112, 113, 116 (strade, sede ferroviaria, altre aree pavimentate) |

Frazioni dei pixel validi a 10 m di ogni cella, dopo riproiezione esplicita
in EPSG:32632, più il contesto a 300 e 900 m di suolo consumato ed edifici.
Suolo consumato: 8,6% nel comune, 56% nel poligono urbano; edifici: 21% nel
poligono urbano.

| Modello | MAE per data, base | Con ISPRA | Differenza [IC 95%] | Celle urbane [IC 95%] |
| --- | ---: | ---: | ---: | ---: |
| Ridge | 1,369 | 1,373 | +0,004 [−0,003, +0,012] | +0,023 [−0,049, +0,107] |
| Random Forest | 1,145 | 1,147 | +0,002 [−0,001, +0,007] | −0,005 [−0,025, +0,016] |
| XGBoost | 1,227 | 1,228 | +0,001 [−0,007, +0,008] | +0,003 [−0,031, +0,034] |

Nessun miglioramento: tutti gli intervalli contengono lo zero. Il gruppo
ISPRA pesa 0,10 °C in SHAP (0,23 °C nelle celle urbane): l'informazione su
edificato e impermeabilizzazione è già contenuta in NDBI, luminosità e
frazioni WorldCover.

##### Altezze dal DSM 2021

Fonte: Regione Toscana, DSM 2021 da autocorrelazione di immagini (1 m, volo
luglio–agosto 2021, CC BY 4.0; «Fonte dei dati: Regione Toscana – DSM 2021»):
74 fogli, con SHA-256 e URL in `data/dsm2021/download_manifest.json` del
progetto (il foglio 299024 non è disponibile). Il LiDAR regionale non è usato
perché riservato agli enti pubblici. I file ASCII grid non hanno `.prj`: il
CRS dichiarato nei metadati, RDN2008 / UTM 32N (EPSG:6707), è verificato per
ogni foglio contro il quadro di unione.

`heights.py` calcola l'altezza sopra il terreno come DSM − DTM a 10 m
(interpolato bilinearmente), con edifici dalla classe ISPRA 111 e alberi dalla
classe WorldCover 10: altezza media (`surface_height`), volume edificato e
arboreo per m² di cella (`building_volume`, `tree_volume`) e il loro contesto
a 300 e 900 m, solo con almeno l'80% di pixel DSM validi (tutte le celle).
Altezza implicita degli edifici, nelle celle con più del 20% di edifici:
mediana 6,3 m; alberi nelle celle boscose: 7,5 m; campi: circa 0 m.
L'errore sui singoli pixel è dell'ordine di 1–2 m, ridotto dalla media.

| Modello | MAE per data, base | Con altezze | Differenza [IC 95%] | Celle urbane [IC 95%] |
| --- | ---: | ---: | ---: | ---: |
| Ridge | 1,369 | 1,356 | −0,014 [−0,032, +0,005] | −0,008 [−0,044, +0,029] |
| Random Forest | 1,145 | 1,143 | −0,002 [−0,014, +0,009] | −0,003 [−0,021, +0,014] |
| XGBoost | 1,227 | 1,209 | −0,018 [−0,031, −0,004] | −0,019 [−0,044, +0,007] |

Il Random Forest, il modello migliore, non cambia; XGBoost migliora di circa
0,02 °C (1,5%), grazie al volume arboreo di contesto, che sostituisce la
copertura arborea già presente: un effetto distinguibile da zero ma
trascurabile in pratica e non corretto per i confronti multipli. Il volume
edificato pesa al massimo 0,04 °C in SHAP.

Alla scala di 100 m, vegetazione del vicinato, terreno e indici spettrali
contengono già l'informazione utile: il modello di riferimento resta `base`.

#### Mappe esplorative per il Web GIS

`export_maps.py` esporta, per ciascuna delle 33 date, 12 mappe in file JSON
(raccolta `suhi-ab` del Web GIS, servita tramite `UHAI_SUHI_MAPS_DIR`):

- **osservate e derivate**: LST, A osservata, SUHI osservata;
- **modello**: A stimata e SUHI stimata (A stimata + B stimata);
- **spiegazione**: 7 mappe SHAP per gruppo di predittori.

Ogni data è stimata e spiegata da un XGBoost addestrato senza il suo fold
temporale e con embargo di 24 ore (MAE medio di A 1,18 °C): le mappe escludono
la data, non i luoghi. Si usa XGBoost, e non il Random Forest, perché i valori
SHAP esatti si sommano alla stima mostrata. B è la stima leave-one-block-out
del Ridge S2.

#### Limiti della scomposizione

- La stessa validazione stima l'errore e sceglie tra configurazioni fisse
  (3 per A, 3 per B): lieve ottimismo.
- `solar_elevation` è costante entro una data.
- La mappa `maps.png` del run di addestramento è illustrativa (data inclusa
  nell'addestramento del modello finale).
- Mancano dati su precipitazioni e irrigazione.

## API del backend

Codice in `backend/`. API FastAPI (Python 3.11, Pydantic, Psycopg 3 asincrono) che serve al Web GIS:

- le osservazioni meteorologiche operative dello schema `uhai`
  (`meteo_source → meteo_network → meteo_station → meteo_observation`);
- i confini comunali della Toscana (`uhai.comu_geom`);
- le mappe di temperatura superficiale e SUHI esportate dai
  [modelli](#modelli), lette da file.

L'API non legge mai lo staging, non scrive, non converte unità e non esegue
modelli: restituisce dati osservati e mappe già calcolate.

### Configurazione

Elenco completo in `backend/.env.example`:

- connessione: le variabili comuni descritte in [Avvio e ambienti](#avvio-e-ambienti);
- `UHAI_API_CORS_ORIGINS`: origini ammesse, separate da virgole (solo sviluppo);
- `UHAI_API_DEFAULT_PAGE_SIZE`, `UHAI_API_MAX_PAGE_SIZE`: paginazione di
  `/stations` e `/stations/{pkid}/observations`;
- `UHAI_API_MAX_LAYER_FEATURES`: limite del layer di osservazioni;
- `UHAI_API_MAX_AVAILABILITY_BUCKETS`: limite dei bucket di disponibilità
  (predefinito 400);
- `UHAI_LST_MAPS_DIR`, `UHAI_SUHI_MAPS_DIR`: cartelle delle mappe esportate
  (assolute o relative alla radice del repository).

Nessuna impostazione modifica lo schema del database.

### Struttura

```text
backend/
├── app/
│   ├── main.py          # FastAPI app factory, lifespan (pool), CORS, error handlers
│   ├── config.py        # settings from environment variables only
│   ├── db.py            # psycopg_pool.AsyncConnectionPool lifecycle, readiness check
│   ├── dependencies.py  # FastAPI Depends() glue
│   ├── errors.py        # NotFoundError / ValidationError
│   ├── geo.py           # geographic scope: bbox / Around Arezzo radius
│   ├── pagination.py    # limit/offset clamping
│   ├── routers/         # HTTP only: parameters and calls into services
│   ├── schemas/         # Pydantic response models
│   └── services/        # SQL and file access, framework-agnostic
└── tests/
```

Solo `routers/` dipende da FastAPI: `services`, `schemas`, `geo`,
`pagination`, `errors` e `db` sono riusabili come libreria, per esempio da
altri moduli di analisi, senza passare dal livello HTTP.

### Endpoint

| Metodo e percorso | Scopo |
| --- | --- |
| `GET /health` | Processo attivo; non accede al database |
| `GET /ready` | Database raggiungibile e schema compatibile (tabelle e colonne usate); 503 altrimenti |
| `GET /api/v1/meteo/variables` | Catalogo delle variabili operative: `code`, `display_name`, `unit`, `description`, `is_circular` |
| `GET /api/v1/meteo/stations` | Stazioni come GeoJSON `FeatureCollection`, con fornitore e rete; filtri `network`, `source`, `bbox` o `radius_km`; paginato |
| `GET /api/v1/meteo/stations/{pkid}` | Una stazione come `Feature`; 404 se non esiste |
| `GET /api/v1/meteo/stations/{pkid}/observations` | Serie temporale `[start, end)` di una variabile di una stazione, paginata |
| `GET /api/v1/meteo/availability` | Conteggio e primo/ultimo istante di una variabile |
| `GET /api/v1/meteo/availability/buckets` | Distribuzione giornaliera o oraria (stazioni distinte e osservazioni per bucket) |
| `GET /api/v1/meteo/availability/instant` | Stazioni con un'osservazione esattamente in `at` e entro la tolleranza |
| `GET /api/v1/meteo/layers/observations` | Layer GeoJSON: al massimo un'osservazione (la più recente, mai futura) per stazione |
| `GET /api/v1/municipalities` | Confini comunali per il layer dei comuni |
| `GET /api/v1/maps*` | Raccolte di mappe termiche (vedere sotto) |
| `GET /api/v1/suhi/maps*` | Mappe della scomposizione A + B nel loro formato originale |

`/ready` controlla l'esistenza delle tabelle meteorologiche operative e di ogni
colonna interrogata dall'API, leggendo solo i cataloghi di sistema. Un
database inizializzato ma vuoto è pronto e restituisce risultati vuoti.

### API delle osservazioni meteorologiche

#### Stazioni e variabili

Il modello dei dati è quello descritto in [Modello operativo](#modello-operativo).

- Una stazione si identifica con `pkid` (il suo `code` è univoco solo nella
  rete). Ogni stazione riporta `source` e `network` come
  `{pkid, code, display_name}`; i filtri `source` e `network` accettano codici
  e, per selezionare una sola rete, si combinano. `elevation` è `null` se
  sconosciuta.
- Il parametro `variable` di ogni endpoint deve essere un codice di
  `uhai.meteo_variable`; un codice sconosciuto è un 422 che elenca quelli
  validi. Il codice è risolto con un parametro vincolato: nessun nome di
  colonna o `pkid` deriva dal testo della richiesta. Ogni query filtra la
  variabile **prima** di scegliere o contare osservazioni: una stazione con
  umidità ma senza temperatura in un istante non conta mai come stazione con
  temperatura.
- Ogni osservazione riporta il suo contesto come `{code, processing,
  period_seconds, level_type, level_height, description}` (vedere
  [Catalogo delle variabili e dei contesti](#catalogo-delle-variabili-e-dei-contesti)):
  per esempio `PRECIPITATION` `sum`/`900` è la quantità nei 15 minuti fino a
  `observed_at`, non un'intensità.

#### Contratto GeoJSON

Ogni geometria è `{"type": "Point", "coordinates": [lon, lat]}` in
**EPSG:4326**; il client la riproietta esplicitamente in EPSG:3857. Le
collezioni sono `FeatureCollection` RFC 7946 con un membro aggiuntivo:
`pagination` in `/stations`, `meta` in `/layers/observations`.

Proprietà di una stazione:

```json
{"pkid": 278, "code": "ITIS", "display_name": "ITIS G. Galileo Arezzo", "elevation": null,
 "source": {"pkid": 9, "code": "ITIS", "display_name": "ITIS G. Galileo Arezzo"},
 "network": {"pkid": 9, "code": "ITIS", "display_name": "ITIS Arezzo"}}
```

Proprietà di un elemento del layer:

```json
{"station_pkid": 1, "station_code": "SMART141", "station_display_name": "SMART141",
 "station_elevation": null,
 "source": {"pkid": 1, "code": "CNR", "display_name": "CNR"},
 "network": {"pkid": 1, "code": "AQ", "display_name": "AirQino"},
 "observation_pkid": 123, "variable_code": "AIR_TEMP", "variable_display_name": "Air temperature",
 "value": 27.6, "unit": "°C",
 "context": {"code": "INSTANT_4M", "processing": "instant", "period_seconds": null,
             "level_type": "height_above_ground", "level_height": 4.0,
             "description": "Instantaneous value at about 4 m above ground (approximate installation height stated by the network operator)"},
 "observed_at": "2026-08-07T23:00:00Z", "registered_at": null, "age_seconds": 3300.0}
```

`meta` riporta la richiesta effettivamente applicata: variabile, `at`,
`max_age_seconds` e ambito (`network`, `source`, `spatial_mode`, `bbox`,
`circle`).

#### Layer di osservazioni (`/layers/observations`)

Parametri: `variable`, `at`, `max_age_seconds` e i filtri facoltativi
`network`, `source`, `bbox` o `radius_km`. Per ogni stazione seleziona la
sola osservazione più recente della variabile con `observed_at` nell'intervallo
chiuso `[at − max_age_seconds, at]`: mai valori futuri, mai osservazioni più
vecchie fuori finestra al posto di quelle mancanti (la stazione viene
omessa). Una richiesta valida senza risultati restituisce una collezione
vuota. `max_age_seconds` è un numero di secondi, finito, tra 0 e 100 anni;
`age_seconds` di ogni elemento è `at − observed_at`. Il layer non è paginato:
oltre `UHAI_API_MAX_LAYER_FEATURES` elementi risponde 422 chiedendo di
restringere la richiesta, invece di troncare.

Sono **misure osservate dalle stazioni**: non LST, non indicatori di isola di
calore, non stime di modelli; nulla è interpolato o messo su griglia.

#### Serie di una stazione (`/stations/{pkid}/observations`)

Parametri: `variable`, `start`, `end` (intervallo semiaperto `[start, end)`),
`limit`, `offset`. Restituisce stazione, variabile, intervallo normalizzato,
paginazione, definizioni dei contesti usati e `observations` come
`{pkid, observed_at, registered_at, value, context_code}` ordinate per
`observed_at`.

#### Disponibilità

- **`/availability`**: `variable` e i filtri `station`, `network`, `source`,
  `bbox` o `radius_km`; restituisce conteggio e primo/ultimo `observed_at`
  (`null` se il conteggio è 0).
- **`/availability/buckets`**: `variable`, `granularity` (`day` o `hour`),
  `start`/`end` con offset UTC e gli stessi filtri del layer. `end − start`
  deve essere un multiplo esatto del bucket e il numero di bucket non può
  superare `UHAI_API_MAX_AVAILABILITY_BUCKETS`. Ogni bucket `[start, end)`
  riporta `station_count` (stazioni **distinte** con almeno un'osservazione) e
  `observation_count`; i bucket vuoti sono sempre presenti.
- **`/availability/instant`**: gli stessi parametri del layer; restituisce
  `exact_station_count` (stazioni con un'osservazione esattamente in `at`) e
  `window_station_count` (stazioni con un valore in `[at − max_age_seconds, at]`,
  pari al numero di elementi del layer). Un bucket orario con dati non implica
  un'osservazione esattamente al suo inizio: sono domande diverse.

Le risposte riportano variabile e ambito applicati, così un client non
attribuisce i numeri a una selezione diversa da quella richiesta.

#### Ambito geografico

`/stations`, `/availability`, `/availability/buckets`, `/availability/instant`
e `/layers/observations` accettano al massimo un filtro geografico
(`app/geo.py`):

| Parametri | Ambito |
| --- | --- |
| né `bbox` né `radius_km` | intera rete |
| `bbox=minLon,minLat,maxLon,maxLat` | stazioni nel rettangolo (EPSG:4326) |
| `radius_km=N` | «Around Arezzo»: stazioni entro N km dal centro convenzionale di Arezzo |
| entrambi | 422, senza precedenze implicite |

- **Centro**: longitudine 11.88068, latitudine 43.46276, EPSG:4326
  (`AREZZO_CENTER_LON_LAT`), un riferimento fisso concordato.
- **`radius_km`**: chilometri, decimali ammessi, maggiore di 0 e al massimo
  1000.
- **Calcolo**: `ST_DWithin(s.geom::geography, <centre>::geography, radius_km * 1000)`,
  distanza geodetica sull'ellissoide WGS84 in metri, bordo incluso; distanza in
  linea d'aria, non stradale.
- Il cerchio si combina con `network`/`source`, variabile, finestra temporale e
  paginazione come `bbox`. Dettaglio e serie di una stazione lo ignorano.
- **Eco**: `spatial_mode` è `none`, `bbox` o `circle`; per il cerchio
  `"circle": {"center": [11.88068, 43.46276], "radius_km": 30.0, "crs": "EPSG:4326"}`.
  Il frontend disegna il contorno da questa risposta.
- Un `bbox` con `minLon >= maxLon` è rifiutato, non interpretato come
  attraversamento dell'antimeridiano.

#### Unità, timestamp e paginazione

- Ogni `value` è restituito senza conversioni, nell'unità del catalogo;
  `observed_at` e `registered_at` seguono le definizioni in
  [Timestamp](#timestamp) (`registered_at` è `null` se non fornito).
- I parametri temporali (`start`, `end`, `at`) devono avere un offset UTC (un
  timestamp senza fuso è un 422) e vengono normalizzati e restituiti in UTC;
  ogni sessione PostgreSQL usa `SET TIME ZONE 'UTC'`.
- `limit`/`offset` sono limitati dalle impostazioni; superare il massimo è un
  422. Ogni pagina riporta `{limit, offset, returned, has_more}`, con un
  ordinamento deterministico.

#### Esempi

```bash
curl 'http://127.0.0.1:8000/api/v1/meteo/variables'
curl 'http://127.0.0.1:8000/api/v1/meteo/stations?source=MH&network=SIR&limit=5'
curl 'http://127.0.0.1:8000/api/v1/meteo/availability?variable=REL_HUMIDITY&network=SIR'
curl 'http://127.0.0.1:8000/api/v1/meteo/layers/observations?variable=AIR_TEMP&at=2026-08-01T12:00:00Z&max_age_seconds=3600&radius_km=30'
curl 'http://127.0.0.1:8000/api/v1/meteo/availability/buckets?variable=AIR_TEMP&granularity=day&start=2026-08-01T00:00:00Z&end=2026-09-01T00:00:00Z'
curl 'http://127.0.0.1:8000/api/v1/meteo/availability/instant?variable=AIR_TEMP&at=2026-08-01T12:00:00Z&max_age_seconds=3600&radius_km=30'
curl 'http://127.0.0.1:8000/api/v1/meteo/stations/278/observations?variable=AIR_TEMP&start=2026-10-05T00:00:00Z&end=2026-10-06T00:00:00Z'
```

### Confini comunali (`/api/v1/municipalities`)

Restituisce una `FeatureCollection` completa (non paginata) della tabella
regionale `uhai.comu_geom`, raggruppata per `codcom`. La tabella è
un'importazione esterna facoltativa, non creata dall'inizializzazione: se manca,
solo questo endpoint risponde 503.

Gli ID degli elementi sono i codici comunali (con gli zeri iniziali); le
proprietà sono `codcom`, `display_name`, `cadastral_code`, `province_code`,
`province`, `health_district`, `health_authority` e `source_part_count`. Le
parti di uno stesso comune vengono raccolte insieme. La geometria di
visualizzazione è semplificata con `ST_SimplifyPreserveTopology` a 20 m in
EPSG:3003 e trasformata in EPSG:4326: non è adatta a misure o analisi, e confini
adiacenti semplificati separatamente possono differire leggermente. I metadati
della risposta dichiarano CRS e tolleranza.

### Mappe termiche (sola lettura, da file)

Le mappe non sono nel database: sono file esportati dai modelli e serviti in
sola lettura, con verifica SHA-256 di ogni file rispetto al manifest
dell'esportazione.

| Raccolta | Ruolo | Esportazione | Variabile |
| --- | --- | --- | --- |
| `lst-sentinel3` | principale | `models/lst_fusion/export_lst_maps.py`: LST e SUHI stimate dal modello M1 (ipotesi 2) | `UHAI_LST_MAPS_DIR` |
| `suhi-ab` | esplorativa | `models/ab/export_maps.py`: mappe A + B delle 33 date Landsat | `UHAI_SUHI_MAPS_DIR` |

| Endpoint | Contenuto |
| --- | --- |
| `GET /api/v1/maps` | Elenco delle raccolte con `role` (`main`/`exploratory`), disponibilità e motivo dell'eventuale indisponibilità |
| `GET /api/v1/maps/{collection}` | Indice: descrizione, layer e loro natura (osservato, derivato, modello, spiegazione), limiti; per ogni giorno `landsat_observed`, stagione, avvisi e valori del giorno |
| `GET /api/v1/maps/{collection}/grid` | Griglia a 100 m in EPSG:32632: bounds, shape, `iy`/`ix` (riga 0 a nord) e `cell_row`/`cell_col` |
| `GET /api/v1/maps/{collection}/{date}/{layer_id}` | Un valore per cella nell'ordine della griglia, in centesimi di °C (`scale` = 0.01); `null` = nessun valore |

`/api/v1/suhi/maps`, `/api/v1/suhi/maps/grid` e
`/api/v1/suhi/maps/{date}/{layer_id}` servono la stessa cartella di `suhi-ab`
nel formato originale dell'esportazione A + B (con i valori di scena: B,
riferimento rurale, mediana comunale).

Errori: raccolta, data o layer sconosciuti → 404; raccolta non configurata,
file mancante o modificato, o cartella che contiene una raccolta diversa →
503. L'elenco riporta comunque tutte le raccolte; il resto dell'API non è
influenzato.

### Limiti dell'API

Nessun endpoint di scrittura, nessuna autenticazione, nessuna conversione di
unità, nessuna lettura dello staging, nessun calcolo di LST o SUHI e nessuna
inferenza dei modelli; nessuna configurazione di produzione (CORS o
deployment).

## Web GIS

Client Web GIS in `frontend/`: React + TypeScript + Vite, con la cartografia
gestita da OpenLayers. Mostra le osservazioni meteorologiche, i confini
comunali e le mappe di temperatura superficiale e SUHI prodotte dai
[modelli](#modelli), leggendo i dati dall'[API del backend](#api-del-backend).
Non esegue inferenza: le mappe termiche sono file esportati in precedenza.

Organizzazione del codice in `src/`:

| Cartella | Contenuto |
| --- | --- |
| `api/` | client tipizzato del backend |
| `components/` | componenti React di layout, mappa e barra laterale |
| `hooks/` | collegamento tra stato di OpenLayers/backend e React |
| `map/` | logica OpenLayers (mappa, stili, AOI, layer meteorologico e termico) |
| `types/` | tipi di dominio condivisi (AOI, contratti del backend) |
| `utils/` | formattazione, tempo UTC e scale dei valori |
| `testSupport/` | supporto ai soli test (contesto di mappa OpenLayers simulato) |

### Organizzazione della barra laterale e schede Explore e Details

- **Explore**: una sezione per layer, in quest'ordine: OpenStreetMap, confini
  comunali, mappe termiche («Surface temperature and SUHI») e osservazioni
  meteorologiche, ciascuna con un comando indipendente di
  visibilità e, quando vi sono impostazioni, un comando per espandere o
  comprimere i controlli. Comprimere i controlli non nasconde mai il layer
  sulla mappa e nascondere il layer non ne comprime mai i controlli.
- **Details**: mostra un solo elemento alla volta, quello selezionato sulla
  mappa: una stazione, un comune, un’area di interesse, una cella delle mappe
  termiche oppure, se un clic intercetta più
  elementi, un selettore compatto per scegliere quale ispezionare. Non viene
  dedotta la scelta dall’ordine in cui si attivano due interazioni cartografiche
  distinte. Quando nulla è selezionato compare un breve invito alla selezione.
  Selezionare un elemento sulla mappa o completare il disegno di un’AOI attiva
  automaticamente questa scheda.
- Entrambe le schede rimangono sempre montate, soltanto nascoste tramite
  l’attributo HTML standard `hidden`, seguendo il modello di schede WAI-ARIA
  con navigazione mediante frecce della tastiera. Cambiare scheda o espandere/
  comprimere i controlli di un layer non ricrea la mappa, non ricarica i dati
  e non perde filtri in preparazione, layer caricato o AOI.
- Le azioni di disegno/annullamento/eliminazione dell’area di interesse e il
  pulsante "My location", che centra la mappa sulla posizione attuale ottenuta
  tramite la Geolocation API del browser, sono in una piccola barra degli
  strumenti sovrapposta alla mappa, in alto a destra, senza interferire con
  i controlli OpenLayers di zoom e attribuzione, anziché nella barra laterale.

### Mappa di base e area di interesse

- Interfaccia incentrata sulla mappa: intestazione, mappa a tutta altezza,
  **barra laterale a destra** con schede Explore/Details, come descritto sopra.
- Layer di sfondo OpenStreetMap rappresentato con OpenLayers, vista iniziale
  sull’Italia centrale, gestito nella sezione "Base map" di Explore.
- Strumento Area Of Interest (AOI), in una piccola barra sovrapposta alla mappa:
  disegnare un poligono, selezionarlo con un clic, eliminarlo e disegnarne uno
  nuovo. È presente una sola AOI alla volta.
- Dettagli dell’AOI nella scheda Details: tipo di geometria, numero di vertici,
  area **geodetica** (m²/km², calcolata con `ol/sphere`, non come area piana
  Web Mercator), bounding box e centro in EPSG:4326.

### Layer dei confini comunali

Explore → Municipal boundaries attiva/disattiva il layer dei confini importati
e offre una ricerca per nome senza distinzione tra maiuscole e minuscole.
Fare clic su un risultato o sulla scorciatoia **Arezzo** per mostrare soltanto
quel comune, adattare la vista e aprirne gli attributi in Details.
**Show all municipalities** ripristina il layer regionale. Questi controlli
non filtrano le osservazioni meteorologiche né modificano l’AOI disegnata.
Un clic su un comune apre Details; in caso di sovrapposizioni tra stazioni,
AOI e comuni viene usato il selettore esplicito esistente. I controlli dei
confini possono essere compressi indipendentemente dalla visibilità.

L’API di lettura raggruppa le parti di `uhai.comu_geom` per `codcom`. I dati
sorgenti rimangono in EPSG:3003; la geometria di visualizzazione è semplificata
di 20 metri nel sistema sorgente e trasformata in EPSG:4326, poi esplicitamente
in EPSG:3857 in OpenLayers. La geometria visualizzata non è destinata a misure
catastali o analisi. Date e
licenze dello shapefile importato non sono registrate da questa funzionalità;
il layer rispecchia il dataset fornito, senza attestare l’attualità dei confini
amministrativi. Dati dei confini mancanti producono un errore del layer con
possibilità di riprovare, senza impedire l’uso delle osservazioni meteorologiche.

### Layer delle osservazioni meteorologiche

- Nella sezione "Meteorological observations" di Explore, espandibile e
  comprimibile indipendentemente dalla visibilità del layer: selezione della
  variabile dal catalogo operativo (temperatura dell’aria come predefinita),
  con disponibilità complessiva della variabile scelta (conteggio delle
  osservazioni e primo/ultimo istante UTC), istante di riferimento UTC
  (inizialmente suggerito dall’osservazione più recente della variabile, senza
  mai sovrascrivere una scelta manuale), tolleranza massima di anzianità
  (valori predefiniti **Exact**, **15 min**, **30 min**, **1 h**, oppure
  **Custom** per un valore libero, con la stessa validazione indipendentemente
  dalla modalità di impostazione; valore predefinito **15 min**) e un’azione
  esplicita **Load/Refresh layer**.
- L’avviso **"Changes not applied"** compare non appena i controlli precedenti
  differiscono da quanto effettivamente caricato sulla mappa e scompare quando
  un caricamento applica le modifiche: un filtro in preparazione non può essere
  confuso con ciò che è visualizzato.
- L’elenco delle variabili (codice, etichetta leggibile, unità) proviene dal
  catalogo operativo del backend (`uhai.meteo_variable`, tramite
  `/api/v1/meteo/variables`); non è codificato direttamente nel frontend.
  Layer, disponibilità, calendario, conteggi per istante e cronologia usano
  tutti la variabile selezionata.
- Ogni osservazione include il proprio **contesto di misura**, elaborazione
  temporale e livello, per esempio "Instantaneous, 2 m above ground" o
  "Accumulated over 15 min ending at the observed time". La legenda elenca
  i contesti delle stazioni caricate e segnala quando differiscono; il dettaglio
  della stazione mostra il proprio. Un accumulo non viene mai presentato come
  valore istantaneo e un’altezza non documentata viene dichiarata tale.
  Cambiare variabile annulla un caricamento del layer ancora in corso e scarta
  risposte tardive relative alla variabile precedente.
- Un `VectorLayer` OpenLayers dedicato riproietta esplicitamente in lettura
  il GeoJSON EPSG:4326 del backend in EPSG:3857 della vista cartografica.
  Il ricaricamento sostituisce gli elementi senza ricreare la mappa o altri
  layer/interazioni.
- Un clic su una stazione ne mostra i dettagli in **Details**: nome e codice
  (univoco nella rete), sorgente e rete (nome leggibile e codice), quota in
  metri, coordinate EPSG:4326, variabile visualizzata con valore, unità e
  contesto di misura, istante dell’osservazione, istante di registrazione nel
  sistema sorgente (quando fornito) e anzianità rispetto all’istante richiesto.
  Tutti gli orari sono UTC ed etichettati come tali; un valore assente, per
  esempio quota o istante di registrazione sconosciuti, appare come
  "Not available", mai come zero o un valore inventato. Chiudere il dettaglio
  e fare nuovamente clic sulla stessa stazione lo riapre immediatamente.
  Il dettaglio si chiude o si aggiorna al nuovo valore della stessa stazione
  quando il layer viene ricaricato e la stazione non è più presente o lo è ancora.
- I valori sono mostrati esattamente come restituiti dal backend, nell’unità
  della variabile (°C, %, hPa, m/s, °, mm), con sola formattazione numerica
  (`frontend/src/utils/unitDisplay.ts`). Il frontend non esegue conversioni
  di unità in alcun punto.
- Una semplice scala cromatica lineare, non una heatmap o un’interpolazione,
  sui valori attualmente caricati, con legenda di variabile, unità e minimo/
  massimo caricati. Le grandezze circolari, come la direzione del vento, non
  ricevono una scala cromatica: una scala lineare collocherebbe 359° e 1°
  agli estremi opposti.
- Stati distinti ed espliciti per backend non disponibile, errori HTTP
  (inclusi parametri non validi), caricamento e risultato vuoto; un ricaricamento
  fallito mantiene visibile il layer precedente e lo segnala, anziché eliminarlo
  o presentare un risultato parziale come completo.
- OpenStreetMap e tutti gli strumenti AOI continuano a funzionare anche con il
  backend arrestato.
- **Ambito geografico**: "Entire network", "Area of interest", selezionabile
  soltanto dopo aver disegnato un’AOI, oppure "Around Arezzo", applicati
  coerentemente sia al layer sia al calendario/riepilogo di disponibilità
  descritto sotto, mai a uno soltanto. L’opzione AOI utilizza sempre la
  **bounding box**, indicata come tale, non un filtro esatto sul poligono
  disegnato. Ridisegnare o eliminare l’AOI mentre è l’ambito attivo viene sempre
  segnalato con "Changes not applied" e impedisce il ricaricamento se non
  esiste più un’AOI da usare come ambito, finché l’utente non ricarica esplicitamente.
- **Around Arezzo**: stazioni entro **Radius (km)** (valore predefinito 30,
  decimali ammessi, maggiore di 0 e massimo 1000) dal centro convenzionale di
  Arezzo, bordo incluso. Il filtro è calcolato dal backend (vedere
  [Ambito geografico](#ambito-geografico)). Un raggio non valido viene
  segnalato accanto al campo e blocca ogni richiesta che lo utilizza.
  Cambiare raggio o modalità imposta soltanto "Changes not applied": punti,
  riepilogo ("Within 30 km of Arezzo") e contorno tratteggiato del cerchio
  continuano a descrivere l’ultimo caricamento riuscito fino a Load/Refresh.
  Il contorno è disegnato dall’ambito restituito dal backend, come cerchio
  geodetico riproiettato esplicitamente in EPSG:3857; è indicativo (il filtro
  del backend è autorevole), non selezionabile né modificabile, non intercetta
  clic e non sposta né ingrandisce mai la mappa. Il passaggio tra le tre
  modalità conserva sia l’AOI disegnata sia il raggio inserito.
- **Data availability**: calendario UTC navigabile per il mese visualizzato,
  con celle giornaliere e, dopo la scelta di un giorno, le sue 24 ore UTC.
  Entrambi sono colorati in base al *numero di stazioni distinte*, mai al solo
  numero di osservazioni, con gli stessi conteggi anche come testo/title/
  aria-label, affinché nulla dipenda soltanto dal colore. Un clic su un’ora
  imposta l’istante di riferimento al suo inizio *senza* caricare il layer.
  Il riepilogo sottostante distingue «esattamente in questo istante» da
  «in qualsiasi momento entro la tolleranza attuale, incluse le corrispondenze
  esatte»: domande diverse che non vengono mai fuse in un conteggio unico.
  Tutto risponde alla selezione in preparazione (variabile, istante,
  tolleranza, ambito), indipendentemente da ciò che è effettivamente caricato
  sulla mappa. Semantica esatta ed endpoint sono in
  [Disponibilità](#disponibilità).
- **Cronologia delle osservazioni** (Details, per la stazione ispezionata):
  intervallo UTC esplicito "From"/"To" e azione Load su
  `/stations/{pkid}/observations`, usando la variabile del layer che ha aperto
  il dettaglio, non i filtri in preparazione di Explore. La paginazione viene
  gestita senza troncamenti impliciti: continua a recuperare pagine fino al
  completamento o al limite di visualizzazione lato client; in quest’ultimo
  caso lo segnala e richiede un intervallo più ristretto, senza mostrare una
  serie parziale come completa. I dati sono rappresentati come punti non
  collegati, senza linee né interpolazioni delle lacune, in un piccolo grafico
  SVG realizzato direttamente, e in una semplice tabella con gli stessi dati,
  incluso l’istante di registrazione nella sorgente quando disponibile.

### Mappe della temperatura superficiale e della SUHI

Nella scheda **Explore** la sezione «Surface temperature and SUHI» mostra
mappe a 100 m organizzate in due **raccolte**, scelte da un selettore:

- **Estimated from Sentinel-3 (main model M1)** — la raccolta principale,
  con le mappe del modello M1 per le date della coorte e per i giorni senza
  Landsat ([Risultati del modello principale](#risultati-del-modello-principale)).
- **Landsat dates: A + B analysis (exploratory)** — le mappe esplorative
  della [scomposizione A + B](#mappe-esplorative-per-il-web-gis) sulle 33 date
  Landsat.

| Mappa (raccolta principale) | Tipo | Contenuto |
|---|---|---|
| Land surface temperature (model M1) | modello | LST stimata da M1 (Ridge su LST Sentinel-3 e covariate) |
| SUHI (model M1) | modello | LST stimata meno il riferimento rurale stimato dallo stesso modello |
| Sentinel-3 LST (model input) | osservato | LST Sentinel-3 del centro valido più vicino, assegnata alla cella |
| Land surface temperature (Landsat) | osservato | solo nelle date Landsat |
| SUHI (observed) | derivato | solo nelle date Landsat, con il riferimento rurale ufficiale |

- **Natura del giorno.** Ogni giorno indica se Landsat lo ha osservato o se
  contiene solo stime; i giorni invernali portano un avviso, perché
  l'addestramento contiene una sola data invernale.
- **Errori attesi.** La descrizione della raccolta riporta l'errore medio per
  data di M1 sulla LST e sulla SUHI ricavata
  ([Risultati del modello principale](#risultati-del-modello-principale)).
  Nelle date Landsat la sezione
  mostra anche l'errore della stima in quella data, ottenuta escludendo la
  data dall'addestramento (non i luoghi).
- **SUHI stimata.** È mostrata solo quando le stime coprono almeno l'80%
  dell'area del riferimento rurale (in 11 giorni non accade).
- **Valori del giorno, lettura puntuale e scale.** Per il giorno scelto la
  sezione riporta i valori principali (riferimento rurale, SUHI media del
  poligono urbano, scarto temporale e copertura di Sentinel-3); il valore
  della cella sotto il puntatore è mostrato nella sezione; ogni layer ha una
  scala comune a tutti i giorni (2°–98° percentile dei valori di tutti i
  giorni, simmetrica per le mappe divergenti), calcolata dallo script di
  export.
- **Scala comune (opzione «Common scale for observed and estimated maps»).**
  Disattivata in partenza: ogni layer usa la propria scala, quindi lo stesso
  colore può valere valori diversi in layer diversi. Attivandola, i layer
  osservati, derivati e stimati della stessa grandezza nella raccolta mostrata
  (LST: `s3_lst`, `lst_model`, `lst_observed`, `lst`; SUHI: `suhi_observed`,
  `suhi_model`, `suhi_predicted`; componente A: `a_observed`, `a_predicted`)
  usano l'unione delle loro scale, simmetrica per le mappe divergenti, e un
  colore corrisponde allo stesso valore in tutti. I gruppi sono elencati
  esplicitamente per identificativo del layer in
  `frontend/src/hooks/useSuhiMaps.ts` (`LAYER_QUANTITY`), mai dedotti da
  unità o palette. Le mappe SHAP condividono sempre una scala tra loro.
- **Dettaglio di una cella.** Un clic su una cella colorata la seleziona come
  gli altri elementi della mappa (con la finestra di scelta se il clic colpisce
  anche una stazione o un comune). Il tab Details mostra raccolta, giorno,
  identificativo della cella, centro in EPSG:32632 e in EPSG:4326, avvisi del
  giorno e il valore della cella in tutti i layer di quel giorno, raggruppati
  in output del modello, osservati, derivati e spiegazione (SHAP), con il layer
  disegnato in quel momento indicato come «on map». La selezione è il punto
  cliccato: cambiando giorno o raccolta in Explore i valori si aggiornano per
  lo stesso punto. I valori sono letti dagli stessi file dei layer (nessun
  nuovo endpoint); nascondere le mappe chiude il dettaglio. La cella
  ispezionata è evidenziata sulla mappa da un contorno, costruito in
  EPSG:32632 e riproiettato esplicitamente in EPSG:3857 (per questo appare
  ruotato di circa 2°); è solo visualizzazione e non è selezionabile.
- **Mappe assenti in un giorno.** Nel selettore «Map» i layer che il giorno
  scelto non ha (per esempio la LST Landsat nei giorni «model only») restano
  elencati ma disattivati, con l'indicazione «(not on this day)». Se un layer
  già selezionato non esiste nel nuovo giorno, non viene disegnato nulla e un
  avviso lo dice esplicitamente, proponendo la stima della stessa grandezza
  (o il layer predefinito della raccolta); il cambio non è mai automatico.
- **Celle vuote.** Mancano dove manca un ingresso valido o un predittore
  completo: non viene riempito nulla.
- **Limite visibile.** Le mappe di M1 conservano in parte la struttura a
  blocchi dei pixel Sentinel-3 da circa 1 km: è una proprietà del modello
  lineare, non un errore di visualizzazione.

**CRS.** La griglia è a 100 m in EPSG:32632 e viene disegnata come immagine
in quella proiezione. OpenLayers la riproietta esplicitamente in EPSG:3857
tramite proj4 (`frontend/src/map/suhiLayer.ts`).

**Origine dei dati.** Le mappe sono servite dal backend
([Mappe termiche](#mappe-termiche-sola-lettura-da-file)). Una raccolta non
configurata compare come non disponibile; il resto della piattaforma continua
a funzionare.

### Esempio di utilizzo

1. Aprire l’applicazione: la mappa OpenStreetMap è centrata sull’Italia centrale
   e la barra laterale si apre su **Explore**. Fare clic su **My location**
   nella barra degli strumenti della mappa per ricentrarla sulla propria
   posizione attuale, se il browser concede l’autorizzazione.
2. Nella barra degli strumenti della mappa, in alto a destra, fare clic su
   **Draw AOI**.
3. Fare clic sulla mappa per aggiungere i vertici del poligono, doppio clic
   per chiuderlo. Un clic su un marcatore meteorologico durante il disegno
   non produce effetti: non interrompe il disegno né cambia l’elemento ispezionato.
4. La nuova AOI viene selezionata automaticamente e la barra laterale passa
   a **Details**, mostrando tipo di geometria, numero di vertici, area geodetica,
   centro e bounding box. Fare clic su **Close** oppure nuovamente sull’AOI
   sulla mappa per riaprirne il dettaglio, anche da Explore, senza perdere
   l’AOI. Usare **Delete AOI** nella barra della mappa per eliminarla, quindi
   disegnarne una nuova se necessario.
5. Tornare in **Explore**, nella sezione "Meteorological observations": scegliere
   una variabile (temperatura dell’aria in °C come predefinita o umidità relativa
   in %) e un **ambito geografico**: "Entire network", "Area of interest"
   (selezionabile soltanto dopo averne disegnata una; usa la bounding box
   dell’AOI, non un filtro esatto sul poligono) oppure "Around Arezzo", con
   raggio in chilometri, predefinito 30.
6. Usare **Data availability** per scegliere un istante opportuno: scorrere il
   calendario (le celle mostrano il numero di stazioni distinte per giorno),
   fare clic su un giorno per visualizzarne le 24 ore UTC e su un’ora per
   impostare l’istante al suo inizio, senza caricare automaticamente il layer.
   Il riepilogo mostra quante stazioni hanno un’osservazione *esattamente* in
   quell’istante rispetto a *qualsiasi momento entro* la tolleranza attuale
   (predefinita o "Custom" per un numero specifico di secondi): due conteggi
   diversi, mantenuti distinti.
7. Fare clic su **Load layer** per caricare effettivamente il layer. Modifiche
   successive, incluso l’ambito o il ridisegno/eliminazione dell’AOI quando
   usata come ambito, mostrano **"Changes not applied"** accanto al pulsante
   fino al successivo caricamento riuscito; legenda e riepilogo continuano
   sempre a descrivere ciò che è realmente sulla mappa.
8. Fare clic su un punto sulla mappa per vedere l’osservazione della stazione
   in **Details**: nome e codice della stazione, sorgente e rete, quota,
   coordinate, valore e unità, istanti di osservazione e registrazione nella
   sorgente (UTC) e anzianità rispetto all’istante richiesto. Se il clic
   intercetta anche l’AOI, un selettore compatto permette di scegliere cosa
   ispezionare. Impostare sotto un intervallo UTC **From**/**To** e fare clic
   su **Load series** per vedere la cronologia della stazione in un piccolo
   grafico a dispersione (punti non collegati; vedere «Layer delle osservazioni meteorologiche») e in una semplice tabella.
9. Modificare la selezione e fare clic su **Refresh layer** per ricaricare;
   in caso di errore, la mappa mantiene il caricamento precedente e il pannello
   lo segnala esplicitamente, consentendo comunque di riprovare.

## Test

Dalla radice del repository; con `UHAI_TEST_DB=1` i test usano anche il
database di sviluppo (che deve essere attivo) e richiedono il permesso
CREATE DATABASE del ruolo di sviluppo.

```bash
.venv/bin/python -m unittest discover -s importers/tests -v                      # importers, SQL import functions
UHAI_TEST_DB=1 .venv/bin/python -m unittest discover -s importers/tests -v
.venv/bin/python -m unittest discover -s audits/tests -v                         # audits (no database)
.venv/bin/python -m unittest discover -s backend/tests -t backend -v             # backend
UHAI_TEST_DB=1 .venv/bin/python -m unittest discover -s backend/tests -t backend -v
models/.venv/bin/python -m unittest discover -s models/tests -t .                # models (no database)
cd frontend && npm run typecheck && npm run lint && npm run test && npm run build # Web GIS
```

Tutti i test usano solo dati sintetici e non leggono né modificano dati reali:

- **Importer.** I test degli importer MeteoHub e satellitari lavorano in
  transazioni annullate (consumano valori delle sequenze ma non lasciano dati);
  quelli delle funzioni SQL di importazione da staging
  (`test_import_{sir,itis,airqino2,skytel}_sql.py`) e della sincronizzazione del
  catalogo WMO creano un database usa e getta da `database/init/*.sql` e lo
  eliminano al termine. Coprono, tra l'altro, idempotenza, conflitti, codici
  non supportati, unità in conflitto e valori K/Pa invariati.
- **Backend.** `test_health.py`, `test_suhi_maps.py` e `test_map_collections.py`
  non usano il database (le mappe usano esportazioni sintetiche). Gli altri
  creano un database usa e getta (`tests/helpers.py`) con una fixture di due
  fornitori, due reti e tre stazioni (due con lo stesso codice in reti diverse,
  una senza quota), temperatura e umidità a istanti comuni e separati, un
  `registered_at`, somme di precipitazione su 15 minuti (compreso uno zero
  valido) e una direzione del vento; coprono catalogo, contesti, zeri validi,
  filtri, filtraggio per variabile, selezione esatta e con tolleranza,
  intervalli semiaperti, paginazione, ambito `bbox` e cerchio «Around Arezzo»,
  codici non validi, limite del layer, `/ready` e normalizzazione UTC.
  `test_station_display_name.py` verifica la ridenominazione di `name` in
  `display_name` sulle fixture SQL di `backend/tests/fixtures/legacy_sql`, che
  riproducono uno schema precedente e non vanno mai applicate al database.
- **Modelli.** Regole che, se sbagliate, invaliderebbero i risultati senza
  errori visibili: assegnazione di Sentinel-3 alle celle, fold, assenza di
  temperature tra i predittori, contratti degli ingressi (paragrafo 3.3 della
  tesi).
- **Riferimenti territoriali.** I controlli SQL di copertura sono in
  `database/tests/territorial_reference.sql`.

## Limiti e roadmap

I risultati derivano da un solo anno di dati e da una sola città, con l'inverno
poco rappresentato; le mappe sono stime retrospettive, non previsioni in tempo
reale, e la SUHI dipende dalla definizione del riferimento rurale. Le
coperture statiche (WorldCover 2021, DTM) precedono il periodo di
osservazione e mancano dati su precipitazioni e irrigazione. La verifica
su un secondo anno di dati e l'applicazione ad altre aree sono i passi naturali
successivi, insieme agli sviluppi applicativi discussi nella tesi.

## Attribuzioni

Landsat: dati USGS di pubblico dominio. Sentinel-2 e Sentinel-3: «Contains
modified Copernicus Sentinel data 2025–2026». ESA WorldCover 2021 v200:
© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data
(2021) processed by ESA WorldCover consortium, CC BY 4.0. DTM e DSM 2021:
Regione Toscana. Carta del consumo di suolo: ISPRA, CC BY 4.0 IT. Confini
amministrativi: ISTAT, CC BY 4.0. Stazioni meteorologiche: reti ITIS, SkyTel,
AirQino e SIR, secondo le condizioni dei fornitori. Mappa di base:
© [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.
