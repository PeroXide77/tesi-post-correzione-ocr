#!/usr/bin/env python3
"""Modulo 1: allineamento gold-OCR delle opere di training:
    -matrice di confusione dei caratteri, con costo -ln P(ocr | gold),
    -tabella dei segni spuri e delle lettere che sostituiscono,
    -statistiche degli errori di segmentazione,
    -funzioni di allineamento usate dagli altri moduli.

Uso:
    python3 src/pipeline/matrice.py
    
legge solo le opere di training non presenti in ESCLUDI
scrive RISORSE/confusione.json e RISORSE/segni.json
"""
import difflib
import json
import math
import re
from collections import Counter
from pathlib import Path
from config import RISORSE, ESCLUDI, OUT

from rapidfuzz.distance import Levenshtein

from valuta import leggi_csv, norm_gold, norm_ipotesi

TOKEN = re.compile(r"\w+|[^\w\s]")
MAX_LEN = 2      # lunghezza massima di una sottostringa nella matrice
MIN_OCC = 2      # occorrenze minime per entrare nella matrice
ALPHA = 0.5      # smoothing


def pagine_training():
    opere = [r["id"] for r in leggi_csv("catalogo.csv") if r["ruolo"] == "training" and r["id"] not in ESCLUDI]
    scarti = {(r["opera"], int(r["pagina"])) for r in leggi_csv("scarti.csv") if r["pagina"].strip()}
    for oid in opere:
        for g in sorted(Path("gold", oid).glob("p*.txt")):
            n = int(g.stem[1:])
            o = Path("ocr", oid, g.name)
            if (oid, n) in scarti or not o.exists():
                continue
            yield (oid, n, norm_gold(g.read_text(encoding="utf-8")),
                   norm_ipotesi(o.read_text(encoding="utf-8")))


def allinea(gt, ot):
    sm = difflib.SequenceMatcher(None, gt, ot, autojunk=False)
    coppie, blocchi = [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            coppie += [(t, t) for t in gt[i1:i2]]
        elif tag == "replace" and i2 - i1 == j2 - j1:
            coppie += list(zip(gt[i1:i2], ot[j1:j2]))
        else:
            blocchi.append((gt[i1:i2], ot[j1:j2]))
    return coppie, blocchi


def operazioni(g, o):
    """Operazioni di carattere, con le operazioni contigue unite in un solo blocco."""
    blocco = None
    for op in Levenshtein.opcodes(g, o):
        if op.tag == "equal":
            if blocco:
                yield blocco
                blocco = None
            continue
        if blocco is None:
            blocco = [op.src_start, op.src_end, op.dest_start, op.dest_end]
        else:
            blocco[1], blocco[3] = op.src_end, op.dest_end
    if blocco:
        yield blocco


def parole(tokens):
    return [t for t in tokens if re.match(r"\w", t)]


def tipo_segmento(g, o):
    gw, ow = parole(g), parole(o)
    sim = Levenshtein.normalized_similarity
    if len(gw) == 1 and len(ow) >= 2 and sim("".join(ow), gw[0]) >= 0.8:
        return "split" if len(ow) == len(o) else "split con punteggiatura spuria"
    if len(ow) == 1 and len(gw) >= 2 and sim("".join(gw), ow[0]) >= 0.8:
        return "run-on"
    if not gw and not ow:
        return "solo punteggiatura"
    if not gw:
        return "parole spurie in più"
    if not ow:
        return "parole mancanti"
    return "altro"


def main():
    conteggi, testo_gold = Counter(), []
    seg, esempi = Counter(), {}
    n_pagine = n_token = n_coppie = n_errate = 0

    for oid, n, gold, ocr in pagine_training():
        n_pagine += 1
        testo_gold.append(gold)
        gt, ot = TOKEN.findall(gold), TOKEN.findall(ocr)
        n_token += len(gt)
        coppie, blocchi = allinea(gt, ot)
        n_coppie += len(coppie)
        for g, o in coppie:
            if g == o:
                continue
            n_errate += 1
            for s1, s2, d1, d2 in operazioni(g, o):
                a, b = g[s1:s2], o[d1:d2]
                if len(a) <= MAX_LEN and len(b) <= MAX_LEN:
                    conteggi[(a, b)] += 1
        for g, o in blocchi:
            t = tipo_segmento(g, o)
            seg[t] += 1
            if len(esempi.setdefault(t, [])) < 3:
                esempi[t].append(f"{oid} p{n:03d}: {' '.join(g)!r} -> {' '.join(o)!r}")

    tutto = " ".join(testo_gold)
    matrice = {}
    for (a, b), k in conteggi.items():
        if k < MIN_OCC:
            continue
        denom = tutto.count(a) if a else len(tutto)
        costo = -math.log(min((k + ALPHA) / (denom + ALPHA), 1.0))
        matrice.setdefault(b, []).append({"gold": a, "n": k, "costo": round(costo, 4)})
    for b in matrice:
        matrice[b].sort(key=lambda x: x["costo"])

    Path(RISORSE).mkdir(exist_ok=True)
    Path(f"{RISORSE}/confusione.json").write_text(
        json.dumps(matrice, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"pagine: {n_pagine}  token gold: {n_token}  coppie 1:1: {n_coppie}  coppie errate: {n_errate}")
    print(f"operazioni distinte: {len(conteggi)}  nella matrice (n >= {MIN_OCC}): "
          f"{sum(len(v) for v in matrice.values())}")
    print("\noperazioni più frequenti (gold -> ocr):")
    for (a, b), k in conteggi.most_common(25):
        print(f"  {a or '∅'!r:>6} -> {b or '∅'!r:<6} {k}")
    print("\nblocchi non 1:1:")
    for t, k in seg.most_common():
        print(f"  {t}: {k}")
    for t, righe in esempi.items():
        print(f"\nesempi {t}:")
        for r in righe:
            print("  " + r)


if __name__ == "__main__":
    main()