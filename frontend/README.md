# Frontend Web GIS

Client Web GIS di Urban Heat AI: React + TypeScript + Vite, con la cartografia
gestita da OpenLayers. Mostra le osservazioni meteorologiche, i confini
comunali e le mappe di temperatura superficiale e SUHI prodotte dai
[modelli](../models/README.md), leggendo i dati dall'[API di sola lettura del
backend](../backend/README.md). Non esegue inferenza: le mappe termiche sono
file esportati in precedenza.

Organizzazione del codice in `src/`:

| Cartella | Contenuto |
| --- | --- |
| `api/` | client tipizzato del backend |
| `components/` | componenti React di layout, mappa e barra laterale |
| `hooks/` | collegamento tra stato di OpenLayers/backend e React |
| `map/` | logica OpenLayers (mappa, stili, AOI, layer meteorologico e termico) |
| `types/` | tipi di dominio condivisi (AOI, contratti del backend) |
| `utils/` | formattazione, tempo UTC e scale dei valori |
| `testSupport/` | supporto ai soli test (contesto di mappa OpenLayers simulato) |

## Installazione e avvio

```bash
cd frontend
npm install
cp .env.example .env.local   # only needed if the backend is not at the default URL below
npm run dev
```

Il server di sviluppo stampa l’URL locale, per impostazione predefinita
<http://localhost:5173>.

Altri comandi disponibili:

```bash
npm run typecheck   # TypeScript checking (tsc -b)
npm run lint        # oxlint
npm run test        # vitest: pure-logic tests, plus jsdom-rendered *.integration.test.tsx ones
npm run build       # type check + Vite production build into frontend/dist
npm run preview     # serve the production build locally
```

### Collegamento al backend

Osservazioni meteorologiche, confini comunali e mappe termiche richiedono il
backend (vedere [`backend/README.md`](../backend/README.md)). Dalla radice del
repository:

```bash
make setup                      # once: backend virtualenv and backend/.env
make dev                        # PostGIS + FastAPI on port 8000, in one terminal
cd frontend && npm run dev      # frontend, in another terminal
```

Il frontend legge l’URL di base del backend da `VITE_UHAI_API_BASE_URL`
(vedere `frontend/.env.example`), con valore predefinito
`http://127.0.0.1:8000`, la stessa porta predefinita del backend.
Non occorre quindi alcuna configurazione se entrambi vengono eseguiti localmente
con i valori predefiniti documentati. Ogni altra parte dell’applicazione,
OpenStreetMap e strumenti AOI, continua a funzionare anche con il backend
arrestato; i pannelli che ne dipendono ne segnalano l’indisponibilità.

## Funzionalità

### Organizzazione della barra laterale e schede Explore e Details

- **Explore**: una sezione per layer, in quest'ordine: OpenStreetMap, confini
  comunali, mappe termiche («Surface temperature and SUHI») e osservazioni
  meteorologiche, ciascuna con un comando indipendente di
  visibilità e, quando vi sono impostazioni, un comando per espandere o
  comprimere i controlli. Comprimere i controlli non nasconde mai il layer
  sulla mappa e nascondere il layer non ne comprime mai i controlli.
- **Details**: mostra un solo elemento alla volta, quello selezionato sulla
  mappa: una stazione, un comune, un’area di interesse, una cella delle mappe
  termiche oppure, se un clic intercetta più
  elementi, un selettore compatto per scegliere quale ispezionare. Non viene
  dedotta la scelta dall’ordine in cui si attivano due interazioni cartografiche
  distinte. Quando nulla è selezionato compare un breve invito alla selezione.
  Selezionare un elemento sulla mappa o completare il disegno di un’AOI attiva
  automaticamente questa scheda.
- Entrambe le schede rimangono sempre montate, soltanto nascoste tramite
  l’attributo HTML standard `hidden`, seguendo il modello di schede WAI-ARIA
  con navigazione mediante frecce della tastiera. Cambiare scheda o espandere/
  comprimere i controlli di un layer non ricrea la mappa, non ricarica i dati
  e non perde filtri in preparazione, layer caricato o AOI.
