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
| `future_states` | estados reservados para a Fase 4 |
