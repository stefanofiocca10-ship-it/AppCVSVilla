#!/usr/bin/env python3
"""
Build onefile EXE (PyInstaller) for CVS VIAGGI.

Usage:
  python build_exe.py
  python build_exe.py --no-clean

Output:
  dist/CVS_VIAGGI.exe
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent
SPEC = ROOT / "cvs_viaggi.spec"
REQ = ROOT / "requirements.txt"
ASSETS = ROOT / "assets"
LOGO_JPG = ASSETS / "images.jpg"
ICON_ICO = ASSETS / "icon.ico"

# Dimensioni icona per Windows EXE (multi-size .ico)
ICON_SIZES = (256, 48, 32, 16)


def ensure_icon_ico() -> bool:
    """Converte assets/images.jpg in assets/icon.ico per l'icona dell'EXE."""
    try:
        from PIL import Image
    except ImportError:
        print("AVVISO: Pillow non installato. Installo Pillow per generare icon.ico...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "Pillow"], cwd=str(ROOT))
        from PIL import Image

    ASSETS.mkdir(parents=True, exist_ok=True)
    if LOGO_JPG.exists():
        img = Image.open(LOGO_JPG).convert("RGBA")
        if img.size != (256, 256):
            img = img.resize((256, 256), Image.Resampling.LANCZOS)
        img.save(ICON_ICO, format="ICO", sizes=[(s, s) for s in ICON_SIZES])
        print(f"OK: icona generata da logo: {ICON_ICO}")
    else:
        print(f"AVVISO: logo non trovato ({LOGO_JPG}), creo icona placeholder.")
        img = Image.new("RGBA", (256, 256), (135, 206, 235, 255))  # azzurro scudo
        img.save(ICON_ICO, format="ICO", sizes=[(s, s) for s in ICON_SIZES])
    return True


def run(cmd: list[str]) -> None:
    print(f"\n> {' '.join(cmd)}")
    subprocess.check_call(cmd, cwd=str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-clean", action="store_true", help="Skip --clean")
    args = parser.parse_args()

    if not SPEC.exists():
        print(f"ERRORE: file spec non trovato: {SPEC}")
        return 2

    # Icona EXE: genera assets/icon.ico dal logo assets/images.jpg
    ensure_icon_ico()

    # Dipendenze
    run([sys.executable, "-m", "pip", "install", "-r", str(REQ)])
    run([sys.executable, "-m", "pip", "install", "pyinstaller"])

    # Build
    cmd = ["pyinstaller", "--noconfirm"]
    if not args.no_clean:
        cmd.append("--clean")
    cmd.append(str(SPEC))
    run(cmd)

    exe = ROOT / "dist" / "CVS_VIAGGI.exe"
    if exe.exists():
        print(f"\nOK: build completata: {exe}")
        return 0

    print("\nBuild completata, ma EXE non trovato in dist/. Controlla l'output di PyInstaller.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

