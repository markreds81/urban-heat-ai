# Prototipo di machine learning SUHI per una singola scena

Questa pipeline Python offline è indipendente da FastAPI e non si connette al
database. Risiede nella directory dedicata `ml/`; non introduce endpoint HTTP,
servizi in background, migrazioni SQL o promozioni dei dati da staging. Un'eventuale
persistenza relazionale dovrà utilizzare lo schema `uhai`, con `pkid`,
`fk_<table>` e sequenze esplicite associate alle colonne, seguendo
`database/init/01-schema.sql`.

## Stato verificato dei dati di ingresso (25 ottobre 2026)

Il repository reale è `/Users/mark/Developer/Me/urban-heat-ai`.
Il progetto QGIS è `Arezzo/Arezzo.qgz`, nel Vault UHAI fornito. Tutti i percorsi
dei layer sono stati letti direttamente dal documento QGS incorporato nel
progetto. I percorsi seguenti sono relativi al progetto QGIS, non al repository:

| Ruolo | File esistente | Caratteristiche verificate |
| --- | --- | --- |
| Copertura del suolo | `data/worldcover/processed/worldcover_arezzo_3003.tif` | EPSG:3003, 3976 × 3151; la classe 0 non è dichiarata come NoData nei metadati e viene esclusa esplicitamente |
| Distanza | `data/worldcover/processed/distance_to_builtup_arezzo.tif` | EPSG:3003, 3976 × 3151, intervallo 0–2634.0273 metri |
| Quota | `data/dtm/processed/dtm_arezzo_aligned_v3.tif` | EPSG:3003, 3976 × 3151, allineamento esatto con WorldCover, NoData −9999 |
| Maschera rurale | `data/worldcover/processed/worldcover_rural_elevation_filtered_arezzo.tif` | 55.325 celle selezionate, tutte di classe 40, distanza ≥500 m, quota 230.5159–269.9997 m |
| Valori digitali termici disponibili | `data/landsat/raw/LC08_L2SP_191030_20260731_20260811_02_T1_ST_B10.TIF` | Acquisizione del **31 luglio 2026**, EPSG:32633, 7921 × 8031; valore di riempimento 0 |

**Dati inizialmente mancanti, acquisiti durante questa attività:** la scena
richiesta del 7 agosto e i relativi file QA/MTL erano assenti dal Vault fornito.
Sia Earth Search sia Planetary Computer hanno restituito
`LC08_L2SP_192030_20260807_02_T1`. Il prodotto completo selezionato,
`LC08_L2SP_192030_20260807_20260812_02_T1`, è stato scaricato dallo storage
pubblico di Planetary Computer: 104.379.055 byte distribuiti in cinque file.
L'acquisizione è avvenuta il 2026-08-07 alle 09:58:48.824551 UTC; la copertura
nuvolosa della scena è dello 0,09%. Questo valore descrive l'intera scena e
non certifica la qualità dei pixel nell'area di studio. Le risposte dei cataloghi,
gli URL delle sorgenti e le ricevute con hash SHA-256 sono conservati insieme
agli output dell'attività. Il precedente file di prova del 31 luglio non viene
utilizzato. La data di acquisizione del DTM originale e le date delle elaborazioni
locali QGIS restano sconosciute e sono registrate esplicitamente come tali.

Non utilizzare `dtm_arezzo_aligned.tif`, che presenta 3977 colonne e valori −99
non dichiarati come NoData, né la versione v2, in EPSG:3857 e interamente NoData.
Utilizzare v3.

I raster Celsius derivati già presenti non sono adatti all'analisi. In una
finestra corrispondente di 500 × 500 pixel, con offset di colonna/riga 3500/3500,
i 250.000 valori digitali originali validi si convertono in
**28.8611–50.7535 °C**, mentre `landsat_lst_celsius.tif` contiene valori compresi
tra **−124.0514 e −123.9765 °C**. Ricalcolare direttamente dai valori digitali
originali; nessun file originale o derivato è stato modificato. Questo controllo
riguarda la conversione, non costituisce una stima della LST filtrata per le
nuvole né della temperatura rurale.

## Esecuzione senza lavorazioni GIS manuali

Le dipendenze dirette sono dichiarate in `ml/requirements.txt`. Installare questo
file per lo sviluppo; utilizzare `ml/requirements.lock.txt` per riprodurre
esattamente l'ambiente verificato, comprese le dipendenze indirette.

