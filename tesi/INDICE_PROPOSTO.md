# Indice proposto — versione 2 (focus Machine Learning)

Titolo invariato: *Urban Heat AI: identificazione e previsione delle isole di
calore urbane mediante Machine Learning e dati geospaziali.*

Filo conduttore: una domanda di ricerca formulata con Sigeo prima di avere i
dati (ipotesi 1), verificata con un protocollo registrato prima
dell'esecuzione, una validazione che impedisce il leakage e un test esterno.
Le analisi nate dopo i risultati (modello diretto, A + B) sono presentate
come esplorative.

## Abstract

## 1. Introduzione
- 1.1 Il problema: mappe termiche urbane nei giorni senza Landsat
- 1.2 LST, temperatura dell'aria e SUHI (definizioni)
- 1.3 Domanda di ricerca e ipotesi (formulate prima dei dati, con Sigeo)
- 1.4 Contributi e struttura della tesi

## 2. Area di studio e dati
- 2.1 Il Comune di Arezzo e la griglia da 100 m
- 2.2 Landsat 8/9 (target), Sentinel-3 SLSTR (ingresso termico), Sentinel-2
- 2.3 Covariate territoriali (WorldCover, DTM; ISPRA e DSM solo ablazioni)
- 2.4 Stazioni meteorologiche: perché restano fuori dal modello
- 2.5 Disponibilità dei dati: 96 scene, 33 limpide, 16 per il test esterno,
  179 giorni mappabili — Tab. 1 dati e fonti

## 3. Infrastruttura dati e riproducibilità
- 3.1 Database PostGIS, importazione e provenienza
- 3.2 Pipeline del modello: run, manifest, hash, test
- 3.3 Protocollo registrato prima dell'esecuzione (cronologia dei commit)
- 3.4 Un errore scoperto dai controlli (righe e colonne Sentinel-2)

## 4. Formulazione del problema e metodo
- 4.1 Il compito di apprendimento e le sue difficoltà
- 4.2 Assegnazione di Sentinel-3 alle celle
- 4.3 Predittori
- 4.4 La scala dei modelli: M0 (calibrazione, ipotesi 2) → M1 Ridge →
  M2 Random Forest, M3 XGBoost → M4 residui
- 4.5 Prevenzione del leakage — Tab. 2
- 4.6 Validazione incrociata spazio-temporale e test esterno
- 4.7 Regole di decisione: bootstrap a blocchi e correzione di Holm
- 4.8 SUHI ricavata e interpretabilità (SHAP, permutazione)

## 5. Risultati
- 5.1 Fase 0: fattibilità
- 5.2 Validazione incrociata: verdetti — Tab. 3, Fig.
- 5.3 Test esterno sulle scene nuvolose — Tab. 4
- 5.4 SUHI ricavata

## 6. Analisi degli errori e interpretazione
- 6.1 Perché gli alberi peggiorano: livello della scena e scorciatoia
  legata alla data (diagnosi a posteriori) — Fig.
- 6.2 Errori per stagione, vicino alle nubi, per copertura del suolo
- 6.3 Che cosa usa il modello (SHAP)

## 7. Analisi esplorative: caratterizzare le anomalie osservate
- 7.1 Il modello diretto e la diagnosi del livello di scena
- 7.2 La scomposizione A + B (Random Forest su A, 1,15 °C) e SHAP:
  la vegetazione del vicinato
- 7.3 Sensibilità al riferimento rurale (il segno della SUHI estiva)
- 7.4 Dati urbanistici ISPRA e DSM: nessun miglioramento

## 8. La piattaforma Web GIS

## 9. Limiti e sviluppi

## 10. Conclusioni

## Bibliografia

## Decisioni aperte prima di scrivere
1. Fonti dei numeri: aggiungere i report dei run `lst-fusion-*` (e AGENTS.md,
   che li riassume) alle fonti autorizzate.
2. Figure dell'ipotesi 1: oggi non esistono. Vanno prodotte da uno script
   riproducibile, come il pacchetto della tesi.
3. Web GIS: oggi mostra le mappe di A + B. Produrre prima le mappe di M1,
   oppure descrivere la piattaforma attuale e mettere le mappe di M1 negli
   sviluppi.
4. I capitoli della versione 1 vengono spostati in `tesi/versione_1/`, non
   cancellati.
