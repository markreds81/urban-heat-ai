# 4. Metodo

## 4.1 Il problema di apprendimento

Il compito è una regressione supervisionata. L'unità di osservazione è una coppia cella-data: una cella da 100 m del comune in una delle acquisizioni Landsat. Il valore da stimare (target) è la SUHI della cella in quella data; gli ingressi sono descrittori della superficie, del terreno e della scena, ricavati da dati diversi dalla temperatura.

Il target è definito, per ogni cella *x* e acquisizione *t*, come:

SUHI(x,t) = LST(x,t) − LST_rurale(t)

espresso in °C, conservando le anomalie negative. LST_rurale è la media della LST, pesata per area, sul riferimento rurale nella stessa acquisizione. Il riferimento è quello preparato nel progetto QGIS: terreno agricolo (classe 40 di WorldCover), ad almeno 500 m dall'edificato e a una quota tra 230 e 270 m, la fascia altimetrica della città. Intersecato con il confine comunale, misura 2,77 km². Contribuiscono solo i pixel Landsat rurali per almeno l'80% della loro superficie, e i pixel validi devono coprire almeno l'80% del riferimento; altrimenti la scena resta senza riferimento.

Quattro caratteristiche rendono il problema più difficile di quanto dica il numero di righe, e hanno guidato tutte le scelte di questo capitolo:

1. **Pochi esempi indipendenti.** Il dataset della componente spaziale conta 1.187.114 coppie cella-data, ma le date sono solo 33. Le celle della stessa scena condividono il meteo, la stagione e l'ora del passaggio: dal punto di vista dell'informazione sul tempo, gli esempi indipendenti sono 33, non oltre un milione.
2. **Autocorrelazione spaziale e temporale.** Celle vicine hanno valori simili, e scene a pochi giorni di distanza si somigliano. Una validazione che non ne tenga conto premia la memoria del modello invece della sua capacità di generalizzare (paragrafo 4.5).
3. **Etichetta dipendente da una scelta.** Il target dipende dalla definizione del riferimento rurale, che non è un dato osservato ma una scelta metodologica. Il capitolo 6 mostra che questa scelta pesa più di quella del modello.
4. **Dati mancanti non casuali.** Le nubi eliminano intere scene o parti di esse, soprattutto d'inverno. Ho stabilito di non imputare alcun valore: una riga con un ingresso mancante non entra nel dataset, e il modello non produce una stima dove manca un predittore.

## 4.2 Dalla baseline alla scomposizione del target

Il primo modello, che uso come baseline, stimava la SUHI direttamente. Richiedeva l'acquisizione Sentinel-2 più recente entro 72 ore prima della scena, una temperatura diurna Sentinel-3 SLSTR fino a un'ora prima, il meteo di una stazione urbana (ITIS, SkyTel o, nelle settimane in cui era attiva, AirQino) e le covariate statiche; senza uno di questi input non produceva stime. Per questi requisiti le date con input completi erano 30. Blocchi interi di 8 giorni erano assegnati una sola volta ad addestramento (16 date), validazione (7) e test (7, in aprile, giugno e luglio 2026), senza separazione spaziale. Sulla validazione si sceglieva tra un modello Ridge e due configurazioni di gradient boosting, e il modello scelto era addestrato sulle sole 16 date di addestramento.

L'analisi dei suoi errori ha cambiato la formulazione del problema. Il 74% dell'errore quadratico sul test era uno scarto costante per data: il modello sbagliava soprattutto il livello complessivo di ciascuna scena, non la differenza tra una cella e l'altra. Errori di questo tipo indicano che il target mescola due fenomeni con proprietà statistiche diverse. Ho quindi scomposto il target in modo esatto:

SUHI(x,t) = A(x,t) + B(t)
A(x,t) = LST(x,t) − mediana comunale LST(t)
B(t) = mediana comunale LST(t) − LST_rurale(t)

