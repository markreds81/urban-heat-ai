# 8. Limiti e sviluppi

## 8.1 Limiti

**Pochi dati di scena.** Il modello si basa su 33 scene su 96, quasi tutte tra aprile e ottobre 2026; l'inverno è praticamente assente e non c'è un anno indipendente su cui verificare i risultati. Le conclusioni valgono soprattutto per la SUHI diurna della stagione calda, all'ora del passaggio Landsat. Le soglie di qualità e la risoluzione di 100 m sono scelte di studio, non valori ottimali dimostrati.

**Validazione.** La validazione incrociata esclude date e luoghi di test, ma serve anche a scegliere tra poche configurazioni fisse: le stime d'errore sono lievemente ottimistiche. Il confronto con il modello diretto usa date già esaminate e un composito Sentinel-2 che comprende immagini successive alla scena: A + B è una stima retrospettiva, non una previsione operativa. Le mappe del Web GIS escludono la data, ma non i luoghi, dall'addestramento.

**Riferimento rurale.** Il segno della SUHI estiva dipende dal riferimento: con i campi coltivati è vicina allo zero o negativa, con l'intero territorio non urbano è fortemente positiva. Il riferimento adottato è una scelta motivata, non l'unica possibile. Inoltre B dipende dallo stato dei campi: casi come il 4 giugno 2026, con un riferimento insolitamente fresco, non sono prevedibili senza dati di pioggia o irrigazione, che il modello non usa.

**Predittori.** WorldCover 2021 e il DTM sono precedenti alle osservazioni termiche. Le ombre portate non sono modellate e l'albedo non è calcolabile, perché manca la banda B02. I dati urbanistici di ISPRA e le altezze del DSM 2021 non hanno dato miglioramenti apprezzabili: a 100 m e di giorno la loro informazione è già contenuta negli altri predittori.

**Interpretazione e generalizzazione.** I valori SHAP descrivono associazioni apprese dal modello, non effetti causali. Il modello è addestrato e validato solo su Arezzo: la trasferibilità ad altre città non è dimostrata.

**Errori di processo.** La prima esecuzione della componente A conteneva un errore di indicizzazione di Sentinel-2 (paragrafo 3.3). È stato corretto e reso non ripetibile da un test e da un controllo automatico, ma dimostra quanto i controlli di coerenza siano necessari.

## 8.2 Sviluppi

Il primo sviluppo è ampliare i dati: un secondo anno di scene fornirebbe un test davvero indipendente, oggi assente. Le precipitazioni della rete SIR, oggi non usate dal modello, potrebbero spiegare casi come il 4 giugno.

La rete AirQino, oggi esclusa perché copre solo l'estate 2026, potrebbe servire a verificare il modello più che ad alimentarlo. Con una serie più lunga si potrebbero confrontare le differenze di temperatura dell'aria tra le stazioni con la componente A delle celle che le contengono, per capire se le aree che il modello indica come più calde in superficie lo sono anche nell'aria. Il confronto resterebbe qualitativo, perché temperatura dell'aria e LST sono grandezze diverse, e richiederebbe prima di confrontare i sensori AirQino con una stazione di riferimento, per conoscerne gli scarti strumentali. Una regola di copertura adatta ai campi frammentati renderebbe calcolabile anche il riferimento "tutti i campi", oggi escluso.

Sul piano applicativo, il Web GIS potrebbe calcolare la SUHI su richiesta, anche per date senza Landsat ma con Sentinel-2 disponibile. Ogni nuova scelta di modello dovrà essere valutata su dati non ancora esaminati.
