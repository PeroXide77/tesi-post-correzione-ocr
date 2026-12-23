#!/usr/bin/env python3
"""Baseline: correttore ortografico con un dizionario dell'italiano moderno:
    -dizionario: 100.000 parole più frequenti secondo wordfreq,
    -parola assente di almeno 3 lettere sostituita con la più vicina,
    -distanza di Levenshtein al più 2, a parità la più frequente.

Uso:
    python3 src/eval/baseline_diz.py --crea-dizionario    una sola volta
    python3 src/eval/baseline_diz.py ID [ID ...]          dev e training
    python3 src/eval/baseline_diz.py ID --test            solo per la valutazione finale
    
scrive OUT/diz/ID/pNNN.txt e log/diz_ID.txt
"""
import argparse
import re
import sys
from pathlib import Path

from rapidfuzz import process
from rapidfuzz.distance import Levenshtein

from config import OUT
from valuta import DIZIONARIO, leggi_csv, norm_ipotesi

N_PAROLE = 100_000
MAX_DIST = 2
MIN_LEN = 3
PAROLA = re.compile(r"[^\W\d_]+")


def crea_dizionario():
    from importlib.metadata import version
    from wordfreq import top_n_list
    righe = [f"# wordfreq {version('wordfreq')}, italiano, prime {N_PAROLE} parole per frequenza"]
    for rango, w in enumerate(top_n_list("it", N_PAROLE)):
        w = w.replace("'", "’")
        if re.fullmatch(r"[^\W\d_]+’?", w):
            righe.append(f"{w}\t{rango}")
    DIZIONARIO.parent.mkdir(exist_ok=True)
    DIZIONARIO.write_text("\n".join(righe) + "\n", encoding="utf-8")
    print(f"{DIZIONARIO}: {len(righe) - 1} parole")


class Correttore:
    def __init__(self):
        self.D = {}
        for r in DIZIONARIO.read_text(encoding="utf-8").splitlines():
            if r and not r.startswith("#"):
                w, rango = r.split("\t")
                self.D[w] = int(rango)
        self.lista = [w for w in self.D if not w.endswith("’")]
        self.cache = {}

    def correggi(self, w, elisa):
        low = w.lower()
        if len(low) < MIN_LEN or low in self.D or (elisa and low + "’" in self.D):
            return w
        if low not in self.cache:
            ris = process.extract(low, self.lista, scorer=Levenshtein.distance,
                                  score_cutoff=MAX_DIST, limit=50)
            self.cache[low] = min(ris, key=lambda x: (x[1], self.D[x[0]]))[0] if ris else None
        nuovo = self.cache[low]
        if nuovo is None:
            return w
        if w.isupper():
            return nuovo.upper()
        if w[0].isupper():
            return nuovo[:1].upper() + nuovo[1:]
        return nuovo

    def testo(self, t):
        modifiche = []

        def sost(m):
            w = m.group()
            n = self.correggi(w, t[m.end():m.end() + 1] == "’")
            if n != w:
                modifiche.append((w, n))
            return n

        return PAROLA.sub(sost, t), modifiche


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("opere", nargs="*")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--crea-dizionario", action="store_true")
    a = ap.parse_args()
    if a.crea_dizionario:
        crea_dizionario()
        return
    if not DIZIONARIO.exists():
        sys.exit("manca il dizionario: lancia prima python3 baseline_diz.py --crea-dizionario")

    catalogo = {r["id"]: r for r in leggi_csv("catalogo.csv")}
    c = Correttore()
    Path("log").mkdir(exist_ok=True)
    for oid in a.opere:
        if catalogo[oid]["ruolo"] == "test" and not a.test:
            sys.exit(f"{oid} è un test: serve --test, solo per la valutazione finale")
        out = Path(OUT, "diz", oid)
        out.mkdir(parents=True, exist_ok=True)
        registro = []
        for f in sorted(Path("ocr", oid).glob("p*.txt")):
            nuovo, modifiche = c.testo(norm_ipotesi(f.read_text(encoding="utf-8")))
            (out / f.name).write_text(nuovo + "\n", encoding="utf-8")
            registro += [f"{f.stem}\t{p} -> {d}" for p, d in modifiche]
        Path(f"log/diz_{oid}.txt").write_text("\n".join(registro) + "\n", encoding="utf-8")
        print(f"{oid}: {len(registro)} modifiche")


if __name__ == "__main__":
    main()