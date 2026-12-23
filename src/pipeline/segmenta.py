#!/usr/bin/env python3
"""Modulo 3: risolutore di segmentazione con programmazione dinamica:
    -unione di frammenti di parola attestati,
    -riparazione dei segni spuri secondo la tabella dei segni,
    -divisione dei run-on, esclusa per default.

Uso:
    python3 src/pipeline/segmenta.py ID [ID ...]                azioni unione e segno
    python3 src/pipeline/segmenta.py ID --azioni                unione,segno,divisione
    python3 src/pipeline/segmenta.py ID --verifica              confronto con il gold, solo dev e training
    python3 src/pipeline/segmenta.py ID --test                  solo per la valutazione finale
    
scrive OUT/seg/ID/pNNN.txt e log/seg_ID.txt
"""
import argparse
import itertools
import json
import re
import sys
from collections import Counter
from pathlib import Path
from config import RISORSE, ESCLUDI, OUT

from valuta import leggi_csv, norm_gold, norm_ipotesi

P = {
    "tau": 2,          # frequenza minima nel lessico per dire "attestato"
    "doc_min": 3,      # ripetizioni nell'OCR dell'opera per proteggere una forma
    "ignota": 1.0,     # costo di tenere un pezzo non attestato
    "unione": 0.4,     # costo di unire o riparare
    "segno": 0.2,      # costo aggiuntivo se c'è un segno spurio
    "peso_segno": 0.1, # peso del costo della tabella dei segni
    "divisione": 0.6,  # costo di dividere
    "tau_split": 50,   # frequenza minima di ciascuna parte di una divisione
    "len_split": 3,    # lunghezza minima di ciascuna parte
}
SPURI = set("-–—=:;.,|»>")
PAROLA = re.compile(r"[^\W\d_]+’?")


def scomponi(pezzo):
    i, j = 0, len(pezzo)
    while i < j and not pezzo[i].isalnum():
        i += 1
    while j > i and not (pezzo[j - 1].isalnum() or pezzo[j - 1] == "’"):
        j -= 1
    return pezzo[:i], pezzo[i:j], pezzo[j:]


class Risolutore:
    def __init__(self, lessico, segni, doc, azioni):
        self.L, self.S, self.doc, self.azioni = lessico, segni, doc, azioni

    def nota(self, w):
        w = w.lower()
        return self.L.get(w, [0])[0] >= P["tau"] or self.doc[w] >= P["doc_min"]

    def attestato(self, s):
        parti = re.findall(r"[^’]+’?", s)
        return bool(parti) and all(self.nota(p) for p in parti)

    def ripara(self, s):
        """Ogni segno spurio viene tolto o sostituito secondo risorse/segni.json."""
        pos = [i for i, ch in enumerate(s) if ch in SPURI]
        if not pos or len(pos) > 2:
            return None
        alternative = []
        for i in pos:
            alt = [(x["gold"], x["costo"]) for x in self.S.get(s[i], [])]
            if not any(g == "" for g, _ in alt):
                alt.append(("", 0.0))
            alternative.append(alt)
        migliore = None
        for scelte in itertools.product(*alternative):
            t, extra = list(s), 0.0
            for i, (g, c) in zip(pos, scelte):
                t[i] = g
                extra += c
            cand = "".join(t)
            if cand and self.attestato(cand) and (migliore is None or extra < migliore[1]):
                migliore = (cand, extra)
        return migliore

    def divisione(self, nucleo):
        if not nucleo.isalpha():
            return None
        migliore, punteggio = None, 0
        for k in range(P["len_split"], len(nucleo) - P["len_split"] + 1):
            a, b = nucleo[:k], nucleo[k:]
            f = min(self.L.get(a.lower(), [0])[0], self.L.get(b.lower(), [0])[0])
            if f >= P["tau_split"] and f > punteggio:
                migliore, punteggio = (a, b), f
        return migliore

    def risolvi(self, pezzi):
        n = len(pezzi)
        parti = [scomponi(p) for p in pezzi]
        INF = float("inf")
        costo, scelta = [0.0] + [INF] * n, [None] * (n + 1)
        for i in range(n):
            pre, nuc, suf = parti[i]
            ok = not nuc or self.attestato(nuc)
            opzioni = [(0.0 if ok else P["ignota"], pezzi[i], "tieni")]
            if not ok and "segno" in self.azioni:
                r = self.ripara(nuc)
                if r:
                    opzioni.append((P["unione"] + P["segno"] + P["peso_segno"] * r[1],
                                    pre + r[0] + suf, "segno interno"))
            if not ok and "divisione" in self.azioni:
                d = self.divisione(nuc)
                if d:
                    opzioni.append((P["divisione"], f"{pre}{d[0]} {d[1]}{suf}", "divisione"))
            c, testo, tipo = min(opzioni, key=lambda x: x[0])
            if costo[i] + c < costo[i + 1]:
                costo[i + 1], scelta[i + 1] = costo[i] + c, (i, testo, tipo)

            if "unione" not in self.azioni or not nuc:
                continue
            for span in (2, 3):            # 3 = frammento, segno isolato, frammento
                j = i + span
                if j > n:
                    break
                pre2, nuc2, suf2 = parti[j - 1]
                mezzo = suf + pre2
                if span == 3:
                    if parti[i + 1][1]:
                        continue
                    mezzo = suf + pezzi[i + 1] + pre2
                if not nuc2 or len(mezzo) > 2 or not set(mezzo) <= SPURI:
                    continue
                if self.attestato(nuc) and self.attestato(nuc2):
                    continue
                s = nuc + mezzo + nuc2
                c = testo = None
                if not any(ch in SPURI for ch in s):
                    if self.attestato(s):
                        c, testo = P["unione"], pre + s + suf2
                else:
                    r = self.ripara(s)
                    if r:
                        c = P["unione"] + P["segno"] + P["peso_segno"] * r[1]
                        testo = pre + r[0] + suf2
                if c is not None and costo[i] + c < costo[j]:
                    costo[j], scelta[j] = costo[i] + c, (i, testo, "unione")

        uscita, modifiche, j = [], [], n
        while j > 0:
            i, testo, tipo = scelta[j]
            uscita.append(testo)
            if tipo != "tieni":
                modifiche.append((" ".join(pezzi[i:j]), testo, tipo))
            j = i
        return " ".join(reversed(uscita)), list(reversed(modifiche))


