# Post-correzione OCR dell'italiano storico

Sistema modulare e interpretabile per correggere il testo prodotto dall'OCR (Tesseract) su stampe italiane dell'Ottocento e dei secoli precedenti. Il sistema non modernizza la grafia: corregge solo gli errori dell'OCR che possono essere spiegati da una confusione nota tra caratteri, e ogni intervento viene registrato insieme alla regola che lo ha prodotto.

Il progetto è la tesi triennale in Informatica "Algoritmi di post correzione su un OCR nel dominio dei beni culturali", Università di Bari (Uniba), relatore Prof. Pierpaolo Basile, A.A. 2025-2026.

## Idea di fondo

La pipeline è divisa in sei moduli, ciascuno eseguibile e misurabile da solo:

| Modulo | Script | Compito |
|---|---|---|
| 1 | `pipeline/matrice.py` | Matrice di confusione dei caratteri, con costi stimati dal gold delle opere di training |
| 2 | `pipeline/lessico.py` | Lessico storico e modello di bigrammi |
| 3 | `pipeline/segmenta.py` | Ricomposizione delle parole spezzate o fuse, con programmazione dinamica |
| 4 | `pipeline/rileva.py` | Classificazione dei token sospetti (a rischio, assente, rara, attestata, ...) |
| 5 | `pipeline/candidati.py` | Generazione dei candidati di correzione applicando le confusioni a ritroso |
| 6 | `pipeline/correggi.py` | Decisione: applica il candidato solo se la regola della classe è soddisfatta |

Una parola viene modificata solo se non è attestata nel lessico, o è molto rara, **e** una confusione OCR documentata la collega alla forma corretta.

## Corpus

Il corpus è costruito su Wikisource e comprende 741 pagine annotate. Le opere sono divise in tre ruoli:

| ID | Autore | Titolo | Ruolo |
|---|---|---|---|
| bruno1585 | Giordano Bruno | Cabala del cavallo Pegaseo | sviluppo (dev) |
| beccaria1764 | Cesare Beccaria | Dei delitti e delle pene | addestramento (train) |
| foscolo1802 | Ugo Foscolo | Ultime lettere di Jacopo Ortis | addestramento (train) |
| mazzini1860 | Giuseppe Mazzini | Dei doveri dell'uomo | addestramento (train) |
| bettoni1808 | Nicolò Bettoni | Lettere sulla Alceste seconda | test |
| redi1668 | Francesco Redi | Esperienze intorno alla generazione degl'insetti | test |

Il lessico è costruito anche con cinque opere aggiuntive usate solo come trascrizione di riferimento (Castiglione, d'Azeglio, Utopia e Città del Sole, Pellico, Manzoni).

Le opere di test sono bloccate dal codice: possono essere usate solo con l'opzione `--test`, e il loro hash viene verificato prima di ogni calcolo.

## Risultati

Misura: CER (Character Error Rate), più basso è meglio. Sulle opere di test:

| Opera | OCR senza correzione | Pipeline | Dizionario moderno (baseline) |
|---|---|---|---|
| bettoni1808 | 0,052 | 0,045 | 0,058 |
| redi1668 | 0,091 | 0,089 | 0,102 |

Sull'opera di sviluppo bruno1585 la pipeline passa da 0,066 a 0,057. Nella cross-validation sulle tre opere di training la riduzione del CER va dall'8% al 13% circa. La quota di forme storiche corrette modificate dalla pipeline resta sotto lo 0,5%, mentre il correttore basato sul dizionario moderno ne modifica tra un quarto e oltre la metà.

Il limite principale emerge con redi1668: il miglioramento è minimo, perché i caratteri di quella stampa differiscono da quelli delle opere di addestramento (la s lunga viene letta come l e la correzione produce forme errate). Il sistema funziona bene su stampe simili a quelle usate per costruire le risorse e meno su tipografie molto diverse. Il dettaglio è nel capitolo 4 della tesi.

## Struttura del repository

```
src/
  config.py              impostazioni comuni (variabili d'ambiente RISORSE, ESCLUDI, OUT)
  valuta.py              normalizzazione e metriche (CER, WER, sovra-correzione, P/R/F1)
  preprocessing/         da DjVu e Wikisource a testo OCR e gold, controllo di qualità
  pipeline/              moduli 1-6
  eval/                  baseline con dizionario e confronto statistico (bootstrap appaiato)
risorse/                 risorse costruite sul training (JSON): confusioni, bigrammi, forme, lessico, segni
risultati/prf/           risultati delle valutazioni (CSV)
catalogo.csv             informazioni bibliografiche delle opere
scarti.csv               pagine escluse dal corpus, con la motivazione
```

## Requisiti

- Linux o WSL2 su Windows
- Python 3 (sviluppato con Python 3.14)
- Tesseract 5.5.0 con il modello storico `ita_old`
- DjVuLibre (per convertire i file DjVu in immagini)

Installazione su Ubuntu:

```bash
sudo apt install tesseract-ocr tesseract-ocr-ita-old djvulibre-bin python3-venv
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Per ripetere esattamente i risultati conviene bloccare le versioni dei pacchetti apt (`sudo apt-mark hold tesseract-ocr tesseract-ocr-ita-old`), perché il modello `ita_old` cambia con la versione.

## Uso

Tutti i comandi si lanciano dalla cartella principale del progetto. Le cartelle di dati (`gold/`, `ocr/`, `img/`, `sorgenti/`, `out/`) non sono incluse nel repository e vengono create dagli script.

Ricostruzione dei dati (solo se si vuole rigenerare il corpus):

```bash
python3 src/preprocessing/gold_extract.py          # scarica il wikitesto da Wikisource
python3 src/preprocessing/pulisci_gold.py ID       # produce il gold
python3 src/preprocessing/ocr_opera.py ID          # OCR di sorgenti/ID.djvu
python3 src/preprocessing/report.py ID --da-controllare
```

Costruzione delle risorse sul training:

```bash
python3 src/pipeline/matrice.py
python3 src/pipeline/lessico.py
```

Correzione di un'opera (anche senza gold):

```bash
python3 src/pipeline/segmenta.py ID
python3 src/pipeline/rileva.py ID
python3 src/pipeline/correggi.py ID
```

Valutazione:

```bash
python3 src/valuta.py bruno1585                      # OCR senza correzione
python3 src/valuta.py bruno1585 --sistema corr       # pipeline
python3 src/eval/confronta.py bruno1585 ocr corr     # differenza di CER con intervallo di confidenza
python3 src/eval/baseline_diz.py --crea-dizionario   # dizionario per la baseline, una sola volta
```

Le opere di test richiedono l'opzione `--test` e il gold, che non è incluso (vedi sotto).

## Dati non inclusi

Il repository non contiene le scansioni, né il gold, né l'OCR delle opere. Il gold è il testo di Wikisource, soggetto alla licenza CC BY-SA 4.0 di Wikisource; le scansioni provengono dai DjVu delle pagine indice di Wikisource. Per rigenerarli si usano gli script della cartella `preprocessing/`. I file `risorse/` e `risultati/` sono inclusi, quindi si può ispezionare il sistema senza rigenerare i dati.

## Riproducibilità

- Seme casuale fisso (42) per il bootstrap, 1000 ricampionamenti.
- Risorse e risultati corrispondono a una versione congelata di codice e risorse, registrata con impronte SHA-256.
- Le scelte di progetto sono state fatte solo sull'opera di sviluppo e sulla cross-validation; il test è stato usato una sola volta.

Il codice è pubblicato come materiale della tesi.

## Autore

Dario Ungaro, laureato in Informatica, Università di Bari.
