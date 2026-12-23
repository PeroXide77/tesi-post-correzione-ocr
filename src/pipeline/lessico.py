#!/usr/bin/env python3
"""Modulo 2: lessico storico e bigrammi:
    -fonti: gold delle opere di training e delle opere di lessico (solo pagine di livello 3 o 4),
    -forme in minuscolo, con accenti e apostrofo di elisione,
    -copertura del lessico misurata sull'insieme di sviluppo.

Uso:
    python3 src/pipeline/lessico.py
    dev e test non vengono mai usati per costruire il lessico

scrive RISORSE/lessico.json e RISORSE/bigrammi.json
"""
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from config import RISORSE, ESCLUDI, OUT

from valuta import leggi_csv, norm_gold, norm_ipotesi

PAROLA = re.compile(r"[^\W\d_]+’?")          # parola, con l'eventuale apostrofo di elisione
QUALITA = re.compile(r'pagequality level="[34]"')
FONTI = ("training", "lessico")
SOSPETTE = ["em", "px", "width", "sup", "style", "file", "immagine", "pagina", "colonna"]


def parole(testo):
    return [w.lower() for w in PAROLA.findall(testo)]


def ripulisci_per_lessico(testo):
    """Toglie i residui di markup prima di contare le parole. Usata solo dal lessico."""
    t = re.sub(r"<[^>]*>", " ", testo)                                   # tag (sup, hr, ...)
    t = re.sub(r"\[\[[^\]]*\]\]", " ", t)                                # link e immagini residui
    while True:                                                          # template, anche annidati
        nuovo = re.sub(r"\{\{[^{}]*\}\}", " ", t)
        if nuovo == t:
            break
        t = nuovo
    t = re.sub(r"(?m)^\s*(\{\||\|\}|\|-|\||!).*$", " ", t)              # righe di tabella
    t = re.sub(r"\b\d+(?:[.,]\d+)?\s*(?:em|px|pt|%)", " ", t)            # misure di impaginazione
    return re.sub(r"[{}|]", " ", t)


def pagine(ruoli, ocr=False):
    opere = [(r["id"], r["ruolo"]) for r in leggi_csv("catalogo.csv")
             if r["ruolo"] in ruoli and r["id"] not in ESCLUDI]
    scarti = {(r["opera"], int(r["pagina"])) for r in leggi_csv("scarti.csv") if r["pagina"].strip()}
    for oid, ruolo in opere:
        for g in sorted(Path("gold", oid).glob("p*.txt")):
            if (oid, int(g.stem[1:])) in scarti:
                continue
            if ruolo == "lessico":
                raw = Path("gold", oid, "raw", f"{g.stem}.wiki")
                if not raw.exists() or not QUALITA.search(raw.read_text(encoding="utf-8")):
                    continue
            if ocr:
                o = Path("ocr", oid, g.name)
                if o.exists():
                    yield oid, norm_ipotesi(o.read_text(encoding="utf-8"))
            else:
                yield oid, norm_gold(ripulisci_per_lessico(g.read_text(encoding="utf-8")))


def main():
    freq, opere_di, bigr, per_opera = Counter(), defaultdict(set), Counter(), Counter()
    for oid, testo in pagine(FONTI):
        ws = parole(testo)
        freq.update(ws)
        per_opera[oid] += len(ws)
        for w in set(ws):
            opere_di[w].add(oid)
        bigr.update(zip(ws, ws[1:]))

    Path(RISORSE).mkdir(exist_ok=True)
    lessico = {w: [n, len(opere_di[w])] for w, n in freq.most_common()}
    Path(f"{RISORSE}/lessico.json").write_text(json.dumps(lessico, ensure_ascii=False), encoding="utf-8")
    Path(f"{RISORSE}/bigrammi.json").write_text(
        json.dumps({f"{a} {b}": n for (a, b), n in bigr.items()}, ensure_ascii=False), encoding="utf-8")

    print("token per opera:")
    for oid, n in per_opera.most_common():
        print(f"  {oid}: {n}")

    tot = sum(freq.values())
    hapax = sum(1 for n in freq.values() if n == 1)
    multi = sum(1 for w in freq if len(opere_di[w]) >= 2)
    print(f"\ntoken: {tot}  forme distinte: {len(freq)}  bigrammi distinti: {len(bigr)}")
    print(f"forme con frequenza 1: {hapax} ({hapax / len(freq):.1%})")
    print(f"forme attestate in almeno 2 opere: {multi} ({multi / len(freq):.1%})")

    print("\ncopertura sul dev (token fuori lessico):")
    for nome, ocr in (("gold", False), ("OCR", True)):
        toks = [w for _, t in pagine(("dev",), ocr) for w in parole(t)]
        oov = sum(1 for w in toks if w not in freq)
        print(f"  {nome}: {len(toks)} token, fuori lessico {oov} ({oov / len(toks):.1%})")

    print("\nforme accentate nel lessico:")
    for w in ["si", "sì", "se", "sé", "che", "ché", "e", "è"]:
        print(f"  {w}: {freq.get(w, 0)}")

    print("\nparole che potrebbero venire dal markup:")
    for w in SOSPETTE:
        print(f"  {w}: {freq.get(w, 0)}")


if __name__ == "__main__":
    main()