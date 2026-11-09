# Disponibilità delle osservazioni termiche sul riferimento rurale comunale

Verifica del database in sola lettura completata l’8 novembre 2026. La verifica
non produce ricostruzioni della temperatura, target SUHI, modelli, modifiche agli
stati di accettazione, tabelle o viste materializzate. Periodo di studio:
ottobre 2025–ottobre 2026. La parte esterna della maschera QGIS più estesa è esclusa.

## Ambito geografico

Il riferimento rurale adottato è `uhai.suhi_rural_reference`, con una superficie
di 2,7664946777 chilometri quadrati interna al Comune di Arezzo. Il controllo
urbano aggiuntivo utilizza il poligono originale `AREZZO_URBAN_AREA_QGIS`,
ritagliato sullo stesso comune, pari a 19,4515713524 chilometri quadrati.
I poligoni rurali e urbani non presentano sovrapposizioni. Questo poligono urbano
costituisce un controllo aggiuntivo della copertura, non una nuova restrizione
imposta all’equazione puntuale della SUHII o al territorio comunale oggetto di studio.

Prima dei controlli di qualità, tutte le 96 scene Landsat fornite coprono
geometricamente tra il 99,9068% e il 99,9133% del riferimento rurale. Per ciascuna
scena lo intersecano circa 3.829–3.854 celle della griglia di consegna a 30 m.
Le piccole lacune residue si verificano ai bordi delle impronte e del confine,
per effetto del campionamento; non giustificano l’estensione dell’area di studio
all’esterno del comune.

## Qualità Landsat e analisi di sensibilità all’incertezza

Il controllo di qualità di base richiede LST non mancante, flag clear pari a 1
e assenza di riempimento, fascia dilatata delle nubi, cirri, nubi, ombre delle
nubi, neve o acqua. I limiti di incertezza di 2 K e 3 K sono riportati come
**scenari di sensibilità**, non come soglie definitive di accettazione selezionate
o errori del modello. L’incertezza dichiarata si riferisce al prodotto
satellitare. Non vengono applicati tagli numerici ai valori LST, calcoli della
media della temperatura rurale o riempimenti delle lacune temporali.

| Scenario | Almeno un’osservazione rurale | Area rurale >=80% | Aree rurale e urbana entrambe >=80% |
|---|---:|---:|---:|
| Solo controlli di qualità della sorgente | 66 | 52 | 49 |
| Controlli di qualità della sorgente e incertezza <=2 K | 20 | 6 | 3 |
| Controlli di qualità della sorgente e incertezza <=3 K | 61 | 42 | 30 |

La soglia dell’80% dell’area rappresenta uno scenario illustrativo di completezza,
non un nuovo requisito scientifico concordato. I CSV completi riportano anche
gli scenari al 50% e al 90%. La disponibilità parziale nell’area rurale non
stabilisce di per sé un riferimento rurale rappresentativo; prima di scegliere
la regola operativa del riferimento occorre valutare anche la distribuzione
spaziale delle osservazioni valide e l’area effettivamente rappresentata dal
campionamento.

Lo scenario più restrittivo a 2 K è molto meno permissivo: soltanto tre scene
soddisfano il criterio congiunto illustrativo dell’80%. D’altra parte, la
disponibilità basata sui soli controlli di qualità non dimostra che misure con
elevata incertezza siano idonee. Le soglie devono essere giustificate
scientificamente prima di costruire un target SUHI accettato, non scelte per
massimizzare il numero di campioni o ottimizzare un risultato su dati tenuti
separati per la valutazione.

## Copertura Landsat mensile

I conteggi seguenti applicano i controlli di qualità della sorgente e
un’incertezza dichiarata <=3 K. Tutti i conteggi si riferiscono ad acquisizioni;
le 96 scene attuali hanno date di acquisizione UTC distinte.

| Mese | Scene fornite | Area rurale >=80% | Aree rurale e urbana entrambe >=80% |
|---|---:|---:|---:|
| 2025-10 | 6 | 2 | 0 |
| 2025-11 | 7 | 1 | 0 |
| 2025-12 | 7 | 1 | 0 |
| 2026-01 | 8 | 0 | 0 |
| 2026-02 | 7 | 2 | 1 |
| 2026-03 | 7 | 2 | 1 |
| 2026-04 | 8 | 6 | 6 |
| 2026-05 | 8 | 2 | 2 |
| 2026-06 | 8 | 7 | 5 |
| 2026-07 | 8 | 6 | 5 |
| 2026-08 | 7 | 7 | 7 |
| 2026-09 | 7 | 2 | 2 |
| 2026-10 | 8 | 4 | 1 |

Nello scenario congiunto nessuna scena soddisfa i requisiti tra ottobre e dicembre
2025 o a gennaio 2026; la disponibilità è maggiore ad aprile e tra giugno e agosto
2026. Questo **non** significa che in quei mesi non siano presenti temperature
grezze. Per esempio, il 27 dicembre la copertura rurale è del 98,12% con
incertezza <=3 K, ma la copertura che soddisfa i requisiti nel poligono urbano
QGIS è nulla; l’11 gennaio la copertura rurale è del 22,32% con lo stesso limite
di incertezza. La disponibilità del solo riferimento rurale e quella di una
mappa urbana completa costituiscono requisiti distinti.

## Pixel misti e risoluzione spaziale

La copertura Landsat viene calcolata intersecando i rettangoli dei pixel sorgenti
a 30 m con i poligoni di riferimento, trasformando esplicitamente EPSG:32632/32633
in EPSG:3003. Contribuisce soltanto l’area di intersezione; le celle sul bordo
non vengono conteggiate come interamente rurali. Le frazioni di copertura usano
come denominatore l’intera area originale del riferimento adottato, mai soltanto
il sottoinsieme fornito o privo di nubi in quella data.

