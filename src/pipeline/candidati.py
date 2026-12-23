#!/usr/bin/env python3
"""Modulo 5: generatore di candidati:
    -confusioni della matrice applicate a ritroso, al più due operazioni,
    -candidati attestati nel lessico con frequenza almeno 5, al più dieci,
    -correzione nota in testa per le forme a rischio,
    -diagnostica della qualità dei candidati rispetto al gold.

Uso:
    python3 src/pipeline/candidati.py ID [ID ...]   solo dev e training, stampa a schermo
    la classe Generatore è usata da correggi.py
"""
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from config import RISORSE, ESCLUDI, OUT

from matrice import TOKEN
from rileva import Rilevatore, coppie_allineate, parola
from valuta import leggi_csv, norm_gold, norm_ipotesi

P = {
    "k_ops": 6,     # confusioni considerate per ogni sottostringa (le meno costose)
    "tau_cand": 5,  # frequenza minima di un candidato nel lessico
    "n_max": 10,    # candidati conservati per parola
}
SOSPETTE = ("a rischio", "assente", "ripetuta", "nome proprio")


class Generatore:
    def __init__(self, matrice, lessico, forme):
        self.L, self.forme, self.cache = lessico, forme, {}
        self.ops = {b: [(x["gold"], x["costo"]) for x in v[:P["k_ops"]]] for b, v in matrice.items()}

    def freq(self, cand, elisa):
        w = cand.lower()
        f = self.L.get(w, [0])[0]
        return max(f, self.L.get(w + "’", [0])[0]) if elisa else f

    def passi(self, s, da):
        """Stringhe ottenibili con una operazione, a partire dalla posizione 'da'."""
        for i in range(da, len(s) + 1):
            for g, c in self.ops.get("", ()):            # carattere perso dall'OCR
                yield s[:i] + g + s[i:], c, i + len(g)
            for n in (1, 2):
                o = s[i:i + n]
                if len(o) < n:
                    break
                for g, c in self.ops.get(o, ()):
                    yield s[:i] + g + s[i + n:], c, i + len(g)

    def candidati(self, t, elisa=False):
        """Lista di (candidato, costo), dal meno costoso."""
        if (t, elisa) in self.cache:
            return self.cache[(t, elisa)]
        trovati = {}

        def registra(s, c):
            if (s and s != t and c < trovati.get(s, 1e9)
                    and (s.islower() or s.istitle() or s.isupper())
                    and self.freq(s, elisa) >= P["tau_cand"]):
                trovati[s] = c

        primo = list(self.passi(t, 0))
        for s, c, _ in primo:
            registra(s, c)
        for s, c, pos in primo:
            for s2, c2, _ in self.passi(s, pos):
                registra(s2, c + c2)
        ris = sorted(trovati.items(), key=lambda x: (x[1], -self.freq(x[0], elisa)))

        w = t.lower() + ("’" if elisa else "")
        if w in self.forme:                              # forma a rischio: correzione nota
            g = self.forme[w]["gold"]
            if t.isupper() and len(t) > 1:
                g = g.upper()
            elif t[0].isupper():
                g = g[:1].upper() + g[1:]
            if g != t:
                ris = [(g, 0.0)] + [x for x in ris if x[0] != g]
        ris = ris[:P["n_max"]]
        self.cache[(t, elisa)] = ris
        return ris


def quartili(v):
    if not v:
        return "-"
    v = sorted(v)
    return " / ".join(f"{v[min(len(v) - 1, int(p * len(v)))]:.1f}" for p in (0.25, 0.5, 0.75))


def main():
    opere = sys.argv[1:]
    if not opere:
        sys.exit("uso: python3 candidati.py ID [ID ...]")
    catalogo = {r["id"]: r for r in leggi_csv("catalogo.csv")}
    scarti = leggi_csv("scarti.csv")
    lessico = json.load(open(f"{RISORSE}/lessico.json", encoding="utf-8"))
    matrice = json.load(open(f"{RISORSE}/confusione.json", encoding="utf-8"))
    f = Path(f"{RISORSE}/forme.json")
    if not f.exists():
        sys.exit("manca risorse/forme.json: lancia prima python3 rileva.py bruno1585")
    forme = json.loads(f.read_text(encoding="utf-8"))
    gen = Generatore(matrice, lessico, forme)

    for oid in opere:
        if catalogo[oid]["ruolo"] == "test":
            sys.exit(f"{oid} è un test: questo script confronta con il gold e non va usato sui test")
        esclusi = {int(r["pagina"]) for r in scarti if r["opera"] == oid and r["pagina"].strip()}
        pagine = {p.name: TOKEN.findall(norm_ipotesi(p.read_text(encoding="utf-8")))
                  for p in sorted(Path(OUT, "seg", oid).glob("p*.txt")) if int(p.stem[1:]) not in esclusi}
        doc, esatto = Counter(), Counter()
        for toks in pagine.values():
            for t in toks:
                if parola(t):
                    doc[t.lower()] += 1
                    esatto[t] += 1
        ril = Rilevatore(lessico, forme, doc, esatto)

        st = defaultdict(Counter)
        costi = {"giusti": [], "sbagliati": []}
        esempi = set()
        for nome, toks in pagine.items():
            g = Path("gold", oid, nome)
            if not g.exists():
                continue
            gold = coppie_allineate(TOKEN.findall(norm_gold(g.read_text(encoding="utf-8"))), toks)
            for j, t in enumerate(toks):
                c = ril.classifica(toks, j)
                if c not in SOSPETTE or gold[j] is None:
                    continue
                elisa = j + 1 < len(toks) and toks[j + 1] == "’"
                cand = gen.candidati(t, elisa)
                s = st[c]
                if gold[j] != t:
                    s["errate"] += 1
                    if not cand:
                        s["nessuno"] += 1
                    elif cand[0][0] == gold[j]:
                        s["primo"] += 1
                        costi["giusti"].append(cand[0][1])
                    else:
                        s["tra10" if any(x == gold[j] for x, _ in cand) else "altri"] += 1
                        costi["sbagliati"].append(cand[0][1])
                else:
                    s["corrette"] += 1
                    if cand:
                        s["a_rischio_mod"] += 1
                        costi["sbagliati"].append(cand[0][1])
                        esempi.add((round(cand[0][1], 1), t, cand[0][0], c))

        print(f"\n{oid}")
        print(f"  {'classe':<14}{'errate':>7}{'1° giusto':>10}{'nei 10':>8}{'sbagliati':>10}{'nessuno':>9}"
              f"{'corrette':>10}{'con cand.':>10}")
        tot = Counter()
        for c in SOSPETTE:
            s = st[c]
            tot.update(s)
            print(f"{c:<14}{s['errate']:>7}{s['primo']:>10}{s['tra10']:>8}{s['altri']:>10}{s['nessuno']:>9}"
                  f"{s['corrette']:>10}{s['a_rischio_mod']:>10}")
        print(f"  {'totale':<14}{tot['errate']:>7}{tot['primo']:>10}{tot['tra10']:>8}{tot['altri']:>10}"
              f"{tot['nessuno']:>9}{tot['corrette']:>10}{tot['a_rischio_mod']:>10}")
        print(f"  costo del primo candidato (quartili), quando è giusto:    {quartili(costi['giusti'])}")
        print(f"  costo del primo candidato (quartili), quando è sbagliato: {quartili(costi['sbagliati'])}")
        print("  parole corrette con un candidato (costo, parola -> candidato, classe):")
        for costo, t, cand, c in sorted(esempi)[:20]:
            print(f"    {costo:>5}  {t} -> {cand}  [{c}]")


if __name__ == "__main__":
    main()