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
| `ocr-verification.json` | `mcp-translate-img/ocr-verification` | 1.0 | `project verify-ocr` (004-D; veja o fim deste documento) |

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
| `origin` | `machine`, `memory`, `manual`, `sfx_glossary` (004-D), `none` |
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

**Balões criados à mão (Fase 6):** `review.json → pages[...].add` é uma lista de `{"id": "m001", "bbox": {"x", "y", "width", "height"}, "text": "<texto de origem>"}`. Cada item vira a unidade `<página>/m001`, com uma região retangular `m001.r1` (polígono igual ao retângulo). Essa região não existe na análise: a validação de geometria aceita só esse espaço de nomes e esse formato. Numa área sem texto a apagar (`empty_mask`), nada é removido e a área marcada é a autorizada para escrever (`masks.method = manual_blank`); `check_page` continua obrigatório.

**Cortes da imagem final (Fase 6):** `visual-review.json → pages[...].cuts` é uma lista de faixas `[y0, y1]` (largura inteira, até 64, unidas e ordenadas) removidas só da imagem traduzida. A verificação de pixels (`check`) é feita na página inteira, antes do corte; `render.json → output.cuts` e `output.height` registram o corte. Cortar a página inteira é recusado.

**Redesenhar (Fase 6):** `visual-review.json → pages[...].redraw` é uma lista (até 256) de traços de pincel `{"radius": r, "points": [[x, y], ...]}` em pixels da imagem original (raio 2–300, até 4096 pontos por traço). A área pintada é reconstruída na renderização, antes do texto novo, com o provedor de inpainting configurado (`--inpainting migan`) ou, sem ele, com o Telea do OpenCV. Ela entra na máscara autorizada, e a verificação de pixels continua valendo. Traços feitos sobre outra versão da imagem são ignorados.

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

## Alterações do checkpoint 004-D

Nenhum esquema mudou de versão: todos os campos novos são **opcionais** e só
aparecem quando a função correspondente foi usada. Arquivos anteriores continuam
legíveis sem migração. O caminho inverso não vale: `review.json` e
`visual-review.json` recusam campos desconhecidos, então uma versão anterior do
programa recusa arquivos que já usam os campos novos.

### `ocr-verification.json` (novo, raiz do projeto)

Gravado por `translate-img project verify-ocr` (`ocr/verify.py`). Só as unidades com
origem suspeita (ou já verificadas antes) e sem correção manual da origem são relidas.

| Campo | Tipo | Significado |
|---|---|---|
| `schema`, `schema_version` | texto | `mcp-translate-img/ocr-verification`, `1.0` |
| `engines` | lista de objetos | identidade dos motores usados (`name`, `family` e, conforme o motor, `detector`, `model`, `mmproj`; só nomes de arquivo). Motores diferentes na execução seguinte → tudo é relido |
| `updated_at` | texto (UTC) | última gravação |
| `summary` | objeto | contagem de unidades por estado |
| `units` | objeto | por id de unidade, o registro abaixo |

Registro por unidade (`ocr/reconcile.py`, `RECONCILE_VERSION = "1"`):

| Campo | Tipo | Significado |
|---|---|---|
| `version` | texto | versão da reconciliação |
| `state` | texto | `manual`, `confirmed`, `contested`, `same_family_only`, `suggestion_only`, `disagreement`, `no_text`, `unread` |
| `text` | texto ou `null` | leitura escolhida; `null` sem concordância |
| `supported_by` | lista | famílias que sustentam o texto (vazia sem escolha) |
| `lifts_suspicion` | booleano | `true` só em `manual` e `confirmed` |
| `reason` | texto | explicação legível |
| `readings[]` | lista | cada leitura: `engine`, `family`, `model`, `profile`, `kind` (`visual`/`visual_llm`), `text`, `confidence` (ou `null`), `confidence_scale`, `preprocessing`, `seconds` e, se houver, `geometry`, `warnings`, `limitations`, `extra`. A primeira é sempre a da primeira passagem (`engine: "primeira-passagem"`) |
| `same_as_source` | booleano | o texto escolhido é igual (normalizado) ao `source_text` |
| `source_digest` | texto | 16 hex do SHA-256 do `source_text` lido; registro de outro texto é ignorado |
| `failures` | lista de texto | motores que falharam neste recorte (opcional) |

**`contested`:** duas famílias concordam, mas um terceiro motor de outra família,
capaz de ler a escrita em questão, vê **outra escrita** (2 letras ou mais). Nada é
confirmado; a suspeita continua.

