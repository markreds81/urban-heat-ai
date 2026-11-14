# 4. Formulazione del problema e metodo

Tutte le scelte di questo capitolo sono state fissate nel protocollo prima di qualsiasi addestramento (paragrafo 3.3). Dove una scelta è stata precisata in seguito, lo indico.

## 4.1 Il compito di apprendimento e le sue difficoltà

Il compito (*task*) è una regressione supervisionata. L'unità di osservazione è una coppia cella-data: una cella da 100 m del comune in una delle acquisizioni Landsat. Il valore da stimare (target) è la LST Landsat della cella in quella data, in °C. Gli ingressi sono la LST di Sentinel-3 della stessa mattina, letta sul pixel grossolano che contiene la cella, e descrittori fini della superficie e del terreno. Nessun'altra temperatura entra nel modello.

Il modello deve funzionare nelle condizioni d'uso: una data che non ha mai visto, in cui Landsat manca e Sentinel-3 c'è. Quattro caratteristiche rendono il problema più difficile di quanto dica il numero di righe, e hanno guidato tutte le scelte:

1. **Pochi esempi indipendenti.** Il dataset conta 1.176.628 coppie cella-data, ma le date sono solo 33. Le celle della stessa scena condividono il meteo, la stagione e l'ora del passaggio: dal punto di vista del livello termico della giornata, gli esempi indipendenti sono 33, non oltre un milione.
2. **Autocorrelazione spaziale e temporale.** Celle vicine hanno valori simili, e scene a pochi giorni di distanza si somigliano. Una validazione che non ne tenga conto premia la memoria del modello invece della sua capacità di generalizzare.
3. **Squilibrio stagionale.** Trenta date su 33 cadono tra aprile e ottobre, mentre i giorni da mappare comprendono l'inverno (paragrafo 2.5).
4. **Dati mancanti non casuali.** Le nubi eliminano intere scene o parti di esse. Nessun valore viene imputato: una riga con un ingresso mancante non entra nel dataset, e il modello non produce una stima dove manca un ingresso.

## 4.2 Assegnazione di Sentinel-3 alle celle

La LST di Sentinel-3 arriva come insieme di centri di pixel, senza impronta al suolo (paragrafo 2.2). Per trasformarla in un ingresso per ogni cella da 100 m servono tre regole, fissate nel protocollo:

1. **Finestra temporale.** Per ogni data Landsat si considerano i granuli Sentinel-3 diurni con osservazioni valide entro ±60 minuti dall'acquisizione Landsat; se sono più di uno, si usa il più vicino nel tempo. La finestra comprende anche granuli successivi alla scena Landsat: la stima è retrospettiva, coerentemente con il composito Sentinel-2 (paragrafo 4.3).
2. **Dalla cella al pixel.** A ogni cella si assegna il centro Sentinel-3 valido più vicino, purché entro 1.500 m; oltre questa distanza la cella resta senza valore e viene esclusa.
3. **Supporto del pixel.** L'insieme delle celle assegnate allo stesso centro forma il supporto di quel pixel, cioè una partizione di Voronoi. È un'approssimazione dichiarata dell'impronta reale, che la consegna non fornisce.

Ogni cella riceve così tre ingressi: la LST del pixel (`s3_lst`, °C), la distanza dal centro (`s3_distance`, m) e lo scarto temporale tra le due acquisizioni (`s3_offset_s`, s).

Prima di addestrare qualsiasi modello, una fase di verifica (fase 0) ha controllato che le regole fossero applicabili. Il protocollo prevedeva di proseguire solo se almeno 20 date su 33 avessero un valore Sentinel-3 su almeno l'80% delle celle comunali. Le date che soddisfano la condizione sono tutte e 33, con una copertura minima del 91%.

## 4.3 Predittori