- Le azioni di disegno/annullamento/eliminazione dell’area di interesse e il
  pulsante "My location", che centra la mappa sulla posizione attuale ottenuta
  tramite la Geolocation API del browser, sono in una piccola barra degli
  strumenti sovrapposta alla mappa, in alto a destra, senza interferire con
  i controlli OpenLayers di zoom e attribuzione, anziché nella barra laterale.

### Mappa di base e area di interesse

- Interfaccia incentrata sulla mappa: intestazione, mappa a tutta altezza,
  **barra laterale a destra** con schede Explore/Details, come descritto sopra.
- Layer di sfondo OpenStreetMap rappresentato con OpenLayers, vista iniziale
  sull’Italia centrale, gestito nella sezione "Base map" di Explore.
- Strumento Area Of Interest (AOI), in una piccola barra sovrapposta alla mappa:
  disegnare un poligono, selezionarlo con un clic, eliminarlo e disegnarne uno
  nuovo. È presente una sola AOI alla volta.
- Dettagli dell’AOI nella scheda Details: tipo di geometria, numero di vertici,
  area **geodetica** (m²/km², calcolata con `ol/sphere`, non come area piana
  Web Mercator), bounding box e centro in EPSG:4326.

### Confini comunali

Explore → Municipal boundaries attiva/disattiva il layer dei confini importati
e offre una ricerca per nome senza distinzione tra maiuscole e minuscole.
Fare clic su un risultato o sulla scorciatoia **Arezzo** per mostrare soltanto
quel comune, adattare la vista e aprirne gli attributi in Details.
**Show all municipalities** ripristina il layer regionale. Questi controlli
non filtrano le osservazioni meteorologiche né modificano l’AOI disegnata.
Un clic su un comune apre Details; in caso di sovrapposizioni tra stazioni,
AOI e comuni viene usato il selettore esplicito esistente. I controlli dei
confini possono essere compressi indipendentemente dalla visibilità.

L’API di lettura raggruppa le parti di `uhai.comu_geom` per `codcom`. I dati
sorgenti rimangono in EPSG:3003; la geometria di visualizzazione è semplificata
di 20 metri nel sistema sorgente e trasformata in EPSG:4326, poi esplicitamente
in EPSG:3857 in OpenLayers. La geometria visualizzata non è destinata a misure
catastali o analisi. Date e
licenze dello shapefile importato non sono registrate da questa funzionalità;
il layer rispecchia il dataset fornito, senza attestare l’attualità dei confini
amministrativi. Dati dei confini mancanti producono un errore del layer con
possibilità di riprovare, senza impedire l’uso delle osservazioni meteorologiche.

### Layer delle osservazioni meteorologiche

- Nella sezione "Meteorological observations" di Explore, espandibile e
  comprimibile indipendentemente dalla visibilità del layer: selezione della
  variabile dal catalogo operativo (temperatura dell’aria come predefinita),
  con disponibilità complessiva della variabile scelta (conteggio delle
  osservazioni e primo/ultimo istante UTC), istante di riferimento UTC
  (inizialmente suggerito dall’osservazione più recente della variabile, senza
  mai sovrascrivere una scelta manuale), tolleranza massima di anzianità
  (valori predefiniti **Exact**, **15 min**, **30 min**, **1 h**, oppure
  **Custom** per un valore libero, con la stessa validazione indipendentemente
  dalla modalità di impostazione; valore predefinito **15 min**) e un’azione
  esplicita **Load/Refresh layer**.
- L’avviso **"Changes not applied"** compare non appena i controlli precedenti
  differiscono da quanto effettivamente caricato sulla mappa e scompare quando
  un caricamento applica le modifiche: un filtro in preparazione non può essere
  confuso con ciò che è visualizzato.
- L’elenco delle variabili (codice, etichetta leggibile, unità) proviene dal
  catalogo operativo del backend (`uhai.meteo_variable`, tramite
  `/api/v1/meteo/variables`); non è codificato direttamente nel frontend.
  Ogni query — layer, disponibilità, calendario, conteggi per istante,
  cronologia — considera soltanto le osservazioni della variabile selezionata
  (il modello long non memorizza righe per valori mancanti).
