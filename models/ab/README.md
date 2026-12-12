# Scomposizione della SUHI in due componenti (A + B) — analisi esplorativa

Analisi esplorativa della tesi (paragrafi 7.2–7.4), sviluppata il 10–11
novembre 2026 dopo il [modello diretto](../direct/README.md) e prima del
modello principale ([lst_fusion/](../lst_fusion/README.md)), che riusa le celle,
le covariate e la validazione della componente A. Questa cartella contiene
anche l'analisi di sensibilità al riferimento rurale, le ablazioni con i dati
ISPRA e DSM e le mappe esplorative del Web GIS.

> **Correzione del 10 novembre 2026.** La prima esecuzione della componente A
> conteneva un errore di indicizzazione: righe e colonne delle celle
> Sentinel-2 risultavano scambiate. I predittori spettrali erano quindi
> associati a celle sbagliate. I run `suhi-a-dataset-20261110`,
> `suhi-a-model-20261110` e `suhi-b-dataset-20261110` sono marcati
> `INVALIDATO.md` e non vanno usati. Tutti i numeri qui riportati provengono
> dai run `-run02`. Un test di regressione e un controllo dell'impronta
> Sentinel-2 nel builder impediscono che l'errore si ripeta.

## Scomposizione del target

L'equazione concordata `SUHI(x,t) = LST(x,t) − LST_rurale(t)` viene scomposta
in modo esatto:

```text
SUHI(x,t) = A(x,t) + B(t)
A(x,t)    = LST(x,t) − mediana_comunale LST(t)        componente spaziale
B(t)      = mediana_comunale LST(t) − LST_rurale(t)   intensità della scena
```

- **A** descrive in quali parti del comune una scena è più calda o più fredda
  della mediana comunale. Non dipende dal riferimento rurale.
- **B** è un solo valore per acquisizione. Contiene tutta la dipendenza dal
  riferimento rurale adottato (`uhai.suhi_rural_reference`, invariato).

La diagnosi che motiva la scomposizione: nel modello diretto il 74%
dell'errore quadratico sul test era uno scarto costante per data.

## Regole comuni (fissate prima di calcolare qualsiasi punteggio)

- **Griglia.** 100 m in EPSG:32632, la stessa del layer
  `AREZZO_STATIC_COVARIATES_100M` (38.479 celle con centro nel comune).
- **Etichetta Landsat.** Media d'area della LST con QA clear, senza
  fill/nubi/cirri/ombre/neve/acqua e incertezza ≤3 K, supporto ≥80% della
  cella. Riproiezione esplicita da EPSG:32632/32633.
- **Scene ammesse per A.** Almeno l'80% delle celle comunali con etichetta
  valida: **33 scene su 96**. Una mediana calcolata su un sottoinsieme
  spazialmente selettivo sarebbe distorta.
- **Riferimento rurale per B.** Regola adottata dalla pipeline diretta: media
  pesata per area dei pixel a 30 m validi, ciascuno rurale per almeno l'80%,
  con copertura valida ≥80% del riferimento. È disponibile in 40 scene; i
  valori coincidono con la pipeline diretta (differenza massima 0,0000 °C).
- **B osservato.** Disponibile dove esistono entrambi i termini: 33 scene.
- **Sentinel-2.** Composito mediano delle acquisizioni chiare (SCL 4/5) entro
  ±15 giorni dalla scena. B03/B04/B08 dalla consegna a 10 m, B11/B12 dalla
  consegna a 20 m (nativa per queste bande). Il campionamento 10→20 m della
  consegna a 20 m, ancora `flagged`, non viene usato. I pixel sono annidati
  esattamente nelle celle da 100 m (aggregazione esatta in SQL). Il builder
  si ferma se il supporto Sentinel-2 raggiunge meno del 95% delle celle
  comunali; il valore attuale è il 99,97%.
- **Covariate statiche.** Ricalcolate con rasterio dai raster QGIS originali
  (hash verificati); coincidono esattamente con il layer registrato.
- **Nessuna imputazione**: un input mancante significa nessuna previsione.
- **Precipitazioni non disponibili.** Il database operativo non contiene
  precipitazioni: per SIR sono importate solo temperatura e umidità. La
  pioggia antecedente proposta nella review quindi non è utilizzabile.

## Componente A

### Predittori (28, solo superficie e terreno)

