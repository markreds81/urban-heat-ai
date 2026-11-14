# 7. Analisi esplorative: caratterizzare le anomalie osservate

Prima di verificare l'ipotesi 2 ho sviluppato due modelli che stimavano la SUHI sulle 33 date limpide, quando la LST Landsat è osservata. Il loro obiettivo è diverso da quello del prodotto principale: non ricostruire mappe nei giorni senza Landsat, ma capire e caratterizzare le anomalie termiche nelle date osservate. Le presento in questo capitolo per tre motivi: contengono risultati utili sul fenomeno, spiegano come si è arrivati alla diagnosi del capitolo 6 e mostrano quanto la SUHI dipenda dalla definizione del riferimento rurale.

Sono però analisi **esplorative**. Sono nate guardando i risultati man mano: la seconda è stata progettata dopo aver esaminato gli errori della prima, e le analisi di sensibilità dopo aver visto le stime. Le regole di ciascun modello sono state fissate prima di calcolarne i punteggi, ma non esisteva un protocollo complessivo registrato in anticipo. I loro numeri vanno quindi letti come descrizioni, non come verifiche di ipotesi.

## 7.1 Il modello diretto e la diagnosi del livello di scena

Il primo modello stimava direttamente la SUHI di ogni cella. Richiedeva l'acquisizione Sentinel-2 più recente entro 72 ore prima della scena, una LST Sentinel-3 fino a un'ora prima, il meteo di una stazione urbana (ITIS, SkyTel o, nelle settimane in cui era attiva, AirQino) e le covariate statiche; senza uno di questi input non produceva stime. Per questi requisiti le date con input completi erano 30. Blocchi interi di 8 giorni erano assegnati una sola volta ad addestramento (16 date), validazione (7) e test (7, in aprile, giugno e luglio 2026), senza separazione spaziale; sulla validazione si sceglieva tra un modello Ridge e due configurazioni di gradient boosting. Sul test il MAE per data era di 2,02 °C.

L'analisi dei suoi errori ha orientato tutto il lavoro successivo: il 74% dell'errore quadratico sul test era uno scarto costante per data. Il modello sbagliava soprattutto il livello complessivo di ciascuna scena, non la differenza tra una cella e l'altra. È, in forma embrionale, la stessa osservazione che il capitolo 6 ha ritrovato con un protocollo fissato in anticipo: livello della scena e struttura spaziale sono due problemi diversi.

## 7.2 La scomposizione A + B

Per separare i due problemi ho scomposto la SUHI in questo modo:

SUHI(x,t) = A(x,t) + B(t)
A(x,t) = LST(x,t) − mediana comunale LST(t)
B(t) = mediana comunale LST(t) − LST_rurale(t)

La **componente spaziale A** indica quali parti del comune sono più calde o più fredde della mediana comunale, e non dipende dal riferimento rurale. L'**intensità di scena B** è un solo valore per acquisizione e contiene tutta la dipendenza dal riferimento. Nell'acquisizione del 15 agosto 2026, per esempio, la mediana comunale è 39,6 °C e il riferimento rurale 50,6 °C, quindi B = −11,02 °C: in quella giornata i campi di riferimento erano molto più caldi della mediana del comune.

La componente A usa gli stessi 28 predittori e la stessa validazione diagonale descritti nel capitolo 4, senza Sentinel-3; anche qui nessuna temperatura entra tra i predittori. La tabella 12 riporta i risultati.

*Tabella 12. Componente A: validazione incrociata spazio-temporale, in °C (R² adimensionale), su 239.490 coppie cella-data e 33 date. — tabelle/v1_tabella_01_componente_a.md*

| Modello       | MAE per data | RMSE | R²     | R² mediano per data | MAE celle urbane |
| ------------- | ------------ | ---- | ------ | ------------------- | ---------------- |
| Anomalia zero | 3,70         | 4,53 | −0,004 | −0,016              | —                |
| Ridge         | 1,37         | 1,75 | 0,849  | 0,876               | 1,57             |
| Random Forest | 1,15         | 1,47 | 0,895  | 0,872               | 1,17             |
| XGBoost       | 1,23         | 1,57 | 0,879  | 0,871               | 1,42             |

