"""Gera o .exe da interface (Windows) com PyInstaller.

Uso (no ambiente do projeto, com os extras instalados):

    python -m pip install -e ".[ocr,translate,render,exe]"
    python scripts/build_exe.py

Saída: dist/MCP-Translate-IMG/MCP-Translate-IMG.exe (pasta inteira = programa).
Os modelos não entram no pacote; o usuário os prepara no painel "Modelos".
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    spec = ROOT / "packaging" / "translate-img-gui.spec"
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--distpath", str(ROOT / "dist"), "--workpath", str(ROOT / "build"),
           str(spec)]  # fmt: skip
    print(" ".join(cmd), flush=True)
    code = subprocess.call(cmd, cwd=ROOT)
    exe = ROOT / "dist" / "MCP-Translate-IMG" / "MCP-Translate-IMG.exe"
    if code == 0 and exe.is_file():
        print(f"pronto: {exe}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
