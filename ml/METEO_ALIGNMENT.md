# Allineamento temporale meteo–Landsat

`ml/align_meteo_overpass.py` prepara un audit riproducibile delle osservazioni
meteorologiche vicine al passaggio Landsat del primo esperimento. Non addestra
modelli, non interpola i valori e non modifica il database o i raster.

## Esecuzione

Dalla radice del repository:

```bash
.venv-ml/bin/python -m pip install -r ml/requirements.txt
.venv-ml/bin/python ml/align_meteo_overpass.py \
  --run data/reports/suhi-20260807-run01 \
  --env-file backend/.env \
  --output data/reports/meteo-landsat-20260807-run01
.venv-ml/bin/python -m unittest discover -s ml/tests -p 'test_align_meteo_overpass.py' -v
```

La configurazione di connessione riutilizza `backend.app.config.Settings`,
che non dipende da FastAPI. Il file `.env` viene caricato solo se richiesto;
le variabili di ambiente già impostate hanno precedenza. Nessuna credenziale
viene scritta negli output. La transazione imposta `REPEATABLE READ`,
`READ ONLY` e fuso UTC; anche il valore predefinito della connessione è di sola
lettura. Non legge né promuove dati da `staging`.

La directory di output deve essere nuova. Il report con `status=completed`
certifica il completamento; un errore di scrittura può lasciare una directory
incompleta da esaminare prima di riprovare.

## Metodo

- Data e ora provengono dal file MTL, il cui hash e prodotto devono corrispondere
  al report ML. Si conserva anche il timestamp originale, senza arrotondamenti
  ai minuti; il calcolo usa la precisione di microsecondi supportata da Python
  e PostgreSQL. L'eventuale frazione inferiore al microsecondo viene troncata.
- Si selezionano le stazioni il cui punto, trasformato nel CRS della griglia,
  è contenuto nel rettangolo del raster di analisi. Non è una selezione basata
  sul solo confine comunale né una verifica della validità della LST nel punto.
- La finestra predefinita comprende i 60 minuti prima e dopo il passaggio,
  estremi inclusi. Cataloghi, stazioni e osservazioni sono letti nello stesso
  snapshot del database e conservati in `input_snapshot.json`.
- Si mantiene una serie distinta per stazione, variabile e contesto. I valori
  sono nelle unità del catalogo operativo, senza ulteriori conversioni.
- `exact`: coincidenza esatta all'istante del passaggio, senza arrotondamenti.
- `backward`: ultima osservazione non successiva al satellite, entro 120, 300
  o 900 secondi. La scelta primaria è **backward entro 300 secondi**.
- `nearest`: osservazione più vicina entro le stesse tolleranze, anche se
  successiva al passaggio. È una diagnosi retrospettiva e `uses_future` la
  segnala; a parità di distanza si preferisce la misura precedente.
- Una riga senza abbinamento conserva valori mancanti, non zeri. Non si
  sostituiscono dati arbitrariamente e non si applicano interpolazioni.
- Le statistiche temporali (`sum`, `mean`, `min`, `max`) conservano inizio e fine
  dell'intervallo ma non sono trattate come istantanee. Anche le serie con
  contesti multipli nella finestra sono escluse dalla selezione primaria.

## File prodotti

| File | Contenuto |
| --- | --- |
| `index.html` | Sintesi leggibile di temperatura e umidità per rete e politica, alla tolleranza primaria |
| `input_snapshot.json` | Estratto dei dati e dei metadati, utilizzabile senza database |
| `matches.csv` | Tutti gli scenari, compresi gli abbinamenti mancanti |
| `primary_backward.csv` | Sole misure istantanee ammesse dalla scelta primaria |
| `coverage.csv` | Copertura osservata per stazione, variabile e contesto nella finestra estratta |
| `summary.csv` | Disponibilità per rete e variabile, per tutte le politiche e tolleranze |
| `report.json` | Provenienza, hash, parametri, conteggi e limiti |

