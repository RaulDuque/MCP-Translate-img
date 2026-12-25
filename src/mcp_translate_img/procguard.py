"""Processos auxiliares presos ao processo principal (004-D §33, limitação L64).

Um servidor local (``llama-server``) iniciado pelo programa não pode sobreviver a
ele. A saída normal, a exceção e o Ctrl+C já encerram o filho (``weakref.finalize``
e ``atexit``). Este módulo cobre o encerramento **abrupto** do processo principal
(gerenciador de tarefas, ``kill -9``, queda):

- **Windows**: o filho entra num *Job Object* com
  ``JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE``. O único identificador do job fica com
  este processo; quando ele morre, por qualquer motivo, o Windows fecha o
  identificador e encerra todos os processos do job.
- **Linux**: o filho pede ao kernel ``PR_SET_PDEATHSIG`` (``SIGKILL``) logo antes
  do ``exec``; quando a *thread* que o criou morre, o filho recebe ``SIGKILL``.
- **Outros sistemas** (macOS): sem garantia. ``guard_supported()`` devolve False e
  a limitação fica documentada.

Só atinge o processo iniciado por este módulo. Nada aqui procura ou encerra
processos por nome.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
from collections.abc import Callable, Sequence
from typing import Any

logger = logging.getLogger(__name__)

#: Identificadores dos jobs abertos (ficam vivos enquanto este processo viver).
_JOBS: list[Any] = []
_LOCK = threading.Lock()

_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_JOB_OBJECT_EXTENDED_LIMIT_INFORMATION = 9
_PR_SET_PDEATHSIG = 1


def guard_supported() -> bool:
    """True quando o encerramento abrupto do principal também encerra o filho."""
    return sys.platform == "win32" or sys.platform.startswith("linux")


def _linux_preexec() -> Callable[[], None] | None:
    if not sys.platform.startswith("linux"):
        return None
    import ctypes
    import signal

    libc = ctypes.CDLL(None, use_errno=True)
    parent = os.getpid()

    def preexec() -> None:  # pragma: no cover - roda no filho, entre fork e exec
        libc.prctl(_PR_SET_PDEATHSIG, int(signal.SIGKILL), 0, 0, 0)
        if os.getppid() != parent:  # o pai morreu antes do prctl
            os._exit(1)

    return preexec


def _windows_job(proc: subprocess.Popen[bytes]) -> bool:  # pragma: no cover - só Windows
    if sys.platform != "win32":  # também orienta o mypy em outros sistemas
        return False
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _BasicLimit(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class _IoCounters(ctypes.Structure):
        _fields_ = [(name, ctypes.c_uint64) for name in (
            "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
            "ReadTransferCount", "WriteTransferCount", "OtherTransferCount",
        )]  # fmt: skip

    class _ExtendedLimit(ctypes.Structure):
        _fields_ = [
            ("BasicLimitInformation", _BasicLimit),
            ("IoInfo", _IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    kernel32.SetInformationJobObject.argtypes = (
        wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
    )  # fmt: skip
    kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

    job = kernel32.CreateJobObjectW(None, None)
    if not job:
        return False
    info = _ExtendedLimit()
    info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    ok = kernel32.SetInformationJobObject(
        job, _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)
    )
    handle = int(getattr(proc, "_handle", 0))
    if ok and handle and kernel32.AssignProcessToJobObject(job, handle):
        with _LOCK:
            _JOBS.append(job)
        return True
    kernel32.CloseHandle(job)
    return False


def spawn_guarded(
    args: Sequence[str],
    *,
    env: dict[str, str] | None = None,
    stdout: Any = subprocess.DEVNULL,
    stderr: Any = subprocess.DEVNULL,
) -> tuple[subprocess.Popen[bytes], bool]:
    """Inicia ``args`` preso a este processo. Devolve (processo, vínculo garantido).

    Sem garantia (sistema sem suporte ou falha da API), o processo continua sendo
    encerrado na saída normal pelo chamador; o retorno ``False`` deve ser registrado.
    """
    preexec = _linux_preexec()
    proc: subprocess.Popen[bytes] = subprocess.Popen(
        list(args), stdout=stdout, stderr=stderr, env=env, preexec_fn=preexec
    )
    if sys.platform == "win32":
        bound = _windows_job(proc)
        if not bound:
            logger.warning("não foi possível vincular o processo %s a um Job Object", proc.pid)
        return proc, bound
    return proc, preexec is not None