La componente spaziale A indica quali parti del comune sono più calde o più fredde della mediana comunale; non dipende dal riferimento rurale. L'intensità di scena B è un solo valore per acquisizione e contiene tutta la dipendenza dal riferimento. La figura 2 mostra la scomposizione per il 15 agosto 2026: la mediana comunale è 39,6 °C, il riferimento 50,6 °C, quindi B = −11,02 °C.

**[FIGURA 2 — pacchetto: `figura_02_scomposizione.png`]**

*Figura 2. Scomposizione della SUHI nell'acquisizione Landsat del 15 agosto 2026: LST osservata, componente spaziale A e SUHI rispetto al riferimento rurale adottato. B = mediana comunale − riferimento = −11,02 °C è costante sulla scena, per cui SUHI = A + B. Celle da 100 m, EPSG:32632; celle vuote: LST non valida.*

Dal punto di vista dell'apprendimento, la scomposizione separa la variabilità entro la scena da quella tra scene, in modo analogo ai modelli a effetti misti, che distinguono un effetto di gruppo dalle variazioni interne al gruppo. I due sottoproblemi hanno dimensioni molto diverse e vanno trattati in modo diverso:

- **A** è un problema ricco di dati: centinaia di migliaia di celle con un target che varia da cella a cella. Può sostenere modelli flessibili, come gli ensemble di alberi.
- **B** è un problema con soli 33 esempi, uno per scena. Richiede modelli semplici e fortemente regolarizzati, perché un modello complesso imparerebbe a memoria le singole date.

Un modello diretto deve imparare entrambe le cose insieme, e con 16 date di addestramento il livello di scena resta poco vincolato. La scomposizione permette inoltre di misurare separatamente quanta parte dell'errore finale dipende da ciascuna componente (paragrafo 5.3).

## 4.3 Costruzione del dataset

L'etichetta di ogni cella da 100 m è la media d'area della LST dei pixel Landsat chiari (senza nubi, cirri, ombre, neve o acqua), con incertezza ≤3 K, se coprono almeno l'80% della cella. A ricavata da una mediana calcolata solo su una parte del comune sarebbe distorta, perché le nubi non coprono il territorio a caso. Per questo uso solo le scene con almeno l'80% delle celle comunali valide: 33 su 96, tutte con riferimento rurale disponibile, quindi con B osservato.

Soglie e risoluzione sono scelte di studio, fissate prima di calcolare qualsiasi punteggio, non valori ottimali dimostrati. Fissarle prima evita di sceglierle, anche involontariamente, in base ai risultati.

## 4.4 Predittori

Ogni predittore traduce in una variabile numerica un meccanismo fisico che può influire sulla temperatura della superficie. La regola più importante riguarda ciò che resta fuori: nessuna temperatura entra nel modello come predittore, né la LST, né il riferimento rurale, né la temperatura dell'aria del modello primario. Includerle significherebbe dare al modello una versione del target stesso tra gli ingressi (paragrafo 4.5).

La componente A usa 28 predittori (*feature*) di superficie e terreno, in cinque famiglie:

- **terreno**, dal DTM a 10 m: quota (`elevation`, m), pendenza (`slope`, gradi) ed esposizione, espressa come componenti nord ed est della normale al versante (`northness`, `eastness`). L'esposizione è codificata con due componenti continue invece che con un angolo, perché un angolo di 359° e uno di 1° indicano quasi la stessa direzione ma sono numericamente lontani;
- **copertura del suolo**: distanza dall'edificato (`builtup_distance`, m) e frazioni della cella occupate dalle otto classi WorldCover presenti nel comune (`landcover_10`, …, `landcover_90`). Le frazioni descrivono le celle miste meglio di una sola classe dominante;
- **geometria solare**: elevazione del sole (`solar_elevation`) e coseno dell'angolo di incidenza dei raggi sul versante (`cos_incidence`). Il secondo varia da cella a cella e descrive quanta radiazione riceve il versante; il primo è costante entro una scena e permette al modello di regolare l'ampiezza delle anomalie in base alla stagione;
- **indici spettrali** da Sentinel-2: vegetazione (`ndvi`), edificato (`ndbi`), acqua (`mndwi`) e luminosità ottica (`brightness`). Sono le sole variabili che cambiano nel tempo per ogni cella, e descrivono lo stato attuale della superficie;
- **contesto**: medie focali su finestre di 300 e 900 m di NDVI, NDBI, frazione edificata e frazione arborea (`ndvi_ctx300`, …, `tree_ctx900`), più la frazione d'acqua a 900 m (`water_ctx900`). La temperatura di una cella dipende anche da ciò che la circonda; queste variabili descrivono il vicinato a due scale.

