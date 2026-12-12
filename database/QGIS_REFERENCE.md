# Riferimenti territoriali originali di QGIS — Arezzo

Importati l’8 novembre 2026 dal progetto originale `Arezzo/Arezzo.qgz` del
responsabile del progetto e dai relativi file di dati. Gli originali sono stati
aperti in sola lettura e non sono stati modificati. Questa importazione riguarda
esclusivamente la memorizzazione dei dati geografici: non esegue calcoli della
SUHI, stime della temperatura rurale, creazione di dataset di variabili predittive
o addestramento di modelli.

## Equazione di riferimento e ambito dello studio

Il documento metodologico di WorldCover che accompagna i dati riporta:

`SUHII(x,t) = LST(x,t) - LST_rural(t)`

La maschera rurale importata è spaziale e statica. Contiene valori di selezione,
non una serie di temperature rurali né valori di SUHI. Il calcolo del riferimento
rurale variabile nel tempo richiede comunque temperature satellitari valide e
contemporanee sulla geometria di riferimento, con una regola di aggregazione e
copertura esplicitamente documentata. Non ricavare la temperatura superficiale
dalla temperatura dell’aria e non sostituirla con un modello di stima della LST.

Il responsabile del progetto ha chiarito che **il territorio oggetto di studio e
il riferimento rurale operativo sono sempre limitati al Comune di Arezzo**.
L’estensione maggiore del raster QGIS costituiva soltanto un margine nella fase
di preparazione. La parte esterna non rientra nel riferimento e non richiede
ulteriori richieste di dati satellitari. La maschera originale completa è
conservata esclusivamente per documentarne la provenienza; per le analisi usare
`uhai.suhi_rural_reference`.

## Layer importati

| Codice | Sorgente | ID attuale del layer |
|---|---|---:|
| AREZZO_RURAL_MASK_QGIS | worldcover_rural_elevation_filtered_arezzo.tif | 1 |
| AREZZO_MUNICIPAL_BOUNDARY_QGIS | comune_arezzo.shp e file accessori | 2 |
| AREZZO_URBAN_AREA_QGIS | arezzo_urban_area.gpkg | 3 |
| AREZZO_URBAN_ELEVATION_QGIS | arezzo_urban_elevation_stats.gpkg | 4 |

Gli ID sono locali a questo database. Per le esecuzioni successive identificare
la versione mediante codice e SHA-256 della sorgente; non selezionare
implicitamente una versione diversa in presenza di più hash. Le informazioni di
provenienza del layer comprendono percorsi relativi originali, hash dei file,
hash del progetto, CRS e attributi. Gli hash dello shapefile includono tutti i
file accessori forniti con lo stesso nome di base.

`uhai.territorial_layer` memorizza versione e provenienza;
`uhai.territorial_feature` memorizza i poligoni esatti e gli attributi nel sistema
di riferimento nativo **EPSG:3003**. Le geometrie sorgenti non vengono
semplificate, allineate tramite snapping o riproiettate. Usare esplicitamente
`ST_Transform` nelle associazioni con pixel satellitari in EPSG:32632 o centri
delle scansioni satellitari in EPSG:4326. L’appartenenza del centro di un pixel e
la ponderazione per area di sovrapposizione della sua impronta sono operazioni
diverse: la scelta deve essere esplicita nelle successive elaborazioni scientifiche.

La maschera categoriale viene poligonizzata sulla griglia originale, considerando
connesse soltanto le celle adiacenti per lato e mantenendo distinti gli stati
0/1/NoData. In questo modo si evita una tabella con 12,5 milioni di righe, una per
pixel, e non è necessaria l’estensione raster di PostGIS. Geometrie dei poligoni,
metadati della griglia e classi consentono di riprodurre ogni pixel sorgente.
Questa operazione non trasforma in poligoni i valori continui del DTM e non
importa tutti i raster intermedi.

## Verifica della maschera originale