**Compatibilidade:** sem o arquivo, nada muda. Arquivo ilegível ou com outro `schema`
é ignorado com aviso (a versão não é conferida). O digest dos registros só entra na
chave de tradução quando há registros, então projetos sem verificação mantêm as
chaves antigas.

### Unidade de tradução (`translation.json`, `pages/*.translation.json`)

| Campo | Tipo | Significado | Sem o campo |
|---|---|---|---|
| `ocr_verification` | objeto (opcional) | efeito da verificação nesta unidade: `state`, `supported_by` e, se `confirmed`, `lifted` (alertas de suspeita retirados; entra `ocr_verified` em `source_alerts`) **ou** `suggestion` (leitura confirmada diferente; nada é trocado) | unidade não verificada |
| `sfx` | objeto (opcional) | adaptação de efeito sonoro pelo glossário (`translation/sfx.py`, versão `"1"`): `original`, `reading`, `adaptation`, `entry`, `type` (`sound`/`voice`/`mimetic`), `sound`, `equivalent`, `alternatives` e, se houver, `notes` | efeito não adaptado |
| `origin: "sfx_glossary"` | texto | texto veio do glossário de SFX. Com `equivalent: true`, a unidade recebe `preservation: {kind: "policy", …}` e conta como concluída, não como traduzida | — |
| `alternatives[].stage` | inteiro (opcional) | estágio da cascata (1 ou 2) em que o registro foi feito | modo `hybrid` ou anterior ao 004-D |
| `alternatives[].replaced_by` | texto (opcional) | o motor indicado substituiu este texto (o registro guarda o texto anterior, com `adopted: false`) | — |
| `alternatives[].routed` | lista | pode conter `user_requested` (pessoa pediu o motor contextual; adoção com `reason: "user_requested"`, desde que não introduza problema) | — |

Nível da página:

- `cascade_context` (lista, só em `contextual: cascade`): falas deixadas como
  contexto para as páginas seguintes. É sempre a do estágio 1; o estágio 2 a relê
  do arquivo.
- `settings.sfx` (`{target, entries, version}` ou `null`) e
  `settings.ocr_verification` (número de registros, só quando existe).
- Chave de tradução: ganha `sfx` (digest do glossário de SFX, quando ligado e
  existente) e `ocr_verification` (digest da verificação, quando existe). Com o
  glossário de SFX ligado por padrão, páginas de destinos que têm glossário
  (hoje `pt-BR`) ficam obsoletas uma vez. A tradução automática anterior é
  reaproveitada se a `machine_identity` não mudou.
- Uma unidade cuja tradução atual veio de um motor de revisão (`replaced_by`) não é
  reaproveitada como saída do motor rápido.

### Escolha de motor por unidade (`review.json`)

| Campo | Tipo | Significado | Sem o campo |
|---|---|---|---|
| `units[...].engine` | `"fast"` ou `"contextual"` | motor pedido para a retradução (L65). `fast`: a unidade nunca vai ao modelo. `contextual`: vai ao 1º modelo de revisão mesmo sem problema detectado (só com projeto em `hybrid` ou `cascade`; origem suspeita e texto revisado ficam de fora) | roteamento automático |

Gravado por `editor.request_retranslation(..., engine=...)` ou à mão. O comando
`review retranslate` não grava esse campo. O editor expõe o valor como
`engine_requested`. O campo entra no `page_digest`, então mudar a escolha torna a
tradução da página obsoleta.

### Cascata (`project.json`)

| Campo | Tipo | Significado |
|---|---|---|
| `settings.contextual` | texto | ganha o valor `cascade` |
| `settings.cascade_model` | texto (opcional) | nome do arquivo do 2º modelo (só em `cascade`) |
| `settings.sfx_glossary` | booleano | glossário de SFX ligado; ausente = `true` na retomada |
| `cascade.models` | lista | nomes dos dois modelos |
| `cascade.stage` | 1, 2 ou 3 | estágio atual (a retomada continua dele); 3 = concluída, e a execução seguinte recomeça pelo estágio 1 reaproveitando as páginas concluídas |
| `cascade.stage2_reviser` | lista de objetos | identidade dos motores do estágio 2 da última cascata concluída |
| `cascade.stage1_started_at`, `stage1_finished_at`, `stage2_finished_at` | texto (UTC) | marcos de tempo |
| `cascade.stage1_summary` | objeto | `processed`, `reused`, `failed` do estágio 1 |
| `cascade.stage1_cache_misses` | inteiro | respostas do 1º modelo que faltaram no cache local no estágio 2 |

Projetos sem cascata não têm o bloco `cascade`, e a identidade da tradução não muda
para eles.

### Renderização (`render.json`, `visual-review.json`)

