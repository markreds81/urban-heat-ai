# Database di sviluppo

Il servizio di sviluppo utilizza `imresamu/postgis:18-3.6-bookworm`, con supporto
nativo ARM64 su Apple Silicon e AMD64 su Intel. Compose non impone
un’architettura. PostgreSQL 18 memorizza i dati nel volume denominato
`uhai-dev_postgis_data`, montato in `/var/lib/postgresql`.

```bash
docker compose up -d --wait db
docker compose exec db psql -U uhai -d uhai
```

Connessione locale: localhost:5432, database/utente `uhai`, password di sviluppo
`uhai_dev_only` (sovrascrivibile con UHAI_DB_PASSWORD). La porta è esposta soltanto
sull’interfaccia di loopback. `docker compose down` conserva i dati; eliminare il
volume rimuove definitivamente tutti i contenuti, inclusi i layer importati
esternamente come `uhai.comu_geom`.

## Inizializzazione di un database vuoto

Compose monta l’intera cartella `init/`; PostgreSQL esegue i file in ordine di
nome, ciascuno nella propria transazione. Nel loro insieme costituiscono la
definizione canonica del database:

| File | Contenuti |
| --- | --- |
| `init/01-schema.sql` | PostGIS, fuso orario UTC del database, schemi, tabelle, sequenze, vincoli, indici, commenti |
| `init/02-functions.sql` | Funzioni e trigger: funzioni ausiliarie di parsing, trigger di plausibilità, funzioni di importazione |
| `init/03-data.sql` | Dati di riferimento fissi, mediante semplici `INSERT INTO`: fornitori, reti, variabili, contesti |

Le tabelle di stazioni, osservazioni e staging sono inizialmente vuote.
L’inizializzazione non importa file e non invoca funzioni di importazione.

Durante la modellazione dello schema, aggiornare direttamente questi file; non
esiste una cronologia delle migrazioni. Eseguirli soltanto su un database vuoto.
Non aggiornano un volume esistente e non devono essere usati per reimpostare un
database esistente. Per modificare una funzione sul volume esistente, rieseguire
`init/02-functions.sql` (le istruzioni sono `CREATE OR REPLACE`). La transizione
una tantum del volume esistente al modello long è descritta più avanti.
Il codice SQL preesistente in `backend/tests/fixtures/legacy_sql` è soltanto una
fixture per i test di regressione, non una procedura supportata di aggiornamento
del database.

## Modello di staging e dati originali

- `staging.sir_station`: sorgente, rete, ID esterno, etichetta leggibile, quota
  e geometria in EPSG:4326.
- `staging.sir_unit`: codice originale dell’unità, nome, URI WMO.
- `staging.sir_variable`: codice BUFR, FXY WMO e `fk_sir_unit`.
- `staging.sir_observation`: `fk_sir_station`, `fk_sir_variable`, timestamp UTC,
  valore originale, entrambe le coppie di livello, intervallo temporale e
  affidabilità (`reliable` è NULL in tutte le righe attuali: non è stato fornito
  alcun flag di qualità).
- `staging.meteo_itis`, `staging.meteo_airqino2`, `staging.meteo_skytel`: testo
  grezzo esattamente come fornito.
- `staging.meteo_airqino`: l’estrazione AirQino **aggregata**, ormai superata,
  conservata soltanto come dato originale. Nessun importer la legge
  (vedere «Importazione dismessa»).

Lo staging SIR conserva le unità WMO originali, inclusi kelvin e pascal.
L’API non legge mai lo staging; le importazioni ne aggiornano soltanto i marcatori
`loaded`.

## Modello operativo

```text
meteo_source 1─N meteo_network 1─N meteo_station 1─N meteo_observation N─1 meteo_variable
                                                                       N─1 meteo_context
```

- `uhai.meteo_source`: `code` del fornitore in maiuscolo, `display_name`.
- `uhai.meteo_network`: `fk_meteo_source`, `code` (univoco all’interno del
  fornitore), `display_name`. Il fornitore rappresenta quello attuale, non la
  cronologia delle importazioni.
- `uhai.meteo_station`: `fk_meteo_network`, `code` (univoco nella rete),
  `display_name`, `elevation` (metri), `geom` (Point, EPSG:4326).
- `uhai.meteo_variable`: le grandezze fisiche supportate da UHAI — `code`
  (canonico, maiuscolo, univoco), `display_name`, `unit`, `description`, oltre a
  `valid_min`/`valid_max` (limiti inclusivi di plausibilità fisica, non controlli
  di qualità) e `is_circular` (le grandezze angolari non devono mai essere mediate
  o rappresentate cromaticamente con criteri lineari). I nomi dei fornitori e i
  descrittori BUFR rimangono nello staging.
- `uhai.meteo_context`: come è stato ottenuto un valore — `processing`
  (`instant`, `sum`, `mean`, `min`, `max`, `unknown`), `period_seconds`
  (l’intervallo che termina in `observed_at`, per le statistiche), `level_type`
  (`height_above_ground`, `ground_surface`, `unknown`) e `level_height`
  (metri dal suolo). La tupla che definisce il contesto è univoca.
- `uhai.meteo_observation`: `pkid` (int8), `fk_meteo_station`,
  `fk_meteo_variable`, `fk_meteo_context`, `observed_at`, `value`,
  `registered_at`. Una riga rappresenta una misura disponibile: un valore
  mancante non ha una riga (mai NULL, mai zero); gli zeri validi hanno una riga.

La tabella dei contesti serve perché il modello long minimo non distingue una
temperatura istantanea a 2 m da una ad altezza sconosciuta, né un accumulo di
15 minuti da un valore istantaneo. Il contesto rende esplicite queste differenze
con un catalogo piccolo e verificato, senza reintrodurre l’intero modello BUFR
di livelli e intervalli temporali.

### Identità, vincoli e indici

- Identità: `UNIQUE (fk_meteo_station, fk_meteo_variable, observed_at)`.
  Il contesto **non** fa parte dell’identità: due misure della stessa variabile
  con contesti diversi non possono condividere stazione e istante. Inoltre, le
  importazioni mantengono un unico contesto per serie stazione/variabile (un
  nuovo contesto per una serie esistente costituisce un conflitto), affinché la
  serie e il layer cartografico non scelgano arbitrariamente tra contesti.
  Stazioni diverse di uno stesso layer possono avere contesti diversi: l’API
  restituisce quello di ogni osservazione e il frontend li elenca.
- `ck_meteo_observation_value_finite` rifiuta NaN e ±Infinity; il trigger
  `trg_meteo_observation_value` rifiuta valori esterni ai limiti
  `valid_min`/`valid_max` della variabile, individuati tramite FK e mai con PK
  codificate direttamente.
- Indici: l’indice univoco serve le serie stazione/variabile/tempo;
  `idx_meteo_observation_variable_time (fk_meteo_variable, observed_at)` serve
  disponibilità, bucket e finestra temporale del layer (tutti filtrano una
  variabile nel tempo su più stazioni). Il precedente indice sul solo
  `observed_at` è stato rimosso: ogni query filtra prima la variabile.
- Le PK sono `pkid` (int4 per cataloghi/stazioni, int8 per osservazioni), con
  sequenze `<table>_seq` associate tramite ownership; le FK seguono
  `fk_<table>`. Nessuna tabella applicativa si trova in `public`.
- Non usare mai `name` come nome di colonna o campo nelle tabelle, nei modelli o
  nei contratti definiti dal progetto: `display_name` è l’etichetta leggibile;
  ogni altro significato richiede un nome descrittivo specifico. Sono esclusi
  da questa regola i campi grezzi delle sorgenti conservati nello staging e i
  formati esterni.

### Timestamp delle osservazioni

