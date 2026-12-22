# OCR avançado: segunda passagem seletiva (checkpoint 004-C)

Código: `src/mcp_translate_img/ocr/second_pass.py`. Integração:
`analysis._analyze_one` e `translation/project.py`. Testes:
`tests/test_ocr_second_pass.py`.

## O que faz

A primeira passagem lê a página inteira, como antes. A segunda volta **só** a dois
tipos de alvo:

1. **Regiões suspeitas** da primeira passagem. Cada uma recebe os motivos que a
   fizeram suspeita:

   | Motivo | Critério |
   |---|---|
   | `low_confidence` | confiança abaixo de 0,85 |
   | `few_letters` | menos de 2 letras |
   | `implausible_text` | plausibilidade abaixo de 0,7 (veja abaixo) |
   | `small_text` | altura da linha abaixo de 14 px |
   | `large_lettering` | altura acima de 12% da largura da página (letreiro, efeito sonoro) |
   | `vertical_text` | região bem mais alta que larga |
   | `edge_cut` | encosta na borda de cima ou de baixo (sozinho, não dispara nova leitura; é tema da união virtual) |

2. **Texto ausente**: balões claros com tinta de aparência tipográfica (vários
   componentes de altura parecida) e **sem** região de OCR.

## Estratégias (escolhidas pelo motivo, nunca todas)

| Motivo | Estratégias, nesta ordem |
|---|---|
| texto vertical | girar 90° nos dois sentidos |
| fundo escuro (letra clara) | inverter cores |
| texto pequeno, confiança baixa, poucas letras | ampliar 2× ou 3× (bicúbica) |
| letreiro grande, texto implausível | binarizar (Otsu) |
| sempre por último | contraste local (CLAHE), com ampliação se a linha for baixa |

Cada região tem no máximo `max_attempts` tentativas (padrão 3). A releitura usa
**só o reconhecimento** da linha recortada, sem detecção. O detector do RapidOCR
amplia o recorte até o lado menor ter ~736 px: uma linha de 350×60 virava
~4300×736, e cada tentativa levava de 1,3 a 7 s. Com o reconhecimento direto, a
tentativa leva milissegundos (medição na obra de teste: 385 s → 6,5 s por
capítulo).

## Reconciliação (§8)

A alternativa **não** vence só por ter mais confiança. Ela só substitui a primeira
leitura se cumprir todos os itens abaixo:

- está na mesma posição (o recorte é o da própria linha);
- não é a mesma leitura (ignorando caixa e espaços);
- não repete o texto de uma região vizinha (duplicação);
- não perde conteúdo: mantém ao menos 60% das letras, a menos que a primeira
  leitura seja lixo (plausibilidade abaixo de 0,3);
- uma origem com menos de 2 letras (traço da arte) só vira texto com 3 letras ou
  mais, plausível (≥ 0,8) e muito confiável (≥ 0,9);
- uma leitura sem letras só substitui uma leitura que tinha dígitos;
- confiança de pelo menos 0,6 e nunca mais de 0,15 abaixo da original;
- **e** mais um destes ganhos:
  - plausibilidade maior em pelo menos 0,15;
  - leitura mais completa: contém a anterior e tem pelo menos 30% a mais de letras;
  - releitura muito mais segura: confiança ≥ 0,9 e 0,15 acima, texto plausível e
    comprimento compatível.

**Plausibilidade** (0 a 1, sem dicionário, sem regra de obra): mede a fração das
letras que estão em "palavras com cara de palavra". Conta como palavra:

- um trecho com vogal e sem caixa trocada no meio;
- uma onomatopeia de repetição (AAAH, GRRR);
- uma sigla curta em maiúsculas (QC);
- uma interjeição com letra dobrada (HMM).

A escrita incompatível e os símbolos estranhos reduzem a nota. Um texto só com
números é plausível. Para coreano, japonês e chinês, a nota é a fração de
caracteres da escrita esperada.

Se a leitura final continuar incerta (plausibilidade abaixo de 0,6 ou confiança
abaixo de 0,7), a região recebe `uncertain: true` e a unidade vai para revisão
(alerta `ocr_uncertain`).

## Texto ausente (§9)

1. Componentes claros (> 215) de tamanho de balão; os buracos (as letras) são
   preenchidos.
2. A tinta escura dentro do balão precisa ter pelo menos 3 componentes, com
   altura mediana entre 6 e 80 px e 60% deles com altura parecida. Retícula,
   hachura e balão vazio não passam (teste sintético).
