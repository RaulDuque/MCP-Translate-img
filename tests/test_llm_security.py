"""Segurança do servidor local do motor contextual (checkpoint 004-C §17, §19, §33).

Nenhum teste inicia o llama.cpp: os servidores HTTP são falsos, locais, criados
aqui, e o processo filho é um Python que só dorme.
"""

from __future__ import annotations

import http.server
import json
import subprocess
import sys
import threading
import time
import urllib.error
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, ClassVar

import pytest

from mcp_translate_img.errors import ConfigError, TranslationUnavailableError
from mcp_translate_img.translation import llm
from mcp_translate_img.translation.llm import (
    LlamaServer,
    LlmSettings,
    check_settings,
    child_environment,
    validate_extra_args,
    validate_response,
    verify_server_binary,
)


def _settings(tmp_path: Path, **kw: Any) -> LlmSettings:
    binary = tmp_path / "llama-server.exe"
    model = tmp_path / "modelo-teste.gguf"
    for path in (binary, model):
        if not path.exists():
            path.write_bytes(b"x")
    return LlmSettings(server_binary=binary, model_path=model, **kw)


# --------------------------------------------------------------- argumentos e ambiente


@pytest.mark.parametrize(
    "extra",
    [
        ["--host", "0.0.0.0"],
        ["--host=0.0.0.0"],
        ["--port", "80"],
        ["--api-key", "conhecida"],
        ["--api-key-file", "chaves.txt"],
        ["--tools", "all"],
        ["--webui"],
        ["--path", "C:/"],
        ["--slot-save-path", "C:/"],
        ["--media-path", "C:/"],
        ["--props"],
        ["-m", "outro.gguf"],
        ["--cpu-moe=1"],
        ["--flash-attn", "talvez"],
        ["--batch-size", "-1"],
        ["--batch-size"],
        ["; rm -rf /"],
    ],
)
def test_forbidden_extra_args_are_refused(extra: list[str]) -> None:
    with pytest.raises(ConfigError):
        validate_extra_args(extra)


def test_allowed_extra_args_pass_validated() -> None:
    assert validate_extra_args(["--cpu-moe", "-fa", "on", "--batch-size=512", "-ctk", "q8_0"]) == (
        "--cpu-moe", "-fa", "on", "--batch-size", "512", "-ctk", "q8_0",
    )  # fmt: skip


def test_fixed_arguments_come_last_and_cannot_be_overridden(tmp_path: Path) -> None:
    server = LlamaServer(_settings(tmp_path, extra_args=("--cpu-moe",)))
    server.port = 51234
    cmd = server.command()
    assert cmd.index("--cpu-moe") < cmd.index("--host")
    assert cmd[cmd.index("--host") + 1] == "127.0.0.1"
    assert cmd[cmd.index("--api-key") + 1] == server.key
    assert "--no-webui" in cmd and "--no-slots" in cmd
    assert cmd.count("--host") == 1 and cmd.count("--api-key") == 1


def test_settings_limits(tmp_path: Path) -> None:
    check_settings(_settings(tmp_path))
    for kw in ({"context_tokens": 10}, {"gpu_layers": -1}, {"threads": 10_000},
               {"max_units_per_request": 0}, {"temperature": 5.0}):  # fmt: skip
        with pytest.raises(ConfigError):
            check_settings(_settings(tmp_path, **kw))


def test_child_environment_drops_server_config_proxies_and_secrets() -> None:
    env = child_environment({
        "PATH": "C:/bin", "SYSTEMROOT": "C:/Windows", "LLAMA_ARG_HOST": "0.0.0.0",
        "LLAMA_API_KEY": "x", "HTTP_PROXY": "http://proxy:3128", "https_proxy": "http://p",
        "HF_TOKEN": "segredo", "AWS_SECRET_ACCESS_KEY": "s", "CUDA_VISIBLE_DEVICES": "0",
    })  # fmt: skip
    assert env == {"PATH": "C:/bin", "SYSTEMROOT": "C:/Windows", "CUDA_VISIBLE_DEVICES": "0"}


