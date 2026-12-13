# Backend (API di sola lettura)

API FastAPI (Python 3.11, Pydantic, Psycopg 3 asincrono) che serve al Web GIS:

- le osservazioni meteorologiche operative dello schema `uhai`
  (`meteo_source → meteo_network → meteo_station → meteo_observation`);
- i confini comunali della Toscana (`uhai.comu_geom`);
- le mappe di temperatura superficiale e SUHI esportate dai
  [modelli](../models/README.md), lette da file.

L'API non legge mai lo staging, non scrive, non converte unità e non esegue
modelli: restituisce dati osservati e mappe già calcolate.

## Avvio

Dalla radice del repository, con Docker attivo:

```bash
make setup  # first run, or after changing backend dependencies
make dev    # PostGIS + FastAPI with reload on port 8000
```

`make setup` crea `.venv` (lo stesso ambiente degli importer), installa le
dipendenze di sviluppo e crea `backend/.env` solo se manca. `make dev` avvia
PostGIS, attende che sia pronto, carica `backend/.env` e avvia FastAPI con
ricaricamento automatico. Ctrl+C ferma FastAPI; PostGIS resta attivo
(`docker compose stop db` lo ferma senza perdere dati). Documentazione
interattiva: <http://127.0.0.1:8000/docs>.

In alternativa, il profilo Compose `backend` avvia l'API in un container che
monta `backend/` e parla con il servizio `db`:

```bash
docker compose --profile backend up -d --wait --build
```

## Configurazione

Elenco completo in `backend/.env.example`:

- connessione: `PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD` (anche
  `UHAI_DB_PORT`, `UHAI_DB_PASSWORD`), le stesse degli importer;
- `UHAI_API_CORS_ORIGINS`: origini ammesse, separate da virgole (solo sviluppo);
- `UHAI_API_DEFAULT_PAGE_SIZE`, `UHAI_API_MAX_PAGE_SIZE`: paginazione di
  `/stations` e `/stations/{pkid}/observations`;
- `UHAI_API_MAX_LAYER_FEATURES`: limite del layer di osservazioni;
- `UHAI_API_MAX_AVAILABILITY_BUCKETS`: limite dei bucket di disponibilità
  (predefinito 400);
- `UHAI_LST_MAPS_DIR`, `UHAI_SUHI_MAPS_DIR`: cartelle delle mappe esportate
  (assolute o relative alla radice del repository).

Nessuna impostazione modifica lo schema del database.

## Struttura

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

## Endpoint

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

## Osservazioni meteorologiche

### Modello e identità delle stazioni

- Il `code` di un fornitore è univoco; quello di una rete solo nel suo
  fornitore; quello di una stazione solo nella sua rete. Una stazione si
  identifica con `pkid`.
- Ogni stazione riporta `source` e `network` come `{pkid, code, display_name}`.
  I filtri `source` e `network` accettano codici: per selezionare una sola rete
  si combinano.
- `elevation` è in metri, `null` se sconosciuta; la geometria è un punto in
  EPSG:4326.
- Un'osservazione è una misura: una riga per stazione, variabile e istante,
  con `value` non nullo nell'unità della variabile e un contesto di misura. Un
  valore mancante non ha una riga.

### Variabili e contesti di misura

Il parametro `variable` di ogni endpoint deve essere un codice di
`uhai.meteo_variable` (`AIR_TEMP`, `REL_HUMIDITY`, `ATM_PRESSURE`,
`WIND_SPEED`, `WIND_DIRECTION`, `PRECIPITATION`); un codice sconosciuto è un
422 che elenca quelli validi. Il codice è risolto con un parametro vincolato:
nessun nome di colonna o `pkid` deriva dal testo della richiesta. Ogni query
filtra la variabile **prima** di scegliere o contare osservazioni: una
stazione con umidità ma senza temperatura in un istante non conta mai come
stazione con temperatura.

Ogni osservazione ha un **contesto** `{code, processing, period_seconds,
level_type, level_height, description}`. `processing` è `instant`, `sum`,
`mean`, `min`, `max` o `unknown`; `period_seconds` è l'intervallo che
**termina in `observed_at`** (per esempio `PRECIPITATION` `sum`/`900` è la
quantità nei 15 minuti fino a `observed_at`); `level_height` è l'altezza in
metri quando documentata. Una variabile ha un solo contesto per stazione;
stazioni diverse dello stesso layer possono averne di diversi. `is_circular`
segnala le grandezze angolari (`WIND_DIRECTION`), da non mediare né colorare
con scale lineari.

### Contratto GeoJSON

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