| Gruppo | Feature |
|---|---|
| Terreno | `elevation` (m), `slope` (gradi), `northness`, `eastness` |
| Copertura del suolo | `builtup_distance` (m), frazioni WorldCover 10/20/30/40/50/60/80/90 |
| Geometria solare | `solar_elevation`, `cos_incidence` |
| Spettrali | `ndvi`, `ndbi`, `mndwi`, `brightness` |
| Contesto | medie focali 300 m e 900 m di NDVI, NDBI, edificato, alberi; acqua a 900 m |

Note di metodo:

- **Terreno.** Gradiente di Horn sul DTM a 10 m (EPSG:3003). Le normali sono
  ruotate al nord geografico (convergenza −2,002°) e mediate a 100 m.
  `cos_incidence` usa la posizione del sole (equazioni NOAA); le ombre
  portate non sono modellate.
- **Feature escluse per costruzione.** NDMI è identico a −NDBI e non viene
  aggiunto. Il B02 manca, quindi l'albedo non è calcolabile: `brightness` è
  solo un indicatore di luminosità ottica.
- **Dati non disponibili.** Mancano edifici e superfici impermeabili, che
  Sigeo attualmente non possiede.

### Validazione

Validazione incrociata spazio-temporale con 5 fold "diagonali":

1. **Blocchi temporali.** Blocchi di 8 giorni assegnati ai fold tramite
   ordinamento SHA-256.
2. **Blocchi spaziali.** Blocchi di 3 × 3 km, assegnati allo stesso modo.
3. **Test del fold k.** Righe con fold temporale = k e fold spaziale = k.
4. **Esclusioni dal training.** Il training esclude tutto il fold temporale
   k, le celle entro 500 m dai blocchi spaziali di k e le acquisizioni entro
   24 ore da una data di test.

Gli iperparametri sono fissati a priori, senza tuning:

- Ridge;
- Random Forest (200 alberi, foglia minima 20);
- XGBoost (600 iterazioni, profondità 6).

Ogni data ha lo stesso peso totale nel training.

### Risultati (`data/reports/suhi-a-model-20261212`)

Dataset: 1.187.114 celle-data, 33 date; valutate fuori fold 239.490.

| Modello | MAE | MAE per data | RMSE | R² | R² mediano per data | MAE celle urbane |
|---|---:|---:|---:|---:|---:|---:|
| Anomalia zero | 3,743 | 3,703 | 4,530 | −0,004 | −0,016 | — |
| Ridge | 1,363 | 1,369 | 1,755 | 0,849 | 0,876 | 1,566 |
| Random Forest | 1,150 | **1,145** | 1,466 | 0,895 | 0,872 | **1,171** |
| XGBoost | 1,239 | 1,233 | 1,571 | 0,879 | 0,871 | 1,420 |

- **Errore per data.** Random Forest va da 0,66 a 1,88 °C; nessuna data è
  anomala.
- **Errore per classe dominante.** Alberi 1,08 °C; agricolo 1,37 °C;
  edificato 1,31 °C.

### Interpretazione (SHAP su XGBoost, deciso a priori)

| Gruppo | Media \|SHAP\| tutte le celle (°C) | Celle urbane (°C) |
|---|---:|---:|
| Vegetazione | 2,41 | **3,51** |
| Terreno | 0,93 | 0,97 |
| Geometria solare | 0,66 | 0,92 |
| Edificato | 0,62 | 0,97 |
| Luminosità ottica | 0,23 | 0,31 |
| Acqua | 0,08 | 0,09 |
| Agricolo/suolo nudo | 0,04 | 0,03 |

- **Feature principali.** `tree_ctx900`, `elevation`, `ndvi_ctx300` e
  `tree_ctx300`: conta la vegetazione del vicinato più di quella della
  singola cella.
- **Celle urbane.** La vegetazione resta il primo fattore. Edificato e
  terreno vengono subito dopo, con lo stesso peso.
- **Conferma indipendente.** L'importanza per permutazione raggruppata fuori
  fold dà lo stesso ordine: vegetazione ≫ edificato.

## Componente B

### Predittori di scena (nessuna temperatura Landsat)

- **Sentinel-2.** Dallo stesso composito della componente A:
  - NDVI e NDBI medi del riferimento rurale, pesati per frazione rurale
    della cella;
  - mediane comunali di NDVI e NDBI;
  - il loro contrasto (comune − rurale).
