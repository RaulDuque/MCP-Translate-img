"""Ponto de entrada do .exe (PyInstaller): abre a interface em janela."""

import sys

from mcp_translate_img.gui.app import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
