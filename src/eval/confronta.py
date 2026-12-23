#!/usr/bin/env python3
"""Confronto statistico tra due sistemi sulla stessa opera:
    -bootstrap appaiato sulle pagine, 1000 ricampionamenti, seme 42,
    -differenza di CER (B - A), negativa se B è migliore,
    -intervallo di confidenza al 95%.

Uso:
    python3 src/eval/confronta.py ID SISTEMA_A SISTEMA_B           es. bruno1585 ocr corr
    python3 src/eval/confronta.py ID SISTEMA_A SISTEMA_B --test    per le opere di test
"""
import argparse
import random
import sys
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from config import OUT
from valuta import leggi_csv, norm_gold, norm_ipotesi, verifica_blocco


def cartella(sistema, oid):
    return Path("ocr", oid) if sistema == "ocr" else Path(OUT, sistema, oid)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("opera")
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--n", type=int, default=1000)
    x = ap.parse_args()

    catalogo = {r["id"]: r for r in leggi_csv("catalogo.csv")}
    scarti = leggi_csv("scarti.csv")
    if catalogo[x.opera]["ruolo"] == "test":
        if not x.test:
            sys.exit(f"{x.opera} è un test: serve --test")
        verifica_blocco(x.opera, [f"{r['opera']},{r['pagina']},{r['motivo']}"
                                  for r in scarti if r["opera"] == x.opera])
    esclusi = {int(r["pagina"]) for r in scarti if r["opera"] == x.opera and r["pagina"].strip()}

    pagine = []
    for g in sorted(Path("gold", x.opera).glob("p*.txt")):
        if int(g.stem[1:]) in esclusi:
            continue
        ref = norm_gold(g.read_text(encoding="utf-8"))
        err = []
        for s in (x.a, x.b):
            h = cartella(s, x.opera) / g.name
            hyp = norm_ipotesi(h.read_text(encoding="utf-8")) if h.exists() else ""
            err.append(Levenshtein.distance(ref, hyp))
        pagine.append((err[0], err[1], len(ref)))

    def diff(p):
        n = sum(t[2] for t in p)
        return (sum(t[1] for t in p) - sum(t[0] for t in p)) / n

    d = diff(pagine)
    rnd = random.Random(42)
    camp = sorted(diff([rnd.choice(pagine) for _ in pagine]) for _ in range(x.n))
    lo, hi = camp[int(0.025 * x.n)], camp[int(0.975 * x.n) - 1]
    p = sum(1 for v in camp if v >= 0) / x.n
    esito = "B migliore" if hi < 0 else ("A migliore" if lo > 0 else "differenza non significativa")
    print(f"{x.opera}  {x.b} - {x.a}: {d:+.4f}  IC 95% [{lo:+.4f}, {hi:+.4f}]  p={p:.3f}  {esito}")


if __name__ == "__main__":
    main()