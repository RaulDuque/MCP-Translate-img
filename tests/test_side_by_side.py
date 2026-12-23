"""Extração lado a lado: imagem original intacta à esquerda, original e tradução à direita."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from mcp_translate_img.translation.side_by_side import build_side_by_side
from tests.test_analysis import FakeEngine
from tests.test_cli import run_cli
from tests.test_render_io import make_work, run_translation
from tests.test_safe_output import snapshot
from tests.test_virtual_chain import _run as run_chain
from tests.test_virtual_chain import _tables
from tests.test_virtual_chain import _work as chain_work


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_side_by_side_copies_images_untouched_and_lists_texts(tmp_path: Path) -> None:
    work, out = tmp_path / "Obra", tmp_path / "Obra-PTBR"
    engine = make_work(work, 2, 2)
    run_translation(work, out, engine)
    before = snapshot(work)
    report = build_side_by_side(out, source=work)
    assert snapshot(work) == before, "originais intactos"
    assert (report.chapters, report.images, report.units) == (2, 4, 4)
    dest = out / "exports" / "lado-a-lado"
    for original in work.rglob("*.png"):
        copy = dest / "imagens" / original.relative_to(work)
        assert _sha(copy) == _sha(original), "cópia idêntica byte a byte"
    page = (dest / "Capítulo_001.html").read_text(encoding="utf-8")
    assert "PAGE 1 OK" in page and 'class="card' in page
    for control in (
        'data-filter="speech"',
        'data-filter="untr"',
        'id="overlay"',
        'id="font"',
        'id="ovnew"',
        'id="ovdel"',
        'id="pickbg"',
        'id="rot"',
        'id="ovexport"',
    ):
        assert control in page, control
    assert "http://" not in page and "https://" not in page, "nenhum recurso externo"
    assert 'class="box"' in page and "imagens/Capítulo 001/001.png" in page
    assert "pendente de revisão" in page, "tradução automática aparece como pendente"
    # Script só embutido: nada carregado de fora, nenhuma requisição de rede.
    assert "<script src" not in page and "fetch(" not in page and "XMLHttpRequest" not in page
    index = (dest / "index.html").read_text(encoding="utf-8")
    assert "Capítulo_001.html" in index and "Capítulo_002.html" in index


def test_side_by_side_escapes_text_and_reruns(tmp_path: Path) -> None:
    work, out = tmp_path / "Obra", tmp_path / "Obra-PTBR"
    engine = make_work(work, 1, 1)
    run_translation(work, out, engine)
    path = next((out / "pages").rglob("*.translation.json"))
    # Texto hostil não vira HTML (o arquivo é regravado só para o teste; SHA conferido).
    from mcp_translate_img.translation import project as pj

    data = json.loads(path.read_text(encoding="utf-8"))
    data["units"][0]["final_translation"] = "<img src=x onerror=alert(1)>"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    manifest = pj.load_manifest(out)
    assert manifest is not None
    (entry,) = manifest["pages"].values()
    entry["translation_sha256"] = _sha(path)
    pj._save_manifest(out, manifest)
    build_side_by_side(out, source=work)
    page = next((out / "exports" / "lado-a-lado").glob("Cap*.html")).read_text("utf-8")
    assert "<img src=x" not in page and "&lt;img src=x" in page
    again = build_side_by_side(out, source=work)
    assert again.images == 1


def test_destination_inside_the_original_folder_is_refused(tmp_path: Path) -> None:
    import pytest

    from mcp_translate_img.errors import InputValidationError

    work, out = tmp_path / "Obra", tmp_path / "Obra-PTBR"
    run_translation(work, out, make_work(work, 1, 1))
    with pytest.raises(InputValidationError, match="dentro da pasta da obra"):
        build_side_by_side(out, source=work, destination=work / "x")


def test_virtual_unit_is_listed_once_with_boxes_in_each_file(tmp_path: Path) -> None:
    work = chain_work(tmp_path)
    out = tmp_path / "saida"
    run_chain(work, out, FakeEngine(_tables()))
    report = build_side_by_side(out, source=work)
    page = (out / "exports" / "lado-a-lado" / "Cap-1.html").read_text(encoding="utf-8")
    assert page.count("WE SAIL AT NOON WITH THE TIDE") == 1, "uma linha, sem duplicação"
    assert "balão em mais de uma imagem" in page
    assert page.count('class="box"') >= 3, "caixa em cada uma das três imagens"
    assert report.images == 4


def test_cli(tmp_path: Path) -> None:
    work, out = tmp_path / "Obra", tmp_path / "Obra-PTBR"
    run_translation(work, out, make_work(work, 1, 1))
    res = run_cli("project", "side-by-side", str(out), "--input", str(work), "--json")
    assert res.returncode == 0, res.stderr
    assert json.loads(res.stdout)["images"] == 1
