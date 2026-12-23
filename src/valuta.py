#!/usr/bin/env python3
"""Valutazione per opera:
    -CER e WER, con intervallo di confidenza bootstrap del CER,
    -sovra-correzione e modernizzazione,
    -precision, recall e F1 a livello di parola, per correzione e rilevamento.

Uso:
    python3 src/valuta.py ID [ID ...]                   baseline: OCR senza correzione
    python3 src/valuta.py ID [ID ...] --sistema NOME    legge OUT/NOME/ID/pNNN.txt
    python3 src/valuta.py ID --test                     obbligatorio per le opere di test
    aggiungi --salva                                    per scrivere risultati/<sistema>.csv
"""
import argparse
import csv
import difflib
import hashlib
import random
import re
import sys
from collections import Counter
from pathlib import Path
from config import RISORSE, ESCLUDI, OUT

from rapidfuzz.distance import Levenshtein

APOSTROFI = re.compile(r"[‘ʼ']")
ORNAMENTI = re.compile(r"(?<!\S)[|’\"“”]+(?!\S)")
SILLABA = re.compile(r"(\w)[-‐‑–—=][ \t]*\n[ \t]*([^\W\d_])")
PAROLA = re.compile(r"[^\W\d_]+’?")
DIZIONARIO = Path("dizionario", "it_moderno.txt")


