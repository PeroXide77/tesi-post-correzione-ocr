"""OCR di un'opera a partire dal DjVu:
    -conversione pagina per pagina con DjVuLibre, senza salvare le immagini,
    -riconoscimento con Tesseract, modello ita_old di sistema, --psm 6,
    -le pagine già presenti vengono saltate, quelle non elaborabili segnalate.

Uso:
    python3 src/preprocessing/ocr_opera.py ID                  tutte le pagine di sorgenti/ID.djvu
    python3 src/preprocessing/ocr_opera.py ID PRIMA ULTIMA     solo un intervallo di pagine
    
scrive ocr/ID/pNNN.txt
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

LANG = "ita_old"
PSM = "6"
TESSDATA = "/usr/share/tesseract-ocr/5/tessdata"

if len(sys.argv) < 2:
    sys.exit("uso: python3 ocr_opera.py ID [PRIMA ULTIMA]")
opera = sys.argv[1]
djvu = Path("sorgenti") / f"{opera}.djvu"
if not djvu.exists():
    sys.exit(f"manca {djvu}")

out = Path("ocr") / opera
out.mkdir(parents=True, exist_ok=True)

n_tot = int(subprocess.run(["djvused", "-e", "n", str(djvu)],
                           capture_output=True, text=True, check=True).stdout.strip())
primo = int(sys.argv[2]) if len(sys.argv) > 2 else 1
ultimo = int(sys.argv[3]) if len(sys.argv) > 3 else n_tot
env = {**os.environ, "TESSDATA_PREFIX": TESSDATA}

errori = []
with tempfile.TemporaryDirectory() as tmp:
    for n in range(primo, ultimo + 1):
        destinazione = out / f"p{n:03d}.txt"
        if destinazione.exists():
            continue
        ppm = Path(tmp) / f"p{n:03d}.ppm"
        ddj = subprocess.run(["ddjvu", "-format=ppm", f"-page={n}", str(djvu), str(ppm)],
                             capture_output=True, text=True)
        if ddj.returncode != 0 or not ppm.exists():
            errori.append(n)
            print(f"p{n:03d}: ddjvu non esporta la pagina -> {ddj.stderr.strip()}")
            continue
        r = subprocess.run(["tesseract", str(ppm), "stdout", "-l", LANG, "--psm", PSM], capture_output=True, text=True, env=env)
        ppm.unlink(missing_ok=True)
        if r.returncode != 0:
            errori.append(n)
            print(f"p{n:03d}: errore tesseract -> {r.stderr.strip()}")
            continue
        destinazione.write_text(r.stdout, encoding="utf-8")
        print(f"p{n:03d} ok")

print("fatto")
if errori:
    print("pagine con errore:", errori)