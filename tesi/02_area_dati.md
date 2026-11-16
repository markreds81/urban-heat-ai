# 2. Area di studio e dati

## 2.1 Il Comune di Arezzo e la griglia di analisi

L'area di studio è il Comune di Arezzo, in Toscana: un territorio eterogeneo di circa 386 km², con la città, ampie superfici agricole e rilievi boscati fino a circa 1000 m. Il poligono urbano tracciato in QGIS misura 19,45 km². Lo studio è limitato al confine comunale, compreso il riferimento rurale usato per la SUHI.

Tutte le analisi usano una griglia fissa di 38.479 celle da 100 m in EPSG:32632 (UTM 32N), formata dalle celle il cui centro cade nel comune. La cella da 100 m è l'unità di osservazione del modello: ogni riga del dataset è una coppia cella-data. La tabella 1 riassume i dati usati.

*Tabella 1. Dati e fonti. — tabelle/tabella_01_dati_fonti.md*

| Dato | Uso | Risoluzione | Periodo | Licenza |
|---|---|---|---|---|
| Landsat 8/9 C2 L2 ST | Target (LST) | 30 m (termico 100 m) | ott 2025 – ott 2026 | USGS, pubblico dominio |
| Sentinel-3 SLSTR L2 LST | Ingresso termico | circa 1 km | ott 2025 – ott 2026 | Copernicus, libera |
| Sentinel-2 L2A | Indici spettrali | 10/20 m | ott 2025 – ott 2026 | Copernicus, libera |
| ESA WorldCover 2021 v200 | Copertura del suolo, riferimento rurale | 10 m | 2021 | CC BY 4.0 |
| DTM Regione Toscana | Quota, pendenza, esposizione | 10 m | — | CC BY 3.0 IT |
| ISPRA consumo di suolo; DSM 2021 | Solo analisi esplorative | 10 m; 1 m | 2025; 2021 | CC BY 4.0 IT; CC BY 4.0 |
| Stazioni ITIS, SkyTel, AirQino, SIR | Nessuno nel modello principale | puntuale | vari | fornitori |

## 2.2 Dati satellitari

**Landsat 8/9: il target.** La LST da stimare proviene dal prodotto Landsat 8/9 Collection 2 Level-2 Surface Temperature (EROS Center, 2020). Sigeo ha consegnato 96 scene, da ottobre 2025 a ottobre 2026, con la temperatura in °C, l'incertezza dichiarata per pixel (`ST_QA`) e i flag di qualità (`QA_PIXEL`). I pixel sono spaziati di 30 m, ma la risoluzione nominale del sensore termico è di 100 m: da qui la scelta delle celle da 100 m. Le scene arrivano in EPSG:32632 o EPSG:32633, secondo l'orbita, e sono riproiettate esplicitamente.

L'etichetta di ogni cella è la media d'area della LST dei pixel Landsat chiari (senza nubi, cirri, ombre, neve o acqua) con incertezza ≤3 K, purché coprano almeno l'80% della cella. Le celle che non rispettano queste regole restano senza etichetta: non vengono mai riempite.

**Sentinel-3 SLSTR: l'ingresso termico.** La LST grossolana proviene dal prodotto Sentinel-3 SLSTR Level-2 LST, consegnato da Sigeo per lo stesso periodo in 1.305 granuli (strisciate) dei satelliti Sentinel-3A e 3B. I pixel hanno una risoluzione di circa 1 km. Il prodotto non è su una griglia regolare: la consegna contiene, per ogni pixel, solo la posizione del centro in coordinate geografiche (EPSG:4326), oltre a temperatura, incertezza e flag di qualità. Non contiene l'impronta al suolo del pixel; inoltre è ritagliata sul territorio comunale, per cui contiene solo i centri che cadono nel comune.

Uso solo i pixel diurni che superano tutti i controlli di qualità del prodotto (terra, nessuna nube, nessun valore mancante o duplicato) con incertezza ≤3 K. La regola è la stessa dell'analisi di copertura termica svolta all'inizio del progetto. Il paragrafo 4.2 descrive come ogni cella da 100 m riceve il valore di un pixel Sentinel-3.

**Sentinel-2: lo stato della superficie.** Le immagini ottiche provengono da Sentinel-2 Level-2A (224 acquisizioni nello stesso periodo). Uso le bande B03, B04 e B08 a 10 m e B11 e B12 a 20 m, già calibrate in riflettanza, e la classificazione della scena (SCL) per selezionare i pixel chiari. Per ogni data Landsat costruisco un composito mediano delle acquisizioni chiare entro ±15 giorni (paragrafo 4.3).

## 2.3 Covariate territoriali

La copertura del suolo proviene da ESA WorldCover 2021 v200 a 10 m (Zanaga et al., 2022). Serve sia come predittore (*feature*) sia per costruire il riferimento rurale. Quota, pendenza ed esposizione derivano dal DTM a 10 m della Regione Toscana. Entrambi i dati, preparati nel progetto QGIS, sono precedenti alle osservazioni termiche.

