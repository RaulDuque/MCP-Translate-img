# Editor lateral profissional — requisitos (Fase 6) e contrato atual

Status: **requisito obrigatório da Fase 6**, registrado no checkpoint 004-A. A
primeira entrega da interface em janela (2026-12-25, [GUI.md](GUI.md)) atende E1,
E2, E3, E5, E7, E10 (só ver o histórico), E11, E12, E14, E15, E16 e E17; os demais estão pendentes. O que existe é o contrato
(`mcp_translate_img.editor`) que ela deve usar. O editor nunca grava os JSON
internos diretamente.

## 1. Requisitos da interface (Fase 6)

| # | Requisito | Base já disponível |
|---|---|---|
| E1 | Imagem original e traduzida lado a lado | `chapters/` + original via `input_hint`; `preview_page` |
| E2 | Selecionar balões/unidades sobre a imagem | `list_units` (ids, `render.json` com bbox/máscaras) |
| E3 | Campos editáveis de OCR e tradução | `edit_source`, `edit_translation`, `clear_translation` |
| E4 | Pré-visualização imediata | `preview_page` (em memória, nada gravado) |
| E5 | Aprovação individual e coletiva | `approve`, `approve_page`, `approve_chapter`, `unapprove` |
| E6 | Aprovação visual separada | `approve_visual`, `unapprove_visual` |
| E7 | Retradução seletiva | `request_retranslation` + `refresh` |
| E8 | Fonte, tamanho, cor, posição, quebras | `set_visual` (`lines` não muda palavras) |
| E9 | Correção de máscaras | `set_visual` (`removal_add`, `removal_subtract`, `area`, `bubble`) |
| E10 | Histórico, desfazer/refazer | `history`, `restore` (cada edição é uma versão) |
| E11 | Salvamento automático | cada chamada grava de forma atômica, sob trava |
| E12 | Navegação por página e capítulo | `list_pages` (capítulo, estados, pendências) |
| E13 | Buscar e substituir | `search` + `edit_translation` por unidade (com revisão esperada) |
| E14 | Filtros de pendência | `list_units(..., pending_only=True)` |
| E15 | Atalhos de teclado | só na interface |
| E16 | Edição manual sem tradução automática | `edit_translation` funciona com qualquer provedor ou sem nenhum; `refresh` reaproveita a máquina |
| E17 | Troca de modo de trabalho | `workflow.set_project_mode` (automático, assistido, profissional) |

Desfazer e refazer: a interface mantém a pilha local da sessão. No disco, desfazer
é `restore(revisão anterior)`, que cria uma versão nova. Nenhuma versão é apagada.

## 2. Camadas de texto (nunca se sobrescrevem)

| Camada | Onde fica | Quem altera |
|---|---|---|
| `ocr_raw` | `analysis.json` / `translation.json` (`source_text`) | só uma nova análise da imagem |
| `ocr_corrected` | `review.json` (`source_text`) | pessoa |
| `machine` / `machine_styled` | `translation.json` (`raw_translation`, `styled_translation`) | tradutor local; preservada mesmo com tradução revisada |
| `reviewed` | `review.json` (`final_translation`) | pessoa |
| `effective` | `translation.json` (`final_translation` ou `styled_translation`) | motor, a partir das anteriores |
| `rendered` | `render.json` (`units[].text`) | renderização |

## 3. Regras do contrato

- **Concorrência otimista:** toda alteração exige `expected_revision` (linguística)
  ou `expected_version` (visual). Se o valor for diferente do atual, a operação
  lança `EditConflictError` e não grava nada. As gravações acontecem sob a trava
  da pasta do projeto.
- **Invalidação:**
  - mudar o OCR corrigido ou a tradução retira a aprovação linguística;
  - a correção visual da unidade fica obsoleta, porque a `basis` inclui o texto;
  - a imagem renderizada deixa de ser atual e a exportação a recusa.
- **Aprovações independentes:**
  - a aprovação visual não aprova o conteúdo;
  - a aprovação linguística não autoriza máscara insegura;
  - nenhuma aprovação desliga a verificação de pixels fora das máscaras.