- Griglia: 3.976 colonne per 3.151 righe, con celle di 10 per 10 metri.
- Angolo superiore sinistro nativo: (1715839.2274681781, 4829659.096305499), EPSG:3003.
- 55.325 celle selezionate, pari a 5,5325 chilometri quadrati.
- 11.290.928 celle valide escluse; 1.182.123 celle NoData.
- 303 poligoni considerando tutti gli stati, di cui 214 componenti rurali.
- NoData Float32 della sorgente: circa -3.4028234663852886e38; conservato nei metadati.
- SHA-256 della maschera sorgente: `967c74803b97442bd5f5bd8551d511aa677768d03f01a73d0e5c4c211200a27e`.

Le celle selezionate corrispondono esattamente alla classe 40 di WorldCover,
con distanza dalle aree edificate di classe 50 >=500 metri e quota valida del
DTM allineato nell’intervallo [230,270] metri. Si tratta di una **verifica di
equivalenza a livello di pixel**, non del recupero della cronologia di
elaborazione: i limiti altimetrici sono stati dedotti dal raster fornito e
verificati su tutte le celle. Non devono essere descritti come una soglia scelta
ex novo o validata scientificamente in modo indipendente. L’importazione verifica
la regola rispetto ai tre raster che contribuiscono alla selezione e ne registra
gli hash.

Confrontando i centri dei pixel sorgenti con il poligono comunale QGIS, 27.667
celle rurali risultano interne e 27.658 esterne. Questi conteggi non rappresentano
le aree esatte ottenute ritagliando i poligoni delle celle attraversate dal confine.
Il confine QGIS proviene dal layer comunale regionale; la consegna satellitare
dichiara invece ISTAT 2026. L’equivalenza geometrica non è stata certificata.
Entrambi i dataset riguardano lo stesso comune: verificare la copertura
satellitare effettiva per ciascuna data, senza estendere il territorio di studio
o considerare le celle sorgenti esterne come copertura obbligatoria mancante.

Attributi altimetrici urbani conservati da QGIS: conteggio 96.323; media
252,9095338, mediana 250,3057098, minimo 223,9701385 e massimo 316,8137817 metri.

## Esame dei layer intermedi

Non utilizzare `dtm_arezzo_aligned_v2.tif`: dichiara EPSG:3857 e tutte le celle
sono NoData. `dtm_arezzo_aligned.tif` presenta una colonna aggiuntiva e valori -99
non dichiarati come NoData. La covariata verificata è
`dtm_arezzo_aligned_v3.tif`, allineata alla maschera finale, in EPSG:3003 e con
NoData -9999 esplicito.

`dtm_builtup_arezzo_valid.tif` contiene ancora valori sentinella estremi Float32,
diversi dal NoData -9999 dichiarato; le statistiche memorizzate nella cache non
devono essere utilizzate senza verifica. Il vettore delle statistiche urbane
importato conserva i valori originali, senza convalidare ogni operazione intermedia.

La cartella QGIS contiene mosaici intermedi di grandi dimensioni, alcuni di circa
10 GB. Non sono stati copiati in PostgreSQL. WorldCover si riferisce al 2021:
la differenza temporale rispetto al periodo di studio 2025–2026 rimane quindi
un elemento da considerare nella metodologia. Il nome del file Landsat di esempio
in QGIS si riferisce al 31 luglio 2026; non costituisce un archivio completo delle
temperature del periodo di studio e non è stato importato come tale.

## Importazione e controlli

Interfaccia a riga di comando:
`importers/import_qgis_reference.py --project-dir /path/to/Arezzo`.
Usare `--check-only` per validare senza PostgreSQL. `--report` accetta il percorso
di un nuovo file JSON. La connessione al database utilizza le impostazioni
PG*/UHAI già previste e il file `.env` del repository.
L’importazione dei quattro layer è atomica. Le importazioni ripetute confrontano
i metadati secondo la semantica numerica JSONB di PostgreSQL e verificano ogni
geometria e attributo memorizzati, quindi saltano il caricamento; nessuna riga
viene sovrascritta. Metadati in conflitto o elementi esistenti modificati causano
un errore.

Le dipendenze sono in `importers/requirements.txt` (psycopg, NumPy, rasterio,
pyogrio, shapely, pyproj): rasterio e pyogrio includono la propria libreria
GDAL, quindi non servono un GDAL di sistema né il Python di un'applicazione
GIS. La poligonizzazione è quella di GDAL (`GDALPolygonize`, quattro-connessa).