- Ogni osservazione include il proprio **contesto di misura**, elaborazione
  temporale e livello, per esempio "Instantaneous, 2 m above ground" o
  "Accumulated over 15 min ending at the observed time". La legenda elenca
  i contesti delle stazioni caricate e segnala quando differiscono; il dettaglio
  della stazione mostra il proprio. Un accumulo non viene mai presentato come
  valore istantaneo e un’altezza non documentata viene dichiarata tale.
  Cambiare variabile annulla un caricamento del layer ancora in corso e scarta
  risposte tardive relative alla variabile precedente.
- Un `VectorLayer` OpenLayers dedicato riproietta esplicitamente in lettura
  il GeoJSON EPSG:4326 del backend in EPSG:3857 della vista cartografica.
  Il ricaricamento sostituisce gli elementi senza ricreare la mappa o altri
  layer/interazioni.
- Un clic su una stazione ne mostra i dettagli in **Details**: nome e codice
  (univoco nella rete), sorgente e rete (nome leggibile e codice), quota in
  metri, coordinate EPSG:4326, variabile visualizzata con valore, unità e
  contesto di misura, istante dell’osservazione, istante di registrazione nel
  sistema sorgente (quando fornito) e anzianità rispetto all’istante richiesto.
  Tutti gli orari sono UTC ed etichettati come tali; un valore assente, per
  esempio quota o istante di registrazione sconosciuti, appare come
  "Not available", mai come zero o un valore inventato. Chiudere il dettaglio
  e fare nuovamente clic sulla stessa stazione lo riapre immediatamente.
  Il dettaglio si chiude o si aggiorna al nuovo valore della stessa stazione
  quando il layer viene ricaricato e la stazione non è più presente o lo è ancora.
- I valori sono mostrati esattamente come restituiti dal backend, nell’unità
  della variabile (°C, %, hPa, m/s, °, mm), con sola formattazione numerica
  (`frontend/src/utils/unitDisplay.ts`). Il frontend non esegue conversioni
  di unità in alcun punto.
- Una semplice scala cromatica lineare, non una heatmap o un’interpolazione,
  sui valori attualmente caricati, con legenda di variabile, unità e minimo/
  massimo caricati. Le grandezze circolari, come la direzione del vento, non
  ricevono una scala cromatica: una scala lineare collocherebbe 359° e 1°
  agli estremi opposti.
- Stati distinti ed espliciti per backend non disponibile, errori HTTP
  (inclusi parametri non validi), caricamento e risultato vuoto; un ricaricamento
  fallito mantiene visibile il layer precedente e lo segnala, anziché eliminarlo
  o presentare un risultato parziale come completo.
- OpenStreetMap e tutti gli strumenti AOI continuano a funzionare anche con il
  backend arrestato.
- **Ambito geografico**: "Entire network", "Area of interest", selezionabile
  soltanto dopo aver disegnato un’AOI, oppure "Around Arezzo", applicati
  coerentemente sia al layer sia al calendario/riepilogo di disponibilità
  descritto sotto, mai a uno soltanto. L’opzione AOI utilizza sempre la
  **bounding box**, indicata come tale, non un filtro esatto sul poligono
  disegnato. Ridisegnare o eliminare l’AOI mentre è l’ambito attivo viene sempre
  segnalato con "Changes not applied" e impedisce il ricaricamento se non
  esiste più un’AOI da usare come ambito, finché l’utente non ricarica esplicitamente.