Nelle analisi esplorative del capitolo 7 ho provato due fonti urbanistiche aggiuntive: la carta nazionale del consumo di suolo 2025 di ISPRA, a 10 m, e il DSM 2021 fotogrammetrico della Regione Toscana, a 1 m (Fonte dei dati: Regione Toscana – DSM 2021), di cui ho usato 74 fogli. Il LiDAR regionale non è stato usato, perché riservato agli enti pubblici. Nessuna delle due fonti ha migliorato i modelli, e nessuna entra nel modello principale.

## 2.4 Stazioni meteorologiche: perché restano fuori dal modello

Il database contiene temperatura dell'aria e umidità di quattro reti: ITIS (una stazione), SkyTel (due), AirQino (undici) e la rete regionale SIR. Misurano la temperatura dell'aria, non la LST, e il modello principale non le usa. Compaiono solo nelle analisi esplorative del capitolo 7: il primo modello diretto usava una stazione urbana come predittore, e un'analisi di ablazione (*ablation study*), cioè un confronto del modello con e senza un gruppo di predittori, verificava se temperatura e umidità di ITIS e SkyTel migliorassero la stima della componente di scena.

Le reti non sono state usate più ampiamente per due motivi. Il primo riguarda la copertura: AirQino è la rete più capillare dell'area urbana, ma è attiva solo da giugno 2026; SIR è una rete regionale, che fornisce un contesto territoriale, mentre AirQino, ITIS e SkyTel coprono l'area urbana di studio.

Il secondo motivo riguarda la confrontabilità. Ogni misura ha un proprio contesto, cioè il modo in cui è stata rilevata: i sensori AirQino sono a circa 4 m dal suolo, quelli SIR a 2 m, mentre per ITIS e SkyTel l'altezza non è nota; anche strumenti e collocazione differiscono. Vicino al suolo, nelle ore di sole in cui passano i satelliti, la temperatura dell'aria varia sensibilmente con l'altezza. Unire reti con contesti diversi, o interpolarle su una griglia continua, trasformerebbe differenze di installazione in false differenze tra luoghi; con poche stazioni, inoltre, il campo interpolato dipenderebbe più dalla posizione dei sensori che dal territorio. Per questo le reti con contesti diversi non vengono mai unite, e nessun valore meteorologico viene interpolato.

## 2.5 Disponibilità dei dati

Le nubi determinano quanti dati sono davvero utilizzabili, e la loro distribuzione nel tempo condiziona tutto il disegno sperimentale (figura 1 e tabella 2).

**[FIGURA 1 — figure/figura_01_disponibilita.png]**

*Figura 1. In alto, frazione delle celle comunali con LST valida nelle 96 scene Landsat 8/9 (ottobre 2025 – ottobre 2026): 33 formano la coorte di addestramento e validazione, 16 il test esterno. In basso, i 179 giorni senza Landsat utilizzabile in cui Sentinel-3 copre almeno l'80% delle celle comunali, per mese.*

*Tabella 2. Disponibilità dei dati. — tabelle/tabella_02_disponibilita.md*

| Voce | Valore |
|---|---|
| Scene Landsat consegnate | 96 |
| Scene della coorte (≥80% delle celle comunali valide) | 33 |
| Coppie cella-data della coorte con Sentinel-3 | 1.176.628 |
| Scene del test esterno | 16 |
| Celle del test esterno | 200.800 |
| Giorni con almeno un'osservazione Sentinel-3 valida | 325 |
| Giorni mappabili senza Landsat utilizzabile (≥80% delle celle) | 179 |

I dati si dividono in tre insiemi, con ruoli diversi:

- **La coorte.** Solo 33 scene su 96 hanno almeno l'80% delle celle comunali con LST valida. Sono le date limpide su cui i modelli vengono addestrati e validati. Trenta cadono tra aprile e ottobre 2026; l'inverno è rappresentato solo dal 21 febbraio 2026, e nessuna data cade tra novembre 2025 e gennaio 2026. Tutte le 33 date hanno un'acquisizione Sentinel-3 valida entro un'ora, che copre almeno il 91% delle celle comunali.
- **Il test esterno.** Tra le scene escluse dalla coorte, 16 sono parzialmente nuvolose ma hanno abbastanza celle valide, un'acquisizione Sentinel-3 che copre almeno l'80% del comune e nessun legame con i dati di addestramento (paragrafo 4.6). Contengono 200.800 celle e non sono mai state usate da alcun modello. Cinque cadono tra novembre e febbraio.
- **I giorni da mappare.** In 179 giorni senza una scena Landsat utilizzabile, Sentinel-3 copre almeno l'80% delle celle comunali: è la stima di fattibilità, senza vincoli sull'ora del giorno. Applicando anche il vincolo temporale del modello (±60 minuti dall'ora nominale del passaggio Landsat, paragrafo 4.2) restano 172 giorni, le mappe effettivamente pubblicate nella piattaforma (capitolo 8). Sono distribuiti in tutti i mesi, compresi giorni tra novembre e febbraio.

Lo squilibrio stagionale è il limite principale dei dati: i modelli imparano quasi solo da date primaverili, estive e autunnali, mentre i giorni da mappare comprendono anche l'inverno. Il test esterno, che include quattro scene invernali, permette di misurarne in parte l'effetto.
