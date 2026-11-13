# 8. La piattaforma Web GIS

Un modello diventa utile quando i suoi risultati arrivano a chi li usa, con le informazioni necessarie per interpretarli correttamente. Le mappe del progetto sono consultabili in una piattaforma Web GIS sviluppata nel corso dello stage: un frontend React e TypeScript con OpenLayers e un backend Python con FastAPI. La piattaforma mostra anche le osservazioni delle stazioni meteorologiche, i confini comunali e un'area di interesse disegnata dall'utente; qui descrivo solo la parte dedicata alla temperatura della superficie e alla SUHI.

## 8.1 Che cosa pubblica oggi

Oggi la piattaforma pubblica le mappe delle analisi esplorative del capitolo 7, per ciascuna delle 33 date della coorte. Ogni mappa dichiara sempre la propria natura:

- **osservata:** la LST Landsat;
- **derivata:** la componente spaziale A e la SUHI, calcolate dalla LST osservata;
- **di modello:** A stimata e SUHI stimata, somma delle stime di A e B;
- **di spiegazione:** il contributo SHAP di ciascun gruppo di predittori.

Per la data scelta la piattaforma riporta anche i valori di scena (mediana comunale, riferimento rurale, B osservato e stimato) e l'errore della componente A. Ogni layer ha una scala dei colori comune a tutte le date, e le mappe SHAP condividono la stessa scala, così da poter confrontare i gruppi (figura 7). Le celle senza LST valida o senza un predittore completo restano vuote: nulla viene riempito.

**[FIGURA 7 — pacchetto della prima versione: `figura_09_mappe_modello.png`]**

*Figura 7. Mappe della componente A per il 15 agosto 2026: anomalia osservata e stimata da XGBoost in cross-fitting temporale (la data non è nell'addestramento; MAE della data 1,44 °C) e contributi SHAP dei gruppi vegetazione ed edificato, sulla stessa scala. Celle da 100 m, EPSG:32632.*

Le mappe di modello sono prodotte da XGBoost con un cross-fitting temporale: ogni data è stimata da un modello addestrato senza il suo fold temporale. Gli stessi luoghi, però, compaiono nell'addestramento in altre date, quindi queste mappe non sono spazialmente indipendenti; il loro MAE medio per A è 1,18 °C. Ho preferito XGBoost al Random Forest perché i suoi valori SHAP esatti si sommano esattamente alla stima mostrata, così che la mappa e la sua spiegazione siano coerenti cella per cella.

## 8.2 Come le mappe arrivano all'utente

Le scelte di pubblicazione seguono gli stessi principi della pipeline (capitolo 3):

- **Le mappe sono file, non tabelle del database.** Sono prodotte dalla pipeline, con il proprio manifest, e lette dal backend in sola lettura. Il database resta riservato ai dati osservati.
- **Ogni file è verificato prima di essere servito.** Il backend controlla l'hash SHA-256 di ogni mappa rispetto al manifest: una mappa modificata o corrotta non viene mostrata.
- **Le trasformazioni di coordinate sono esplicite.** La griglia in EPSG:32632 è riproiettata in Web Mercator (EPSG:3857) nel browser, con proj4, senza affidarsi a una proiezione implicita.
- **La natura del dato è sempre dichiarata.** L'utente vede in ogni momento se sta guardando un'osservazione, un valore derivato, un'uscita del modello o una spiegazione.

## 8.3 Il passo successivo: le mappe dell'ipotesi 1

Le mappe dell'ipotesi 1, cioè la LST stimata da M1 nei 179 giorni senza Landsat utilizzabile e la SUHI ricavata, non sono ancora state prodotte. L'architettura le supporta già: si tratta di nuovi file con lo stesso formato e la stessa verifica. Prima di pubblicarle, però, vanno risolti tre aspetti emersi dai risultati:

1. **Etichettatura.** Sono stime di modello in giorni senza alcuna osservazione Landsat: devono essere distinte con chiarezza dalle mappe delle date osservate, e accompagnate dall'errore atteso misurato nel test esterno.
2. **Stagione.** I giorni invernali sono i più lontani dai dati di addestramento: le loro mappe vanno segnalate come più incerte, anche se il Ridge ha retto sulle quattro scene invernali del test esterno.
3. **Scelta del modello per la SUHI.** M1 è il modello migliore per la LST, ma gli alberi sono risultati migliori sulla SUHI ricavata (paragrafo 5.4). Pubblicare la SUHI con un modello diverso da quello della LST, o combinarli, richiederebbe una nuova verifica con regole fissate in anticipo.
