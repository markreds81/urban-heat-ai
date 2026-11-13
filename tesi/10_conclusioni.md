# 10. Conclusioni

Questa tesi è partita da una domanda formulata con Sigeo prima di avere i dati: in quale misura le covariate territoriali e un modello di Machine Learning migliorano, rispetto a una semplice calibrazione tra Sentinel-3 e Landsat, la stima della temperatura della superficie a 100 m in date non usate per l'addestramento.

La risposta ha due parti, entrambe ottenute con regole fissate prima dell'esecuzione e confermate da un test esterno su scene mai usate da alcun modello.

**Le covariate servono.** Un modello lineare che combina la LST di Sentinel-3 con descrittori fini di vegetazione, edificato, acqua e terreno stima la LST meglio della sola calibrazione tra sensori: l'errore medio per data scende da 3,32 a 2,78 °C nella validazione incrociata, e da 3,84 a 2,45 °C nel test esterno sulle scene nuvolose. Il modello regge nelle condizioni d'uso: non peggiora nelle giornate parzialmente nuvolose, né vicino alle nubi, né sulle poche scene invernali disponibili.

**La complessità, da sola, non serve.** Random Forest e XGBoost, con le stesse informazioni, peggiorano la stima in modo netto e ripetibile. L'analisi degli errori ne ha mostrato il motivo: gli alberi descrivono meglio la struttura spaziale di ogni scena, ma imparano il livello termico della giornata da variabili che, costanti entro la data, ne fanno da etichetta. È una scorciatoia che funziona sulle date viste e fallisce su quelle nuove, soprattutto nelle stagioni poco rappresentate. Una validazione che mescolasse le date non l'avrebbe mai rivelata.

Il prodotto che ne deriva ha un valore pratico concreto, e non più solo potenziale: con il modello lineare, le date con una mappa della LST a 100 m pubblicata nella piattaforma passano dalle 33 osservate da Landsat a 205, comprese giornate invernali che altrimenti non avrebbero alcuna mappa.

Dal punto di vista metodologico, il lavoro lascia tre indicazioni che vanno oltre il caso di Arezzo:

1. **La validazione deve imitare l'uso.** Il modello serve per giornate mai viste, e solo una validazione che esclude intere date e intere aree misura questa capacità. È la scelta che ha fatto emergere sia il vantaggio delle covariate sia il difetto degli alberi.
2. **Le regole vanno fissate prima dei risultati.** Con poche date e molte scelte possibili, il protocollo registrato prima dell'esecuzione è ciò che distingue una verifica da una descrizione. Le analisi nate dopo i risultati restano utili, ma vanno dichiarate come esplorative, come ho fatto per il modello diretto e per la scomposizione A + B.
3. **La definizione dell'etichetta pesa più del modello.** Le analisi esplorative hanno mostrato che le zone più calde della città sono quelle povere di vegetazione nel raggio di alcune centinaia di metri, e che i dati urbanistici dedicati non aggiungono informazione a questa scala. Ma hanno mostrato soprattutto che il segno della SUHI estiva cambia con la definizione del riferimento rurale: tra i modelli l'errore varia di pochi decimi di grado, tra i riferimenti la SUHI estiva varia di quasi 8 °C.

Restano limiti precisi: un solo anno di dati, poche date invernali, date di validazione già note, una sola città. Il passo successivo più importante è anche il più semplice: applicare gli stessi modelli, senza modifiche, a un secondo anno di scene.

Per Sigeo, e per me, il risultato principale non è un numero ma un metodo: una pipeline riproducibile che conserva la provenienza dei dati, una validazione progettata contro il leakage, regole di decisione fissate in anticipo e la disponibilità a riportare anche le ipotesi smentite. È un metodo che non dipende da Arezzo, né dalle isole di calore.
