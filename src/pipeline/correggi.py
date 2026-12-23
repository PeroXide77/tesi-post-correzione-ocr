#!/usr/bin/env python3
"""Modulo 6: decisione e correzione:
    -forme a rischio corrette se la correzione è più frequente,
    -parole assenti corrette sotto soglia di costo, con o senza contesto,
    -classi deboli corrette solo a costo basso e con il sostegno dei bigrammi.

Uso:
    python3 src/pipeline/correggi.py ID [ID ...]                configurazione scelta
    python3 src/pipeline/correggi.py ID -p theta=8 -p ...       soglie diverse
    python3 src/pipeline/correggi.py ID --verifica              confronto con il gold, solo dev e training
    python3 src/pipeline/correggi.py ID --test                  solo per la valutazione finale
    
    legge OUT/seg/ID/
    scrive OUT/corr/ID/pNNN.txt e log/corr_ID.txt
"""
import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from config import RISORSE, ESCLUDI, OUT

from candidati import Generatore, SOSPETTE
from matrice import TOKEN
from rileva import Rilevatore, coppie_allineate, parola
from valuta import leggi_csv, norm_gold, norm_ipotesi

P = {
    "theta_sicuro": 5.0,   # sotto questo costo una parola assente si corregge sempre
    "theta": 6.0,          # fino a questo costo si corregge solo con il sostegno del contesto
    "theta_debole": 4.0,   # costo massimo per le classi deboli (sempre con contesto)
    "opere_min": 3,        # opere in cui il candidato deve essere attestato
    "passo_straniero": 0,  # 1 = non correggere se le due parole vicine sono fuori lessico
    "tau_low": 2,
}


class Decisore:
    def __init__(self, lessico, bigrammi, forme, gen, ril):
        self.L, self.B, self.forme, self.gen, self.ril = lessico, bigrammi, forme, gen, ril

    def voce(self, w, elisa):
        v = self.L.get(w.lower(), [0, 0])
        if elisa:
            v2 = self.L.get(w.lower() + "’", [0, 0])
            v = max(v, v2, key=lambda x: x[0])
        return v

    @staticmethod
    def elisa(toks, j):
        return j + 1 < len(toks) and toks[j + 1] == "’"

    def forma(self, toks, j):
        return toks[j].lower() + ("’" if self.elisa(toks, j) else "")

    @staticmethod
    def vicini(toks, j):
        p = next((k for k in range(j - 1, -1, -1) if parola(toks[k])), None)
        n = next((k for k in range(j + 1, len(toks)) if parola(toks[k])), None)
        return p, n

    def fuori(self, toks, j):
        return (self.voce(toks[j], self.elisa(toks, j))[0] < P["tau_low"]
                and toks[j].lower() not in self.forme)

    def sostegno(self, toks, j, cand):
        """Il candidato è già stato visto accanto alla parola precedente o alla successiva."""
        p, n = self.vicini(toks, j)
        c = cand.lower() + ("’" if self.elisa(toks, j) else "")
        return ((p is not None and self.B.get(f"{self.forma(toks, p)} {c}", 0) > 0)
                or (n is not None and self.B.get(f"{c} {self.forma(toks, n)}", 0) > 0))

    def decidi(self, toks, j):
        """Restituisce (classe, None) oppure (classe, (nuovo, regola, costo))."""
        c = self.ril.classifica(toks, j)
        if c not in SOSPETTE:
            return c, None
        t, el = toks[j], self.elisa(toks, j)
        cand = self.gen.candidati(t, el)
        if not cand:
            return c, None
        nuovo, costo = cand[0]
        fn, fo = self.voce(nuovo, el), self.voce(t, el)
        if c == "a rischio":
            if costo == 0.0 and fn[0] > fo[0]:
                base = self.forme[t.lower() + ("’" if el else "")]["gold"]
                inizio = j == 0 or toks[j - 1] in {".", "!", "?"}
                if t.isupper() and len(t) > 1:
                    nuovo = base.upper()
                elif t[0].isupper() and inizio:
                    nuovo = base[:1].upper() + base[1:]
                else:
                    nuovo = base
                if nuovo != t:
                    return c, (nuovo, "forma a rischio", costo)
            return c, None
        if fn[1] < P["opere_min"]:
            return c, None
        if P["passo_straniero"]:
            p, n = self.vicini(toks, j)
            if p is not None and n is not None and self.fuori(toks, p) and self.fuori(toks, n):
                return c, None
        if c == "assente":
            if costo <= P["theta_sicuro"]:
                return c, (nuovo, "costo basso", costo)
            if costo <= P["theta"] and self.sostegno(toks, j, nuovo):
                return c, (nuovo, "costo medio con contesto", costo)
            return c, None
        if costo <= P["theta_debole"] and self.sostegno(toks, j, nuovo):
            return c, (nuovo, "classe debole con contesto", costo)
        return c, None


