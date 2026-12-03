# Tabella 8. SUHI ricavata dalla LST stimata (secondaria)

| Modello | MAE per data | MAE urbano per data | Errore del riferimento rurale stimato |
|---|---|---|---|
| M0 Calibrazione | 3,17 | 2,38 | 3,82 |
| M1 Ridge | 2,71 | 2,40 | 3,26 |
| M2 Random Forest | 1,97 | 1,58 | 4,29 |
| M3 XGBoost | 2,19 | 1,52 | 5,28 |
| M4 XGBoost sui residui | 2,53 | 1,56 | 3,97 |
| LST Sentinel-3 grezza | 4,37 | 2,43 | 2,52 |
| Media di addestramento | 6,16 | 2,81 | 10,91 |

Valori in °C. SUHI stimata = LST stimata meno il riferimento rurale stimato (media pesata per area di cella); SUHI osservata con il riferimento ufficiale. Lo stimatore per celle differisce da quello ufficiale di 0,14 °C in media assoluta.
