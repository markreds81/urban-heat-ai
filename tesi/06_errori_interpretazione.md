# 6. Analisi degli errori e interpretazione

I verdetti del capitolo 5 dicono *che cosa* è successo: le covariate migliorano la stima, i modelli ad alberi la peggiorano. Questo capitolo cerca di capire *perché*. Le analisi che seguono sono state fatte dopo aver visto i verdetti: servono a spiegarli, non li modificano, e qualsiasi correzione che ne derivi andrebbe verificata con un nuovo protocollo.

## 6.1 Perché gli alberi peggiorano: il livello della giornata

L'errore di un modello sulla LST di una scena si può scomporre in due parti:

- **il livello**: di quanto il modello sbaglia, in media, la temperatura dell'intera scena;
- **la struttura**: quanto bene il modello ordina le celle all'interno della scena, cioè quali parti del comune sono più calde o più fredde delle altre.

Per misurarle, per ogni data della validazione incrociata calcolo l'errore medio della scena e la correlazione tra stima e osservazione dopo aver tolto a entrambe la propria media (tabella 10 e figura 4).

*Tabella 10. Livello della scena e struttura spaziale nella validazione incrociata (diagnosi a posteriori). — pacchetto: `tabella_08_livello_struttura.md`*

| Modello | Errore medio assoluto del livello per data (°C) | Correlazione mediana entro la data |
|---|---|---|
| M0 Calibrazione | 2,08 | 0,827 |
| M1 Ridge | 1,88 | 0,861 |
| M2 Random Forest | 4,25 | 0,949 |
| M3 XGBoost | 5,18 | 0,954 |
| M4 XGBoost sui residui | 4,46 | 0,950 |

**[FIGURA 4 — pacchetto: `figura_04_diagnosi_livello.png`]**

*Figura 4. A sinistra, per ogni data della validazione incrociata: errore del livello della scena e correlazione entro la data, per M1 e M3. A destra, MAE di ciascuna data del test esterno per M0, M1 e M3. Analisi fatta dopo aver visto i verdetti.*

Il risultato è netto e controintuitivo. Gli alberi descrivono la **struttura** della scena meglio del Ridge: la correlazione mediana entro la data è 0,95, contro 0,86. Sbagliano però molto di più il **livello**: in media 4–5 °C, contro meno di 2 °C del Ridge. Poiché l'errore sul livello vale per tutte le celle della scena, domina l'errore complessivo e ribalta il confronto.

È la stessa spiegazione dell'inversione osservata sulla SUHI (paragrafo 5.4): la SUHI è una differenza tra celle della stessa scena, quindi dipende dalla struttura e quasi non risente del livello. Gli alberi, migliori sulla struttura, risultano migliori sulla SUHI.

**Il meccanismo.** Due predittori sono costanti, o quasi, all'interno di ogni data: l'elevazione solare, calcolata una volta per scena, e lo scarto temporale tra Sentinel-3 e Landsat, che varia di pochi secondi tra le celle della stessa scena e di molti minuti tra una data e l'altra. Per un modello ad alberi, una variabile di questo tipo funziona come un'etichetta della data: con una divisione sull'elevazione solare l'albero può separare le date di addestramento e assegnare a ciascuna il proprio livello termico medio. Su una data nuova, l'albero la colloca nella foglia delle date di addestramento più simili per elevazione solare e ne restituisce il livello, anche se la giornata è stata molto più calda o più fredda. Gli alberi, inoltre, sono funzioni a gradini: non estrapolano oltre le situazioni viste in addestramento, perché ogni foglia restituisce un valore costante appreso dalle osservazioni che contiene.

Il modello lineare non ha questa possibilità. Non può isolare una singola data, e deve legare il livello della scena alla LST di Sentinel-3 con un coefficiente unico, valido per tutte le date: proprio l'informazione che serve su una giornata mai vista.

È un caso di *shortcut learning*: il modello impara una regola che funziona sui dati di addestramento ma non coglie la relazione che serve nel compito reale (Geirhos et al., 2020). La scorciatoia è invisibile a una validazione che mescola le date, perché la data di test sarebbe già nota al modello; emerge solo escludendo intere date, come fa la validazione di questa tesi.

## 6.2 Errori per stagione e vicino alle nubi

Se la spiegazione è corretta, gli alberi dovrebbero sbagliare di più nelle stagioni poco rappresentate in addestramento, dove la data di test è lontana da tutte quelle viste. La tabella 11 lo conferma.

*Tabella 11. MAE per data per stagione, in °C. Inverno dicembre–febbraio, primavera marzo–maggio, estate giugno–agosto, autunno settembre–novembre. — pacchetto: `tabella_07_stagioni.md`*

| Insieme | Stagione | M0 Calibrazione | M1 Ridge | M2 Random Forest | M3 XGBoost |
|---|---|---|---|---|---|
| Validazione | Inverno | 5,88 | 3,42 | 6,39 | 6,52 |
| Validazione | Primavera | 3,18 | 2,32 | 4,47 | 5,93 |
| Validazione | Estate | 3,25 | 2,90 | 4,43 | 5,35 |
| Validazione | Autunno | 3,27 | 2,92 | 4,29 | 4,66 |
| Test esterno | Inverno | 4,83 | 2,23 | 4,58 | 6,03 |
| Test esterno | Primavera | 4,01 | 3,12 | 7,26 | 8,29 |
| Test esterno | Estate | 2,69 | 1,92 | 2,39 | 2,01 |
| Test esterno | Autunno | 3,33 | 2,18 | 1,93 | 1,88 |