def leggi_csv(nome):
    with open(nome, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def norm_gold(t):
    return re.sub(r"\s+", " ", t.replace("ſ", "s")).strip()


def norm_ipotesi(t):
    t = SILLABA.sub(lambda m: m.group(1) + m.group(2) if m.group(2).islower() else m.group(0), t)
    t = APOSTROFI.sub("’", t)
    t = ORNAMENTI.sub(" ", t)
    t = t.replace("ſ", "s")
    return re.sub(r"\s+", " ", t).strip()


def carica_dizionario():
    if not DIZIONARIO.exists():
        return None
    return {r.split("\t")[0] for r in DIZIONARIO.read_text(encoding="utf-8").splitlines()
            if r and not r.startswith("#")}


def verifica_blocco(oid, scarti_correnti):
    f = Path(f"test_hash_{oid}.txt")
    if not f.exists():
        sys.exit(f"{oid} è un test ma manca {f}: blocca il test prima di valutarlo")
    for riga in f.read_text(encoding="utf-8").splitlines():
        h, nome = riga.split(None, 1)
        nome = nome.lstrip("*").strip()
        if hashlib.sha256(Path(nome).read_bytes()).hexdigest() != h:
            sys.exit(f"blocco violato: {nome} è cambiato")
    salvati = Path(f"test_scarti_{oid}.txt").read_text(encoding="utf-8").splitlines()
    if sorted(salvati) != sorted(scarti_correnti):
        sys.exit(f"blocco violato: gli scarti di {oid} in scarti.csv sono cambiati")


def statistiche(pagine):
    ec = sum(p[0] for p in pagine); nc = sum(p[1] for p in pagine)
    ew = sum(p[2] for p in pagine); nw = sum(p[3] for p in pagine)
    return (ec / nc if nc else 0.0, ew / nw if nw else 0.0)


def bootstrap(pagine, n, seed=42):
    rnd = random.Random(seed)
    valori = sorted(statistiche([rnd.choice(pagine) for _ in pagine])[0] for _ in range(n))
    return valori[int(0.025 * n)], valori[int(0.975 * n) - 1]


def mappa(a, b):
    """Per ogni indice di a, l'indice corrispondente in b se allineato 1:1, altrimenti None."""
    m = [None] * len(a)
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
            for k in range(i2 - i1):
                m[i1 + k] = j1 + k
    return m


def conteggi(gold, ocr, ipotesi, diz):
    """Conteggi a livello di parola, sulle parole OCR allineate 1:1 con il gold."""
    g, o, h = PAROLA.findall(gold), PAROLA.findall(ocr), PAROLA.findall(ipotesi)
    og, oh = mappa(o, g), mappa(o, h)
    c = Counter()
    for i, w in enumerate(o):
        if og[i] is None:
            continue
        gw = g[og[i]]
        hw = h[oh[i]] if oh[i] is not None else None
        cambiata = hw != w
        c["parole"] += 1
        c["modificate"] += cambiata
        if w != gw:
            c["errate"] += 1
            c["errate_modificate"] += cambiata
            c["giuste"] += hw == gw
        else:
            c["corrette"] += 1
            c["corrette_modificate"] += cambiata
            if diz is not None and w.lower() not in diz:
                c["fuori_dizionario"] += 1
                c["fuori_dizionario_modificate"] += cambiata
    return c


def rapporto(a, b):
    return a / b if b else 0.0


def f1(p, r):
    return 2 * p * r / (p + r) if p + r else 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("opere", nargs="+")
    ap.add_argument("--sistema", default="ocr")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--bootstrap", type=int, default=1000)
    ap.add_argument("--salva", action="store_true")
    a = ap.parse_args()

    catalogo = {r["id"]: r for r in leggi_csv("catalogo.csv")}
    scarti = leggi_csv("scarti.csv")
    diz = carica_dizionario()
    risultati = []

    print(f"sistema: {a.sistema}")
    print(f"{'opera':<14}{'ruolo':<10}{'pag':>5}{'CER':>8}{'WER':>8}   IC 95% CER"
          f"        sovra-corr.     modernizz.")
    for oid in a.opere:
        if oid not in catalogo:
            sys.exit(f"{oid} non è in catalogo.csv")
        ruolo = catalogo[oid]["ruolo"]
        righe_scarti = [f"{r['opera']},{r['pagina']},{r['motivo']}" for r in scarti if r["opera"] == oid]
        if ruolo == "test":
            if not a.test:
                sys.exit(f"{oid} è un test: serve --test, da usare solo per la valutazione finale")
            verifica_blocco(oid, righe_scarti)
        esclusi = {int(r["pagina"]) for r in scarti if r["opera"] == oid and r["pagina"].strip()}

        cartella = Path("ocr", oid) if a.sistema == "ocr" else Path(OUT, a.sistema, oid)
        pagine, mancanti, tot = [], 0, Counter()
        for g in sorted(Path("gold", oid).glob("p*.txt")):
            if int(g.stem[1:]) in esclusi:
                continue
            h = cartella / g.name
            if not h.exists():
                mancanti += 1
            ref = norm_gold(g.read_text(encoding="utf-8"))
            hyp = norm_ipotesi(h.read_text(encoding="utf-8")) if h.exists() else ""
            ocr = norm_ipotesi(Path("ocr", oid, g.name).read_text(encoding="utf-8"))
            rw, hw = ref.split(), hyp.split()
            pagine.append((Levenshtein.distance(ref, hyp), len(ref),
                           Levenshtein.distance(rw, hw), len(rw)))
            tot.update(conteggi(ref, ocr, hyp, diz))

        cer, wer = statistiche(pagine)
        lo, hi = bootstrap(pagine, a.bootstrap)
        sc = rapporto(tot["corrette_modificate"], tot["corrette"])
        mz = rapporto(tot["fuori_dizionario_modificate"], tot["fuori_dizionario"])
        pc = rapporto(tot["giuste"], tot["modificate"])
        rc = rapporto(tot["giuste"], tot["errate"])
        pr = rapporto(tot["errate_modificate"], tot["modificate"])
        rr = rapporto(tot["errate_modificate"], tot["errate"])
        print(f"{oid:<14}{ruolo:<10}{len(pagine):>5}{cer:>8.3f}{wer:>8.3f}   [{lo:.3f}, {hi:.3f}]"
              f"   {tot['corrette_modificate']:>5}/{tot['corrette']:<6} {sc:5.1%}"
              f"   {tot['fuori_dizionario_modificate']:>4}/{tot['fuori_dizionario']:<5} {mz:5.1%}")
        if tot["modificate"]:
            print(f"   correzione: P {pc:.1%}  R {rc:.1%}  F1 {f1(pc, rc):.1%}"
                  f"   rilevamento: P {pr:.1%}  R {rr:.1%}  F1 {f1(pr, rr):.1%}"
                  f"   (modificate {tot['modificate']}, errate {tot['errate']}, giuste {tot['giuste']})")
        if mancanti:
            print(f"   attenzione: {mancanti} pagine senza ipotesi, contate come vuote")
        risultati.append({"sistema": a.sistema, "opera": oid, "ruolo": ruolo, "pagine": len(pagine),
                          "cer": round(cer, 4), "wer": round(wer, 4),
                          "cer_ic_basso": round(lo, 4), "cer_ic_alto": round(hi, 4),
                          "corrette": tot["corrette"], "corrette_modificate": tot["corrette_modificate"],
                          "sovra_correzione": round(sc, 4),
                          "fuori_dizionario": tot["fuori_dizionario"],
                          "fuori_dizionario_modificate": tot["fuori_dizionario_modificate"],
                          "modernizzazione": round(mz, 4),
                          "errate": tot["errate"], "modificate": tot["modificate"], "giuste": tot["giuste"],
                          "precision_corr": round(pc, 4), "recall_corr": round(rc, 4),
                          "f1_corr": round(f1(pc, rc), 4),
                          "precision_ril": round(pr, 4), "recall_ril": round(rr, 4),
                          "f1_ril": round(f1(pr, rr), 4)})

    if a.salva:
        Path("risultati").mkdir(exist_ok=True)
        out = Path("risultati", f"{a.sistema}.csv")
        with open(out, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(risultati[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(risultati)
        print(f"salvato in {out}")


if __name__ == "__main__":
    main()