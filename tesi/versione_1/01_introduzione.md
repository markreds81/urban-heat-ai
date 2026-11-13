# 1. Introduzione

## 1.1 Isole di calore urbane: UHI e SUHI

L'isola di calore urbana (*Urban Heat Island*, UHI) è la temperatura più elevata di un'area urbana rispetto al territorio rurale circostante. Nasce dal diverso bilancio energetico delle superfici costruite: materiali che accumulano calore, minore evapotraspirazione, geometria degli edifici e calore antropico (Oke, 1982). Nella definizione classica riguarda la temperatura dell'aria, misurata dalle stazioni meteorologiche.

Il telerilevamento termico ha permesso di osservare un fenomeno distinto, l'isola di calore urbana superficiale (*Surface Urban Heat Island*, SUHI), basata sulla temperatura della superficie terrestre (*Land Surface Temperature*, LST) stimata dai satelliti (Voogt e Oke, 2003). La sua intensità è la differenza tra la LST di un luogo e quella di un riferimento rurale nella stessa acquisizione. È una misura molto diffusa, ma i suoi valori dipendono fortemente da come si definiscono le aree urbane e rurali (Zhou et al., 2019). Su scala globale la SUHI diurna è legata soprattutto alla differenza di vegetazione tra la città e i dintorni (Peng et al., 2012).

## 1.2 Temperatura superficiale e temperatura dell'aria

LST e temperatura dell'aria sono grandezze fisiche diverse, misurate da strumenti diversi. La LST è la temperatura radiativa della superficie vista dal satellite: tetti, asfalto, chiome, suolo. La temperatura dell'aria è misurata da un termometro a una certa altezza dal suolo. Di giorno una superficie al sole può essere molto più calda dell'aria sovrastante: le due grandezze non sono intercambiabili (Voogt e Oke, 2003).

Questa tesi studia esclusivamente la SUHI diurna: le immagini Landsat sono acquisite verso le 11–12 ora locale. Le stazioni meteorologiche compaiono solo come possibili predittori in un'analisi di ablazione, mai come misura della SUHI.

## 1.3 Obiettivi

Il progetto Urban Heat AI (UHAI) si propone di identificare e stimare la SUHI nel Comune di Arezzo combinando dati satellitari, dati territoriali e Machine Learning. Mi sono posto cinque obiettivi:

1. costruire un target SUHI riproducibile dalla LST Landsat e da un riferimento rurale interno al comune;
2. stimare la SUHI su celle di 100 m senza usare alcuna temperatura come predittore;
3. validare i modelli escludendo dall'addestramento le date di test e, per la componente spaziale, anche i luoghi;
4. interpretare i modelli e misurare quanto i risultati dipendano dalle scelte metodologiche, a partire dal riferimento rurale;
5. pubblicare le mappe in una piattaforma Web GIS.

Qui "previsione" significa stima a posteriori della SUHI per date non viste in addestramento, ricostruita da immagini ottiche e covariate territoriali; non è una previsione meteorologica a 24–72 ore.

## 1.4 Contesto e struttura della tesi

Questa tesi è il frutto dello stage che ho svolto presso Sigeo S.r.l., l'azienda in cui lavoro, che ha anche fornito i dati satellitari. Il progetto è cresciuto per incrementi: prima un prototipo Web GIS e l'infrastruttura dei dati, poi il modello. In tutta la tesi distinguo **dati osservati** (la LST Landsat), **dati derivati** (la SUHI calcolata da quelle osservazioni), **uscite del modello** e **spiegazioni** (i valori SHAP, che descrivono associazioni, non effetti causali).

Il capitolo 2 presenta area di studio e dati, il 3 l'infrastruttura che ne conserva la provenienza, il 4 il metodo, il 5 i risultati. Il capitolo 6 interpreta il modello e ne analizza la sensibilità, il 7 descrive la piattaforma Web GIS, l'8 i limiti e il 9 le conclusioni.
