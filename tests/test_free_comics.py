"""F4-02: lista fixa dos quadrinhos de licença livre e métricas da avaliação (sem rede)."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_manifest_pins_every_planned_file() -> None:
    fetch = _script("fetch_free_comics")
    manifest = json.loads((ROOT / "evaluation" / "free_comics.json").read_text("utf-8"))
    assert manifest["license"] == "CC-BY-4.0" and "David Revoy" in manifest["attribution"]
    planned = {f["path"]: f["url"] for f in fetch._plan(manifest)}
    pinned = {f["path"]: f for f in manifest["files"]}
    assert planned.keys() == pinned.keys()
    for path, entry in pinned.items():
        assert entry["url"] == planned[path]
        assert entry["url"].startswith("https://www.peppercarrot.com/")
        assert len(entry["sha256"]) == 64 and entry["size"] > 0


def test_fetch_refuses_other_hosts() -> None:
    fetch = _script("fetch_free_comics")
    with pytest.raises(ValueError, match="fora da lista"):
        fetch._get("https://example.com/x.jpg")


def test_chrf_orders_translations() -> None:
    chrf = _script("eval_free_comics").chrf
    reference = "Você até pensou em trazer uma poção!"
    assert chrf(reference, reference) == 100.0
    good = chrf("Você até pensou em trazer uma poção.", reference)
    bad = chrf("You even thought of bringing a potion!", reference)
    assert 80 < good < 100 and bad < good
    assert chrf("", reference) == 0.0
