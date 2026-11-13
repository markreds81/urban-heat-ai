# Tabella 3. LST: validazione incrociata spazio-temporale

| Modello | MAE per data | MAE | RMSE | Bias | R² | R² mediano per data | MAE urbano per data |
|---|---|---|---|---|---|---|---|
| M0 Calibrazione | 3,32 | 3,31 | 4,04 | −0,06 | 0,803 | 0,280 | 3,25 |
| M1 Ridge | 2,78 | 2,79 | 3,43 | −0,06 | 0,858 | 0,292 | 2,88 |
| M2 Random Forest | 4,47 | 4,53 | 5,60 | −1,23 | 0,621 | −0,348 | 4,48 |
| M3 XGBoost | 5,38 | 5,40 | 6,46 | −1,00 | 0,497 | −1,242 | 5,44 |
| M4 XGBoost sui residui | 4,58 | 4,53 | 5,67 | −0,38 | 0,612 | −0,344 | 4,01 |
| LST Sentinel-3 grezza | 5,07 | 5,10 | 6,23 | −4,25 | 0,531 | −0,943 | 2,68 |
| Media di addestramento | 7,73 | 7,71 | 9,38 | −0,12 | −0,062 | −2,313 | 9,77 |

Valori in °C (R² adimensionale) su 237.144 righe di test e 33 date; 5 fold diagonali identici al modello A.