Dalla directory principale del repository, con Python 3.12 o successivo
(verificato con Python 3.15):

```bash
python3 -m venv .venv-ml
.venv-ml/bin/python -m pip install -r ml/requirements.txt
# Per riprodurre esattamente l'ambiente, usare invece:
# .venv-ml/bin/python -m pip install -r ml/requirements.lock.txt
.venv-ml/bin/python ml/fetch_landsat_scene.py --output data/raw/landsat-20260807
cp ml/suhi-scene.example.json ml/suhi-scene.local.json
# Compilare percorsi e provenienza nel JSON locale; null indica un valore sconosciuto, non un percorso ipotizzato.
.venv-ml/bin/python ml/suhi_ml.py ml/suhi-scene.local.json --check
.venv-ml/bin/python ml/suhi_ml.py ml/suhi-scene.local.json \
  --output data/reports/suhi-20260807-run01
.venv-ml/bin/python -m unittest discover -s ml/tests -p 'test_suhi_ml.py' -v
```

`--check` richiede soltanto la libreria standard e restituisce il codice 2 con
l'elenco dei file o dei metadati di provenienza mancanti, oppure 0 quando è
possibile procedere alla validazione dei raster. L'esecuzione della pipeline
valida le griglie effettive dei raster e i metadati MTL. I percorsi relativi dei
dati di ingresso vengono risolti rispetto alla directory del JSON. Per i file
esistenti nel Vault utilizzare percorsi assoluti. La directory di output deve
essere nuova. Un errore di scrittura può lasciare una directory incompleta:
soltanto un `report.json` con `status=completed` certifica il completamento
dell'esecuzione.

Per ogni file di ingresso occorre indicare sorgente, identificativo del prodotto,
data di acquisizione o di riferimento, licenza e unità. Non inventare valori
sconosciuti. Le unità richieste sono: `class_code` per WorldCover, `metre` per
distanza e DTM, `binary` per la maschera rurale, `DN` per ST_B10 e ST_QA,
`bitmask` per QA_PIXEL e QA_RADSAT, `metadata` per MTL. Il file di esempio è
volutamente incompleto e non può produrre risultati scientifici. Conservare i
file originali e i metadati del fornitore. Il comando di download acquisisce i
cinque file Collection 2 L2SP necessari dallo storage HTTPS pubblico e salva
la risposta del catalogo e la ricevuta con gli hash. Prima dell'esecuzione,
configurare i percorsi dei file effettivamente acquisiti nel JSON locale.
Se viene scelta un'altra data, modificare esplicitamente l'esperimento nel
codice, nella configurazione e nella documentazione, senza rietichettare la
data di acquisizione.

## Metodo

1. Verificare che il prodotto sia Landsat 8/9 Collection 2 L2SP e controllare
   la data di acquisizione nel testo MTL originale. Richiedere i nomi originali
   dei file del prodotto per tutte le bande termiche e QA.
2. Utilizzare una finestra della griglia Landsat distribuita dal fornitore,
   ritagliata sull'intersezione con il rettangolo di ingombro di WorldCover.
   Il dominio di analisi coincide con l'estensione dei raster forniti e include
   anche territorio esterno al poligono comunale. I dati termici non vengono
   ricampionati a una risoluzione più fine sulla griglia territoriale di 10 m.
3. Convertire una sola volta i valori digitali originali:
   `Celsius = DN * 0.00341802 + 149 - 273.15`.
   Escludere i valori di riempimento, i bit 0–5 di QA_PIXEL (riempimento,
   dilatazione delle nuvole, cirri, nuvole, ombre e neve), l'acqua (bit 7),
   qualsiasi valore QA_RADSAT diverso da zero (criterio conservativo per
   saturazione e occultamento del terreno), i pixel esclusi dalle maschere
   di validità e quelli con incertezza ST_QA superiore a 3 K (`DN * 0.01`).
   Bloccare l'elaborazione se le QA sono assenti o disallineate, senza crearne
   di artificiali.
4. Aggregare per media l'appartenenza binaria alla maschera rurale sulla griglia
   termica. Il riferimento rurale predefinito è la mediana delle celle LST
   valide con almeno il 95% di appartenenza rurale e almeno il 99% di copertura
   disponibile per le feature; sono necessarie almeno 100 celle con queste
   caratteristiche. Tutte le soglie sono parametri sperimentali espliciti e
   richiedono un'analisi di sensibilità.
   `SUHI = LST - rural median`. Si tratta di un'anomalia di temperatura
   superficiale, non di temperatura dell'aria né di una differenza media
   urbano–rurale validata sull'intera città.
