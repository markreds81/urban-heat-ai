# AGENTS.md — indicazioni per chi lavora su UHAI

Questo file è rivolto agli agenti AI, e alle persone che lavorano con loro, che
contribuiscono al repository **Urban Heat AI (UHAI)**. Va letto prima di
modificare qualsiasi cosa e aggiornato quando cambiano le regole del progetto.
Descrive lo stato attuale; la storia del lavoro è nella cronologia Git.

## Riferimento principale

- Il riferimento principale è la tesi del Master in AI Engineering «Urban Heat
  AI: identificazione e previsione delle isole di calore urbane mediante
  Machine Learning e dati geospaziali» (`Tesi finale.odt`). Numeri, nomi,
  metodi e verdetti del repository devono essere coerenti con la tesi; una
  discrepanza va segnalata al responsabile del progetto, non risolta in
  silenzio.
- Numerazione delle ipotesi: **ipotesi 1** = calibrazione intersensore M0
  (baseline); **ipotesi 2** = modelli con covariate fini M1–M4. **M1 (Ridge)
  è il modello operativo.**
- I numeri della tesi provengono dai run con tag `20261213` in `data/reports/`
  e dai pacchetti `tesi-ipotesi2-20261213` e `tesi-esplorative-20261213`.
  Lo stesso tag è usato da `setup/` (ricostruzione dell'ambiente da zero):
  se cambiano i run di riferimento o i dati originali vanno aggiornati
  `REFERENCE_TAG` in `setup/originals.py`, le cartelle delle mappe in
  `setup/bootstrap.sh`, `setup/originals.sha256` (comando `manifest`) e i
  conteggi di `setup/check_database.py`.
- Lo studio è la base di partenza per sviluppi applicativi con Sigeo, che
  sostiene il percorso del responsabile per acquisire competenze di AI e
  Machine Learning. Nuove alternative si valuteranno in seguito, su sua
  richiesta.

## Principi del progetto

- **Non dare per disponibile una fonte di dati** prima di averla verificata
  (accesso, credenziali, licenza, copertura, frequenza, risoluzione).
- **La temperatura della superficie (LST) non è la temperatura dell'aria**:
  sono grandezze fisiche diverse, misurate da strumenti diversi.
- **Una mappa di LST non è di per sé una mappa dell'isola di calore**: la SUHI
  è relativa e richiede una definizione esplicita, un riferimento rurale e una
  metodologia documentata.
- Distinguere **dati osservati, dati derivati, stime dei modelli e
  spiegazioni** nel codice, nell'interfaccia e nella documentazione.
- **Conservare provenienza e metadati** dei dati (fonte, ID del prodotto, data
  di acquisizione, livello di elaborazione, CRS, unità, licenza).
- **Riproducibilità**: passaggi deterministici, parametri registrati, ingressi
  versionati.
- **Niente architettura prematura**: nessun servizio, coda, orchestrazione o
  dipendenza cloud senza un'esigenza concreta.
- **Non inventare** risultati scientifici, algoritmi, accuratezze o
  prestazioni.

## Sviluppo

- Frontend: **React + TypeScript (strict) + Vite**, cartografia con
  **OpenLayers**. Tipi espliciti ai confini pubblici; evitare `any` (meglio
  `unknown` con restrizione del tipo).
- Componenti piccoli con una responsabilità chiara. La logica OpenLayers sta
  in `src/map`, il collegamento con React in `src/hooks`, la presentazione in
  `src/components`.
- Backend: **Python + FastAPI**, API di sola lettura. Database:
  **PostgreSQL + PostGIS**.
- **Nessuna dipendenza senza una ragione concreta**; preferire CSS semplice e
  API standard del browser a framework UI pesanti.
- **Non implementare funzionalità non richieste**, anche se sembrano facili:
  proporle.

## Principi GIS

- **Dichiarare sempre il CRS** quando conta (commenti, tipi, documentazione,
  interfaccia).
- **Non assumere EPSG:3857**: la vista cartografica è in Web Mercator, ma i
  dati arrivano in EPSG:4326, in zone UTM (EPSG:32632, 32633), in EPSG:3003 o
  in griglie di prodotto.
- **Trasformazioni di coordinate sempre esplicite**, mai affidate a una
  proiezione predefinita implicita.
- **Attenzione alle unità** (metri, gradi, pixel). Mai calcolare un'area in Web
  Mercator e presentarla come area reale: usare funzioni geodetiche (`ol/sphere`
  nel frontend, `geography` di PostGIS nel backend).
- **Documentare le trasformazioni** applicate ai dati (riproiezione,
  ricampionamento, cambio di scala, mascheramento delle nubi, conversione di
  unità).
- **Non alterare i dati scientifici originali** senza conservare provenienza
  ed elenco delle trasformazioni; dati grezzi ed elaborati restano separati.

## Convenzioni di lavoro

- Leggere il repository prima di scrivere; non cancellare né sovrascrivere
  materiale esistente senza motivo.
- Mantenere le modifiche nell'ambito richiesto e riportare ciò che si è
  lasciato fuori e perché.
- Verificare prima di dichiarare concluso un lavoro: i test della parte
  toccata (sezione «Test» di `README.md`) e, per il frontend, `npm install`,
  `npm run typecheck`, `npm run lint`, `npm run build` in `frontend/`.
- **Non fare commit né push** senza una richiesta esplicita; non modificare la
  configurazione dei remote Git.
- **Lingua.** Tutta la documentazione del progetto (README, documentazione
  tecnica, report, questo file) è in **italiano**. Testi dell'interfaccia,
  identificatori e commenti nel codice restano in **inglese**. La
  conversazione con il responsabile è in italiano.
- Nella documentazione restano invariati dati, valori numerici, soglie, unità,
  formule, comandi, blocchi di codice, identificatori, percorsi, nomi di file,
  URL e nomi definiti da codice, database, API o prodotti esterni.
- **Un solo documento.** Tutta la documentazione del progetto sta in
  `README.md` nella radice, senza ripetizioni tra le sezioni; non si creano
  altri file Markdown nelle sottocartelle. Fanno eccezione questo file e il
  protocollo `models/lst_fusion/PROTOCOLLO_IPOTESI_2.md`.
- **La documentazione descrive lo stato attuale**: niente cronologia delle
  sperimentazioni o dei passaggi intermedi; `README.md` descrive solo ciò che è
  implementato e mette il lavoro futuro nella sezione «Limiti e roadmap».
- Preferire la chiarezza all'astuzia: il repository è anche un materiale
  didattico.

## Organizzazione del repository

Struttura delle cartelle, architettura, ambienti e comandi sono descritti in
`README.md` («Organizzazione del repository», «Avvio e ambienti»). Gli
ambienti sono tre: `.venv` (importer e backend), `models/.venv`
(modelli) e `frontend/node_modules` (Web GIS).

## Database

- Lo schema canonico è in `database/init/`: `01-schema.sql` (tabelle,
  sequenze, indici), `02-functions.sql` (funzioni, trigger, viste),
  `03-data.sql` (cataloghi fissi con semplici `INSERT INTO`, nessuna funzione
  che li popoli). Non si mantengono migrazioni finché il modello non si
  stabilizza; per aggiornare una funzione su un volume esistente si riesegue
  `02-functions.sql`.
- **Modello operativo e provenienza.** Non esiste uno schema di staging: gli
  importer leggono i file originali, che restano fuori da PostgreSQL, e
  scrivono solo in `uhai` (`meteo_source` → `meteo_network` → `meteo_station`
  → `meteo_observation`, con i cataloghi `meteo_variable` e `meteo_context`).
  Ogni file importato è registrato in `uhai.meteo_delivery` con SHA-256 e
  conteggi; non vanno reintrodotte tabelle grezze nel database.
- **Convenzioni.** Tabelle applicative nello schema `uhai`; PK `pkid` (int4, o
  int8 per le osservazioni); FK `fk_<tabella>`; sequenze esplicite
  `<tabella>_seq` con ownership. Mai `name` come nome di colonna o campo nei
  modelli e nei contratti del progetto (SQL, Pydantic, API, TypeScript): si usa
  `display_name` per le etichette o un nome specifico (sono esclusi i formati
  esterni). Nessun suffisso di unità nei nomi:
  le unità stanno nel catalogo, nei commenti SQL e nella documentazione.
- **Osservazioni meteorologiche.** Una riga per stazione, variabile e istante
  (`observed_at`), con `value` finito, non nullo, nei limiti della variabile e
  nell'unità del catalogo (`AIR_TEMP` °C, `REL_HUMIDITY` %, `ATM_PRESSURE` hPa,
  …). Nessuna riga per i valori mancanti; gli zeri sono validi. Un solo
  contesto per serie stazione/variabile. `elevation` e `level_height` sono in
  metri.
