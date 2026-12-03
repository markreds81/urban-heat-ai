# Tabella 12. Componente A: validazione incrociata spazio-temporale

| Modello | MAE (°C) | MAE per data (°C) | RMSE (°C) | R² | R² mediano per data | MAE celle urbane (°C) |
|---|---|---|---|---|---|---|
| Anomalia zero | 3,74 | 3,70 | 4,53 | −0,004 | −0,016 | — |
| Ridge | 1,36 | 1,37 | 1,75 | 0,849 | 0,876 | 1,57 |
| Random Forest | 1,15 | 1,15 | 1,47 | 0,895 | 0,872 | 1,17 |
| XGBoost | 1,24 | 1,23 | 1,57 | 0,879 | 0,871 | 1,42 |

Previsioni fuori fold su 239.490 celle-data e 33 date: ogni previsione riguarda date non viste e luoghi a più di 500 m dal training (5 fold diagonali, blocchi di 8 giorni e 3 km, embargo 24 h). Iperparametri fissati a priori.
