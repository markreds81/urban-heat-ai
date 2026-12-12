# Stima della LST a 100 m da Sentinel-3 e covariate (ipotesi 1 e 2)

Modello principale della tesi (capitoli 4, 5, 6 e 8). Nelle date con Landsat
e Sentinel-3 insieme si apprende la relazione tra la LST grossolana di
Sentinel-3 (pixel di circa 1 km), le covariate fini del territorio e la LST
Landsat a 100 m; la relazione si applica poi ai giorni senza Landsat. La SUHI
è un prodotto derivato: LST stimata meno il riferimento rurale stimato.

- **Ipotesi 1 (baseline):** M0, calibrazione intersensore
  `media Landsat sul supporto = α + β · s3_lst`.
- **Ipotesi 2:** M1 Ridge, M2 Random Forest, M3 XGBoost (stessi ingressi:
  3 predittori Sentinel-3 e 28 covariate) e M4, XGBoost sui residui di M0
  (secondario). **M1 è il modello operativo.**

Le regole sono fissate nel [protocollo](PROTOCOLLO_IPOTESI_2.md), scritto prima
dell'esecuzione.

## Script

| Script | Cosa fa | Tesi |
| --- | --- | --- |
| `fusion_phase0.py` | Verifica di fattibilità: granuli Sentinel-3 entro ±60 minuti, copertura delle celle, regola di prosecuzione (≥20 date su 33 sopra l'80%) | 4.2, 5.1 |
| `fusion_dataset.py` | Dataset della coorte: celle della componente A più i tre predittori Sentinel-3 (`s3_lst`, `s3_distance`, `s3_offset_s`) | 2.1, 4.2–4.3 |
| `fusion_train.py` | Validazione incrociata spazio-temporale a 5 fold diagonali di M0–M4 e delle baseline banali, verdetti con bootstrap a blocchi e correzione di Holm, SUHI ricavata, SHAP e importanza per permutazione | 4.4–4.8, 5.2, 5.4, 6 |
| `fusion_mappable_days.py` | Conteggio dei giorni mappabili senza Landsat (solo copertura, nessun modello) | 2.5 |
| `fusion_external_dataset.py` | Scene del test esterno: parzialmente nuvolose, mai usate da alcun modello, oltre 24 ore da ogni data della coorte | 4.6 |
| `fusion_external_test.py` | Test esterno: modelli addestrati una volta sulle 33 date e applicati senza modifiche | 5.3, 6.2 |
| `export_lst_maps.py` | Mappe di LST e SUHI stimate da M1 per il Web GIS (raccolta `lst-sentinel3`) | 8 |

Le figure e le tabelle dei capitoli 5 e 6 si generano con
`models.thesis.pack_hypothesis2` (vedere [models/README.md](../README.md)).

## Protocollo

[PROTOCOLLO_IPOTESI_2.md](PROTOCOLLO_IPOTESI_2.md) è registrato con il suo
SHA-256 in ogni run e non va modificato. Le sue versioni, tutte nella
cronologia Git:

| Commit | Data | Contenuto | SHA-256 (inizio) |
| --- | --- | --- | --- |
| `19c1538` | 12/11/2026 | Protocollo iniziale, prima di qualsiasi esecuzione | `759417f2…` |
| `14c4b64` | 12/11/2026 | Chiarimenti dopo la sola fase 0, prima dell'addestramento | `74c38fc2…` |
| `e20e25e` | 12/11/2026 | Paragrafo 13, test esterno, prima di leggere le scene di test | `a478af07…` |
| `4d90da9` | 13/11/2026 | Solo la numerazione: ipotesi 1 = calibrazione, ipotesi 2 = ML (due righe) | `2a1d663e…` |

Fino al 13 novembre il file si chiamava `PROTOCOLLO_IPOTESI_1.md`, con la
numerazione opposta; i percorsi `suhi/...` che contiene si riferiscono alla
cartella precedente, oggi `models/`. I run del 12 dicembre 2026 registrano
l'ultima versione, che differisce dalle precedenti solo per la numerazione.

## Riproduzione

Dalla radice del repository, nell'ambiente `models/.venv` (la catena completa
è in [run_all.sh](../run_all.sh)):