- **Around Arezzo**: stazioni entro **Radius (km)** (valore predefinito 30,
  decimali ammessi, maggiore di 0 e massimo 1000) dal centro convenzionale di
  Arezzo — longitudine 11.88068, latitudine 43.46276, EPSG:4326 — incluso il
  bordo. Il backend calcola il filtro con PostGIS `ST_DWithin` su `geography`
  (distanza geodetica sull’ellissoide WGS84, non stradale; vedere
  `backend/README.md`, "Geographic scope"). Un raggio non valido viene
  segnalato accanto al campo e blocca ogni richiesta che lo utilizza.
  Cambiare raggio o modalità imposta soltanto "Changes not applied": punti,
  riepilogo ("Within 30 km of Arezzo") e contorno tratteggiato del cerchio
  continuano a descrivere l’ultimo caricamento riuscito fino a Load/Refresh.
  Il contorno è disegnato dall’ambito restituito dal backend, come cerchio
  geodetico riproiettato esplicitamente in EPSG:3857; è indicativo (il filtro
  del backend è autorevole), non selezionabile né modificabile, non intercetta
  clic e non sposta né ingrandisce mai la mappa. Il passaggio tra le tre
  modalità conserva sia l’AOI disegnata sia il raggio inserito.
- **Data availability**: calendario UTC navigabile per il mese visualizzato,
  con celle giornaliere e, dopo la scelta di un giorno, le sue 24 ore UTC.
  Entrambi sono colorati in base al *numero di stazioni distinte*, mai al solo
  numero di osservazioni, con gli stessi conteggi anche come testo/title/
  aria-label, affinché nulla dipenda soltanto dal colore. Un clic su un’ora
  imposta l’istante di riferimento al suo inizio *senza* caricare il layer.
  Il riepilogo sottostante distingue «esattamente in questo istante» da
  «in qualsiasi momento entro la tolleranza attuale, incluse le corrispondenze
  esatte»: domande diverse che non vengono mai fuse in un conteggio unico.
  Tutto risponde alla selezione in preparazione (variabile, istante,
  tolleranza, ambito), indipendentemente da ciò che è effettivamente caricato
  sulla mappa. Per semantica esatta ed endpoint consultare
  `backend/README.md`, "Temporal availability".
- **Cronologia delle osservazioni** (Details, per la stazione ispezionata):
  intervallo UTC esplicito "From"/"To" e azione Load su
  `/stations/{pkid}/observations`, usando la variabile del layer che ha aperto
  il dettaglio, non i filtri in preparazione di Explore. La paginazione viene
  gestita senza troncamenti impliciti: continua a recuperare pagine fino al
  completamento o al limite di visualizzazione lato client; in quest’ultimo
  caso lo segnala e richiede un intervallo più ristretto, senza mostrare una
  serie parziale come completa. I dati sono rappresentati come punti non
  collegati, senza linee né interpolazioni delle lacune, in un piccolo grafico
  SVG realizzato direttamente, e in una semplice tabella con gli stessi dati,
  incluso l’istante di registrazione nella sorgente quando disponibile.

### Mappe della temperatura superficiale e della SUHI

Nella scheda **Explore** la sezione «Surface temperature and SUHI» mostra
mappe a 100 m organizzate in due **raccolte**, scelte da un selettore:

- **Estimated from Sentinel-3 (main model M1)** — la raccolta principale,
  prodotta da `models/lst_fusion/export_lst_maps.py` con il modello M1
  dell'ipotesi 2 (`models/lst_fusion/PROTOCOLLO_IPOTESI_2.md`). Contiene 205 giorni: le 33 date Landsat
  della coorte e 172 giorni senza una scena Landsat utilizzabile, in cui
  Sentinel-3 copre almeno l'80% delle celle comunali entro ±60 minuti
  dall'ora nominale del passaggio Landsat (09:53 UTC).
- **Landsat dates: A + B analysis (exploratory)** — le mappe esplorative
  della scomposizione A + B sulle 33 date Landsat (`models/ab/export_maps.py`,
  `models/ab/README.md`).

| Mappa (raccolta principale) | Tipo | Contenuto |
|---|---|---|
| Land surface temperature (model M1) | modello | LST stimata da M1 (Ridge su LST Sentinel-3 e covariate) |
| SUHI (model M1) | modello | LST stimata meno il riferimento rurale stimato dallo stesso modello |
| Sentinel-3 LST (model input) | osservato | LST Sentinel-3 del centro valido più vicino, assegnata alla cella |
| Land surface temperature (Landsat) | osservato | solo nelle date Landsat |
| SUHI (observed) | derivato | solo nelle date Landsat, con il riferimento rurale ufficiale |

