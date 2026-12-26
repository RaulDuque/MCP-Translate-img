"""Tarefas longas da interface: a própria linha de comando, numa thread.

A interface não reimplementa o pipeline. Cada tarefa chama ``cli.main(argv)``
com os mesmos argumentos que uma pessoa digitaria. Assim valem as mesmas
validações, consentimentos e proteções (regras 17 a 26). A saída de texto da
tarefa vira linhas de progresso para o painel.

Só uma tarefa roda por vez. Cancelar é cooperativo: a próxima linha de progresso
escrita pela tarefa levanta :class:`JobCancelled`, que segue o mesmo caminho de
um Ctrl+C. O manifesto é gravado, os servidores locais são encerrados e a
retomada continua de onde parou.
"""

from __future__ import annotations

import io
import sys
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any, TextIO

MAX_LINES = 5000


class JobCancelled(KeyboardInterrupt):
    # Subclasse de KeyboardInterrupt: segue o mesmo caminho seguro do Ctrl+C.
    """Cancelamento pedido pela interface."""


class JobBusyError(RuntimeError):
    """Já existe uma tarefa em execução."""


@dataclass
class Job:
    id: int
    title: str
    argv: tuple[str, ...]
    lines: list[str] = field(default_factory=list)
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    exit_code: int | None = None
    cancelled: bool = False
    error: str | None = None
    #: Ação extra depois do sucesso (por exemplo, renderizar as páginas aplicadas).
    then: tuple[tuple[str, ...], ...] = ()

    @property
    def done(self) -> bool:
        return self.finished_at is not None

    def view(self, since: int = 0) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "argv": list(self.argv),
            "lines": self.lines[since:],
            "next": len(self.lines),
            "done": self.done,
            "exit_code": self.exit_code,
            "cancelled": self.cancelled,
            "error": self.error,
            "seconds": round((self.finished_at or time.time()) - self.started_at, 1),
        }


class _Tee(io.TextIOBase):
    """Fluxo de texto que transforma a saída da tarefa em linhas de progresso."""

    def __init__(self, runner: JobRunner, fallback: TextIO | None) -> None:
        self._runner = runner
        # No .exe sem console, sys.stdout pode ser None.
        self._fallback: TextIO = fallback if fallback is not None else io.StringIO()
        self._buffer = ""

    def writable(self) -> bool:
        return True

    def write(self, text: str) -> int:
        if threading.current_thread() is not self._runner.thread:
            return self._fallback.write(text)  # outras threads: saída original
        self._buffer += text
        while "\n" in self._buffer:
            line, self._buffer = self._buffer.split("\n", 1)
            self._runner.add_line(line.rstrip("\r"))
        if self._runner.cancel_requested:
            raise JobCancelled("cancelado na interface")
        return len(text)

    def flush(self) -> None:
        if self._buffer and threading.current_thread() is self._runner.thread:
            self._runner.add_line(self._buffer)
            self._buffer = ""

    @property
    def encoding(self) -> str:  # type: ignore[override]
        return "utf-8"


def _default_cli(argv: Sequence[str]) -> int:
    from mcp_translate_img.cli import main

    return main(list(argv))


class JobRunner:
    """Executa uma tarefa por vez e guarda as linhas de saída."""

    def __init__(self, cli: Callable[[Sequence[str]], int] | None = None) -> None:
        self._cli = cli or _default_cli
        self._lock = threading.Lock()
        self._jobs: dict[int, Job] = {}
        self._next_id = 1
        self.current: Job | None = None
        self.thread: threading.Thread | None = None
        self.cancel_requested = False

    def add_line(self, line: str) -> None:
        job = self.current
        if job is not None and len(job.lines) < MAX_LINES:
            job.lines.append(line)

    def start(self, title: str, argv: Sequence[str], *, then: Sequence[Sequence[str]] = ()) -> Job:
        with self._lock:
            if self.current is not None and not self.current.done:
                raise JobBusyError(f"aguarde a tarefa em andamento: {self.current.title}")
            job = Job(self._next_id, title, tuple(argv), then=tuple(tuple(t) for t in then))
            self._next_id += 1
            self._jobs[job.id] = job
            self.current = job
            self.cancel_requested = False
            self.thread = threading.Thread(target=self._run, args=(job,), daemon=True)
            self.thread.start()
            return job

    def _run(self, job: Job) -> None:
        old_out, old_err = sys.stdout, sys.stderr
        sys.stdout = _Tee(self, old_out)
        sys.stderr = _Tee(self, old_err)
        try:
            code = 0
            for step in (job.argv, *job.then):
                self.add_line("$ translate-img " + " ".join(_quote(a) for a in step))
                code = int(self._cli(step) or 0)
                if code != 0:
                    break
            job.exit_code = code
        except JobCancelled:
            job.cancelled = True
            job.exit_code = 130
            self.add_line("tarefa cancelada; a retomada continua de onde parou")
        except SystemExit as exc:  # argparse em argumentos inválidos
            job.exit_code = exc.code if isinstance(exc.code, int) else 2
        except Exception as exc:  # erro inesperado: registra e devolve ao painel
            job.error = f"{type(exc).__name__}: {exc}"
            job.exit_code = 1
            self.add_line("erro: " + job.error)
        finally:
            for stream in (sys.stdout, sys.stderr):
                if isinstance(stream, _Tee):
                    stream.flush()
            sys.stdout, sys.stderr = old_out, old_err
            job.finished_at = time.time()

    def cancel(self) -> bool:
        job = self.current
        if job is None or job.done:
            return False
        self.cancel_requested = True
        self.add_line("cancelamento pedido; aguardando um ponto seguro…")
        return True

    def get(self, job_id: int) -> Job | None:
        return self._jobs.get(job_id)

    def wait(self, timeout: float | None = None) -> None:
        thread = self.thread
        if thread is not None:
            thread.join(timeout)


def _quote(arg: str) -> str:
    return f'"{arg}"' if (" " in arg or not arg) else arg
