"""004-D §33: processo auxiliar preso ao principal, inclusive em encerramento abrupto."""

from __future__ import annotations

import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from mcp_translate_img.procguard import guard_supported, spawn_guarded

psutil = pytest.importorskip("psutil")

SLEEPER = [sys.executable, "-c", "import time; time.sleep(120)"]


def _alive(pid: int) -> bool:
    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def _wait_dead(pid: int, seconds: float = 15.0) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not _alive(pid):
            return True
        time.sleep(0.2)
    return False


def _parent(tmp_path: Path) -> subprocess.Popen[str]:
    script = tmp_path / "parent.py"
    script.write_text(
        textwrap.dedent(
            f"""
            import sys, time
            sys.path.insert(0, {str(Path(__file__).resolve().parents[1] / "src")!r})
            from mcp_translate_img.procguard import spawn_guarded
            proc, bound = spawn_guarded({SLEEPER!r})
            print(proc.pid, int(bound), flush=True)
            time.sleep(120)
            """
        ),
        encoding="utf-8",
    )
    return subprocess.Popen([sys.executable, str(script)], stdout=subprocess.PIPE, text=True)


@pytest.mark.skipif(not guard_supported(), reason="sem vínculo de processos neste sistema")
def test_child_dies_when_parent_is_killed_abruptly(tmp_path: Path) -> None:
    outsider = subprocess.Popen(SLEEPER)  # processo de terceiros: não pode ser atingido
    parent = _parent(tmp_path)
    try:
        assert parent.stdout is not None
        pid_text, bound = parent.stdout.readline().split()
        child = int(pid_text)
        assert bound == "1", "o vínculo deve ser garantido neste sistema"
        assert _alive(child)
        parent.kill()  # TerminateProcess / SIGKILL: sem finalizadores, sem atexit
        parent.wait(timeout=10)
        assert _wait_dead(child), "o filho sobreviveu ao encerramento abrupto do principal"
        assert _alive(outsider.pid), "processo que não pertence ao programa foi encerrado"
    finally:
        for p in (parent, outsider):
            if p.poll() is None:
                p.kill()
                p.wait(timeout=10)


def test_normal_termination_still_works() -> None:
    proc, _bound = spawn_guarded(SLEEPER)
    try:
        assert _alive(proc.pid)
    finally:
        proc.terminate()
        proc.wait(timeout=10)
    assert not _alive(proc.pid)
