# Protocollo sperimentale — Ipotesi 2: stima della LST a 100 m da Sentinel-3 e covariate

**Stato: APPROVATO dal maintainer il 12 novembre 2026**, prima di qualsiasi
esecuzione. La versione approvata è registrata in un commit prima di eseguire
la fase 0. Il commit dimostra che domanda, procedura e regole di
decisione sono state fissate prima dei risultati. Ogni modifica successiva va
fatta in un nuovo commit, con la motivazione, e dichiarata nella tesi.

Le quattro scelte aperte della bozza (coorte, finestra Sentinel-3, regola di
prosecuzione, registrazione in un commit) sono state confermate dal maintainer
come proposte.

## 1. Origine

- La domanda e l'impianto vengono dal documento del Vault
  `Analisi ipotesi modello.md`, sezione "Confronto tra le ipotesi di modello e
  approccio complementare", concordato con i responsabili Sigeo prima che i
  dati attuali fossero disponibili.
- Il 12 novembre 2026 il maintainer ha revocato il rifiuto della stima LST
  dell'8 novembre e adottato quella proposta (AGENTS.md).
- Il codice della LST v1 cancellata non viene ripristinato: l'implementazione
  riparte da questo protocollo.
- Analisi già eseguite sulle stesse date: modello SUHI diretto
  (`suhi-model-20261108`) e modello A + B (`suhi-*-20261110-run02`). Sono
  analisi esplorative. Le 33 date del paragrafo 3 sono quindi **già state
  esaminate**: l'esperimento è una verifica a protocollo fissato, non una prova
  su dati mai visti. La tesi lo dichiara.

## 2. Domanda di ricerca e ipotesi

Domanda (dal documento, invariata):

> In quale misura le covariate territoriali e un modello ML migliorano,
> rispetto a una semplice calibrazione intersensore, la stima della LST a scala
> fine in date non utilizzate per l'addestramento nell'area di Arezzo?

Si scompone in due domande verificabili:

- **Q1 — valore delle covariate.** Un modello lineare con LST Sentinel-3 e
  covariate fini stima la LST Landsat a 100 m meglio della sola calibrazione
  Sentinel-3 → Landsat?
- **Q2 — valore della non linearità.** Un modello ad alberi con le stesse
  informazioni fa meglio del modello lineare?

Prodotto secondario, non oggetto delle regole di decisione: la SUHI ricavata
dalla LST stimata con il riferimento rurale adottato.

## 3. Dati

- **Target.** LST Landsat 8/9 C2 L2 alla cella da 100 m (EPSG:32632), con le
  stesse regole di etichetta del modello A (componente spaziale della
  scomposizione A + B, analisi esplorativa, codice in `models/ab/`): pixel QA chiari, incertezza ≤3 K,
  supporto ≥80% della cella. Nessuna nuova soglia.
- **Coorte principale.** Le 33 scene con almeno
  l'80% delle celle comunali valide, già usate da A + B. Motivo: regole di
  qualità invariate e SUHI ricavabile su ogni data. Analisi secondaria: tutte le scene con almeno una cella valida e Sentinel-3
  disponibile.
- **LST Sentinel-3 SLSTR** (`uhai.sentinel3_observation`), centri nativi in
  EPSG:4326, trasformati esplicitamente in EPSG:32632. Regola di qualità
  (applicata in `models/lst_fusion/fusion_phase0.py`):
  `surface_temperature` non nulla, `flag_land`, e nessuno tra `flag_ocean`,
  `flag_inland_water`, `flag_unfilled`, `flag_cosmetic`, `flag_duplicate`,
  `flag_twilight`, `flag_snow`, `flag_summary_cloud`,
  `flag_summary_pointing`; incertezza ≤3 K.
- **Covariate fini.** I 28 predittori del modello A (terreno, copertura del
  suolo, geometria solare, indici Sentinel-2 dal composito ±15 giorni,
  contesto a 300/900 m), senza modifiche. Nessun indice ricavato dalla scena
  Landsat da stimare.
- **Esclusioni.** Nessuna temperatura Landsat, nessun riferimento rurale,
  nessuna temperatura dell'aria tra gli ingressi. Nessuna imputazione: una
  cella senza un ingresso non riceve stima.

## 4. Assegnazione di Sentinel-3 alle celle

I pixel SLSTR hanno solo il centro, senza impronta al suolo. Regole:

1. **Finestra temporale.** Granuli diurni validi con
   `row_reference_at` entro ±60 minuti dall'acquisizione Landsat. La stima è
   retrospettiva, come il composito Sentinel-2. L'alternativa scartata (solo
   granuli precedenti, come nel modello diretto) è più realistica per un uso
   operativo ma riduce le date; la tesi lo dichiara come limite.
2. Se più granuli rispettano la finestra, si usa quello più vicino nel tempo.
3. **Cella fine → pixel grossolano.** A ogni cella da 100 m si assegna il
   centro SLSTR valido più vicino del granulo scelto, entro 1.500 m (stessa
   distanza del modello diretto). Oltre 1.500 m la cella resta senza valore.
4. **Supporto grossolano.** L'insieme delle celle assegnate allo stesso centro
   è il supporto di quel pixel: una partizione di Voronoi, dichiarata come
   approssimazione dell'impronta reale.
5. Ingressi derivati da Sentinel-3: `s3_lst` (°C), distanza dal centro (m) e
   scarto temporale (s).

## 5. Fase 0 — verifica di fattibilità (prima di ogni addestramento)

Si producono solo conteggi, senza addestrare nulla:

- date della coorte con almeno un granulo valido nella finestra;
- per ogni data, frazione delle celle comunali con `s3_lst` assegnato;
- numero di centri distinti per data e distribuzione delle distanze.

**Regola di prosecuzione.** Si procede se almeno 20
date hanno `s3_lst` su almeno l'80% delle celle comunali. Altrimenti ci si
ferma e si riporta il risultato al maintainer, che decide se allargare la
finestra temporale, cambiare coorte o abbandonare l'ipotesi.

## 6. Modelli (scala fissata a priori)

| Codice | Modello | Ingressi |
|---|---|---|
| M0 | Calibrazione intersensore (ipotesi 1): media Landsat sul supporto = α + β · `s3_lst`, stimata in addestramento; ogni cella riceve la previsione del suo supporto | `s3_lst` |
| M1 | Ridge (alpha 1, predittori standardizzati) | `s3_lst` + 28 covariate |
| M2 | Random Forest (iperparametri del modello A) | come M1 |
| M3 | XGBoost (iperparametri del modello A) | come M1 |
| M4 (secondario) | XGBoost sui residui di M0, sommati a M0 (variante prevista dal documento) | come M1 |

Controlli di plausibilità, non oggetto di decisione: `s3_lst` grezza come
stima, e la media di addestramento.

Iperparametri invariati rispetto al modello A, senza ottimizzazione: Random
Forest 200 alberi, foglia minima 20, `max_features` 0,33, `max_samples` 0,3;
XGBoost 600 iterazioni, passo 0,05, profondità 6, `min_child_weight` 20,
sottocampionamento 0,8 di righe e colonne, `reg_lambda` 1. Ogni data ha lo
stesso peso totale; al massimo 20.000 celle per data in addestramento, con
seme fisso. La standardizzazione è stimata solo sui dati di addestramento del
fold.

## 7. Validazione

Identica al modello A:

- 5 fold diagonali, blocchi temporali di 8 giorni e spaziali di 3 × 3 km;
- assegnazione deterministica tramite ordinamento SHA-256 con lo stesso seme;
- test del fold k: righe con fold temporale = k e fold spaziale = k;
- addestramento: esclude tutto il fold temporale k, le celle entro 500 m dai
  blocchi spaziali di test e le acquisizioni entro 24 ore da una data di test.

Poiché si esclude tutto il fold temporale, nessun valore Sentinel-3 della data
di test è visto in addestramento. M0 è stimato con gli stessi fold.

## 8. Metriche e regole di decisione

**Metrica principale:** MAE per data della LST sulle righe di test (media dei
MAE delle singole date).

**Confronti principali (tre, fissati ora):**

| Confronto | Domanda |
|---|---|
| M1 contro M0 | Q1 |
| M2 contro M1 | Q2 |
| M3 contro M1 | Q2 |

Per ciascun confronto: differenza del MAE per data, con intervallo di
confidenza ottenuto con bootstrap a blocchi di 8 giorni (10.000 ricampionamenti,
seme fisso). Correzione di Holm–Bonferroni sui tre confronti, livello
complessivo 5%.

| Esito | Condizione | Lettura |
|---|---|---|
| Conferma | intervallo corretto tutto a favore del modello più complesso | il modello aggiunge valore |
| Non conclusivo | intervallo corretto che contiene lo zero | nessuna differenza dimostrata con 33 date |
| Smentita | intervallo corretto tutto a favore del modello più semplice | il modello più complesso peggiora |

