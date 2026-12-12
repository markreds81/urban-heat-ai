# Ricalcolo dei risultati — 12 dicembre 2026

## Perché

Fino all'11 dicembre 2026 il codice dei modelli (allora in `suhi/`) girava
in due ambienti diversi:

- la pipeline diretta con il Python di un'applicazione GIS installata sul
  computer di sviluppo, tramite lo script `suhi/python.sh`, perché usava i
  binding `osgeo` di GDAL;
- le pipeline A + B e dell'ipotesi 2 nell'ambiente dedicato `suhi/.venv`.

Nessuno dei due ambienti eseguiva tutti i test, e il primo era già cambiato
dopo l'8 novembre: non era più possibile riprodurre la pipeline diretta
nell'ambiente registrato. Per risolvere la situazione il codice è stato
riorganizzato in `models/` con un ambiente unico (`models/.venv`, versioni
fissate in `models/requirements.txt`), ogni uso di `osgeo` è stato sostituito
da rasterio, pyogrio e shapely, e **tutti i run della tesi sono stati
rieseguiti** con tag `20261212`.

## Esito

**Nessun valore citato nella tesi cambia, nemmeno all'ultima cifra stampata,
e nessun verdetto cambia.** Le differenze tra i run precedenti e quelli nuovi
sono dell'ordine di 10⁻¹⁵, cioè arrotondamenti in virgola mobile.

| Run precedente | Run del 12/12/2026 | Differenza numerica massima | Altre differenze |
| --- | --- | ---: | --- |
| `suhi-training-inputs-20261108` | `suhi-training-inputs-20261212` | 8·10⁻¹³ | nessuna (stesse 30 scene, 380.536 righe) |
| `suhi-model-20261108` | `suhi-model-20261212` | 2·10⁻¹⁵ | nessuna; `verify --retrain` superata |
| `suhi-a-static-20261110` | `suhi-a-static-20261212` | 0 | nessuna |
| `suhi-a-static-20261110-run02` (ISPRA) | `suhi-a-static-ispra-20261212` | 0 | nessuna |
| `suhi-a-dataset-20261110-run02` | `suhi-a-dataset-20261212` | 0 | istante di lettura del database |
| `suhi-a-model-20261110-run02` | `suhi-a-model-20261212` | 4·10⁻¹⁶ | nessuna |
| `suhi-b-dataset-20261110-run02` | `suhi-b-dataset-20261212` | 0 | istante di lettura del database |
| `suhi-ab-model-20261110-run02` | `suhi-ab-model-20261212` | 9·10⁻¹⁶ | nessuna |
| `suhi-reference-sensitivity-20261110-run02` | `suhi-reference-sensitivity-20261212` | 2·10⁻¹⁶ | nessuna |
| `suhi-a-ablation-ispra-20261110` | `suhi-a-ablation-ispra-20261212` | 2·10⁻¹⁶ | nessuna |
| `suhi-a-ablation-heights-20261111` | `suhi-a-ablation-heights-20261212` | 2·10⁻¹⁷ | nessuna |
| `suhi-maps-20261110` | `suhi-maps-20261212` | — | 34 file di dati identici byte per byte; cambiano solo i metadati dell'indice |
| `lst-fusion-phase0-20261112` | `lst-fusion-phase0-20261212` | 0 | nessuna |
| `lst-fusion-dataset-20261112` | `lst-fusion-dataset-20261212` | 0 | hash del codice e del protocollo |
| `lst-fusion-model-20261112` | `lst-fusion-model-20261212` | 9·10⁻¹⁶ | nessuna (verdetti identici) |
| `lst-fusion-mappable-days-20261112` | `lst-fusion-mappable-days-20261212` | 0 | nessuna |
| `lst-fusion-external-dataset-20261112` | `lst-fusion-external-dataset-20261212` | 0 | hash del codice e del protocollo |
| `lst-fusion-external-test-20261112` | `lst-fusion-external-test-20261212` | 9·10⁻¹⁶ | nessuna (verdetti identici) |
| `lst-maps-20261113` | `lst-maps-20261212` | — | 205 giorni, file di dati identici byte per byte |
| `tesi-risultati-20261111` | `tesi-esplorative-20261212` | 9·10⁻¹⁶ | stesse 9 figure e 7 tabelle |
| `tesi-ipotesi1-20261113` | `tesi-ipotesi2-20261212` | 9·10⁻¹⁶ | stesse 4 figure e 10 tabelle |

Sono stati confrontati uno per uno 247 valori riportati nelle tabelle 2 e
5–15 e nei paragrafi 2.5, 5, 7.1 e 7.2 della tesi: coincidono tutti al
centesimo. I verdetti sono gli stessi: M1 contro M0 **conferma**, M2 e M3
contro M1 **smentita**, sia nella validazione incrociata sia nel test esterno.

## Verifiche sulle sostituzioni di GDAL

- `warp_mean` (media per area con il warp di GDAL), da `osgeo` (GDAL 3.13.3) a
  rasterio (GDAL 3.10.3): risultati identici bit per bit su dati sintetici,
  compreso il cambio di CRS EPSG:32633 → 32632, e sui raster WorldCover e DTM
  dell'area di studio.
- Griglia statica `AREZZO_STATIC_COVARIATES_100M`: `prepare_static
  --check-only` ricostruisce le 38.479 celle con differenza 0 in ogni
  proprietà (vertici dei poligoni entro 3·10⁻⁹ m). Il layer registrato non è
  stato modificato.
- Riferimenti QGIS (`importers/import_qgis_reference.py`): le 306 feature
  ricalcolate con rasterio/pyogrio coincidono byte per byte con quelle
  memorizzate; la riesecuzione le verifica e le salta.
  `verify_qgis_reference.py`: 12.528.376 celle, 0 differenze.

## Cosa cambia

- I run correnti sono quelli con tag `20261212`; il backend serve
  `suhi-maps-20261212` e `lst-maps-20261212`. I run precedenti restano in
  `data/reports/` come storia.
- I file di provenienza registrano la versione attuale del protocollo
  (`2a1d663e…`), che differisce dalle precedenti solo per la numerazione delle
  ipotesi (commit `4d90da9`).
- La bibliografia della tesi cita GDAL 3.10.3 e rasterio 1.4.4: ora è l'unico
  GDAL usato dai modelli. pyogrio (GDAL 3.12.4) serve solo a leggere i vettori
  QGIS e a scrivere il GeoPackage della griglia statica.
