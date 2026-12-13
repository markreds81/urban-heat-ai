# Urban Heat AI (UHAI)

**Urban Heat AI** stima la temperatura della superficie terrestre (Land
Surface Temperature, LST) a 100 m nei giorni in cui manca un'immagine Landsat,
combinando il dato termico quasi quotidiano di Sentinel-3 con informazioni fini
sul territorio. Dalla LST ricava l'isola di calore urbana superficiale (Surface
Urban Heat Island, SUHI) e pubblica le mappe in una piattaforma Web GIS.

Il repository accompagna la tesi del Master in AI Engineering «Urban Heat AI:
identificazione e previsione delle isole di calore urbane mediante Machine
Learning e dati geospaziali», con area di studio il Comune di Arezzo e periodo
ottobre 2025 – ottobre 2026. Contiene il database dei dati, gli importer, i
modelli, i risultati riproducibili e la piattaforma Web GIS. Lo studio è la
base di partenza per sviluppi applicativi con Sigeo.

## Il problema

Le mappe termiche a scala di quartiere servono a individuare le zone più
calde di una città e a progettare interventi di adattamento climatico.
Landsat 8/9 fornisce la LST con un dettaglio di 100 m, ma passa sull'area ogni
8–16 giorni e trova spesso le nubi: ad Arezzo, su 96 scene del periodo solo 33
hanno un dato valido su almeno l'80% del comune. Sentinel-3 misura la LST quasi
ogni giorno, ma con pixel di circa 1 km.

Lo studio si chiede **in quale misura covariate territoriali e un modello di
Machine Learning migliorino, rispetto a una semplice calibrazione tra i
sensori, la stima della LST a scala fine in date non usate per
l'addestramento**.

## Metodo

- **Compito.** Regressione supervisionata su coppie cella-data: 38.479 celle
  da 100 m (EPSG:32632) e 33 date con Landsat e Sentinel-3 insieme, per
  1.176.628 righe. Il target è la LST Landsat; i predittori sono 3 variabili
  derivate da Sentinel-3 e 28 covariate di terreno, copertura del suolo,
  geometria solare, indici Sentinel-2 e contesto.
- **Ipotesi 1 (baseline).** M0, calibrazione lineare tra la LST di Sentinel-3
  e la media della LST Landsat sullo stesso pixel da 1 km.
- **Ipotesi 2.** Modelli con le covariate fini, di complessità crescente:
  M1 Ridge, M2 Random Forest, M3 XGBoost e M4, XGBoost sui residui di M0.
- **Validazione.** Validazione incrociata spazio-temporale a cinque fold
  (blocchi di 8 giorni e di 3 × 3 km, fascia di 500 m, embargo di 24 ore) e
  test esterno su 16 scene parzialmente nuvolose mai usate da alcun modello.
  Metrica: MAE per data. Verdetti con bootstrap a blocchi e correzione di
  Holm, fissati in un [protocollo](models/lst_fusion/PROTOCOLLO_IPOTESI_2.md)
  scritto prima dell'addestramento.
- **SUHI.** È un prodotto derivato:
  `SUHI(x,t) = LST(x,t) − LST_rurale(t)`, dove il riferimento rurale è la
  media pesata per area della LST su terreni agricoli del comune ad almeno
  500 m dall'edificato e tra 230 e 270 m di quota (2,77 km²).

## Risultati

| Modello | MAE per data, validazione incrociata | MAE per data, test esterno |
| --- | ---: | ---: |
| M0 Calibrazione (ipotesi 1) | 3,32 °C | 3,84 °C |
| **M1 Ridge (ipotesi 2, modello operativo)** | **2,78 °C** | **2,45 °C** |
| M2 Random Forest | 4,47 °C | 4,31 °C |
| M3 XGBoost | 5,38 °C | 4,93 °C |

- **Le covariate migliorano la stima** (M1 contro M0: conferma, sia nella
  validazione incrociata sia nel test esterno).
- **La non linearità dei modelli ad alberi la peggiora** (M2 e M3 contro M1:
  smentita). Gli alberi descrivono bene la struttura spaziale della scena ma
  sbagliano il livello termico della giornata, che apprendono da predittori
  costanti entro la data.
- Le mappe di M1 portano da 33 a **205** i giorni con una mappa della LST a
  100 m nel periodo di studio.

Tabelle complete, analisi degli errori, interpretazione e limiti sono nella
tesi e in [models/](models/README.md).

## Dati

| Dato | Ruolo | Risoluzione | Licenza |
| --- | --- | --- | --- |
| Landsat 8/9 C2 L2 ST | Target (LST) | 30 m (termico 100 m) | USGS, pubblico dominio |
| Sentinel-3 SLSTR L2 LST | Ingresso termico | circa 1 km | Copernicus, libera |
| Sentinel-2 L2A | Bande e indici spettrali | 10/20 m | Copernicus, libera |
| ESA WorldCover 2021 v200 | Copertura del suolo, riferimento rurale | 10 m | CC BY 4.0 |
| DTM Regione Toscana | Quota, pendenza, esposizione | 10 m | CC BY 3.0 IT |
| Confine comunale ISTAT | Area di studio e griglia | vettoriale | CC BY 4.0 |
| ISPRA consumo di suolo; DSM 2021 Regione Toscana | Solo analisi esplorative | 10 m; 1 m | CC BY 4.0 IT; CC BY 4.0 |
| Stazioni ITIS, SkyTel, AirQino, SIR | Solo analisi esplorative e Web GIS | puntuale | condizioni dei fornitori |

