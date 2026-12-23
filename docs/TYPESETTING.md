# Tipografia e perfis visuais (Fase 4)

Regra central: **o texto traduzido nunca é reescrito, resumido ou cortado para caber.**
Quando não cabe, a unidade é sinalizada (`overflow`) e o original é preservado. O
ajuste é tipográfico: tamanho, quebras, espaçamento e fonte.

## Algoritmo (`render/typeset.py`)

1. A área de composição é a área útil do balão (ou a área do texto, quando não há
   balão), erodida pela espessura do contorno das letras.
2. O tamanho vai do máximo ao mínimo do perfil. O máximo vale
   `min(max_size, altura da linha original × max_size_ratio × shout_scale)`; assim o
   texto novo não fica desproporcional ao original.
3. Para cada tamanho, tentam-se 1, 2, 3… linhas:
   - a largura disponível é medida **linha a linha** no contorno real do balão
     (`_row_span`), de modo que um balão oval tem linhas mais curtas em cima e
     embaixo;
   - as palavras nunca são partidas. A quebra acontece só entre palavras, ou em
     hífens já existentes quando `hyphenate: true`;
   - as larguras vêm das métricas reais da fonte (`getlength` e `getbbox`), incluindo o
     espaçamento entre letras.
4. A primeira combinação que cabe por inteiro é usada. Nenhuma cabe → `overflow`.
5. **Rotação:** se o polígono do OCR indica texto inclinado (3–60°), o bloco é montado
   no quadro rotacionado e desenhado girado.
6. **Vertical:** para `orientation: vertical` em idiomas listados em
   `vertical_languages` (CJK), o texto é montado em colunas da direita para a esquerda.

## Cores e legibilidade

- Com `color: auto`, mantém a cor original da tinta (`ink_color`) quando o contraste
  com o fundo atinge `min_contrast` (padrão 4,5:1, critério WCAG). Caso contrário,
  usa preto ou branco, o que tiver mais contraste.
- Com `stroke: auto`, aplica contorno (`stroke_ratio` × tamanho, na cor oposta) quando
  o contraste é baixo ou o texto está fora de balão. `none` e `always` forçam o
  comportamento.
- O contraste final é registrado (`colors.contrast` no `render.json`).

## Perfis (`config/render/*.yaml`)

Os perfis são configuráveis. As regras de um idioma **não** se aplicam aos outros.

| Perfil | Uso | Regras |
|---|---|---|
| `neutral` | qualquer idioma (padrão quando o destino não é pt-BR) | nenhuma regra linguística; Bangers para grito e SFX |
| `pt-BR-v9` | destino pt-BR (padrão automático para pt-BR) | manual v9: minúsculas e acentos preservados (`case: keep`); `#texto#` (intensidade) e `&texto&` (narração) são **metadados** e nunca aparecem na imagem; grito 12% maior; só Comic Neue (Bangers não tem minúsculas) |

Os marcadores `#…#` e `&…&` só são removidos quando envolvem a fala inteira. Um `#` ou
`&` real no meio do texto continua lá.

Campos:

- **Fontes por tipo:** `fonts.speech|shout|thought|narration|sfx|sign|no_bubble`.
- **Tamanho:** `min_size`, `max_size`, `max_size_ratio`.
- **Espaçamento e alinhamento:** `line_spacing`, `letter_spacing`, `align`
  (`center|left|right`), `hyphenate`.
- **Caixa:** `case` (`keep|upper|lower`).
- **Cor e contorno:** `color` (`auto` ou `#rrggbb`), `stroke` (`auto|none|always`),
  `stroke_ratio`, `min_contrast`.
- **Regras:** `strip_markers`, `shout_scale`, `vertical_languages`.

Ajustes por obra, sem editar o perfil:
`--profile-overrides ajustes.yaml`, com as mesmas chaves. O *digest* do perfil final
entra na chave de cache.

Também é possível ajustar cada unidade com `translate-img visual set`: fonte, tamanho,
cor, contorno, rotação, deslocamento, quebras exatas e espaçamentos. As quebras exatas
(`--lines`) só mudam onde o texto quebra; se o texto não for o mesmo, a correção é
recusada. Ver [VISUAL_REVIEW.md](VISUAL_REVIEW.md).

## Verificações depois do desenho

- O texto desenhado (com contorno) precisa ficar **dentro** da área autorizada. Se sair,
  vira `text_clipped` e o original é restaurado.
- Textos de unidades diferentes não podem se sobrepor (`text_overlap`) nem cobrir texto
  preservado (`covers_preserved_text`). Nesses casos, a unidade é revertida.
