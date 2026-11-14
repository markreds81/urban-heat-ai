# 3. Infrastruttura dati e riproducibilità

Un modello di Machine Learning è affidabile quanto lo sono i dati da cui impara e il processo che lo produce. Questo capitolo descrive le tre scelte che rendono i risultati della tesi verificabili: un database che conserva la provenienza di ogni osservazione, una pipeline in cui ogni esecuzione è ripetibile e controllata, e un protocollo sperimentale registrato prima di eseguire qualsiasi addestramento.

## 3.1 Database, importazione e provenienza

Tutti i dati osservati sono conservati in un database PostgreSQL con estensione PostGIS (PostGIS Project Steering Committee, 2025). Uno schema di *staging* conserva i dati delle stazioni così come sono stati consegnati; lo schema operativo `uhai` contiene i dati normalizzati, letti dai modelli e dalla piattaforma.

Le consegne satellitari (CSV compressi con metadati JSON) sono importate da script Python dedicati, senza tabelle intermedie. Ogni file è letto in streaming, calcolandone l'hash SHA-256 e confrontando i conteggi scritti con quelli dichiarati, in un'unica transazione: un errore annulla l'intero file. Un prodotto corretto genera un nuovo record senza sovrascrivere le osservazioni esistenti; gli originali restano fuori dal database.

Ogni osservazione è collegata alla propria acquisizione, al file consegnato e alla griglia sorgente. Le griglie Landsat e Sentinel-2 conservano il CRS nativo (EPSG:32632 o EPSG:32633), mentre i centri dei pixel sono trasformati esplicitamente in EPSG:32632. I pixel Sentinel-3 conservano il centro nativo in EPSG:4326, senza alcuna griglia artificiale. I quattro layer del progetto QGIS (QGIS Development Team, 2026) – maschera rurale, confine comunale, poligono urbano e statistiche di quota – sono importati nel loro CRS originale, EPSG:3003, insieme agli hash delle sorgenti; un controllo pixel per pixel su 12.528.376 celle non ha trovato differenze rispetto agli originali.

## 3.2 Pipeline del modello

La pipeline è una sequenza di script Python basati su GDAL (GDAL/OGR contributors, 2025), rasterio, scikit-learn (Pedregosa et al., 2011), XGBoost (Chen e Guestrin, 2016) e SHAP (Lundberg e Lee, 2017) ed è così suddivisa:

1. verifica di fattibilità (fase 0), che conta solo le coperture;
2. costruzione del dataset, che aggiunge Sentinel-3 alle celle già etichettate;
3. addestramento e validazione dei modelli;
4. conteggio dei giorni mappabili;
5. costruzione delle scene del test esterno;
6. test esterno.

Ogni fase segue queste regole:

- **Ogni esecuzione scrive in una cartella nuova** e rifiuta di sovrascrivere una cartella esistente. Vi copia il codice usato e il protocollo, e registra parametri, versioni delle librerie e un manifest con l'hash SHA-256 di ogni file prodotto.
- **Ogni esecuzione verifica gli hash dei propri ingressi** prima di leggerli: se un dataset o il protocollo sono cambiati, si ferma.
- **Il database è solo letto.** Nessuna fase dell'esperimento modifica tabelle o osservazioni.
- **Nessun valore mancante viene imputato.** Una cella senza un ingresso valido non entra nel dataset e non riceve una stima.

Il codice è coperto da test unitari che verificano le regole che, se sbagliate, invaliderebbero i risultati senza produrre errori visibili: l'assegnazione dei pixel Sentinel-3 alle celle, la scelta del granulo, la regola di qualità, la stima della calibrazione, la correzione statistica dei confronti, il peso delle celle nel riferimento rurale e l'assenza di qualsiasi temperatura tra i predittori. Sono 16 test per l'ipotesi 2, oltre a quelli delle pipeline precedenti.

Infine, tutti i numeri della tesi provengono da pacchetti di risultati generati da script, che verificano gli hash dei run da cui leggono, producono figure e tabelle e non riaddestrano nulla.

## 3.3 Il protocollo sperimentale

Con poche date e molte scelte possibili (finestre temporali, soglie, modelli, metriche), il rischio maggiore non è un errore di calcolo ma la tentazione di adattare le scelte ai risultati, anche involontariamente. Ogni scelta fatta dopo aver visto un punteggio rende quel punteggio ottimistico.

Per questo, prima di eseguire qualsiasi addestramento, ho definito un protocollo sperimentale che fissava i seguenti punti:

- la domanda di ricerca e i due quesiti verificabili su covariate e non linearità (paragrafo 1.3);
- la coorte di scene da usare e le regole di qualità di Sentinel-3 e delle covariate (paragrafi 2.5 e 4.3);
- le tre regole per assegnare la LST di Sentinel-3 a ciascuna cella da 100 m, compresa la soglia di fattibilità sotto cui l'esperimento si sarebbe fermato (paragrafo 4.2);
- la scala dei modelli da confrontare, con gli iperparametri già decisi (paragrafo 4.4);
- lo schema di validazione incrociata e i confronti principali (paragrafo 4.6);
- la metrica, il metodo per stimarne l'incertezza e le soglie con cui ogni confronto sarebbe stato dichiarato confermato, smentito o non conclusivo (paragrafo 4.7).

