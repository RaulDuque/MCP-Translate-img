# Qualidade da tradução (checkpoints 004-B e 004-C)

Este documento reúne o que o programa faz para evitar tradução errada silenciosa.
Nada aqui **corrige** texto sozinho: as verificações explicam o problema e põem a
unidade em revisão. A tradução original, a inicial (máquina), a sugerida
(`alternatives`) e a efetiva (`final_translation`) ficam todas registradas.

## Causas encontradas na avaliação humana do proprietário

| Exemplo (descrição genérica) | Causa real | Correção |
|---|---|---|
| Substantivo omitido numa fala toda em caixa alta | O OPUS-MT recebe CAIXA ALTA como sequência rara e perde palavras | Caixa de frase **só na entrada** do tradutor (`translation/casing.py`, `normalize_case`, padrão ligado) |
| Substantivo trocado por palavra sem relação, "you" virando "ele" (mudança de pessoa), honorífico sem tradução | Mesma causa (caixa alta) + honorífico com ponto lido como fim de frase | Caixa de frase; `MR.` → `Mr`; alerta `possible_person_shift` |
| Painel de aviso com o texto desenhado por cima de outros parágrafos (`text_overlap`) | Parágrafos detectados como balões separados com a mesma área | Contêiner compartilhado dividido entre as unidades (`docs/RENDERING.md`) |

Medido na obra de teste (privada, só agregados), retraduzindo o mesmo OCR da
linha de base com a caixa normalizada:

- `identical_to_source`: 282 → 236;
- perda de negação: 6 → 2;
- perda de número: 45 → 34;
- palavras não traduzidas: 274 → 208;
- links: 14 → 9.

## Verificações (`translation/checks.py`, `CHECKS_VERSION = 4`)

| Pedido do §8 | Código | Tipo |
|---|---|---|
| omissões | `possible_omission`, `possible_fragment` | bloqueante |
| negação | `possible_negation_loss` | bloqueante |
| números, unidades | `possible_number_loss`, `possible_unit_loss` | bloqueante |
| nomes | `possible_name_loss` | bloqueante |
| gênero | `possible_gender_shift` | aviso (heurística fraca) |
| pessoa (você → ele/ela) | `possible_person_shift` (en→pt) | bloqueante |
| inversões / perguntas | `possible_question_loss` | bloqueante |
| termos obrigatórios | violações do glossário (`glossary_violations`) | bloqueante |
| tradução literal | **não detectável com segurança**; o motor contextual reduz | — |
| repetições | `possible_repetition` | bloqueante |
| frase incompleta | `possible_incomplete` (pt: termina em preposição/artigo) | bloqueante |
| conteúdo inventado | `possible_addition` (destino ≥ 40 letras e > 2,5× a origem) | bloqueante |
| idioma residual | `residual_language`, com **posições** (`spans`) | bloqueante |
| mistura de escritas | `possible_mixed_script` | bloqueante |
| palavra não traduzida | `possible_untranslated` | aviso (85% eram nomes na avaliação 004-A) |
| tradução sem letras / lixo | `possible_garbage` | bloqueante |
| links | `possible_link_loss` | bloqueante |

### Idioma residual

`residual_language` aponta as palavras da origem que ficaram na tradução:

- palavras comuns do inglês (~500, sem as que colidem com pt/es);
- morfologia inglesa (`-ing`, `-ly`, `-ness`, `-ship`) copiada da origem.

Ficam de fora: domínios e sites, onomatopeias, termos do glossário, nomes em
caixa mista e empréstimos aceitos (configuráveis por `allowed`).

Cada ocorrência traz `start`, `end`, `text` e `reason`. Um editor futuro pode
destacar o trecho. A verificação **nunca** troca o texto.

## Aprovação vinculada ao conteúdo (§6)

A aprovação guarda o digest de (origem, tradução). Editar qualquer um dos dois
invalida a aprovação. A tradução revisada também guarda a origem em que foi
escrita: se a origem mudar, ela fica "obsoleta" e volta para revisão, sem ser
apagada. A API do editor expõe `translation_state` e `approval_state` por
unidade, e o CLI e o editor recusam aprovar uma tradução obsoleta.

## Motor contextual e estratégia híbrida (§9 a §11)

Ver `docs/CONTEXTUAL_TRANSLATION.md`. A saída do modelo passa pelas mesmas
verificações. Na estratégia híbrida, o modelo só revisa as unidades encaminhadas
(achados de `REVISABLE_CHECKS`, tradução idêntica, termo de glossário).

**Desde 004-C §15**, ter menos alertas não basta: a versão contextual só é
adotada quando resolve um problema encaminhado sem introduzir outro, e continua
pendente de revisão. A outra versão e a decisão ficam em `alternatives`.
Traduções revisadas e aprovadas nunca vão ao modelo.

## Compatibilidade com o PT-BR v9 (§12)

O perfil v9 continua sendo aplicado **depois** do motor, qualquer que seja ele:
caixa baixa, gaguejos, onomatopeias e marcadores. Marcadores do v9 (`[grito]`
etc.) não são desenhados literalmente: `strip_markers` os remove antes da
composição, e há teste. As regras v9 valem só para pt-BR.

## O que continua fora do alcance

- Erros de sentido sem marcador (idioma literal, ironia perdida, sujeito errado
  sem pronome explícito) passam pelas verificações. A revisão humana continua
  necessária, e a avaliação do executor não é independente.
- Gênero gramatical só tem uma heurística de aviso.
