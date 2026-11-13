# 6. Interpretazione e sensibilità

## 6.1 Che cosa spiega la componente A

La figura 4 riassume i valori SHAP del modello XGBoost. La vegetazione è di gran lunga il gruppo più importante: 2,41 °C di contributo medio su tutte le celle e 3,51 °C nel poligono urbano. Seguono terreno (0,93 °C), geometria solare (0,66 °C) ed edificato (0,62 °C); nelle celle urbane edificato e terreno pesano allo stesso modo (0,97 °C). Acqua e classi agricole contano poco.

**[FIGURA 4 — pacchetto: `figura_04_interpretazione.png`]**

*Figura 4. Contributo dei predittori alla componente A: valori SHAP esatti (TreeSHAP) del modello XGBoost finale su 26.400 celle-data campionate in modo uniforme per data, per gruppo (a sinistra) e per singolo predittore (a destra). Sono associazioni descritte dal modello, non effetti causali.*

I predittori principali sono la copertura arborea entro 900 m (`tree_ctx900`), la quota (`elevation`), l'NDVI entro 300 m (`ndvi_ctx300`) e la copertura arborea entro 300 m (`tree_ctx300`): conta la vegetazione del vicinato più di quella della singola cella. L'importanza per permutazione, che non può misurare i predittori costanti entro una data come la geometria solare, conferma l'ordine degli altri gruppi: permutare la vegetazione aumenta l'errore del Random Forest di 1,82 °C, l'edificato di 0,38 °C. L'elevazione solare, costante entro una data, modula l'ampiezza dell'anomalia di ciascuna scena.

Questi valori descrivono come il modello usa i predittori, non l'effetto di un intervento: non dicono, per esempio, di quanto si raffredderebbe un quartiere piantando alberi.

## 6.2 Sensibilità al riferimento rurale

La componente A non dipende dal riferimento rurale, B sì. Ho quindi ricalcolato la SUHI con varianti del riferimento, tutte interne al comune, riaddestrando ogni volta il modello di B (figura 5 e tabella 5).

**[FIGURA 5 — pacchetto: `figura_07_sensibilita_riferimento.png`]**

*Figura 5. SUHI del poligono urbano (LST media del poligono meno il riferimento rurale, media pesata per area) per varianti del riferimento interne al comune. In estate il segno dipende dal tipo di superficie usata come riferimento.*

*Tabella 5. Sensibilità del riferimento rurale (media pesata per area). SUHII: LST media del poligono urbano meno il riferimento; estate giugno–agosto, primavera marzo–maggio.*

| Variante | Area (km²) | SUHII estate (°C) | SUHII primavera (°C) | MAE SUHI per data (°C) |
|---|---|---|---|---|
| Adottato (campi ≥500 m, 230–270 m) | 2,77 | −0,84 | +4,03 | 1,64 |
| Campi ≥500 m dall'edificato | 2,82 | −0,75 | +4,05 | 1,63 |
| Intermedio (non urbano, ≥500 m, 230–270 m) | 3,63 | +0,15 | +4,16 | 1,50 |
| Non urbano e non acqua | 364,11 | +7,11 | +5,34 | 1,12 |

In primavera, con i campi ancora verdi, tutte le varianti concordano: la città è più calda di 4–5 °C. In estate il segno cambia. Rispetto ai campi la città è in media più fresca (−0,84 °C), perché i campi mietuti e secchi si scaldano molto. Rispetto all'intero territorio non urbano è più calda di 7,11 °C. Quel riferimento, però, è boscato per il 68,7% e comprende rilievi fino a circa 1000 m: confronta la città soprattutto con boschi collinari, sommando l'effetto urbano a quelli di quota e vegetazione. La variante intermedia, nella stessa fascia di quota e lontana dall'edificato, è agricola per il 76% e resta vicina allo zero (+0,15 °C).

Il filtro decisivo è la distanza di 500 m dall'edificato; quello di quota sposta la SUHI di circa 0,1 °C. Usare la mediana invece della media sposta i valori di circa 0,6 °C. L'errore minore del riferimento ampio non lo rende migliore: coincidendo quasi con il comune, rende B prossimo a zero e banale da stimare. Ho quindi mantenuto il riferimento adottato, riportando le altre varianti come analisi di sensibilità.

## 6.3 Dati urbanistici aggiuntivi

Ho verificato se dati urbanistici dedicati migliorino la componente A: le frazioni di suolo consumato, edifici e superfici pavimentate di ISPRA, e le altezze di edifici e alberi dal DSM 2021. Il confronto usa le stesse righe e la stessa validazione (tabella 6).

*Tabella 6. Variazione del MAE per data di A aggiungendo i dati urbanistici (°C; valori negativi = miglioramento; intervalli bootstrap a blocchi di 8 giorni).*

| Aggiunta | Modello | Differenza [IC 95%] | Celle urbane [IC 95%] |
|---|---|---|---|
| Consumo di suolo ISPRA | Random Forest | +0,002 [−0,001, +0,007] | −0,005 [−0,025, +0,016] |
| Consumo di suolo ISPRA | XGBoost | +0,001 [−0,007, +0,008] | +0,003 [−0,031, +0,034] |
| Altezze DSM 2021 | Random Forest | −0,002 [−0,014, +0,009] | −0,003 [−0,021, +0,014] |
| Altezze DSM 2021 | XGBoost | −0,018 [−0,031, −0,004] | −0,019 [−0,044, +0,007] |

Nessuna aggiunta migliora il Random Forest. Le altezze migliorano XGBoost di circa 0,02 °C, l'1,5%, grazie al volume arboreo di contesto, che sostituisce la copertura arborea; il volume edificato pesa al massimo 0,04 °C. Alla scala di 100 m, vegetazione del vicinato, terreno e indici spettrali contengono già l'informazione utile: il modello di riferimento resta quello di base.