Ogni esito viene riportato così com'è. Un esito "non conclusivo" o una smentita
sono risultati validi, come il documento iniziale prevede.

**Metriche secondarie** (descrittive, senza regole di decisione):

- RMSE, bias, R² complessivo e R² mediano per data;
- MAE sulle celle del poligono urbano e per classe di copertura;
- MAE per data, per stagione e sul caso del 4 giugno 2026;
- M4 contro M3;
- SUHI ricavata: per ogni data di test, LST stimata su tutte le celle con il
  modello del fold, meno la media pesata per area della LST stimata sul
  riferimento rurale adottato; confronto con la SUHI osservata sulle righe di
  test. Solo le righe diagonali sono spazialmente indipendenti, e va detto.

## 9. Interpretazione

TreeSHAP sul modello XGBoost finale e importanza per permutazione entro data,
come nel modello A, con gli stessi sette gruppi più un gruppo `sentinel3`.
Sono associazioni descritte dal modello, non effetti causali.

## 10. Riproducibilità e perimetro

- Ogni esecuzione scrive in una nuova cartella `data/reports/`, con manifest,
  hash degli ingressi, copia del codice e di questo protocollo.
- Il database è solo letto; nessuna tabella viene modificata.
- Le stazioni meteorologiche non entrano nell'esperimento. Un riscontro
  qualitativo con AirQino è uno sviluppo separato.
- Fuori perimetro: modello LST → temperatura dell'aria, kriging, multi-city,
  reti neurali, ottimizzazione degli iperparametri.
- Le stime su date con solo Sentinel-3 si possono produrre dopo la
  valutazione, etichettate come uscita di modello non validata su quelle date.

## 11. Che cosa cambia nella tesi

- La domanda di ricerca è quella del paragrafo 2, dichiarata come formulata
  prima dei dati.
- Modello diretto e A + B sono presentati come analisi esplorative precedenti.
- L'esito del paragrafo 8 determina le affermazioni principali, qualunque esso
  sia.

## 12. Chiarimenti di implementazione — 12 novembre 2026, prima dell'addestramento

Scritti dopo la fase 0 (che contiene solo conteggi di copertura) e prima di
qualsiasi addestramento o punteggio. Non cambiano domanda, coorte, modelli,
validazione né regole di decisione; precisano punti che il testo lasciava
ambigui.

1. **Ingressi di M1–M4.** Il paragrafo 4 elenca tre ingressi derivati da
   Sentinel-3 (`s3_lst`, distanza dal centro `s3_distance`, scarto temporale
   `s3_offset_s`); la tabella del paragrafo 6 li abbrevia in "`s3_lst` + 28
   covariate". Vale il paragrafo 4: M1–M4 usano i tre ingressi Sentinel-3 più
   le 28 covariate. M0 usa solo `s3_lst`. L'incertezza SLSTR è conservata come
   provenienza, non come predittore.
2. **Fold identici al modello A.** Fold temporali e spaziali sono assegnati
   sull'intero dataset del modello A, con la stessa origine temporale e lo
   stesso seme, prima di scartare le righe senza `s3_lst`.
3. **M0.** In ogni fold, la media Landsat di ciascun supporto (data, centro
   SLSTR) è calcolata su tutte le righe di addestramento del fold, prima del
   sottocampionamento; la regressione α + β · `s3_lst` è stimata con minimi
   quadrati pesati, con peso totale uguale per data.
4. **Bootstrap e Holm.** 10.000 ricampionamenti dei blocchi di 8 giorni, seme
   20261110. Per ogni confronto, Δ = MAE per data del modello più semplice
   meno quello del più complesso (Δ > 0 favorisce il più complesso); p-value
   bilaterale bootstrap = 2 · min(P(Δ* ≤ 0), P(Δ* ≥ 0)), con minimo 1/10.000.
   Correzione di Holm a passi discendenti sui tre confronti principali,
   livello complessivo 0,05: l'intervallo riportato per ciascun confronto ha
   il livello corrispondente al suo passo (1 − 0,05/3, 1 − 0,05/2, 1 − 0,05).
   Conferma se il confronto è significativo e Δ > 0, smentita se è
   significativo e Δ < 0, altrimenti non conclusivo.
