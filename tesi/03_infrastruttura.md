# 3. Infrastruttura dati e riproducibilità

Un modello di Machine Learning è affidabile quanto i dati da cui impara e quanto il processo che lo produce. Questo capitolo descrive le tre scelte che rendono i risultati della tesi verificabili: un database che conserva la provenienza di ogni osservazione, una pipeline in cui ogni esecuzione è ripetibile e controllata, e un protocollo sperimentale registrato prima di eseguire qualsiasi addestramento.

## 3.1 Database, importazione e provenienza

Tutti i dati osservati sono conservati in un database PostgreSQL con estensione PostGIS (PostGIS Project Steering Committee, 2025). Uno schema di *staging* conserva i dati delle stazioni così come sono stati consegnati; lo schema operativo `uhai` contiene i dati normalizzati, letti dai modelli e dalla piattaforma.

Le consegne satellitari (CSV compressi con metadati JSON) sono importate da script Python dedicati, senza tabelle intermedie. Ogni file è letto in streaming, calcolandone l'hash SHA-256 e confrontando i conteggi scritti con quelli dichiarati, in un'unica transazione: un errore annulla l'intero file. Un prodotto corretto genera un nuovo record senza sovrascrivere le osservazioni esistenti; gli originali restano fuori dal database.

Ogni osservazione è collegata alla propria acquisizione, al file consegnato e alla griglia sorgente. Le griglie Landsat e Sentinel-2 conservano il CRS nativo (EPSG:32632 o EPSG:32633), mentre i centri dei pixel sono trasformati esplicitamente in EPSG:32632. I pixel Sentinel-3 conservano il centro nativo in EPSG:4326, senza alcuna griglia artificiale. I quattro layer del progetto QGIS (QGIS Development Team, 2026) – maschera rurale, confine comunale, poligono urbano e statistiche di quota – sono importati nel loro CRS originale, EPSG:3003, insieme agli hash delle sorgenti; un controllo pixel per pixel su 12.528.376 celle non ha trovato differenze rispetto agli originali.

Importazione e accettazione scientifica sono distinte: gli importer verificano integrità e coerenza, ma non dichiarano mai "accettata" una consegna.

## 3.2 Pipeline del modello

La pipeline è una sequenza di script Python basati su GDAL (GDAL/OGR contributors, 2025), rasterio, scikit-learn (Pedregosa et al., 2011), XGBoost (Chen e Guestrin, 2016) e SHAP (Lundberg e Lee, 2017). Per l'ipotesi 2 le fasi sono sei, ciascuna con il proprio script:

1. verifica di fattibilità (fase 0), che conta solo le coperture;
2. costruzione del dataset, che aggiunge Sentinel-3 alle celle già etichettate;
3. addestramento e validazione dei modelli;
4. conteggio dei giorni mappabili;
5. costruzione delle scene del test esterno;
6. test esterno.

Le regole comuni a tutte le fasi sono quattro:

- **Ogni esecuzione scrive in una cartella nuova** e rifiuta di sovrascrivere una cartella esistente. Vi copia il codice usato e il protocollo, e registra parametri, versioni delle librerie e un manifest con l'hash SHA-256 di ogni file prodotto.
- **Ogni esecuzione verifica gli hash dei propri ingressi** prima di leggerli: se un dataset o il protocollo sono cambiati, si ferma.
- **Il database è solo letto.** Nessuna fase dell'esperimento modifica tabelle o osservazioni.
- **Nessun valore mancante viene imputato.** Una cella senza un ingresso valido non entra nel dataset e non riceve una stima.

Il codice è coperto da test unitari che verificano le regole che, se sbagliate, invaliderebbero i risultati senza produrre errori visibili: l'assegnazione dei pixel Sentinel-3 alle celle, la scelta del granulo, la regola di qualità, la stima della calibrazione, la correzione statistica dei confronti, il peso delle celle nel riferimento rurale e l'assenza di qualsiasi temperatura tra i predittori. Sono 16 test per l'ipotesi 2, oltre a quelli delle pipeline precedenti.

Infine, tutti i numeri della tesi provengono da pacchetti di risultati generati da script, che verificano gli hash dei run da cui leggono, producono figure e tabelle e non riaddestrano nulla.

## 3.3 Un protocollo registrato prima dell'esecuzione