```bash
models/.venv/bin/python -m models.lst_fusion.fusion_phase0 --dataset data/reports/suhi-a-dataset-TAG --output data/reports/lst-fusion-phase0-TAG
models/.venv/bin/python -m models.lst_fusion.fusion_dataset --a-dataset data/reports/suhi-a-dataset-TAG --b-dataset data/reports/suhi-b-dataset-TAG --output data/reports/lst-fusion-dataset-TAG
models/.venv/bin/python -m models.lst_fusion.fusion_train --dataset data/reports/lst-fusion-dataset-TAG --output data/reports/lst-fusion-model-TAG
models/.venv/bin/python -m models.lst_fusion.fusion_mappable_days --dataset data/reports/suhi-a-dataset-TAG --output data/reports/lst-fusion-mappable-days-TAG
models/.venv/bin/python -m models.lst_fusion.fusion_external_dataset --a-dataset data/reports/suhi-a-dataset-TAG --direct-model data/reports/suhi-model-TAG --output data/reports/lst-fusion-external-dataset-TAG
models/.venv/bin/python -m models.lst_fusion.fusion_external_test --train data/reports/lst-fusion-dataset-TAG --test data/reports/lst-fusion-external-dataset-TAG --cv data/reports/lst-fusion-model-TAG --output data/reports/lst-fusion-external-test-TAG
models/.venv/bin/python -m models.lst_fusion.export_lst_maps --fusion-dataset data/reports/lst-fusion-dataset-TAG --cv data/reports/lst-fusion-model-TAG --external-test data/reports/lst-fusion-external-test-TAG --output data/reports/lst-maps-TAG
```

La componente A ([ab/](../ab/README.md)) fornisce le celle, le etichette e le
covariate; il modello diretto ([direct/](../direct/README.md)) serve solo a
escludere dal test esterno le date che ha usato.

## Risultati (run con tag `20261212`)

Coorte: 33 date, 1.176.628 coppie cella-data (31 predittori); fase 0
superata (33 date su 33 con Sentinel-3 su almeno l'80% delle celle).
Validazione incrociata su 237.144 righe di test; test esterno su 16 scene e
200.800 celle mai usate da alcun modello. MAE per data in °C.

| Modello | Validazione incrociata | Test esterno | SUHI ricavata (validazione) |
| --- | ---: | ---: | ---: |
| M0 Calibrazione (ipotesi 1) | 3,32 | 3,84 | 3,17 |
| **M1 Ridge** | **2,78** | **2,45** | 2,71 |
| M2 Random Forest | 4,47 | 4,31 | 1,97 |
| M3 XGBoost | 5,38 | 4,93 | 2,19 |
| M4 XGBoost sui residui | 4,58 | 3,75 | 2,53 |
| LST Sentinel-3 grezza | 5,07 | 4,50 | 4,37 |
| Media di addestramento | 7,73 | 12,16 | 6,16 |

Verdetti (bootstrap a blocchi di 8 giorni, correzione di Holm), identici
nella validazione incrociata e nel test esterno:

| Confronto | Δ validazione [intervallo] | Δ test esterno [intervallo] | Esito |
| --- | --- | --- | --- |
| M0 → M1 (covariate, Q1) | +0,54 [+0,19; +0,87] | +1,38 [+0,85; +2,18] | conferma |
| M1 → M2 (non linearità, Q2) | −1,69 [−2,82; −0,69] | −1,86 [−3,40; −0,32] | smentita |
| M1 → M3 (non linearità, Q2) | −2,60 [−4,02; −1,20] | −2,48 [−4,41; −0,57] | smentita |

Δ = MAE del modello di partenza meno quello del più complesso (positivo: il
più complesso è migliore). Diagnosi a posteriori, errori per stagione e vicino
alle nubi, SHAP e importanza per permutazione sono nei capitoli 5–6 della tesi
e nel pacchetto `tesi-ipotesi2-20261212`.

**Mappe (`lst-maps-20261212`).** 205 giorni: le 33 date della coorte (stima
fuori fold) e 172 giorni senza Landsat utilizzabile (M1 addestrato una volta
sulle 33 date). I giorni con Sentinel-3 valido sono 325; quelli mappabili
senza Landsat utilizzabile, senza vincolo orario, 179.

I run del 12 dicembre 2026 riproducono quelli del 12–13 novembre fino a
10⁻¹⁵ (mappe identiche byte per byte): vedere
[RICALCOLO_20261212.md](../RICALCOLO_20261212.md).