5. Aggregare quota e distanza per media; aggregare gli indicatori binari di
   ogni classe WorldCover in frazioni di copertura. Conservare i NoData e
   trattare la classe 0 come non valida. Non interpolare i codici delle classi.
   Richiedere una copertura sufficiente anziché imputare i predittori mancanti.
   Coordinate, LST, riferimento, frazione rurale e identificativi della scena
   vengono conservati per la tracciabilità, ma esclusi dalle feature X.
6. Riservare al test il 20% dei blocchi spaziali occupati, di lato 1000 m,
   utilizzando il seme casuale 42. Escludere dall'addestramento i campioni entro
   300 m da qualsiasi campione di test. Esportare l'assegnazione ai blocchi e
   alle partizioni, comprese le righe escluse nella fascia di separazione.
   Addestrare un DummyRegressor basato sulla mediana del campione di
   addestramento e un RandomForestRegressor di 200 alberi, con almeno 5
   campioni per foglia. Valutarli sullo stesso insieme di test con MAE, RMSE
   e R², senza ottimizzare i parametri sul test. Entrambi i modelli vengono
   addestrati sullo stesso campione di massimo 20.000 righe ammissibili,
   estratto con seme fisso dalle sole righe di addestramento. Tutte le righe
   del dataset vengono conservate; `fit_sample` identifica quelle utilizzate
   per addestrare i modelli.

Gli output sono `dataset.parquet` (LST osservata, SUHI derivata, predittori e
partizione), `predictions.parquet` (predizioni dei modelli sul test),
`model.joblib` e `report.json` (configurazione, SHA-256 degli input, griglia,
conteggi, metriche, importanza delle feature, unità, versioni dei pacchetti e
hash degli output). Caricare file di modello soltanto da esecuzioni attendibili.
`pkid` è locale a ogni dataset esportato; non vengono esportate chiavi esterne
di database inventate.

La mediana di riferimento utilizza l'intera maschera rurale osservata, comprese
le aree riservate al test: è quindi un'analisi retrospettiva relativa alla scena,
non una stima disponibile prima di osservarla. Una valutazione prospettica
rigorosa richiede un'area di calibrazione o riferimento definita separatamente.
La separazione spaziale riduce il passaggio di informazione tra campioni vicini
di addestramento e test, ma non garantisce l'indipendenza spaziale. L'informazione
termica ha una risoluzione effettiva più grossolana rispetto alla griglia
Landsat distribuita a 30 m. WorldCover rappresenta il 2021, non il 2026; la
provenienza della maschera rurale e la scelta delle soglie restano limiti dello
studio. **Una singola scena non dimostra la generalizzazione temporale.**
Non vengono dichiarate funzionalità di fusione con Sentinel, calibrazione sulla
temperatura dell'aria o previsione per date future.

## Verifiche e output effettivi

Quattro test di integrazione con dati sintetici verificano conversione e mediana
rurale, esclusioni QA, esportazione Parquet, riproducibilità delle metriche,
invarianza degli hash originali, separazione dei blocchi spaziali e fascia di
rispetto, assenza di campioni rurali e QA disallineate. I risultati sintetici
servono esclusivamente a verificare il software. L'esecuzione sulla scena reale
è documentata più avanti, separatamente da questi test.

Riferimenti USGS:

- https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-temperature
- https://www.usgs.gov/landsat-missions/landsat-collection-2-quality-assessment-bands

## Verifica della soglia di qualità

La soglia iniziale di incertezza di 2 K non conservava alcun campione rurale
valido e ha correttamente bloccato l'elaborazione. Nei candidati rurali,
l'incertezza ST_QA variava da 2,02 a 5,56 K, con quartili 2,12, 2,17 e 2,28 K.
L'esecuzione esplorativa utilizza quindi una soglia di 3 K, registrata
esplicitamente; nessun controllo QA viene aggirato. Questa scelta sulla qualità
degli input è stata effettuata dopo aver esaminato le QA e richiede un'analisi
di sensibilità.

