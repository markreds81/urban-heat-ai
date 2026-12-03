# 5. Risultati

Tutti gli errori di questo capitolo sono calcolati su dati che i modelli non hanno visto in addestramento: nella validazione incrociata, date e luoghi esclusi; nel test esterno, scene mai usate da alcun modello. I verdetti seguono le regole fissate nel protocollo (paragrafo 4.7) e sono riportati così come sono usciti.

## 5.1 Fase 0: fattibilità

Prima di addestrare qualsiasi modello, la fase 0 ha verificato che le regole di assegnazione di Sentinel-3 fossero applicabili. Tutte le 33 date della coorte hanno un granulo Sentinel-3 valido entro ±60 minuti, che copre tra il 91% e il 100% delle celle comunali; la regola di prosecuzione richiedeva almeno 20 date sopra l'80%. In 22 date su 33 Sentinel-3 è passato prima di Landsat; lo scarto mediano è di circa 7 minuti, il massimo di 43. Ogni data conta tra 198 e 380 centri Sentinel-3 validi nel comune, e la distanza mediana tra una cella e il centro assegnato è di circa 440 m, coerente con pixel di circa 1 km.

Dopo l'assegnazione, il dataset conta 1.176.628 coppie cella-data, il 99,1% delle celle etichettate: le altre non hanno un centro Sentinel-3 entro 1.500 m e sono escluse.

## 5.2 Validazione incrociata

La tabella 4 riporta l'errore di tutti i modelli sulle 237.144 righe di test.

*Tabella 4. LST: validazione incrociata spazio-temporale (5 fold diagonali). Valori in °C, R² adimensionale. — tabelle/tabella_04_validazione.md*

| Modello | MAE per data | MAE | RMSE | Bias | R² | R² mediano per data | MAE urbano per data |
|---|---|---|---|---|---|---|---|
| M0 Calibrazione | 3,32 | 3,31 | 4,04 | −0,06 | 0,803 | 0,280 | 3,25 |
| M1 Ridge | 2,78 | 2,79 | 3,43 | −0,06 | 0,858 | 0,292 | 2,88 |
| M2 Random Forest | 4,47 | 4,53 | 5,60 | −1,23 | 0,621 | −0,348 | 4,48 |
| M3 XGBoost | 5,38 | 5,40 | 6,46 | −1,00 | 0,497 | −1,242 | 5,44 |
| M4 XGBoost sui residui | 4,58 | 4,53 | 5,67 | −0,38 | 0,612 | −0,344 | 4,01 |
| LST Sentinel-3 grezza | 5,07 | 5,10 | 6,23 | −4,25 | 0,531 | −0,943 | 2,68 |
| Media di addestramento | 7,73 | 7,71 | 9,38 | −0,12 | −0,062 | −2,313 | 9,77 |

Il modello migliore è M1, il Ridge con Sentinel-3 e covariate: MAE per data di 2,78 °C, contro 3,32 °C della calibrazione M0 e 7,73 °C della media di addestramento. Tutti i modelli addestrati battono la LST di Sentinel-3 usata così com'è, che in media è più fredda di 4,25 °C rispetto a Landsat. La calibrazione corregge questa differenza: nei cinque fold la relazione stimata è stabile, con α tra 9,1 e 10,2 °C e β tra 0,78 e 0,80, cioè la LST Landsat media sul supporto vale circa 10 °C più l'80% di quella Sentinel-3.

I modelli ad alberi sono invece nettamente peggiori di M1: 4,47 °C il Random Forest e 5,38 °C XGBoost. M4, che stima con XGBoost i residui della calibrazione, si colloca tra i due mondi: migliora XGBoost (differenza di 0,80 °C, intervallo al 95% da 0,26 a 1,41 °C), ma resta peggiore sia di M1 sia della calibrazione da sola.

L'R² mediano per data è basso per tutti i modelli, e negativo per gli alberi. Non contraddice l'R² complessivo: confronta l'errore di ciascuna scena con la variabilità interna alla scena stessa, per cui un errore sul livello termico dell'intera giornata pesa moltissimo. È il primo indizio che gli errori dei modelli riguardano soprattutto il livello delle singole scene, un punto analizzato nel capitolo 6.

