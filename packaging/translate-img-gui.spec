# PyInstaller: interface em janela do MCP Translate IMG (modo pasta, sem console).
# Gere com: python scripts/build_exe.py   (docs/GUI.md)
# Nenhum modelo, peso ou imagem de obra entra no pacote: os modelos continuam na
# pasta de modelos do usuário e são preparados pelo painel "Modelos".
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent  # noqa: F821 - definido pelo PyInstaller

datas = collect_data_files("mcp_translate_img")
for src, dest in (("config/styles", "styles"), ("config/render", "render"),
                  ("config/sfx", "sfx"), ("assets/fonts", "fonts")):
    datas.append((str(ROOT / src), f"mcp_translate_img/_data/{dest}"))
datas.append((str(ROOT / "LICENSE"), "."))
datas.append((str(ROOT / "docs" / "THIRD_PARTY_LICENSES.md"), "."))

binaries = []
hiddenimports = collect_submodules("mcp_translate_img")
for package in ("rapidocr", "ctranslate2", "py3langid", "onnxruntime", "webview"):
    d, b, h = collect_all(package)
    datas += d
    binaries += b
    hiddenimports += h
hiddenimports += ["sentencepiece", "cv2", "fontTools", "yaml", "clr"]

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "gui_main.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest", "matplotlib", "IPython", "torch"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="MCP-Translate-IMG",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="MCP-Translate-IMG", upx=False)  # noqa: F821