Licenza WorldCover: CC BY 4.0 (https://esa-worldcover.org/en/data-access).
La dicitura ufficiale di attribuzione è conservata in originale:
© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data
(2021) processed by ESA WorldCover consortium. DTM: Regione Toscana, DTM
10x10 metri, CC BY 3.0 IT; il PDF originale della licenza è conservato nel Vault.

Per ripetere la verifica delle griglie e della selezione rurale senza QGIS:

```bash
.venv-ml/bin/python ml/inspect_suhi_inputs.py ml/suhi-scene.local.json \
  --output data/reports/suhi-input-inventory.json
```

## Risultato effettivo del 7 agosto 2026

L'esecuzione completata è salvata in `data/reports/suhi-20260807-run01/`.
La configurazione utilizzata è `ml/suhi-scene.local.json`, esclusa dal
versionamento Git e contenente percorsi locali assoluti; è anche incorporata
nel report. Gli originali scaricati si trovano in
`data/raw/landsat-20260807/`, anch'essa esclusa dal versionamento. Nessun file
di ingresso nel Vault è stato modificato.

- Griglia target: EPSG:32632, passo distribuito di 30 m, 1327 × 1051 celle.
- Celle LST terrestri valide dopo il filtro QA: 1.386.889.
- Celle rurali valide di riferimento: 4.459; mediana LST **48.68901734 °C**.
- Dataset completo: 1.174.340 righe; area di addestramento 688.651, test 237.552,
  fascia di separazione spaziale 248.137; campione utilizzato per addestrare i
  modelli 20.000.
- Baseline basata sulla mediana: MAE 4.3120 °C, RMSE 5.1171 °C, R² −0.0096.
- Random Forest: MAE 1.9726 °C, RMSE 2.5710 °C, R² 0.7451.

Queste metriche descrivono la valutazione su un test spaziale all'interno di
una singola scena osservata, non prestazioni su date future né una validazione
temporale indipendente. Il riferimento rurale è costituito da superfici agricole
di pianura; le alte temperature estive dei terreni agricoli possono produrre
anomalie negative in contesti più freschi per copertura del suolo o quota.
Né il riferimento né la regressione dimostrano, da soli, un effetto di isola
di calore urbana. La soglia di incertezza e la definizione del riferimento
rurale richiedono ancora un'analisi di sensibilità; le date del DTM e delle
elaborazioni delle sorgenti non sono documentate completamente. Il precedente
errore di conversione in Celsius resta confinato nei file di prova del Vault,
che non vengono utilizzati.

## Analisi interattive

I notebook sono separati dalla pipeline ML e si trovano nella directory
`notebooks/` alla radice del repository. Consultare [le istruzioni dedicate](../notebooks/README.md)
per installare l'ambiente indipendente e aprire la diagnosi del primo esperimento.
Le dipendenze della pipeline restano in `ml/requirements.txt` e
`ml/requirements.lock.txt`.

## Layer del test spaziale per il frontend

`ml/export_suhi_test_layers.py` ricostruisce, sui **soli pixel del test spaziale**,
tre raster del run completato: SUHI osservata (derivata da Landsat), SUHI stimata
dalla Random Forest ed errore del modello, definito come **predetto − osservato**
(positivo = il modello sovrastima). Legge soltanto `report.json`,
`dataset.parquet` e `predictions.parquet`; non carica `model.joblib`, non produce
predizioni sull'intera scena e non riaddestra nulla. Non dipende da FastAPI né
dal database.

```bash
.venv-ml/bin/python ml/export_suhi_test_layers.py data/reports/suhi-20260807-run01 \
  --output data/reports/suhi-20260807-test-layers
.venv-ml/bin/python -m unittest discover -s ml/tests -p 'test_*.py' -v
```

Controlli bloccanti prima di scrivere qualsiasi file: `status=completed`; hash
SHA-256 di `dataset.parquet` e `predictions.parquet` uguali a quelli del report;
`pkid` univoci in entrambi i file; corrispondenza uno-a-uno tra predizioni e
righe con `split=test`, con conteggio pari a `counts.test`; `suhi` salvato nelle
predizioni identico a quello del dataset; MAE e RMSE ricalcolati dalle predizioni
uguali alle metriche del report. Griglia, trasformazione e CRS provengono da
`report.target_grid`. `x`/`y` devono essere centri di pixel di quella griglia; gli
indici `row`/`col` del dataset si riferiscono alla scena originale e devono avere
un offset costante rispetto agli indici locali (nel run del 7 agosto: riga +2332,
colonna +5460, coerente con l'origine del file ST_B10 originale). Al massimo un
campione per cella.

Output, in una directory nuova (l'esportazione avviene in `.<nome>.partial` e viene
rinominata solo a completamento; una directory esistente non viene mai sovrascritta):

- `observed_suhi_test.tif`, `predicted_suhi_test.tif`, `error_test.tif`: dati
  analitici float64 sulla griglia del run (EPSG:32632, 30 m, 1327 × 1051), NoData
  = NaN fuori dal test, valori copiati senza ricampionamento né arrotondamento;
- `observed_3857.png`, `predicted_3857.png`, `error_3857.png`: sole immagini di
  **visualizzazione** RGBA in EPSG:3857, ottenute per nearest neighbour con
  trasformatore esatto (tolleranza 0 pixel) e passo pari a metà del passo
  Mercator equivalente (`--display-oversampling 2`); alfa 0 dove non c'è dato,
  mai colore dello zero;
- `metadata.json`: scena, data, CRS, unità (`Celsius difference`), definizioni,
  limiti cromatici, statistiche, parametri e hash di input e output. Non contiene
  percorsi locali: la provenienza degli input originali è conservata tramite hash.

Criteri di colorazione: SUHI osservata e stimata usano la **stessa** scala
sequenziale (inferno), con limiti al 2° e 98° percentile dei loro valori di test
riuniti (`--saturation-percentile 98`); l'errore usa una scala divergente
simmetrica centrata su zero (RdBu invertita), con limiti ±98° percentile di
|errore|. Oltre i limiti il colore **satura** all'estremo: nessun pixel viene
eliminato o modificato, e il numero di pixel saturati è registrato nei metadati.

Esecuzione effettiva del 25 ottobre 2026 su `suhi-20260807-run01`: 237.552 pixel
di test; limiti SUHI −17,158 / −0,017 °C (14.955 pixel osservati saturati); limiti
errore ±6,536 °C; errore medio −0,328 °C; immagini 2722 × 2198 pixel su
EPSG:3857, estensione 1298045,13 / 5356608,30 / 1354257,00 / 5401999,07. Due
esecuzioni consecutive hanno prodotto file identici byte per byte.

## Allineamento temporale delle osservazioni meteorologiche

`ml/align_meteo_overpass.py` associa le misure delle stazioni operative al
passaggio Landsat con politiche e tolleranze esplicite. Legge il database in
sola lettura, conserva i contesti e produce uno snapshot riproducibile offline.
Consultare [metodo, comandi e limiti](METEO_ALIGNMENT.md). Il notebook dedicato
è in `notebooks/allineamento_meteo_landsat.ipynb`.

## Differenza tra medie urbana e rurale (SUHII)

`ml/summarize_suhii_scene.py` calcola la differenza fra le medie LST osservate,
separatamente dal precedente target relativo alla mediana rurale. Usa gli
originali verificati e le QA del run, senza riaddestrare il modello. Definisce
esplicitamente l'area urbana come proxy di superfici edificate WorldCover,
riporta la copertura valida e confronta tre soglie di frazione. Vedere
[metodo, comando e risultati effettivi](SUHII_SCENE.md). Per il 7 agosto 2026,
con soglia 95%: media urbana 46,4802 °C, media rurale 47,7730 °C,
**SUHII −1,2928 °C**. La selezione urbana non è un perimetro urbano validato;
una scena non dimostra generalizzazione temporale.


## Pipeline unica per una data scelta

Dalla radice del repository:

```bash
.venv-ml/bin/python ml/run_pipeline.py --date 2026-08-07
```

La configurazione territoriale predefinita è `ml/suhi-scene.local.json`:
WorldCover, DTM, distanza e maschera rurale restano nel Vault. Su un altro
computer copiare l'esempio e impostare percorsi e metadati reali, poi passare
`--config percorso/config.json`. Non viene eseguito QGIS.

Il comando cerca Landsat 8/9 L2SP sul catalogo Planetary Computer, nell'esatta
data UTC e nell'estensione WorldCover, e scarica ST_B10, QA_PIXEL, QA_RADSAT,
ST_QA e MTL. Segue la paginazione GET e salva la risposta del catalogo e gli
hash degli originali; i token temporanei di download non sono salvati nelle
ricevute. Prima cerca gli originali locali registrati in report completati o ricevute di
download e ne verifica gli hash. Se esiste una scena completa della data richiesta
che copre l'area, la riutilizza senza rete; fra più prodotti locali completi usa
l'ordine lessicografico del product ID. Altrimenti consulta il catalogo: filtra i
candidati con tutte le bande richieste e bounding box che contiene l'area di
studio, poi preferisce la minore nuvolosità dichiarata dell'intera scena
(`eo:cloud_cover`, dato mancante ordinato ultimo), con ID come spareggio.
La nuvolosità non è una stima specifica sull'area di studio. I controlli sul
raster e sulle QA restano bloccanti dopo la selezione. Nessuna scena idonea
provoca un blocco, senza cambiare data. `--scene-id` resta un override facoltativo.
Non sostituisce date, non crea mosaici e richiede che il raster copra l'intera
estensione territoriale. La copertura geometrica non garantisce pixel QA validi.

Esegue poi QA, conversione LST, aggregazione delle feature e maschera rurale,
esporta il dataset e calcola separatamente SUHII dalle medie osservate.
**Per impostazione predefinita non addestra modelli** e non assegna split,
blocchi o `fit_sample`. Con `--train` esegue anche baseline e Random Forest
con il precedente split spaziale. Il dataset conserva `lst` e il precedente
`suhi = lst − mediana rurale`: SUHII medio urbano–rurale è nel report separato,
non è un nuovo target pixel per pixel.

Gli output sono in una nuova cartella `data/reports/pipeline-<data>-<timestamp>/`:

- `catalog-search.json`, `download-receipt.json`, `raw/`: acquisizione online;
- `config.json`: configurazione effettiva con percorsi e provenienza;
- `dataset/dataset.parquet`, `dataset/report.json`: dati e tracciabilità;
- `suhii/report.json`, `suhii/sensitivity.csv`: contrasto fra medie e copertura;
- `pipeline-report.json`: esito complessivo e hash degli output;
- con `--train`, anche predizioni e modello dentro `dataset/`.

`--output DIRECTORY` sceglie una destinazione nuova. Non sovrascrive cartelle
esistenti. Se un passaggio fallisce, `pipeline-report.json` riporta `blocked`;
file scaricati o dataset intermedi possono rimanere per diagnosi, ma non sono
un'esecuzione completa. Se il blocco avviene prima della creazione della cartella
(per esempio configurazione assente), l'errore è solo sul terminale. Errori di
rete non provocano selezione di altri dati. Le soglie QA e le definizioni delle
maschere richiedono validazione scientifica; i dati mancanti non sono imputati.

Per riutilizzare offline gli originali di un run completato, verificandone gli
hash, senza riscaricarli:

```bash
.venv-ml/bin/python ml/run_pipeline.py --date 2026-08-07 \
  --reuse-run data/reports/suhi-20260807-run01 \
  --output data/reports/pipeline-20260807-nuova-esecuzione
```

Verifica effettiva: `data/reports/pipeline-20260807-run01/`, in modalità offline,
ha rigenerato 1.174.340 righe, con 1.386.889 celle LST valide e 4.459 celle
rurali valide; SUHII −1,2928 °C. Nessun modello è stato addestrato in questo run.
La modalità online e quella offline usano lo stesso percorso di elaborazione.
Una singola scena non dimostra generalizzazione temporale; le feature meteo
non vengono aggiunte automaticamente da questo comando.

Catalogo: https://planetarycomputer.microsoft.com/dataset/landsat-c2-l2

Per la scena già studiata basta la data: gli originali locali vengono trovati
automaticamente. Non occorre `--scene-id` né `--reuse-run`.

```bash
.venv-ml/bin/python ml/run_pipeline.py --date 2026-08-07
```

In assenza di una scena locale completa, scarica soltanto i file mancanti o
privi di un hash verificabile; le copie valide vengono riutilizzate tramite
percorso, senza duplicarle. Le ricevute sono salvate dopo ogni file completato,
così un'esecuzione interrotta può recuperare le bande già scaricate. File `.part`
non sono considerati integri. Un originale alterato non viene sovrascritto:
la nuova copia va nella nuova cartella di esecuzione. Il confronto degli hash
certifica la coerenza con la ricevuta locale, non un checksum ufficiale del
provider. Gli archivi locali riconosciuti sono `data/` del repository e quello
adiacente alla directory della configurazione; file senza report o ricevuta non
sono riutilizzati sulla sola base del nome.

Verifica effettiva con la sola data:
`data/reports/pipeline-20260807-auto01/`, modalità
`automatic_verified_local_reuse`, 1.174.340 righe e SUHII −1,2928 °C.
Il percorso completo di acquisizione è coperto anche da un test con trasporto
simulato e raster sintetici. La verifica reale riutilizza gli originali locali;
non è stato necessario riscaricare i raster dal servizio esterno.
