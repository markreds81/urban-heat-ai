# Audit in sola lettura

Questa cartella contiene analisi riproducibili che **leggono** il database
senza modificarlo. Non importano dati, non costruiscono target e non
addestrano modelli; i rapporti generati vanno in `data/reports/`, esclusa da
Git.

| File | Cosa verifica |
| --- | --- |
| `analyze_temperatures.py` | confrontabilità delle temperature SIR (B12101) in staging |
| `audit_suhi_thermal_coverage.py` | copertura termica Landsat/SLSTR sul riferimento rurale e urbano |
| `verify_suhi_thermal_coverage.py` | controllo indipendente dei rapporti dell'audit precedente |

Usano lo stesso ambiente degli importer (`.venv` con
`importers/requirements.txt`) e le stesse variabili di connessione PG*/UHAI.
`audit_suhi_thermal_coverage.py` riusa `load_env` di
`importers/import_sentinel2.py`; il codice dei modelli in `models/` riusa a sua volta
`WEIGHTS_SQL` di questo audit.

Test (senza database):

```bash
.venv/bin/python -m unittest discover -s audits/tests -v
```

## Audit di confrontabilità delle temperature

`analyze_temperatures.py` legge B12101 in un'unica istantanea in sola lettura
e repeatable read. Produce un rapporto HTML in italiano per la discussione,
più esportazioni JSON e CSV in `data/reports/temperature-audit/` (esclusa da
Git). Non interpola, non modifica il database e non classifica le osservazioni
come validate.

Dalla radice del repository, con il virtualenv e le variabili PostgreSQL
esistenti:

```bash
.venv/bin/python audits/analyze_temperatures.py
# Explicit UTC window and optional raw-export reconciliation:
.venv/bin/python audits/analyze_temperatures.py \
  --start 2026-08-01T00:00:00Z --end 2026-08-08T00:00:00Z \
  --source-jsonl /absolute/path/to/meteohub.json
.venv/bin/python -m unittest discover -s audits/tests -p 'test_temperature_audit.py' -v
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


## Audit della disponibilità termica per la SUHI

`audit_suhi_thermal_coverage.py --output data/reports/NEW_AUDIT` legge il
database senza modificarlo e riporta la copertura Landsat osservata sulle aree
rurali e urbane e il numero di centri SLSTR sul riferimento rurale.
`verify_suhi_thermal_coverage.py RUN` controlla in modo indipendente hash e
riepiloghi degli artefatti con la libreria standard di Python. Non costruisce
target né addestra modelli. Vedere
[l'audit della copertura](../database/SUHI_THERMAL_COVERAGE.md).