- `observed_at`: l’istante in cui la stazione ha osservato l’evento; per le
  statistiche su intervalli, la **fine** dell’intervallo (convenzione DB-All.e).
- `registered_at`: quando il sistema sorgente ha registrato l’evento, mai
  l’istante di ingestione in UHAI. Ammette NULL e non ha valore predefinito.
  Nessuna sorgente attuale lo fornisce, quindi è NULL ovunque. Entrambi i campi
  sono `timestamptz`, presentati in UTC.

## Catalogo delle variabili

Dati di riferimento fissi caricati da `init/03-data.sql` (variabili e contesti).
Le importazioni cercano le voci soltanto per codice e falliscono se una manca.
Modificare un’unità, un limite o la definizione di un contesto memorizzati è
un’operazione deliberata e verificata sul database stesso, mai una semplice
rietichettatura delle osservazioni esistenti.

| Codice | Denominazione | Unità | Limiti | Circolare |
| --- | --- | --- | --- | --- |
| AIR_TEMP | Temperatura dell’aria | °C | ≥ −273.15 | no |
| REL_HUMIDITY | Umidità relativa | % | 0–100 | no |
| ATM_PRESSURE | Pressione atmosferica al livello della stazione, non ridotta al livello medio del mare (MSL) | hPa | ≥ 0 | no |
| WIND_SPEED | Velocità del vento | m/s | ≥ 0 | no |
| WIND_DIRECTION | Direzione di provenienza del vento, rispetto al nord geografico | ° | 0–360 | sì |
| PRECIPITATION | Precipitazione, equivalente in acqua liquida, nel periodo del contesto | mm | ≥ 0 | no |

| Contesto | Elaborazione | Periodo | Livello |
| --- | --- | --- | --- |
| INSTANT_2M | instant | - | 2 m dal suolo |
| INSTANT_10M | instant | - | 10 m dal suolo |
| INSTANT_SURFACE | instant | - | superficie del suolo/dell’acqua |
| SUM_900S_SURFACE | sum | 900 s con termine in `observed_at` | superficie del suolo/dell’acqua |
| INSTANT_UNKNOWN_LEVEL | instant | - | non documentato |
| UNSPECIFIED | non documentata | - | non documentato (definito, attualmente inutilizzato) |
| INSTANT_4M | instant | - | circa 4 m dal suolo (altezza approssimativa di installazione; AirQino) |

Non aggiunte, in assenza di dati sorgenti dal significato verificato: WIND_GUST,
SOLAR_RADIATION, GLOBAL_RADIATION (una seconda variabile distinta di radiazione
richiederebbe una differenza fisica documentata), DEW_POINT (soltanto derivabile;
un valore derivato non deve essere presentato come osservato), SOIL_TEMP,
SOIL_MOISTURE e LEAF_WETNESS (unità e scale variano secondo il sensore e nessuna
è presente). Aggiungerle quando una sorgente le documenta.

## Matrice di corrispondenza delle sorgenti

