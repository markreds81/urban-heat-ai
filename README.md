> **Transizione del database (2026-10-07):** nuova installazione PostgreSQL 18/PostGIS
> su ARM64 nativo, dati SIR importati in `staging` (405 stazioni, 735,411 osservazioni)
> e modello in Celsius in `uhai`, con cataloghi di fornitori/reti, 11 stazioni
> AirQino e 7,730 osservazioni. L’API meteorologica deve ancora essere adattata
> a questo modello; le descrizioni delle funzionalità riportate sotto si riferiscono
> alla versione precedente dell’applicazione. Consultare la
> [configurazione del database](database/README.md) prima di avviare l’API.

# Urban Heat AI (UHAI)

**UHAI** (*Urban Heat AI*) è un progetto sperimentale dedicato all’identificazione
e all’analisi delle **isole di calore urbane (UHI)** a partire da dati geospaziali,
satellitari, climatici e ambientali.

L’obiettivo a lungo termine è una **piattaforma Web GIS** incentrata sulla mappa,
in cui combinare layer geospaziali e strumenti di analisi e, successivamente,
impiegare modelli di Machine Learning e intelligenza artificiale a supporto
dello studio dei fenomeni termici urbani.

Il progetto è sviluppato nell’ambito di un tirocinio universitario per un
Master in AI Engineering. Ha carattere **sperimentale e accademico**: non produce
risultati scientifici validati e non costituisce un servizio operativo.

<a id="data-sources"></a>

## Sorgenti dei dati

Le esportazioni MeteoHub v0.1 JSON Lines possono essere importate localmente,
inclusa l’esportazione SIR Toscana verificata. Il download automatico e
l’integrazione nel Web GIS non sono implementati.

Le consegne tabellari Sentinel-2, Sentinel-3 e Landsat dispongono ora di importer
diretti e tabelle normalizzate nel database. L’acquisizione satellitare automatica
rimane prevista per il futuro. Le sorgenti hanno i seguenti ruoli:

- **Sentinel-2** (Copernicus) — immagini ottiche multispettrali.
- **Sentinel-3** (Copernicus) — osservazioni termiche SLSTR.
- **Landsat 8** (USGS/NASA) — bande dell’infrarosso termico.
- **Dati climatici e ambientali** di enti pubblici come ARPA.

<a id="technology-stack"></a>

## Tecnologie utilizzate

| Ambito | Tecnologia | Stato |
| --- | --- | --- |
| Frontend | React + TypeScript + Vite | in uso |
| Frontend GIS | OpenLayers | in uso |
| Backend | Python + FastAPI | API di lettura implementata |
| Database | PostgreSQL + PostGIS | servizio locale di sviluppo |

<a id="current-status"></a>

## Stato attuale

Lo Sprint 1 ha prodotto un primo prototipo funzionante dell’interfaccia Web GIS.
Un servizio PostGIS locale di sviluppo contiene le osservazioni importate delle
stazioni (sorgente → rete → stazione → osservazione), esposte in sola lettura da
un backend Python/FastAPI. Il frontend utilizza ora questo backend: un **layer
delle osservazioni meteorologiche** consente di scegliere una variabile del
catalogo operativo (temperatura dell’aria, umidità relativa, pressione di stazione,
velocità/direzione del vento, precipitazione su 15 minuti) e un istante di
riferimento UTC, caricare un layer di punti GeoJSON sulla mappa OpenLayers e
ispezionare l’osservazione di una stazione con un clic. La barra laterale è
organizzata nelle due schede **Explore** (gestione dei layer) e **Details**
(elemento attualmente selezionato sulla mappa), predisposte per evolvere in
un’interfaccia Web GIS generale con nuovi tipi di layer e dettagli.
L’ingestione satellitare e la normalizzazione in PostgreSQL/PostGIS sono
implementate. Un modello diretto della SUHI è stato addestrato usando il
riferimento rurale comunale QGIS e ingressi completi satellitari, meteorologici
urbani e statici. Consultare [metodo e riproduzione](suhi/README.md) e
[valutazione e limiti](suhi/RESULTS.md). In assenza di ingressi obbligatori non
viene prodotta alcuna previsione. Il modello corrente in due componenti (A + B) è
descritto in [suhi/MODELLO_SPAZIALE.md](suhi/MODELLO_SPAZIALE.md); le sue mappe
già calcolate sono consultabili nel Web GIS come raccolta esplorativa, accanto alle mappe del modello M1 dell'ipotesi 2 (vedere «Mappe della temperatura superficiale e della SUHI nel Web GIS»).
Il Web GIS non esegue inferenza: mostra file esportati in precedenza.

