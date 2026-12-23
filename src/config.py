"""Impostazioni comuni, modificabili con variabili d'ambiente:
    -RISORSE, cartella delle risorse (default: risorse),
    -ESCLUDI, opere di training da escludere dalle risorse, separate da virgola (default: nessuna),
    -OUT, cartella delle uscite della pipeline (default: out).

Uso:
    importato dagli altri script, non si lancia da solo
    RISORSE=risorse_cv/ID ESCLUDI=ID OUT=out_cv/ID python3 src/...   validazione incrociata
"""
import os
from pathlib import Path

RISORSE = Path(os.environ.get("RISORSE", "risorse"))
ESCLUDI = {x for x in os.environ.get("ESCLUDI", "").split(",") if x}
OUT = Path(os.environ.get("OUT", "out"))