```sh
.venv/bin/python importers/import_qgis_reference.py --project-dir /path/to/Arezzo --check-only
.venv/bin/python importers/import_qgis_reference.py --project-dir /path/to/Arezzo
```

L'importazione originale (8 novembre 2026) era stata eseguita con i binding
`osgeo` di GDAL 3.13.3 (`gdal_version` 3130300 nei metadati). Il 12 dicembre
2026 l'importer è stato portato a rasterio/pyogrio (GDAL 3.10.3 e 3.12.4): le
306 feature ricalcolate coincidono byte per byte con quelle memorizzate e la
riesecuzione le verifica e le salta. `gdal_version` è un dato di provenienza
dell'esecuzione ed è escluso dal confronto dei metadati.

Eseguire `importers/verify_qgis_reference.py --project-dir /path/to/Arezzo`
nello stesso ambiente per verificare, in sola lettura e pixel per pixel, la corrispondenza
tra i dati nel database e la sorgente. L’importazione attuale ha superato il
controllo su **12.528.376 celle senza alcuna differenza**. La riesecuzione
verificata non ha creato duplicati. I quattro layer occupano complessivamente
circa **416 kB**, inclusi indici e metadati. I controlli SQL della copertura si
trovano in `database/tests/territorial_reference.sql`.

## Riferimento rurale comunale operativo

`uhai.suhi_rural_reference` interseca i poligoni rurali di classe 1 con il confine
comunale di Arezzo importato. È una vista ordinaria: non crea raster aggiuntivi,
tabelle di pixel o copie delle osservazioni. La sorgente originale con stati
0/1/NoData rimane invariata. Attualmente la vista restituisce 82 elementi
poligonali non vuoti, per una superficie di **2,7664946777 chilometri quadrati**,
senza porzioni di area positiva esterne al comune. Si tratta di un ritaglio
poligonale esatto, che comprende le porzioni di cella sul confine; differisce
dalla selezione delle celle sorgenti intere in base ai loro centri.

```sql
SELECT fk_territorial_feature, geom
FROM uhai.suhi_rural_reference;
```

Le versioni delle sorgenti devono rimanere univoche: se vengono importate più
versioni della maschera o del confine, la vista non effettua alcuna selezione
implicita finché non viene definita la relativa regola. Associare i dati
satellitari mediante trasformazioni esplicite del CRS e regole di qualità.
Non usare la parte esterna della maschera sorgente per calcolare una media rurale.
Non considerare rurale tutto il territorio comunale: attraverso la maschera
originale continuano ad applicarsi i criteri di selezione relativi a colture,
distanza e quota.

I precedenti file GeoJSON preparati per richiedere dati satellitari esterni sono
stati rimossi perché superati. Tale richiesta non è necessaria e non è stata
inviata. Le temperature satellitari già fornite per il comune possono essere
valutate rispetto a questo riferimento comunale. Prima di calcolare la SUHI
occorre comunque definire copertura spaziale valida, corrispondenza temporale,
aggregazione e contratto degli ingressi obbligatori.

## Covariate statiche derivate per il modello

La pipeline di previsione diretta della SUHI registra inoltre il layer
`AREZZO_STATIC_COVARIATES_100M` (38.479 elementi) nelle tabelle territoriali
esistenti. Si tratta di un layer derivato, distinto dai quattro layer QGIS
originali conservati. Le frazioni delle classi WorldCover, le informazioni
altimetriche e la distanza dalle aree edificate vengono aggregate su celle di
100 m in EPSG:32632 e memorizzate come proprietà, con geometria poligonale in
EPSG:3003. Tutti i centri ricadono nel confine comunale; le impronte delle celle
sul bordo possono oltrepassarlo. Sono registrati gli hash delle sorgenti
originali, i metadati di elaborazione e l’hash del nuovo GeoPackage. Non viene
duplicata alcuna tabella di osservazioni satellitari. Consultare il
[modello diretto](../models/direct/README.md).