Sulle celle del poligono urbano, M1 ha un MAE per data di 2,88 °C, simile a quello complessivo. Va però segnalato che sulle stesse celle la LST Sentinel-3 grezza fa meglio (2,68 °C), pur essendo molto peggiore sull'intero comune: nel poligono urbano la LST Sentinel-3 non calibrata è più vicina a quella Landsat che nel resto del territorio. Il protocollo non prevedeva confronti sulle sole celle urbane, e non ho approfondito questo risultato; lo riporto tra i limiti.

La tabella 5 e la figura 3 riportano i verdetti dei tre confronti principali. Prima di commentarli, chiarisco come vanno letti: i segni dei valori possono trarre in inganno, perché Δ e il suo intervallo non misurano l'errore di un modello rispetto alla LST osservata.

*Tabella 5. Verdetti della validazione incrociata. Δ = MAE del modello più semplice meno quello del più complesso (positivo: il più complesso è migliore). Intervalli dal bootstrap a blocchi, al livello del passo di Holm. — tabelle/tabella_05_verdetti_validazione.md*

|Confronto|MAE semplice (°C)|MAE complesso (°C)|Δ (°C)|Intervallo|Livello|Esito|
|---|---|---|---|---|---|---|
|M1 contro M0|3,32|2,78|+0,54|[+0,19, +0,87]|97,5%|conferma|
|M2 contro M1|2,78|4,47|−1,69|[−2,82, −0,69]|95,0%|smentita|
|M3 contro M1|2,78|5,38|−2,60|[−4,02, −1,20]|98,3%|smentita|

**[FIGURA 3 — figure/figura_03_mae_modelli.png]**

*Figura 3. MAE per data della LST a 100 m per ciascun modello, nella validazione incrociata (33 date limpide) e nel test esterno (16 scene parzialmente nuvolose). La media di addestramento, non mostrata, vale 7,73 °C in validazione e 12,16 °C nel test esterno.*

**Che cosa misura Δ.** Δ non è un errore del modello né una sua distorsione. È la differenza tra le prestazioni di due modelli valutati sulle stesse date: il MAE per data del modello più semplice meno quello del modello più complesso (paragrafo 4.7). Misura quindi un guadagno o una perdita di accuratezza:

- Δ positivo: il modello più complesso sbaglia meno di quello più semplice;
- Δ negativo: il modello più complesso sbaglia di più.

Δ non dice nulla sulla direzione degli errori, cioè se un modello sovrastima o sottostima la temperatura. Il MAE considera gli errori in valore assoluto: due modelli possono avere lo stesso MAE e distorsioni di segno opposto. La distorsione dei modelli è un'altra grandezza, riportata nella colonna bias della tabella 4.

**Che cosa indica l'intervallo.** Con 33 date, il valore di Δ potrebbe dipendere da quali date sono capitate nel campione. L'intervallo misura questa incertezza. Ricalcolo Δ in 10.000 ricampionamenti bootstrap dei blocchi di 8 giorni e ne tengo la parte centrale: la percentuale di valori conservata è il livello stabilito dalla correzione di Holm per quel confronto (98,3%, 97,5% o 95%, secondo il suo posto nella sequenza). La regola di decisione, fissata nel protocollo prima dell'esecuzione, guarda alla posizione dell'intervallo rispetto allo zero:

- intervallo interamente positivo: il modello più complesso è migliore, e il vantaggio non si spiega con la scelta delle date (**conferma**);
- intervallo interamente negativo: il modello più complesso è peggiore, con la stessa robustezza (**smentita**);
- intervallo che contiene lo zero: le date disponibili non bastano a stabilire quale dei due modelli sia migliore (**non conclusivo**).

Un intervallo che sta tutto da una parte dello zero, quindi, non è un'anomalia dei dati né il segnale di un errore nei calcoli: è la condizione che il protocollo richiede per pronunciare un verdetto. Allo stesso modo, il fatto che l'intervallo sia positivo per il primo confronto e negativo per gli altri due non significa che M1 sbagli sistematicamente in un verso e gli alberi nell'altro. Significa che i confronti vanno in direzioni opposte: aggiungere le covariate al modello lineare riduce l'errore, sostituire il modello lineare con un modello ad alberi lo aumenta.

