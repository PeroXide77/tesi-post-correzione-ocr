#!/usr/bin/env python3
"""Modulo 4: rilevatore dei token sospetti:
    -forme a rischio ricavate dal training,
    -classi: attestata, rara, assente, ripetuta, nome proprio, maiuscola sospetta, a rischio,
    -diagnostica delle classi rispetto al gold.

Uso:
    python3 src/pipeline/rileva.py ID [ID ...]      solo dev e training
    legge OUT/seg/ID/ e RISORSE/lessico.json
    
scrive RISORSE/forme.json; la classe Rilevatore è usata da correggi.py
"""
import difflib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from config import RISORSE, ESCLUDI, OUT

from matrice import TOKEN, pagine_training
from valuta import leggi_csv, norm_gold, norm_ipotesi

P = {"tau_low": 2, "tau_high": 5, "doc_min": 3, "rischio_n": 5, "rischio_p": 0.5}
FINE_FRASE = {".", "!", "?"}
SOSPETTE = ("a rischio", "assente", "ripetuta", "nome proprio")


def parola(t):
    return any(c.isalpha() for c in t)


def coppie_allineate(gt, ot):
    """Per ogni token OCR: il token gold corrispondente, o None se in un blocco non 1:1."""
    gold = [None] * len(ot)
    sm = difflib.SequenceMatcher(None, gt, ot, autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal" or (tag == "replace" and i2 - i1 == j2 - j1):
            for k in range(j2 - j1):
                gold[j1 + k] = gt[i1 + k]
    return gold

def chiave(toks, j):
    """Forma in minuscolo, con l'apostrofo se il token successivo è un'elisione."""
    return toks[j].lower() + ("’" if j + 1 < len(toks) and toks[j + 1] == "’" else "")

def forme_a_rischio():
    tot, err, corr = Counter(), Counter(), defaultdict(Counter)
    for _, _, g, o in pagine_training():
        gt, ot = TOKEN.findall(g), TOKEN.findall(o)
        for j, (b, a) in enumerate(zip(ot, coppie_allineate(gt, ot))):
            if a is None or not parola(b):
                continue
            k = chiave(ot, j)
            tot[k] += 1
            if a.lower() != b.lower():
                err[k] += 1
                corr[k][a.lower()] += 1
    return {k: {"n": tot[k], "errori": err[k], "gold": corr[k].most_common(1)[0][0]}
            for k in tot if tot[k] >= P["rischio_n"] and err[k] / tot[k] >= P["rischio_p"]}


class Rilevatore:
    def __init__(self, lessico, rischio, doc, esatto):
        self.L, self.rischio, self.doc, self.esatto = lessico, rischio, doc, esatto

    def classifica(self, toks, j):
        t = toks[j]
        if not parola(t):
            return None
        w = t.lower()
        if any(c.isdigit() for c in t):
            return "assente"
        if chiave(toks, j) in self.rischio:
            return "a rischio"
        f = self.L.get(w, [0])[0]
        if j + 1 < len(toks) and toks[j + 1] == "’":
            f = max(f, self.L.get(w + "’", [0])[0])
        inizio = j == 0 or toks[j - 1] in FINE_FRASE
        maiuscola = t[0].isupper() and not t.isupper() and not inizio
        if f >= P["tau_high"]:
            if maiuscola and self.esatto[w] >= P["doc_min"] and self.esatto[t] < P["doc_min"]:
                return "maiuscola sospetta"
            return "attestata"
        if f < P["tau_low"]:
            if maiuscola:
                return "nome proprio"
            if self.doc[w] >= P["doc_min"]:
                return "ripetuta"
            return "assente"
        return "rara"


def main():
    opere = sys.argv[1:]
    if not opere:
        sys.exit("uso: python3 rileva.py ID [ID ...]")
    catalogo = {r["id"]: r for r in leggi_csv("catalogo.csv")}
    scarti = leggi_csv("scarti.csv")
    lessico = json.load(open(f"{RISORSE}/lessico.json", encoding="utf-8"))

    rischio = forme_a_rischio()
    Path(f"{RISORSE}/forme.json").write_text(json.dumps(rischio, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"forme a rischio dal training: {len(rischio)}")
    for k, v in sorted(rischio.items(), key=lambda x: -x[1]["errori"])[:12]:
        print(f"  {k!r}: errata {v['errori']}/{v['n']}, di solito {v['gold']!r}")

    for oid in opere:
        if catalogo[oid]["ruolo"] == "test":
            sys.exit(f"{oid} è un test: questo script confronta con il gold e non va usato sui test")
        cart = Path(OUT, "seg", oid)
        if not cart.exists():
            sys.exit(f"manca {cart}: lancia prima python3 segmenta.py {oid}")
        esclusi = {int(r["pagina"]) for r in scarti if r["opera"] == oid and r["pagina"].strip()}
        pagine = {f.name: TOKEN.findall(norm_ipotesi(f.read_text(encoding="utf-8")))
                  for f in sorted(cart.glob("p*.txt")) if int(f.stem[1:]) not in esclusi}
        doc, esatto = Counter(), Counter()
        for toks in pagine.values():
            for t in toks:
                if parola(t):
                    doc[t.lower()] += 1
                    esatto[t] += 1
        r = Rilevatore(lessico, rischio, doc, esatto)

        stat, falsi, fuori = defaultdict(lambda: [0, 0]), defaultdict(list), 0
        for nome, toks in pagine.items():
            g = Path("gold", oid, nome)
            if not g.exists():
                continue
            gold = coppie_allineate(TOKEN.findall(norm_gold(g.read_text(encoding="utf-8"))), toks)
            for j, t in enumerate(toks):
                c = r.classifica(toks, j)
                if c is None:
                    continue
                if gold[j] is None:
                    fuori += 1
                    continue
                errato = gold[j] != t
                stat[c][0] += 1
                stat[c][1] += errato
                if c in SOSPETTE and not errato and len(falsi[c]) < 12:
                    falsi[c].append(t)

        print(f"\n{oid}")
        print(f"  {'classe':<20}{'token':>8}{'errati':>8}{'% errati':>10}")
        for c, (n, e) in sorted(stat.items(), key=lambda x: -x[1][0]):
            print(f"  {c:<20}{n:>8}{e:>8}{e / n:>10.1%}")
        tot_err = sum(e for _, e in stat.values())
        segn = sum(stat[c][0] for c in SOSPETTE)
        tp = sum(stat[c][1] for c in SOSPETTE)
        p, rec = (tp / segn if segn else 0), (tp / tot_err if tot_err else 0)
        f1 = 2 * p * rec / (p + rec) if p + rec else 0
        print(f"  rilevamento {SOSPETTE}: precisione {p:.1%}  richiamo {rec:.1%}  F1 {f1:.1%}")
        print(f"  parole in blocchi non 1:1 (non valutate): {fuori}")
        for c in SOSPETTE:
            print(f"  corrette ma segnalate come '{c}': {', '.join(falsi[c])}")


if __name__ == "__main__":
    main()