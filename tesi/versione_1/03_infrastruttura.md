# 3. Infrastruttura dati e riproducibilità

## 3.1 Database e importazione

Tutti i dati osservati sono conservati in un database PostgreSQL con estensione PostGIS (PostGIS Project Steering Committee, 2025). Uno schema di *staging* conserva i dati delle stazioni così come sono stati consegnati; lo schema operativo `uhai` contiene i dati normalizzati, letti dal modello e dalla piattaforma.

Le consegne satellitari (CSV compressi con metadati JSON) sono importate da script Python dedicati, senza tabelle intermedie. Ogni file è letto in streaming, calcolandone l'hash SHA-256 e confrontando i conteggi scritti con quelli dichiarati, in un'unica transazione: un errore annulla l'intero file. Un prodotto corretto genera un nuovo record senza sovrascrivere le osservazioni esistenti; gli originali restano fuori dal database.

## 3.2 Provenienza e sistemi di riferimento

Ogni osservazione è collegata alla propria acquisizione, al file consegnato e alla griglia sorgente. Le griglie conservano il CRS nativo (EPSG:32632 o EPSG:32633), mentre i centri dei pixel sono trasformati esplicitamente in EPSG:32632. I quattro layer del progetto QGIS (QGIS Development Team, 2026) – maschera rurale, confine comunale, poligono urbano e statistiche di quota – sono importati nel loro CRS originale, EPSG:3003, insieme agli hash delle sorgenti. Un controllo pixel per pixel su 12.528.376 celle non ha trovato differenze rispetto agli originali.

Importazione e accettazione scientifica sono distinte: gli importer verificano integrità e coerenza, ma non dichiarano mai "accettata" una consegna.

## 3.3 Pipeline del modello e riproducibilità

Il modello è una sequenza di script Python basati su GDAL (GDAL/OGR contributors, 2025), rasterio, scikit-learn (Pedregosa et al., 2011), XGBoost e SHAP. Ogni esecuzione scrive in una cartella nuova e registra regole, codice, versioni, hash degli input e previsioni fuori fold. Le regole (soglie di qualità, finestre temporali, iperparametri) sono fissate prima di calcolare qualsiasi punteggio, e nessun valore mancante viene imputato. Tutti i numeri di questa tesi provengono da un unico pacchetto di risultati, che verifica gli hash dei run da cui legge e non ricalcola nulla.

Questi controlli si sono rivelati necessari. Nella prima esecuzione della componente spaziale, righe e colonne delle celle Sentinel-2 erano scambiate e gli indici spettrali risultavano associati a celle sbagliate. Ho marcato quei run come invalidati, e il pacchetto li rifiuta; ho poi aggiunto un test di regressione e un controllo che interrompe la costruzione del dataset se Sentinel-2 copre meno del 95% delle celle comunali (oggi il 99,97%). Tutti i risultati riportati provengono dai run corretti.
