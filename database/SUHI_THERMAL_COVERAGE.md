# Disponibilità delle osservazioni termiche sul riferimento rurale

Verifica in sola lettura della disponibilità di LST Landsat e Sentinel-3 sul
riferimento rurale comunale (`uhai.suhi_rural_reference`, 2,7664946777 km²) e
sul poligono urbano QGIS ritagliato sul comune (19,4515713524 km²), nel periodo
ottobre 2025 – ottobre 2026. Descrive quante osservazioni valide esistono; non
calcola temperature rurali, target SUHI o modelli e non modifica il database.

Le regole di qualità e copertura effettivamente usate dai modelli (incertezza
≤3 K, ≥80% delle celle comunali valide, 33 scene della coorte) sono descritte
in [models/](../models/README.md); le soglie riportate qui sono scenari di
sensibilità.

## Copertura geometrica

Le 96 scene Landsat coprono tra il 99,9068% e il 99,9133% del riferimento
rurale; ciascuna lo interseca con circa 3.829–3.854 celle della griglia di
consegna a 30 m. Le piccole lacune sono dovute al campionamento ai bordi.

## Landsat: qualità e incertezza

Controlli di qualità di base: LST presente, flag clear pari a 1, nessun
riempimento, nube, cirro, ombra, fascia dilatata delle nubi, neve o acqua.

| Scenario | Almeno un'osservazione rurale | Area rurale ≥80% | Aree rurale e urbana entrambe ≥80% |
| --- | ---: | ---: | ---: |
| Solo controlli di qualità | 66 | 52 | 49 |
| Controlli di qualità e incertezza ≤2 K | 20 | 6 | 3 |
| Controlli di qualità e incertezza ≤3 K | 61 | 42 | 30 |

L'incertezza è quella dichiarata dal prodotto. La soglia dell'80% è uno
scenario di completezza; i CSV della verifica riportano anche gli scenari al
50% e al 90%. Una copertura parziale del riferimento non ne garantisce la
rappresentatività.

### Copertura mensile (controlli di qualità e incertezza ≤3 K)

| Mese | Scene | Area rurale ≥80% | Aree rurale e urbana entrambe ≥80% |
| --- | ---: | ---: | ---: |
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

La disponibilità del riferimento rurale e quella di una mappa urbana completa
sono requisiti distinti: il 27 dicembre 2025, per esempio, il riferimento è
coperto al 98,12% ma il poligono urbano per nulla; l'11 gennaio 2026 il
riferimento è coperto solo al 22,32%.

### Pixel misti

La copertura interseca i rettangoli dei pixel a 30 m con i poligoni di
riferimento, trasformando esplicitamente EPSG:32632/32633 in EPSG:3003; conta
solo l'area di intersezione e usa sempre come denominatore l'intera area del
riferimento. Richiedendo anche che ogni pixel sia rurale per almeno l'80%
(regola usata nel modello diretto), restano 30 scene nello scenario ≤3 K (48
con i soli controlli di qualità); la copertura rurale massima con questa
purezza è circa l'87,74%. I pixel a 30 m sono campioni di consegna: la
risoluzione termica nominale di Landsat è 100 m, quindi la purezza sulla
griglia di consegna non certifica quella dell'impronta termica.

## Sentinel-3

Sono verificati i 1.305 granuli, confrontando i centri nativi con la maschera
rurale senza ipotizzare impronte di 1 km. Controlli di qualità: LST terrestre
presente, nessun oceano o acqua interna, nessun flag unfilled, cosmetic,
duplicate, twilight, snow, cloud o pointing.

- Di giorno: 297 granuli in 238 date UTC hanno almeno un centro rurale valido
  con incertezza ≤3 K.
- Di notte: 284 granuli in 221 date UTC.

Un pixel di circa 1 km con il centro in una piccola area rurale osserva anche
altre coperture: questi conteggi non dimostrano misure di superfici rurali
omogenee e non sono date di SUHI validate. Più granuli nella stessa data non
sono date indipendenti.

## Riproduzione

```sh
.venv/bin/python audits/audit_suhi_thermal_coverage.py --output data/reports/NEW_AUDIT
python3 audits/verify_suhi_thermal_coverage.py data/reports/NEW_AUDIT
```

La verifica usa un'unica istantanea in sola lettura (repeatable read, UTC,
limite di 180 s per istruzione e 512 MB di file temporanei) e considera solo
le consegne complete, senza modificarne lo stato di accettazione. Versioni
ripetute o ambigue interrompono la verifica. Il verificatore indipendente
controlla hash, calcoli di copertura, monotonicità rispetto all'incertezza e
totali; un controllo spaziale separato, che unisce le impronte dei pixel prima
dell'intersezione, concorda entro 1,2·10⁻¹⁴. Esecuzione di riferimento:
`data/reports/suhi-thermal-coverage-20261108-run02`.