Le stazioni misurano la temperatura dell'aria, una grandezza diversa dalla
LST: non sono ingressi del modello principale. Per le loro dimensioni i dati
originali non sono inclusi nel repository.

## Architettura

```text
consegne satellitari, esportazioni meteo,     PostgreSQL + PostGIS
progetto QGIS dell'area di studio   ── importers/ ──►  (provenienza, CRS,
                                                       unità dichiarate)
                                                              │
                                    models/ (dataset, addestramento, validazione,
                                    mappe esportate in data/reports/)
                                                              │
                                    backend/ (API FastAPI di sola lettura)
                                                              │
                                    frontend/ (Web GIS React + OpenLayers)
```

Il database è l'unica fonte dei modelli e della piattaforma. Le mappe dei
modelli sono file prodotti una volta, con verifica SHA-256, e il Web GIS li
mostra senza eseguire inferenza.

## Organizzazione del repository

| Cartella | Contenuto |
| --- | --- |
| [database/](database/README.md) | Schema PostgreSQL/PostGIS (`database/init/`), osservazioni meteorologiche e satellitari, riferimenti territoriali |
| [importers/](importers/README.md) | Importazione delle esportazioni MeteoHub (SIR), delle consegne Sentinel-2, Landsat e Sentinel-3 e dei riferimenti QGIS |
| [audits/](audits/README.md) | Verifiche riproducibili in sola lettura sui dati del database |
| [models/](models/README.md) | Modelli della tesi: `lst_fusion/` (ipotesi 1 e 2, modello principale), `ab/` e `direct/` (analisi esplorative della SUHI), pacchetti di figure e tabelle |
| [backend/](backend/README.md) | API FastAPI di sola lettura: osservazioni meteorologiche, confini comunali, raccolte di mappe |
| [frontend/](frontend/README.md) | Web GIS React + TypeScript + OpenLayers |
| `docker-compose.yaml` | Servizio PostGIS di sviluppo con volume persistente |
| `AGENTS.md` | Regole per chi contribuisce al progetto, anche tramite agenti AI |

## Avvio rapido

Requisiti: Docker, Python 3.11, Node.js ≥ 20.19 e npm 10+.

```bash
make setup                                # backend virtualenv and backend/.env
make dev                                  # PostGIS + FastAPI on http://127.0.0.1:8000
cd frontend && npm install && npm run dev # Web GIS on http://localhost:5173
```

Un volume dati nuovo inizializza solo lo schema e i cataloghi: le osservazioni
si caricano con gli [importer](importers/README.md). Le mappe termiche del Web
GIS richiedono le cartelle dei run indicate in `backend/.env`
(`UHAI_LST_MAPS_DIR`, `UHAI_SUHI_MAPS_DIR`).

Per rieseguire tutti i modelli della tesi, nell'ambiente `models/.venv`:

```bash
UHAI_PROJECT_DIR="/percorso/del/progetto/QGIS/Arezzo" sh models/run_all.sh <tag>
```

Dettagli in [models/README.md](models/README.md).

## Principi

- **LST e temperatura dell'aria sono grandezze diverse**, e una mappa di LST
  non è di per sé una mappa dell'isola di calore: la SUHI richiede un
  riferimento rurale dichiarato.
- **Dati osservati, derivati, stime dei modelli e spiegazioni** sono distinti
  nel codice, nell'API e nell'interfaccia.
- **Nessuna imputazione**: dove manca un ingresso obbligatorio non viene
  prodotta alcuna stima.
- **Provenienza e riproducibilità**: ogni importazione è atomica e conserva
  file, hash e sistema di riferimento; ogni esecuzione dei modelli scrive in
  una cartella nuova con codice, parametri, versioni delle librerie e hash.

## Limiti e roadmap

I risultati derivano da un solo anno di dati e da una sola città, con l'inverno
poco rappresentato; le mappe sono stime retrospettive, non previsioni in tempo
reale, e la SUHI dipende dalla definizione del riferimento rurale. La verifica
su un secondo anno di dati e l'applicazione ad altre aree sono i passi naturali
successivi, insieme agli sviluppi applicativi discussi nella tesi.

## Attribuzioni

Landsat: dati USGS di pubblico dominio. Sentinel-2 e Sentinel-3: «Contains
modified Copernicus Sentinel data 2025–2026». ESA WorldCover 2021 v200:
© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data
(2021) processed by ESA WorldCover consortium, CC BY 4.0. DTM e DSM 2021:
Regione Toscana. Carta del consumo di suolo: ISPRA, CC BY 4.0 IT. Confini
amministrativi: ISTAT, CC BY 4.0. Stazioni meteorologiche: reti ITIS, SkyTel,
AirQino e SIR, secondo le condizioni dei fornitori. Mappa di base:
© [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.
