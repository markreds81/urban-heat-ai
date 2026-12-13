# Scomposizione della SUHI in due componenti (A + B)

Analisi esplorativa della tesi (paragrafi 7.2–7.4). Caratterizza le anomalie
termiche nelle 33 date con Landsat osservato, separando la struttura spaziale
della scena dal suo livello rispetto al riferimento rurale. Questa cartella
contiene anche l'analisi di sensibilità al riferimento rurale, le ablazioni con
i dati ISPRA e DSM e le mappe esplorative del Web GIS. Il modello principale
([lst_fusion/](../lst_fusion/README.md)) riusa celle, covariate e validazione
della componente A.

## Scomposizione del target

```text
SUHI(x,t) = A(x,t) + B(t)
A(x,t)    = LST(x,t) − mediana_comunale LST(t)        componente spaziale
B(t)      = mediana_comunale LST(t) − LST_rurale(t)   intensità della scena
```

- **A** indica quali parti del comune sono più calde o più fredde della
  mediana comunale e non dipende dal riferimento rurale.
- **B** è un solo valore per acquisizione e contiene tutta la dipendenza dal
  riferimento rurale adottato (`uhai.suhi_rural_reference`).

La scomposizione nasce dalla diagnosi del [modello diretto](../direct/README.md):
il 74% del suo errore quadratico sul test era uno scarto costante per data.

## Regole comuni

- **Griglia.** 100 m in EPSG:32632, 38.479 celle con centro nel comune (layer
  `AREZZO_STATIC_COVARIATES_100M`).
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
- **Nessuna imputazione**: un ingresso mancante significa nessuna stima.

## Componente A

### Predittori (28, solo superficie e terreno)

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

### Validazione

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

### Risultati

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

### Interpretazione (SHAP su XGBoost)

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

## Componente B

### Predittori di scena

- **Sentinel-2**, dallo stesso composito: NDVI e NDBI medi del riferimento
  rurale (pesati per frazione rurale della cella), mediane comunali di NDVI e
  NDBI e il loro contrasto.
- **Tempo e sole**: elevazione solare e fase annuale (seno e coseno del giorno
  dell'anno).
- **Meteo urbano**, solo per l'ablazione: temperatura e umidità di ITIS e
  SkyTel, lettura appaiata più recente entro 30 minuti prima
  dell'acquisizione, mediana tra le stazioni (AirQino copre solo l'estate).

Nessuna temperatura Landsat è usata come predittore.

### Validazione e risultati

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

## Ricomposizione A + B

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

### Confronto con il modello diretto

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

## Sensibilità del riferimento rurale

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

## Dati urbanistici aggiuntivi

Due ablazioni verificano se dati urbanistici dedicati migliorino la
componente A, sulle stesse 1.187.114 righe, con la stessa validazione, lo
stesso sottocampione e gli stessi iperparametri; intervalli bootstrap a
blocchi di 8 giorni. Differenze in °C, valori negativi = miglioramento.

### Consumo di suolo ISPRA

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

### Altezze dal DSM 2021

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

## Mappe esplorative per il Web GIS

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

## Limiti

- 33 date, concentrate tra aprile e ottobre 2026: i risultati valgono
  soprattutto per la LST diurna della stagione calda.
- La stessa validazione stima l'errore e sceglie tra configurazioni fisse
  (3 per A, 3 per B): lieve ottimismo.
- `solar_elevation` è costante entro una data.
- La mappa `maps.png` del run di addestramento è illustrativa (data inclusa
  nell'addestramento del modello finale).
- WorldCover 2021 e DTM sono precedenti alle osservazioni.
- Mancano dati su precipitazioni e irrigazione.

## Riproduzione

Nell'ambiente `models/.venv` (vedere [models/README.md](../README.md), che
riporta anche la catena completa in `run_all.sh`), su cartelle di output nuove:

```bash
models/.venv/bin/python -m models.ab.spatial_static --project-dir "<Vault>/UHAI/Arezzo" --output data/reports/suhi-a-static-TAG
models/.venv/bin/python -m models.ab.spatial_static --project-dir "<Vault>/UHAI/Arezzo" --ispra "<Vault>/UHAI/Arezzo/data/ispra/raw/SC_2025_RDN_v8.tif" --output data/reports/suhi-a-static-ispra-TAG
models/.venv/bin/python -m models.ab.spatial_static --project-dir "<Vault>/UHAI/Arezzo" --ispra "<Vault>/UHAI/Arezzo/data/ispra/raw/SC_2025_RDN_v8.tif" --dsm-dir "<Vault>/UHAI/Arezzo/data/dsm2021/raw" --output data/reports/suhi-a-static-heights-TAG
models/.venv/bin/python -m models.ab.spatial_dataset --static data/reports/suhi-a-static-TAG --output data/reports/suhi-a-dataset-TAG
models/.venv/bin/python -m models.ab.spatial_train --dataset data/reports/suhi-a-dataset-TAG --output data/reports/suhi-a-model-TAG
models/.venv/bin/python -m models.ab.intensity_dataset --a-dataset data/reports/suhi-a-dataset-TAG --output data/reports/suhi-b-dataset-TAG
models/.venv/bin/python -m models.ab.intensity_train --b-dataset data/reports/suhi-b-dataset-TAG --a-model data/reports/suhi-a-model-TAG --direct-model data/reports/suhi-model-TAG --output data/reports/suhi-ab-model-TAG
models/.venv/bin/python -m models.ab.reference_sensitivity --project-dir "<Vault>/UHAI/Arezzo" --a-dataset data/reports/suhi-a-dataset-TAG --a-model data/reports/suhi-a-model-TAG --b-dataset data/reports/suhi-b-dataset-TAG --output data/reports/suhi-reference-sensitivity-TAG
models/.venv/bin/python -m models.ab.spatial_ablation --dataset data/reports/suhi-a-dataset-TAG --static data/reports/suhi-a-static-ispra-TAG --sets base ispra --output data/reports/suhi-a-ablation-ispra-TAG
models/.venv/bin/python -m models.ab.spatial_ablation --dataset data/reports/suhi-a-dataset-TAG --static data/reports/suhi-a-static-heights-TAG --sets base heights --output data/reports/suhi-a-ablation-heights-TAG
models/.venv/bin/python -m models.ab.export_maps --a-dataset data/reports/suhi-a-dataset-TAG --b-dataset data/reports/suhi-b-dataset-TAG --ab-model data/reports/suhi-ab-model-TAG --output data/reports/suhi-maps-TAG
```

I risultati riportati provengono dai run con tag `20261212`. Ogni run salva
policy, codice, hash, versioni delle librerie, stime fuori fold, SHAP e
figure; nessuna tabella del database viene modificata. Figure e tabelle del
capitolo 7 si generano con `models.thesis.pack_exploratory --tag 20261212`.
