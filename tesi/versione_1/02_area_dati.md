# 2. Area di studio e dati

## 2.1 Il Comune di Arezzo

L'area di studio è il Comune di Arezzo, in Toscana (circa 386 km²): un territorio eterogeneo, con la città, ampie superfici agricole e rilievi boscati fino a circa 1000 m. Il poligono urbano tracciato in QGIS misura 19,45 km². Sia lo studio sia il riferimento rurale sono limitati al confine comunale. Le analisi usano una griglia fissa di 38.479 celle da 100 m in EPSG:32632 (UTM 32N), con il centro nel comune.

## 2.2 Dati satellitari

La LST proviene dal prodotto Landsat 8/9 Collection 2 Level-2 Surface Temperature (EROS Center, 2020). Sigeo ha consegnato 96 scene, da ottobre 2025 a ottobre 2026, con temperatura in °C, incertezza dichiarata (`ST_QA`) e flag di qualità (`QA_PIXEL`). I pixel sono spaziati di 30 m, ma la risoluzione nominale del sensore termico è di 100 m: da qui le celle da 100 m del modello. Le scene arrivano in EPSG:32632 o EPSG:32633, secondo l'orbita, e sono riproiettate esplicitamente.

Le nubi limitano molto i dati utili: solo 33 scene su 96 hanno almeno l'80% delle celle comunali con LST valida, 30 delle quali tra aprile e ottobre 2026, e nessuna tra novembre 2025 e gennaio 2026 (figura 1).

**[FIGURA 1 — pacchetto: `figura_01_disponibilita_scene.png`]**

*Figura 1. Scene Landsat 8/9 consegnate (ottobre 2025 – ottobre 2026) e usate dal modello: 33 su 96 hanno almeno l'80% delle celle comunali con LST valida (QA clear, incertezza ≤3 K, supporto ≥80% della cella da 100 m).*

Le immagini ottiche provengono da Sentinel-2 Level-2A (224 acquisizioni nello stesso periodo). Uso le bande B03, B04 e B08 a 10 m e B11 e B12 a 20 m, già calibrate in riflettanza, e la classificazione della scena (SCL) per selezionare i pixel chiari. Sigeo ha consegnato anche osservazioni termiche Sentinel-3 SLSTR, usate solo dal primo modello diretto (paragrafo 4.2).

## 2.3 Dati territoriali

La copertura del suolo proviene da ESA WorldCover 2021 v200 a 10 m (Zanaga et al., 2022). Serve sia come predittore sia per costruire il riferimento rurale. Quota, pendenza ed esposizione derivano dal DTM a 10 m della Regione Toscana. Entrambi i dati, preparati nel progetto QGIS, sono precedenti alle osservazioni termiche.

Per le analisi di ablazione ho aggiunto due fonti urbanistiche. La prima è la carta nazionale del consumo di suolo 2025 di ISPRA, a 10 m. La seconda è il DSM 2021 fotogrammetrico della Regione Toscana, a 1 m (Fonte dei dati: Regione Toscana – DSM 2021), di cui ho usato 74 fogli. Il LiDAR regionale non è stato usato, perché riservato agli enti pubblici.

## 2.4 Stazioni meteorologiche

Il database contiene temperatura dell'aria e umidità di quattro reti: ITIS (una stazione), SkyTel (due), AirQino (undici) e la rete regionale SIR. Sono misure di temperatura dell'aria, non di LST, e nel modello entrano solo in un'analisi di ablazione della componente di scena (paragrafi 4.4 e 5.2), che usa le sole stazioni ITIS e SkyTel.

Le altre due reti sono escluse per motivi diversi. AirQino è la rete più capillare dell'area urbana, ma è attiva solo da giugno 2026 e copre quindi soltanto le scene estive: includerla avrebbe ridotto l'ablazione a un campione più piccolo e quasi solo estivo, non confrontabile con le altre scene. SIR è invece una rete regionale: fornisce un contesto territoriale, mentre AirQino, ITIS e SkyTel coprono l'area urbana di studio.

Le reti, inoltre, non sono direttamente confrontabili. Ogni misura ha un proprio contesto, cioè il modo in cui è stata rilevata: i sensori AirQino sono a circa 4 m dal suolo, quelli SIR a 2 m, mentre per ITIS e SkyTel l'altezza non è nota; anche strumenti e collocazione differiscono. Vicino al suolo, nelle ore di sole in cui passa Landsat, la temperatura dell'aria varia sensibilmente con l'altezza. Unire reti con contesti diversi, o interpolarle su una griglia continua, trasformerebbe differenze di installazione in false differenze tra luoghi; con poche stazioni, inoltre, il campo interpolato dipenderebbe più dalla posizione dei sensori che dal territorio. Per questo l'ablazione combina solo ITIS e SkyTel, che condividono lo stesso contesto dichiarato (misure istantanee ad altezza non nota), e nessun valore meteorologico viene interpolato.

La tabella 1 riassume dati, usi e licenze.

*Tabella 1. Dati e fonti.*

| Dato | Uso | Risoluzione | Periodo | Licenza |
|---|---|---|---|---|
| Landsat 8/9 C2 L2 ST | LST, target | 30 m (termico 100 m) | ott 2025 – ott 2026 | USGS, pubblico dominio |
| Sentinel-2 L2A | Indici spettrali, componente B | 10/20 m | ott 2025 – ott 2026 | Copernicus, libera |
| ESA WorldCover 2021 v200 | Copertura del suolo, riferimento rurale | 10 m | 2021 | CC BY 4.0 |
| DTM Regione Toscana | Quota, pendenza, esposizione | 10 m | — | CC BY 3.0 IT |
| ISPRA consumo di suolo | Ablazione | 10 m | 2025 | CC BY 4.0 IT |
| Regione Toscana DSM 2021 | Ablazione (altezze) | 1 m | lug–ago 2021 | CC BY 4.0 |
| Stazioni ITIS, SkyTel | Ablazione di B (meteo) | puntuale | vari | fornitori |
