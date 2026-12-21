# Controle de qualidade (Fase 4 e checkpoint 004-B)

Toda página renderizada passa por verificações automáticas. O resultado fica no
`render.json` (`check`, `state`, `units[].reasons`) e no `project.json` (`render`).
As verificações automáticas **não** substituem a revisão humana: a página só sai como
`rendered` quando nenhuma unidade pede olhar humano.

## Estados de página

| Estado | Condição | Saída |
|---|---|---|
| `rendered` | todas as unidades em `rendered` e nenhum alerta de página | imagem traduzida |
| `review` | alguma unidade em `review`, ou unidade preservada por motivo que exige decisão | imagem com o que foi possível; o resto fica original |
| `preserved` | nenhuma unidade desenhada; os motivos são só marcas manuais | cópia fiel do original (PNG) |
| `failed` | a verificação de pixels reprovou ou houve erro inesperado | o original; em obras, o resultado anterior válido é mantido |
| `blocked` (obra) | imagem alterada depois da análise, ou tradução/análise inválida | nada é gerado |

## Verificações por página

- Dimensões iguais às do original; canais e alfa preservados (o alfa nunca muda).
- **Zero pixels alterados fora das máscaras autorizadas**
  (`check.changed_outside_authorized`). Qualquer valor diferente de zero → `failed`.
- O PNG gravado é relido e comparado pixel a pixel com o resultado em memória.
- SHA-256 de saída, camadas e `render.json` registrados; `render --validate` e
  `project render-status --verify` reconferem tudo.

## Motivos de revisão ou preservação por unidade

| Motivo | Significado |
|---|---|
| `ocr_suspect` | a origem parece arte/SFX lida pelo OCR (`source_suspect`); não desenhada sem correção humana (L39) |
| `identical_to_source` | a "tradução" é igual ao original (ex.: números, nomes); não desenhada sem decisão humana |
| `no_bubble_found` | texto fora de balão (desenhado com contorno; conferir) |
| `translation_not_reviewed` | tradução pendente desenhada com `--include-unreviewed` |
| `translation_pending_review` | tradução pendente; não desenhada |
| `ai_inpainting` | fundo reconstruído por IA (sempre conferir) |
| `unsafe_background: …` | sem método de limpeza seguro; original mantido |
| `empty_mask`, `excessive_mask`, `textured_background` | máscara inválida ou incerta |
| `overflow` | o texto não cabe nem no tamanho mínimo. **O texto não é encurtado** |
| `missing_glyphs: …` | nenhuma fonte cobre os caracteres |
| `text_clipped`, `text_overlap`, `covers_preserved_text` | o desenho sairia da área, sobreporia outro texto ou cobriria texto mantido; revertido |
| `stale_visual_review: …`, `visual_lines_mismatch` | correção visual incompatível; não aplicada, mas mantida no arquivo |
| `manual_mark`, `locked`, `visual_review_pending` | marcas da revisão visual |
| geometria (`duplicate_unit`, `bad_polygon`, `analysis_mismatch`, …) | unidade `blocked` |

Alertas de balão acrescentados no checkpoint 004-B (não bloqueiam sozinhos):

| Alerta | Significado |
|---|---|
| `shared_container` | dois ou mais textos no mesmo balão; o espaço foi repartido pelo texto mais próximo (conferir a ordem de leitura) |

Método de limpeza `smooth` (004-B): reconstrói painéis de gradiente suave grandes
demais para o ajuste por plano. Passa pelo mesmo portão de problemas dos outros
métodos e, em caso de dúvida, o original é mantido.

## Qualidade linguística

As verificações da tradução (negação, números, nomes, idioma residual, mudança de
pessoa, repetição, acréscimo, texto incompleto, escrita misturada) e a taxonomia
de falhas estão em [TRANSLATION_QUALITY.md](TRANSLATION_QUALITY.md). O motor
contextual opcional está em [CONTEXTUAL_TRANSLATION.md](CONTEXTUAL_TRANSLATION.md).

## Métricas registradas

Por página, em `render.json` → `metrics`:

- tempo;
- pixels alterados e pixels autorizados;
- pixels alterados fora das máscaras;
- bytes de saída.

Por obra, em `project.json` → `render_summary`: estados por página e tempos.

Os números reais da Fase 4 estão no relatório
`reports/2026-12-21_fase-4.md`. Nenhuma métrica é estimada ou inventada.