Con poche date e molte scelte possibili (finestre temporali, soglie, modelli, metriche), il rischio maggiore non è un errore di calcolo ma la tentazione di adattare le scelte ai risultati, anche involontariamente. Ogni scelta fatta dopo aver visto un punteggio rende quel punteggio ottimistico.

Per l'ipotesi 2 ho quindi scritto un protocollo sperimentale prima di eseguire qualsiasi addestramento. Il protocollo fissa la domanda, i dati, le regole di assegnazione di Sentinel-3, la scala dei modelli, la validazione, la metrica principale e le regole con cui ciascun confronto viene giudicato confermato, smentito o non conclusivo. Ogni versione è registrata in un commit Git, il cui orario dimostra quando è stata scritta. La tabella 3 riassume la sequenza, tutta del 12 novembre 2026.

*Tabella 3. Cronologia del protocollo e delle esecuzioni (12 novembre 2026).*

| Ora | Evento | Commit |
|---|---|---|
| 22:19 | Protocollo approvato: domanda, dati, modelli, validazione, regole di decisione | `19c1538` |
| 22:23 | Fase 0: solo conteggi di copertura, nessun valore di temperatura | — |
| 22:25 | Codice della fase 0 e chiarimenti di implementazione | `14c4b64` |
| 22:28 | Codice di dataset e addestramento | `7092404` |
| 22:31 | Esecuzione: primi punteggi e verdetti | — |
| 23:07 | Conteggio dei giorni mappabili: solo coperture | — |
| 23:12 | Esito registrato; aggiunta al protocollo con obiettivo e regole del test esterno | `e20e25e` |
| 23:18 | Codice del test esterno | `5b9ad58` |
| 23:19 | Esecuzione del test esterno | — |

Due aspetti meritano una precisazione. I chiarimenti delle 22:25 sono stati scritti dopo la fase 0, che contiene solo conteggi di copertura; precisano punti che il testo lasciava ambigui, come l'elenco esatto degli ingressi Sentinel-3, senza cambiare domanda, modelli o regole. Il test esterno, invece, è stato aggiunto dopo aver visto i verdetti della validazione: le sue regole sono però identiche a quelle già fissate e sono state registrate prima di leggere qualsiasi valore delle scene di test.

Il protocollo non elimina un limite: le 33 date della coorte erano già state usate nelle analisi esplorative del capitolo 7. La validazione incrociata è quindi una verifica a protocollo fissato su dati già noti; solo il test esterno usa scene mai usate da alcun modello.

## 3.4 Controlli che hanno fermato errori reali

I controlli automatici si sono rivelati necessari più di una volta.

**Righe e colonne scambiate.** Nella prima esecuzione delle analisi esplorative sulla componente spaziale, righe e colonne delle celle Sentinel-2 erano scambiate e gli indici spettrali risultavano associati a celle sbagliate. Il modello girava senza errori e produceva numeri plausibili. Ho marcato quei run come invalidati, e i pacchetti di risultati li rifiutano; ho poi aggiunto un test di regressione e un controllo che interrompe la costruzione del dataset se Sentinel-2 copre meno del 95% delle celle comunali (oggi il 99,97%).

**Fold diversi da quelli dichiarati.** Il protocollo richiede che l'ipotesi 2 usi esattamente i fold della validazione già esistente. Dopo l'esecuzione ho verificato riga per riga che le 237.144 righe di test abbiano lo stesso fold temporale e spaziale: nessuna differenza.

**Riferimento rurale incompleto.** Costruendo i pesi del riferimento rurale per cella, un controllo ha fermato l'esecuzione perché le celle comunali non coprivano tutto il riferimento: lo 0,46% della sua area cade in celle di confine il cui centro è fuori dal comune, quindi prive di etichette e predittori. Ho trasformato il controllo in una soglia di integrità del 99% e riportato la frazione coperta, invece di ignorare la differenza.

**Figure sbagliate.** Anche le figure sono controllate prima dell'uso. Nella prima versione dello schema della validazione (figura 2) i blocchi spaziali di test erano colorati come dati di addestramento, mentre sono esclusi in tutte le date: lo schema avrebbe descritto una validazione meno rigorosa di quella eseguita.

Nessuno di questi errori avrebbe prodotto un messaggio di errore: sarebbero diventati risultati sbagliati. È la ragione per cui la pipeline è costruita per fermarsi invece che per proseguire.