| Arquivo → campo | Tipo | Significado |
|---|---|---|
| `render.json → units[].clean.background` | objeto (opcional) | classe do fundo: `kind`, `confidence`, `reasons`, `strategy` ([ADVANCED_INPAINTING.md](ADVANCED_INPAINTING.md)) |
| `render.json → units[].clean.method` | texto | ganha `pattern` (trama periódica) |
| `render.json → units[].layout.tight`, `layout.letter_spacing` | booleano, número (opcionais) | composição apertada depois de não caber no normal (motivo `tight_typography`) |
| `render.json → units[].colors.effects` | objeto (opcional) | efeitos aplicados: `outline`, `shadow {dx, dy, color}`, `curve`, `perspective` |
| `render.json → units[].complement` | `true` (opcional) | tradução complementar: o original não é removido (motivo `complementary_translation`) |
| `render.json → units[].reasons` | lista | novos códigos: `experimental_model`, `complementary_translation`, `complement_needs_area`, `tight_typography` |
| `render.json → settings.inpainting` | objeto | com o LaMa, traz `experimental: true`, arquivo, SHA-256 e licença declarada |
| `visual-review.json → pages[...].units[...].mark` | texto | ganha `complement`; sem `area` desenhada, a unidade fica preservada com `complement_needs_area` |
| `visual-review.json → pages[...].units[...].outline`, `shadow`, `curve`, `perspective` | inteiro 0–20; `{dx, dy, color}`; −1 a 1; −0,6 a 0,6 | tipografia de efeitos por unidade |
| `visual-review.json → pages[...].units[...].clean_method` | texto | aceita `pattern` |

`RENDER_ENGINE_VERSION` passou para `phase4-d1`: renderizações anteriores ficam
obsoletas e são refeitas.

**F4 (finalização):** `RENDER_ENGINE_VERSION` passou para `phase4-f1`, e as
renderizações anteriores são refeitas. Mudanças visíveis no `render.json`:
- `masks.method` pode valer `palette_near_flat` (texto fora de balão sobre área
  praticamente lisa);
- o balão `no_bubble` pode trazer o alerta `flat_room` (área de composição
  ampliada sobre o fundo liso).

Depois, `phase4-f2`: a unidade pode ter o motivo `possible_missed_text` (tinta
de texto colada na unidade e fora de todas as unidades; provável linha não lida).

Depois, `phase6-texto-editado`: uma correção visual (`visual-review.json`) feita para
outro texto do mesmo balão continua valendo; a unidade fica em `review` com
`visual_approval_outdated` em vez de `preserved` com `stale_visual_review`. A
correção ganhou o campo `geometry` (impressão digital só da geometria).

Na análise, `ocr_second_pass.version` passou para `3`. A busca de texto ausente
pode registrar `replaced_regions`: uma leitura sem crédito substituída pelo texto
encontrado. A classificação de texto está na versão `3` (sílaba repetida colada,
como em CLAPCLAP, conta como onomatopeia).

**Métricas (`project metrics`, `coverage.py`):** o resumo ganha
`complementary_translations`, e o complemento entra em `failures` como
`complementary_translation`. Saídas sem o campo `complement` são contadas como antes.

### Cadeias virtuais de 3 ou mais imagens

`translation/virtual_project.py` e `virtual.py`. Formato base em
[VIRTUAL_PAGES.md](VIRTUAL_PAGES.md).

| Arquivo → campo | Tipo | Significado |
|---|---|---|
| nome da página virtual | texto | `<pasta>/<a>+<b>+<c>….virtual` (antes, só `<a>+<b>`) |
| `project.json → virtual[...].pages` | lista de ids | de 2 a 16 páginas, sem repetição; fora disso o manifesto é recusado |
| `project.json → virtual[...].parts` | lista | uma parte por imagem (`page_id`, `path`, `sha256`, `offset_y`, `window_rows`, `file_rows`, `merged`) |
| `project.json → seams["<a>\|<b>"].chain` | inteiro (opcional) | número de imagens da cadeia que cobre o par |
| `virtual/*.virtual.analysis.json → virtual.chain` | objeto | plano da cadeia: `width`, `seams` (y das emendas na janela), `parts` (`file_rows`, `window_rows`), `edge_groups`. Num par, o bloco continua sendo `virtual.seam` |
| `virtual.settings.max_images`, `max_window_pixels` | inteiros | teto de imagens (padrão 4) e da área da janela (padrão 12 milhões de px) |

`VIRTUAL_VERSION` continua `"1"`. Projetos do 004-C (só pares) são lidos sem
mudança. Os pares dentro de uma cadeia não são processados de novo. A renderização
aplica a unidade virtual em **todas** as imagens da cadeia ou em nenhuma.