3. As linhas são separadas pela projeção da tinta. Cada linha é lida com ampliação
   e contraste.
4. O candidato só vira região se a maioria das linhas for lida com confiança
   ≥ 0,85, pelo menos 2 letras e plausibilidade ≥ 0,7. A região nova tem
   `ocr_pass: "missing"` e `uncertain: true`, e a unidade vai para revisão
   (`ocr_recovered_missing`).

Um candidato ilegível **não** vira texto. O motor de tradução nunca completa o
OCR: o que o modelo contextual devolve é tradução, não reconhecimento.

## Correções manuais

- As regiões das unidades com texto de origem corrigido à mão
  (`review.json → source_text`) estão em `protected_regions` e nunca são relidas.
- Numa página com qualquer correção manual (texto ou estrutura), o texto ausente
  só é **sugerido** (`accepted: false`, motivo registrado). Uma região nova mudaria
  a numeração dos grupos e deixaria as correções órfãs.

## Rastreabilidade (`analysis.json`)

```
images[0].regions[i]: + "ocr_pass": "second" | "missing" (ausente = "first"),
                        "strategy", "first_pass_text", "uncertain"
images[0].ocr_second_pass: {
  "version": "1", "settings": {...},
  "first_pass_regions": [... OCR bruto da primeira passagem ...],
  "targets": [{"region_id", "reasons", "strategies",
               "attempts": [{"strategy", "text", "confidence"}],
               "first_pass": {"text", "confidence"},
               "selected": "first_pass" | <estratégia>, "reason", "uncertain"}],
  "missing": [{"bbox", "lines": [{"bbox", "attempts": [...]}], "accepted",
               "region_ids" | "reason"}],
  "protected_regions": [...], "limits_hit": [...], "attempts": N, "seconds": S }
images[0].timing.ocr_second_pass_seconds
```

## Projeto e compatibilidade

- `ProjectOptions.ocr_second_pass` (padrão `True`) fica gravado no manifesto.
- A chave da análise inclui as configurações da segunda passagem. A chave só da
  primeira passagem usa a fórmula antiga (`analysis_first_key`).
- Em projetos já analisados, a página **não** é relida: o OCR gravado é
  reaproveitado e só a segunda passagem roda
  (`analysis_reused_first_pass: true`).
- Com `ocr_second_pass=False`, a chave é idêntica à de antes do 004-C: nada é
  refeito.

## Limites (padrões)

| Limite | Padrão |
|---|---|
| regiões relidas por página (`max_targets`) | 40 (as mais suspeitas primeiro) |
| tentativas por região (`max_attempts`) | 3 |
| tempo por página (`max_seconds`) | 30 s |
| candidatos a texto ausente (`max_missing`) | 12 |

Os limites atingidos aparecem em `limits_hit`.

## Resultado na obra de teste (privada; só agregados)

Medição em 279 páginas, sobre a primeira passagem da 004-A:

| Métrica | Valor |
|---|---|
| Regiões relidas | 518 (das 1 427 unidades; uma unidade pode ter várias linhas) |
| Tentativas | 1 727 |
| Leituras substituídas | 63 |
| Regiões ainda incertas | 328 |
| Candidatos a texto ausente | 72; **0 aceitos** |
| Tempo total da segunda passagem | 47 s (a primeira passagem levou 2 329 s) |

- Nenhum dos 72 candidatos era texto em inglês perdido. A maioria era rosto ou
  traço da arte, e alguns eram efeitos sonoros na escrita original (coreano) que
  ficaram na arte. O perfil `multi` não lê Hangul.
- A recuperação de texto ausente, portanto, **não** foi demonstrada na obra de
  teste: só nos testes sintéticos.
- Não há referência anotada da obra. Por isso, a cobertura absoluta do OCR **não**
  é declarada.
- A inspeção visual das substituições foi feita pelo executor, numa amostra
  local, e não é uma avaliação independente.

## Limitações

- Não há perfil alternativo de idioma na segunda passagem (L58). Texto em outra
  escrita (por exemplo, efeito sonoro coreano na arte de uma edição em inglês)
  não é lido.
- O detector de texto ausente só procura em balões **claros**. Texto claro sobre
  fundo escuro fora de balão não é procurado.
- A plausibilidade é heurística: um texto plausível, mas errado (palavra real
  trocada por outra), não é detectado.