Definizioni: WMO BUFR Table B tramite il catalogo verificato in
`importers/catalogs/` (<https://codes.wmo.int/bufr4/b>); livelli DB-All.e
(<https://arpa-simc.github.io/dballe/general_ref/ltypes.html>: livello 1 =
superficie del suolo o dell’acqua, 103 = altezza dal suolo in mm) e intervalli
temporali (<https://arpa-simc.github.io/dballe/general_ref/tranges.html>:
254 = istantaneo, 1 = accumulo su P2 secondi, istante di validità = fine
dell’intervallo); conferme del responsabile del progetto riportate di seguito.

| Campo sorgente | Variabile | Unità originale | Conversione | Significato temporale e verticale | Stato |
| --- | --- | --- | --- | --- | --- |
| SIR B12101, livello 103/2000, [254,0,0] | AIR_TEMP | K | − 273.15 | istantaneo, 2 m (INSTANT_2M) | supportato |
| SIR B13003, livello 103/2000, [254,0,0] | REL_HUMIDITY | % | nessuna | istantaneo, 2 m | supportato |
| SIR B10004, livello 1, [254,0,0] | ATM_PRESSURE | Pa | ÷ 100 | istantaneo, alla stazione (livello superficiale; non MSL) | supportato |
| SIR B11001, livello 103/10000, [254,0,0] | WIND_DIRECTION | degree true | nessuna | istantaneo, 10 m | supportato (vedere nota) |
| SIR B11002, livello 103/10000, [254,0,0] | WIND_SPEED | m/s | nessuna | istantaneo, 10 m | supportato |
| SIR B13011, livello 1, [1,0,900] | PRECIPITATION | kg m-2 | nessuna (1 kg m-2 d’acqua = 1 mm) | somma sui 900 s con termine in `observed_at` | supportato |
| SIR B13012, livello 1, [1,0,900] | - | m | - | spessore della neve fresca «accumulato» su 900 s | **sospeso** |
| Altre variabili/livelli/intervalli temporali SIR | - | - | - | - | non supportati (nessuno presente attualmente) |
| AirQino2 `temperature` | AIR_TEMP | °C (responsabile del progetto) | nessuna | istantaneo (responsabile, 2026-10-09); circa 4 m dal suolo (responsabile, 2026-10-13; INSTANT_4M) | supportato |
| AirQino2 `humidity` | REL_HUMIDITY | % (responsabile del progetto) | nessuna | come sopra (INSTANT_4M) | supportato |
| SkyTel `temperature` | AIR_TEMP | °C (responsabile, 2026-10-11) | nessuna | istantaneo (responsabile); altezza non documentata (INSTANT_UNKNOWN_LEVEL) | supportato |
| SkyTel `humidity` | REL_HUMIDITY | % (responsabile del progetto) | nessuna | INSTANT_UNKNOWN_LEVEL | supportato |
| ITIS `outtemp` | AIR_TEMP | °C (proprietario dei dati, 2026-10-08) | nessuna | istantaneo (`dataora` è l’istante della misura); altezza non documentata (INSTANT_UNKNOWN_LEVEL) | supportato |
| ITIS `outhumidity` | REL_HUMIDITY | % (proprietario dei dati) | nessuna | INSTANT_UNKNOWN_LEVEL | supportato |
| ITIS `maxouttemp`, `minouttemp` | - | °C? | - | estremi su intervallo; durata non documentata | sospeso |
| ITIS `intemp`, `inhumidity` | - | - | - | apparentemente misure interne: non aria esterna | sospeso |
| ITIS `pressure` | - | simile a hPa (974.8–1039.9) | - | riduzione al livello del mare o pressione di stazione non documentata | sospeso |
| ITIS `windspeed`, `maxwindspeed` | - | simile a m/s (multipli di 0.44704 = 1 mph) | - | periodo di mediazione e definizione di raffica non documentati; non si assume che `maxwindspeed` sia una raffica | sospeso |
| ITIS `winddirection`, `maxwinddirection` | - | ° (16 settori) | - | contiene −22.5 (apparente valore sentinella); mediazione non documentata | sospeso |
| ITIS `precipitation` | - | ? | - | 208.08–210.39, quasi costante: sembra un contatore con azzeramento sconosciuto; non vengono ricavate differenze | sospeso |
| ITIS `maxprecipitationrate` | - | ? | - | unità del tasso non documentata | sospeso |
| ITIS `solarrad`, `maxsolarrad` | - | - | - | sempre NULL | nessun dato |
| ITIS `uv`, `maxuv`, `extrarad`, `et` | - | - | - | costanti −0.1, −32768, 0: sensore assente/valori sentinella | nessun dato |
| ITIS `forecast`, `numwindsamples` | - | - | - | codice di previsione e conteggio diagnostico, non osservazioni | non sono osservazioni |
| ITIS `controllo`, `spastamento_oo` | - | - | - | vuoto / significato non documentato | non interpretato |

Note:

- B11001: 0° compare con velocità diversa da zero (197 casi) e direzioni diverse
  da zero con velocità nulla (364): non si deducono convenzioni «0 = calma» o
  «360 = nord»; i valori sono memorizzati come forniti (osservati 0–359).
- B13012 è sospeso perché l’elemento WMO (valore di riferimento −2, scala 2) può
  codificare −0.01/−0.02 m e sono presenti 1,613 zeri e alcuni valori negativi
  (minimo −0.02 m), mentre le sorgenti verificate non documentano questi valori
  speciali né il significato di uno spessore «accumulato» su 900 s in questo
  contesto. Gli 8,202 valori rimangono nello staging.
- I valori non mappati rimangono nello staging; le importazioni li riportano
  come `measurements_unsupported`.

## Funzioni di importazione

Ogni importazione richiede una chiamata esplicita; l’inizializzazione non ne
invoca nessuna. ITIS e AirQino condividono gli stessi passaggi basati su insiemi
su tabelle di lavoro temporanee (`staging.create_meteo_import_tables`,
`staging.promote_meteo_measurements`, `staging.finish_meteo_new_stations`,
`staging.complete_meteo_import_rows`): ogni riga di staging viene trasformata
in una misura candidata per ciascun campo supportato (`CROSS JOIN LATERAL`).
`staging.import_sir` e `staging.import_skytel` applicano le stesse regole in
un’unica istruzione SQL senza tabelle di lavoro (SIR: una misura per riga di
staging, codici di stazione calcolati per ciascuna stazione di staging), perché
la versione con tabelle temporanee non terminava entro due ore su 10.8 milioni
di righe SIR; creano soltanto stazioni che ricevono un’osservazione.
Le regole sono:

- valore assente (NULL, vuoto, stringa letterale `NULL`): nessuna misura;
- testo non interpretabile, NaN, ±Infinity o valore esterno ai limiti della
  variabile: `invalid`;
- righe sorgenti, già caricate o meno, con valori diversi per la stessa
  stazione/variabile/istante: `conflict` per tutte, senza preferirne alcuna;
- valore e contesto memorizzati identici: `duplicate`; valore o contesto
  memorizzati diversi, oppure serie che usa già un altro contesto: `conflict`;
  i valori memorizzati non vengono mai sovrascritti;
- ripetizioni identiche nella sorgente: inserimento una sola volta, le altre
  sono `duplicate`;
- altrimenti `inserted`, in ordine di stazione/variabile/tempo.

Problemi a livello di riga (timestamp non interpretabile o ambiguo, codice di
stazione o coordinate non validi, metadati di stazione in conflitto, nessun valore
supportato disponibile) comportano il rifiuto dell’intera riga. Gli errori
imprevisti del database non vengono intercettati: interrompono la chiamata e la
transazione. Le stazioni create da una chiamata che rimangono senza osservazioni
vengono rimosse (nessuna stazione orfana).

Colonne restituite, identiche per le quattro funzioni: `rows_read`,
`rows_loaded`, `rows_rejected`, `measurements_inserted`,
`measurements_duplicate`, `measurements_invalid`, `measurements_conflict`,
`measurements_unsupported`, `stations_inserted`, `coordinates_updated`,
`coordinate_conflicts` (le ultime due sono diverse da zero soltanto per AirQino
e SkyTel).

### Marcatori `loaded` e riesecuzione con replay

- Chiamata predefinita: legge le righe con `loaded = 0` e incrementa `loaded`
  soltanto per le righe in cui ogni misura supportata disponibile risulta
  `inserted` o `duplicate`. Una riga con misure non valide o in conflitto
  rimane a 0 anche se le altre misure sono state importate: nulla diventa
  irrecuperabile; la riesecuzione è idempotente e le misure già importate
  diventano duplicate.
- `p_replay => true`: rilegge **tutte** le righe indipendentemente da `loaded`,
  non scrive marcatori e non modifica mai lo staging. Serve per ricostruire le
  osservazioni e recuperare variabili diventate supportate in righe già marcate.
- I campi non supportati non impediscono mai la marcatura di una riga; quando
  si aggiunge una mappatura, il replay (o l’azzeramento esplicito dei marcatori)
  li recupera.
- Per individuare righe sorgenti discordanti, ogni chiamata analizza l’intera
  tabella sorgente, non soltanto le righe in attesa: ITIS impiega circa un minuto
  anche per poche righe in attesa.

### Chiamate

```sql
SELECT * FROM staging.import_sir();                       -- MH / SIR
SELECT * FROM staging.import_itis(
    11.8733125, 43.4648125, 'Europe/Rome', '%', true);    -- ITIS / ITIS
SELECT * FROM staging.import_airqino2();                  -- CNR / AQ
SELECT * FROM staging.import_skytel();                    -- SKYTEL / STA
-- Rebuild without touching staging: add p_replay => true, e.g.
SELECT * FROM staging.import_sir(p_replay => true);
```

### SIR (`staging.import_sir`)

Fornitore `MH` / MeteoHub, rete `SIR` / SIR Toscana (da `init/03-data.sql`).
Sono supportate soltanto le stazioni di staging `meteohub` / `sir-toscana` e le
mappature di `staging.sir_measurement_mapping()` (variabile, unità, livello,
secondo livello NULL, intervallo temporale); una variabile mappata con unità
diversa è `invalid`. I codici sintetici delle stazioni sono `SIR-` seguito
dall’MD5 dell’EWKB esadecimale del punto EPSG:4326 con ordine dei byte XDR fisso:
sono identificatori interni, non codici SIR ufficiali (tutti i valori
`external_id` nello staging sono NULL). Coordinate identiche producono lo stesso
codice; stazioni di staging coincidenti con nomi/quote diversi, o una stazione
operativa con metadati diversi, comportano il rifiuto delle righe per risoluzione
manuale. Nomi, quote e geometrie vengono copiati senza modifiche. Non viene
applicato alcun filtro di affidabilità.

### ITIS (`staging.import_itis`)

`staging.import_itis(p_longitude, p_latitude, p_timezone, p_humidity_unit,
p_is_observation_time DEFAULT false, p_replay DEFAULT false)`. Fornitore
`ITIS` / ITIS G. Galileo Arezzo, rete `ITIS` / ITIS Arezzo, singola stazione
`ITIS` con le coordinate fornite dal chiamante e senza inventare una quota;
un conflitto con le coordinate della stazione memorizzata interrompe la chiamata.
`dataora` (`YYYY-MM-DD HH:MM:SS`) è l’ora locale nel fuso IANA fornito; gli orari
inesistenti o ambigui nell’ora di cambio dell’ora legale vengono rifiutati,
senza ipotizzare un offset.

Conferme del responsabile del progetto del 2026-10-08: Plus Code `FV7F+W8 Arezzo`
(`8FMHFV7F+W8`), centro della cella con latitudine 43.4648125 e longitudine
11.8733125 (EPSG:4326; centro di una cella, non posizione del sensore rilevata
sul campo), decodificato secondo la
[specifica Open Location Code](https://github.com/google/open-location-code/blob/main/Documentation/Specification/olc_definition.adoc);
`Europe/Rome`; `outtemp` in Celsius; `outhumidity` in percentuale; `dataora`
è l’istante della misura, quindi `outtemp`/`outhumidity` sono valori istantanei.
L’altezza del sensore non è documentata: contesto INSTANT_UNKNOWN_LEVEL
(fino al 2026-10-10 queste osservazioni usavano UNSPECIFIED; vedere «Correzioni»).

### AirQino istantaneo (`staging.import_airqino2`)

Fornitore `CNR` / CNR, rete `AQ` / AirQino (da `init/03-data.sql`). `smart_id` è
il codice della stazione; le stazioni mancanti vengono create usandolo come
codice ed etichetta leggibile, senza quota. `timestamp_utc` è UTC
(`YYYY-MM-DD HH:MM:SS`, con `T`, frazione, `Z`/`+00:00` facoltativi),
indipendentemente dal fuso orario della sessione. La temperatura è in Celsius
e l’umidità in percentuale (responsabile, 2026-10-09). I sensori sono installati
a circa 4 m dal suolo (responsabile, 2026-10-13): contesto INSTANT_4M
(INSTANT_UNKNOWN_LEVEL fino ad allora; vedere «Altezza dei sensori AirQino»).

Le coordinate, la cui creazione e il cui aggiornamento sono stati autorizzati
dal responsabile, vengono ricavate a ogni chiamata dall’**intera** tabella di
staging, incluse le righe già caricate, mai dalle sole righe di una chiamata.
Importazioni incrementali e replay convergono quindi allo stesso risultato;
`ctid`, ordine fisico e limiti dei batch non hanno alcun ruolo:

- **Lettura ammissibile**: riga non rifiutata con almeno una misura valida e
  nessuna misura in conflitto (righe sorgenti discordanti sul valore o valore
  diverso da quello memorizzato). Una sola misura non valida, per esempio
  temperatura NaN con umidità valida, non esclude la riga; una misura in
  conflitto invece sì. Le righe rifiutate non forniscono mai coordinate.
- **Posizione**: le coordinate del più recente `observed_at` per cui tutte le
  letture ammissibili concordano. Letture più vecchie arrivate in ritardo non
  spostano quindi mai una stazione.
- **Conflitto geografico**: letture ammissibili dell’istante più recente con
  coordinate discordanti. Non viene preferita alcuna coordinata (nessuna regola
  della «latitudine minore»): la stazione assume la posizione non ambigua più
  recente; il conflitto viene conteggiato in `coordinate_conflicts` e segnalato
  con un `WARNING`.
- **Nessuna posizione risolvibile**: una stazione esistente conserva la propria
  geometria; una nuova stazione non viene creata (nessuna posizione inventata)
  e le sue misure valide rimangono in attesa come `conflict` fino alla risoluzione.

`coordinates_updated` conta le stazioni spostate. Poiché la posizione segue le
letture ammissibili, e quindi memorizzate, una nuova riga sorgente che rende
l’ultima lettura un conflitto di valore riporta la stazione alla precedente
posizione ammissibile, esattamente come avverrebbe con un replay. Non viene
registrata una cronologia degli spostamenti; le coordinate grezze rimangono
nello staging.

### SkyTel (`staging.import_skytel`)

Fornitore `SKYTEL` / SkyTel Arezzo, rete `STA` / SkyTel Arezzo (da
`init/03-data.sql`). SkyTel Arezzo è un’organizzazione privata con, al momento,
un’unica sede ad Arezzo; il livello di rete consente di aggiungere altre sedi.
`station` è un ID di stazione meteorologica personale Weather Underground e
diventa il codice della stazione; nessuna quota. `observedat` è UTC
(`YYYY-MM-DDTHH:MM:SSZ`), temperatura in Celsius, umidità in percentuale, tutti
valori istantanei (responsabile, 2026-10-11); altezza dei sensori non documentata:
contesto INSTANT_UNKNOWN_LEVEL.

| Codice | Etichetta leggibile (responsabile del progetto) | Riferimenti |
| --- | --- | --- |
| IARAREZZ2 | SkyTel - Via Fiorentina 218/A, Arezzo | <https://maps.app.goo.gl/rrXcoAN2YjKgM1kU9>, <https://meteo.skytel.it/>, <https://www.wunderground.com/dashboard/pws/IARAREZZ2> |
| ITOSCANA327 | Località Stroppiello | <https://maps.app.goo.gl/FZNrCb778ReGbBtx7>, ik5qkk.altervista.org, <https://www.wunderground.com/dashboard/pws/ITOSCANA327> |

Le etichette vengono impostate quando l’importazione crea una stazione (ogni
altro codice viene usato anche come etichetta) e non sovrascrivono mai
un’etichetta esistente. I collegamenti sono documentati soltanto qui: la tabella
delle stazioni non ha una colonna dedicata.

- **Segnaposto per valori mancanti**: una riga con temperatura **e** umidità
  entrambe esattamente 0 viene rifiutata (decisione del responsabile,
  2026-10-11) e rimane con `loaded = 0`; un singolo zero è una misura valida,
  anche quando l’altro valore è assente o non interpretabile (fino al
  2026-10-13 queste righe venivano rifiutate per errore; l’estrazione caricata
  il 2026-10-13 non ne contiene).
- **Coordinate**: stessa regola sull’intera tabella usata per AirQino. Le
  coordinate sorgenti di ogni stazione differiscono soltanto per precisione,
  per esempio `43.471638` rispetto a `43.47163773`, molto meno di un metro,
  quindi non emergono conflitti; ogni stazione assume le coordinate della
  propria lettura ammissibile più recente.
- Tutto il resto viene importato come fornito: nessun controllo di qualità
  ulteriore rispetto ai limiti fisici del catalogo.

Importazione eseguita il 2026-10-13 sul database di sviluppo, dopo prove annullate
con rollback e conteggi identici. Sostituisce l’estrazione oraria importata il
2026-10-11 (179,767 righe caricate, 176 rifiutate, 359,534 misure), le cui
osservazioni `STA` e righe di staging erano state precedentemente rimosse dal
responsabile; le stazioni e le relative etichette sono state conservate.

| Stazione | Righe | Rifiutate (0/0) | AIR_TEMP | REL_HUMIDITY | Periodo (UTC) |
| --- | ---: | ---: | ---: | ---: | --- |
| IARAREZZ2 | 1,106,396 | 711 | 1,105,685 | 1,105,685 | 2015-08-01 17:49 – 2026-10-12 20:29 |
| ITOSCANA327 | 1,016,327 | 233 | 1,016,088 | 1,016,094 | 2015-08-10 17:33 – 2026-10-12 20:14 |

Totale: 4,243,552 misure, nessun valore non valido, nessun duplicato, nessun
conflitto, nessuna variazione di coordinate; 2,121,779 righe caricate;
17,302,567 osservazioni operative al termine; durata 5 min 25 s. La cadenza è
una lettura ogni 5 minuti (passo mediano 5 min; dal 10° al 90° percentile tra
4 min 58 s e 5 min 2 s).

Anomalie segnalate come fornite, importate senza modifiche né correzioni:

- le 944 righe 0/0 rifiutate;
- 6 righe ITOSCANA327 del 2025-12-02 dalle 13:14 alle 13:38 UTC senza
  temperatura e con umidità 1.0 % (viene memorizzata soltanto REL_HUMIDITY);
- IARAREZZ2, 2016-04-20 alle 13:58 e 14:03 UTC: −29.1 °C, entro i limiti
  fisici ma non plausibile per Arezzo ad aprile;
- 1,797 valori di umidità relativa maggiori di 0 e minori di 5 %
  (1,794 ITOSCANA327, 3 IARAREZZ2).

**Reimportazione.** Importare una nuova estrazione nella stessa tabella è sicuro:
i nuovi istanti vengono inseriti, quelli già memorizzati con lo stesso valore
sono duplicati e un valore diverso a un istante già memorizzato è un `conflict`,
mai una sovrascrittura. Se la nuova estrazione deve **sostituire** quella attuale,
procedere deliberatamente, su richiesta esplicita del responsabile e in un’unica
transazione: eliminare le osservazioni `STA`, sostituire il contenuto di
`staging.meteo_skytel`, quindi eseguire l’importazione (stazioni ed etichette
vengono conservate):

```sql
BEGIN;
DELETE FROM uhai.meteo_observation o
    USING uhai.meteo_station s, uhai.meteo_network n
    WHERE o.fk_meteo_station = s.pkid AND s.fk_meteo_network = n.pkid AND n.code = 'STA';
-- replace staging.meteo_skytel rows here (keep a copy of the old extract)
SELECT * FROM staging.import_skytel();
COMMIT;
```

### Importazione dismessa: AirQino aggregato

`staging.import_airqino` trasferiva l’estrazione aggregata
`staging.meteo_airqino`, i cui timestamp indicavano l’inizio dei bucket,
trattandola come istantanea. Il responsabile ha rimosso le relative osservazioni
il 2026-10-09; la funzione è stata eliminata il 2026-10-10 e non è più presente
nell’inizializzazione. La tabella grezza rimane come dato originale, senza essere letta.

<a id="transition-of-the-existing-database-2026-10-10"></a>

## Transizione del database esistente (2026-10-10)

Il volume di sviluppo conteneva il modello wide, con colonne
`temperature`/`humidity`. `scripts/transition_meteo_long.py` (la cartella `scripts/` è oggi
`importers/`) lo ha convertito una
sola volta, in un’unica transazione (lo script e il relativo test sono stati
rimossi il 2026-10-11 e rimangono nella cronologia Git, commit `09f53fb`);
non è un framework di migrazione e rifiuta qualsiasi database che non presenti
esattamente quella struttura wide. Passaggi effettivamente utilizzati:

1. Backup nella cartella ignorata `data/backups/`:
   ```bash
   docker exec uhai-dev-db-1 pg_dump -U uhai -d uhai -Fc > data/backups/uhai-before-meteo-long-20261010.dump
   docker exec uhai-dev-db-1 pg_dump -U uhai -d uhai -s > data/backups/uhai-schema-before-meteo-long-20261010.sql
   ```
2. Prova su una copia ripristinata (`pg_restore` in `uhai_rehearsal`), prima
   annullata con rollback, poi confermata con commit e verificata tramite API;
   il database di prova è stato successivamente eliminato.
3. Esecuzione reale: `.venv/bin/python scripts/transition_meteo_long.py --commit
   --backup-file data/backups/uhai-before-meteo-long-20261010.dump`.

Nella transazione, lo script verifica il database di destinazione (nome,
struttura wide, assenza di viste/FK dipendenti), blocca le tabelle di staging e
operative, calcola impronte di ogni tabella di staging e delle righe esistenti
di sorgenti/reti/stazioni, acquisisce un’istantanea dei valori wide, elimina le
vecchie funzioni di importazione e `uhai.meteo_observation` (RESTRICT, mai
CASCADE), esegue il blocco «meteo observation model» dell’allora unico
`init/01-schema.sql`, riesegue le tre importazioni con `p_replay => true` e
conferma soltanto se: ogni valore wide è riprodotto esattamente oppure la sua
assenza è spiegata da un esito classificato come conflitto/non valido; staging
e righe preesistenti dei cataloghi sono invariati; nessuna serie presenta più
contesti; nessun valore viola i propri limiti; nessuna stazione rimane senza
osservazioni. Senza `--commit` esegue sempre il rollback. Report nella cartella
ignorata `data/reports/meteo-long-transition/`.

Risultato, confermato il 2026-10-10T14:16Z:

| Rete | Variabile | Contesto | Osservazioni | Stazioni | Periodo (UTC) |
| --- | --- | --- | ---: | ---: | --- |
| CNR/AQ | AIR_TEMP | INSTANT_UNKNOWN_LEVEL (INSTANT_4M dal 2026-10-13) | 499,010 | 11 | 2026-06-01 – 2026-08-31 |
| CNR/AQ | REL_HUMIDITY | INSTANT_UNKNOWN_LEVEL (come sopra) | 499,010 | 11 | 2026-06-01 – 2026-08-31 |
| ITIS/ITIS | AIR_TEMP | UNSPECIFIED (INSTANT_UNKNOWN_LEVEL dalla correzione descritta sotto) | 640,221 | 1 | 2013-12-31 – 2026-10-06 |
| ITIS/ITIS | REL_HUMIDITY | UNSPECIFIED (come sopra) | 640,245 | 1 | 2013-12-31 – 2026-10-06 |
| MH/SIR | AIR_TEMP | INSTANT_2M | 163,976 | 264 | 2026-08-01 – 2026-08-07 |
| MH/SIR | REL_HUMIDITY | INSTANT_2M | 116,799 | 208 | 2026-08-01 – 2026-08-07 |
| MH/SIR | ATM_PRESSURE | INSTANT_SURFACE | 17,341 | 30 | 2026-08-01 – 2026-08-07 |
| MH/SIR | WIND_DIRECTION | INSTANT_10M | 81,310 | 146 | 2026-08-01 – 2026-08-07 |
| MH/SIR | WIND_SPEED | INSTANT_10M | 81,310 | 146 | 2026-08-01 – 2026-08-07 |
| MH/SIR | PRECIPITATION | SUM_900S_SURFACE | 266,473 | 397 | 2026-08-01 – 2026-08-07 |

Totale: 3,005,695 misure. Dei 2,559,265 valori di temperatura/umidità wide
(1,303,209 + 1,256,056), 2,559,261 sono riprodotti in modo identico. Gli altri
4 appartengono a SMART270 il 2026-07-01 alle 13:35 e 19:21 UTC, quando due
righe sorgenti sono discordanti (36.0/36.2 °C e 36.0/35.7 %; 28.2/28.3 °C
e 50.1/49.8 %): l’importazione wide aveva conservato la prima riga elaborata;
l’importazione long non ne memorizza nessuna (8 misure in conflitto, righe
lasciate invariate). Sono state aggiunte 141 stazioni SIR, con sole misure di
pressione, vento o precipitazione. Tabelle di staging, marcatori loaded,
sorgenti/reti/stazioni esistenti e `uhai.comu_geom` sono invariati. ITIS:
7,807 righe rifiutate (7,741 senza temperatura o umidità; le altre con orari
inesistenti/ambigui al cambio dell’ora legale), 9,705,258 valori non vuoti nelle
colonne sospese. SIR: 8,202 valori B13012 sospesi.

Ripristino: il dump in formato custom ripristina l’intero database precedente
alla transizione, per esempio `pg_restore -d <new database>` per ispezionarlo;
il file del solo schema conserva le vecchie definizioni delle funzioni.

Le differenze DDL residue tra il volume attivo e una nuova inizializzazione
riguardano soltanto nomi storici: i nomi dei vincoli NOT NULL
`meteo_station_external_id_not_null` e `airqino_loaded_not_null`, e l’ordine
delle colonne di `meteo_station`, dovuto a precedenti rinominazioni.

## Correzioni applicate al database esistente (2026-10-10)

Applicate in un’unica transazione dopo un backup
(`data/backups/uhai-before-display-name-itis-context-20261010.dump`), con impronte
prima e dopo; nessuna osservazione è stata eliminata o reimportata e non sono
state eseguite importazioni o replay sui dati reali:

1. `uhai.meteo_variable.name` rinominato in `display_name` (`ALTER TABLE ...
   RENAME COLUMN`, oltre al nome del relativo vincolo NOT NULL): contenuti,
   PK e relazioni invariati.
2. Funzioni di importazione reinstallate da questa inizializzazione
   (`meteo_variable_definitions`, `import_sir`, `import_itis`, `import_airqino2`
   eliminate prima perché le colonne restituite erano cambiate);
   `ensure_meteo_catalog()` ha confermato il catalogo memorizzato.
3. Contesto ITIS: 1,280,466 osservazioni (640,221 AIR_TEMP + 640,245
   REL_HUMIDITY) della sorgente ITIS / rete ITIS spostate da UNSPECIFIED a
   INSTANT_UNKNOWN_LEVEL, individuati per codice. Valori, timestamp,
   `registered_at`, stazioni, dati di staging e marcatori `loaded` verificati
   identici; totale delle osservazioni invariato (3,005,695); un contesto per serie.

## Altezza dei sensori AirQino (2026-10-13)

Il responsabile ha dichiarato che i sensori AirQino sono installati a circa 4 m
dal suolo. In un’unica transazione sul database di sviluppo: aggiunto il contesto
`INSTANT_4M` (instant, `height_above_ground`, 4 m; anche in `init/03-data.sql`);
spostate le 998,020 osservazioni CNR/AQ (499,010 AIR_TEMP + 499,010
REL_HUMIDITY, 11 stazioni) da INSTANT_UNKNOWN_LEVEL a INSTANT_4M, individuati
per codice; reinstallata `staging.import_airqino2` con il nuovo contesto.
Valori, timestamp, `registered_at` e stazioni verificati identici; totale delle
osservazioni invariato (13,059,015); un contesto per serie. L’altezza è
approssimativa e si applica all’intera rete, non deriva da un rilievo per stazione.

## Suddivisione dei file di inizializzazione applicata al database esistente (2026-10-11)

L’unico file di inizializzazione è stato suddiviso in `01-schema.sql`,
`02-functions.sql` e `03-data.sql`. I cataloghi fissi sono ora semplici istruzioni
`INSERT INTO`, quindi `staging.ensure_meteo_catalog()`,
`staging.meteo_variable_definitions()` e `staging.meteo_context_definitions()`
sono state rimosse e le importazioni non creano più fornitori, reti o voci dei
cataloghi. Sul volume esistente, in un’unica transazione: verificata l’identità
di fornitori, reti, variabili e contesti memorizzati rispetto a `03-data.sql`
(le pkid differiscono soltanto per ordine; i riferimenti vengono risolti per
codice), eliminate le tre funzioni e rieseguito `02-functions.sql`. Nessun dato
è stato modificato (3,005,695 osservazioni).

## Test di regressione

Dalla radice del repository, con il database Docker di sviluppo disponibile:

```bash
UHAI_TEST_DB=1 .venv/bin/python -m unittest discover -s importers/tests -v
```

`test_import_sir_sql.py`, `test_import_itis_sql.py`,
`test_import_airqino2_sql.py` e `test_import_skytel_sql.py` creano ed eliminano
database temporanei dai file `init/*.sql`, utilizzando soltanto dati sintetici.

<a id="satellite-persistence--28-october-2026"></a>

## Persistenza satellitare — 28 ottobre 2026

L’inizializzazione canonica definisce ora sei tabelle satellitari in `uhai`:
`satellite_platform`, `satellite_acquisition`, `satellite_grid`,
`satellite_pixel`, `satellite_extraction` e `sentinel2_observation`.
Viene popolato soltanto il catalogo delle piattaforme S2A/S2B/S2C. Non sono
stati importati file satellitari ed è implementato l’importer Python diretto
(vedere sotto).

Le acquisizioni identificano prodotti sorgenti versionati; le estrazioni
identificano i file forniti mediante fornitore e SHA-256. Conservare CSV/gzip e
JSON originali all’esterno di PostgreSQL; mantenere il JSON completo nei metadati
dell’estrazione. Prodotti o consegne corretti creano nuovi record, senza mai
sovrascrivere implicitamente le osservazioni. La stessa consegna non può essere
registrata due volte per lo stesso fornitore.

Le griglie descrivono i tile sorgenti completi, non le finestre ritagliate delle
estrazioni. Le coordinate usano riga/colonna sorgenti con indice a partire da
zero. Ricostruire l’origine della griglia completa dalla trasformazione del
ritaglio e dagli offset sorgenti e lasciare NULL le dimensioni complete
sconosciute; non confondere la `shape` del ritaglio con le dimensioni dell’intero
tile. Inizialmente sono supportate soltanto griglie proiettate in metri, non
ruotate e con nord verso l’alto. Le impronte delle griglie usano la definizione
spaziale canonica documentata, escludendo le dimensioni sorgenti. I centri dei
pixel vengono costruiti da un trigger e trasformati esplicitamente in
EPSG:32632; la geometria fornita deve concordare entro 1 mm. Le definizioni
delle griglie referenziate sono immutabili. L’identità del pixel è
`(grid, row, col)`.

Le osservazioni utilizzano una riga wide per estrazione/pixel. Chiavi esterne
composte impongono la corrispondenza delle griglie. I DN usano int4, riflettanze
calibrate e indici usano real; i valori non finiti vengono rifiutati. Validità
false richiede riflettanza NULL ma conserva il DN originale. Validità NULL
indica una banda assente, inclusi DN e riflettanza; la validità B03/B04/B08 è
obbligatoria. Un valore mancante non è mai zero. Calibrazione e regole di qualità
rimangono versionate nei metadati dell’estrazione.

Completamento dell’importazione e accettazione scientifica sono indipendenti.
Il futuro importer in streaming deve verificare hash del file, conteggi
realmente scritti, metadati, coerenza di sensore e griglia prima di marcare il
completamento. I vincoli di completamento controllano i contatori dichiarati,
non un COUNT completo delle righe di osservazione. I caricamenti parziali sono
esclusi da `sentinel2_observation_completed`; la vista `..._accepted` richiede
anche l’accettazione della validazione. Queste viste non scelgono tra versioni
corrette, non rimuovono acqua/nubi e non costruiscono un dataset ML. Rimane
necessaria una selezione esplicita delle versioni e della qualità delle variabili
predittive. Il campionamento nearest da 10 a 20 m dichiarato dal fornitore deve
essere verificato prima di accettare le consegne a 20 m.

Non viene memorizzata una FK di stazione sulle osservazioni satellitari.
Associare stazioni e letture meteorologiche mediante regole spaziali e temporali
esplicite, preservando i contesti di misura. LST e temperatura dell’aria sono
grandezze distinte. Questo incremento, relativo al solo schema, non include
tabelle di esperimenti ML, osservazioni Landsat, automazione delle importazioni
o modifiche alle API.

## Importazione diretta Sentinel-2 — 28 ottobre 2026

`importers/import_sentinel2.py` legge CSV/gzip forniti e JSON adiacenti direttamente
nelle tabelle normalizzate `uhai`. Non viene usata alcuna tabella di staging,
né persistente né temporanea. Python mantiene un batch di dimensione limitata,
una mappa degli ID dei pixel e una bitmap compatta per i duplicati (un bit per
cella del ritaglio; meno di 1 MB per queste finestre a 10 m). Nessuna consegna
reale è stata importata durante lo sviluppo di questa CLI.

```bash
.venv/bin/python importers/import_sentinel2.py --input /path/to/delivery --provider SIGEO --check-only
.venv/bin/python importers/import_sentinel2.py --input /path/to/delivery --provider SIGEO
```

Il primo comando esegue una validazione offline completa senza accedere a
PostgreSQL; il secondo scrive nel database configurato. `--input` accetta una
cartella o un singolo CSV/CSV.gz. Le cartelle individuano `samples_*.json` e i
cataloghi di periodo (vedere «Consegne con cataloghi di periodo»); ogni JSON
seleziona il file dichiarato, preferendo il gzip effettivamente fornito al CSV
non compresso corrispondente. Quando viene selezionato un CSV non compresso ma
i metadati riportano l’hash del gzip, il gzip corrispondente deve esistere e
viene letto al suo posto. L’assenza dei byte consegnati è un errore, non consente
di aggirare la verifica dell’hash. `--metadata` sostituisce il percorso dei
metadati associati per un input. `--resolution 10 20` seleziona le risoluzioni;
`--batch-size` ha valore predefinito 100000. `--report` scrive un nuovo report
JSON e non sovrascrive mai un file esistente. `--env-file` usa per impostazione
predefinita `.env` del repository; i valori di ambiente già presenti prevalgono.
La connessione usa PGHOST/PGPORT/PGDATABASE/PGUSER/PGPASSWORD con le impostazioni
di sviluppo UHAI esistenti, incluse UHAI_DB_PORT/UHAI_DB_PASSWORD come valori
alternativi. Per importare nel database serve soltanto psycopg da
`importers/requirements.txt`; la verifica offline usa la libreria standard Python.

`--source-collection` è il namespace stabile del prodotto, con valore predefinito
`PROVIDER/SENTINEL2_L2A`. Gli ID degli elementi forniti sono conservati come ID di
prodotto; non vengono presentati come identificatori SAFE completi verificati
indipendentemente. La CLI supporta attualmente soltanto il contratto L2A
verificato, 10/20 m, EPSG:32632; supporta qualsiasi ordine dei pixel. Il rilevamento
dei duplicati è limitato a ritagli di massimo 200 milioni di celle (bitmap da
25 MB). Le convenzioni non supportate generano un errore esplicito. Longitudine
e latitudine vengono verificate per valori finiti e limiti geografici, ma non
riproiettate per confronto: i centri autorevoli dei pixel provengono dalla griglia.

Larghezza e altezza della griglia sorgente ammettono ora NULL. Trasformazione,
shape e offset sorgenti del ritaglio presenti nei metadati associati esistenti
sono sufficienti: l’origine sorgente si ricava rimuovendo l’offset. L’impronta
SHA-256 usa JSON UTF-8 compatto con chiavi ordinate di srid, resolution_x/y,
origin_x/y e rotation_x/y (origini serializzate come float; risoluzioni e
rotazioni come interi). Le dimensioni sono escluse dall’identità. Non dedurre
mai le dimensioni sorgenti dal ritaglio. Le dimensioni note non possono
cambiare; quelle sconosciute possono essere aggiunte successivamente soltanto
se contengono ogni pixel persistito. L’importer verifica ogni pixel rispetto
al ritaglio dichiarato; il database controlla inoltre i limiti della griglia
completa soltanto quando sono noti.

Ogni file viene elaborato in un’unica transazione. Creazione di acquisizione,
griglia e pixel, COPY e completamento vengono annullati insieme in caso di dati
malformati, pixel duplicati, hash o conteggi discordanti oppure errore del
database. Hashing e parsing condividono un unico flusso sui byte forniti; non è
necessaria una scansione preliminare. I file già confermati rimangono tali se
un file successivo fallisce. Un nuovo tentativo salta le consegne identiche e
complete soltanto dopo aver verificato contenuto locale e corrispondenza dei
metadati; consegne esistenti incomplete o metadati in conflitto producono un
errore esplicito. Le importazioni sono serializzate tramite un advisory lock
di transazione, per evitare creazioni concorrenti dei pixel condivisi. Non è
prevista la ripresa di un file parzialmente caricato: ritentare l’intero file
fallito. Nessun record di estrazione fallita sopravvive al rollback; i dettagli
dell’errore sono nell’output o nel report della CLI.

DN delle bande, valori calibrati, null, validità e flag di qualità sono
preservati; calibrazione/formule e contatori dichiarati vengono verificati.
Non vengono eseguiti filtri sulle nubi, ricalibrazioni, ricampionamenti
nearest/mean o allineamenti meteorologici. L’importer non accetta mai
scientificamente una consegna: 10 m è `pending`, 20 m è prudenzialmente
`flagged` finché il campionamento nearest da 10 a 20 m dichiarato non viene
verificato indipendentemente. Il successo offline non lo verifica.

Test: `python -m unittest discover -s importers/tests -p test_import_sentinel2.py -v`.
Impostare `UHAI_TEST_DB=1` per i test di integrazione PostgreSQL con solo rollback
che usano la connessione configurata. Consumano valori delle sequenze, ma non
conservano fixture.

<a id="direct-landsat-and-sentinel-3-imports--31-october-2026"></a>

## Importazioni dirette Landsat e Sentinel-3 — 31 ottobre 2026

Due CLI utilizzano `importers/thermal_import.py` per lo streaming con risorse
limitate, senza staging:

```bash
.venv/bin/python importers/import_landsat.py --input /path/to/delivery --provider SIGEO --check-only
.venv/bin/python importers/import_sentinel3.py --input /path/to/delivery --provider SIGEO --check-only
```

Rimuovere `--check-only` per importare; con tale opzione non viene mai aperta una
connessione PostgreSQL. L’input è un CSV o una cartella di CSV, associati a
`<stem>_metadati.json`. L’opzione `--metadata` si applica a un solo input;
`--checksum-file` sostituisce `impronte_sha256.txt` accanto al CSV. I checksum
mancanti del fornitore vengono segnalati, non inventati: lo SHA-256 locale è un
riferimento per l’integrità, non una prova della consegna. Il controllo
preliminare di integrità legge i byte una volta; parsing del CSV e COPY li
leggono una seconda volta e ricalcolano l’hash per rilevare modifiche. Non esiste
una seconda decodifica/elaborazione/promozione. `--batch-size` ha valore
predefinito 50000. `--env-file`, variabili PG* e impostazioni UHAI corrispondono
alla CLI Sentinel-2. `--report` scrive un nuovo file JSON, senza sovrascrivere.
Sono necessari soltanto Python standard e la dipendenza psycopg già presente.

Vengono riutilizzati i cataloghi condivisi di acquisizioni, prodotti, griglie
e pixel. Il registro delle estrazioni consente ora che un file descriva più
acquisizioni: l’identità è `(provider, file_sha256, acquisition, grid)` con
NULLS NOT DISTINCT. Il JSON originale completo è conservato in ogni estrazione.
Una griglia NULL indica una scansione satellitare geolocalizzata; le osservazioni
Sentinel-2/Landsat richiedono comunque FK di griglia corrispondenti e non nulle.
Il catalogo fisso delle piattaforme include inoltre LANDSAT_8/9 e S3A/B.

`uhai.landsat_observation` memorizza ST_B10/ST_QA grezzi, LST Celsius float8 e
incertezza in kelvin, QA_PIXEL grezzo e campi QA decodificati generati. I centri
usano il catalogo esistente dei pixel della griglia sorgente. Il campionamento
di consegna a 30 m e la risoluzione termica a 100 m sono distinti e conservati
nei metadati. ST_B10 pari a zero o -9999 è mancante; ST_QA -9999 è mancante,
mentre un’incertezza pari a zero è valida. Conversione kelvin/Celsius,
coordinate affini dichiarate e ogni campo QA vengono verificati rispetto al
JSON fornito; i valori non vengono calibrati due volte.

`uhai.sentinel3_observation` memorizza riga/colonna locali all’acquisizione,
centro nativo WGS84 (EPSG:4326), row_reference_at, LST/incertezza grezze,
LST Celsius float8, incertezza in kelvin, confidence_in e flag booleani generati.
Non vengono introdotti una griglia regolare artificiale, un’impronta fissa o
un vincolo di coordinate univoche. Coordinate ripetute, riempimenti cosmetic,
flag duplicate, pixel unfilled, nubi e osservazioni notturne sono conservati.
Il DN -32768 corrisponde a valori calibrati NULL. Confidence 32 è sia il codice
dichiarato per i mancanti sia il bit unfilled; i codici grezzi, incluso 40
(land + unfilled), sono conservati, senza sostituirli con zero. I tempi delle
righe si riferiscono al riferimento sub-satellitare del produttore, non
all’istante esatto di rilevamento del pixel; possono oltrepassare inizio/fine
del granulo e non vengono limitati a tale intervallo.

Ogni file, inclusi tutti i suoi granuli, è atomico. Conteggi e bit di qualità
decodificati devono concordare con i metadati. Una duplicazione di
acquisizione/riga/colonna è un errore; centri coincidenti della scansione non
lo sono. Bitmap compatte per acquisizione rilevano i duplicati; il limite di
shape supportato è 200 milioni di celle ciascuna. Le precedenti consegne
complete vengono saltate soltanto dopo la validazione di contenuto/metadati;
conflitti ed errori tardivi annullano ogni scrittura nel file. Un advisory lock
globale per l’importazione termica serializza le due CLI; i file già confermati
rimangono tali se un input successivo fallisce. Non è implementata la ripresa
di file parzialmente caricati.

`landsat_observation_completed` / `sentinel3_observation_completed` espongono
soltanto estrazioni completate. Le corrispondenti viste `_accepted` richiedono
anche l’accettazione scientifica manuale. Gli importer lasciano la validazione
in stato pending; non filtrano nubi/copie e non costruiscono target o modelli.
La compatibilità dei prodotti è verificata da trigger del database e chiavi
esterne di griglia corrispondenti. Nessuna consegna reale Landsat o SLSTR è
stata importata durante lo sviluppo; i test sintetici con solo rollback non
lasciano fixture (le sequenze possono avanzare).

Test: `python -m unittest discover -s importers/tests -p test_thermal_import.py -v`;
impostare `UHAI_TEST_DB=1` per i controlli sul database con solo rollback.
Eseguire la suite esistente `test_import_sentinel2.py` dopo modifiche allo
schema condiviso.

## Consegne con cataloghi di periodo — 7 novembre 2026

La consegna ottobre 2025 – ottobre 2026 descrive ciascun prodotto mediante un
catalogo JSON di periodo. Il precedente formato con metadati associati a ogni
file rimane accettato; le colonne CSV sono identiche nei due formati.

```bash
D="/path/to/BigData/Satellite"   # the delivery folder
.venv/bin/python importers/import_sentinel2.py --input "$D" --provider SIGEO --check-only
.venv/bin/python importers/import_landsat.py --input "$D" --provider SIGEO --check-only
.venv/bin/python importers/import_sentinel3.py --input "$D" --provider SIGEO --check-only
```

Sentinel-2 (`import_sentinel2.py` 1.1.0):

- Le cartelle individuano anche cataloghi `*_metadati.json`: un JSON descrive
  tutti i file del periodo. I cataloghi di altri prodotti nello stesso albero
  (Landsat, SLSTR) vengono saltati. I file dichiarati vengono cercati per nome
  di base ovunque sotto la cartella del catalogo (la cartella dichiarata può
  essere rinominata, per esempio `sentinel 2/`); nomi di base duplicati sono un
  errore. Un singolo file richiede `--metadata <catalog>`.
- I file dichiarati nel catalogo ma assenti localmente vengono elencati con
  stato `missing`; l’esecuzione fallisce salvo uso di `--allow-missing`.
- I cataloghi non dichiarano SHA-256 per file, numero di byte, hash della
  richiesta o `observation_id`. L’importer calcola l’hash del gzip in un
  passaggio preliminare (riferimento locale di integrità, annotato in
  `validation_notes`), lo ricalcola durante lo streaming, memorizza
  `request_sha256` come NULL e prende `observation_id` dal CSV (costante nel
  file). Lo aggiunge all’acquisizione se assente e lo verifica se già presente.
- Sono obbligatorie le mappe `native_resolution_m`/`resampling` per risoluzione,
  `resampling_source = native` e `nearest_tie = right-below`. La calibrazione
  è per acquisizione; SCL non deve essere scalata. Le acquisizioni elencate
  come superseded generano un errore.
- Sono accettati gli ID degli elementi Element84 (`S2C_32TQP_20260407_0_L2A`):
  codice del tile ricavato dal nome, orbita relativa NULL. Il loro offset di
  calibrazione è 0 (il DN è già armonizzato), mentre gli elementi Planetary
  Computer dichiarano -0.1. Le riflettanze calibrate sono confrontabili tra
  fornitori; i valori grezzi `*_dn` non lo sono.
- Il JSON completo del catalogo è memorizzato su ogni estrazione, come per i
  file termici. 20 m rimane `flagged`: il campionamento nearest con criterio
  right-below dichiarato non è stato verificato indipendentemente.

Landsat e SLSTR (`thermal_import.py` 1.1.0):

- Gli input `.csv.gz` vengono letti direttamente (l’hash copre i byte gzip).
  Il file di metadati associato è `<stem>_metadati.json` sia per `x.csv` sia
  per `x.csv.gz`. In una cartella, il gzip prevale sul corrispondente file non
  compresso e una consegna i cui metadati dichiarano l’altro prodotto viene saltata.
- Le scene Landsat path 191 arrivano in EPSG:32633. Le griglie conservano il
  CRS nativo (`satellite_grid.srid` 32632 o 32633) e il trigger dei pixel
  trasforma i centri in EPSG:32632. Gli altri CRS generano un errore. Le origini
  delle scene differiscono tra acquisizioni, quindi la maggior parte delle
  scene ha una propria griglia e un proprio catalogo di pixel.
- Le codifiche SLSTR possono essere indicizzate per `processing_baseline`
  (004/005). La baseline 004 non dichiara un nodata per confidence; i codici
  grezzi sono conservati in entrambi i casi. `swath_shape` è per granulo
  (1200–1203 righe). Le piattaforme vengono confrontate senza distinzione tra
  maiuscole e minuscole (`Sentinel-3A`/`sentinel-3a`). Il rilevamento dei duplicati
  SLSTR usa un insieme sparso per granulo anziché bitmap (>1,300 granuli per file).
- Le acquisizioni elencate in `sources[].superseded_processing` generano un errore.

Verifiche offline eseguite sulla consegna il 7 novembre 2026, senza importazioni:
SLSTR, intero file (453,343 righe, 1,305 granuli, tutti i contatori concordanti);
Sentinel-2, individuazione di tutte le 448 voci del catalogo (437 presenti,
11 file dichiarati assenti localmente) e lettura completa in streaming di cinque
file rappresentativi (Planetary 10/20 m, Element84 10/20 m,
`20251210_S2B_parte2_20m`); Landsat, intero file (41,046,240 righe, 96 scene in
EPSG:32632 e 32633, tutti i contatori concordanti).

## Riferimenti territoriali originali di QGIS

La maschera rurale originale di Arezzo, i poligoni comunali/urbani QGIS e le
statistiche altimetriche urbane sono memorizzati in `uhai.territorial_layer` /
`territorial_feature`. L’intera maschera sorgente è conservata per documentarne
la provenienza. La vista operativa `uhai.suhi_rural_reference` usa soltanto
l’intersezione con il Comune di Arezzo. Consultare
[QGIS_REFERENCE.md](QGIS_REFERENCE.md) per verifica delle sorgenti, comandi di
importazione, gestione dei NoData e ambito scientifico limitato al comune.

## Copertura termica osservata sul riferimento rurale

Consultare [SUHI_THERMAL_COVERAGE.md](SUHI_THERMAL_COVERAGE.md) per la verifica
in sola lettura di tutte le attuali acquisizioni Landsat/SLSTR, l’analisi di
sensibilità a incertezza/copertura e la distinzione tra disponibilità delle
osservazioni termiche rurali e target SUHI accettati.
