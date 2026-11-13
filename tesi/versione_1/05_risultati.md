# 5. Risultati

Tutti gli errori di questo capitolo sono calcolati fuori fold, cioè su date (e, per la componente A, luoghi) che il modello non ha visto in addestramento.

## 5.1 Componente spaziale A

La tabella 3 riporta l'errore dei tre modelli su 239.490 celle-data e 33 date. Tutti superano di molto l'anomalia zero, che prevede per ogni cella la mediana comunale. Il migliore è il Random Forest: MAE per data di 1,15 °C contro 3,70 °C dell'anomalia zero, con R² di 0,895. XGBoost (1,23 °C) e Ridge (1,37 °C) seguono.

*Tabella 3. Componente A: validazione incrociata spazio-temporale (5 fold diagonali, blocchi di 8 giorni e 3 km, buffer 500 m, embargo 24 h; iperparametri fissati a priori).*

| Modello | MAE (°C) | MAE per data (°C) | RMSE (°C) | R² | R² mediano per data | MAE celle urbane (°C) |
|---|---|---|---|---|---|---|
| Anomalia zero | 3,74 | 3,70 | 4,53 | −0,004 | −0,016 | — |
| Ridge | 1,36 | 1,37 | 1,75 | 0,849 | 0,876 | 1,57 |
| Random Forest | 1,15 | 1,15 | 1,47 | 0,895 | 0,872 | 1,17 |
| XGBoost | 1,24 | 1,23 | 1,57 | 0,879 | 0,871 | 1,42 |

L'errore del Random Forest è stabile: va da 0,66 a 1,88 °C a seconda della data, senza date anomale. Sulle celle urbane resta simile alla media (1,17 °C), mentre XGBoost e Ridge vi peggiorano. Per classe dominante di copertura l'errore è di 1,08 °C nelle celle boscate, 1,31 °C in quelle edificate e 1,37 °C in quelle agricole.

## 5.2 Intensità di scena B

Il modello primario, Ridge sui descrittori Sentinel-2 e di fase, stima B con un MAE di 1,31 °C (R² 0,787) sulle 33 scene, contro 3,44 °C della media di addestramento e 1,77 °C della regressione sul solo contrasto NDVI. Aggiungere temperatura e umidità delle stazioni urbane non migliora la stima: sulle 30 scene in cui il meteo è disponibile il MAE passa da 1,30 a 1,34 °C.

**[FIGURA 3 — pacchetto: `figura_05_componente_b.png`]**

*Figura 3. Intensità di scena B = mediana comunale − riferimento rurale. A sinistra B osservato e previsto (Ridge S2, leave-one-block-out con blocchi di 8 giorni ed embargo di 24 h); a destra B osservato in funzione dell'NDVI medio del riferimento rurale.*

La figura 3 mostra che B è quasi sempre negativo: la mediana del comune è più fredda del riferimento rurale. Vale circa 0 °C a marzo–aprile e scende fino a −11 °C ad agosto. B segue lo stato dei campi di riferimento (correlazione 0,85 con il loro NDVI): dopo la mietitura il suolo secco e scoperto si scalda più del resto del comune.

Il caso peggiore è il 4 giugno 2026: B osservato +1,17 °C, previsto −4,92 °C. Quel giorno il riferimento rurale era insolitamente fresco (27,3 °C, contro 31–35 °C delle date vicine). Un composito di ±15 giorni, senza dati di pioggia o irrigazione, non può cogliere un cambiamento così rapido.

## 5.3 SUHI ricomposta

Sommando le due stime, la SUHI ha un MAE per data di 1,60 °C (tabella 4). Le righe con una componente osservata isolano le due fonti d'errore: con B esatto il MAE scende a 1,15 °C, con A esatto a 1,31 °C. Le due componenti contribuiscono quindi all'errore in misura simile. Usare per B la sola media di addestramento porta il MAE a 3,78 °C: la stima della componente di scena è indispensabile.

*Tabella 4. SUHI ricomposta e confronto con il modello diretto. Le righe con A o B osservati isolano le fonti d'errore; il confronto usa le stesse 20.027 celle e 6 date, con target identici.*

| Variante | Righe | MAE (°C) | MAE per data (°C) | MAE urbano (°C) |
|---|---|---|---|---|
| A previsto + B previsto | 239.490 | 1,62 | 1,60 | 1,69 |
| A previsto + B medio | 239.490 | 3,79 | 3,78 | 3,74 |
| A previsto + B osservato | 239.490 | 1,15 | 1,15 | 1,17 |
| A osservato + B previsto | 239.490 | 1,32 | 1,31 | 1,36 |
| SUHI = 0 | 239.490 | 6,27 | 6,19 | 2,75 |
| Modello diretto (stesse celle) | 20.027 | 1,99 | 2,09 | 3,12 |
| A + B (stesse celle) | 20.027 | 1,48 | 1,62 | 1,66 |

## 5.4 Confronto con il modello diretto

Sulle stesse 20.027 celle e 6 date di test del modello diretto, A + B riduce il MAE per data da 2,09 a 1,62 °C e quello sulle celle urbane da 3,12 a 1,66 °C. Il miglioramento riguarda cinque date su sei; il 4 giugno entrambi i modelli sbagliano di 5,31 °C.

Questo confronto va letto con quattro cautele:

1. **Non è una prova su dati mai visti.** Le date di test del modello diretto erano già state esaminate, e quella diagnosi ha motivato la scomposizione.
2. **I due modelli usano informazioni diverse.** Il composito Sentinel-2 di A + B comprende immagini successive alla scena, mentre il modello diretto usava solo dati precedenti all'acquisizione.
3. **I due modelli hanno imparato da quantità di dati diverse.** Il modello diretto era addestrato su 16 date con un'unica suddivisione; A + B, in validazione incrociata, su circa quattro quinti delle 33 date in ogni fold. Con così poche scene la quantità di dati conta: il confronto non separa l'effetto della scomposizione da quello di un addestramento più ampio.
4. **Il campione è piccolo:** sei date, una delle quali è un fallimento identico per entrambi.

Il risultato indica che separare la componente spaziale da quella di scena è una scelta utile, ma non dimostra la superiorità di A + B in previsione operativa.
