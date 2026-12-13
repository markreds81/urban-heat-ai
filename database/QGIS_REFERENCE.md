# Riferimenti territoriali del progetto QGIS — Arezzo

Il progetto QGIS dell'area di studio (`Arezzo/Arezzo.qgz` e relativi file di
dati) fornisce la maschera del riferimento rurale, il confine comunale, il
poligono urbano e le statistiche altimetriche urbane. I layer sono conservati
nel database senza modificare gli originali, con la loro provenienza completa.

## Riferimento rurale e area di studio

La SUHI è definita come

`SUHII(x,t) = LST(x,t) − LST_rurale(t)`

dove `LST_rurale(t)` è la media pesata per area della LST, nella stessa
acquisizione, sul riferimento rurale. La maschera rurale è spaziale e statica:
seleziona le celle a 10 m che sono **terreno agricolo** (classe 40 di ESA
WorldCover 2021), ad **almeno 500 m dall'edificato** (classe 50) e con quota
del DTM tra **230 e 270 m**, la fascia altimetrica della città.

L'area di studio e il riferimento rurale sono **limitati al Comune di
Arezzo**. Il raster QGIS si estende oltre il confine solo come margine di
preparazione: la parte esterna è conservata per provenienza ma non entra mai
nel riferimento. Il riferimento operativo è la vista `uhai.suhi_rural_reference`.

## Layer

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

## Verifica della maschera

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

## Raster intermedi da non usare

- `dtm_arezzo_aligned_v2.tif` dichiara EPSG:3857 e contiene solo NoData.
- `dtm_arezzo_aligned.tif` ha una colonna in più e valori −99 non dichiarati
  come NoData.
- `dtm_builtup_arezzo_valid.tif` contiene valori sentinella Float32 diversi
  dal NoData −9999 dichiarato.

Il DTM verificato è `dtm_arezzo_aligned_v3.tif` (EPSG:3003, allineato alla
maschera, NoData −9999). I mosaici intermedi del progetto, alcuni di circa
10 GB, non sono copiati nel database. WorldCover si riferisce al 2021, prima
del periodo di studio 2025–2026.

## Importazione e verifica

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

## Riferimento rurale operativo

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
Le varianti del riferimento esaminate nella tesi sono analisi di sensibilità
([models/ab/README.md](../models/ab/README.md)), non alternative operative.

## Griglia statica a 100 m

Il layer derivato `AREZZO_STATIC_COVARIATES_100M` (38.479 celle) è la griglia
di analisi di tutti i modelli: celle da 100 m in EPSG:32632 il cui centro cade
nel comune, con le covariate statiche del modello diretto come proprietà e
geometria poligonale in EPSG:3003. Le impronte delle celle di bordo possono
superare il confine. È prodotto da `models.direct.prepare_static`
([models/direct/README.md](../models/direct/README.md)), con gli hash delle
sorgenti e del GeoPackage derivato.
