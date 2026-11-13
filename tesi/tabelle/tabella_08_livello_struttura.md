# Tabella 8. Livello della scena e struttura spaziale (diagnosi a posteriori)

| Modello | Errore medio assoluto del livello per data (°C) | Correlazione mediana entro la data |
|---|---|---|
| M0 Calibrazione | 2,08 | 0,827 |
| M1 Ridge | 1,88 | 0,861 |
| M2 Random Forest | 4,25 | 0,949 |
| M3 XGBoost | 5,18 | 0,954 |
| M4 XGBoost sui residui | 4,46 | 0,950 |

Validazione incrociata. Calcolata dalle previsioni fuori fold dopo aver visto i verdetti.
