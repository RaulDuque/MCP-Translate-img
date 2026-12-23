# Formatos JSON versionados

Todos os formatos têm `schema` e versão. A leitura recusa esquema desconhecido e versão maior incompatível. Nenhum deles guarda caminhos absolutos.

| Arquivo | Esquema | Versão | Produzido por |
|---|---|---|---|
| `analysis.json` | `mcp-translate-img/analysis` | 1.0 | `analyze` (Fase 2) e `pages/*.analysis.json` dos projetos |
| `translation.json`, `pages/*.translation.json` | `mcp-translate-img/translation` | 1.0 | `translate`, `project` |
| `project.json` | `mcp-translate-img/project` | 1.0 | `project` |
| `review.json` | `mcp-translate-img/review` | 1 | usuário / `review` (veja `docs/REVIEW.md`) |
| glossário | `mcp-translate-img/glossary` | 1 | usuário (veja `docs/GLOSSARIES.md`) |
| exportação da memória | `mcp-translate-img/memory` | 1 | `memory export` (veja `docs/TRANSLATION_MEMORY.md`) |
| `install.json` de pacote de tradução | `mcp-translate-img/mt-package` | 1 | `mt-models prepare` |
| `render.json`, `pages/*.render.json` | `mcp-translate-img/render` | 1.0 | `render`, `project render` (Fase 4) |
| `visual-review.json` | `mcp-translate-img/visual-review` | 1.0 | usuário / `visual` (veja `docs/VISUAL_REVIEW.md`) |

## `analysis.json` como entrada da tradução

A validação (`translation/analysis_input.py`) confere:
- esquema `mcp-translate-img/analysis` 1.x;
- ids de imagem (`img-NNNN`), nomes relativos seguros, SHA-256 e dimensões inteiras;
- ids de região e de grupo únicos (`[A-Za-z0-9_.-]{1,64}`);
- grupos que referenciam regiões existentes, com cada região em um único grupo;
- caixas dentro da imagem;
- texto com até 4000 caracteres e sem caracteres de controle;
- tags de idioma válidas e confiança entre 0 e 1;
- páginas não duplicadas;
- arquivo de até 256 MiB, sem link.

## Unidade de tradução (`units[]`)

| Campo | Conteúdo |
|---|---|
| `id`, `page_id`, `chapter_id`, `group_id`, `region_ids` | identificação |
| `bbox`, `reading_order`, `orientation`, `region_type`, `emotion` | posição e metadados (sem evidência: `unknown`/`none`); `bbox` é a união dos retângulos das regiões |
| `regions` | geometria original de cada região OCR: `id`, `bbox`, `polygon`, `text` (preservada para a Fase 4, também após união ou divisão) |
| `source_group_ids` | grupos da análise que formaram a unidade (vários após `review merge`) |
| `geometry_valid`, `geometry_issues` | geometria coerente com a página e com as regiões |
| `render_ready` | `true` só com texto final, sem pendências (`needs_review` falso) e geometria válida |
| `preserved_from_previous` | presente quando a nova tradução falhou e o resultado anterior íntegro foi mantido |
| `source_language`, `language_confidence`, `language_source` | idioma; `language_source` é `group` (detecção do grupo) ou `page` (herdado da página por frase curta). Com `--from`, o idioma informado prevalece |
| `target_language` | destino |
| `source_text` | texto do OCR |
| `source_text_corrected` | correção manual do OCR |
| `raw_translation` | saída do modelo (com glossário restaurado) |
| `styled_translation` | depois do perfil de estilo |
| `final_translation` | revisão manual |
| `status` | `translated`, `needs_review`, `failed`, `skipped`, `reviewed`, `approved` |
| `origin` | `machine`, `memory`, `manual`, `none` |
| `route` | pacotes usados (ex.: `["opus_ko_en", "en_pb"]`) |
| `needs_review`, `review_reasons`, `warnings` | alertas |
| `applied_rules`, `not_applied_rules` | rastreio do estilo (regras aplicadas e não aplicadas, com motivo) |
| `glossary_terms`, `glossary_violations` | glossário |
| `memory` | sugestão ou reaproveitamento da memória |
| `note` | nota da revisão |
| `linguistic_checks` | achados das verificações conservadoras (`code`, `message`, `severity`; `docs/LIMITATIONS.md` L38). `residual_language` traz `spans` (`start`, `end`, `text`, `reason`: `common`/`copied`) com as posições na tradução (004-B) |
| `alternatives` | (004-B, estratégia híbrida) outras traduções automáticas consideradas: `engine`, `text`, `checks`, `adopted`. Desde 004-C também `routed` (motivos do encaminhamento), `resolved`, `introduced`, `reason` (`resolves_routed_problem`, `no_routed_problem_resolved`, `introduces_problems`, `contextual_failed`, `contextual_unavailable`) e `divergent`. Nunca substituem tradução revisada ou aprovada |
| `source_alerts`, `source_suspect` | sinais de que a origem é arte/SFX lida pelo OCR (L39) |
| `classification` | (004-C §5) `{class, confidence, reasons, origin: auto\|manual, version}`; classes em `translation/classify.py` (`TEXT_CLASSES`). Corrigível em `review.json → text_class` |
| `preservation` | (004-C §6) `null` ou `{kind: policy\|user_approved, reason}`: a unidade fica no idioma original **de propósito**. Nunca conta como traduzida; falha técnica nunca vira preservação. Decisão em `review.json → preserve` (true/false) |

