"""Download del wikitesto da Wikisource tramite l'API MediaWiki:
    -pagine scaricate a blocchi di 20,
    -attesa e nuovo tentativo in caso di errore 429,
    -le pagine già scaricate vengono saltate.

Uso:
    impostare in cima al file OPERA, WIKI_NAME e FIRST, LAST (pagine del DjVu)
    python3 src/preprocessing/gold_extract.py
    
scrive gold/OPERA/raw/pNNN.wiki
"""
import time
import requests
from pathlib import Path
import sys

OPERA = "manzoni1820"
WIKI_NAME = "Opere_varie_(Manzoni).djvu"
FIRST, LAST = 201, 287
CHUNK = 20
API = "https://it.wikisource.org/w/api.php"
HEADERS = {"User-Agent": "tesi-OCR-triennale/0.1 (contatto: dario.ungaro003@gmail.com)"}

OUT = Path("gold") / OPERA / "raw"
OUT.mkdir(parents=True, exist_ok=True)

def fetch_batch(numbers, max_tries=5):
    "Scarica più pagine con una sola richiesta. Restituisce {numero: testo oppure None}."
    titles = "|".join(f"Pagina:{WIKI_NAME}/{n}" for n in numbers)
    for attempt in range(1, max_tries + 1):
        r = requests.get(API, params={
            "action": "query",
            "prop": "revisions",
            "rvprop": "content",
            "rvslots": "main",
            "titles": titles,
            "format": "json",
            "formatversion": 2,
        }, headers=HEADERS, timeout=60)

        if r.status_code == 429:
            wait = 60 * attempt
            print(f"429: attendo {wait} secondi")
            time.sleep(wait)
            continue

        r.raise_for_status()
        result = {}
        for page in r.json()["query"]["pages"]:
            n = int(page["title"].rsplit("/", 1)[1])
            if "missing" in page:
                result[n] = None
            else:
                result[n] = page["revisions"][0]["slots"]["main"]["content"]
        return result

    raise RuntimeError("ancora 429 dopo i tentativi, riprova più tardi")

# salta le pagine già scaricate
pending = [n for n in range(FIRST, LAST + 1)
           if not (OUT / f"p{n:03d}.wiki").exists()]
print("pagine da scaricare:", len(pending))

for start in range(0, len(pending), CHUNK):
    chunk = pending[start:start + CHUNK]
    result = fetch_batch(chunk)
    for n in chunk:
        txt = result.get(n)
        if txt is None:
            print(f"pagina {n}: assente")
            continue
        (OUT / f"p{n:03d}.wiki").write_text(txt, encoding="utf-8")
        print(f"pagina {n} ok")
    time.sleep(3)

print("fatto")