Sulla componente A il Random Forest è il modello migliore: MAE per data di 1,15 °C, contro 3,70 °C dell'anomalia zero, che prevede per ogni cella la mediana comunale. Il risultato è coerente con il capitolo 6, e anzi lo rafforza: togliendo dal target il livello della giornata, gli alberi non possono più sfruttare la scorciatoia legata alla data, e la loro capacità di descrivere la struttura spaziale emerge con chiarezza. Qui l'R² mediano per data è alto (0,87), perché la componente A non contiene il livello della scena.

L'intensità di scena B ha un solo valore per data, cioè 33 esempi: l'ho stimata con modelli semplici, con un leave-one-block-out sui blocchi di 8 giorni. Il migliore, un Ridge su indici Sentinel-2 del riferimento rurale e del comune e sulla fase dell'anno, ha un MAE di 1,31 °C, contro 3,44 °C della media di addestramento. B è quasi sempre negativo, da circa 0 °C a marzo–aprile fino a −11 °C ad agosto, e segue lo stato dei campi di riferimento (correlazione 0,85 con il loro NDVI): dopo la mietitura il suolo secco e scoperto si scalda più del resto del comune. Aggiungere temperatura e umidità delle stazioni ITIS e SkyTel non migliora la stima: sulle 30 scene con il meteo disponibile il MAE passa da 1,30 a 1,34 °C.

Ricomposta, la SUHI ha un MAE per data di 1,60 °C. Sulle stesse 20.027 celle e 6 date del test del modello diretto, A + B riduce il MAE per data da 2,09 a 1,62 °C. Questo confronto va però letto con quattro cautele:

1. le date di test del modello diretto erano già state esaminate, e quella diagnosi ha motivato la scomposizione;
2. il composito Sentinel-2 di A + B comprende immagini successive alla scena, mentre il modello diretto usava solo dati precedenti;
3. il modello diretto era addestrato su 16 date, A + B su 25–27 date per fold: il confronto non separa l'effetto della scomposizione da quello di un addestramento più ampio;
4. il campione è di sei date, una delle quali (il 4 giugno 2026) è un fallimento identico per entrambi.

Il caso del 4 giugno è istruttivo: il riferimento rurale era insolitamente fresco (27,3 °C, contro 31–35 °C delle date vicine), forse per pioggia o irrigazione, che nessun predittore descrive. B osservato vale +1,17 °C, B previsto −4,92 °C.

**Che cosa spiega la componente A.** L'interpretazione con SHAP del modello XGBoost sulla componente A dà un'indicazione chiara (figura 5): la vegetazione è di gran lunga il gruppo più importante, con 2,41 °C di contributo medio su tutte le celle e 3,51 °C nel poligono urbano. Seguono terreno (0,93 °C), geometria solare (0,66 °C) ed edificato (0,62 °C). I predittori principali sono la copertura arborea entro 900 m, la quota, l'NDVI entro 300 m e la copertura arborea entro 300 m: conta la vegetazione del vicinato più di quella della singola cella. L'importanza per permutazione dà lo stesso ordine tra i gruppi misurabili: permutare la vegetazione aumenta l'errore del Random Forest di 1,82 °C, l'edificato di 0,38 °C.

**[FIGURA 5 — figure/figura_04_interpretazione.png]**

*Figura 5. Contributo dei predittori alla componente A: valori SHAP esatti (TreeSHAP) del modello XGBoost su 26.400 celle-data, per gruppo (a sinistra) e per singolo predittore (a destra). Associazioni descritte dal modello, non effetti causali.*

Rispetto all'interpretazione dell'ipotesi 2 (paragrafo 6.3), qui la geometria solare pesa poco: senza il livello della giornata nel target, non serve a identificare la data. Resta il quadro fisico atteso per la SUHI diurna (Peng et al., 2012): le zone più calde del comune sono quelle povere di vegetazione nel raggio di alcune centinaia di metri.

## 7.3 Sensibilità al riferimento rurale

La componente A non dipende dal riferimento rurale, B sì. Ho quindi ricalcolato la SUHI con varianti del riferimento, tutte interne al comune, riaddestrando ogni volta il modello di B (tabella 13 e figura 6).

*Tabella 13. Sensibilità del riferimento rurale (media pesata per area). SUHII: LST media del poligono urbano meno il riferimento; estate giugno–agosto, primavera marzo–maggio. — tabelle/v1_tabella_05_sensibilita_riferimento.md*