<a id="sidebar-organization-explore-and-details-tabs"></a>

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

<a id="what-sprint-1-implements"></a>

### Funzionalità implementate nello Sprint 1

- Frontend React + TypeScript + Vite, avviabile localmente con un solo comando.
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

<a id="what-the-meteorological-observations-layer-implements"></a>

### Funzionalità del layer delle osservazioni meteorologiche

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
- OpenStreetMap e tutti gli strumenti AOI continuano a funzionare come prima,
  anche con il backend arrestato.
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

<a id="what-is-not-implemented-yet"></a>

### Funzionalità non ancora implementate

Servizi WMS/WMTS, acquisizione automatica dei dati, calcolo LST/UHI o inferenza
del modello nel Web GIS (le mappe SUHI sono file esportati), modelli AI validati, persistenza dell’AOI e qualsiasi interpolazione o
campionamento spaziale o temporale (calendario e grafico delle stazioni mostrano
esattamente quanto osservato, mai una serie completata o ricampionata).

<a id="suhi-maps-web-gis"></a>

### Mappe della temperatura superficiale e della SUHI nel Web GIS

Nella scheda **Explore** la sezione «Surface temperature and SUHI» mostra
mappe a 100 m organizzate in due **raccolte**, scelte da un selettore:

- **Estimated from Sentinel-3 (main model M1)** — la raccolta principale,
  prodotta da `suhi/export_lst_maps.py` con il modello M1 dell'ipotesi 2
  (`suhi/PROTOCOLLO_IPOTESI_2.md`). Contiene 205 giorni: le 33 date Landsat
  della coorte e 172 giorni senza una scena Landsat utilizzabile, in cui
  Sentinel-3 copre almeno l'80% delle celle comunali entro ±60 minuti
  dall'ora nominale del passaggio Landsat (09:53 UTC).
