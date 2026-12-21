"""Gerenciamento de modelos: checksum, preparo explícito, nenhum download implícito."""

from __future__ import annotations

import hashlib
import io
import json
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from mcp_translate_img.errors import OcrUnavailableError
from mcp_translate_img.ocr import models as m


def _block_network(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    calls: list[str] = []

    def forbidden(request: Any, *args: Any, **kwargs: Any) -> Any:
        calls.append(str(getattr(request, "full_url", request)))
        raise AssertionError("acesso à rede não permitido neste teste")

    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    return calls


def test_catalog_is_consistent() -> None:
    for model in m.CATALOG.values():
        assert len(model.sha256) == 64 and model.size > 0
        assert model.url.startswith("https://")
        assert model.url.endswith(model.filename)
    for profile in m.PROFILES.values():
        roles = {m.CATALOG[key].role for key in (profile.det, profile.cls, profile.rec)}
        assert roles == {"det", "cls", "rec"}


def test_default_models_dir_outside_repo() -> None:
    repo = Path(__file__).resolve().parents[1]
    assert repo not in m.default_models_dir().resolve().parents


def test_resolve_never_downloads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _block_network(monkeypatch)
    with pytest.raises(OcrUnavailableError, match="models prepare --profile multi"):
        m.resolve_models("multi", tmp_path)
    assert calls == []


def test_unknown_profile() -> None:
    with pytest.raises(OcrUnavailableError, match="desconhecido"):
        m.get_profile("klingon")


def test_prepare_multi_offline_from_wheel(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("rapidocr", reason="extra [ocr] não instalado")
    calls = _block_network(monkeypatch)
    manifest = m.prepare_models(["multi"], tmp_path, allow_download=False)
    assert calls == [], "perfil multi vem do wheel rapidocr, sem rede"
    assert manifest["profiles"] == ["multi"]
    assert {f["obtained_by"] for f in manifest["files"]} == {"copied_from_rapidocr_wheel"}
    for record in manifest["files"]:
        assert record["license"] == "Apache-2.0"
        path = tmp_path / record["file"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == record["sha256"]
    on_disk = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert on_disk["schema"] == "mcp-translate-img/models"
    prepared = m.resolve_models("multi", tmp_path)
    assert prepared.det.name == "PP-OCRv6_det_small.onnx"
    # Segunda execução: nada a fazer.
    again = m.prepare_models(["multi"], tmp_path, allow_download=False)
    assert {f["obtained_by"] for f in again["files"]} == {"already_present"}


def test_corrupted_model_detected(tmp_path: Path) -> None:
    model = m.CATALOG["cls_ppocr_mobile_v2"]
    (tmp_path / model.filename).write_bytes(b"x" * model.size)
    status = m.check_file(model, tmp_path)
    assert not status.ok and status.problem == "SHA-256 divergente"
    (tmp_path / model.filename).write_bytes(b"short")
    assert "tamanho" in (m.check_file(model, tmp_path).problem or "")


def test_korean_without_download_permission(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _block_network(monkeypatch)
    monkeypatch.setattr(m, "_bundled_path", lambda _model: None)
    with pytest.raises(OcrUnavailableError, match="download foi desativado"):
        m.prepare_models(["korean"], tmp_path, allow_download=False)
    assert calls == []


class _FakeResponse(io.BytesIO):
    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def test_download_verifies_checksum(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    payload = b"modelo-falso" * 100
    good_sha = hashlib.sha256(payload).hexdigest()
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: _FakeResponse(payload))
    target = tmp_path / "model.onnx"
    m._download("https://example.invalid/model.onnx", target, good_sha, len(payload))
    assert target.read_bytes() == payload
    bad = tmp_path / "bad.onnx"
    with pytest.raises(OcrUnavailableError, match="SHA-256"):
        m._download("https://example.invalid/model.onnx", bad, "0" * 64, len(payload))
    assert not bad.exists()
    assert not list(tmp_path.glob("*.part")), "arquivo parcial removido"


def test_download_size_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    payload = b"x" * 5000
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: _FakeResponse(payload))
    with pytest.raises(OcrUnavailableError, match="tamanho esperado"):
        m._download("https://example.invalid/m.onnx", tmp_path / "m.onnx", "0" * 64, 100)
    assert not list(tmp_path.iterdir())


def test_status_reports_profiles(tmp_path: Path) -> None:
    status = m.models_status(tmp_path)
    assert set(status["profiles"]) == {"multi", "korean"}
    assert status["profiles"]["multi"]["ready"] is False