Ogni predittore traduce in una variabile numerica un meccanismo fisico che può influire sulla temperatura della superficie. Oltre ai tre ingressi Sentinel-3, il modello usa 28 predittori di superficie e terreno, in cinque famiglie. Sono gli stessi già costruiti per le analisi esplorative del capitolo 7, ripresi senza modifiche: il protocollo li ha fissati così per non introdurre scelte nuove.

- **Terreno**, dal DTM a 10 m: quota (`elevation`, m), pendenza (`slope`, gradi) ed esposizione, espressa come componenti nord ed est della normale al versante (`northness`, `eastness`). L'esposizione è codificata con due componenti continue invece che con un angolo, perché un angolo di 359° e uno di 1° indicano quasi la stessa direzione ma sono numericamente lontani.
- **Copertura del suolo**: distanza dall'edificato (`builtup_distance`, m) e frazioni della cella occupate dalle otto classi WorldCover presenti nel comune (`landcover_10`, …, `landcover_90`). Le frazioni descrivono le celle miste meglio di una sola classe dominante.
- **Geometria solare**: elevazione del sole (`solar_elevation`) e coseno dell'angolo di incidenza dei raggi sul versante (`cos_incidence`). Il secondo varia da cella a cella e descrive quanta radiazione riceve il versante; il primo è costante entro una scena.
- **Indici spettrali** da Sentinel-2: vegetazione (`ndvi`), edificato (`ndbi`), acqua (`mndwi`) e luminosità ottica (`brightness`). Descrivono lo stato della superficie nel periodo della scena.
- **Contesto**: medie focali su finestre di 300 e 900 m di NDVI, NDBI, frazione edificata e frazione arborea (`ndvi_ctx300`, …, `tree_ctx900`), più la frazione d'acqua a 900 m (`water_ctx900`). La temperatura di una cella dipende anche da ciò che la circonda; queste variabili descrivono il vicinato a due scale.

Gli indici provengono da un composito mediano delle acquisizioni Sentinel-2 chiare (classi SCL 4 e 5) entro ±15 giorni dalla scena. Il composito riduce l'effetto di nubi residue e acquisizioni mancanti; la finestra comprende anche immagini successive alla scena, coerentemente con il carattere retrospettivo della stima.

## 4.4 La scala dei modelli

Il cuore del metodo è una scala di modelli di complessità crescente, fissata nel protocollo. Ogni gradino aggiunge un solo elemento rispetto al precedente, così che ogni confronto misuri il valore di quell'elemento.

**M0 — Calibrazione intersensore (ipotesi 1, baseline).** Per ogni pixel Sentinel-3 si calcola la media della LST Landsat sul suo supporto, e si stima la relazione lineare

media Landsat sul supporto = α + β · `s3_lst`

con minimi quadrati pesati, dando lo stesso peso totale a ogni data. Ogni cella riceve la stima del proprio supporto: M0 non descrive alcuna variazione all'interno del pixel da 1 km. Misura quanto si ottiene con la sola informazione termica grossolana.

**M1 — Ridge.** Una regressione lineare con una penalità sulla grandezza dei coefficienti (Hoerl e Kennard, 1970), che riduce l'instabilità quando i predittori sono correlati, come in questo caso. Usa i tre ingressi Sentinel-3 e i 28 predittori, standardizzati, con penalità alpha = 1. Il confronto M1 contro M0 misura il valore delle covariate fini, a parità di modello lineare.

**M2 — Random Forest.** Una media di molti alberi di regressione, ciascuno addestrato su un campione diverso di righe e, a ogni divisione, su un sottoinsieme di predittori (Breiman, 2001). Uso 200 alberi con almeno 20 osservazioni per foglia; ogni albero vede il 30% delle righe e, a ogni divisione, un terzo dei predittori.

**M3 — XGBoost.** Gli alberi sono costruiti in sequenza: ogni nuovo albero corregge gli errori residui dei precedenti (Chen e Guestrin, 2016). Uso 600 iterazioni con passo di apprendimento 0,05, profondità massima 6, peso minimo per foglia 20, sottocampionamento dell'80% di righe e colonne e regolarizzazione L2 pari a 1.