- **Landsat dates: A + B analysis (exploratory)** — le mappe esplorative
  della scomposizione A + B sulle 33 date Landsat (`suhi/export_maps.py`,
  `suhi/MODELLO_SPAZIALE.md`).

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
[backend/README.md](backend/README.md#map-collections-api). Una raccolta non
configurata compare come non disponibile; il resto della piattaforma continua
a funzionare.

<a id="backend-read-api"></a>

## API di lettura del backend

Un backend Python + FastAPI in [`backend/`](backend/README.md) espone endpoint
in sola lettura sulle tabelle meteorologiche operative (sorgente → rete →
stazione → osservazione) già importate in PostGIS, incluso il layer di punti
GeoJSON (`/api/v1/meteo/layers/observations`) utilizzato dal layer meteorologico
del frontend. Consultare [`backend/README.md`](backend/README.md) per
installazione, configurazione, elenco completo degli endpoint, contratto GeoJSON,
regole di selezione per variabile ed esempi di chiamata sui dati reali.
È una semplice API di lettura dei dati osservati: nessun calcolo LST/UHI,
nessun codice AI/modelli, nessun endpoint di scrittura.

<a id="repository-structure"></a>

## Struttura del repository

```text
urban-heat-ai/
├── frontend/            # React + TypeScript + Vite Web GIS client
│   ├── public/
│   ├── src/
│   │   ├── api/         # typed backend client
│   │   ├── components/  # layout, map and sidebar React components
│   │   ├── hooks/       # bridge between OpenLayers/backend state and React
│   │   ├── map/         # OpenLayers logic (map, styles, AOI + meteo layers)
│   │   ├── testSupport/ # test-only helpers (fake OpenLayers map context)
│   │   ├── types/       # shared domain types (AOI, backend contracts)
│   │   └── utils/       # formatting, UTC time and value-scale helpers
│   └── package.json
├── backend/              # Python + FastAPI read API (see backend/README.md)
│   ├── app/              # routers, services/SQL, schemas, config, db pool
│   └── tests/
├── database/            # initialization SQL and database documentation
├── importers/           # data importers (MeteoHub, satellites, QGIS) and tests
├── audits/              # read-only, reproducible database audits
├── suhi/                # SUHI pipelines: direct baseline, A + B model, map export (see suhi/MODELLO_SPAZIALE.md)
├── docker-compose.yaml  # persistent development PostGIS service (+ optional backend profile)
├── AGENTS.md            # guidelines for AI agents working on this repository
├── README.md
└── .gitignore
```

<a id="requirements"></a>

## Requisiti

- **Node.js >= 20.19** (sviluppato con Node 22) e **npm 10+**.
- Un browser moderno.
- Accesso a Internet: i tile OpenStreetMap sono caricati dai server pubblici.

<a id="development-database"></a>

## Database di sviluppo

Eseguire `docker compose up -d --wait` dalla radice del repository per
inizializzare il database `uhai` con PostGIS e un volume dati persistente.
È necessario Docker. Consultare [database/README.md](database/README.md) per
credenziali e dettagli del ciclo di vita. Lo schema `uhai` contiene
`meteo_source`, `meteo_network`, `meteo_station`, i cataloghi `meteo_variable`
e `meteo_context` e la tabella long `meteo_observation` (una riga per stazione,
variabile e istante), con sequenze esplicite e indici spaziali/per serie temporali;
i dati grezzi importati risiedono separatamente in `staging` e non sono mai letti
dall’API. Consultare [database/README.md](database/README.md) per modello,
funzioni di importazione e corrispondenze verificate delle sorgenti.

<a id="import-meteohub-observations"></a>

## Importazione delle osservazioni MeteoHub

L’[importer Python](importers/README.md) carica MeteoHub v0.1 JSON Lines nelle
tabelle di staging (`staging.sir_*`), con letture in streaming, transazioni
atomiche per file e rilevamento dei duplicati. Valori originali, livelli completi
e intervalli temporali sono conservati. Un piccolo catalogo WMO Table B
verificato fornisce nomi delle variabili e associazioni normalizzate delle unità,
senza convertire i valori memorizzati. Consultare la
[documentazione dell’importer](importers/README.md).

L’importer non modifica le tabelle operative `uhai` lette dall’API. Le nuove
righe di staging vengono trasferite separatamente, con conversione delle unità
e corrispondenze verificate tra variabili e contesti, mediante
`SELECT * FROM staging.import_sir();` (vedere
[database/README.md](database/README.md)).

<a id="install-and-run-the-frontend"></a>

## Installazione e avvio del frontend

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

<a id="running-the-frontend-against-the-backend"></a>

### Esecuzione del frontend collegato al backend

Il layer delle osservazioni meteorologiche richiede che il backend sia in
esecuzione (vedere [`backend/README.md`](backend/README.md)):

```bash
docker compose up -d --wait                                    # PostGIS
.venv/bin/uvicorn app.main:app --app-dir backend --reload --port 8000   # backend, in one terminal
cd frontend && npm run dev                                      # frontend, in another terminal
```

Il frontend legge l’URL di base del backend da `VITE_UHAI_API_BASE_URL`
(vedere `frontend/.env.example`), con valore predefinito
`http://127.0.0.1:8000`, la stessa porta predefinita di `backend/README.md`.
Non occorre quindi alcuna configurazione se entrambi vengono eseguiti localmente
con i valori predefiniti documentati. Ogni altra parte dell’applicazione,
OpenStreetMap e strumenti AOI, continua a funzionare anche con il backend
arrestato; soltanto il pannello meteorologico ne segnala l’indisponibilità.

<a id="using-the-prototype"></a>

## Utilizzo del prototipo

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
   grafico a dispersione (punti non collegati; vedere «Funzionalità del layer
   delle osservazioni meteorologiche») e in una semplice tabella.
9. Modificare la selezione e fare clic su **Refresh layer** per ricaricare;
   in caso di errore, la mappa mantiene il caricamento precedente e il pannello
   lo segnala esplicitamente, consentendo comunque di riprovare.

<a id="roadmap"></a>

## Piano di sviluppo

<a id="available-now-sprint-1"></a>

### Disponibile ora nello Sprint 1

- Mappa di base OpenStreetMap con OpenLayers.
- Interfaccia incentrata sulla mappa con barra laterale destra, schede
  Explore/Details e barra degli strumenti AOI sovrapposta alla mappa.
- AOI poligonale: disegno, selezione, eliminazione.
- Dettagli AOI in Details, con area geodetica e bounding box EPSG:4326.

<a id="available-now-backend-read-api"></a>

### Disponibile ora nell’API di lettura del backend

- API di lettura Python + FastAPI sulle tabelle meteorologiche operative:
  stazioni con sorgente/rete, catalogo operativo delle variabili, serie
  temporali delle stazioni, disponibilità temporale e layer di osservazioni
  GeoJSON. Consultare [`backend/README.md`](backend/README.md).

<a id="available-now-meteorological-observations-layer"></a>

### Disponibile ora nel layer delle osservazioni meteorologiche

- Selezione di variabile/istante nel frontend tramite API (scheda Explore,
  tolleranze predefinite, avviso "Changes not applied"), layer di punti
  OpenLayers, dettaglio della stazione in Details e legenda basata sui valori.
  Vedere «Funzionalità del layer delle osservazioni meteorologiche».
- Un clic che intercetta più elementi selezionabili, come una stazione e
  l’AOI, presenta un selettore esplicito senza dedurre la scelta.
- Ambito geografico (intera rete / bounding box AOI / raggio Around Arezzo),
  calendario di disponibilità e griglia oraria con riepilogo per istante
  distinto tra corrispondenze esatte ed entro tolleranza, grafico della
  cronologia per stazione. Per la semantica esatta vedere «Funzionalità del
  layer delle osservazioni meteorologiche» e la sezione "Temporal availability"
  di `backend/README.md`.

<a id="future-not-implemented-not-yet-designed-in-detail"></a>

### Sviluppi futuri non implementati né ancora progettati nel dettaglio

- Un grafico più ricco delle serie temporali delle stazioni, con linee collegate
  su un calendario nominale di acquisizione verificato, zoom/spostamento e
  sovrapposizione di più variabili. Il grafico di questo sprint mantiene
  deliberatamente punti non collegati sull’intervallo scelto dall’utente;
  vedere «Funzionalità del layer delle osservazioni meteorologiche».
- Aggiornamento automatico dei layer allo spostamento/zoom della mappa
  (in questo sprint il caricamento avviene soltanto con un’azione esplicita).
- Persistenza dell’AOI e importazione/esportazione GeoJSON.
- Ulteriori mappe di base e layer raster/vettoriali sovrapposti.
- Acquisizione automatica e maggiore copertura temporale dei prodotti satellitari.
- Acquisizione automatica e visualizzazione Web GIS delle osservazioni climatiche/ambientali.
- Validazione indipendente stagionale e su altri anni e miglioramento delle
  prestazioni sulle anomalie SUHI estreme.
- Inferenza del modello SUHI su richiesta nel Web GIS (oggi si consultano
  soltanto mappe esportate) e mappe per le date senza Landsat.

<a id="license-and-data-attribution"></a>

## Licenza e attribuzione dei dati

I tile cartografici sono © dei contributori
[OpenStreetMap](https://www.openstreetmap.org/copyright).
I dataset futuri manterranno licenze e attribuzioni proprie, documentate
insieme alla provenienza.

<a id="temperature-comparability-report"></a>

## Report sulla confrontabilità delle temperature

In `audits/analyze_temperatures.py` è disponibile una verifica riproducibile
in sola lettura. Riporta contesti delle temperature, cadenza osservata, intervalli
mancanti a fini diagnostici, sovrapposizione temporale esatta e scenari separati
ed espliciti di tolleranza verso il passato. È possibile riconciliare un file
JSONL originale facoltativo tramite conteggi dei timestamp. Consultare le
[istruzioni della verifica](audits/README.md#audit-di-confrontabilità-delle-temperature).
I file HTML/JSON/CSV generati si trovano nella cartella ignorata `data/reports/`;
non sono implicate interpolazione, classificazione urbana/rurale o certificazione
di qualità.

<a id="tuscany-municipal-boundaries"></a>

## Confini comunali della Toscana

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
catastali o analisi. Nessuna migrazione modifica la tabella importata. Date e
licenze dello shapefile importato non sono registrate da questa funzionalità;
il layer rispecchia il dataset fornito, senza attestare l’attualità dei confini
amministrativi. Dati dei confini mancanti producono un errore del layer con
possibilità di riprovare, senza impedire l’uso delle osservazioni meteorologiche.

<a id="measurement-variables-and-units"></a>

## Variabili misurate e unità

Le osservazioni operative seguono il modello long: un `value` per stazione,
variabile e istante, nell’unità della relativa voce `uhai.meteo_variable`,
per esempio `AIR_TEMP` (temperatura dell’aria, gradi Celsius), `REL_HUMIDITY`
(umidità relativa, percentuale 0–100), `ATM_PRESSURE` (pressione di stazione,
hPa), `WIND_SPEED` (m/s), `WIND_DIRECTION` (gradi dal nord geografico),
`PRECIPITATION` (mm accumulati nel periodo del contesto dell’osservazione).
`elevation` è la quota della stazione in metri, sia nello staging sia in uhai.
Le osservazioni SIR originali nello staging conservano le unità originali del
catalogo, per esempio K e Pa; la conversione appartiene all’importazione
operativa, mai all’ingestione nello staging.

<a id="observation-timestamps"></a>

## Timestamp delle osservazioni

- `observed_at`: l’istante in cui la stazione ha osservato l’evento.
- `registered_at`: l’istante in cui il sistema a cui appartiene la stazione
  ha registrato l’evento. **Non** è il timestamp di ingestione in UHAI.

Entrambi i campi usano `timestamptz`. `registered_at` ammette NULL e non ha
valore predefinito. Copiarlo soltanto quando esplicitamente fornito dalla
sorgente, preservando l’istante e normalizzandone la presentazione in UTC.
Se non disponibile, lasciarlo NULL: non sostituirlo con l’ora attuale,
l’istante dell’osservazione o il timestamp di un file. Non fa parte della
chiave univoca stazione/variabile/observed_at.

Denominazione delle stazioni operative: `uhai.meteo_station.code` è
l’identificatore sorgente della stazione, univoco all’interno di
fk_meteo_network. `display_name` è l’etichetta leggibile. Lo staging SIR
conserva il campo originale `external_id`; non rinominarlo implicitamente
nell’adattamento del modello operativo.

<a id="operational-provider-and-network-hierarchy"></a>

## Gerarchia operativa di fornitori e reti

`uhai.meteo_source` memorizza `code` del fornitore in maiuscolo, univoco tramite
vincolo CHECK, e `display_name`. `uhai.meteo_network` lo referenzia tramite
`fk_meteo_source`; i codici delle reti sono univoci nel fornitore.
`uhai.meteo_station` referenzia ora soltanto `fk_meteo_network`, con unicità su
`(fk_meteo_network, code)`. Le precedenti colonne testuali `source` e `network`
della stazione non esistono più. Tutte le PK dei cataloghi sono int4 con sequenze
esplicite associate tramite ownership. Le chiavi esterne impediscono
l’eliminazione di fornitori/reti referenziati. I campi dello staging SIR
rimangono invariati.

L’inizializzazione di un database vuoto (`database/init/01-schema.sql` per le
tabelle, `02-functions.sql` per le funzioni, `03-data.sql` per i dati fissi)
popola soltanto fornitori, reti, variabili e contesti, con semplici istruzioni
`INSERT INTO`. Le funzioni di importazione (`staging.import_sir`,
`staging.import_itis`, `staging.import_airqino2`, `staging.import_skytel`)
li cercano per codice, mai tramite PK codificate direttamente, e falliscono
se una voce manca. La precedente importazione AirQino aggregata
(`staging.import_airqino`) è dismessa; la tabella grezza viene conservata
soltanto come dato originale.

Il fornitore di una rete rappresenta quello attuale. Una sua modifica non deve
essere interpretata come riscrittura della provenienza storica delle importazioni;
registrare tale provenienza separatamente. Un registro storico automatizzato
delle importazioni non è ancora implementato.

Le osservazioni operative sono state ricostruite nel modello long il 2026-10-10
dalle tabelle di staging (SIR, ITIS, AirQino istantaneo). Dal 2026-10-13 le
osservazioni AirQino usano il contesto INSTANT_4M, con sensori a circa 4 m dal
suolo. SkyTel Arezzo (2 stazioni, letture istantanee ogni 5 minuti) è stato
importato tramite `staging.import_skytel` il 2026-10-13, sostituendo l’estrazione
oraria del 2026-10-11. Consultare `database/README.md` per corrispondenze delle
sorgenti, contesti di misura, regole `loaded`/replay, procedura di transizione
e conteggi verificati.

<a id="satellite-database-schema"></a>

## Schema del database satellitare

Le sei tabelle di persistenza satellitare, il contratto di importazione diretta
e le viste filtrate per qualità sono documentati in
[database/README.md](database/README.md#satellite-persistence--28-october-2026).
Viene prepopolato soltanto il catalogo delle piattaforme (Sentinel-2,
Landsat 8/9, Sentinel-3); l’ingestione satellitare diretta CSV/gzip è implementata
in `importers/import_sentinel2.py`. Le osservazioni satellitari sono importate;
la copertura attuale del modello è documentata nei [risultati SUHI](suhi/RESULTS.md).

<a id="thermal-satellite-deliveries"></a>

### Consegne satellitari termiche

Le osservazioni Landsat e Sentinel-3 su scansione nativa dispongono di tabelle
dedicate e importer CSV diretti (`importers/import_landsat.py` e
`importers/import_sentinel3.py`). Entrambi supportano validazione offline, batch
di dimensione limitata, importazioni atomiche per file e controlli di replay.
Le consegne termiche sono state importate. Consultare la
[documentazione del database](database/README.md#direct-landsat-and-sentinel-3-imports--31-october-2026).
