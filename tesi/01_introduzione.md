# 1. Introduzione

## 1.1 Il problema: mappe termiche urbane anche quando Landsat non vede

Per studiare il calore in città servono mappe della temperatura della superficie con un dettaglio sufficiente a distinguere un parco da un quartiere costruito, cioè dell'ordine dei 100 m. Il satellite che le fornisce gratuitamente, Landsat, passa però sull'area di studio solo ogni alcuni giorni, e spesso trova le nubi. Nel Comune di Arezzo, tra ottobre 2025 e ottobre 2026, sono state acquisite 96 scene Landsat 8/9: solo 33 hanno almeno l'80% del territorio comunale con un dato valido.

Un altro satellite, Sentinel-3, misura la temperatura della superficie quasi ogni giorno, ma con pixel di circa 1 km: abbastanza per seguire l'andamento nel tempo, troppo grossolani per distinguere i quartieri. Nello stesso periodo ha fornito almeno un'osservazione diurna valida sul comune in 325 giorni.

Il problema affrontato in questa tesi nasce da questa complementarità: è possibile usare il Machine Learning per stimare a 100 m la temperatura della superficie nei giorni in cui c'è Sentinel-3 ma non c'è Landsat, combinando il segnale termico grossolano con informazioni fini sul territorio? Se sì, le date con una mappa utilizzabile si moltiplicherebbero, e con esse la possibilità di studiare le isole di calore in condizioni diverse.

## 1.2 Temperatura della superficie, temperatura dell'aria e isola di calore

L'isola di calore urbana (*Urban Heat Island*, UHI) è la temperatura più elevata di un'area urbana rispetto al territorio rurale circostante. Nasce dal diverso bilancio energetico delle superfici costruite: materiali che accumulano calore, minore evapotraspirazione, geometria degli edifici e calore antropico (Oke, 1982). Nella definizione classica riguarda la temperatura dell'aria, misurata dalle stazioni meteorologiche.

Il telerilevamento termico ha permesso di osservare un fenomeno distinto, l'isola di calore urbana superficiale (*Surface Urban Heat Island*, SUHI), basata sulla temperatura della superficie terrestre (*Land Surface Temperature*, LST) stimata dai satelliti (Voogt e Oke, 2003). La LST è la temperatura radiativa della superficie vista dal satellite: tetti, asfalto, chiome, suolo. La temperatura dell'aria è misurata invece da un termometro a una certa altezza dal suolo. Di giorno una superficie al sole può essere molto più calda dell'aria sovrastante: le due grandezze non sono intercambiabili, e in questa tesi non vengono mai confuse.

L'intensità della SUHI in un luogo è la differenza tra la sua LST e quella di un riferimento rurale nella stessa acquisizione. È una misura molto diffusa, ma i suoi valori dipendono fortemente da come si definiscono le aree urbane e rurali (Zhou et al., 2019); su scala globale la SUHI diurna è legata soprattutto alla differenza di vegetazione tra la città e i dintorni (Peng et al., 2012). Per questo la SUHI è, in questa tesi, un prodotto **derivato**: si ottiene dalla LST, osservata o stimata, con un riferimento rurale dichiarato.

Le immagini Landsat e Sentinel-3 usate sono acquisite in tarda mattinata: la tesi riguarda esclusivamente la LST e la SUHI diurne.

## 1.3 Domanda di ricerca e ipotesi

La domanda di ricerca è stata formulata all'inizio del progetto, insieme ai responsabili di Sigeo S.r.l., prima di sapere quali dati sarebbero stati disponibili:

> In quale misura le covariate territoriali e un modello di Machine Learning migliorano, rispetto a una semplice calibrazione tra i due sensori, la stima della LST a scala fine in date non utilizzate per l'addestramento?

Il documento iniziale proponeva due ipotesi di modello complementari:

- **Ipotesi 2, la baseline:** una calibrazione lineare tra la LST di Sentinel-3 e la media della LST Landsat sullo stesso pixel grossolano. È semplice e interpretabile, ma non può descrivere ciò che accade all'interno del pixel da 1 km.
- **Ipotesi 1, il modello principale:** un modello di Machine Learning che stima la LST Landsat a 100 m a partire dalla LST di Sentinel-3 e da covariate fini come vegetazione, edificato, acqua e quota.

Ho tradotto la domanda in due quesiti verificabili:

- **Q1 — valore delle covariate:** un modello lineare con Sentinel-3 e covariate fini stima la LST meglio della sola calibrazione?
- **Q2 — valore della non linearità:** un modello ad alberi con le stesse informazioni fa meglio del modello lineare?

Il termine "previsione" del titolo va inteso in questo senso: stima a posteriori della LST, e quindi della SUHI, per date non viste in addestramento, ricostruita da osservazioni satellitari e covariate. Non è una previsione meteorologica.

Il percorso per rispondere non è stato lineare, e la tesi lo riporta per intero. Prima di affrontare l'ipotesi 1 ho sviluppato due modelli che stimavano direttamente la SUHI sulle date limpide: un modello diretto e una scomposizione in due componenti. Sono analisi utili, ma nate guardando i risultati man mano: le presento come **esplorative** (capitolo 7). L'ipotesi 1 è stata invece verificata con un **protocollo scritto e registrato prima di qualsiasi esecuzione**, con regole di decisione fissate in anticipo, e poi sottoposta a un **test esterno** su scene mai usate da alcun modello.

## 1.4 Contributi e struttura della tesi

Questa tesi è il frutto dello stage che ho svolto presso Sigeo S.r.l., l'azienda in cui lavoro, che ha fornito i dati satellitari e sostiene il mio percorso di studi per acquisire competenze di AI e Machine Learning da applicare nei propri progetti. Il lavoro va quindi letto come un caso di studio di data science applicata: la domanda riguarda il clima urbano, ma i contributi principali sono metodologici.

I contributi sono:

1. una **pipeline riproducibile** dai dati grezzi ai modelli, con un database PostGIS che conserva la provenienza di ogni osservazione e run verificati con hash crittografici;
2. un **confronto controllato** tra modelli di complessità crescente, con una validazione progettata per impedire il *leakage* spaziale e temporale e regole di decisione fissate prima dei risultati;
3. una **risposta alla domanda di ricerca**, confermata da un test esterno: le covariate migliorano la calibrazione tra sensori, mentre i modelli ad alberi peggiorano per una scorciatoia legata all'identità della data, individuata e spiegata;
4. un'**analisi esplorativa** delle anomalie termiche nelle date osservate, con l'interpretazione dei modelli e la sensibilità al riferimento rurale;
5. una **piattaforma Web GIS** che pubblica le mappe distinguendo dati osservati, derivati, uscite del modello e spiegazioni.

In tutta la tesi distinguo **dati osservati** (la LST Landsat e Sentinel-3), **dati derivati** (per esempio la SUHI calcolata dalle osservazioni), **uscite del modello** e **spiegazioni** (i valori SHAP, che descrivono associazioni apprese dal modello, non effetti causali).

Il capitolo 2 presenta area di studio e dati; il 3 l'infrastruttura e le scelte di riproducibilità; il 4 la formulazione del problema e il metodo; il 5 i risultati. Il capitolo 6 analizza gli errori e interpreta i modelli, il 7 riporta le analisi esplorative sulle date osservate, l'8 descrive la piattaforma Web GIS, il 9 i limiti e gli sviluppi, il 10 le conclusioni.