Gli indici provengono da un composito mediano delle acquisizioni Sentinel-2 chiare (classi SCL 4 e 5) entro ±15 giorni dalla scena. Il composito riduce l'effetto di nubi residue e acquisizioni mancanti, ma la finestra comprende anche immagini successive all'acquisizione Landsat: la stima è quindi retrospettiva, non utilizzabile in tempo reale.

La componente B usa descrittori dell'intera scena, ricavati dallo stesso composito: NDVI e NDBI medi del riferimento rurale (`ndvi_rural`, `ndbi_rural`) e le loro mediane comunali (`ndvi_municipal`, `ndbi_municipal`), più l'elevazione solare (`solar_elevation`) e la fase annuale. La fase è codificata come seno e coseno del giorno dell'anno (`doy_sin`, `doy_cos`), così che il 31 dicembre e il 1° gennaio risultino vicini. Il modello più semplice usa solo il contrasto di NDVI tra comune e riferimento (`ndvi_contrast`). Temperatura e umidità dell'aria delle stazioni ITIS e SkyTel (`air_temperature`, `relative_humidity`) entrano solo in un'ablazione: per ogni scena uso la lettura appaiata di temperatura e umidità più recente entro 30 minuti prima dell'acquisizione e ne prendo la mediana sulle stazioni. Il meteo manca per le ultime tre scene di ottobre 2026, per cui l'ablazione riguarda 30 scene.

## 4.5 Prevenzione del leakage

Si parla di *leakage* quando durante l'addestramento o la valutazione il modello accede a informazioni che non avrebbe al momento dell'uso. Il risultato sono prestazioni stimate migliori di quelle reali (Kaufman et al., 2012). Con dati spaziali e temporali le occasioni di leakage sono molte, e ciascuna richiede una contromisura specifica. La tabella 2 le riassume; quelle non eliminate sono dichiarate come limiti.

*Tabella 2. Fonti di leakage considerate e contromisure adottate.*

| Fonte | Rischio | Contromisura |
|---|---|---|
| Target tra i predittori | LST, riferimento rurale o temperatura dell'aria come ingressi rivelerebbero il target | Nessuna temperatura tra i predittori; la mediana comunale fa parte del target, non degli ingressi |
| Autocorrelazione temporale | Celle della stessa data, o di date vicine, in addestramento e test | Blocchi di 8 giorni ed embargo di 24 ore (il comune è spesso acquisito in giorni consecutivi, da orbite adiacenti: per esempio il 9 e il 10 aprile 2026) |
| Autocorrelazione spaziale | Celle confinanti in addestramento e test | Blocchi di 3 × 3 km e buffer di 500 m attorno ai blocchi di test |
| Preprocessing | Standardizzazione calcolata anche sui dati di test | Standardizzazione stimata solo sui dati di addestramento di ciascun fold |
| Informazione futura | Composito Sentinel-2 con immagini successive alla scena | Non eliminata: la stima è dichiarata retrospettiva |
| Scelta del modello | La stessa validazione stima l'errore e sceglie la configurazione | Iperparametri fissati a priori, poche configurazioni; ottimismo residuo dichiarato |

## 4.6 Modelli

