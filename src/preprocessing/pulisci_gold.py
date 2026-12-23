"""Costruzione del gold a partire dal wikitesto:
    -rimozione di tag, link, immagini e commenti,
    -regole generiche per i template (testo conservato, unito o eliminato),
    -intestazione corrente e note a piè di pagina conservate,
    -template sconosciuti e markup residuo segnalati nel registro.

Uso:
    python3 src/preprocessing/pulisci_gold.py ID
    legge gold/ID/raw/pNNN.wiki, scrive gold/ID/pNNN.txt e log/ID_gold.txt
    non va lanciato sulle opere di test: il loro gold è bloccato dalle impronte
"""
import html
import re
from pathlib import Path
import sys

OPERA = sys.argv[1]
RAW = Path("gold") / OPERA / "raw"
OUT = Path("gold") / OPERA

# Template con testo: argomento da conservare (0 = primo, -1 = ultimo),
# oppure una stringa che sostituisce il template.
# Regola: intero = indice tra gli argomenti posizionali (0 primo, 1 secondo, -1 ultimo);
#         stringa = testo che sostituisce il template.
# Gli argomenti con nome (v=1, margine=2em, file=...) vengono sempre scartati.
TEMPLATE_KEEP = {
    "AutoreCitato": -1, "TestoCitato": -1, "W": -1, "Wl": -1, "Ac": -1,
    "Pt": 0,
    "Ec": 0,                 
    "Centrato": 0, "Ct": 0, "A_destra": 0, "A destra": 0, "Blocco a destra": 0, "Blocco centrato": 0, "Blocco centrato": 0, 
    "Larger": 0, "Smaller": 0, "X-larger": 0, "Xx-larger": 0, "Xxx-larger": 0,
    "§": 1,                   
    "Nop": "", "Nbsp": " ", "Spazi": " ",
    "TestoAssente": -1, "AutoreIgnoto": -1,
    "X-smaller": 0, "Nowrap": 0, "C": 0, "Center": 0,
    "Capolettera": 0, "Pg": 0,
    "Nota": 1,                
}

TEMPLATE_DELETE = {
    "RigaIndice", "Type", "Rule", "R", "FI", "Indentatura", "Ni",
    "Nota separata", "Sezione note", "Blocco centrato/inizio", "Fine blocco",
    "NessunaIndentatura", "No rientro", "Gap",
}

TEMPLATE_JOIN = {"RigaIntestazione", "PieDiPagina"}
MAIUSCOLETTO = {"Sc"}
NOMINATO = re.compile(r"^\s*[A-Za-z_ ]+\s*=")

TEMPLATE_RE = re.compile(r"\{\{\s*([^{}|]+?)\s*(?:\|([^{}]*))?\}\}")
TAG_NOISE = re.compile(
    r"</?(section|dl|dd|div|font|span|center|references|poem|noinclude)[^>]*>"
    r"|<pagequality[^>]*/>"
)
SPAZIATE = re.compile(r"(?<!\w)(?:[A-ZÀ-Ý] )+[A-ZÀ-Ý](?!\w)")


def sostituisci_template(testo, sconosciuti):
    def repl(m):
        nome = m.group(1).strip()
        chiave = nome[:1].upper() + nome[1:]
        args = m.group(2).split("|") if m.group(2) is not None else []
        pos = [a for a in args if not NOMINATO.match(a)]
        if chiave in TEMPLATE_DELETE:
            return ""
        if chiave in MAIUSCOLETTO:
            return (m.group(2) or "").upper()
        if chiave in TEMPLATE_JOIN:
            return " ".join(a.strip() for a in pos if a.strip())
        if chiave in TEMPLATE_KEEP:
            regola = TEMPLATE_KEEP[chiave]
            if isinstance(regola, str):
                return regola
            return pos[regola] if -len(pos) <= regola < len(pos) else ""
        sconosciuti.add(nome)
        return m.group(0)

    while True:
        nuovo = TEMPLATE_RE.sub(repl, testo)
        if nuovo == testo:
            return testo
        testo = nuovo