I numeri vanno letti tenendo conto di quante date contiene ogni gruppo: nella validazione l'inverno è una sola data (21 febbraio 2026); nel test esterno l'inverno conta quattro scene, la primavera cinque, l'estate due e l'autunno cinque.

Il quadro è coerente con il meccanismo:

- **Nel test esterno, in estate e in autunno gli alberi sono vicini al Ridge o migliori** (1,88–2,39 °C contro 1,92–2,18 °C). Sono le stagioni con più date di addestramento: le scene di test somigliano a giornate già viste.
- **In inverno e in primavera gli alberi crollano** (4,6–8,3 °C), mentre il Ridge resta tra 2,2 e 3,1 °C. Le quattro scene di marzo del test esterno hanno una sola data di marzo in addestramento; l'11 gennaio 2026 l'errore di XGBoost arriva a 10,5 °C (figura 4, a destra).
- **Il Ridge regge anche in inverno** (2,23 °C nel test esterno), pur avendo visto una sola data invernale: la relazione lineare con Sentinel-3 si estende alle temperature più basse senza bisogno di averle osservate.

Per l'uso pratico la conseguenza è importante. Le mappe dei giorni senza Landsat comprendono 35 giorni tra novembre e febbraio (paragrafo 2.5): con gli alberi sarebbero le mappe meno affidabili; con il Ridge l'errore resta dello stesso ordine delle altre stagioni, sebbene misurato su poche scene.

Quanto alle nubi, il paragrafo 5.3 ha mostrato che il Ridge ha lo stesso errore vicino e lontano dalle celle non valide (2,50 contro 2,48 °C), mentre gli alberi peggiorano vicino alle nubi. Anche questo è compatibile con il meccanismo: vicino alle nubi la superficie può essere più fresca di quanto suggeriscano gli altri ingressi, e un modello che legge il livello dalla data invece che da Sentinel-3 non ha modo di accorgersene.

## 6.3 Che cosa usano i modelli

La tabella 12 riporta l'interpretazione del modello XGBoost (M3) finale con SHAP e, come controllo indipendente, l'aumento dell'errore quando si permuta un gruppo di predittori all'interno di ciascuna data.

*Tabella 12. Contributo dei gruppi di predittori: SHAP medio assoluto sul modello M3 finale (26.400 coppie cella-data) e aumento del MAE per data permutando il gruppo entro ciascuna data, in °C. Associazioni descritte dal modello, non effetti causali. — pacchetto: `tabella_10_interpretazione.md`*

| Gruppo | SHAP, tutte le celle | SHAP, celle urbane | Permutazione M2 | Permutazione M3 |
|---|---|---|---|---|
| Sentinel-3 | 3,97 | 4,94 | 0,627 | 0,380 |
| Geometria solare | 3,14 | 2,83 | 0,018 | −0,011 |
| Vegetazione | 1,04 | 1,62 | 0,410 | 0,400 |
| Edificato | 0,78 | 1,03 | 0,264 | 0,369 |
| Terreno | 0,51 | 0,52 | 0,062 | 0,091 |
| Luminosità ottica | 0,25 | 0,26 | 0,027 | 0,025 |
| Acqua | 0,17 | 0,15 | 0,009 | 0,011 |
| Agricolo/suolo nudo | 0,02 | 0,02 | 0,002 | −0,001 |

I due metodi raccontano due storie diverse, e proprio il confronto è informativo.

**SHAP misura tutto ciò che il modello usa**, compreso il livello della giornata. I gruppi più importanti sono Sentinel-3 (3,97 °C) e la geometria solare (3,14 °C), molto sopra vegetazione (1,04 °C) ed edificato (0,78 °C). La geometria solare è quasi tutta elevazione solare, costante entro la data: un contributo SHAP così alto conferma che il modello la usa per fissare il livello della scena.

**La permutazione entro la data misura solo l'informazione sulla struttura.** Mescolando i valori tra celle della stessa scena, la geometria solare non cambia e il suo contributo è nullo (0,018 e −0,011 °C). Restano importanti Sentinel-3, che distingue i pixel da 1 km più caldi da quelli più freddi, la vegetazione e l'edificato. Il gruppo agricolo e suolo nudo è irrilevante in entrambi i metodi.

Le due misure insieme separano i due ruoli: la struttura della scena dipende da Sentinel-3, vegetazione ed edificato; il livello, negli alberi, dipende in larga misura da una variabile che identifica la data. È la scorciatoia descritta nel paragrafo 6.1, vista dall'interno del modello.

Nelle celle urbane la vegetazione pesa di più (1,62 contro 1,04 °C): nella città la presenza o l'assenza di verde distingue le zone più calde da quelle più fresche, un risultato coerente con le analisi esplorative del capitolo 7 e con la letteratura sulla SUHI diurna (Peng et al., 2012).

Due limiti di questa interpretazione. Il primo: è fatta sul modello XGBoost, che i verdetti hanno smentito. Descrive quindi ciò che hanno imparato gli alberi, non il modello operativo M1. Il protocollo non prevedeva un'interpretazione del Ridge, per esempio tramite i coefficienti standardizzati. Il secondo: come per ogni analisi di importanza, i valori descrivono associazioni apprese dal modello, non l'effetto di un intervento sul territorio.