def esito(t, nuovo, g):
    if g is None:
        return "non valutata"
    if g == nuovo:
        return "giusta"
    if g == t:
        return "sovra-correzione"
    return "errata->errata"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("opere", nargs="+")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--verifica", action="store_true")
    ap.add_argument("-p", action="append", default=[], metavar="nome=valore")
    a = ap.parse_args()
    for voce in a.p:
        k, v = voce.split("=")
        P[k] = type(P[k])(float(v))

    catalogo = {r["id"]: r for r in leggi_csv("catalogo.csv")}
    scarti = leggi_csv("scarti.csv")
    carica = lambda n: json.load(open(f"{RISORSE}/{n}.json", encoding="utf-8"))
    lessico, bigrammi, forme, matrice = carica("lessico"), carica("bigrammi"), carica("forme"), carica("confusione")
    gen = Generatore(matrice, lessico, forme)
    Path("log").mkdir(exist_ok=True)

    for oid in a.opere:
        if catalogo[oid]["ruolo"] == "test" and (not a.test or a.verifica):
            sys.exit(f"{oid} è un test: serve --test, senza --verifica, solo per la valutazione finale")
        cart = Path(OUT, "seg", oid)
        if not cart.exists():
            sys.exit(f"manca {cart}: lancia prima segmenta.py")
        esclusi = {int(r["pagina"]) for r in scarti if r["opera"] == oid and r["pagina"].strip()}
        testi = {f.name: norm_ipotesi(f.read_text(encoding="utf-8")) for f in sorted(cart.glob("p*.txt"))}
        doc, esatto = Counter(), Counter()
        for nome, testo in testi.items():
            if int(nome[1:-4]) in esclusi:
                continue
            for t in TOKEN.findall(testo):
                if parola(t):
                    doc[t.lower()] += 1
                    esatto[t] += 1
        dec = Decisore(lessico, bigrammi, forme, gen, Rilevatore(lessico, forme, doc, esatto))

        out = Path(OUT, "corr", oid)
        out.mkdir(parents=True, exist_ok=True)
        st, registro = defaultdict(Counter), []
        corrette = corrette_mod = 0
        for nome, testo in testi.items():
            ms = list(TOKEN.finditer(testo))
            toks = [m.group() for m in ms]
            gold = None
            g = Path("gold", oid, nome)
            if a.verifica and g.exists() and int(nome[1:-4]) not in esclusi:
                gold = coppie_allineate(TOKEN.findall(norm_gold(g.read_text(encoding="utf-8"))), toks)
            pezzi, ultimo = [], 0
            for j, m in enumerate(ms):
                classe, d = dec.decidi(toks, j)
                giusta_in_origine = gold is not None and classe in SOSPETTE and gold[j] == toks[j]
                corrette += giusta_in_origine
                if d is None:
                    continue
                nuovo, regola, costo = d
                pezzi += [testo[ultimo:m.start()], nuovo]
                ultimo = m.end()
                e = esito(toks[j], nuovo, gold[j]) if gold is not None else "-"
                corrette_mod += giusta_in_origine
                st[classe][e] += 1
                registro.append(f"{nome[:-4]}\t{classe}\t{regola}\t{costo:.1f}\t{e}\t{toks[j]} -> {nuovo}")
            pezzi.append(testo[ultimo:])
            (out / nome).write_text("".join(pezzi) + "\n", encoding="utf-8")
        Path(f"log/corr_{oid}.txt").write_text("\n".join(registro) + "\n", encoding="utf-8")

        print(f"\n{oid}  parametri: {P}")
        colonne = ["giusta", "sovra-correzione", "errata->errata", "non valutata", "-"]
        print(f"  {'classe':<14}{'modifiche':>10}" + "".join(f"{c:>18}" for c in colonne[:4]))
        tot = Counter()
        for c in SOSPETTE:
            tot.update(st[c])
            print(f"  {c:<14}{sum(st[c].values()):>10}" + "".join(f"{st[c][x]:>18}" for x in colonne[:4]))
        print(f"  {'totale':<14}{sum(tot.values()):>10}" + "".join(f"{tot[x]:>18}" for x in colonne[:4]))
        if a.verifica and corrette:
            print(f"  parole corrette e sospette: {corrette}, modificate: {corrette_mod} "
                  f"(sovra-correzione {corrette_mod / corrette:.1%})")


if __name__ == "__main__":
    main()