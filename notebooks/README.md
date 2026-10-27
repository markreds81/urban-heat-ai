# Notebook di analisi UHAI

Questa directory contiene le analisi interattive ed è separata da `ml/`, che
contiene la pipeline di machine learning riproducibile. Le dipendenze dei
notebook sono dichiarate autonomamente in `notebooks/requirements.txt`:
non includono il file delle dipendenze di `ml/`.

## Installazione e avvio

Dalla radice del repository, con Python 3.12 o successivo:

```bash
python3 -m venv .venv-notebooks
.venv-notebooks/bin/python -m pip install -r notebooks/requirements.txt
.venv-notebooks/bin/jupyter lab notebooks/
```

Selezionare il kernel Python dell'ambiente da cui è stato avviato Jupyter.
I notebook individuano automaticamente la radice del repository: i percorsi
funzionano sia dalla radice sia dalla directory `notebooks/`.

## Notebook disponibili

- `playground.ipynb`: esplorazione iniziale del dataset e spiegazione delle colonne.
- `allineamento_meteo_landsat.ipynb`: disponibilità delle osservazioni al passaggio, tolleranze, scarti temporali e contesti, leggendo lo snapshot esportato senza connessione al database.
- `diagnosi_primo_esperimento.ipynb`: controlli di integrità, distribuzioni,
  analisi per copertura del suolo e quota, mappe degli errori sul test spaziale,
  confronto tra modelli e sensibilità descrittiva alla frazione rurale.

Per la diagnosi usare **Kernel → Restart Kernel and Run All Cells**. Il confronto
sul test già osservato è esplorativo e non costituisce una validazione temporale
indipendente. La sensibilità alla frazione rurale riguarda i soli pixel del
Parquet e non ricostruisce le maschere QA dai raster originali.

## Dati e output

Gli input dell'esperimento restano in `data/reports/suhi-20260807-run01/`.
La diagnosi salva tabelle, grafici e predizioni in una nuova sottocartella con
data e ora UTC di `data/reports/suhi-20260807-diagnosis/`. Non sovrascrive gli
artefatti dell'esperimento originale. Le directory dei dati e i checkpoint
Jupyter sono esclusi da Git. Il progetto QGIS e i raster territoriali restano
nel Vault, secondo la scelta del progetto.

L’audit temporale si produce con `ml/align_meteo_overpass.py`; vedere [metodo e comandi](../ml/METEO_ALIGNMENT.md).
