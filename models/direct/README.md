# Modello diretto della SUHI (analisi esplorativa)

Primo modello del progetto, presentato nella tesi come analisi esplorativa
(paragrafo 7.1): stimava direttamente la SUHI di ogni cella nelle date con
Landsat osservato. Non è il modello principale, che stima la LST da
Sentinel-3 (vedere [lst_fusion/](../lst_fusion/README.md)). La sua analisi
degli errori ha motivato la scomposizione A + B ([ab/](../ab/README.md)).

Questa cartella prepara anche la **griglia statica a 100 m** usata da tutti i
modelli (`prepare_static.py`, layer `AREZZO_STATIC_COVARIATES_100M`).

## Target

**SUHII(x,t) = LST(x,t) − LST_rurale(t)**, in °C. Il riferimento è la maschera
rurale QGIS originale intersecata con il confine comunale
(`uhai.suhi_rural_reference`, 2,7664946777 km²); le aree rurali esterne al
comune non sono mai usate. Le anomalie con segno, comprese quelle negative,
sono conservate. È un'anomalia della temperatura superficiale, non l'isola di
calore della temperatura dell'aria.

## Contratto dei dati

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
Landsat, temperatura rurale ed etichetta SUHI non sono mai predittori. Nessun
valore mancante è imputato: un ingresso obbligatorio mancante significa nessuna
stima. Il contratto separato `with_sir` richiede in più temperatura e umidità
SIR a 2 m appaiate entro 30 km e 30 minuti; non è un ripiego automatico al
posto delle reti urbane.

## Griglia statica a 100 m

`prepare_static.py` registra una sola volta le 38.479 celle nel layer
territoriale `AREZZO_STATIC_COVARIATES_100M` (poligoni delle celle in
EPSG:3003, covariate come proprietà). I raster originali non sono modificati e
gli hash delle sorgenti e del GeoPackage derivato sono registrati. Ogni centro
di cella cade nel comune; le impronte delle celle di bordo possono superare il
confine. La media per area usa il warp di GDAL (`average`) tramite rasterio.

Il layer era stato creato l'8 novembre 2026 con i binding `osgeo` di GDAL
3.13.3. Il 12 dicembre 2026 il calcolo è stato portato a rasterio (GDAL
3.10.3) e verificato: la nuova funzione di media coincide bit per bit con la
precedente sia su dati sintetici sia sui raster dell'area di studio, e
`--check-only` ricostruisce tutte le 38.479 celle con differenza 0 in ogni
proprietà (vertici dei poligoni entro 3·10⁻⁹ m).

## Addestramento e valutazione

Blocchi interi di 8 giorni, ancorati al 2025-10-07, sono assegnati in modo
deterministico (seme 20261108, embargo di 24 ore) ad addestramento,
validazione e test. Date e osservazioni sorgente sono disgiunte tra le parti,
e ogni data di addestramento ha lo stesso peso totale. La sola validazione
sceglie tra un Ridge standardizzato e un gradient boosting a istogrammi con 15
o 31 foglie; gli stimatori sono addestrati solo sulle righe di addestramento.
Non c'è una divisione casuale dei pixel né una separazione spaziale. Il test,
ormai ispezionato, non può essere riusato come test intatto per ulteriori
ottimizzazioni.

## Risultati (run `suhi-model-20261212`)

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

Il run del 12 dicembre 2026, eseguito nell'ambiente unico `models/.venv`,
riproduce quello dell'8 novembre (eseguito con il Python di un'applicazione
GIS): input identici (differenze ≤10⁻¹² dovute all'ordine delle somme) e
metriche identiche (differenza massima 2·10⁻¹⁵).

## Verifica

`verify.py --retrain` controlla in modo indipendente le medie rurali pesate,
le identità delle etichette SUHI, la provenienza dei valori osservati, le
finestre di copertura e di tempo, la completezza dei predittori, la
separazione di date e sorgenti, la scelta del modello e le metriche, e
ricostruisce i due modelli scelti usando solo le righe di addestramento
dichiarate. L'inferenza (`predict.py`) è stata provata dopo aver rimosso le
colonne di etichetta e di temperatura: una banda Sentinel-2 mancante esclude la
riga; il contratto SIR rifiuta le righe senza SIR invece di imputarle.

## Riproduzione

Dalla radice del repository, nell'ambiente `models/.venv` (vedere
[models/README.md](../README.md)):

```bash
# Solo se il layer statico non esiste; --check-only lo confronta con quello registrato.
models/.venv/bin/python -m models.direct.prepare_static --project-dir "<Vault>/UHAI/Arezzo" --output data/reports/suhi-static-NEW
models/.venv/bin/python -m models.direct.build_dataset --output data/reports/suhi-training-inputs-NEW
models/.venv/bin/python -m models.direct.train --inputs data/reports/suhi-training-inputs-NEW --output data/reports/suhi-model-NEW
models/.venv/bin/python -m models.direct.verify data/reports/suhi-model-NEW --retrain
```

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

## Limiti

- La validazione usa la SUHI derivata da Landsat, non una verità a terra
  indipendente della temperatura superficiale.
- Una sola regione e un solo ciclo annuale; il test a blocchi temporali non
  valida anni futuri o altre città.
- L'incertezza della media rurale contiene effetti correlati e sistematici.
- WorldCover 2021 e il terreno statico sono precedenti alle osservazioni
  2025–2026.
- La stima è retrospettiva, non una previsione in tempo reale.