Un esempio di lettura. Nel confronto tra XGBoost e Ridge, Δ = −2,60 °C significa che XGBoost ha un MAE per data più alto di 2,60 °C (5,38 contro 2,78 °C). L'intervallo [−4,02, −1,20] significa che, al livello del 98,3%, lo svantaggio di XGBoost è compreso tra 1,20 e 4,02 °C: la sua entità è incerta, ma l'intervallo non comprende lo zero. Lo stesso vale, in senso opposto, per il primo confronto: il Ridge con le covariate riduce l'errore della calibrazione di una quantità compresa tra 0,19 e 0,87 °C.

**I verdetti.** I tre confronti sono tutti significativi dopo la correzione di Holm:

- **Q1 — le covariate migliorano la stima: conferma.** A parità di modello lineare, aggiungere le covariate fini alla LST di Sentinel-3 riduce il MAE per data di 0,54 °C, con un intervallo interamente positivo.
- **Q2 — la non linearità migliora la stima: smentita**, per entrambi i modelli ad alberi. Con le stesse informazioni, il Random Forest aumenta il MAE per data di 1,69 °C e XGBoost di 2,60 °C rispetto al Ridge, con intervalli interamente negativi.

**Dove si vede l'errore sistematico.** La smentita di Q2 corrisponde davvero a un errore sistematico, ma è degli alberi, e non si legge nel segno degli intervalli. Nella tabella 4 la loro distorsione media complessiva sembra moderata (−1,23 °C il Random Forest, −1,00 °C XGBoost, contro −0,06 °C del Ridge), perché somma date in cui sovrastimano e date in cui sottostimano, e gli scarti di segno opposto in parte si compensano. Data per data, invece, gli alberi spostano tutta la scena verso l'alto o verso il basso: l'errore medio assoluto del livello della scena è di 4,25 °C per il Random Forest e 5,18 °C per XGBoost, contro 1,88 °C del Ridge (tabella 9). Questo errore di livello vale per tutte le celle di una data, ed è ciò che determina la smentita. Il paragrafo 6.1 ne individua la causa: gli alberi usano i predittori costanti entro la data come un'etichetta della data stessa. Nel test esterno lo stesso errore si presenta anche come distorsione media positiva (paragrafo 5.3).

## 5.3 Test esterno

La validazione incrociata usa date limpide e già note dalle analisi esplorative. Il test esterno applica i modelli, addestrati una sola volta sulle 33 date, a 16 scene parzialmente nuvolose mai usate da alcun modello, per un totale di 200.800 celle (tabelle 6 e 7).

*Tabella 6. Verdetti del test esterno, con le stesse regole della tabella 5. — tabelle/tabella_06_verdetti_test_esterno.md*

| Confronto    | MAE semplice (°C) | MAE complesso (°C) | Δ (°C) | Intervallo     | Livello | Esito    |
| ------------ | ----------------- | ------------------ | ------ | -------------- | ------- | -------- |
| M1 contro M0 | 3,84              | 2,45               | +1,38  | [+0,85, +2,18] | 98,3%   | conferma |
| M2 contro M1 | 2,45              | 4,31               | −1,86  | [−3,40, −0,32] | 95,0%   | smentita |
| M3 contro M1 | 2,45              | 4,93               | −2,48  | [−4,41, −0,57] | 97,5%   | smentita |

*Tabella 7. Test esterno: errori per modello, in °C. Le celle entro 300 m da una cella comunale non valida sono le più esposte a contaminazione da nubi. — tabelle/tabella_07_test_esterno.md*

| Modello | MAE per data, test | MAE per data, validazione | Bias, test | MAE entro 300 m da celle non valide | MAE oltre 300 m |
|---|---|---|---|---|---|
| M0 Calibrazione | 3,84 | 3,32 | +2,38 | 3,94 | 3,59 |
| M1 Ridge | 2,45 | 2,78 | +1,17 | 2,50 | 2,48 |
| M2 Random Forest | 4,31 | 4,47 | +4,23 | 4,95 | 4,19 |
| M3 XGBoost | 4,93 | 5,38 | +4,81 | 5,59 | 4,67 |
| M4 XGBoost sui residui | 3,75 | 4,58 | +3,61 | 3,91 | 3,82 |
| LST Sentinel-3 grezza | 4,50 | 5,07 | −3,55 | 4,61 | 4,59 |
| Media di addestramento | 12,16 | 7,73 | +8,90 | 13,36 | 9,48 |

