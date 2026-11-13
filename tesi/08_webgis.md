# 8. La piattaforma Web GIS

Un modello diventa utile quando i suoi risultati arrivano a chi li usa, con le informazioni necessarie per interpretarli correttamente. Le mappe del progetto sono consultabili in una piattaforma Web GIS sviluppata nel corso dello stage: un frontend React e TypeScript con OpenLayers e un backend Python con FastAPI. La piattaforma mostra anche le osservazioni delle stazioni meteorologiche, i confini comunali e un'area di interesse disegnata dall'utente; qui descrivo solo la parte dedicata alla temperatura della superficie e alla SUHI.

## 8.1 Due raccolte di mappe

La sezione «Surface temperature and SUHI» della scheda Explore pubblica due raccolte, scelte da un menu a tendina (figura 8):

- **Stimata da Sentinel-3 (modello principale M1).** È il risultato dell'ipotesi 1: per ciascuno dei 205 giorni in cui Sentinel-3 copre almeno l'80% delle celle comunali entro ±60 minuti dall'ora nominale del passaggio Landsat, la piattaforma mostra la LST e la SUHI stimate da M1. Delle 33 date della coorte, la stima è quella fuori fold, cioè prodotta da un modello che non ha visto quella data in addestramento; per le altre 172 la stima viene dal modello addestrato una sola volta su tutta la coorte, lo stesso del test esterno (paragrafo 4.6).
- **Date Landsat: analisi A + B (esplorativa).** Le mappe della scomposizione in due componenti del capitolo 7, sulle sole 33 date limpide: anomalia A osservata e stimata, SUHI osservata e stimata, e il contributo SHAP di ciascun gruppo di predittori.

Ogni raccolta dichiara sempre la natura di ciascun layer:

- **osservato:** una misura satellitare (LST Landsat, oppure la LST Sentinel-3 usata come ingresso);
- **derivato:** calcolato dall'osservazione, senza modello (per esempio la SUHI osservata);
- **di modello:** un'uscita di M1, o della scomposizione A + B nella raccolta esplorativa;
- **di spiegazione:** il contributo SHAP di un gruppo di predittori (solo nella raccolta esplorativa).

Per ogni giorno la piattaforma indica se Landsat lo ha osservato oppure se contiene soltanto stime, e mostra l'errore atteso: 2,45 °C per data sulla LST nel test esterno e 2,71 °C sulla SUHI in validazione incrociata (capitolo 5). I giorni invernali portano un avviso, perché l'addestramento contiene una sola data invernale (paragrafo 6.2); i giorni senza Landsat ne portano uno proprio perché nessuna osservazione esiste per controllare la stima. La SUHI stimata non viene mostrata quando le celle con una stima coprono meno dell'80% del riferimento rurale, che accade in 11 dei 205 giorni. Le celle senza un ingresso valido restano vuote: nulla viene riempito.

## 8.2 Che cosa mostrano le mappe

La figura 7 confronta, per il 15 agosto 2026, l'ingresso Sentinel-3 usato dal modello, la LST stimata da M1 e la LST osservata da Landsat, sulla stessa scala di colori.

**[FIGURA 7 — screenshot della piattaforma: `figura_07_confronto_mappe.png`]**

*Figura 7. Stessa data (15 agosto 2026), stessa scala di colori. A sinistra la LST di Sentinel-3 assegnata a ciascuna cella da 100 m, con la grana di circa 1 km dei pixel di origine ben visibile. Al centro la LST stimata da M1: le covariate ricostruiscono un dettaglio spaziale assente nell'ingresso. A destra la LST osservata da Landsat, usata come riferimento.*

Il confronto mostra in un'unica immagine il risultato centrale della tesi: le covariate aggiungono una struttura spaziale che l'ingresso grossolano non contiene, e quella struttura somiglia a quella osservata. Resta visibile, nella mappa stimata, una tendenza a blocchi quadrati di qualche cella: è un residuo della griglia di Sentinel-3 che il modello lineare non elimina del tutto, coerente con il limite già discusso nel paragrafo 9.1.

La figura 8 mostra la piattaforma così come si presenta scegliendo la SUHI stimata su un giorno senza Landsat.

**[FIGURA 8 — screenshot della piattaforma: `figura_08_piattaforma.png`]**

*Figura 8. La sezione «Surface temperature and SUHI» l'11 luglio 2026, un giorno senza Landsat utilizzabile: raccolta, giorno, layer, scala dei colori condivisa e valori del giorno (riferimento rurale stimato, SUHI media del poligono urbano, scarto temporale e copertura di Sentinel-3).*

## 8.3 Come le mappe arrivano all'utente

Le scelte di pubblicazione seguono gli stessi principi della pipeline (capitolo 3):

- **Le mappe sono file, non tabelle del database.** Sono prodotte dagli script di esportazione, con il proprio manifest, e lette dal backend in sola lettura. Il database resta riservato ai dati osservati.
- **Ogni file è verificato prima di essere servito.** Il backend controlla l'hash SHA-256 di ogni mappa rispetto al manifest: una mappa modificata o corrotta non viene mostrata, e la raccolta compare come non disponibile invece di servire un dato sospetto.
- **Le due raccolte condividono un solo contratto.** Un'unica API elenca le raccolte disponibili e ne serve indice, griglia e layer; l'adattamento del formato più vecchio della raccolta esplorativa avviene nel backend, senza aver dovuto rigenerare quelle mappe.
- **Le trasformazioni di coordinate sono esplicite.** La griglia in EPSG:32632 è riproiettata in Web Mercator (EPSG:3857) nel browser, con proj4, senza affidarsi a una proiezione implicita.
- **La natura del dato è sempre dichiarata.** L'utente vede in ogni momento se sta guardando un'osservazione, un valore derivato, un'uscita del modello o una spiegazione, e se quel giorno è stato osservato da Landsat.

Questa architettura è quanto di più vicino, in questa tesi, a un prodotto utilizzabile al di fuori dell'analisi statistica: un servizio che, dato un giorno con Sentinel-3 disponibile, restituisce in pochi secondi una mappa a 100 m con il proprio errore atteso dichiarato.