Il CSV riporta anche il sottoinsieme delle celle fornite a 30 m la cui impronta
ricade per almeno l’80% nel riferimento. Richiedendo questa purezza e mantenendo
la copertura congiunta illustrativa dell’80%, rimangono 30 scene nello scenario
<=3 K, oppure 48 con i soli controlli di qualità. La copertura rurale massima
con questo criterio di purezza è circa l’87,74%.

Si tratta di campioni forniti a 30 m, non di misure termiche native indipendenti
a 30 m: la risoluzione termica nominale Landsat è di 100 m. La purezza sulla
griglia di consegna non certifica la purezza dell’impronta termica sottostante.
Questa verifica dimostra la disponibilità delle osservazioni, non un’accuratezza
della temperatura rurale certificata in modo indipendente.

## Sentinel-3 e distinzione tra centri e copertura areale rurale

Sono stati verificati tutti i 1.305 granuli. Le coordinate dei centri nativi
vengono confrontate con la maschera rurale comunale, senza ipotizzare impronte
quadrate di 1 km. I requisiti di qualità prevedono LST terrestre non mancante e
assenza di oceano o acque interne e dei flag unfilled, cosmetic, duplicate,
twilight, snow, cloud o pointing. Giorno e notte sono riportati separatamente.

- Di giorno: 297 granuli su 238 date di acquisizione UTC presentano almeno
  un’osservazione con centro rurale, valida secondo i controlli di qualità e
  con incertezza <=3 K.
- Di notte: 284 granuli su 221 date di acquisizione UTC soddisfano lo stesso
  criterio puntuale.

Questi conteggi non dimostrano che le misure riguardino superfici rurali omogenee:
un pixel SLSTR a risoluzione grossolana, con centro in una piccola porzione
rurale, può osservare anche altri tipi di copertura del suolo. Non è possibile
certificare una percentuale di copertura areale rurale senza le impronte effettive
e una regola appropriata per i pixel misti. Non considerare queste 238/221 date
come target SUHI già validati o come intercambiabili con i riferimenti Landsat.
Più granuli nella stessa data non costituiscono date indipendenti; i tempi delle
righe sono riferimenti approssimativi della sorgente, non istanti esatti di
rilevamento dei singoli pixel.

## Implicazioni per il passo successivo

Sul riferimento rurale comunale adottato è presente una disponibilità consistente
di osservazioni LST, sufficiente a giustificare il proseguimento verso la
costruzione della SUHI con controlli di qualità espliciti nelle date supportate.
Non è dimostrata l’esistenza di una serie annuale continua e di qualità uniforme.
Questa verifica non stabilisce la disponibilità di tutti gli ingressi obbligatori
Sentinel-2 e meteorologici del modello. Gli ingressi obbligatori mancanti non
devono essere imputati o aggirati implicitamente.

Prima di calcolare i target, specificare l’aggregazione rurale, i requisiti di
copertura e rappresentatività del riferimento, la gestione dell’incertezza e la
validità per singola cella. Per l’equazione puntuale, ogni x richiede LST valida
e un riferimento rurale giustificato della stessa acquisizione; lo scenario
aggiuntivo di completezza congiunta del poligono urbano è un controllo diagnostico,
non una regola automatica di esclusione imposta da questa verifica. Per questa
verifica di disponibilità non occorrono né un modello di previsione della LST
né una richiesta di dati satellitari esterni al comune.

## Riproduzione e verifica

```sh
.venv/bin/python scripts/audit_suhi_thermal_coverage.py --output data/reports/NEW_AUDIT
python3 scripts/verify_suhi_thermal_coverage.py data/reports/NEW_AUDIT
```

La verifica utilizza un’unica istantanea del database in sola lettura con
isolamento repeatable-read, UTC, limite di 180 secondi per istruzione, limite
di 512 MB per i file temporanei e pesi per ciascuna griglia mantenuti entro
limiti di memoria in Python. Vengono esaminate le consegne completate e non
rifiutate; gli stati di valutazione scientifica pending/flagged sono conservati
nell’inventario delle sorgenti e non vengono mai modificati. Versioni ripetute
delle consegne o versioni geografiche ambigue interrompono la verifica con un
errore. Non vengono create copie persistenti delle osservazioni o tabelle di griglia.

Esecuzione attuale: `data/reports/suhi-thermal-coverage-20261108-run02`, circa
1,35 MB prima dell’aggiunta di questo testo descrittivo. Il tentativo iniziale
di configurazione è stato scartato prima di effettuare misure di copertura;
viene conservata soltanto questa esecuzione completa.

I file prodotti comprendono coperture per scena, regione e scenario, riepiloghi
mensili, conteggi dei centri SLSTR per granulo e periodo, inclusi i casi senza
corrispondenze, hash delle sorgenti geografiche e satellitari, firme dei pesi delle
griglie e il programma esatto usato per la verifica. Il controllo indipendente
verifica hash, calcoli della copertura, monotonicità rispetto all’incertezza e
totali mensili, per granulo e per data.

Un controllo spaziale separato unisce le impronte dei pixel validi prima di
intersecarle con la geometria rurale completa, anziché sommare i pesi delle singole
porzioni. Le scene 1431 e 1432 coprono entrambi i CRS UTM nativi; la scena 1433
verifica la copertura parziale. Le differenze nelle frazioni di copertura sono
risultate <=1.2e-14. Il codice SQL indipendente è conservato insieme
all’esecuzione. Questi controlli non modificano gli ingressi scientifici né il
contenuto del database.