- **Natura del giorno.** Ogni giorno indica se Landsat lo ha osservato o se
  contiene solo stime; i giorni invernali portano un avviso, perché
  l'addestramento contiene una sola data invernale.
- **Errori attesi.** La descrizione della raccolta riporta l'errore medio per
  data di M1: 2,45 °C sulla LST nel test esterno (2,78 °C in validazione
  incrociata) e 2,71 °C sulla SUHI ricavata. Nelle date Landsat la sezione
  mostra anche l'errore della stima in quella data, ottenuta escludendo la
  data dall'addestramento (non i luoghi).
- **SUHI stimata.** È mostrata solo quando le stime coprono almeno l'80%
  dell'area del riferimento rurale (in 11 giorni non accade).
- **Valori del giorno, lettura puntuale e scale.** Per il giorno scelto la
  sezione riporta i valori principali (riferimento rurale, SUHI media del
  poligono urbano, scarto temporale e copertura di Sentinel-3); il valore
  della cella sotto il puntatore è mostrato nella sezione; ogni layer ha una
  scala comune a tutti i giorni (2°–98° percentile dei valori di tutti i
  giorni, simmetrica per le mappe divergenti), calcolata dallo script di
  export.
- **Scala comune (opzione «Common scale for observed and estimated maps»).**
  Disattivata in partenza: ogni layer usa la propria scala, quindi lo stesso
  colore può valere valori diversi in layer diversi. Attivandola, i layer
  osservati, derivati e stimati della stessa grandezza nella raccolta mostrata
  (LST: `s3_lst`, `lst_model`, `lst_observed`, `lst`; SUHI: `suhi_observed`,
  `suhi_model`, `suhi_predicted`; componente A: `a_observed`, `a_predicted`)
  usano l'unione delle loro scale, simmetrica per le mappe divergenti, e un
  colore corrisponde allo stesso valore in tutti. I gruppi sono elencati
  esplicitamente per identificativo del layer in
  `frontend/src/hooks/useSuhiMaps.ts` (`LAYER_QUANTITY`), mai dedotti da
  unità o palette. Le mappe SHAP condividono sempre una scala tra loro.
- **Dettaglio di una cella.** Un clic su una cella colorata la seleziona come
  gli altri elementi della mappa (con la finestra di scelta se il clic colpisce
  anche una stazione o un comune). Il tab Details mostra raccolta, giorno,
  identificativo della cella, centro in EPSG:32632 e in EPSG:4326, avvisi del
  giorno e il valore della cella in tutti i layer di quel giorno, raggruppati
  in output del modello, osservati, derivati e spiegazione (SHAP), con il layer
  disegnato in quel momento indicato come «on map». La selezione è il punto
  cliccato: cambiando giorno o raccolta in Explore i valori si aggiornano per
  lo stesso punto. I valori sono letti dagli stessi file dei layer (nessun
  nuovo endpoint); nascondere le mappe chiude il dettaglio. La cella
  ispezionata è evidenziata sulla mappa da un contorno, costruito in
  EPSG:32632 e riproiettato esplicitamente in EPSG:3857 (per questo appare
  ruotato di circa 2°); è solo visualizzazione e non è selezionabile.
- **Mappe assenti in un giorno.** Nel selettore «Map» i layer che il giorno
  scelto non ha (per esempio la LST Landsat nei giorni «model only») restano
  elencati ma disattivati, con l'indicazione «(not on this day)». Se un layer
  già selezionato non esiste nel nuovo giorno, non viene disegnato nulla e un
  avviso lo dice esplicitamente, proponendo la stima della stessa grandezza
  (o il layer predefinito della raccolta); il cambio non è mai automatico.
- **Celle vuote.** Mancano dove manca un ingresso valido o un predittore
  completo: non viene riempito nulla.
- **Limite visibile.** Le mappe di M1 conservano in parte la struttura a
  blocchi dei pixel Sentinel-3 da circa 1 km: è una proprietà del modello
  lineare, non un errore di visualizzazione.

