from __future__ import annotations

from pathlib import Path

import pytest

from mcp_translate_img.config import (
    AppConfig,
    StyleProfile,
    list_styles,
    load_style,
    load_style_file,
)
from mcp_translate_img.errors import ConfigError, StyleProfileError
from tests.conftest import ROOT


def test_defaults_are_local_and_safe() -> None:
    cfg = AppConfig.from_env({})
    assert cfg.translator == "none"
    assert cfg.allow_remote_providers is False
    assert cfg.log_level == "INFO"


def test_from_env_reads_prefixed_variables(tmp_path: Path) -> None:
    cfg = AppConfig.from_env(
        {
            "MCP_TRANSLATE_IMG_LOG_LEVEL": "debug",
            "MCP_TRANSLATE_IMG_STYLES_DIR": str(tmp_path),
            "MCP_TRANSLATE_IMG_ALLOW_REMOTE": "sim",
            "MCP_TRANSLATE_IMG_MAX_FILES": "10",
            "MCP_TRANSLATE_IMG_MAX_IMAGE_PIXELS": "1_000_000",
        }
    )
    assert cfg.log_level == "DEBUG"
    assert cfg.styles_dir == tmp_path
    assert cfg.allow_remote_providers is True
    assert cfg.max_files == 10
    assert cfg.max_image_pixels == 1_000_000


@pytest.mark.parametrize(
    "env",
    [
        {"MCP_TRANSLATE_IMG_LOG_LEVEL": "loud"},
        {"MCP_TRANSLATE_IMG_ALLOW_REMOTE": "maybe"},
        {"MCP_TRANSLATE_IMG_MAX_FILES": "0"},
        {"MCP_TRANSLATE_IMG_MAX_FILES": "abc"},
        {"MCP_TRANSLATE_IMG_TRANSLATOR": "paid-cloud"},
    ],
)
def test_from_env_rejects_invalid(env: dict[str, str]) -> None:
    with pytest.raises(ConfigError):
        AppConfig.from_env(env)


def test_env_example_contains_no_secrets() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.strip() and not line.startswith("#") and "KEY" in line.upper():
            assert line.split("=", 1)[1].strip() == "", f"valor preenchido: {line}"
    # Todas as variáveis ativas do exemplo devem ser aceitas pela configuração.
    env = {
        k.strip(): v.strip()
        for k, _, v in (ln.partition("=") for ln in text.splitlines())
        if k.strip() and not k.startswith("#")
    }
    AppConfig.from_env(env)


def test_repository_pt_br_v9_profile_loads() -> None:
    profile = load_style_file(ROOT / "config" / "styles" / "pt-BR-v9.yaml")
    assert profile.id == "pt-BR-v9"
    assert profile.locale == "pt-BR"
    assert profile.case == "lower"
    assert profile.prefer["tá"] == "está"
    assert "motor de dobra" in profile.protected_terms
    assert profile.context_terms["noti"] == ("aviso", "relatório")
    assert profile.rendering["print_metadata_tags"] is False


def test_pt_br_v9_is_not_applied_to_other_languages() -> None:
    assert load_style("pt-BR-v9", target_language="pt-br").locale == "pt-BR"
    for other in ("en", "pt-PT", "es"):
        with pytest.raises(StyleProfileError, match="exclusivo"):
            load_style("pt-BR-v9", target_language=other)


def test_unknown_style_lists_available() -> None:
    with pytest.raises(StyleProfileError, match="pt-BR-v9"):
        load_style("inexistente")


def test_custom_styles_dir_takes_priority(tmp_path: Path) -> None:
    (tmp_path / "pt-BR-v9.yaml").write_text("id: pt-BR-v9\nlocale: pt-BR\n", encoding="utf-8")
    (tmp_path / "en-plain.yaml").write_text("id: en-plain\nlocale: en\n", encoding="utf-8")
    cfg = AppConfig(styles_dir=tmp_path)
    styles = list_styles(cfg)
    assert styles["pt-BR-v9"] == tmp_path / "pt-BR-v9.yaml"
    assert load_style("en-plain", "en", cfg).case == "preserve"


@pytest.mark.parametrize(
    ("content", "match"),
    [
        ("locale: en\n", "id"),
        ("id: x\nlocale: english\n", "locale"),
        ("id: x\nlocale: en\ncase: title\n", "case"),
        ("id: x\nlocale: en\nprefer: [a, b]\n", "prefer"),
        ("id: x\nlocale: en\nglossary: {g: abc}\n", "glossário"),
        ("- a\n- b\n", "mapeamento"),
        ("id: x\nlocale: [\n", "inválido"),
    ],
)
def test_invalid_profiles_rejected(tmp_path: Path, content: str, match: str) -> None:
    path = tmp_path / "x.yaml"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(StyleProfileError, match=match):
        load_style_file(path)


def test_profile_id_must_match_filename(tmp_path: Path) -> None:
    path = tmp_path / "a.yaml"
    path.write_text("id: b\nlocale: en\n", encoding="utf-8")
    with pytest.raises(StyleProfileError, match="nome do arquivo"):
        load_style_file(path)


def test_yaml_is_loaded_safely(tmp_path: Path) -> None:
    path = tmp_path / "x.yaml"
    path.write_text("id: x\nlocale: en\nbad: !!python/object/apply:os.system ['echo hi']\n")
    with pytest.raises(StyleProfileError):
        load_style_file(path)


def test_profile_roundtrip_to_dict() -> None:
    profile = StyleProfile.from_mapping({"id": "x", "locale": "EN", "extra_rule": True})
    data = profile.to_dict()
    assert data["locale"] == "en"
    assert data["rules"] == {"extra_rule": True}