**Componente A.** Confronto tre famiglie di modelli, scelte perché rappresentano tre modi diversi di trattare la relazione tra predittori e target:

- **Ridge** (Hoerl e Kennard, 1970) è una regressione lineare con una penalità sulla grandezza dei coefficienti, che riduce l'instabilità quando i predittori sono correlati, come in questo caso. I predittori sono standardizzati e la penalità è fissata ad alpha = 1. Serve da riferimento lineare: misura quanto della relazione si possa spiegare senza interazioni.
- **Random Forest** (Breiman, 2001) è una media di molti alberi di regressione, ciascuno addestrato su un campione diverso di righe e, a ogni divisione, su un sottoinsieme di predittori. La media riduce la varianza dei singoli alberi. Uso 200 alberi con almeno 20 osservazioni per foglia; ogni albero vede il 30% delle righe e, a ogni divisione, un terzo dei predittori.
- **XGBoost** (Chen e Guestrin, 2016) costruisce gli alberi in sequenza: ogni nuovo albero corregge gli errori residui dei precedenti, con un passo di apprendimento piccolo che rende il processo graduale. Uso 600 iterazioni con passo 0,05, profondità massima 6, peso minimo per foglia 20, sottocampionamento dell'80% di righe e colonne e regolarizzazione L2 pari a 1.

Su dati tabellari di dimensioni medie gli ensemble di alberi restano in genere più accurati delle reti neurali profonde (Grinsztajn et al., 2022). Con predittori tabellari, 33 date e l'esigenza di interpretare il modello, non ho usato il deep learning.

Gli iperparametri sono fissati a priori, senza ottimizzazione. Con 33 date, una validazione annidata, cioè una seconda validazione interna per scegliere gli iperparametri, lascerebbe troppe poche date in ciascun fold interno. Ottimizzare invece sulla stessa validazione che stima l'errore renderebbe quella stima ottimistica. Ho preferito valori ragionevoli e prudenti: foglie con almeno 20 osservazioni, sottocampionamento, passo di apprendimento piccolo.

Due accorgimenti riguardano il peso delle date. Le scene hanno numeri diversi di celle valide: senza correzione, le scene più limpide dominerebbero l'addestramento. Per questo ogni data ha lo stesso peso totale. Inoltre, per contenere il costo di calcolo, in ogni fold l'addestramento usa al massimo 20.000 celle per data, estratte a caso con un seme fisso. Il riferimento minimo è l'anomalia zero, che prevede per ogni cella la mediana comunale: un modello utile deve batterla nettamente.

**Componente B.** Con 33 esempi la scelta è guidata dal rischio di sovradattamento. I candidati, fissati a priori, sono in ordine di complessità crescente:

1. la media di B nelle date di addestramento, che ignora ogni informazione sulla scena;
2. una regressione lineare sul solo contrasto di NDVI;
3. un Ridge (alpha = 1, predittori standardizzati) sui descrittori Sentinel-2 e di fase;
4. lo stesso Ridge con l'aggiunta del meteo urbano, valutato solo come ablazione.

Il modello primario è il migliore tra i primi tre. Non ho considerato modelli ad alberi per B: con 33 valori un albero isolerebbe gruppi di pochissime date.

## 4.7 Validazione

Celle vicine e date vicine sono correlate: una suddivisione casuale delle righe metterebbe in addestramento e in test celle quasi identiche e sovrastimerebbe le prestazioni (Roberts et al., 2017). Per la componente A uso quindi una validazione incrociata spazio-temporale a cinque fold "diagonali":

1. **Blocchi temporali.** Le date sono raggruppate in blocchi di 8 giorni, assegnati ai cinque fold temporali.
2. **Blocchi spaziali.** Il comune è diviso in blocchi di 3 × 3 km, assegnati ai cinque fold spaziali.
3. **Test.** Il test del fold *k* contiene le righe che appartengono sia al fold temporale *k* sia al fold spaziale *k*: è la "diagonale" della tabella tempo × spazio.
4. **Addestramento.** Esclude tutto il fold temporale *k*, le celle entro 500 m dai blocchi spaziali di test e le acquisizioni entro 24 ore da una data di test.