I confronti M2 e M3 contro M1 misurano il valore della non linearità, a parità di informazioni: gli alberi possono cogliere interazioni e soglie che un modello lineare non rappresenta. Su dati tabellari di dimensioni medie gli ensemble di alberi sono in genere più accurati delle reti neurali profonde (Grinsztajn et al., 2022); con dati tabellari, 33 date e l'esigenza di interpretare il modello, non ho usato il deep learning.

**M4 — XGBoost sui residui di M0.** Il documento iniziale prevedeva anche questa variante: un modello che stima ciò che la calibrazione non spiega e lo somma alla calibrazione. È un confronto secondario, senza regole di decisione.

Due controlli di plausibilità completano la scala: la LST di Sentinel-3 usata così com'è, e la media della LST di addestramento. Un modello utile deve batterli nettamente.

Gli iperparametri sono fissati a priori, senza ottimizzazione. Con 33 date, una validazione annidata, cioè una seconda validazione interna per scegliere gli iperparametri, lascerebbe troppe poche date in ciascun fold interno; ottimizzarli sulla stessa validazione che stima l'errore renderebbe quella stima ottimistica. Ho preferito valori prudenti: foglie con almeno 20 osservazioni, sottocampionamento, passo di apprendimento piccolo.

Due accorgimenti riguardano il peso delle date. Le scene hanno numeri diversi di celle valide: senza correzione, le scene più limpide dominerebbero l'addestramento. Per questo ogni data ha lo stesso peso totale. Inoltre, per contenere il costo di calcolo, l'addestramento usa al massimo 20.000 celle per data, estratte a caso con un seme fisso.

## 4.5 Prevenzione del leakage

Si parla di *leakage* quando durante l'addestramento o la valutazione il modello accede a informazioni che non avrebbe al momento dell'uso. Il risultato sono prestazioni stimate migliori di quelle reali (Kaufman et al., 2012). Con dati spaziali e temporali le occasioni di leakage sono molte, e ciascuna richiede una contromisura specifica. La tabella 3 le riassume; quelle non eliminate sono dichiarate come limiti.

*Tabella 3. Fonti di leakage considerate e contromisure adottate.*

| Fonte                       | Rischio                                                                                  | Contromisura                                                                                                      |
| --------------------------- | ---------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------- |
| Target tra i predittori     | La LST Landsat, il riferimento rurale o la temperatura dell'aria rivelerebbero il target | Nessuna temperatura tra i predittori, salvo la LST Sentinel-3 di un altro sensore; un test automatico lo verifica |
| Autocorrelazione temporale  | Celle della stessa data, o di date vicine, in addestramento e test                       | Blocchi di 8 giorni ed embargo di 24 ore: il comune è spesso acquisito in giorni consecutivi, da orbite adiacenti |
| Autocorrelazione spaziale   | Celle confinanti in addestramento e test                                                 | Blocchi di 3 × 3 km e fascia di esclusione di 500 m attorno ai blocchi di test                                    |
| Valori Sentinel-3 condivisi | Lo stesso pixel da 1 km in addestramento e test                                          | Esclusione dell'intero fold temporale: nessun valore Sentinel-3 della data di test è visto in addestramento       |
| Preprocessing               | Standardizzazione calcolata anche sui dati di test                                       | Standardizzazione stimata solo sui dati di addestramento di ciascun fold                                          |
| Informazione futura         | Composito Sentinel-2 e Sentinel-3 successivi alla scena                                  | Non eliminata: la stima è dichiarata retrospettiva                                                                |
| Scelta del modello          | La stessa validazione stima l'errore e sceglie la configurazione                         | Iperparametri e confronti fissati a priori; test esterno su scene mai usate                                       |

## 4.6 Validazione incrociata e test esterno

