"""Verifica, ANTES de trocar de branch ou sincronizar, se arquivos locais podem sumir.

Incidente da Fase 2: ``git checkout main`` + ``git pull`` apagaram os atalhos
locais ``reference/*.url``. Eles estavam no ``.gitignore`` da branch atual, mas
eram rastreados pela ``main`` antiga. O Git trata arquivos ignorados como
descartáveis: ao fazer checkout de um commit que os rastreia, sobrescreve-os, e
ao avançar para um commit que os remove, apaga-os.

Uso (somente leitura; não altera nada, exceto com ``--backup``):

    python scripts/git_sync_guard.py origin/main
    python scripts/git_sync_guard.py origin/main --backup ../backup-local

Lista os arquivos locais **não rastreados ou ignorados** que existem em disco e
aparecem rastreados no destino ou em algum commit entre ``HEAD`` e o destino.
Com ``--backup DIR``, copia esses arquivos para ``DIR`` (fora do repositório),
preservando os caminhos relativos. Código de saída 1 = há arquivos em risco.

Este script nunca executa ``git clean``, ``git reset --hard``, checkout ou pull.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


def git(*args: str) -> list[str]:
    result = subprocess.run(
        ["git", "-c", "core.quotepath=off", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return [line for line in result.stdout.splitlines() if line]


def files_at_risk(target: str) -> list[str]:
    """Arquivos locais fora do controle do Git que o destino rastreia ou já rastreou."""
    local_only = set(git("ls-files", "--others", "--exclude-standard"))
    local_only |= set(git("ls-files", "--others", "--ignored", "--exclude-standard"))
    touched = set(git("ls-tree", "-r", "--name-only", target))
    touched |= set(git("log", "--format=", "--name-only", f"HEAD...{target}"))
    return sorted(p for p in local_only & touched if Path(p).is_file())


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("target", help="ref de destino, ex.: origin/main")
    parser.add_argument("--backup", type=Path, help="pasta (fora do repo) para copiar os arquivos")
    args = parser.parse_args()
    root = Path(git("rev-parse", "--show-toplevel")[0])
    at_risk = files_at_risk(args.target)
    if not at_risk:
        print(f"ok: nenhum arquivo local não rastreado é afetado por {args.target}")
        return 0
    print(f"ATENÇÃO: {len(at_risk)} arquivo(s) local(is) pode(m) ser sobrescrito(s) ou apagado(s):")
    for rel in at_risk:
        print(f"  {rel}")
    if args.backup:
        dest = args.backup.resolve()
        if dest == root or root in dest.parents:
            print("o backup deve ficar fora do repositório", file=sys.stderr)
            return 2
        for rel in at_risk:
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / rel, target)
        print(f"backup criado em {dest}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