`time_offset` è `observed_at − target_at`, in secondi: positivo significa misura
successiva al satellite. `registered_at` rimane l'istante di registrazione della
sorgente, anche se nullo; non viene usato per l'abbinamento. `maximum_observed_gap`
è in secondi e descrive solo i tempi osservati nella finestra: non è un calendario
nominale né un indicatore di guasto. `instant_eligible` significa che esiste un
abbinamento in un contesto istantaneo, senza conflitto di contesto; la politica
va comunque letta per distinguere misure precedenti e successive.

La sintesi conta stazioni distinte ma non aggrega i valori meteorologici di
livelli differenti. Il denominatore `stations_in_scope` include anche le
stazioni senza quella variabile nella finestra. I campi `fk_meteo_station`,
`fk_meteo_variable`, `fk_meteo_context` e `fk_meteo_observation` conservano gli
identificativi reali del database; non sono inventate chiavi persistenti.

## Riproduzione senza accedere al database

```bash
.venv-ml/bin/python ml/align_meteo_overpass.py \
  --snapshot data/reports/meteo-landsat-20260807-run01/input_snapshot.json \
  --output data/reports/meteo-landsat-20260807-replay01
```

Il replay non richiede connessioni al database e consente di confrontare le
regole di abbinamento sullo stesso estratto. Per ampliare la finestra oltre
quella dello snapshot occorre una nuova estrazione.

Il notebook `notebooks/allineamento_meteo_landsat.ipynb` legge questi output:
mostra disponibilità, differenze tra backward e nearest, scarti temporali e
misure di temperatura e umidità effettivamente selezionate. Non richiede accesso
al database dal kernel Jupyter.

## Limiti scientifici

L'orario è quello del centro della scena Landsat, non quello specifico di ogni
pixel. Le coordinate e i metadati delle stazioni sono quelli attuali del catalogo;
lo schema non conserva una storia completa delle posizioni. Altezza del sensore,
collocazione e qualità non sono uniformemente documentate. Gli abbinamenti non
certificano rappresentatività spaziale, correttezza dei valori o indipendenza
tra misure. Una variabile assente nella finestra non è necessariamente assente
nell'intero archivio. Non si trasferiscono queste misure ai pixel ML in questo
passaggio e non si calcola alcun errore LST–temperatura dell'aria: sono quantità
fisiche diverse.

## Risultato verificato del primo allineamento

Scena del 7 agosto 2026, passaggio 09:58:48.824551 UTC
(11:58:48.824551 Europe/Rome): 26 stazioni nel rettangolo di analisi e 1.230
osservazioni nella finestra ±60 minuti. Nessuna coincidenza esatta con il
passaggio. Il database ha confermato `read_only=on`, `repeatable read` e UTC.

| Rete | Stazioni nell’area | Temperatura backward 5 min | Temperatura nearest ±5 min | Umidità backward 5 min | Umidità nearest ±5 min |
| --- | ---: | ---: | ---: | ---: | ---: |
| AirQino (CNR/AQ) | 11 | 9 | 11 | 9 | 11 |
| ITIS | 1 | 0 | 1 | 0 | 1 |
| SIR (MH/SIR) | 12 | 0 | 11 | 0 | 8 |
| SkyTel | 2 | 2 | 2 | 2 | 2 |

La selezione primaria contiene 22 misure, corrispondenti a temperatura e
umidità di 11 stazioni distinte. Nearest entro ±5 minuti abbina 25 stazioni
per temperatura e 22 per umidità, ma rispettivamente 24 e 21 abbinamenti
usano misure successive al passaggio. Le misure delle 10:00 sono circa
71 secondi dopo il satellite, non esattamente simultanee.

Alpe di Poti non ha osservazioni nella finestra estratta. Pressione, velocità
e direzione del vento e precipitazioni non hanno osservazioni nell’area e
nella finestra: questo non ne dimostra l’assenza nell’intero archivio.

Gli output effettivi sono in `data/reports/meteo-landsat-20260807-run01/`.
Non sono state apportate modifiche ai dati meteorologici, ai raster o ai
modelli. Questi abbinamenti non sono ancora feature del modello ML.
