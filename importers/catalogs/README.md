# Sottoinsieme della WMO BUFR Edition 4 Table B

`wmo-bufr-table-b.json` è il catalogo dell'importer, separato dal parsing e
dal codice SQL. Contiene solo i sette descrittori di misura presenti
nell'esportazione MeteoHub attuale. È un'istantanea verificata del **WMO Codes
Registry**, recuperata il 2026-09-28: non è una tabella BUFR completa e non
dichiara la versione della master table BUFR del file sorgente (che il JSONL
non riporta).

| MeteoHub | FXY | Grandezza WMO | Codice dell'unità memorizzata |
| --- | --- | --- | --- |
| B10004 | 010004 | Pressure | Pa |
| B11001 | 011001 | Wind direction | degree true |
| B11002 | 011002 | Wind speed | m/s |
| B12101 | 012101 | Temperature/air temperature | K |
| B13003 | 013003 | Relative humidity | % |
| B13011 | 013011 | Total precipitation/total water equivalent | kg m-2 |
| B13012 | 013012 | Depth of fresh snow | m |

Ogni descrittore ha l'URL `source` esatto del registro e il riferimento
all'unità. Ogni unità ha un URI WMO e un nome; i codici usano la notazione del
registro quando disponibile. `degree true` mantiene l'etichetta e l'URI
dell'unità del descrittore nel registro. Qui la WMO definisce le precipitazioni
in kg m-2 e l'altezza della neve fresca in m: nessuna delle due viene
rietichettata silenziosamente in mm. Temperatura e pressione sono
rispettivamente in K e Pa.

Fonti autorevoli:

- [Registro della Table B](https://codes.wmo.int/bufr4/b)
- [Temperatura](https://codes.wmo.int/bufr4/b/12/101)
- [Pressione](https://codes.wmo.int/bufr4/b/10/004)
- [Direzione del vento](https://codes.wmo.int/bufr4/b/11/001)
- [Velocità del vento](https://codes.wmo.int/bufr4/b/11/002)
- [Umidità relativa](https://codes.wmo.int/bufr4/b/13/003)
- [Precipitazioni](https://codes.wmo.int/bufr4/b/13/011)
- [Neve fresca](https://codes.wmo.int/bufr4/b/13/012)

Il registro offre formati leggibili da macchina, per esempio l'URL di un
descrittore con `?_format=ttl`. Un futuro programma di aggiornamento del
catalogo potrebbe scaricare i descrittori selezionati, validarli e produrre lo
stesso schema JSON, senza riscrivere il parser o la memorizzazione delle
osservazioni. Lo scaricamento automatico non è implementato e l'importazione
non richiede mai l'accesso a internet. La ricevuta registra lo SHA-256 esatto
del catalogo e la data di recupero usati, per la riproducibilità. Conservare la
versione del catalogo insieme alle ricevute di importazione e ai file sorgente
invariati.

Per estendere il catalogo: verificare il descrittore nel registro,
aggiungere o riusare la sua unità, aggiungere la voce FXY/nome/sorgente
corrispondente, aggiornare la data di revisione, esaminare le differenze ed
eseguire i test. `--catalog /path/to/catalog.json` seleziona un'altra
istantanea verificata. Vengono inserite solo le unità delle variabili
effettivamente importate o già presenti. I codici sconosciuti, compresi i
descrittori di misura con valore nullo, generano un errore esplicito. Nessun
ripiego automatico deduce un'unità dai valori numerici.

Scala e valore di riferimento BUFR descrivono la codifica binaria. Il JSON
MeteoHub contiene valori numerici già decodificati: l'importer non applica né
quelle trasformazioni di codifica né conversioni di unità. Per esempio, 305.35
resta 305.35 K.

Il contenuto del registro è attribuito al WMO Codes Registry; le sue pagine
indicano che si applica la
[Open Government Licence](https://www.nationalarchives.gov.uk/doc/open-government-licence/)
salvo diversa indicazione. Questo non stabilisce la licenza del dataset
MeteoHub, che va conservata separatamente.