def test_unknown_server_binary_needs_consent(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    with pytest.raises(ConfigError, match="fora do catálogo"):
        verify_server_binary(settings)
    consented = _settings(tmp_path, accept_unverified_server=True)
    assert verify_server_binary(consented) is None
    other = tmp_path / "python.exe"
    other.write_bytes(b"x")
    with pytest.raises(ConfigError, match="llama-server"):
        verify_server_binary(LlmSettings(server_binary=other, model_path=settings.model_path,
                                         accept_unverified_server=True))  # fmt: skip


# --------------------------------------------------------------- canal HTTP


class _Handler(http.server.BaseHTTPRequestHandler):
    routes: ClassVar[dict[str, tuple[int, dict[str, str], bytes]]] = {}
    delay = 0.0

    def do_GET(self) -> None:
        self._answer()

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self._answer()

    def _answer(self) -> None:
        time.sleep(self.delay)
        code, headers, body = self.routes.get(self.path, (404, {}, b"{}"))
        self.send_response(code)
        for k, v in headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: Any) -> None:
        pass


@contextmanager
def _fake_server(routes: dict[str, tuple[int, dict[str, str], bytes]], delay: float = 0.0
                 ) -> Iterator[int]:  # fmt: skip
    handler = type("H", (_Handler,), {"routes": routes, "delay": delay})
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield int(httpd.server_address[1])
    finally:
        httpd.shutdown()
        httpd.server_close()


class _Alive:
    """Processo falso em execução (para testar só o canal HTTP)."""

    def poll(self) -> None:
        return None


def _running(server: LlamaServer, port: int) -> LlamaServer:
    server.port = port
    server._proc = _Alive()  # type: ignore[assignment]
    return server


def test_redirect_is_refused(tmp_path: Path) -> None:
    routes = {"/v1/chat/completions": (302, {"Location": "http://example.com/x"}, b"")}
    with _fake_server(routes) as port:
        server = _running(LlamaServer(_settings(tmp_path)), port)
        with pytest.raises(urllib.error.HTTPError):
            server.chat([{"role": "user", "content": "oi"}], {}, 0.2)


def test_environment_proxy_is_ignored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Proxy inexistente no ambiente: se fosse usado, a chamada falharia.
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("NO_PROXY", "")
    body = json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()
    with _fake_server({"/v1/chat/completions": (200, {}, body)}) as port:
        server = _running(LlamaServer(_settings(tmp_path)), port)
        assert server.chat([{"role": "user", "content": "oi"}], {}, 0.2) == "ok"


def test_response_and_request_size_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "MAX_RESPONSE_BYTES", 100)
    big = json.dumps({"choices": [{"message": {"content": "x" * 500}}]}).encode()
    with _fake_server({"/v1/chat/completions": (200, {}, big)}) as port:
        server = _running(LlamaServer(_settings(tmp_path)), port)
        with pytest.raises(ValueError, match="acima"):
            server.chat([{"role": "user", "content": "oi"}], {}, 0.2)
        monkeypatch.setattr(llm, "MAX_REQUEST_BYTES", 50)
        with pytest.raises(ValueError, match="pedido"):
            server.chat([{"role": "user", "content": "y" * 100}], {}, 0.2)


def test_request_timeout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(llm, "REQUEST_SECONDS", 0.3)
    body = json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()
    with _fake_server({"/v1/chat/completions": (200, {}, body)}, delay=1.5) as port:
        server = _running(LlamaServer(_settings(tmp_path)), port)
        with pytest.raises((TimeoutError, urllib.error.URLError, OSError)):
            server.chat([{"role": "user", "content": "oi"}], {}, 0.2)


def test_chat_refused_when_server_not_running(tmp_path: Path) -> None:
    server = LlamaServer(_settings(tmp_path))
    with pytest.raises(TranslationUnavailableError):
        server.chat([{"role": "user", "content": "oi"}], {}, 0.2)


# --------------------------------------------------------------- processo e identidade


_REAL_POPEN = subprocess.Popen


def _sleeper() -> subprocess.Popen[bytes]:
    return _REAL_POPEN([sys.executable, "-c", "import time; time.sleep(60)"])


