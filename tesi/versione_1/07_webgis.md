# 7. La piattaforma Web GIS

Le mappe del modello sono consultabili in una piattaforma Web GIS sviluppata nel progetto: un frontend React e TypeScript con OpenLayers e un backend Python con FastAPI. La piattaforma mostra anche le osservazioni delle stazioni meteorologiche, i confini comunali e un'area di interesse disegnata dall'utente; qui descrivo solo la parte dedicata alla SUHI.

Per ciascuna delle 33 acquisizioni del modello, l'utente sceglie una mappa e ne dichiara sempre la natura:

- **osservata:** la LST Landsat;
- **derivate:** la componente A e la SUHI calcolate dalla LST osservata;
- **di modello:** A prevista e SUHI prevista (A prevista più B prevista);
- **di spiegazione:** il contributo SHAP di ciascun gruppo di predittori.

Per la data scelta la piattaforma riporta anche i valori di scena (mediana comunale, riferimento rurale, B osservato e previsto) e l'errore della componente A. Ogni layer ha una scala dei colori comune a tutte le date, e le mappe SHAP condividono la stessa scala, così da poter confrontare i gruppi. Le celle senza LST valida o senza un predittore completo restano vuote: nulla viene riempito.

**[FIGURA 6 — pacchetto: `figura_09_mappe_modello.png`]**

*Figura 6. Mappe della componente A per il 15 agosto 2026: anomalia osservata e prevista da XGBoost in cross-fitting temporale (la data non è nel training; MAE della data 1,44 °C) e contributi SHAP dei gruppi vegetazione ed edificato, sulla stessa scala. Celle da 100 m, EPSG:32632.*

Le mappe di modello sono prodotte da XGBoost con un cross-fitting temporale: ogni data è stimata da un modello addestrato senza il suo fold temporale. Gli stessi luoghi, però, compaiono nell'addestramento in altre date, quindi queste mappe non sono spazialmente indipendenti; il loro MAE medio per A è 1,18 °C. Ho preferito XGBoost al Random Forest perché i suoi valori SHAP esatti si sommano esattamente alla previsione mostrata.

Le mappe non sono salvate nel database: sono file prodotti dalla pipeline e letti dal backend in sola lettura, dopo la verifica dell'hash SHA-256. La griglia in EPSG:32632 è riproiettata esplicitamente in Web Mercator (EPSG:3857) nel browser, con proj4.