Perché fissare queste scelte prima, invece di scegliere semplicemente ciò che funziona meglio? Non perché sperimentare e aggiustare il tiro sia sbagliato: è esattamente quello che ho fatto nelle analisi del capitolo 7, dichiarandole come **esplorative**. Il problema riguarda solo il momento in cui un risultato viene usato per affermare che un metodo funziona. Se la scelta del modello, della soglia o della metrica viene presa _dopo_ aver visto il punteggio che quella scelta produce, il punteggio finale non misura più quanto il metodo funzioni su dati nuovi: misura quanto si è stati abili a scegliere, con il senno di poi, ciò che andava meglio proprio su quei dati. È come spostare il bersaglio dopo aver tirato la freccia, per farla sembrare centrata.

Con solo 33 date indipendenti e molte scelte possibili — quale modello, quale soglia, quale finestra temporale, quale metrica — il rischio è concreto: provando abbastanza combinazioni, qualcuna otterrà per puro caso un punteggio ottimo, senza che questo dica nulla sulla sua reale capacità di generalizzare. È lo stesso motivo per cui, più avanti, anche i soli tre confronti principali fissati in anticipo richiedono una correzione statistica (paragrafo 4.7): se persino confronti dichiarati prima dei risultati vanno corretti, un confronto scelto dopo aver visto tutte le alternative possibili non sarebbe più correggibile in alcun modo. È quanto è successo, in piccolo, con il modello diretto: la sua diagnosi degli errori (paragrafo 7.1) ha motivato la scomposizione in A e B; per questo quel confronto, per quanto istruttivo, non può contare come una prova (paragrafo 7.2).

Il protocollo non vieta quindi di esplorare: separa il lavoro in una **fase esplorativa**, in cui si prova e si impara dai risultati, da una **fase confermativa**, in cui le regole sono fissate prima di guardare qualsiasi punteggio, cosicché il risultato finale sia una stima onesta e non un numero scelto a posteriori.

Due aggiunte successive hanno seguito la stessa disciplina, pur arrivando dopo i primi risultati. Alcuni chiarimenti, scritti subito dopo la sola verifica di fattibilità e prima di qualsiasi addestramento, hanno precisato punti che il testo lasciava ambigui, come l'elenco esatto degli ingressi Sentinel-3, senza cambiare domanda, modelli o regole. Il test esterno, invece, è stato aggiunto dopo aver visto i verdetti della validazione incrociata: le sue regole sono però identiche a quelle già fissate, e sono state scritte prima di leggere qualsiasi valore delle scene di test (paragrafo 4.6).

Il protocollo non elimina un limite: le 33 date della coorte erano già state usate nelle analisi esplorative del capitolo 7. La validazione incrociata è quindi una verifica a protocollo fissato su dati già noti; solo il test esterno usa scene mai usate da alcun modello.

## 3.4 Controlli che hanno fermato errori reali

I controlli automatici si sono rivelati necessari più di una volta.

**Righe e colonne scambiate.** Nella prima esecuzione delle analisi esplorative sulla componente spaziale, righe e colonne delle celle Sentinel-2 erano scambiate e gli indici spettrali risultavano associati a celle sbagliate. Il modello girava senza errori e produceva numeri plausibili. Ho marcato quei run come invalidati, e i pacchetti di risultati li rifiutano; ho poi aggiunto un test di regressione e un controllo che interrompe la costruzione del dataset se Sentinel-2 copre meno del 95% delle celle comunali (oggi il 99,97%).

**Fold diversi da quelli dichiarati.** Il protocollo richiede che l'ipotesi 2 usi esattamente i fold della validazione già esistente. Dopo l'esecuzione ho verificato riga per riga che le 237.144 righe di test abbiano lo stesso fold temporale e spaziale: nessuna differenza.

**Riferimento rurale incompleto.** Costruendo i pesi del riferimento rurale per cella, un controllo ha fermato l'esecuzione perché le celle comunali non coprivano tutto il riferimento: lo 0,46% della sua area cade in celle di confine il cui centro è fuori dal comune, quindi prive di etichette e predittori. Ho trasformato il controllo in una soglia di integrità del 99% e riportato la frazione coperta, invece di ignorare la differenza.

**Figure sbagliate.** Anche le figure sono controllate prima dell'uso. Nella prima versione dello schema della validazione (figura 2) i blocchi spaziali di test erano colorati come dati di addestramento, mentre sono esclusi in tutte le date: lo schema avrebbe descritto una validazione meno rigorosa di quella eseguita.

Nessuno di questi errori avrebbe prodotto un messaggio di errore: sarebbero diventati risultati sbagliati. È la ragione per cui la pipeline è costruita per fermarsi invece che per proseguire.
