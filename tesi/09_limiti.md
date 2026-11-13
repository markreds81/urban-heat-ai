# 9. Limiti e sviluppi

## 9.1 Limiti

**Un solo anno di dati, e poche date.** Tutti i risultati vengono da un anno, da ottobre 2025 a ottobre 2026. La coorte conta 33 date limpide, 30 delle quali tra aprile e ottobre; l'inverno è rappresentato da una sola data. Il test esterno usa scene mai viste dai modelli, ma dello stesso anno, e solo quattro sono invernali. Le conclusioni valgono soprattutto per la LST diurna della stagione calda, all'ora dei passaggi satellitari; per l'inverno sono indicazioni, non verifiche.

**Date già note.** Le 33 date della coorte erano già state usate nelle analisi esplorative prima di scrivere il protocollo dell'ipotesi 2. Il protocollo impedisce di adattare le scelte ai risultati, ma non rende quelle date nuove: la validazione incrociata è una verifica a regole fissate su dati già esaminati. Anche il test esterno è stato aggiunto dopo aver visto i verdetti della validazione, pur con regole identiche e registrate prima di leggerne i valori (paragrafo 3.3).

**Sentinel-3 senza impronta.** La consegna fornisce solo i centri dei pixel, ritagliati sul confine comunale. Il supporto di ciascun pixel è approssimato con una partizione di Voronoi, e lungo il confine le celle ricevono solo valori di centri interni. Un'impronta reale permetterebbe una calibrazione più accurata.

**Stima retrospettiva.** La finestra di ±60 minuti per Sentinel-3 e il composito Sentinel-2 di ±15 giorni comprendono dati successivi alla scena. Il prodotto è quindi una ricostruzione a posteriori, non utilizzabile in tempo reale senza cambiare queste regole e ripetere la verifica.

**Etichette imperfette.** La LST Landsat, usata come verità, ha una propria incertezza: il filtro a 3 K la limita, non la elimina. Nelle scene nuvolose i pixel vicini alle nubi possono essere contaminati anche quando i flag di qualità li indicano come limpidi; l'errore di M1 non mostra questo effetto, ma con 16 scene non lo si può escludere.

**Scelte di modello non ottimizzate.** Gli iperparametri sono fissati a priori, e i predittori sono quelli costruiti per le analisi esplorative. Altre configurazioni potrebbero dare risultati diversi, in particolare per i modelli ad alberi: la smentita riguarda gli alberi così come sono stati specificati, con predittori costanti entro la data, non ogni possibile modello non lineare.

**Risultati non spiegati.** Due osservazioni restano aperte. Sulle sole celle urbane la LST Sentinel-3 non calibrata ha un errore minore di M1 (2,68 contro 2,88 °C), pur essendo molto peggiore sull'intero comune. Nelle scene nuvolose M1 sovrastima in media di 1,17 °C. Nessuna delle due era prevista dal protocollo, e non le ho approfondite.

**La SUHI dipende dal riferimento.** Il segno della SUHI estiva dipende da come si definisce il riferimento rurale: con i campi coltivati è vicina allo zero o negativa, con l'intero territorio non urbano fortemente positiva (paragrafo 7.3). Il riferimento adottato è una scelta motivata, non l'unica possibile. Inoltre il modello migliore per la LST (M1) non è il migliore per la SUHI ricavata (paragrafo 5.4): le mappe pubblicate (capitolo 8) usano comunque M1 per entrambe, per restare dentro le regole già verificate, e la SUHI stimata ne risente.

**Mappe con una grana residua.** Le mappe di M1 conservano, soprattutto in pianura, una tendenza a blocchi di poche celle: un residuo della griglia di Sentinel-3 che il modello lineare non elimina (figura 7). È un limite visibile del prodotto pubblicato, non solo delle metriche aggregate.

**Interpretazione e generalizzazione.** I valori SHAP descrivono associazioni apprese dal modello, non effetti causali, e l'interpretazione principale riguarda un modello smentito (XGBoost); il modello operativo M1 non è stato interpretato. Tutti i modelli sono addestrati e verificati solo su Arezzo: la trasferibilità ad altre città non è dimostrata.

## 9.2 Sviluppi

**Un secondo anno di dati come test indipendente.** È lo sviluppo più importante. Applicare gli stessi modelli, senza modifiche, a un anno di scene mai viste darebbe la prima verifica davvero indipendente dei risultati, comprese le stagioni oggi poco rappresentate. Il protocollo e la pipeline esistenti lo rendono possibile senza nuove scelte.

**Un modello che separi livello e struttura.** I capitoli 6 e 7 indicano, da due direzioni diverse, la stessa idea: un modello lineare per il livello termico della giornata, guidato da Sentinel-3, e un modello ad alberi per la struttura spaziale all'interno della scena, senza predittori che identifichino la data. È un'ipotesi nata dai risultati: va formulata in un nuovo protocollo, registrata prima dell'esecuzione e presentata come esplorativa finché non viene verificata su dati nuovi, come il secondo anno.

**Analisi complementari a basso costo.** Alcune analisi richiedono solo i dati e i modelli esistenti: l'interpretazione di M1 tramite i coefficienti standardizzati; lo studio del comportamento di Sentinel-3 sulle celle urbane; il confronto qualitativo tra le anomalie di temperatura dell'aria delle stazioni AirQino e le mappe di LST stimate, tenendo distinte le due grandezze; l'uso delle precipitazioni della rete SIR per spiegare giornate come il 4 giugno 2026.

**Trasferimento ad altre città.** Per Sigeo il valore del lavoro sta soprattutto nel metodo: la pipeline, il protocollo e la validazione non dipendono da Arezzo. Applicarli a un'altra città, con i propri dati e un proprio riferimento rurale, sarebbe il modo più diretto per verificare se i risultati, e in particolare la scorciatoia legata alla data, si ripresentano.
