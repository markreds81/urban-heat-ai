# Abstract

Questa tesi presenta Urban Heat AI (UHAI), un progetto svolto durante lo stage presso Sigeo S.r.l. per identificare e stimare l'isola di calore urbana superficiale (SUHI) diurna nel Comune di Arezzo. La SUHI è definita come differenza tra la temperatura della superficie terrestre (LST) misurata da Landsat 8/9 e quella di un riferimento rurale interno al comune, nella stessa acquisizione.

I dati satellitari e territoriali sono conservati con la loro provenienza in un database PostgreSQL/PostGIS. Delle 96 scene Landsat consegnate tra ottobre 2025 e ottobre 2026, 33 hanno una copertura sufficiente. Ho scomposto in modo esatto la SUHI in una componente spaziale, stimata su celle di 100 m da indici Sentinel-2, copertura del suolo e terreno, e in un'intensità di scena, senza usare alcuna temperatura come predittore. La validazione esclude dall'addestramento le date di test e, per la componente spaziale, anche i luoghi.

La componente spaziale è stimata con un errore medio per data di 1,15 °C (Random Forest) ed è spiegata soprattutto dalla vegetazione del vicinato; la SUHI ricomposta ha un errore di 1,60 °C. Rispetto ai campi coltivati, la SUHI urbana è positiva in primavera (4–5 °C) e vicina allo zero o negativa in estate: il segno dipende dal riferimento rurale. Le mappe sono consultabili in una piattaforma Web GIS.

**Parole chiave:** isola di calore urbana superficiale, LST, Landsat, Sentinel-2, Machine Learning, SHAP, PostGIS, Web GIS.