5. **SUHI ricavata.** Per ogni data, la LST è stimata su tutte le celle
   etichettate con `s3_lst` dal modello del fold che esclude quella data.
   Riferimento rurale stimato = media della LST stimata pesata per l'area di
   intersezione di ciascuna cella da 100 m con `uhai.suhi_rural_reference`
   (trasformato esplicitamente da EPSG:3003 a EPSG:32632). La SUHI osservata
   usa invece il riferimento ufficiale (`rural_temperature` del dataset B,
   pixel con purezza ≥80%). I due stimatori del riferimento sono diversi: si
   riporta anche lo scarto tra il riferimento pesato per celle calcolato
   sulla LST osservata e quello ufficiale, per separare l'effetto dello
   stimatore da quello del modello.
6. **Controlli di plausibilità.** "Media di addestramento" = media della LST
   di addestramento con peso uguale per data.
7. **Permutazione.** Gruppo `sentinel3` = `s3_lst`, `s3_distance`,
   `s3_offset_s`, aggiunto ai sette gruppi del modello A; permutazione entro
   data sui modelli M2 e M3.

## 13. Aggiunta — obiettivo del prodotto e test esterno, 12 novembre 2026

Scritta dopo l'esito del paragrafo 8 (run `lst-fusion-model-20261112`) e dopo
il conteggio dei giorni mappabili (`lst-fusion-mappable-days-20261112`, solo
coperture), **prima** di leggere qualsiasi valore delle scene di test qui
definite. I verdetti del paragrafo 8 restano invariati.

**Obiettivo.** Il maintainer conferma come obiettivo principale la produzione
di mappe di LST e SUHI nei giorni senza Landsat utilizzabile (179 giorni con
Sentinel-3 su ≥80% delle celle comunali, contro le 33 date della coorte). La
caratterizzazione delle anomalie nelle date osservate (modello A) è un
obiettivo secondario, nato dopo il modello diretto e dichiarato come tale.

**Domanda del test esterno.** I modelli validati sulle 33 date limpide
mantengono le loro prestazioni nei giorni parzialmente nuvolosi, cioè nelle
condizioni d'uso del prodotto?

**Scene di test.** Scene Landsat della consegna escluse dalla coorte per
copertura comunale insufficiente (`insufficient_municipal_coverage`) che:

1. non sono mai state usate da alcun modello: si escludono il 9 novembre 2025
   e il 21 giugno 2026, usati dal modello diretto;
2. hanno un granulo Sentinel-3 secondo le regole del paragrafo 4 (±60 minuti,
   il più vicino nel tempo) che copre almeno l'80% delle celle comunali;
3. distano più di 24 ore da ogni acquisizione della coorte (stesso embargo
   della validazione);
4. hanno almeno 1.000 celle etichettate e complete.

Le scene escluse da ciascuna regola sono elencate nel report. Etichette,
predittori e assegnazione Sentinel-3 seguono esattamente le regole dei
paragrafi 3–4 e 12, senza la soglia dell'80% di copertura Landsat. Nessuna
imputazione.

**Modelli.** M0–M4 e i controlli di plausibilità, addestrati una sola volta
su tutte le righe delle 33 date della coorte con la procedura dei fold
(massimo 20.000 celle per data, peso uguale per data, seme 20261110,
iperparametri invariati). Nessuna modifica dopo questo addestramento.

**Metrica e regole.** Identiche al paragrafo 8 e al paragrafo 12.4: MAE per
data della LST; confronti M1 contro M0, M2 contro M1, M3 contro M1; bootstrap
dei blocchi di 8 giorni delle date di test (stessa origine temporale), 10.000
ricampionamenti, correzione di Holm a 0,05. Gli esiti si riportano qualunque
siano. Se i verdetti differiscono da quelli del paragrafo 8, la tesi riporta
entrambi e li discute.

**Metriche descrittive.** MAE per data di ciascun modello rispetto alla stima
della validazione incrociata; MAE per scena in funzione della copertura
valida (correlazione di Spearman); MAE delle celle entro 300 m da una cella
comunale non valida (possibile contaminazione da nubi) e oltre; MAE per
stagione. La SUHI non è valutata: con meno dell'80% delle celle valide il
riferimento rurale ufficiale non è definito.

**Limiti dichiarati.** Le scene sono state contate e se ne conosce la
copertura, ma nessun valore di temperatura è stato letto. I pixel vicini
alle nubi possono essere contaminati anche se la QA li indica come limpidi.
Due delle scene escluse dalla regola 1 e l'intera consegna appartengono allo
stesso anno: non è un test su un anno indipendente.
