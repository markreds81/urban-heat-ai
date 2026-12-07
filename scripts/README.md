> L'importer MeteoHub e l'audit SIR operano solo sulle tabelle di staging
> `staging.sir_station`, `sir_variable`, `sir_observation` e `sir_unit`
> (valori e unità originali). La promozione al modello operativo lungo in
> `uhai` è una chiamata SQL separata (`staging.import_sir()` e simili, vedere
> [database/README.md](../database/README.md)). Eseguire le importazioni solo
> su richiesta esplicita; l'inizializzazione non carica dati. Le fixture delle
> migrazioni legacy sono isolate in backend/tests/fixtures/legacy_sql.

# Importer MeteoHub JSON Lines

Python 3.11 o successivo; l'unica dipendenza è Psycopg 3. Dalla radice del
repository:

```bash
python3 -m venv .venv
.venv/bin/pip install -r scripts/requirements.txt
# The database must match database/init/*.sql; see database/README.md.
.venv/bin/python scripts/import_meteohub.py --validate-only /path/to/export.json
.venv/bin/python scripts/import_meteohub.py /path/to/export.json
# Multiple files or shell-expanded paths are accepted:
.venv/bin/python scripts/import_meteohub.py /path/to/exports/*.json
```

Un volume dati Compose nuovo esegue automaticamente i file database/init/*.sql,
caricando solo i fornitori, le reti, le variabili e i contesti fissi. Durante
la modellazione non si mantiene uno storico delle migrazioni. Non rieseguire
l'inizializzazione su un database esistente e non cancellarne il volume.

I valori di connessione predefiniti corrispondono al servizio Compose di
sviluppo. Si possono sovrascrivere con `PGHOST`, `PGPORT`, `PGDATABASE`,
`PGUSER`, `PGPASSWORD`; sono supportati anche `UHAI_DB_PORT` e
`UHAI_DB_PASSWORD`. Le password non si passano come argomenti da riga di comando.

## Input supportato e significato scientifico

L'esportazione MeteoHub fornita è in formato **JSON Lines**, un oggetto della
versione `0.1` per riga, nonostante il suffisso `.json`. L'importer legge le
righe in streaming e usa COPY di PostgreSQL verso tabelle di staging temporanee.
Non accetta array JSON arbitrari.

- `network`, `ident`, B01019 e B07030 corrispondono a rete, identificativo
  esterno, nome ed elevazione in metri. La sorgente è `meteohub`.
- Longitudine e latitudine intere sono divise per 100000 e memorizzate come
  punti WGS84 EPSG:4326 (prima la longitudine). B05001/B06001 vengono
  controllati quando presenti.
- `date` con fuso orario viene normalizzata in UTC. I timestamp senza fuso
  orario sono rifiutati.
- Sono osservazioni solo le variabili nei contesti di misura; i metadati di
  stazione e di calendario non sono misure.
- I valori sono copiati senza conversione di unità, temperatura compresa. I
  codici delle variabili sono risolti con il
  [sottoinsieme verificato della WMO Table B](catalogs/README.md).
  `staging.sir_variable.fk_sir_unit` fa riferimento a una tabella condivisa
  `staging.sir_unit`; i nomi WMO completano i nomi di variabile mancanti. FXY è
  generato dal codice MeteoHub. Descrittori sconosciuti o unità esistenti in
  conflitto interrompono il file. I valori restano nelle unità WMO: 305.35 K
  resta 305.35 e i Pa non sono convertiti in hPa.
- Entrambe le coppie di livelli e tutti e tre gli elementi di `timerange` sono
  conservati invariati. I valori di livello non sono convertiti in metri.
  L'indice di unicità delle osservazioni include questo contesto, quindi valori
  istantanei e cumulati restano distinti.
- Le misure nulle sono contate e scartate, mai sostituite con zero.
  L'affidabilità resta sconosciuta (NULL): il campione non contiene flag di
  qualità. Attributi non vuoti generano un errore esplicito finché il loro
  significato non è stato mappato.

Le stazioni sono riconosciute per sorgente, rete e identificativo esterno,
oppure per sorgente, rete e coordinate quando `ident` è nullo. Nomi, elevazioni
o posizioni in conflitto generano un errore invece di unire silenziosamente le
stazioni. Nessun identificativo esterno viene inventato.

## Transazioni, provenienza e importazioni ripetute

Una transazione per file: un record non valido o un valore memorizzato in
conflitto annulla l'intero file. I file importati in precedenza con successo
restano confermati. Le osservazioni ripetute identiche vengono saltate, anche
con livelli NULL; valori diversi per la stessa identità generano un errore
invece di sovrascrivere i dati originali. Le importazioni serializzano le
scritture sulle tabelle per evitare stazioni duplicate in concorrenza.
Pianificare le importazioni lontano da altre scritture. I salti nelle sequenze
PostgreSQL dopo rollback o conflitti sono normali.

I file grezzi sono in sola lettura e vanno conservati. Ogni file confermato
stampa una ricevuta JSON con percorso assoluto, SHA-256, ora di importazione
UTC, conteggi, SHA-256 esatto del catalogo e data in cui è stato recuperato.
Salvare lo stdout accanto alla sorgente invariata, per esempio
`... >> data/meteohub-import-receipts.jsonl`; avanzamento ed errori vanno su
stderr. Il file grezzo conserva tutti i metadati della sorgente, compresi i
campi non rappresentati nel modello relazionale. L'ora di acquisizione della
sorgente e la licenza non sono presenti nel campione: conservare separatamente
la richiesta di estrazione originale e la licenza del fornitore. L'ora di
importazione non è l'ora di acquisizione.

`--validate-only` controlla il parsing e la copertura del catalogo senza
connettersi al database; i controlli di identità e conflitto sul database
avvengono solo durante l'importazione vera e propria. In caso di errore il
processo restituisce un codice diverso da zero. Se si interrompe dopo il commit
ma prima di scrivere la ricevuta, basta rieseguire il file, senza rischi.

## Metadati completi per le osservazioni esistenti

Dopo aver importato esplicitamente dati nello schema di staging attuale, i
metadati del catalogo per le variabili esistenti si sincronizzano con:

```bash
.venv/bin/python scripts/import_meteohub.py --sync-catalog
```

Il comando risolve solo le variabili già presenti; non precarica il catalogo e
non tocca le osservazioni. È ripetibile. Le unità esistenti compatibili sono
riusate, unità e nomi mancanti sono completati e i nomi di variabile non nulli
già presenti sono mantenuti. Associazioni di unità in conflitto o codici legacy
non supportati falliscono in modo atomico; vanno esaminati esplicitamente invece
di rietichettare misure storiche. Un alias legacy di unità (per esempio una
grafia diversa) non viene considerato equivalente in modo implicito.

`--catalog /path/to/catalog.json` seleziona un'altra corrispondenza locale
verificata per validazione, importazione o sincronizzazione. Vedere la
[documentazione del catalogo](catalogs/README.md) per gli URL delle fonti, le
regole di estensione e la futura acquisizione automatica del catalogo.

## Verifica

```bash
.venv/bin/python -m unittest discover -s scripts/tests -v
UHAI_TEST_DB=1 .venv/bin/python -m unittest discover -s scripts/tests -v
```

I test sul database usano record sintetici in una transazione annullata e un
database usa e getta con nome univoco, creato e rimosso dal test. Richiedono il
database locale di sviluppo e il permesso CREATE DATABASE, di cui dispone il
ruolo di sviluppo. I test coprono migrazione senza perdite, riempimento dei
metadati mancanti, idempotenza, codici non supportati, unità in conflitto e
valori K/Pa invariati.

## Audit di confrontabilità delle temperature

`analyze_temperatures.py` legge B12101 in un'unica istantanea in sola lettura
e repeatable read. Produce un rapporto HTML in italiano per la discussione,
più esportazioni JSON e CSV in `data/reports/temperature-audit/` (esclusa da
Git). Non interpola, non modifica il database e non classifica le osservazioni
come validate.

Dalla radice del repository, con il virtualenv e le variabili PostgreSQL
esistenti:

```bash
.venv/bin/python scripts/analyze_temperatures.py
# Explicit UTC window and optional raw-export reconciliation:
.venv/bin/python scripts/analyze_temperatures.py \
  --start 2026-08-01T00:00:00Z --end 2026-08-08T00:00:00Z \
  --source-jsonl /absolute/path/to/meteohub.json
.venv/bin/python -m unittest discover -s scripts/tests -p 'test_temperature_audit.py' -v
```

Le impostazioni di connessione seguono le variabili PG* dell'importer e i
valori locali predefiniti; nessuna credenziale viene scritta nel rapporto. Gli
estremi temporali predefiniti coprono giorni UTC interi, dalla prima all'ultima
osservazione di temperatura. La fine è esclusa. Finestre più lunghe di 366
giorni vanno suddivise esplicitamente.

I risultati separano ogni contesto di misura completo. La cadenza è dedotta
dalla moda delle differenze tra timestamp consecutivi, non da un calendario di
acquisizione dichiarato. La copertura usa quella cadenza modale e la sua fase
sull'intera finestra richiesta, compresi gli intervalli mancanti iniziali e
finali. È una diagnostica, non la completezza ufficiale della rete. Le mode a
pari merito sono segnalate; si usa in modo deterministico la minore. Gli array
dei timestamp restano in memoria per la finestra di temperatura selezionata; le
osservazioni sono lette con un cursore lato server. L'importer non è modificato.

I confronti esatti orari e triorari usano i confini delle ore UTC. Le
tolleranze di 15 e 60 minuti sono scenari diagnostici separati e rivolti
all'indietro, non valori scientificamente simultanei. La riconciliazione
opzionale con il file JSONL legge in streaming il file originale e confronta i
conteggi non nulli per ogni timestamp; non afferma un'identità a livello di
stazione o di valore. Vengono registrate le impronte delle osservazioni, dello
script e dei metadati delle stazioni, insieme a Git HEAD e all'hash del file
sorgente quando fornito.

L'interpretazione del livello 103 e del timerange 254 segue la documentazione
DB-All.e collegata. L'unità K segue il catalogo WMO verificato del progetto.
L'elaborazione del sensore da parte del fornitore, i metadati di qualità, la
classificazione urbano/rurale e il riferimento rurale per la temperatura
dell'aria richiedono ancora approfondimenti. I dataset generati non vanno
committati.

## Ricevute di importazione

`data/meteohub-import-receipts.jsonl` registra le esecuzioni, non una coda di
file sorgente. Lo stesso file o hash può comparire più volte: leggere
`observations_inserted` e `duplicates_skipped` per distinguere un'importazione
iniziale da una riesecuzione idempotente. Le voci più vecchie si riferiscono al
database precedente al reset. La voce del 2026-10-07 registra esplicitamente la
destinazione `staging` e le tabelle `sir_*`. Non deduplicare questo storico
delle esecuzioni solo perché i nomi dei file coincidono.

Nell'estratto SIR importato il 2026-10-07 tutti i 735.411 record hanno
ident=NULL. Le 405 stazioni hanno quindi external_id=NULL; l'importer le
identifica tramite rete e coordinate e controlla i conflitti sugli altri
metadati. Non inventare un identificativo esterno e non confondere questo
criterio di ripiego con un codice di stazione verificato del fornitore. Le
temperature in staging restano nelle unità originali, in kelvin.

## Transizione al modello lungo (una tantum, 2026-10-10)

`transition_meteo_long.py` (rimosso il 2026-10-11; vedere la cronologia Git) ha
convertito il database di sviluppo esistente dalla tabella larga
`uhai.meteo_observation` (colonne `temperature`/`humidity`) al modello lungo,
rieseguendo le importazioni da staging in un'unica transazione protetta. Lo
script annullava tutto a meno che fosse indicato `--commit` (con
`--backup-file`) e tutti i controlli fossero superati, e rifiutava un database
che non avesse la precedente forma larga. La procedura effettivamente usata, i
controlli e i risultati sono in
[database/README.md](../database/README.md#transizione-del-database-esistente-2026-10-10);
i rapporti sono in `data/reports/meteo-long-transition/`, esclusa da Git.

I test della transizione sono stati rimossi insieme allo script. Test delle
importazioni SQL di SIR, ITIS, AirQino e SkyTel (database usa e getta, dati
sintetici):

```bash
UHAI_TEST_DB=1 .venv/bin/python -m unittest discover -s scripts/tests -v
```

## Importazione diretta Sentinel-2 — 28 ottobre 2026

`scripts/import_sentinel2.py` legge i CSV/gzip consegnati e i JSON associati
direttamente nelle tabelle normalizzate di `uhai`. Non usa tabelle di staging,
né persistenti né temporanee. Python tiene in memoria un batch limitato, una
mappa degli ID dei pixel e una bitmap compatta dei duplicati (un bit per cella
del ritaglio; meno di 1 MB per queste finestre a 10 m). Durante lo sviluppo di
questa CLI non è stata importata alcuna consegna reale.

```bash
.venv/bin/python scripts/import_sentinel2.py --input /path/to/delivery --provider SIGEO --check-only
.venv/bin/python scripts/import_sentinel2.py --input /path/to/delivery --provider SIGEO
```

Il primo comando esegue una validazione completa offline senza accedere a
PostgreSQL; il secondo scrive nel database configurato. `--input` accetta una
cartella o un singolo CSV/CSV.gz. Nelle cartelle vengono individuati i file
`samples_*.json` (e i cataloghi di periodo, vedere «Consegne con cataloghi di
periodo»); ogni JSON seleziona il file dichiarato, preferendo il gzip
effettivamente consegnato a un file non compresso con lo stesso nome. Se viene
selezionato un CSV non compresso ma i metadati riportano l'hash del gzip, il
gzip corrispondente deve esistere e viene letto al suo posto. La mancanza dei
byte consegnati è un errore, non un modo per saltare la verifica dell'hash.
`--metadata` sostituisce il percorso del file di metadati per un singolo input.
`--resolution 10 20` seleziona le risoluzioni; `--batch-size` vale 100000 per
impostazione predefinita. `--report` scrive un nuovo rapporto JSON e non
sovrascrive mai un file esistente. `--env-file` vale per impostazione
predefinita il file `.env` del repository; le variabili d'ambiente già presenti
hanno la precedenza. La connessione usa PGHOST/PGPORT/PGDATABASE/PGUSER/
PGPASSWORD con i valori predefiniti di sviluppo UHAI (compresi i ripieghi
UHAI_DB_PORT/UHAI_DB_PASSWORD). Per le importazioni nel database serve solo
psycopg da `scripts/requirements.txt`; il controllo offline usa la libreria
standard di Python.

`--source-collection` è lo spazio dei nomi stabile del prodotto, per
impostazione predefinita `PROVIDER/SENTINEL2_L2A`. Gli ID degli elementi
consegnati sono conservati come ID di prodotto; non sono presentati come
identificativi SAFE completi verificati in modo indipendente. La CLI supporta
attualmente solo il contratto L2A esaminato, a 10/20 m, in EPSG:32632; l'ordine
dei pixel può essere qualsiasi. Il rilevamento dei duplicati è limitato a
ritagli di al massimo 200 milioni di celle (bitmap da 25 MB). Le convenzioni
non supportate generano un errore esplicito. Longitudine e latitudine sono
controllate entro limiti geografici finiti ma non sono riproiettate per il
confronto: i centri autorevoli dei pixel derivano dalla griglia.

Larghezza e altezza della griglia sorgente ora possono essere nulle. La
trasformazione del ritaglio, la sua forma e gli offset sorgente presenti nei
file di metadati esistenti sono sufficienti: l'origine sorgente si ricava
togliendo l'offset. L'impronta SHA-256 usa il JSON UTF-8 compatto con chiavi
ordinate di srid, resolution_x/y, origin_x/y e rotation_x/y (origini
serializzate come float; risoluzione e rotazioni come interi). Le dimensioni
sono escluse dall'identità. Non dedurre mai le dimensioni sorgente dal
ritaglio. Le dimensioni note non possono cambiare; quelle ignote possono essere
completate in seguito solo se contengono ogni pixel memorizzato. L'importer
valida ogni pixel rispetto al ritaglio dichiarato; il database controlla in più
i limiti della griglia completa solo quando sono noti.

Ogni file viene eseguito in una transazione. Creazione di acquisizione, griglia
e pixel, COPY e completamento vengono annullati insieme in caso di dati
malformati, pixel duplicati, hash o conteggi non corrispondenti o errori del
database. Calcolo dell'hash e parsing condividono un unico flusso sui byte
consegnati; non serve una lettura preliminare. I file confermati in precedenza
restano validi se un file successivo fallisce. Una nuova esecuzione salta le
consegne complete identiche solo dopo aver verificato il contenuto locale e la
corrispondenza dei metadati; consegne esistenti incomplete o metadati in
conflitto generano un errore esplicito. Le importazioni si serializzano con un
advisory lock di transazione per evitare la creazione concorrente di pixel
condivisi. Non esiste una ripresa parziale di un file: rieseguire il file
fallito. Nessun record di estrazione fallita sopravvive al rollback; i dettagli
dell'errore stanno nell'output della CLI o nel rapporto.

DN delle bande, valori calibrati, valori nulli, validità e flag di qualità sono
conservati; calibrazione, formule e contatori dichiarati vengono controllati.
Non vengono eseguiti filtraggio delle nubi, ricalibrazione, ricampionamento
nearest o medio né allineamento meteorologico. L'importer non accetta mai
scientificamente una consegna: i dati a 10 m restano `pending`, quelli a 20 m
sono prudenzialmente `flagged` finché il campionamento nearest da 10 a 20 m
dichiarato non viene verificato in modo indipendente. Il successo del controllo
offline non lo verifica.

Test: `.venv/bin/python -m unittest discover -s scripts/tests -p test_import_sentinel2.py -v`.
Impostare `UHAI_TEST_DB=1` per i test di integrazione PostgreSQL con rollback,
che usano la connessione configurata. Consumano valori delle sequenze ma non
lasciano fixture.

## Importazioni dirette Landsat e Sentinel-3 — 31 ottobre 2026

Due CLI usano `scripts/thermal_import.py` per una lettura in streaming limitata,
senza staging:

```bash
.venv/bin/python scripts/import_landsat.py --input /path/to/delivery --provider SIGEO --check-only
.venv/bin/python scripts/import_sentinel3.py --input /path/to/delivery --provider SIGEO --check-only
```

Togliere `--check-only` per importare; con quell'opzione non si connettono mai
a PostgreSQL. L'input è un CSV o una cartella di CSV, ciascuno abbinato a
`<stem>_metadati.json`. L'opzione `--metadata` si applica a un singolo input;
`--checksum-file` sostituisce `impronte_sha256.txt` accanto al CSV. Le impronte
del fornitore mancanti vengono segnalate, non inventate: lo SHA-256 locale è
una base di integrità, non una prova della consegna. Il controllo preliminare
di integrità legge i byte una volta; parsing del CSV e COPY li leggono una
seconda volta e ricalcolano l'hash per rilevare modifiche. Non c'è una seconda
fase di decodifica, elaborazione o promozione. `--batch-size` vale 50000 per
impostazione predefinita. `--env-file`, le variabili PG* e i valori predefiniti
UHAI sono gli stessi della CLI Sentinel-2. `--report` scrive un nuovo file JSON
senza mai sovrascriverne uno esistente. Servono solo la libreria standard di
Python e la dipendenza psycopg già presente.

I cataloghi condivisi di acquisizioni, prodotti, griglie e pixel vengono riusati.
Il registro delle estrazioni ora permette a un file di descrivere più
acquisizioni: l'identità è `(provider, file_sha256, acquisition, grid)` con
NULLS NOT DISTINCT. Il JSON originale completo è conservato su ogni estrazione.
Una griglia NULL indica una strisciata geolocalizzata; le osservazioni
Sentinel-2 e Landsat richiedono comunque chiavi esterne di griglia non nulle e
corrispondenti. Il catalogo fisso delle piattaforme include anche LANDSAT_8/9 e
S3A/B.

`uhai.landsat_observation` memorizza ST_B10/ST_QA grezzi, la LST in Celsius
(float8) e l'incertezza in kelvin, QA_PIXEL grezzo e i campi QA decodificati
generati. I centri usano il catalogo esistente dei pixel della griglia sorgente.
Il campionamento a 30 m della consegna e la risoluzione termica di 100 m sono
distinti e conservati nei metadati. ST_B10 pari a zero o -9999 è un valore
mancante; ST_QA -9999 è mancante, ma un'incertezza pari a zero è valida.
Conversione kelvin/Celsius, coordinate affini dichiarate e ogni campo QA sono
verificati rispetto al JSON consegnato; i valori non vengono calibrati due volte.

`uhai.sentinel3_observation` memorizza riga e colonna locali dell'acquisizione,
il centro nativo WGS84 (EPSG:4326), row_reference_at, LST e incertezza grezze,
la LST in Celsius (float8), l'incertezza in kelvin, confidence_in e i flag
booleani generati. Non vengono introdotti una griglia regolare artificiale,
un'impronta fissa o un vincolo di unicità delle coordinate. Coordinate ripetute,
riempimenti cosmetici, flag di duplicato, pixel non riempiti, nubi e
osservazioni notturne sono conservati. Il DN -32768 corrisponde a valori
calibrati NULL. La confidenza 32 è sia il codice di mancanza dichiarato sia il
bit di pixel non riempito; i codici grezzi, compreso 40 (terra + non riempito),
sono conservati e non sostituiti con zero. Gli orari di riga si riferiscono al
riferimento sub-satellitare del produttore, non all'istante esatto di
acquisizione del pixel; possono cadere oltre l'inizio o la fine del granulo e
non vengono troncati.

Ogni file, con tutti i suoi granuli, è atomico. Conteggi e bit di qualità
decodificati devono concordare con i metadati. Una combinazione
acquisizione/riga/colonna duplicata è un errore; centri di strisciata
coincidenti no. Bitmap compatte per acquisizione rilevano i duplicati; il
limite di forma supportato è 200 milioni di celle ciascuna. Le consegne
complete precedenti vengono saltate solo dopo la validazione di contenuto e
metadati; conflitti ed errori tardivi annullano ogni scrittura del file. Un
advisory lock globale per le importazioni termiche serializza le due CLI; i
file già confermati restano tali se un input successivo fallisce. Non è
prevista la ripresa parziale di un file.

`landsat_observation_completed` / `sentinel3_observation_completed` espongono
solo le estrazioni completate. Le viste `_accepted` corrispondenti richiedono
anche l'accettazione scientifica manuale. Gli importer lasciano la validazione
in attesa; non filtrano nubi o copie e non costruiscono target o modelli. La
compatibilità dei prodotti è controllata da trigger del database e da chiavi
esterne con griglia corrispondente. Durante lo sviluppo non è stata importata
alcuna consegna reale Landsat o SLSTR; i test sintetici con rollback non
lasciano fixture (le sequenze possono avanzare).

Test: `.venv/bin/python -m unittest discover -s scripts/tests -p test_thermal_import.py -v`;
impostare `UHAI_TEST_DB=1` per la copertura sul database con rollback. Dopo
modifiche allo schema condiviso eseguire anche la suite esistente
`test_import_sentinel2.py`.

## Consegne con cataloghi di periodo — 7 novembre 2026

La consegna ottobre 2025 – ottobre 2026 descrive ogni prodotto con un unico JSON
di catalogo di periodo. La precedente organizzazione con un file di metadati per
ogni file è ancora accettata; le colonne dei CSV sono le stesse in entrambi i
casi.

```bash
D="/path/to/BigData/Satellite"   # the delivery folder
.venv/bin/python scripts/import_sentinel2.py --input "$D" --provider SIGEO --check-only
.venv/bin/python scripts/import_landsat.py --input "$D" --provider SIGEO --check-only
.venv/bin/python scripts/import_sentinel3.py --input "$D" --provider SIGEO --check-only
```

Sentinel-2 (`import_sentinel2.py` 1.1.0):

- Nelle cartelle vengono individuati anche i cataloghi `*_metadati.json`: un
  JSON che descrive tutti i file del periodo. I cataloghi di altri prodotti
  nella stessa struttura (Landsat, SLSTR) vengono saltati. I file dichiarati
  sono cercati per nome in qualunque punto sotto la cartella del catalogo (la
  cartella dichiarata può essere stata rinominata, per esempio `sentinel 2/`);
  nomi di file duplicati sono un errore. Un singolo file richiede
  `--metadata <catalog>`.
- I file dichiarati nel catalogo ma assenti in locale sono elencati con stato
  `missing`, e l'esecuzione fallisce a meno che non si indichi `--allow-missing`.
- I cataloghi non dichiarano per ogni file SHA-256, dimensione in byte, hash
  della richiesta o `observation_id`. L'importer calcola l'hash del gzip in una
  lettura preliminare (una base di integrità locale, annotata in
  `validation_notes`), lo ricalcola durante lo streaming, memorizza
  `request_sha256` come NULL e prende `observation_id` dal CSV (costante
  all'interno di un file). Il valore viene inserito nell'acquisizione se
  assente, e verificato se già presente.
- Sono obbligatori le mappe per risoluzione `native_resolution_m`/`resampling`,
  `resampling_source = native` e `nearest_tie = right-below`. La calibrazione è
  per acquisizione; SCL non deve essere scalata. Le acquisizioni elencate come
  sostituite generano un errore.
- Gli ID degli elementi Element84 (`S2C_32TQP_20260407_0_L2A`) sono accettati:
  codice della tile dal nome, orbita relativa NULL. Il loro offset di
  calibrazione è 0 (il DN è già armonizzato), mentre gli elementi di Planetary
  Computer dichiarano -0.1. Le riflettanze calibrate sono confrontabili tra
  fornitori; i valori grezzi `*_dn` no.
- Il JSON completo del catalogo è memorizzato su ogni estrazione, come per i
  file termici. I dati a 20 m restano `flagged`: il campionamento nearest
  right-below dichiarato non è stato verificato in modo indipendente.

Landsat e SLSTR (`thermal_import.py` 1.1.0):

- Gli input `.csv.gz` vengono letti direttamente (l'hash copre i byte del
  gzip). Il file di metadati è `<stem>_metadati.json` sia per `x.csv` sia per
  `x.csv.gz`. In una cartella il gzip prevale su un file non compresso con lo
  stesso nome, e una consegna il cui file di metadati dichiara l'altro prodotto
  viene saltata.
- Le scene Landsat del path 191 arrivano in EPSG:32633. Le griglie mantengono
  il CRS nativo (`satellite_grid.srid` 32632 o 32633) e il trigger dei pixel
  trasforma i centri in EPSG:32632. Gli altri CRS generano un errore. Le origini
  delle scene differiscono tra acquisizioni, quindi la maggior parte delle scene
  ha una propria griglia e un proprio catalogo di pixel.
- Le codifiche SLSTR possono dipendere da `processing_baseline` (004/005). La
  baseline 004 non dichiara un valore nodata per la confidenza; i codici grezzi
  sono conservati in entrambi i casi. `swath_shape` è definita per granulo
  (1200–1203 righe). Le piattaforme sono confrontate senza distinzione tra
  maiuscole e minuscole (`Sentinel-3A`/`sentinel-3a`). Il rilevamento dei
  duplicati SLSTR usa un insieme sparso per granulo invece delle bitmap (oltre
  1.300 granuli per file).
- Le acquisizioni elencate in `sources[].superseded_processing` generano un
  errore.

Controlli offline eseguiti sulla consegna il 7 novembre 2026 (senza importare
nulla): SLSTR, l'intero file (453.343 righe, 1.305 granuli, tutti i contatori
corrispondenti); Sentinel-2, individuazione di tutte le 448 voci del catalogo
(437 presenti, 11 file dichiarati mancanti in locale) più la lettura completa
di cinque file rappresentativi (Planetary 10/20 m, Element84 10/20 m,
`20251210_S2B_parte2_20m`); Landsat, l'intero file (41.046.240 righe, 96 scene
in EPSG:32632 e 32633, tutti i contatori corrispondenti).

Stato attuale: la consegna ottobre 2025 – ottobre 2026 del fornitore `SIGEO` è
stata importata il 7 e 8 novembre 2026 con gli importer 1.1.0, con tutte le
estrazioni in stato `completed`: Landsat 96 scene (41.046.240 osservazioni),
SLSTR 1.305 granuli (453.343 osservazioni) e Sentinel-2 224 acquisizioni a 10 m
e 20 m (448 estrazioni, 1.077.305.600 osservazioni). Nessuna estrazione è stata
accettata scientificamente: Landsat, SLSTR e Sentinel-2 a 10 m sono `pending`,
Sentinel-2 a 20 m è `flagged`.

## Import dei riferimenti territoriali QGIS

`import_qgis_reference.py` memorizza i riferimenti originali del progetto QGIS
di Arezzo esaminati come poligoni esatti nel CRS nativo, con gli hash delle
sorgenti e gli stati 0/1/NoData separati. `verify_qgis_reference.py`
ricostruisce la maschera sorgente e controlla ogni pixel. Entrambi usano
l'ambiente GDAL/Python di QGIS esistente; vedere
[database/QGIS_REFERENCE.md](../database/QGIS_REFERENCE.md). Questi comandi non
generano alcun target o modello SUHI.

## Audit della disponibilità termica per la SUHI

`audit_suhi_thermal_coverage.py --output data/reports/NEW_AUDIT` legge il
database senza modificarlo e riporta la copertura Landsat osservata sulle aree
rurali e urbane e il numero di centri SLSTR sul riferimento rurale.
`verify_suhi_thermal_coverage.py RUN` controlla in modo indipendente hash e
riepiloghi degli artefatti con la libreria standard di Python. Non costruisce
target né addestra modelli. Vedere
[l'audit della copertura](../database/SUHI_THERMAL_COVERAGE.md).
