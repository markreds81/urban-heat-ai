# Tabella 14. Ablazioni: consumo di suolo e altezze

| Aggiunta | Modello | Base (°C) | Con aggiunta (°C) | Differenza [IC 95%] | Celle urbane [IC 95%] |
|---|---|---|---|---|---|
| Consumo di suolo ISPRA | Ridge | 1,369 | 1,373 | +0,004 [−0,003, +0,012] | +0,023 [−0,049, +0,107] |
| Consumo di suolo ISPRA | Random Forest | 1,145 | 1,147 | +0,002 [−0,001, +0,007] | −0,005 [−0,025, +0,016] |
| Consumo di suolo ISPRA | XGBoost | 1,227 | 1,228 | +0,001 [−0,007, +0,008] | +0,003 [−0,031, +0,034] |
| Altezze DSM 2021 | Ridge | 1,369 | 1,356 | −0,014 [−0,032, +0,005] | −0,008 [−0,044, +0,029] |
| Altezze DSM 2021 | Random Forest | 1,145 | 1,143 | −0,002 [−0,014, +0,009] | −0,003 [−0,021, +0,014] |
| Altezze DSM 2021 | XGBoost | 1,227 | 1,209 | −0,018 [−0,031, −0,004] | −0,019 [−0,044, +0,007] |

MAE per data fuori fold sulle stesse 1.187.114 righe e con la stessa validazione; intervalli bootstrap a blocchi di 8 giorni. Valori negativi = miglioramento.