O texto a usar é `final_translation`, senão `styled_translation`, senão `raw_translation`.

## `translation.json` (comando `translate`)

```json
{
  "schema": "mcp-translate-img/translation", "schema_version": "1.0",
  "source": {"analysis_sha256": "…", "failed_pages": []},
  "settings": {"target_language": "pt-BR", "style": "pt-BR-v9", "glossary": {"sha256": "…"}},
  "provider": {"name": "argos-ct2", "runtime": {"ctranslate2": "4.9.4", "sentencepiece": "0.2.3"}, "…": "…"},
  "pages": [{"id": "img-0001", "path": "001.png", "chapter": ".", "sha256": "…", "units": []}],
  "summary": {"units": 12, "needs_review": 2, "by_status": {"translated": 10, "needs_review": 2}}
}
```

Nos projetos, cada página tem o próprio `pages/<caminho>.translation.json`: um objeto `page` e uma lista `units`, mais `settings`, `provider`, `orphans` e `summary`.

Para conferir um arquivo, use `translate-img project validate ARQ` ou `validate_translation(ARQ)`. A validação verifica:
- campos obrigatórios;
- ids repetidos;
- status válido;
- aprovada sem `final_translation`;
- tradução vazia;
- marcador `ZXQn` não restaurado.

## `analysis.json`: segunda passagem de OCR (004-C)

Campos novos por imagem: `regions[].ocr_pass` (`second`/`missing`; ausente = primeira), `regions[].strategy`, `regions[].first_pass_text`, `regions[].uncertain`, o bloco `ocr_second_pass` (OCR bruto da primeira passagem, tentativas, escolha e motivo) e `timing.ocr_second_pass_seconds`. Detalhes em [ADVANCED_OCR.md](ADVANCED_OCR.md). No manifesto: `settings.ocr_second_pass`, e por página `analysis_first_key` e `analysis_reused_first_pass`. Versões: `ENGINE_VERSION` `phase4-c1` e `RENDER_ENGINE_VERSION` `phase4-c2` (`c2`: eixo comum das linhas, L57, em 004-C §20). Projetos antigos são regravados sem nova tradução automática, porque as traduções anteriores são reaproveitadas.

## União virtual (004-C)

Arquivos em `virtual/<a>+<b>.virtual.{analysis,translation,render}.json`, mais as chaves `virtual` e `seams` em `project.json`, `pages[...].virtual_merged`, `pages[...].render.virtual_applied`, `translation.json → virtual_merged`, `render.json → key_components.virtual` e `render.json → virtual`. Formato completo em [VIRTUAL_PAGES.md](VIRTUAL_PAGES.md). `review.json → pages[...].seam_below` (`auto` | `independent`).

## `project.json`

| Campo | Conteúdo |
|---|---|
| `work` | `id`, `input_name` (só o nome), `input_kind` |
| `languages`, `style` (id + SHA-256), `glossary` (ids, SHA-256, arquivos só pelo nome) | configuração efetiva |
| `engines.ocr`, `engines.translation` | motores e modelos com versões e SHA-256 |
| `settings` | opções da execução (para `resume`) |
| `reading_order` | `ltr`/`rtl` |
| `chapters[]` | `{id, pages: [page_id…]}` em ordem natural |
| `pages{}` | por id: `path` relativo, `chapter`, `sha256`, `state`, `analysis_key`, `translation_key`, `units`, `needs_review`, `orphans`, `errors`, `seconds` |
| `summary` | páginas, estados, unidades, unidades a revisar |
| `history[]` | cada execução: processadas, reaproveitadas, falhas, ausentes, interrompida, segundos (últimas 200) |
| `future_states` | estados reservados (mantido por compatibilidade) |
| `work_mode` | `automatic`, `assisted` (padrão) ou `professional` (checkpoint 004-A) |
| `pages{}.review_digest` | conteúdo do `review.json` da página usado na tradução (edição posterior → obsoleta) |
| `pages{}.render`, `render_summary` | Fase 4: estado da renderização por página e resumo (veja `docs/PROJECTS.md`) |

## `render.json` (Fase 4)

Gravado ao lado de cada imagem renderizada (`pages/*.render.json` nos projetos). Não
contém caminhos absolutos: `page.path` e `output.file` são relativos.

