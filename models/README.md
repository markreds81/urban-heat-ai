# Modelli della tesi

Questa cartella contiene tutto il codice di Machine Learning della tesi
«Urban Heat AI: identificazione e previsione delle isole di calore urbane
mediante Machine Learning e dati geospaziali». Ogni pipeline legge i dati
normalizzati del database PostgreSQL/PostGIS (importati con il codice di
[importers/](../importers/README.md)) e scrive i risultati in una cartella
nuova di `data/reports/`, esclusa da Git: nessuna esecuzione sovrascrive le
precedenti e nessuna scrive nelle tabelle delle osservazioni.

## Organizzazione

| Cartella | Contenuto | Ruolo nella tesi |
| --- | --- | --- |
| [lst_fusion/](lst_fusion/README.md) | Stima della LST a 100 m da Sentinel-3 e covariate: calibrazione intersensore M0 (**ipotesi 1**, baseline) e modelli M1–M4 (**ipotesi 2**), validazione incrociata, test esterno, mappe del Web GIS | Modello principale (capitoli 4, 5, 6 e 8). M1 (Ridge) è il modello operativo |
| [ab/](ab/README.md) | Scomposizione della SUHI in componente spaziale A e intensità di scena B, sensibilità al riferimento rurale, ablazioni con ISPRA e DSM, mappe esplorative | Analisi esplorative (paragrafi 7.2–7.4) |
| [direct/](direct/README.md) | Modello diretto della SUHI con ingressi completi (satellitari, meteo urbano, statici); prepara anche la griglia statica a 100 m registrata nel database | Analisi esplorativa (paragrafo 7.1) |
| `shared/` | Connessione al database, log, hash, JSON | Comune a tutte le pipeline |
| `thesis/` | Pacchetti di figure e tabelle in italiano letti dai run verificati con SHA-256 | `pack_hypothesis2.py` (capitoli 5–6), `pack_exploratory.py` (capitolo 7) |
| `tests/` | Test unitari delle regole che, se sbagliate, invaliderebbero i risultati in silenzio | Paragrafo 3.3 |

La numerazione delle ipotesi segue la tesi: ipotesi 1 = calibrazione
Sentinel-3 → Landsat (M0), ipotesi 2 = Machine Learning con covariate fini
(M1–M4).

### Dipendenze tra le pipeline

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

## Ambiente

Un solo ambiente Python 3.11 per tutte le pipeline, con versioni fissate:

```bash
python3.11 -m venv models/.venv
models/.venv/bin/python -m pip install -r models/requirements.txt
```

L'elaborazione geospaziale usa rasterio, pyogrio e shapely, che includono le
proprie librerie GDAL, GEOS e PROJ: non servono un GDAL di sistema né il Python
di un'applicazione GIS. XGBoost richiede un runtime OpenMP (libomp), che su
alcuni sistemi va installato a parte. Connessione al database: variabili
`PG*`/`UHAI_DB_*` o il file `.env` del repository, come per gli importer.

Gli script si eseguono come moduli dalla radice del repository, per esempio
`models/.venv/bin/python -m models.lst_fusion.fusion_train --help`.

## Riprodurre tutti i risultati

[run_all.sh](run_all.sh) riesegue l'intera catena nell'ordine delle
dipendenze; ogni passo scrive una cartella `data/reports/<nome>-<tag>`:

```bash
UHAI_PROJECT_DIR="/percorso/del/progetto/QGIS/Arezzo" sh models/run_all.sh 20261212
models/.venv/bin/python -m models.thesis.pack_hypothesis2 --tag 20261212 --output data/reports/tesi-ipotesi2-20261212
models/.venv/bin/python -m models.thesis.pack_exploratory --tag 20261212 --output data/reports/tesi-esplorative-20261212
models/.venv/bin/python -m unittest discover -s models/tests -t .
```

`UHAI_PROJECT_DIR` è la cartella del progetto QGIS originale (raster
WorldCover e DTM, carta ISPRA, fogli del DSM 2021): gli script ne verificano
gli hash prima di usarli. Si può eseguire una sola parte con il secondo
argomento (`direct`, `ab` o `lst`), purché i run da cui dipende esistano già
con lo stesso tag.

La griglia statica è registrata una sola volta con
`models.direct.prepare_static`; l'opzione `--check-only` la ricalcola e la
confronta con quella registrata senza scrivere nel database.

## Run correnti

I risultati riportati nella tesi provengono dai run con tag `20261212`,
eseguiti tutti nell'ambiente `models/.venv` descritto sopra. I run precedenti
(8–13 novembre 2026) restano in `data/reports/` come storia: la pipeline
diretta di quei giorni era stata eseguita con il Python di un'applicazione GIS
e non è più riproducibile in quell'ambiente. Il confronto tra i valori
precedenti e quelli attuali è in [RICALCOLO_20261212.md](RICALCOLO_20261212.md).

## Regole comuni

- Nessuna imputazione: una riga con un ingresso mancante non entra nel dataset
  e non riceve una stima.
- Ogni esecuzione registra codice, parametri, versioni delle librerie e hash
  degli artefatti, e verifica gli hash dei propri ingressi.
- Il protocollo dell'ipotesi 2 ([lst_fusion/PROTOCOLLO_IPOTESI_2.md](lst_fusion/PROTOCOLLO_IPOTESI_2.md))
  è registrato con il suo SHA-256 ed è stato scritto prima dell'esecuzione:
  non va modificato. I percorsi `suhi/...` che contiene si riferiscono alla
  cartella precedente, oggi `models/`.
- La LST non è la temperatura dell'aria, e la SUHI è un prodotto derivato
  dalla LST con il riferimento rurale adottato (`uhai.suhi_rural_reference`).