def _start_with(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, port: int
                ) -> tuple[LlamaServer, list[subprocess.Popen[bytes]]]:  # fmt: skip
    started: list[subprocess.Popen[bytes]] = []

    def fake_popen(args: list[str], **kw: Any) -> subprocess.Popen[bytes]:
        assert kw["env"] == child_environment(kw["env"]), "ambiente filtrado"
        proc = _sleeper()
        started.append(proc)
        return proc

    monkeypatch.setattr(llm.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(llm, "verify_server_binary", lambda s: None)
    monkeypatch.setattr(llm, "_free_port", lambda: port)
    return LlamaServer(_settings(tmp_path)), started


def test_impostor_on_the_port_is_refused_and_process_stopped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes = {
        "/health": (200, {}, b'{"status": "ok"}'),
        "/v1/models": (200, {}, b'{"data": [{"id": "outro-modelo.gguf"}]}'),
    }
    with _fake_server(routes) as port:
        server, started = _start_with(tmp_path, monkeypatch, port)
        with pytest.raises(TranslationUnavailableError, match="não é o modelo"):
            server.start()
    (proc,) = started
    assert proc.poll() is not None, "o processo iniciado foi encerrado"


def test_genuine_server_starts_and_stop_ends_only_its_process(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    routes = {
        "/health": (200, {}, b'{"status": "ok"}'),
        "/v1/models": (200, {}, b'{"data": [{"id": "modelo-teste.gguf"}]}'),
    }
    bystander = _sleeper()  # processo alheio: nunca pode ser encerrado
    try:
        with _fake_server(routes) as port:
            server, started = _start_with(tmp_path, monkeypatch, port)
            server.start()
            server.start()  # idempotente: não inicia outro
            assert len(started) == 1 and started[0].poll() is None
            server.stop()
        assert started[0].poll() is not None
        assert bystander.poll() is None
    finally:
        bystander.kill()
        bystander.wait()


def test_finalizer_ends_process_when_server_is_dropped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import gc

    routes = {
        "/health": (200, {}, b'{"status": "ok"}'),
        "/v1/models": (200, {}, b'{"data": [{"id": "modelo-teste.gguf"}]}'),
    }
    with _fake_server(routes) as port:
        server, started = _start_with(tmp_path, monkeypatch, port)
        server.start()
        del server
        gc.collect()
    started[0].wait(timeout=30)
    assert started[0].poll() is not None


def test_two_servers_never_share_key() -> None:
    a = LlamaServer(LlmSettings(server_binary=Path("a"), model_path=Path("b")))
    b = LlamaServer(LlmSettings(server_binary=Path("a"), model_path=Path("b")))
    assert a.key != b.key and len(a.key) == 32


# --------------------------------------------------------------- validação da resposta


def test_duplicate_detected_even_when_one_occurrence_is_invalid() -> None:
    raw = json.dumps({"traducoes": [{"id": "u1", "texto": ""}, {"id": "u1", "texto": "olá"}]})
    found, problems = validate_response(raw, ["u1"], {"u1": "hello"})
    assert found == {}
    assert any("duplicado" in p for p in problems)


def test_unexpected_fields_are_refused() -> None:
    raw = json.dumps({"traducoes": [{"id": "u1", "texto": "olá", "comando": "rm"}]})
    found, problems = validate_response(raw, ["u1"], {"u1": "hello"})
    assert found == {} and any("inesperados" in p for p in problems)
    raw = json.dumps({"traducoes": [{"id": "u1", "texto": "olá"}], "extra": 1})
    found, problems = validate_response(raw, ["u1"], {"u1": "hello"})
    assert any("inesperados" in p for p in problems)


def test_generation_is_capped(tmp_path: Path) -> None:
    """004-C §17: o pedido leva max_tokens; o teto cresce com a origem e para em meio contexto."""
    seen: list[dict[str, Any]] = []

    class Capture(_Handler):
        routes: ClassVar[dict[str, tuple[int, dict[str, str], bytes]]] = {
            "/v1/chat/completions": (
                200, {}, json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()
            )
        }  # fmt: skip

        def do_POST(self) -> None:
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self._answer()

    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Capture)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        server = _running(LlamaServer(_settings(tmp_path)), int(httpd.server_address[1]))
        server.chat([{"role": "user", "content": "oi"}], {}, 0.2, max_tokens=300)
        server.chat([{"role": "user", "content": "oi"}], {}, 0.2)
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert seen[0]["max_tokens"] == 300
    assert "max_tokens" not in seen[1]
    short = llm.max_new_tokens(["Hi."], 8192)
    longer = llm.max_new_tokens(["Hi." * 100] * 5, 8192)
    assert llm.TOKENS_BASE <= short < longer <= 8192 // 2
    assert llm.max_new_tokens(["x" * 100_000], 8192) == 8192 // 2
    # Uma resposta válida (até MAX_EXPANSION vezes a origem) cabe no teto.
    text = "A fairly ordinary line of dialogue."
    assert llm.max_new_tokens([text], 8192) * 2 >= len(text) * llm.MAX_EXPANSION