**CRS.** La griglia è a 100 m in EPSG:32632 e viene disegnata come immagine
in quella proiezione. OpenLayers la riproietta esplicitamente in EPSG:3857
tramite proj4 (`frontend/src/map/suhiLayer.ts`).

**Origine dei dati.** Le mappe non sono nel database: sono file prodotti dagli
script di export e letti dal backend in sola lettura, con verifica SHA-256,
dalle directory indicate da `UHAI_LST_MAPS_DIR` (raccolta principale) e
`UHAI_SUHI_MAPS_DIR` (raccolta esplorativa), vedere `backend/.env.example` e
[backend/README.md](../backend/README.md#map-collections-api). Una raccolta non
configurata compare come non disponibile; il resto della piattaforma continua
a funzionare.

## Esempio di utilizzo

1. Aprire l’applicazione: la mappa OpenStreetMap è centrata sull’Italia centrale
   e la barra laterale si apre su **Explore**. Fare clic su **My location**
   nella barra degli strumenti della mappa per ricentrarla sulla propria
   posizione attuale, se il browser concede l’autorizzazione.
2. Nella barra degli strumenti della mappa, in alto a destra, fare clic su
   **Draw AOI**.
3. Fare clic sulla mappa per aggiungere i vertici del poligono, doppio clic
   per chiuderlo. Un clic su un marcatore meteorologico durante il disegno
   non produce effetti: non interrompe il disegno né cambia l’elemento ispezionato.
4. La nuova AOI viene selezionata automaticamente e la barra laterale passa
   a **Details**, mostrando tipo di geometria, numero di vertici, area geodetica,
   centro e bounding box. Fare clic su **Close** oppure nuovamente sull’AOI
   sulla mappa per riaprirne il dettaglio, anche da Explore, senza perdere
   l’AOI. Usare **Delete AOI** nella barra della mappa per eliminarla, quindi
   disegnarne una nuova se necessario.
5. Tornare in **Explore**, nella sezione "Meteorological observations": scegliere
   una variabile (temperatura dell’aria in °C come predefinita o umidità relativa
   in %) e un **ambito geografico**: "Entire network", "Area of interest"
   (selezionabile soltanto dopo averne disegnata una; usa la bounding box
   dell’AOI, non un filtro esatto sul poligono) oppure "Around Arezzo", con
   raggio in chilometri, predefinito 30.
6. Usare **Data availability** per scegliere un istante opportuno: scorrere il
   calendario (le celle mostrano il numero di stazioni distinte per giorno),
   fare clic su un giorno per visualizzarne le 24 ore UTC e su un’ora per
   impostare l’istante al suo inizio, senza caricare automaticamente il layer.
   Il riepilogo mostra quante stazioni hanno un’osservazione *esattamente* in
   quell’istante rispetto a *qualsiasi momento entro* la tolleranza attuale
   (predefinita o "Custom" per un numero specifico di secondi): due conteggi
   diversi, mantenuti distinti.
7. Fare clic su **Load layer** per caricare effettivamente il layer. Modifiche
   successive, incluso l’ambito o il ridisegno/eliminazione dell’AOI quando
   usata come ambito, mostrano **"Changes not applied"** accanto al pulsante
   fino al successivo caricamento riuscito; legenda e riepilogo continuano
   sempre a descrivere ciò che è realmente sulla mappa.
8. Fare clic su un punto sulla mappa per vedere l’osservazione della stazione
   in **Details**: nome e codice della stazione, sorgente e rete, quota,
   coordinate, valore e unità, istanti di osservazione e registrazione nella
   sorgente (UTC) e anzianità rispetto all’istante richiesto. Se il clic
   intercetta anche l’AOI, un selettore compatto permette di scegliere cosa
   ispezionare. Impostare sotto un intervallo UTC **From**/**To** e fare clic
   su **Load series** per vedere la cronologia della stazione in un piccolo
   grafico a dispersione (punti non collegati; vedere «Layer delle osservazioni meteorologiche») e in una semplice tabella.
9. Modificare la selezione e fare clic su **Refresh layer** per ricaricare;
   in caso di errore, la mappa mantiene il caricamento precedente e il pannello
   lo segnala esplicitamente, consentendo comunque di riprovare.