| Variante                                   | Area (km²) | SUHII estate (°C) | SUHII primavera (°C) | MAE SUHI per data (°C) |
| ------------------------------------------ | ---------- | ----------------- | -------------------- | ---------------------- |
| Adottato (campi ≥500 m, 230–270 m)         | 2,77       | −0,84             | +4,03                | 1,64                   |
| Campi ≥500 m dall'edificato                | 2,82       | −0,75             | +4,05                | 1,63                   |
| Intermedio (non urbano, ≥500 m, 230–270 m) | 3,63       | +0,15             | +4,16                | 1,50                   |
| Non urbano e non acqua                     | 364,11     | +7,11             | +5,34                | 1,12                   |

**[FIGURA 6 — figure/figura_07_sensibilita_riferimento.png]**

*Figura 6. SUHI del poligono urbano (LST media del poligono meno il riferimento rurale, media pesata per area) per varianti del riferimento interne al comune. In estate il segno dipende dal tipo di superficie usata come riferimento.*

In primavera, con i campi ancora verdi, tutte le varianti concordano: la città è più calda di 4–5 °C. In estate il segno cambia. Rispetto ai campi la città è in media più fresca (−0,84 °C), perché i campi mietuti e secchi si scaldano molto. Rispetto all'intero territorio non urbano è più calda di 7,11 °C; quel riferimento, però, è boscato per il 68,7% e comprende rilievi fino a circa 1000 m, e confronta la città soprattutto con boschi collinari, sommando l'effetto urbano a quelli di quota e vegetazione. La variante intermedia, nella stessa fascia di quota e lontana dall'edificato, è agricola per il 76% e resta vicina allo zero (+0,15 °C).

Il filtro decisivo è la distanza di 500 m dall'edificato; quello di quota sposta la SUHI di circa 0,1 °C, e usare la mediana invece della media la sposta di circa 0,6 °C. L'errore minore del riferimento ampio non lo rende migliore: coincidendo quasi con il comune, rende B prossimo a zero e banale da stimare. Il riferimento adottato è stato mantenuto, e le altre varianti sono riportate come analisi di sensibilità.

Dal punto di vista del Machine Learning il risultato ha una portata generale: **la definizione dell'etichetta pesa più della scelta del modello.** Tra i modelli della componente A il MAE varia di circa 0,2 °C; cambiare il riferimento rurale sposta la SUHI estiva di quasi 8 °C, da −0,84 a +7,11 °C. Un modello può essere accurato rispetto a un'etichetta che, cambiata la definizione, descrive un fenomeno diverso.

## 7.4 Dati urbanistici aggiuntivi

Infine ho verificato se dati urbanistici dedicati migliorassero la componente A: le frazioni di suolo consumato, edifici e superfici pavimentate di ISPRA, e le altezze di edifici e alberi dal DSM 2021. Il confronto usa le stesse righe e la stessa validazione, con intervalli bootstrap a blocchi di 8 giorni (tabella 14).

*Tabella 14. Variazione del MAE per data della componente A aggiungendo i dati urbanistici, in °C (valori negativi = miglioramento). — tabelle/v1_tabella_06_ablazioni.md*

| Aggiunta               | Modello       | Differenza [IC 95%]     | Celle urbane [IC 95%]   |
| ---------------------- | ------------- | ----------------------- | ----------------------- |
| Consumo di suolo ISPRA | Random Forest | +0,002 [−0,001, +0,007] | −0,005 [−0,025, +0,016] |
| Consumo di suolo ISPRA | XGBoost       | +0,001 [−0,007, +0,008] | +0,003 [−0,031, +0,034] |
| Altezze DSM 2021       | Random Forest | −0,002 [−0,014, +0,009] | −0,003 [−0,021, +0,014] |
| Altezze DSM 2021       | XGBoost       | −0,018 [−0,031, −0,004] | −0,019 [−0,044, +0,007] |

Nessuna aggiunta migliora il Random Forest. Le altezze migliorano XGBoost di circa 0,02 °C, l'1,5%, grazie al volume arboreo di contesto, che sostituisce la copertura arborea; il volume edificato pesa al massimo 0,04 °C. Alla scala di 100 m, vegetazione del vicinato, terreno e indici spettrali contengono già l'informazione utile. Per un progetto con risorse limitate è un risultato negativo ma pratico: acquisire e preparare dati urbanistici costosi non migliora, a questa scala, la descrizione della SUHI diurna.