**Validazione incrociata spazio-temporale.** Una suddivisione casuale delle righe metterebbe in addestramento e in test celle quasi identiche e sovrastimerebbe le prestazioni (Roberts et al., 2017). Uso quindi una validazione incrociata a cinque fold "diagonali" (figura 2):

1. **Blocchi temporali.** Le date sono raggruppate in blocchi di 8 giorni, assegnati ai cinque fold temporali.
2. **Blocchi spaziali.** Il comune è diviso in blocchi di 3 × 3 km, assegnati ai cinque fold spaziali.
3. **Test.** Il test del fold *k* contiene le righe che appartengono sia al fold temporale *k* sia al fold spaziale *k*: è la "diagonale" della tabella tempo × spazio.
4. **Addestramento.** Esclude tutto il fold temporale *k*; esclude, in tutte le date, i blocchi del fold spaziale *k* e una fascia di 500 m attorno; esclude le acquisizioni entro 24 ore da una data di test.

**[FIGURA 2 — figure/figura_02_schema_validazione.png]**

*Figura 2. Schema della validazione incrociata diagonale per il fold 3 dei 5. Rosso: righe di test. Bianco: escluso dall'addestramento, cioè tutto il fold temporale 3 e, tratteggiati, i blocchi del fold spaziale 3 in tutte le date, insieme a una fascia di 500 m (non rappresentabile nello schema). Verde: addestramento. Schema illustrativo, senza dati.*

Ogni previsione riguarda così una data mai vista e un luogo a più di 500 m dai dati di addestramento. Il prezzo è che solo una parte delle righe viene valutata: 237.144 coppie cella-data, distribuite però su tutte le 33 date. In ogni fold l'addestramento usa da 25 a 27 date. I fold sono assegnati in modo deterministico, ordinando blocchi e date secondo un hash SHA-256 con un seme fisso, e sono identici a quelli delle analisi esplorative del capitolo 7.

**Test esterno.** La validazione incrociata usa le 33 date limpide, già note dalle analisi esplorative. Il test esterno verifica i modelli nelle condizioni d'uso del prodotto: giorni parzialmente nuvolosi, su scene mai usate da alcun modello. Le scene sono quelle escluse dalla coorte per copertura insufficiente che:

1. non sono mai state usate da alcun modello, comprese le analisi esplorative;
2. hanno un granulo Sentinel-3, scelto con le regole del paragrafo 4.2, che copre almeno l'80% delle celle comunali;
3. distano più di 24 ore da ogni data della coorte, come prevede l'embargo;
4. hanno almeno 1.000 celle etichettate e complete.

Le scene che soddisfano tutte le regole sono 16, con 200.800 celle. I modelli sono addestrati una sola volta su tutte le 33 date della coorte, con la stessa procedura dei fold, e applicati senza alcuna modifica. Il test misura anche l'errore delle celle vicine alle nubi: le celle entro 300 m da una cella comunale non valida sono le più esposte a una contaminazione che i flag di qualità non segnalano.

## 4.7 Metrica e regole di decisione

**Metrica principale.** Le scene hanno numeri molto diversi di celle valide. La metrica principale è quindi il **MAE per data**: calcolo l'errore assoluto medio di ciascuna data e ne faccio la media, dando a ogni scena lo stesso peso. Riporto anche MAE, RMSE, distorsione media (bias) e R² su tutte le righe, l'R² mediano per data, che misura quanto bene il modello ordina le celle all'interno di una scena, e il MAE sulle celle del poligono urbano.

**Confronti principali.** Sono tre, fissati nel protocollo: M1 contro M0 per il quesito Q1, M2 contro M1 e M3 contro M1 per il quesito Q2. Per ciascuno calcolo

Δ = MAE per data del modello più semplice − MAE per data del modello più complesso

per cui Δ > 0 significa che il modello più complesso è migliore.