- **Timestamp.** `observed_at` è l'istante dell'osservazione (per le
  statistiche, la fine dell'intervallo); `registered_at` è l'istante di
  registrazione nel sistema della stazione, non l'ingestione in UHAI: è
  nullable, senza valore predefinito, si copia solo se fornito dalla sorgente
  e non si sostituisce mai con l'ora attuale, di osservazione o di un file.
  Entrambi `timestamptz`, presentati in UTC.
- **Unità.** Le unità delle sorgenti si ricavano da documenti verificati (per
  SIR il WMO Codes Registry, BUFR Table B, tramite il catalogo in
  `importers/catalogs/`) o da conferme del responsabile, mai dai valori. La
  conversione (K − 273.15, Pa ÷ 100) avviene solo nell'importer, secondo la
  corrispondenza documentata in `README.md`. Descrittori non supportati o unità in
  conflitto falliscono esplicitamente. Un campo non si mappa mai dal solo nome.
- **Fornitori e reti.** I codici dei fornitori sono maiuscoli e univoci; quelli
  delle reti univoci nel fornitore; quelli delle stazioni nella rete. Le
  importazioni risolvono cataloghi, fornitori e reti per codice, mai per PK
  numerica, e falliscono se mancano. Il fornitore di una rete è quello attuale,
  non la storia delle importazioni.
- **Importazioni meteorologiche** (`importers/import_meteohub.py`,
  `import_itis.py`, `import_airqino.py`, `import_skytel.py`, con il motore
  comune `meteo_import.py`): una transazione per file, classificazione
  set-based in una tabella temporanea; righe sorgenti discordanti sulla stessa
  identità sono conflitti e nessuna prevale; i valori memorizzati non vengono
  mai sovrascritti; un file già registrato (stessa rete e SHA-256) si salta.
  Gli errori imprevisti del database annullano il file.
- **Dati già importati.** Osservazioni meteorologiche (SIR, ITIS, AirQino,
  SkyTel), consegne satellitari e riferimenti territoriali sono già nel
  database (conteggi nella sezione «Contenuto attuale» di `README.md`). **Non ripetere importazioni o
  promozioni, non importare nuove sorgenti e non sostituire estrazioni** senza
  una richiesta esplicita del responsabile.
- Vincoli specifici delle sorgenti:
  - SIR: la sorgente non fornisce identificativi, quindi i codici di stazione
    sono interni (`SIR-` + MD5 dell'EWKB XDR delle coordinate) e non vanno
    presentati come codici ufficiali.
  - ITIS: `dataora` è l'ora locale `Europe/Rome`; non sostituire mai un offset
    fisso all'ora civile italiana. Posizione: centro della cella Plus Code
    `8FMHFV7F+W8`, non la posizione rilevata del sensore.
  - AirQino: letture istantanee in UTC, sensori a circa 4 m dal suolo
    (`INSTANT_4M`); coordinate dalla lettura ammissibile più recente del
    file, mai dall'ordine fisico delle righe; letture più vecchie dell'ultima
    osservazione memorizzata non spostano la stazione. L'estrazione aggregata
    (`AirQino_Dataset_AREZZO.csv`, `bucket_start_timestamp`) non va mai
    importata.
  - SkyTel: due stazioni Weather Underground, altezza non documentata; righe
    con temperatura e umidità entrambe 0 sono segnaposto e vengono rifiutate.
    Valori da `metric_tempAvg`/`humidityAvg`, registrati come istantanei per
    decisione del responsabile; il significato di `Avg` è un limite noto.
    La sostituzione dell'estrazione segue la procedura descritta in `README.md` (SkyTel).
  - Colonne ITIS diverse da temperatura e umidità e SIR B13012 non si
    importano finché significato, unità e intervallo non sono documentati.

## Dati satellitari

- Gli importer (`importers/import_sentinel2.py`, `import_landsat.py`,
  `import_sentinel3.py`) leggono le consegne direttamente nelle tabelle
  normalizzate: ogni file è atomico, l'hash dei byte consegnati
  è verificato, e una consegna già completa si salta solo dopo averne
  verificato contenuto e metadati. Il fornitore di tutte le consegne è
  `SIGEO`.
- Conservare i file originali (CSV/gzip e JSON) fuori da PostgreSQL e il JSON
  completo nei metadati dell'estrazione. Prodotti o consegne corretti creano
  nuovi record, mai sovrascritture.
- Le griglie descrivono i tile sorgenti completi, non i ritagli; le dimensioni
  del tile non si deducono mai dal ritaglio; le griglie referenziate sono
  immutabili. I centri dei pixel sono trasformati esplicitamente in EPSG:32632.
  Sentinel-3 non ha griglia né impronta: si conservano solo i centri in
  EPSG:4326.
- Un valore mancante non è mai zero; validità, flag di qualità e codici grezzi
  si conservano.
- Completamento dell'importazione e accettazione scientifica sono
  indipendenti: gli importer non accettano mai una consegna. Sentinel-2 a 20 m
  resta `flagged` finché il campionamento nearest da 10 a 20 m dichiarato dal
  fornitore non è verificato in modo indipendente.
- Nessuna FK verso le stazioni meteorologiche: stazioni e osservazioni
  satellitari si associano con regole spaziali e temporali esplicite.

## Area di studio e riferimento rurale

- L'area di studio è **il Comune di Arezzo**; anche il riferimento rurale è
  limitato al comune. La parte della maschera QGIS esterna al comune è solo un
  margine di preparazione: non va usata né va richiesta copertura satellitare
  esterna.
- Il riferimento rurale adottato è la vista `uhai.suhi_rural_reference`:
  terreno agricolo WorldCover (classe 40), ad almeno 500 m dall'edificato, con
  quota tra 230 e 270 m, intersecato con il confine comunale (2,77 km²); la
  temperatura rurale è la media pesata per area. È una **decisione del
  responsabile**: non va cambiata senza sua richiesta. Le altre varianti sono
  solo analisi di sensibilità.
- `SUHI(x,t) = LST(x,t) − LST_rurale(t)`. Non costruire un riferimento rurale
  diverso, non usare il confine comunale come maschera rurale e non
  considerare rurale l'intero territorio non urbano.
- I layer QGIS originali sono conservati nel CRS nativo EPSG:3003 con la loro
  provenienza (sezione «Riferimenti territoriali» di `README.md`).

## Modelli

- Tutto il codice dei modelli è in `models/` e gira nell'ambiente unico
  `models/.venv` (`models/requirements.txt`, versioni fissate; nessun Python di
  applicazioni GIS, nessun binding `osgeo`). Gli script si eseguono dalla
  radice come moduli: `models/.venv/bin/python -m models.<cartella>.<script>`.
  `models/run_all.sh <tag>` riesegue l'intera catena; i pacchetti per la tesi
  leggono i run con `--tag`.
- **Modello principale** (`models/lst_fusion/`, capitoli 4–6 e 8 della tesi):
  stima della LST Landsat a 100 m da Sentinel-3 e 28 covariate, sulle 33 date
  con almeno l'80% delle celle comunali valide; validazione incrociata
  spazio-temporale a 5 fold diagonali e test esterno su 16 scene mai usate.
  Verdetti: M1 contro M0 **conferma**; M2 e M3 contro M1 **smentita**. La SUHI
  è derivata dalla LST stimata con il riferimento rurale stimato.
- **Analisi esplorative** (capitolo 7): il modello diretto della SUHI
  (`models/direct/`) e la scomposizione A + B con sensibilità al riferimento e
  ablazioni ISPRA e DSM (`models/ab/`). Vanno sempre presentate come tali.
- **Protocollo.** `models/lst_fusion/PROTOCOLLO_IPOTESI_2.md` è stato scritto
  prima dell'esecuzione; ogni run ne conserva una copia con il suo SHA-256.
  **Le sue regole non si modificano** (domanda, coorte, dati, modelli,
  iperparametri, validazione, metrica, regole di decisione). Etichette e
  riferimenti (nomi, percorsi, rimandi al codice) si possono aggiornare su
  richiesta del responsabile, in un commit dedicato registrato nella tabella
  dei commit del protocollo in `README.md`. I nomi dei run e le date che
  documentano l'ordine delle decisioni restano invariati.
- **Regole di metodo.** Nessuna imputazione: un ingresso mancante significa
  nessuna stima. Nessuna temperatura Landsat, temperatura rurale o etichetta
  tra i predittori. Iperparametri fissati a priori. Le date della coorte sono
  già state esaminate: ogni nuova ottimizzazione su di esse va dichiarata come
  esplorativa, e ogni variante nata dai risultati (per esempio alberi senza
  predittori costanti entro la data, o modelli che separano livello e
  struttura) richiede un nuovo protocollo e dati nuovi.
- **Fuori dallo studio**: stima della temperatura dell'aria dalla LST,
  kriging, estensione multi-città, reti neurali. Le stazioni meteorologiche
  restano un riscontro qualitativo, mai una verità a terra della LST.
- **Nuovi esperimenti di ML** solo su richiesta esplicita del responsabile.
- Non ripristinare dalla cronologia Git la stima della LST cancellata in
  passato («LST v1») né i suoi risultati, e non citare come risultati i valori
  della prima parte del documento del Vault `Analisi ipotesi modello.md`
  (conversazione con un chatbot, non verificata).
- I dati di riferimento (progetto QGIS, raster WorldCover e DTM, carta ISPRA,
  fogli del DSM 2021) sono nel Vault del responsabile, non nel repository; gli
  script ne verificano gli hash. Il LiDAR regionale non va usato (riservato
  agli enti pubblici).

## Web GIS

- Il backend serve dati osservati e mappe esportate; **non esegue inferenza**.
  Le mappe termiche sono file prodotti dai modelli, verificati con SHA-256 e
  letti da `UHAI_LST_MAPS_DIR` (raccolta principale `lst-sentinel3`, modello
  M1) e `UHAI_SUHI_MAPS_DIR` (raccolta esplorativa `suhi-ab`); non vanno
  caricate nel database. Ogni layer dichiara se è osservato, derivato, stima
  del modello o spiegazione.
- La griglia delle mappe è in EPSG:32632 e il frontend la riproietta
  esplicitamente in EPSG:3857 (proj4); i punti delle stazioni arrivano in
  EPSG:4326.
- Il layer meteorologico si carica solo con un'azione esplicita (nessun
  aggiornamento automatico allo spostamento della mappa); le modifiche non
  ancora applicate sono sempre segnalate («Changes not applied»), mai applicate
  in silenzio.
- L'ambito «Around Arezzo» usa il centro fisso lon 11.88068 / lat 43.46276
  (EPSG:4326), definito in `backend/app/geo.py` e replicato in
  `frontend/src/map/config.ts`: non va sostituito. `bbox` e `radius_km`
  insieme sono un errore 422.
- La serie di una stazione si mostra come punti non collegati: nessuna linea e
  nessuna interpolazione delle lacune, perché non esiste un calendario nominale
  di acquisizione verificato. Nessun dato meteorologico viene interpolato.
- La geolocalizzazione del browser («My location») resta lato client e non
  viene mai inviata al backend.