- **Origem suspeita:** uma unidade com origem suspeita (provável arte lida pelo
  OCR) não pode ser aprovada sem corrigir o OCR ou marcar a unidade para
  preservar o original.
- **Aplicação:** as edições ficam pendentes (`pending_refresh`) até `refresh`, que
  reprocessa só as páginas indicadas. A tradução automática anterior é reaproveitada
  quando a origem efetiva, o provedor, as rotas, o idioma e o glossário são os mesmos.
- **Prévia:** `preview_page` não grava nada e respeita a mesma checagem de pixels.
- **Estado vinculado ao conteúdo (004-B):** cada unidade expõe `translation_state`
  (`current`, `obsolete`, `pending_refresh`, `none`) e `approval_state` (`valid`,
  `invalidated`, `legacy`, `none`). Aprovar uma tradução obsoleta é recusado.
  `approve_page` e `approve_chapter` devolvem `done`, `skipped` e `conflicts` por
  unidade e nunca abortam no meio. As leituras (`list_pages`, `list_units`,
  `get_unit`) são consistentes: se um arquivo mudar durante a leitura, ela é refeita
  ou falha com conflito, sem misturar estados.
- **Destaques (004-B):** `linguistic_checks[].spans` traz as posições do idioma
  residual na tradução, para o editor destacar. `alternatives` traz as outras
  traduções automáticas consideradas (estratégia híbrida), para o editor oferecer
  como sugestão. Nenhuma delas substitui o texto sozinha.

### Contratos ampliados no 004-C §25 (`EDITOR_API_VERSION` 3)

| Pedido da §25 | Função |
|---|---|
| consultar alternativas de OCR | `alternatives(project, unit_id)["ocr"]`: por região, com a leitura atual, a da primeira passagem e as tentativas da segunda |
| selecionar um resultado OCR | `select_ocr_alternative(..., region_id, index, expected_revision=)`: vira correção de origem; só troca quando a leitura atual aparece uma única vez no texto (senão, `edit_source`) |
| corrigir o texto manualmente | `edit_source` |
| consultar alternativas de tradução e selecionar motor | `alternatives(...)["translation"]`: a automática (indica se veio do motor contextual), as alternativas do híbrido (com a decisão) e a revisada; `select_translation_alternative(...)` torna a escolhida revisada, sem aprová-la. O motor que traduz a obra é escolhido por projeto (`--contextual`, `--engine-profile`) |
| retraduzir uma unidade | `request_retranslation` + `refresh` |
| alterar a classificação textual e preservar intencionalmente | `set_classification(..., text_class=, preserve=, expected_revision=)`; `None` volta à automática |
| unir ou separar unidades | `page_structure(project, page_id)` e `set_page_structure(..., expected_digest=, merge=, split=)` |
| revisar unidades virtuais | as funções de unidade aceitam páginas virtuais; `set_page_structure(..., seam_below="independent")` desfaz uma emenda |
| ajustar máscaras e tipografia | `set_visual` |
| aprovar tradução e visual | `approve` e `approve_visual` (independentes) |
| histórico e restauração | `history` e `restore` |

**Invalidação só dos dependentes:**

- uma correção de unidade ou de estrutura muda apenas o digest da sua página, e
  `refresh` refaz só essa página (e o par virtual, numa emenda);
- as aprovações são vinculadas ao conteúdo: unidades que não mudam continuam
  aprovadas. Há teste com a aprovação de outra página preservada;
- a estrutura da página tem controle de concorrência pelo digest (`EditConflictError`).

## 4. O que fica para a Fase 6

- A interface (Qt, web local ou outra; decisão da Fase 6), os atalhos e a pilha de
  desfazer da sessão.
- Busca e substituição em lote numa única operação: hoje é uma edição por unidade,
  cada uma com sua revisão.
- Edição de máscara com pincel: hoje só polígonos.
- Prévia incremental por unidade: hoje a prévia é da página inteira, em memória.
- Forçar o motor contextual numa única unidade: hoje o motor é escolhido por
  projeto; por unidade, escolhe-se entre as alternativas já registradas.