def giudica(prima, dopo, gold):
    """Stima automatica: non sostituisce il controllo a mano."""
    p = [w.lower() for w in PAROLA.findall(prima)]
    d = [w.lower() for w in PAROLA.findall(dopo)]
    if p and all(w in gold for w in p):
        return "sbagliata"          # l'originale era già nel gold
    if d and all(w in gold for w in d):
        return "giusta"
    return "dubbia"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("opere", nargs="+")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--azioni", default="unione,segno")
    ap.add_argument("--verifica", action="store_true")
    a = ap.parse_args()
    azioni = set(a.azioni.split(","))

    catalogo = {r["id"]: r for r in leggi_csv("catalogo.csv")}
    scarti = leggi_csv("scarti.csv")
    lessico = json.load(open(f"{RISORSE}/lessico.json", encoding="utf-8"))
    f = Path(f"{RISORSE}/segni.json")
    segni = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    Path("log").mkdir(exist_ok=True)

    for oid in a.opere:
        if catalogo[oid]["ruolo"] == "test" and (not a.test or a.verifica):
            sys.exit(f"{oid} è un test: serve --test, senza --verifica, solo per la valutazione finale")
        esclusi = {int(r["pagina"]) for r in scarti if r["opera"] == oid and r["pagina"].strip()}
        pagine = {f.name: norm_ipotesi(f.read_text(encoding="utf-8"))
                  for f in sorted(Path("ocr", oid).glob("p*.txt"))}
        doc = Counter(w.lower() for nome, t in pagine.items()
                      if int(nome[1:-4]) not in esclusi for w in PAROLA.findall(t))
        r = Risolutore(lessico, segni, doc, azioni)
        out = Path(OUT, "seg", oid)
        out.mkdir(parents=True, exist_ok=True)
        registro, conteggi = [], Counter()
        for nome, testo in pagine.items():
            nuovo, modifiche = r.risolvi(testo.split())
            (out / nome).write_text(nuovo + "\n", encoding="utf-8")
            gold = set()
            g = Path("gold", oid, nome)
            if a.verifica and g.exists():
                gold = {w.lower() for w in PAROLA.findall(norm_gold(g.read_text(encoding="utf-8")))}
            for prima, dopo, tipo in modifiche:
                esito = giudica(prima, dopo, gold) if a.verifica and int(nome[1:-4]) not in esclusi else "-"
                conteggi[(tipo, esito)] += 1
                registro.append(f"{nome[:-4]}\t{tipo}\t{esito}\t{prima!r} -> {dopo!r}")
        Path(f"log/seg_{oid}.txt").write_text("\n".join(registro) + "\n", encoding="utf-8")
        print(f"{oid}  azioni: {sorted(azioni)}")
        for tipo in sorted({t for t, _ in conteggi}):
            riga = "  ".join(f"{e} {k}" for (t, e), k in sorted(conteggi.items()) if t == tipo)
            print(f"  {tipo}: {riga}")


if __name__ == "__main__":
    main()