from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from mcp_translate_img import __version__
from mcp_translate_img.cli import main
from mcp_translate_img.validation import sha256_file


def run_cli(*args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    """Executa a CLI num processo real (como o usuário faria)."""
    full_env = {k: v for k, v in os.environ.items() if not k.startswith("MCP_TRANSLATE_IMG_")}
    full_env["PYTHONIOENCODING"] = "utf-8"
    full_env.update(env or {})
    return subprocess.run(
        [sys.executable, "-m", "mcp_translate_img", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        env=full_env,
        timeout=60,
        check=False,
    )


def test_help_in_subprocess() -> None:
    result = run_cli("--help")
    assert result.returncode == 0
    assert "usage: translate-img" in result.stdout
    assert "AINDA NÃO" in result.stdout
    assert "--dry-run" in result.stdout


def test_version_in_subprocess() -> None:
    result = run_cli("--version")
    assert result.returncode == 0
    assert result.stdout.strip() == f"translate-img {__version__}"


def test_missing_arguments_is_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["somefile.png"])
    assert excinfo.value.code == 2
    assert "--to" in capsys.readouterr().err


def test_invalid_log_level_is_usage_error() -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--log-level", "LOUD", "--list-styles"])
    assert excinfo.value.code == 2


def test_list_styles_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--list-styles", "--json"]) == 0
    styles = json.loads(capsys.readouterr().out)
    assert {"id": "pt-BR-v9", "locale": "pt-BR"}.items() <= styles[0].items()


def test_show_config_json(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--show-config", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["allow_remote_providers"] is False
    assert data["translator"] == "none"


def test_invalid_env_config_exits_2(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MCP_TRANSLATE_IMG_MAX_FILES", "zero")
    assert main(["--show-config"]) == 2
    assert "MAX_FILES" in capsys.readouterr().err


def test_dry_run_json(png: Path, out_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = sha256_file(png)
    code = main(
        [
            str(png),
            "--to",
            "pt-BR",
            "--output",
            str(out_dir),
            "--style",
            "pt-BR-v9",
            "--dry-run",
            "--json",
        ]
    )
    assert code == 0
    data = json.loads(capsys.readouterr().out)
    assert data["dry_run"] is True
    assert data["job"]["style_id"] == "pt-BR-v9"
    assert data["job"]["sha256"] == before
    assert sha256_file(png) == before
    assert not out_dir.exists()


def test_dry_run_text_in_subprocess(png: Path, out_dir: Path) -> None:
    result = run_cli(str(png), "-t", "en", "-o", str(out_dir), "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "plano validado" in result.stdout
    assert "auto -> en" in result.stdout


def test_without_dry_run_exits_3_and_writes_nothing(png: Path, out_dir: Path) -> None:
    before = (sha256_file(png), png.stat().st_mtime_ns)
    result = run_cli(str(png), "--to", "pt-BR", "--output", str(out_dir))
    assert result.returncode == 3
    assert "não implementada" in result.stderr
    assert "Traceback" not in result.stderr
    assert (sha256_file(png), png.stat().st_mtime_ns) == before
    assert not out_dir.exists()


def test_incompatible_style_exits_2(png: Path, out_dir: Path) -> None:
    result = run_cli(str(png), "--to", "en", "--output", str(out_dir), "--style", "pt-BR-v9")
    assert result.returncode == 2
    assert "exclusivo de pt-BR" in result.stderr


@pytest.mark.parametrize(
    "case",
    ["missing_input", "bad_language", "output_is_input", "output_next_to_original"],
)
def test_validation_errors_exit_2(png: Path, out_dir: Path, case: str) -> None:
    args = {
        "missing_input": [
            str(png.with_name("missing.png")),
            "--to",
            "en",
            "--output",
            str(out_dir),
        ],
        "bad_language": [str(png), "--to", "english", "--output", str(out_dir)],
        "output_is_input": [str(png), "--to", "en", "--output", str(png)],
        "output_next_to_original": [str(png), "--to", "en", "--output", str(png.parent)],
    }[case]
    assert main([*args, "--dry-run"]) == 2


def test_console_script_installed() -> None:
    scripts = Path(sys.executable).parent
    candidates = [scripts / "translate-img", scripts / "translate-img.exe"]
    exe = next((c for c in candidates if c.exists()), None)
    if exe is None:
        pytest.skip("script de console não encontrado junto ao interpretador")
    result = subprocess.run([str(exe), "--version"], capture_output=True, text=True, check=False)
    assert result.returncode == 0
    assert __version__ in result.stdout