**Incertezza.** Con 33 date la differenza osservata potrebbe dipendere dalle poche date disponibili. Stimo la sua incertezza con un bootstrap (Efron e Tibshirani, 1993) a blocchi: ricampiono 10.000 volte, con reinserimento, interi blocchi di 8 giorni e ricalcolo Δ. Ricampionare blocchi di date, e non singole celle, rispetta la dipendenza tra le celle della stessa scena e tra date vicine.

**Correzione per confronti multipli.** Con tre confronti, la probabilità di dichiararne almeno uno significativo per caso supera il livello nominale. Uso la correzione di Holm (Holm, 1979), che controlla questa probabilità al 5% complessivo: ordino i confronti per p-value crescente e li valuto a livelli via via meno severi (5%/3, 5%/2, 5%), fermandomi al primo non significativo.

**Regola di decisione.** Ogni confronto ha uno di tre esiti:

- **conferma**, se è significativo e Δ > 0: il modello più complesso migliora la stima;
- **smentita**, se è significativo e Δ < 0: il modello più complesso la peggiora;
- **non conclusivo**, altrimenti: con 33 date non si dimostra una differenza.

Il protocollo stabilisce che ogni esito venga riportato così com'è. Le stesse regole valgono per il test esterno, con il bootstrap sui blocchi delle sue date.

## 4.8 SUHI ricavata e interpretabilità

**SUHI ricavata.** Il prodotto finale per lo studio delle isole di calore è la SUHI, ricavata dalla LST:

SUHI(x,t) = LST(x,t) − LST_rurale(t)

dove LST_rurale è la media della LST, pesata per area, sul riferimento rurale adottato: terreno agricolo (classe 40 di WorldCover), ad almeno 500 m dall'edificato e a una quota tra 230 e 270 m, la fascia altimetrica della città; intersecato con il confine comunale, misura 2,77 km². Il capitolo 7 mostra quanto i risultati dipendano da questa scelta.

Per valutare la SUHI che si otterrebbe dalle mappe stimate, per ogni data stimo la LST di tutte le celle con il modello che non ha visto quella data, e calcolo il riferimento rurale come media della LST stimata pesata per l'area di ciascuna cella che ricade nel riferimento. Confronto poi la SUHI stimata con quella osservata, calcolata con il riferimento ufficiale. È una metrica secondaria, senza regole di decisione; i due stimatori del riferimento differiscono leggermente anche sui dati osservati, e riporto anche questa differenza.

**Interpretabilità.** Un modello accurato non basta: serve sapere su quali predittori si basa, per verificare che abbia appreso relazioni plausibili e non artefatti dei dati. Uso due metodi complementari:

- **SHAP** (Lundberg e Lee, 2017) attribuisce a ciascun predittore una parte della differenza tra la previsione di una cella e la previsione media, in modo che la somma dei contributi ricostruisca esattamente la previsione. Per gli ensemble di alberi esiste un algoritmo esatto ed efficiente, TreeSHAP (Lundberg et al., 2020), che applico al modello M3 finale su 26.400 coppie cella-data, 800 per data.
- **Importanza per permutazione**: mescolo i valori di un gruppo di predittori all'interno di ogni data e misuro di quanto aumenta l'errore fuori fold di M2 e M3. Mescolare all'interno della data misura l'informazione che il gruppo porta sulle differenze tra celle della stessa scena; per questo i predittori costanti entro una data, come l'elevazione solare, non sono misurabili con questo metodo.

I contributi sono raggruppati in otto gruppi tematici: Sentinel-3, vegetazione, terreno, geometria solare, edificato, luminosità ottica, acqua, agricolo e suolo nudo. Quando due predittori sono fortemente correlati, il modello può usare indifferentemente l'uno o l'altro e l'importanza si divide tra i due in modo in parte arbitrario: per questo leggo i risultati per gruppi più che per singolo predittore. Entrambi i metodi descrivono come il modello usa i predittori, non effetti causali.
