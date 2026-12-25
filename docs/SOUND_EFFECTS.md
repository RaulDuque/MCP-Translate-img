# Efeitos sonoros (004-D §23 a §26)

**Situação: implementado no checkpoint 004-D em três partes independentes.**
A adaptação por glossário é automática e ligada por padrão. A tipografia de
efeitos e a tradução complementar são **só manuais**, por unidade. Nenhuma parte
reconstrói a arte do efeito original.

Código:

| Módulo | Papel |
|---|---|
| `translation/classify.py` | classes `onomatopoeia` e `stylized_sfx` |
| `translation/sfx.py` | glossário de SFX, adaptação, disposição e resumo |
| `translation/engine.py` | `_sfx_result`: aplica o glossário na tradução |
| `config/sfx/pt-BR.json` | glossário genérico para pt-BR (dados de língua) |
| `render/typeset.py` | `TextEffects`: contorno, sombra, curvatura, perspectiva |
| `render/review.py`, `cli_render.py` | edição por unidade (`translate-img visual set`) |
| `render/page.py`, `coverage.py` | marca `complement` e sua contagem |

Testes: `tests/test_sfx.py`.

## Classificação

A classe de texto (`COVERAGE_METRICS.md`) decide se uma unidade é efeito sonoro:

- `onomatopoeia`: até 3 palavras com uma letra repetida 3 vezes seguidas
  ("GRRR", "AAAH") ou interjeição curta;
- `stylized_sfx`: alerta `possible_drawn_sfx` ou `large_lettering` e até 3 palavras.

Nenhuma unidade sai das métricas por ser SFX.

## Adaptação por glossário (automática)

O glossário do idioma de destino (`config/sfx/<destino>.json`, esquema
`mcp-translate-img/sfx-glossary`) é carregado sozinho. Hoje só existe `pt-BR`:
92 entradas (62 de origem `ko`, 30 de `en`; 54 `sound`, 26 `voice`, 12 `mimetic`;
11 com `keep_source`). Não há termo de obra nele.

Cada entrada tem `id`, `source` (idioma), `target`, `type`, `sound` (descrição) e
**um** de `unit` (sílaba que pode se repetir) ou `pattern` (expressão regular),
mais `alternatives`, `keep_source` e `repeat`.

Fluxo, para uma unidade `onomatopoeia` ou `stylized_sfx`:

1. A origem suspeita **não passa**: a adaptação de uma leitura errada pareceria
   certa. Uma unidade marcada para retradução também não passa.
2. O idioma vem da escrita (Hangul → `ko`, kana → `ja`), senão do idioma da unidade.
3. A busca usa só as letras (NFKC, latim em maiúsculas). Repetições são
   reconhecidas ("TUM TUM TUM" a partir de três sílabas iguais), limitadas a 4.
   A pontuação final da origem ("!", "?", "…") é mantida.
4. Sem entrada correspondente, **nada é inventado**: a unidade segue para o
   tradutor normal e para a revisão.
5. Com entrada:
   - forma **equivalente** no destino (`keep_source`, ex.: "CRASH"): vira
     preservação intencional por política. Conta como concluída, **nunca como
     traduzida**, e o original fica na página. Se uma pessoa pediu para não
     preservar, segue o caminho normal;
   - forma **adaptada** (ex.: "BAM" → "PÁ"): `origin: "sfx_glossary"`, status
     `translated`, com aviso nos `warnings`;
   - palavra **mimética** (ação, não som): sempre fica pendente de revisão.

A unidade grava `sfx` em `translation.json`: `original`, `reading`,
`adaptation`, `entry`, `type`, `sound`, `equivalent`, `alternatives` e `notes`.
O digest do glossário entra na chave de validade da tradução.

Desligar: `ProjectOptions.sfx_glossary=False` (gravado no manifesto). Não há
opção de linha de comando para isso.

## Tipografia de efeitos (manual)

Campos editáveis por unidade em `visual-review.json`:

| Campo | Faixa | Efeito |
|---|---|---|
| `outline` | 0 a 20 px | contorno; sem cor definida, usa o oposto do preenchimento |
| `shadow` | `dx`, `dy` de -40 a 40; `color` `#rrggbb` | sombra deslocada |
| `curve` | -1 a 1 | arco (fração da altura do bloco; positivo = sorriso) |
| `perspective` | -0,6 a 0,6 | lado direito maior que o esquerdo, se positivo |

```
translate-img visual set SAIDA p1a2b3c4d5e6/g004 --outline 3 \
    --shadow "{\"dx\":2,\"dy\":2,\"color\":\"#000000\"}" --curve 0.2 --perspective -0.1
```

Tudo acontece dentro da camada de texto. A camada continua obrigada a caber na
área autorizada: se passar, a unidade volta ao original com `text_clipped`.
Nenhum efeito amplia a máscara de remoção. Os efeitos usados vão para
`<página>.render.json`, em `colors.effects` da unidade. Fonte, cor,
rotação e posição usam os campos que já existiam (`TYPESETTING.md`).

## Tradução complementar (manual)

A marca `complement` (`translate-img visual set ... --mark complement --area JSON`)
mantém o efeito original **intacto** e desenha a tradução ao lado, na área
desenhada pela pessoa:

- sem `area`, a unidade não é desenhada (`complement_needs_area`);
- nada é removido; a máscara autorizada é só a área informada;
- suspeita de origem e preservação intencional não bloqueiam, porque foi uma
  pessoa que decidiu e a arte não é tocada;
- com `stroke: auto` (padrão dos perfis), o contorno é sempre ligado;
- a unidade sempre fica em revisão (`complementary_translation`).

## Métricas

Em `project metrics` (`coverage.py`):

- SFX traduzido e desenhado conta como desenhado, como qualquer unidade;
- SFX equivalente preservado conta em `intentional_preservation`, fora do
  desenhado;
- complemento conta em `complementary_translations` e como falha
  `complementary_translation`: não é substituição integral, então **não** entra
  na cobertura visual.

## Limites

- Não há reconstrução automática do efeito estilizado: o original não é apagado
  e redesenhado no mesmo estilo. Sem limpeza segura, a arte fica como está.
- `stylized_sfx` nasce quase sempre de `possible_drawn_sfx`, que é alerta de
  origem suspeita. Por isso o glossário raramente atua nessa classe, a menos que
  a verificação de OCR confirme a leitura (`MULTI_ENGINE_OCR.md`).
- Só existe glossário para `pt-BR`, com origens `ko` e `en`.
- O ajuste do texto ao espaço não considera os efeitos; o excesso só é
  detectado depois (`text_clipped`).
- `sfx_disposition` (traduzível, gráfico, incerto) e `sfx_summary` existem em
  `sfx.py` e têm testes, mas ainda não são usados pelo fluxo nem pelas métricas.
- O tipo de região `sfx` do perfil de renderização (fonte própria) não é
  atribuído automaticamente hoje.
- O docstring de `sfx.py` cita extensão do glossário pelo projeto (`extra`),
  mas o fluxo carrega só o glossário embutido.
