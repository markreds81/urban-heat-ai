# Tabella 3. Fonti di leakage considerate e contromisure adottate

|Fonte|Rischio|Contromisura|
|---|---|---|
|Target tra i predittori|La LST Landsat, il riferimento rurale o la temperatura dell'aria rivelerebbero il target|Nessuna temperatura tra i predittori, salvo la LST Sentinel-3 di un altro sensore; un test automatico lo verifica|
|Autocorrelazione temporale|Celle della stessa data, o di date vicine, in addestramento e test|Blocchi di 8 giorni ed embargo di 24 ore: il comune è spesso acquisito in giorni consecutivi, da orbite adiacenti|
|Autocorrelazione spaziale|Celle confinanti in addestramento e test|Blocchi di 3 × 3 km e fascia di esclusione di 500 m attorno ai blocchi di test|
|Valori Sentinel-3 condivisi|Lo stesso pixel da 1 km in addestramento e test|Esclusione dell'intero fold temporale: nessun valore Sentinel-3 della data di test è visto in addestramento|
|Preprocessing|Standardizzazione calcolata anche sui dati di test|Standardizzazione stimata solo sui dati di addestramento di ciascun fold|
|Informazione futura|Composito Sentinel-2 e Sentinel-3 successivi alla scena|Non eliminata: la stima è dichiarata retrospettiva|
|Scelta del modello|La stessa validazione stima l'errore e sceglie la configurazione|Iperparametri e confronti fissati a priori; test esterno su scene mai usate|