### Layer di osservazioni (`/layers/observations`)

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

### Serie di una stazione (`/stations/{pkid}/observations`)

Parametri: `variable`, `start`, `end` (intervallo semiaperto `[start, end)`),
`limit`, `offset`. Restituisce stazione, variabile, intervallo normalizzato,
paginazione, definizioni dei contesti usati e `observations` come
`{pkid, observed_at, registered_at, value, context_code}` ordinate per
`observed_at`.

### Disponibilità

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

### Ambito geografico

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

### Unità, timestamp e paginazione

- Ogni `value` è nell'unità della sua variabile (°C, %, hPa, m/s, °, mm), già
  normalizzata in importazione: l'API non converte nulla. `elevation` e
  `level_height` sono in metri.
- `observed_at` è l'istante dell'osservazione; `registered_at` l'istante di
  registrazione nel sistema sorgente, `null` se non fornito, mai l'istante di
  ingestione.
- I parametri temporali (`start`, `end`, `at`) devono avere un offset UTC (un
  timestamp senza fuso è un 422) e vengono normalizzati e restituiti in UTC;
  ogni sessione PostgreSQL usa `SET TIME ZONE 'UTC'`.
- `limit`/`offset` sono limitati dalle impostazioni; superare il massimo è un
  422. Ogni pagina riporta `{limit, offset, returned, has_more}`, con un
  ordinamento deterministico.

### Esempi

```bash
curl 'http://127.0.0.1:8000/api/v1/meteo/variables'
curl 'http://127.0.0.1:8000/api/v1/meteo/stations?source=MH&network=SIR&limit=5'
curl 'http://127.0.0.1:8000/api/v1/meteo/availability?variable=REL_HUMIDITY&network=SIR'
curl 'http://127.0.0.1:8000/api/v1/meteo/layers/observations?variable=AIR_TEMP&at=2026-08-01T12:00:00Z&max_age_seconds=3600&radius_km=30'
curl 'http://127.0.0.1:8000/api/v1/meteo/availability/buckets?variable=AIR_TEMP&granularity=day&start=2026-08-01T00:00:00Z&end=2026-09-01T00:00:00Z'
curl 'http://127.0.0.1:8000/api/v1/meteo/availability/instant?variable=AIR_TEMP&at=2026-08-01T12:00:00Z&max_age_seconds=3600&radius_km=30'
curl 'http://127.0.0.1:8000/api/v1/meteo/stations/278/observations?variable=AIR_TEMP&start=2026-10-05T00:00:00Z&end=2026-10-06T00:00:00Z'
```

## Confini comunali (`/api/v1/municipalities`)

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

<a id="map-collections-api"></a>

## Mappe termiche (sola lettura, da file)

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

## Test

Dalla radice del repository (`-t backend` aggiunge `backend/` a `sys.path`):

```bash
.venv/bin/python -m unittest discover -s backend/tests -t backend -v
UHAI_TEST_DB=1 .venv/bin/python -m unittest discover -s backend/tests -t backend -v
```

- `test_health.py`, `test_suhi_maps.py` e `test_map_collections.py` non
  richiedono il database (le mappe usano esportazioni sintetiche).
- Gli altri test richiedono `UHAI_TEST_DB=1`: `tests/helpers.py` crea un
  database usa e getta con un nome univoco, applica `database/init/*.sql`,
  carica una piccola fixture sintetica e lo elimina al termine; serve il
  permesso CREATE DATABASE. Non leggono né verificano dati reali.
- La fixture ha due fornitori, due reti e tre stazioni (due con lo stesso
  codice in reti diverse, una senza quota), con temperatura e umidità a
  istanti comuni e separati, un `registered_at`, somme di precipitazione su
  15 minuti (compreso uno zero valido) e una direzione del vento. I test
  coprono catalogo, contesti, zeri validi, filtri e join, filtraggio per
  variabile, selezione esatta e con tolleranza, intervalli semiaperti,
  paginazione, ambito `bbox` e cerchio «Around Arezzo»
  (`test_meteo_radius.py`), codici non validi, limite del layer, `/ready` e
  normalizzazione UTC.
- `test_station_display_name.py` verifica la ridenominazione di
  `name` in `display_name` sulle fixture SQL di `tests/fixtures/legacy_sql`.

## Limiti

Nessun endpoint di scrittura, nessuna autenticazione, nessuna conversione di
unità, nessuna lettura dello staging, nessun calcolo di LST o SUHI e nessuna
inferenza dei modelli; nessuna configurazione di produzione (CORS o
deployment).