def pulisci_testo(s, sconosciuti):
    # apertura di blocco poetico senza chiusura sulla stessa riga
    s = re.sub(r"\{\{\s*Blocco centrato\s*\|\s*<poem>", "", s)
    if s.count("{{") > s.count("}}"):   # blocco aperto qui e chiuso nella pagina dopo
        s = re.sub(r"\{\{\s*[Bb]locco (?:centrato|a destra)\s*\|", "", s, count=1)
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)                         # commenti
    s = re.sub(r"<includeonly>.*?</includeonly>", "", s, flags=re.S)     # non stampato
    s = re.sub(r"\[\[\s*(?:Immagine|File|Image)\s*:[^\]]*\]\]", "", s, flags=re.I)  # immagini
    s = re.sub(r"</?(i|b|big|small|nowiki)>", "", s)                     # formattazione
    s = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", s)   # link: testo visualizzato
    s = re.sub(r"</?noinclude>", "\n", s)     # intestazione e corpo su righe distinte
    s = re.sub(r"<br\s*/?>", "\n", s)
    s = re.sub(r"<nowiki\s*/>", "", s)              # marcatore vuoto, nessun testo
    s = re.sub(r"</?p\b[^>]*>", "\n", s)            # paragrafi HTML: diventano a capo
    s = re.sub(r"</poem>\s*\}\}", "", s)
    s = TAG_NOISE.sub("", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = sostituisci_template(s, sconosciuti)
    s = re.sub(r"\{\{\s*[Bb]locco (?:centrato|a destra)\s*\|", "", s)    # blocco rimasto aperto
    if "{{" not in s:                   # chiusura di un blocco aperto nella pagina prima
        s = s.replace("}}", "")
    s = re.sub(r"'{2,}", "", s)
    s = re.sub(r"[‘ʼ']", "’", s)
    return s


def unisci_titolo_spaziato(riga, uniti):
    parti = re.split(r"\s{2,}", riga.strip())
    out, cambiata = [], False
    for p in parti:
        nuovo = SPAZIATE.sub(lambda m: m.group(0).replace(" ", ""), p)
        if nuovo != p:
            cambiata = True
        out.append(nuovo)
    if cambiata:
        uniti.append(riga.strip())
    return " ".join(out)


def pulisci(wiki):
    avvisi = []
    sconosciuti = set()

    t = wiki
    note = re.findall(r"<ref[^>]*>(.*?)</ref>", t, flags=re.S)
    corpo = re.sub(r"<ref[^>]*>.*?</ref>", "", t, flags=re.S)

    corpo = pulisci_testo(corpo, sconosciuti)
    note = [pulisci_testo(n, sconosciuti).strip() for n in note]
    note = [n for n in note if n]
    testo = corpo + ("\n\n" + "\n\n".join(note) if note else "")
    testo = re.sub(r"(?m)^[ \t]*_{3,}[ \t]*$", "", testo)

    uniti = []
    righe = [re.sub(r"[ \t]+", " ", unisci_titolo_spaziato(r, uniti)).strip()
             for r in testo.splitlines()]
    testo = re.sub(r"\n{3,}", "\n\n", "\n".join(righe)).strip() + "\n"

    if note:
        avvisi.append(f"{len(note)} note a piè di pagina incluse in fondo")
    for r in uniti:
        avvisi.append(f"titolo spaziato unito: {r!r}")
    if sconosciuti:
        avvisi.append(f"template non gestiti: {sorted(sconosciuti)}")
    residui = sorted(set(re.findall(r"\{\{|\}\}|\[\[|\]\]|\{\||\|\}|<[^>]*>|&[#\w]+;", testo)))
    if residui:
        avvisi.append(f"markup residuo: {residui}")
    if not testo.strip():
        avvisi.append("pagina vuota")
    return testo, avvisi


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    files = sorted(RAW.glob("p*.wiki"))
    rapporto = []
    for f in files:
        testo, avvisi = pulisci(f.read_text(encoding="utf-8"))
        (OUT / f"{f.stem}.txt").write_text(testo, encoding="utf-8")
        rapporto += [f"{f.name}: {a}" for a in avvisi]
        Path("log").mkdir(exist_ok=True)
        Path(f"log/{OPERA}_gold.txt").write_text("\n".join(rapporto) or "nessun problema",
                                             encoding="utf-8")


if __name__ == "__main__":
    main()