- **Tempo e sole.** Elevazione solare e fase annuale (seno/coseno del giorno
  dell'anno).
- **Meteo urbano** (solo per l'ablazione). Temperatura e umidità di ITIS e
  SkyTel: lettura appaiata più recente entro 30 minuti prima
  dell'acquisizione, mediana sulle stazioni. AirQino è escluso perché copre
  solo l'estate. Il meteo manca per le ultime 3 scene di ottobre 2026.

### Validazione e candidati

Validazione leave-one-block-out su blocchi di 8 giorni, con embargo di
24 ore. I candidati sono fissati a priori:

- media del training;
- regressione OLS sul solo contrasto NDVI;
- Ridge (alpha 1) sui descrittori Sentinel-2 e sulla fase solare/annuale;
- lo stesso Ridge con l'aggiunta del meteo, solo come ablazione.

Il modello primario è il migliore senza meteo.

| Coorte | Modello | Scene | MAE | RMSE | R² |
|---|---|---:|---:|---:|---:|
| Sentinel-2 | Media | 33 | 3,443 | 3,918 | −0,111 |
| Sentinel-2 | Contrasto NDVI | 33 | 1,768 | 2,395 | 0,585 |
| Sentinel-2 | **Ridge S2** | 33 | **1,305** | 1,717 | 0,787 |
| Con meteo | Ridge S2 | 30 | 1,299 | 1,732 | 0,799 |
| Con meteo | Ridge S2 + meteo | 30 | 1,341 | 1,716 | 0,803 |

### Cosa mostra B

- **B è quasi sempre negativo.** La mediana del comune è più fredda del
  riferimento rurale (campi coltivati tra 230 e 270 m): circa 0 °C a
  marzo–aprile, fino a −11 °C ad agosto.
- **B segue lo stato dei campi.** La correlazione con l'NDVI del riferimento
  rurale è 0,85; con l'NDBI rurale −0,84; con il contrasto NDVI
  comune − rurale −0,80. Quando i campi sono mietuti e secchi diventano molto
  più caldi del resto del comune.
- **Il meteo urbano non aggiunge nulla** a parità di scene (1,34 contro
  1,30 °C).
- **Il 4 giugno 2026 è un caso anomalo.** Il B osservato è +1,17 °C, quello
  previsto −4,92 °C. Il riferimento rurale quel giorno è insolitamente
  fresco (27,3 °C contro i 31–35 °C delle date vicine). Un composito di
  ±15 giorni senza dati di pioggia o irrigazione non può spiegare un
  cambiamento così breve. È la stessa data che fa fallire il modello diretto.

**Conseguenza per la tesi.** Con il riferimento rurale adottato, il SUHI di
Arezzo misurato da Landsat è dominato, nella stagione calda, dallo stato
fenologico dei campi di riferimento più che dal calore della città. È un
argomento forte per l'analisi di sensibilità del riferimento rurale, da
decidere con il maintainer.

## Ricomposizione A + B

Su ogni cella fuori fold della componente A si calcola
`SUHI_hat = A_hat + B_hat`. A_hat non ha mai visto la data e B_hat non ha mai
visto il blocco di 8 giorni.

| Variante (239.490 celle, 33 date) | MAE | MAE per data | MAE urbano |
|---|---:|---:|---:|
| SUHI = 0 | 6,267 | 6,194 | 2,751 |
| A_hat + media di B | 3,791 | 3,776 | 3,735 |
| **A_hat + B_hat** | **1,622** | **1,602** | **1,688** |
| A_hat + B osservato (B perfetto) | 1,150 | 1,145 | 1,171 |
| A osservato + B_hat (A perfetto) | 1,319 | 1,305 | 1,359 |

Le due righe con un oracolo isolano le fonti dell'errore: le parti dovute
ad A e a B hanno un peso simile.

### Confronto con il modello diretto, sulle stesse celle e date

Il confronto usa 20.027 celle su 6 date di test del modello diretto; i
target coincidono esattamente.

| Modello | MAE | MAE per data | MAE urbano |
|---|---:|---:|---:|
| Diretto (`suhi-model-20261108`, core) | 1,991 | 2,087 | 3,120 |
| **A + B** | **1,482** | **1,616** | **1,659** |

| Data | Diretto | A + B |
|---|---:|---:|
| 2026-04-09 | 0,90 | 0,72 |
| 2026-04-10 | 1,10 | 0,74 |
| 2026-06-04 | 5,31 | 5,31 |
| 2026-06-20 | 1,48 | 0,85 |
| 2026-07-15 | 2,06 | 0,93 |
| 2026-07-31 | 1,68 | 1,13 |

Cautele, da riportare insieme ai numeri:

1. **Il confronto non è una prova su dati mai visti.** Le date di test del
   modello diretto erano già state ispezionate, e quella diagnosi ha
   motivato la scomposizione.
2. **I due modelli usano informazioni diverse.** Il composito Sentinel-2 di
   ±15 giorni usa anche immagini successive alla scena: A + B è una stima
   retrospettiva. Il modello diretto usava solo dati precedenti
   all'acquisizione.
3. **Il campione è piccolo.** Sono 6 date, e il 4 giugno resta un fallimento
   identico per entrambi.

## Sensibilità del riferimento rurale

Run `data/reports/suhi-reference-sensitivity-20261212`, script
`reference_sensitivity.py`. Tutte le varianti sono **interne al comune**
e derivano dai raster QGIS originali con hash verificati:

| Variante | Definizione | Area (km²) |
|---|---|---:|
| `cropland` | WorldCover 40 | 49,02 |
| `cropland_500m` | WorldCover 40 e distanza dall'edificato ≥500 m | 2,82 |
| `adopted` | come sopra e quota DTM 230–270 m (riferimento adottato) | 2,77 |
| `nonurban_nonwater` | ogni classe tranne 50 (edificato) e 80 (acqua), come in letteratura | 364,11 |
| `nonurban_500m_230_270` | intermedia: come sopra, a ≥500 m dall'edificato e a quota 230–270 m | 3,63 |

Regole:

- **Aggregazione.** La regola resta quella adottata: pixel Landsat a 30 m
  puri all'80% e pixel validi che coprono ≥80% dell'area della maschera.
  Ogni variante è calcolata con media e con mediana pesate per area.
- **Controllo di ricostruzione.** La variante adottata ricostruita dai raster
  differisce dal riferimento ufficiale, basato sui poligoni, al massimo di
  0,008 °C (media 0,002 °C) sulle 33 scene.
- **Cosa cambia.** La componente A è indipendente dal riferimento: cambiano
  solo B, la SUHII urbana e il SUHI ricomposto. Il modello B (Ridge S2) viene
  riaddestrato per ogni variante, con i descrittori Sentinel-2 calcolati
  sulla maschera di quella variante.

| Variante | Statistica | Copertura max (senza nubi) | Scene | SUHII urbano estate (°C) | SUHII urbano primavera (°C) | Quota scene SUHII>0 | MAE B LOBO (°C) | MAE SUHI ricomposto per data (°C) |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| cropland | media/mediana | 0,768 | 0 | — | — | — | — | — |
| cropland_500m | media | 0,863 | 33 | −0,75 | 4,05 | 42% | 1,39 | 1,63 |
| cropland_500m | mediana | 0,863 | 33 | −1,39 | 4,94 | 42% | 1,75 | 1,88 |
| adopted | media | 0,872 | 33 | −0,84 | 4,03 | 42% | 1,41 | 1,64 |
| adopted | mediana | 0,872 | 33 | −1,42 | 4,93 | 42% | 1,76 | 1,88 |
| nonurban_nonwater | media | 0,974 | 32 | +7,11 | 5,34 | 100% | 0,18 | 1,12 |
| nonurban_nonwater | mediana | 0,974 | 32 | +7,86 | 5,57 | 100% | 0,11 | 1,15 |
| nonurban_500m_230_270 | media | 0,908 | 33 | +0,15 | 4,16 | 48% | 1,19 | 1,50 |
| nonurban_500m_230_270 | mediana | 0,908 | 33 | −0,67 | 4,88 | 42% | 1,51 | 1,71 |

"SUHII urbano" è la LST media del poligono urbano QGIS meno il riferimento;
"estate" va da giugno ad agosto, "primavera" da marzo a maggio.

Cosa emerge:

1. **Il segno estivo del SUHI dipende dal riferimento.**
   - Riferimento sui campi coltivati: d'estate la città risulta in media
     *più fresca* (−0,8 °C), perché i campi mietuti e secchi sono molto
     caldi.
   - Riferimento sull'intero territorio non urbano e non d'acqua: la città
     risulta *più calda* (+7,1 °C), sempre positiva.
   - In primavera, con i campi ancora verdi, le due definizioni concordano
     (+4 / +5 °C).
2. **Il filtro decisivo è la distanza di 500 m.** Il filtro di quota
   230–270 m cambia l'area da 2,82 a 2,77 km² e la SUHII di circa 0,1 °C.
3. **Media o mediana spostano il risultato di circa 0,6 °C.** La mediana
   rende la SUHII estiva più negativa per i riferimenti agricoli.
4. **`cropland` non è calcolabile con la regola adottata.** I campi sono
   molto frammentati: anche senza nubi i pixel puri all'80% coprono al
   massimo il 76,8% dell'area, sotto la soglia dell'80%. È un limite
   strutturale della regola, non della disponibilità di dati. Per
   includerla servirebbe una regola diversa (per esempio la copertura
   rispetto all'area dei soli pixel puri), da decidere.
5. **Un B più prevedibile non rende migliore un riferimento.** Con
   `nonurban_nonwater` il riferimento (364 km² su 386) coincide quasi con la
   mediana comunale, quindi B ≈ 0 è banale da prevedere e l'errore del SUHI
   ricomposto si riduce a quello di A. Questo non dice quale riferimento sia
   scientificamente più corretto. Quel riferimento include però boschi e
   rilievi fino a circa 1000 m: confonde l'effetto urbano con quello di
   quota e vegetazione.

6. **La variante intermedia resta vicina a quella agricola.** La maschera
   `nonurban_500m_230_270` (richiesta dal maintainer il 10 novembre 2026) è
   composta per il 76,3% da terreno agricolo, l'11,9% da alberi, l'11,4% da
   praterie e lo 0,4% da arbusti. Nella fascia di quota della città e
   lontano dall'edificato, il territorio è quasi tutto agricolo. La SUHII
   urbana estiva si sposta di circa 1 °C rispetto all'adottata (+0,15 contro
   −0,84 °C con la media) ma resta vicina allo zero. Le date di luglio e
   agosto restano negative.
7. **Il +7 °C del riferimento ampio viene da boschi e quota.** La maschera
   `nonurban_nonwater` è per il 68,7% boscata. Solo il 28,5% del territorio
   non urbano sta nella fascia 230–270 m e solo il 24,2% a ≥500 m
   dall'edificato. Quel riferimento confronta quindi la città soprattutto
   con i boschi collinari più alti: l'effetto città si somma agli effetti di
   quota e vegetazione.

**Conclusione per la tesi.** A parità di quota e lontano dall'edificato, il
territorio di riferimento di Arezzo è agricolo. Rispetto a questo territorio,
la SUHI urbana diurna è:

- **positiva in primavera**, circa +4/+5 °C con tutte le definizioni
  confrontabili;
- **vicina allo zero o negativa in piena estate**, da −1,4 a +0,2 °C secondo
  la variante e la statistica, perché i campi mietuti si scaldano più della
  città.

Il valore estivo fortemente positivo (+7/+8 °C) si ottiene solo
confrontando la città con boschi e rilievi.

**Decisione del maintainer (10 novembre 2026): resta il riferimento
adottato**, con la media pesata per area. Le altre varianti restano analisi
di sensibilità da riportare nella tesi.

## Limiti

- **Pochi dati di scena.** 33 date, concentrate tra aprile e ottobre 2026;
  l'inverno è quasi assente. Conclusioni valide soprattutto per il giorno
  nella stagione calda (passaggio Landsat verso le 11–12 ora locale).
- **Lieve ottimismo nella scelta dei modelli.** La stessa validazione
  incrociata stima e sceglie il migliore tra configurazioni fisse (3 per A,
  3 per B).
- **Associazioni, non causalità.** SHAP descrive il modello, non gli effetti
  di un intervento.
- **`solar_elevation` è costante entro una data.** In A modula l'ampiezza
  della scena, appresa su 33 date.
- **Mappa in-sample.** La mappa di `maps.png` è prodotta sulla stessa data
  usata per addestrare il modello finale: è illustrativa.
- **Dati di copertura non contemporanei.** WorldCover 2021 e il DTM sono
  precedenti alle osservazioni.
- **Variabili mancanti.** Edifici, impermeabilizzazione e precipitazioni.

## Riproduzione

Ambiente unico dei modelli (vedere [models/README.md](../README.md)):

```bash
python3.11 -m venv models/.venv
models/.venv/bin/python -m pip install -r models/requirements.txt
```

Pipeline, sempre su directory di output nuove:

```bash
models/.venv/bin/python -m models.ab.spatial_static --project-dir "<Vault>/UHAI/Arezzo" --output data/reports/suhi-a-static-NEW
models/.venv/bin/python -m models.ab.spatial_dataset --static data/reports/suhi-a-static-NEW --output data/reports/suhi-a-dataset-NEW
models/.venv/bin/python -m models.ab.spatial_train --dataset data/reports/suhi-a-dataset-NEW --output data/reports/suhi-a-model-NEW
models/.venv/bin/python -m models.ab.intensity_dataset --a-dataset data/reports/suhi-a-dataset-NEW --output data/reports/suhi-b-dataset-NEW
models/.venv/bin/python -m models.ab.intensity_train --b-dataset data/reports/suhi-b-dataset-NEW --a-model data/reports/suhi-a-model-NEW --direct-model data/reports/suhi-model-NEW --output data/reports/suhi-ab-model-NEW
models/.venv/bin/python -m models.ab.reference_sensitivity --project-dir "<Vault>/UHAI/Arezzo" --a-dataset data/reports/suhi-a-dataset-NEW --a-model data/reports/suhi-a-model-NEW --b-dataset data/reports/suhi-b-dataset-NEW --output data/reports/suhi-reference-sensitivity-NEW
models/.venv/bin/python -m unittest models.tests.test_spatial models.tests.test_intensity
```

Run correnti (tag `20261212`, ambiente unico `models/.venv`; riproducono
fino a 10⁻¹⁵ i run del 10–11 novembre 2026 con suffisso `-run02`, vedere
[RICALCOLO_20261212.md](../RICALCOLO_20261212.md)):

- `suhi-a-static-20261212`;
- `suhi-a-dataset-20261212`;
- `suhi-a-model-20261212`;
- `suhi-b-dataset-20261212`;
- `suhi-ab-model-20261212`;
- `suhi-reference-sensitivity-20261212` (circa 7 minuti).

La catena completa richiede circa 25 minuti, quasi tutti per aggregare
Sentinel-2. Ogni run salva policy, codice, hash, versioni, predizioni fuori
fold, SHAP e figure. Nessuna tabella o vista del database viene creata o
modificata.

## Covariate urbane ISPRA: ablazione (10 novembre 2026)

**Fonte.** ISPRA, *Carta nazionale del consumo di suolo*:
- edizione 2025, anno di riferimento 2025, file `SC_2025_RDN_v8.tif`;
- raster nazionale a 10 m in EPSG:7794 (RDN2008 / Italy zone), `uint8`,
  NoData 255;
- licenza CC BY 4.0 IT;
- scaricato dal sito ISPRA (`groupware.sinanet.isprambiente.it`) il 10
  novembre 2026, con autorizzazione del maintainer;
- conservato come originale in `Vault/UHAI/Arezzo/data/ispra/raw/`, SHA-256
  `0c1314d64db572ab4b0da4936b765c973b45adc9ce6cf0746c42ec5c4d07df28`.

**Classi.** Le classi seguono la legenda ufficiale
`Legenda_QGIS_2025_v8.qml`:

| Feature | Codici ISPRA |
|---|---|
| `consumed_soil` | 1, 11, 12, 111–118, 121–126 (consumo di suolo) |
| `buildings_share` | 111 (edifici, fabbricati) |
| `paved_share` | 112, 113, 116 (strade pavimentate, sede ferroviaria, altre aree pavimentate) |

**Calcolo delle frazioni.**
- Ogni frazione è calcolata sui pixel validi a 10 m della cella da 100 m,
  dopo una riproiezione esplicita da EPSG:7794 a EPSG:32632; si legge solo
  la finestra che copre la griglia.
- Si aggiunge il contesto a 300 e 900 m di suolo consumato ed edifici.
- Il codice 1 (consumo non sottoclassificato) conta come consumato ma non
  come pavimentato.
- I codici 2 e 201–206 contano come non consumati.
- Le covariate di base restano identiche (`suhi-a-static-ispra-20261212`).
- Valori ottenuti: suolo consumato 8,6% nel comune e 56% nel poligono
  urbano; edifici 21% nel poligono urbano.

**Ablazione** (`spatial_ablation.py`, run
`suhi-a-ablation-ispra-20261212`). Confronta `base` e `ispra` sulle stesse
1.187.114 righe, con la stessa CV diagonale, lo stesso sottocampione di
training per fold e gli stessi iperparametri:

| Modello | MAE per data, base | MAE per data, ISPRA | Differenza (IC 95%) | Differenza nelle celle urbane (IC 95%) |
|---|---:|---:|---:|---:|
| Ridge | 1,369 | 1,373 | +0,004 [−0,003, +0,012] | +0,023 [−0,049, +0,107] |
| Random Forest | 1,145 | 1,147 | +0,002 [−0,001, +0,007] | −0,005 [−0,025, +0,016] |
| XGBoost | 1,227 | 1,228 | +0,001 [−0,007, +0,008] | +0,003 [−0,031, +0,034] |

Valori in °C; intervalli con bootstrap a blocchi di 8 giorni.

**Esito: nessun miglioramento misurabile.** Tutte le differenze sono
inferiori a 0,03 °C e gli intervalli contengono lo zero. Con SHAP il gruppo
ISPRA pesa 0,10 °C su tutte le celle e 0,23 °C su quelle urbane, contro
3,47 °C della vegetazione nelle celle urbane.

**Interpretazione.** L'informazione su edificato e superfici impermeabili è
già contenuta, alla scala di 100 m, nei predittori esistenti: NDBI e
luminosità ottica di Sentinel-2, frazioni WorldCover e loro contesto.

**Decisione.** Il modello di riferimento resta `base`; le mappe del Web GIS
e la componente B non cambiano. È un risultato da riportare nella tesi:
l'aggiunta di dati urbanistici dedicati non spiega varianza ulteriore
dell'anomalia LST diurna. Resta aperta l'altezza degli edifici e degli alberi
(LiDAR), che nessuno dei predittori attuali descrive.

## Altezze dal DSM 2021: ablazione (11 novembre 2026)

**Fonte.** Regione Toscana, DSM 2021 da autocorrelazione di immagini:
- 1 m, volo dal 20/7/2021 al 21/8/2021, licenza CC BY 4.0, titolarità della
  Regione Toscana; citazione: "Fonte dei dati: Regione Toscana – DSM 2021";
- 74 fogli `DSM_<elemento>.zip` (1,58 GB) scaricati l'11 novembre 2026, con
  autorizzazione del maintainer, dal link indicato nella scheda ufficiale di
  ogni foglio (`.../geoscopio/download/altimetria/DSM_autocorrelazione_2021/`);
- il foglio 299024 risponde 404;
- originali in `Vault/UHAI/Arezzo/data/dsm2021/raw/`; SHA-256 e URL in
  `data/dsm2021/download_manifest.json`.

Durante la lavorazione 9 zip sono spariti dalla cartella sincronizzata con
Google Drive. Sono stati riscaricati e coincidono byte per byte (stesso
SHA-256).

Non usato: il LiDAR 2019–2021, che è "solo per enti pubblici".

**CRS.** Gli ASCII grid non hanno `.prj`. Metadati e quadro di unione
dichiarano RDN2008 / UTM 32N (EPSG:6707): ogni foglio viene controllato
contro il quadro di unione (angolo di origine entro 1 m, griglia contenuta
nel riquadro; 3 fogli di confine con l'Umbria sono più piccoli del riquadro).

**Calcolo (`heights.py`).**
- Altezza sopra il terreno = DSM − DTM a 10 m, interpolato bilinearmente
  sul foglio.
- Edifici dalla classe ISPRA 111, alberi dalla classe WorldCover 10, con
  ricampionamento nearest.
- Feature per cella:
  - `surface_height`: altezza media sopra il terreno;
  - `building_volume` e `tree_volume`: m³ per m² di cella, somma delle
    altezze positive;
  - contesto a 300 e 900 m dei due volumi.
- Una cella riceve un valore solo se ha almeno l'80% di pixel DSM validi;
  oggi tutte le 38.479 celle ne hanno uno.
- Le trasformazioni EPSG:7794/3003 → 6707 → 32632 sono esplicite.

**Plausibilità** (run `suhi-a-static-heights-20261212`; le covariate precedenti
restano identiche):
- altezza implicita degli edifici, nelle celle con più del 20% di edifici:
  mediana 6,3 m, 90° percentile 11,6 m;
- alberi nelle celle boscose: mediana 7,5 m;
- campi: circa 0 m (mediana −0,18 m, 5°–95° percentile −2,0 / +2,3 m).

Il DSM è fotogrammetrico e il DTM ha passo 10 m: le altezze dei singoli
pixel hanno un errore dell'ordine di 1–2 m, ridotto dalla media su 100 m.

**Ablazione** (run `suhi-a-ablation-heights-20261212`): stesse 1.187.114 righe
e stessa CV dell'ablazione ISPRA.

| Modello | MAE per data, base | MAE per data, altezze | Differenza (IC 95%) | Differenza nelle celle urbane (IC 95%) |
|---|---:|---:|---:|---:|
| Ridge | 1,369 | 1,356 | −0,014 [−0,032, +0,005] | −0,008 [−0,044, +0,029] |
| Random Forest | 1,145 | 1,143 | −0,002 [−0,014, +0,009] | −0,003 [−0,021, +0,014] |
| XGBoost | 1,227 | 1,209 | −0,018 [−0,031, −0,004] | −0,019 [−0,044, +0,007] |

Valori in °C.

**Esito.**
- **XGBoost** migliora in modo statisticamente distinguibile da zero ma
  piccolo, circa l'1,5%.
- **Random Forest**, il modello migliore, non cambia.
- **Celle urbane:** nessuna differenza distinguibile da zero.

**SHAP.**
- Il gruppo "altezze" pesa 1,06 °C (1,39 °C nelle celle urbane), ma quasi
  tutto viene dal volume arboreo di contesto (`tree_volume_ctx900` 0,62,
  `tree_volume_ctx300` 0,43). Il peso della vegetazione scende in parallelo
  da 2,35 a 1,57 °C.
- Il volume edificato pesa al massimo 0,04 °C.

**Interpretazione.** Il volume arboreo è una descrizione tridimensionale
della stessa vegetazione già rappresentata da copertura arborea e NDVI: il
modello la preferisce, ma l'informazione aggiunta è minima. L'altezza degli
edifici, a 100 m e di giorno, non spiega l'anomalia LST oltre a quanto già
spiegano gli altri predittori.

**Decisione.** Il modello di riferimento resta `base`. Il risultato da
riportare nella tesi: né l'impermeabilizzazione né le altezze di edifici e
alberi migliorano sensibilmente il modello, perché a questa scala la
vegetazione del vicinato e il terreno spiegano già la variabilità spaziale.

## Mappe per il Web GIS

`export_maps.py` esporta, per ognuna delle 33 date, 12 mappe in file JSON
(run `data/reports/suhi-maps-20261212`, circa 60 MB, circa 5 minuti):

- **Osservato e derivato.** LST, A osservato e SUHI osservato.
- **Modello.** A previsto e SUHI previsto (A previsto + B previsto).
- **Spiegazione.** 7 mappe SHAP per gruppo di feature.

Come sono prodotte le mappe di modello:

- **Cross-fitting temporale.** Ogni data è prevista e spiegata da un modello
  XGBoost addestrato senza il suo fold temporale e con un embargo di 24 ore.
  Gli stessi luoghi in altre date sono stati visti in training: le mappe sono
  "a data esclusa", non spazialmente indipendenti.
- **Errore.** Il MAE medio di A così ottenuto è 1,18 °C.
- **Scelta di XGBoost.** Si usa XGBoost, non Random Forest (il migliore in
  CV), perché i valori SHAP esatti si sommano esattamente alla previsione
  mostrata.
- **B.** È la previsione leave-one-block-out del Ridge S2.

Il backend legge l'export tramite `UHAI_SUHI_MAPS_DIR` (vedere
`backend/README.md`).

```bash
models/.venv/bin/python -m models.ab.export_maps --a-dataset data/reports/suhi-a-dataset-20261212 --b-dataset data/reports/suhi-b-dataset-20261212 --ab-model data/reports/suhi-ab-model-20261212 --output data/reports/suhi-maps-NEW
```

## Pacchetto dei risultati per la tesi

`models/thesis/pack_exploratory.py` raccoglie in una sola cartella figure (PNG a 300 dpi e
PDF) e tabelle (CSV e Markdown) con etichette e didascalie in italiano.
Legge solo i run definitivi, ne verifica gli hash e rifiuta quelli marcati
`INVALIDATO.md`. Non ricalcola nulla e scrive un indice (`INDICE.md`) con
didascalie e run sorgenti di ogni elemento.

```bash
models/.venv/bin/python -m models.thesis.pack_exploratory --tag TAG --output data/reports/tesi-esplorative-NEW
```

Run corrente: `data/reports/tesi-esplorative-20261212`, con 9 figure e
7 tabelle:

- **Figure:**
  1. disponibilità delle scene;
  2. scomposizione A + B;
  3. errore di A;
  4. interpretazione SHAP;
  5. componente B;
  6. confronto con il modello diretto;
  7. sensibilità del riferimento rurale;
  8. ablazioni;
  9. mappe del modello.
- **Tabelle:**
  1. componente A;
  2. importanza dei gruppi;
  3. componente B;
  4. ricomposizione e confronto;
  5. sensibilità;
  6. ablazioni;
  7. dati e fonti.

## Prossimi passi possibili

1. **Precipitazioni.** Acquisirle (per esempio SIR B13011) e verificare se
   spiegano casi come il 4 giugno.
2. **Piattaforma.** Le mappe dei giorni senza Landsat sono oggi prodotte dal
   modello principale M1 ([lst_fusion/](../lst_fusion/README.md)); queste
   mappe A + B restano limitate alle 33 date della coorte.