| Campo | Conteúdo |
|---|---|
| `schema`, `schema_version` | `mcp-translate-img/render`, `1.0` |
| `created_at` | data UTC |
| `components` | versões: motor (`phase4-1`), detector de balões, OpenCV, numpy, Pillow |
| `render_key` | chave de cache (SHA-256). Muda com: motor, imagem, unidades, análise, correções visuais, perfil, fontes, inpainting, método de limpeza, `include_unreviewed` e camadas |
| `page` | `id`, `path`, `chapter`, `sha256`, `width`, `height`, `mode`, `conversions`, `exif_orientation`, `icc_profile` |
| `inputs` | `translation_sha256`, `analysis_sha256` |
| `settings` | `profile` (`id`, `sha256`), `clean_method`, `include_unreviewed`, `inpainting` (provedor, modelo, licença, SHA-256, `is_mock`), `layers` |
| `state` | `rendered`, `review`, `preserved`, `blocked` ou `failed` |
| `alerts` | alertas da página |
| `summary` | contagem de unidades por estado e `needs_review` |
| `check` | `ok`, `changed_pixels`, `changed_outside_authorized` (sempre 0 numa página gravada), `authorized_pixels`, `problems` |
| `geometry_issues` | problemas da validação geométrica |
| `bubbles[]` | `id`, `kind`, `shape`, `unit_ids`, `region_ids`, `bbox`, `polygon`, `usable_bbox`, `interior_pixels`, `usable_pixels`, `interior_sha256`, `background`, `background_std`, `background_share`, `colored`, `confidence`, `method`, `alerts` |
| `units[]` | ver abaixo |
| `output` | `file`, `sha256`, `bytes`, `format` (`png`), `mode` |
| `layers` | camadas gravadas (nome → arquivo relativo e SHA-256) |
| `metrics` | `seconds`, pixels alterados e autorizados, `output_bytes` |

Cada item de `units[]` traz:

- `unit_id`, `state`, `needs_review`, `bubble_id`, `kind`;
- `reasons[]`, por exemplo `overflow`, `unsafe_background`, `no_bubble_found`,
  `ai_inpainting`, `missing_glyphs`, `empty_mask` e `visual_lines_mismatch`;
- `text`: exatamente o texto desenhado;
- `masks`: pixels das máscaras autorizada, de remoção e de composição, além de
  `ink_fraction`, `manual`, `method`, `ink_color` e `alerts`;
- `clean`: `method`, `applied`, `reason`, `context_std` e `pixels`;
- `layout`: `font`, `size`, `vertical`, `fits`, `line_height`, `stroke_width`, `lines`
  e `reason`;
- `colors`: `fill`, `stroke`, `background` e `contrast`;
- `visual_review_version`: a versão da correção visual aplicada.

`render --validate` confere o esquema e recalcula o SHA-256 da origem e da saída.

### `key_components` e `machine_identity` (checkpoint 004-A)

`render.json` grava `key_components`. A `render_key` é o SHA-256 canônico desses
componentes:

- `engine`, `image`, `units` (digest das unidades), `analysis`;
- `visual_review` (digest da página);
- `profile` (`id`, `sha256`, `overridden`);
- `fonts` (`[ref, sha256]`), `inpainting`;
- `clean_method`, `include_unreviewed`, `layers`.

A exportação recalcula cada componente a partir do estado atual. Se algum diferir,
a página fica **obsoleta** (`docs/IMAGE_EXPORT.md`).

`translation.json` grava `machine_identity`: o digest do provedor, das rotas, dos
idiomas e do glossário. A tradução automática anterior de uma unidade só é
reaproveitada se essa identidade e a origem efetiva forem as mesmas.

## `visual-review.json` (Fase 4)

Correções visuais por página e unidade:

- fonte, tamanho, cor, contorno, rotação, deslocamento, linhas e espaçamentos;
- método de limpeza e ajustes de máscara (`removal_add` / `removal_subtract`);
- área e polígono do balão;
- marca: `approved`, `pending`, `preserve_original`, `do_not_translate` ou `locked`.

Cada alteração incrementa a `version` da unidade, acrescenta uma entrada a `history` e
guarda `basis`, a impressão digital da geometria. Quando a geometria muda, a correção
fica **obsoleta** e é listada em vez de aplicada. Detalhes em `docs/VISUAL_REVIEW.md`.

### 004-C: motor efetivo e tempos por etapa

- `project.json → settings`: com fallback explícito (`--contextual-fallback fast`),
  `contextual` é `off` e aparecem `contextual_requested` (o modo pedido) e
  `contextual_fallback_reason`.
- Relatório de `project run/resume` (`--json`): `stages` traz o tempo de parede por
  etapa (`ocr_first_pass_and_layout`, `ocr_second_pass`, `translation`,
  `virtual_union`; veja L66), e `llm_units` traz as unidades enviadas ao modelo local.

