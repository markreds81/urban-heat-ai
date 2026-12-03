# Tabella 7. Test esterno: errori per modello

| Modello | MAE per data, test | MAE per data, validazione | Bias, test | MAE entro 300 m da celle non valide | MAE oltre 300 m |
|---|---|---|---|---|---|
| M0 Calibrazione | 3,84 | 3,32 | +2,38 | 3,94 | 3,59 |
| M1 Ridge | 2,45 | 2,78 | +1,17 | 2,50 | 2,48 |
| M2 Random Forest | 4,31 | 4,47 | +4,23 | 4,95 | 4,19 |
| M3 XGBoost | 4,93 | 5,38 | +4,81 | 5,59 | 4,67 |
| M4 XGBoost sui residui | 3,75 | 4,58 | +3,61 | 3,91 | 3,82 |
| LST Sentinel-3 grezza | 4,50 | 5,07 | −3,55 | 4,61 | 4,59 |
| Media di addestramento | 12,16 | 7,73 | +8,90 | 13,36 | 9,48 |

Valori in °C. Le celle entro 300 m da una cella comunale non valida sono le più esposte a contaminazione da nubi.
