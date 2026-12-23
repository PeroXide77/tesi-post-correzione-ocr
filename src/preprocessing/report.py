"""Triage delle pagine di un'opera, confrontando parole del gold e dell'OCR:
    -ok,
    -verifica: scarto superiore al 20%,
    -candidato_scarto: gold con meno di 5 parole,
    -scartata: pagina presente in scarti.csv.

Uso:
    python3 src/preprocessing/report.py ID                     riepilogo per stato
    python3 src/preprocessing/report.py ID --da-controllare    elenco delle pagine da guardare
    
legge catalogo.csv e scarti.csv, stampa solo a schermo
"""
import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

from conteggio import conta_parole

SOGLIA_VUOTA, TOL = 5, 0.2


def leggi_csv(nome):
    with open(nome, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("id")
    ap.add_argument("--da-controllare", action="store_true")
    a = ap.parse_args()

    cat = [r for r in leggi_csv("catalogo.csv") if r["id"] == a.id]
    if not cat:
        sys.exit(f"'{a.id}' non presente in catalogo.csv")
    n_pag = int(cat[0]["pagine_totali"])
    scarti = {int(r["pagina"]): r["motivo"].strip()
              for r in leggi_csv("scarti.csv")
              if r["opera"] == a.id and r["pagina"].strip()}

    gold_dir, ocr_dir = Path("gold") / a.id, Path("ocr") / a.id
    numeri = sorted({int(f.stem[1:]) for d in (gold_dir, ocr_dir) for f in d.glob("p*.txt")})
    if len(numeri) != n_pag:
        print(f"attenzione: {len(numeri)} pagine nei file, il catalogo ne dichiara {n_pag}")
    righe = []
    for n in numeri:
        p = f"p{n:03d}.txt"
        g, o = gold_dir / p, ocr_dir / p
        ng = conta_parole(g.read_text(encoding="utf-8")) if g.exists() else None
        no = conta_parole(o.read_text(encoding="utf-8")) if o.exists() else None
        if n in scarti:
            stato = "scartata"
        elif ng is None:
            stato = "gold_mancante"
        elif ng < SOGLIA_VUOTA:
            stato = "candidato_scarto"
        elif no is None:
            stato = "ocr_mancante"
        elif abs(no / ng - 1) > TOL:
            stato = "verifica"
        else:
            stato = "ok"
        righe.append((n, stato, ng, no))

    print(f"{a.id}: {n_pag} pagine")
    for s, k in Counter(r[1] for r in righe).most_common():
        print(f"  {s}: {k}")
    if a.da_controllare:
        print(f"\n{'pag':>5}  {'stato':<16}{'gold':>6}{'ocr':>6}")
        for n, s, ng, no in righe:
            if s not in ("ok", "scartata"):
                print(f"{n:>5}  {s:<16}{ng!s:>6}{no!s:>6}")
    fuori = [n for n in scarti if n not in numeri]
    if fuori:
        print("attenzione, scarti fuori intervallo:", fuori)


if __name__ == "__main__":
    main()