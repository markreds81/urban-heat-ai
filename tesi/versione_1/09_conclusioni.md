# 9. Conclusioni

Il progetto UHAI ha raggiunto i cinque obiettivi fissati nell'introduzione. Ho costruito un target SUHI riproducibile dalla LST Landsat e da un riferimento rurale interno al Comune di Arezzo, conservando la provenienza di ogni dato in un database PostGIS. Ho stimato la SUHI su celle di 100 m senza usare alcuna temperatura come predittore, validando i modelli su date escluse dall'addestramento e, per la componente spaziale, anche su luoghi esclusi. Ho interpretato i modelli e misurato la loro sensibilità alle scelte metodologiche, e ho pubblicato le mappe in una piattaforma Web GIS che distingue dati osservati, derivati, uscite del modello e spiegazioni.

Il contributo metodologico principale è la scomposizione esatta della SUHI in una componente spaziale A e in un'intensità di scena B. La componente spaziale è stimata con un errore medio per data di 1,15 °C ed è spiegata soprattutto dalla vegetazione del vicinato e dal terreno; dati urbanistici dedicati non aggiungono informazione apprezzabile. L'intensità di scena dipende dallo stato dei campi di riferimento. Ricomposta, la SUHI ha un errore medio per data di 1,60 °C.

Il risultato più rilevante, però, riguarda la definizione stessa di SUHI. Rispetto al territorio agricolo nella stessa fascia di quota, la SUHI diurna di Arezzo è positiva in primavera, di circa 4–5 °C, e vicina allo zero o negativa in piena estate, quando i campi mietuti si scaldano più della città. Valori estivi fortemente positivi emergono solo confrontando la città con boschi e rilievi.

La SUHI non è quindi un numero unico: dipende da come si definisce il riferimento rurale, e questa scelta va dichiarata e accompagnata da un'analisi di sensibilità.
