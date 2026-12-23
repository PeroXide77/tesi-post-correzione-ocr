"""Conteggio delle parole per il triage delle pagine:
    -unisce le lettere spaziate dei titoli,
    -ricompone gli apostrofi spezzati,
    -ignora i segni isolati.

Uso:
    importato da report.py, non si lancia da solo
    non va usato per la valutazione: nasconderebbe gli errori di segmentazione
"""
import re

APOSTROFO = re.compile(r"[‘ʼ']")
APOSTROFO_SPEZZATO = re.compile(r"(?<=\w)’ +(?=\w)")
LETTERE_SPAZIATE = re.compile(r"(?<!\S)(?:[A-ZÀ-Ý] ){2,}[A-ZÀ-Ý][.,;:!?]?(?!\S)")
SEGNI_ISOLATI = re.compile(r"(?<!\S)[|’\"“”]+(?!\S)")


def normalizza_per_conteggio(t):
    t = APOSTROFO.sub("’", t)
    t = APOSTROFO_SPEZZATO.sub("’", t)
    t = LETTERE_SPAZIATE.sub(lambda m: m.group(0).replace(" ", ""), t)
    t = SEGNI_ISOLATI.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def conta_parole(testo):
    return len(re.findall(r"\w+", normalizza_per_conteggio(testo)))