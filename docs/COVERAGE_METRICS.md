# Métricas de cobertura (checkpoint 004-C §23, §24)

Comando: `translate-img project metrics SAIDA [--json] [--preserve CLASSES]`.
Código: `src/mcp_translate_img/coverage.py` (só lê JSON; não abre imagens e não
grava nada). Também funciona em saídas anteriores ao 004-C: a classe ausente é
recalculada com as mesmas regras e aparece com origem `metrics`.

## Classes de texto (§5)

`translation/classify.py` atribui a cada unidade uma classe, com confiança,
motivos e origem (`auto`, `manual`, `metrics`):

| Classe | Regra automática (conservadora) |
|---|---|
| `url` | domínio, `http`, `www`, convite de chat, com no máximo 5 palavras além do endereço |
| `notice` | aviso longo que contém endereço (traduz-se o texto; o endereço é conferido) |
| `credit` | texto curto com palavras de créditos de equipe (TL, TS, QC, tradutor, revisor...) |
| `proper_name` | o texto inteiro é um termo `keep` do glossário |
| `symbols_numbers` | só números ou pontuação |
| `onomatopoeia` | 3 letras repetidas seguidas (GRRR, AAAH) ou interjeição curta |
| `stylized_sfx` | letras desenhadas (alerta de efeito sonoro) e até 3 palavras |
| `illegible` | escrita incompatível ou plausibilidade abaixo de 0,3 |
| `ocr_false_positive` | texto vazio, sem letras nem dígitos, ou menos de 2 letras com sinal de arte |
| `uncertain` | leitura de OCR com confiança muito baixa, sem outra classe |
| `dialogue` | padrão (texto corrido) |
| `narration`, `thought`, `ambient`, `text_over_art`, `brand_signature`, `art_no_text` | só por correção manual nesta versão (dependem do balão e do contexto) |

**Correção manual:** `review.json → units[id].text_class`. Onomatopeia **não** é
marcada como intraduzível automaticamente.

## Preservação intencional (§6)

Uma unidade preservada de propósito fica no idioma original e conta como
**concluída**, mas **nunca** como traduzida. Há dois tipos:

- `policy`: a classe está na política do projeto (padrão: `url`, `credit`,
  `proper_name`, `brand_signature`, `symbols_numbers`), com confiança ≥ 0,7;
- `user_approved`: `review.json → preserve: true`, ou marca visual
  `preserve_original`/`do_not_translate`.

`preserve: false` anula a política para a unidade. Uma tradução revisada ou
aprovada vence a política, mas não a decisão do usuário.

As demais situações **não** são preservação intencional e continuam contadas
separadamente:

| Situação | Onde aparece |
|---|---|
| falha técnica | `failures` (`unsafe_background`, `overflow`, ...) |
| incerteza | classe `uncertain`/`illegible` em `failures_by_class` |
| risco visual | `textured_background`, `covers_preserved_text`, ... |
| tradução idêntica à origem | `identical_to_source` |

Uma falha nunca vira preservação: a política olha só a classe do texto, nunca o
resultado da limpeza.

## Definições

| Símbolo | Significado |
|---|---|
| N | unidades da obra |
| D | **desenhadas**: tradução composta na imagem (estado `rendered` ou `review`) |
| F | **não texto**: classe `ocr_false_positive`/`art_no_text` e não desenhada |
| P | **preservação intencional** válida (só se a unidade foi de fato preservada) |
| T | **traduzíveis** = N − F − P. Onomatopeia, efeito, ilegível e incerto **ficam** em T |
| L | unidades de T com tradução diferente da origem e sem falha |

| Métrica | Fórmula |
|---|---|
| Cobertura total (histórica, Fase 4) | D / N |
| Cobertura traduzível antiga (004-B) | D / (N − origem suspeita − idêntica). Mantida só para comparação |
| Cobertura visual do texto traduzível | D / T |
| **Cobertura linguística sem SFX** (meta ≥ 90% da Fase 4, decisão do proprietário de 2026-12-26) | (L − L_sfx) / (T − T_sfx). Mede se o texto recebeu tradução; se ela está **correta** é medido pela avaliação humana (F4-12) |
| Cobertura visual sem SFX (relatada) | (D − D_sfx) / (T − T_sfx), em que T_sfx e D_sfx são as unidades traduzíveis e desenhadas das classes `onomatopoeia` e `stylized_sfx`. SFX lido como `illegible` **continua** na conta: a classe não é trocada para melhorar a métrica |
| Cobertura linguística | L / T |
| Taxa de conclusão | (D + P) / (N − F − não renderizadas) |
| Taxa de falha | (T − D) / T, detalhada por motivo e por classe |
| Taxa de falso positivo do OCR | F / N |
| Desenhadas sem alerta automático | desenhadas sem `needs_review` / D. É uma aproximação automática, **não** uma avaliação de qualidade humana |
| Desenhadas por estado | `automatic` (sem pendência), `preview` (prévia com revisão pendente), `approved` (revisada ou aprovada) |
| Integridade visual | páginas com `check` aprovado / páginas renderizadas; pixels alterados fora das máscaras |
| Cobertura do OCR | **não estimada**: exige uma referência anotada com o texto real de cada página |

## Por que a cobertura traduzível antiga não serve como meta

A fórmula antiga tirava do denominador toda unidade de **origem suspeita** e
toda tradução **idêntica à origem**. Com isso, uma onomatopeia que o sistema não
conseguiu traduzir sumia da conta. Pela §24, texto difícil continua no
denominador. Só saem dele as unidades de não texto com classificação
fundamentada e as preservações intencionais.

Na obra de teste (dados privados; só agregados), a saída 004-B tinha:

| Métrica | Valor |
|---|---|
| Cobertura traduzível antiga | 81,0% |
| Cobertura visual do texto traduzível | 65,3% |
| Cobertura total | 52,0% |

Os números são os mesmos; mudou só a definição do denominador.