I verdetti sono identici a quelli della validazione incrociata: M1 conferma il vantaggio sulla calibrazione, con una differenza ancora maggiore (1,38 °C), e i due modelli ad alberi restano significativamente peggiori di M1.

Possiamo osservare che:

1. **M1 non peggiora nelle scene nuvolose.** Il suo MAE per data è 2,45 °C, contro 2,78 °C nella validazione incrociata. Le scene del test non sono più difficili delle date limpide, almeno per il modello lineare.
2. **M1 non soffre vicino alle nubi.** Nelle celle entro 300 m da una cella non valida l'errore è 2,50 °C, contro 2,48 °C oltre questa distanza. Una contaminazione da nubi non segnalata dai flag di qualità, se presente, non è visibile nell'errore di M1. Gli alberi invece peggiorano vicino alle nubi.
3. **M1 tende a sovrastimare.** Nelle scene nuvolose la distorsione media è di +1,17 °C, mentre nella validazione era praticamente nulla (−0,06 °C). Anche gli altri modelli addestrati sovrastimano, in misura maggiore, mentre la LST Sentinel-3 grezza resta più fredda di Landsat. È coerente con giornate in cui le nubi raffreddano la superficie in modo che gli ingressi non colgono del tutto; con 16 scene non è possibile andare oltre questa ipotesi.

Il MAE della media di addestramento sale da 7,73 a 12,16 °C: le scene del test sono, in media, più lontane dalla temperatura tipica delle date di addestramento, anche per la presenza di cinque scene invernali. Proprio su queste si concentrano gli errori degli alberi (capitolo 6).

## 5.4 SUHI ricavata

L'obiettivo applicativo sono le mappe della SUHI, ricavate dalla LST stimata (paragrafo 4.8). La tabella 8 riporta l'errore della SUHI così ottenuta nella validazione incrociata. È una metrica secondaria, senza regole di decisione.

*Tabella 8. SUHI ricavata dalla LST stimata (validazione incrociata), in °C. SUHI stimata = LST stimata meno il riferimento rurale stimato; SUHI osservata con il riferimento ufficiale. — tabelle/tabella_08_suhi_ricavata.md*

| Modello | MAE per data | MAE urbano per data | Errore del riferimento rurale stimato |
|---|---|---|---|
| M0 Calibrazione | 3,17 | 2,38 | 3,82 |
| M1 Ridge | 2,71 | 2,40 | 3,26 |
| M2 Random Forest | 1,97 | 1,58 | 4,29 |
| M3 XGBoost | 2,19 | 1,52 | 5,28 |
| M4 XGBoost sui residui | 2,53 | 1,56 | 3,97 |
| LST Sentinel-3 grezza | 4,37 | 2,43 | 2,52 |
| Media di addestramento | 6,16 | 2,81 | 10,91 |

Qui l'ordine dei modelli si inverte. Gli alberi, peggiori sulla LST, sono migliori sulla SUHI: 1,97 °C il Random Forest e 2,19 °C XGBoost, contro 2,71 °C del Ridge; sulle celle urbane il vantaggio è ancora più netto (1,52–1,58 °C contro 2,40 °C). L'ultima colonna spiega perché: gli alberi sbagliano molto la temperatura assoluta del riferimento rurale (4–5 °C), ma la SUHI è una differenza, e l'errore sul livello della giornata si annulla in gran parte quando lo stesso modello stima sia la città sia il riferimento. Resta l'errore sulla differenza tra luoghi, che gli alberi stimano meglio del Ridge.

Occorre precisare che il riferimento rurale stimato usa uno stimatore leggermente diverso da quello ufficiale (media pesata per area di cella, invece che sui pixel Landsat con purezza ≥80%): calcolati sulla LST osservata, i due differiscono di 0,14 °C in media assoluta, un effetto piccolo rispetto agli errori dei modelli. Inoltre questi valori non sono confrontabili direttamente con quelli delle analisi esplorative del capitolo 7, che usano righe e stimatori diversi.

Il risultato non cambia i verdetti, che riguardano la LST, ma indica dove sta il problema degli alberi: non nella struttura spaziale, ma nel livello termico delle singole giornate. Il capitolo 6 lo analizza.