Ogni previsione riguarda così una data non vista e un luogo a più di 500 m dai dati di addestramento. Il prezzo è che solo una parte delle righe viene valutata: 239.490 coppie cella-data su 1.187.114, distribuite però su tutte le 33 date. In ogni fold l'addestramento usa da 25 a 27 date. Le assegnazioni ai fold sono deterministiche: blocchi e date sono ordinati secondo un hash SHA-256 con un seme fisso, così che ogni esecuzione produca esattamente la stessa suddivisione.

Riporto MAE, RMSE e R² su tutte le righe valutate. Poiché le scene hanno numeri molto diversi di celle, la metrica principale è il **MAE per data**: calcolo il MAE di ciascuna data e ne faccio la media, dando a ogni scena lo stesso peso. Riporto anche l'R² mediano per data, che misura quanto bene il modello ordina le celle all'interno di una scena, e il MAE sulle sole celle del poligono urbano, la zona di maggiore interesse applicativo.

Per la componente B uso un leave-one-block-out: a turno si esclude un blocco di 8 giorni, si addestra sui rimanenti (con lo stesso embargo di 24 ore) e si stima B per le date escluse.

La SUHI è ricomposta su ogni cella valutata come somma delle due stime fuori fold, nessuna delle quali ha visto la data. Per attribuire l'errore alle due componenti sostituisco a turno una stima con il valore osservato: l'errore che resta con B esatto è dovuto ad A, quello che resta con A esatto è dovuto a B.

Per confrontare due configurazioni, per esempio con e senza un gruppo di predittori, uso le stesse righe e la stessa validazione, e calcolo un intervallo di confidenza al 95% della differenza di MAE con un bootstrap a blocchi di 8 giorni: si ricampionano blocchi di date, non singole celle, per rispettare la dipendenza tra le celle della stessa scena.

Poiché la stessa validazione stima l'errore e sceglie tra poche configurazioni per componente, i risultati sono lievemente ottimistici. Le date di test della baseline, già esaminate prima di progettare la scomposizione, rendono il confronto del capitolo 5 una verifica a posteriori, non una prova su dati mai visti.

## 4.8 Interpretabilità

Un modello accurato non basta: serve sapere su quali predittori si basa, per verificare che abbia appreso relazioni plausibili e non artefatti dei dati. La componente A è interpretata, come stabilito a priori, con SHAP (Lundberg e Lee, 2017). SHAP attribuisce a ciascun predittore una parte della differenza tra la previsione di una cella e la previsione media, in modo che la somma dei contributi ricostruisca esattamente la previsione. Per gli ensemble di alberi esiste un algoritmo esatto ed efficiente, TreeSHAP (Lundberg et al., 2020); lo applico al modello XGBoost finale, addestrato su tutte le date, su 26.400 celle-data campionate in modo uniforme per data. I contributi assoluti medi sono raggruppati in sette gruppi tematici: vegetazione, terreno, geometria solare, edificato, luminosità ottica, acqua, agricolo e suolo nudo.

Come controllo indipendente uso l'importanza per permutazione: mescolo i valori di un gruppo di predittori e misuro di quanto aumenta l'errore fuori fold. Mescolo all'interno di ogni data, così da misurare l'informazione che il gruppo porta sulle differenze tra celle della stessa scena; per questo i predittori costanti entro una data, come l'elevazione solare, non sono misurabili con questo metodo.

Entrambi i metodi descrivono come il modello usa i predittori, non effetti causali. Inoltre, quando due predittori sono fortemente correlati, il modello può usare indifferentemente l'uno o l'altro, e l'importanza si divide tra i due in modo in parte arbitrario. Per questo leggo i risultati per gruppi tematici più che per singolo predittore.
