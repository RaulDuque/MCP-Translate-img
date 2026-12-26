# Fase 4 — Finalização: reconstrução visual para imagens de todo tipo

**Objetivo:** a tradução de imagens funciona bem em mangá, manhwa ou webtoon,
manhua, HQ ocidental e tirinhas, em qualquer combinação de fundo, cor, tamanho e
idioma de origem. Tudo é gratuito e local. A arte nunca é sacrificada.

**Ponto de partida:**
- **Avaliação real:** só uma obra privada (manhwa colorido em inglês). Resultado
  do 004-D: cobertura visual de 70,4%, 0 pixel alterado fora das máscaras e 0
  original alterado.
- **Teste sintético antigo** (`scripts/eval_phase4.py`): cobre poucos tipos de
  página.
- **Motivos dos balões não desenhados (004-C):**
  - origem suspeita: 158;
  - fundo inseguro: 93;
  - idêntico à origem: 43;
  - fundo texturizado: 30;
  - overflow: 21;
  - outros: 5.

## Tarefas

Cada tarefa lista o que é, o que precisa, quanto custa e quando está pronta. Todas
custam R$ 0.

### F4-01 — Conjunto D: banco de imagens variado, sintético e publicável

**Status:** ✅ feito em 2026-12-25 (`tests/diverse_set.py`,
`scripts/eval_diverse.py`, `tests/test_diverse_set.py`). É a base de tudo: sem ele
não dá para afirmar que funciona com imagens diferentes.

**Defeito encontrado e corrigido** (`ocr/rapid.py`, adaptador v2):
- **Causa:** o RapidOCR guarda os parâmetros de cada chamada. Depois da releitura
  de uma linha pela segunda passagem do OCR, que roda sem detecção, a página
  seguinte do lote era lida **sem detecção**.
- **Efeito:** a página perdia quase todo o texto. Num capítulo, só a primeira
  página saía inteira.
- **Correção:** toda chamada informa as três etapas. A versão do adaptador entrou
  na chave da análise, então as análises antigas são refeitas.
- **Alcance:** o defeito existia desde a segunda passagem do 004-C e atingia
  **projetos novos**. As medições da obra privada não foram afetadas, porque
  reaproveitaram a primeira passagem feita antes do defeito: as 8 primeiras
  páginas refeitas do zero deram exatamente as mesmas unidades.

**Segundo defeito encontrado e corrigido** (`ocr/second_pass.py`, versão 2):
- **Causa:** a busca de "texto ausente" aceitava como candidato uma área clara
  grande, como o fundo de um quadro, que continha texto já lido.
- **Efeito:** a faixa da linha, com a largura do quadro inteiro, era relida e
  virava uma cópia, por exemplo "WHOLEFTTHE" sobre "WHO LEFT THE". A cópia
  poluía o texto de origem do balão.
- **Correção:** uma faixa que cobre uma região já lida é pulada e registrada.
- **Obra privada (004-D):** nenhuma região desse tipo, então as medições
  continuam válidas.

**Resultado no Conjunto D** (34 páginas, 158 itens, 6 idiomas; CPU, sem modelo de
linguagem):

| Medida | Antes das correções | Só a do adaptador | As duas |
|---|---|---|---|
| Itens detectados | 78,5% | 98,1% | **99,4%** |
| CER médio | 0,045 | 0,026 | **0,019** |
| Itens desenhados | 76,6% | 95,6% | **97,5%** |
| Itens padrão desenhados (meta ≥ 90%) | 91,1% | 96,7% | **98,9%** |
| Pixels fora das máscaras | 0 | 0 | **0** |
| Originais alterados | 0 | 0 | **0** |

Por idioma (as duas correções): en 96%, es, pt-BR, ja, ko e zh 100% desenhados.

**O que falta** (4 itens, alvos de F4-03 a F4-06):
- 2 textos girados direto sobre a arte, não desenhados por fundo texturizado.
  Esse é o comportamento conservador correto até a limpeza segura da F4-05.
- 1 texto contornado sobre arte com ruído, com overflow (F4-06).
- 1 texto em fonte itálica e condensada (Bangers) num balão retangular com
  degradê, que o detector não encontra (F4-03 e F4-04).

### F4-02 — Conjunto real de licença livre

**Status:** ✅ feita em 2026-12-26 (D-01 autorizada pelo proprietário).
- `scripts/fetch_free_comics.py` baixa de uma lista fixa (`evaluation/free_comics.json`,
  48 arquivos com tamanho e SHA-256) para fora do Git, com a atribuição.
- `scripts/eval_free_comics.py` mede com gabarito independente do nosso OCR (o
  que muda entre a página em inglês e a em português) e compara a tradução com a
  humana (chrF).
- Resultado (motor rápido, CPU): ep06 com 71,1% de cobertura oficial e 74% das
  linhas desenhadas; ep01 com 33,3% (5 páginas, quase só títulos e efeitos).
  0 pixels fora das máscaras. Detalhes no relatório da finalização.

**O que é:** avaliar em quadrinhos reais publicados com licença livre, além do
sintético e da obra privada. Candidato principal: *Pepper&Carrot* (David Revoy,
CC-BY 4.0), colorido e publicado em vários idiomas. Os idiomas trazem gabarito
de tradução humana.

**O que precisa:**
- **autorização do proprietário para o download** ([DECISOES.md](DECISOES.md), D-01);
- um script que baixa de uma lista fixa com SHA-256 e guarda **fora do Git**;
- a atribuição registrada.

**Custo:** gratuito (CC-BY).

**Pronto quando:** pelo menos 2 episódios rodam com as mesmas métricas da F4-01,
com a cobertura comparada ao balão original. Nenhuma imagem vai para o
repositório (regra 19).

### F4-03 — Detectar texto que o OCR não encontrou

**Status:** ✅ feita em 2026-12-26.
- Uma leitura sem crédito (confiança baixa e texto implausível) não esconde mais
  um balão da busca de texto ausente, e é substituída quando o texto real é
  encontrado. Conjunto D: 100% dos itens detectados.
- Alerta `possible_missed_text`: tinta da cor do texto colada na unidade (até
  10 px), fora dela e fora de qualquer outra unidade. A unidade vai para revisão,
  e a linha não lida fica no original.
- Medidas:
  - Conjunto D: 0 alertas em 167 unidades, onde nenhum texto ficou de fora (0%
    de falso positivo);
  - *Pepper&Carrot* ep06: 8 de 77 unidades, entre elas o "I..." acima da fala e
    as reticências iniciais fora da caixa;
  - os casos em efeitos sobre a arte (CAW, BAM) já não são desenhados.
- Fica registrado como motivo de revisão da unidade (`render.json`).

**O que é:** um segundo detector, só de sinalização. Ele procura regiões com
traço de texto (contraste alto, traços de largura regular, alinhamento em linha)
dentro dos balões detectados e fora das unidades do OCR. Ele não desenha nada:
cria um alerta `possible_missed_text` para revisão.

**O que precisa:** OpenCV (Apache-2.0), já instalado.

**Pronto quando:**
- no Conjunto D, o recall das unidades perdidas é medido;
- o falso positivo em arte sem texto é medido e fica abaixo de 5%;
- os alertas aparecem no editor.

### F4-04 — Texto claro sobre fundo escuro e texto colorido

**Status:** ✅ critério atingido no Conjunto D (2026-12-26): texto claro sobre
escuro e texto colorido com 100% desenhado e CER 0,000 e 0,013, contra 0,002 do
texto escuro sobre claro. Sem mudança de código: a segunda passagem já tenta a
imagem invertida.

**O que é:** a segunda passagem do OCR passa a tentar a imagem invertida e o
melhor canal de cor quando o balão é escuro ou o texto é colorido (L58).

**O que precisa:** os mesmos modelos de OCR (Apache-2.0).

**Pronto quando:** no Conjunto D, a categoria de texto claro sobre escuro chega
ao mesmo CER da categoria de texto escuro sobre claro, com tolerância de 5 pontos.

### F4-05 — Limpeza segura de degradê, retícula e textura

**Status:** 🟡 parcial (2026-12-26).
- Conjunto D: degradê, retícula, ruído, colorido e escuro com 100% desenhado.
- Quadrinho real: balões brancos **sem contorno** eram recusados por erro, com
  máscara vazia ou "fundo complexo" num fundo branco. Corrigido com três mudanças:
  - cor rara no anel não é fundo;
  - só os traços que tocam o texto da unidade são removidos;
  - halo entre o fundo e a tinta em área quase lisa.
- Falta: texto sobre arte pintada e balão translúcido (`unsafe_background`
  continua sendo o maior motivo no *Pepper&Carrot*), e a inspeção humana de
  amostras.

**O que é:** ampliar os métodos `gradient` e `pattern` para fundos de balão com
degradê em 2 direções, retícula regular e textura fina. Cada limpeza passa pela
**prova de segurança**: o resíduo é comparado com o fundo estimado e, se o
resíduo for alto, o original é preservado. A regra 17 continua valendo.

**O que precisa:** numpy e OpenCV.

**Pronto quando:**
- no Conjunto D, as categorias de degradê, retícula e textura têm cobertura medida;
- o número de páginas com resíduo visível é 0, verificado por métrica e por
  inspeção humana de amostras;
- a obra privada é medida de novo e os motivos "fundo inseguro" e "texturizado"
  são relatados antes e depois.

### F4-06 — Overflow sem reescrever a tradução

**Status:** 🟡 parcial (2026-12-26).
- **Passo 1 feito para texto fora de balão:** a área cresce sobre o fundo liso.
- **Passo 2 já existia.**
- **Leitura-lixo:** não divide mais o balão com o texto real.
- **Overflows restantes:** 1 no Conjunto D e 2 no quadrinho real.
- **Passo 3:** depende de D-04 (Pyphen).

**O que é:** antes de sinalizar overflow, tentar nesta ordem:
1. usar a área útil inteira do balão, não só a caixa do texto;
2. reduzir a fonte até o mínimo do perfil;
3. hifenizar por regras do idioma, com hifenizador de licença livre.

O texto nunca é encurtado (regra 18).

**O que precisa:** a biblioteca de hifenização gratuita, se for aprovada.
Candidata: Pyphen, com licença tripla GPL, LGPL ou MPL e dicionários do
LibreOffice. A licença precisa ser verificada antes ([DECISOES.md](DECISOES.md),
D-04). Alternativa sem dependência: apenas os passos 1 e 2.

**Pronto quando:** os overflows do Conjunto D e da obra privada são medidos antes
e depois, e nenhum texto foi alterado.

### F4-07 — Leituras duvidosas: confirmação e fila de revisão

**O que é:** as 158 unidades com origem suspeita só podem ser desenhadas com
decisão humana (regra 22).
- **Confirmação:** a releitura por leitores independentes (`verify-ocr`,
  PARSeq ou modelo de visão local) marca as que dois leitores confirmam. Elas
  continuam pendentes de revisão.
- **Fila no editor:** a janela ganha a fila "confirmar leitura", com a imagem
  recortada e um clique para aceitar ou corrigir.

**O que precisa:**
- os motores locais já autorizados;
- PARSeq, que é experimental (L79);
- o editor da Fase 6.

**Pronto quando:** a fila funciona no editor, o tempo médio por unidade é medido e
a política sobre a leitura confirmada por dois leitores é decidida (D-02).

### F4-08 — "Idêntico à origem"

**Status:** 🟡 parcial (2026-12-26). Interjeições e onomatopeias comuns do inglês
entraram no glossário de SFX: HEY → EI, WOW → UAU, OUCH → AI, QUACK → QUÁ; PLOP,
CLAP e SHH ficam iguais por preservação intencional. Sílaba repetida colada
(CLAPCLAP) conta como onomatopeia. Faltam os nomes próprios (L88) e o
encaminhamento ao motor contextual.

**O que é:** separar os casos legítimos dos erros.
- **Legítimos:** nomes, siglas, números, onomatopeias universais ("OK", "HAHA").
  Viram preservação intencional, que conta como concluída e nunca como
  traduzida (regra 25).
- **Erros:** o resto vai para a nova tradução pelo motor contextual local, que
  fica pendente de revisão.

**O que precisa:** nada novo.

**Pronto quando:** os 31 casos da obra privada e os casos do Conjunto D estão
classificados, e cada regra nova tem teste.

### F4-09 — Auditoria de generalidade

**Status:** ✅ primeira rodada feita em 2026-12-25.
- **Código:** nenhuma regra ligada a uma obra. Os ramos por idioma são
  verificações linguísticas próprias de cada idioma:
  - caixa alta e contrações do inglês;
  - pessoa e gênero no par en→pt;
  - idioma residual (L50);
  - plausibilidade do OCR por escrita (latina, kana/kanji, hangul, han).
  - Os pares fora de en→pt recebem menos verificações linguísticas; isso está
    registrado nas limitações.
- **Configurações:** só o perfil `pt-BR-v9` tem vocabulário de gênero (ficção
  científica, artes marciais e outros), vindo do manual v9 do proprietário. Ele só se
  aplica a pt-BR (regra 12). O perfil `neutral` não tem vocabulário.
- **Conjunto D:** roda com origem em en, es, pt-BR, ja, ko e zh, com 100%
  desenhado em cada idioma diferente do inglês.

**O que é:** procurar no código e nas configurações regras que só servem para uma
obra ou um idioma, como limites fixos ajustados à obra de teste ou listas de
palavras. Os perfis de estilo de cada idioma ficam separados: v9 só para pt-BR
(regra 12) e `neutral` para os outros.

**Pronto quando:** o relatório lista o que foi encontrado e o que mudou, e o
Conjunto D roda com origem em inglês, espanhol e português, e em
japonês/coreano/chinês quando houver fonte local.

### F4-10 — Desempenho em computador modesto

**Status:** ✅ medido em 2026-12-26 (`scripts/bench_cpu.py`).
- Configuração: Conjunto D em inglês (24 páginas, 108 itens), só CPU, sem modelo
  de linguagem. O processo fica preso a 2 ou 4 núcleos (afinidade de CPU), num
  computador de 24 threads.

| Núcleos | Tempo por página | Tradução (24 pág.) | Renderização (24 pág.) | Memória máxima |
|---:|---:|---:|---:|---:|
| 2 | 8,3 s | 175 s | 23 s | 711 MB |
| 4 | 4,5 s | 86 s | 22 s | 682 MB |

- O resultado é o mesmo nos dois casos: 100% detectado, 97,2% desenhado e 0
  pixel fora das máscaras. Nenhuma página foi recusada por tamanho.
- O tempo da tradução inclui carregar o OCR e os pacotes, e é dominado pelo OCR.
- **Configuração mínima recomendada:** 4 núcleos e 4 GB de RAM livres para
  páginas comuns. Tiras longas de webtoon precisam de mais (L47).
- A medida simula só o número de núcleos, não disco ou memória mais lentos.

**O que é:** medir o Conjunto D só na CPU, sem GPU e sem modelo de linguagem:
tempo por página, memória máxima e páginas recusadas por tamanho (regra 26).

**Pronto quando:** os números entram no relatório e nas limitações, com a
configuração mínima recomendada documentada.

### F4-11 — Comparação com as referências visuais (L29)

**O que é:** gerar a comparação lado a lado com `reference/image-english.png` e
`reference/image-portugues.png`, que o proprietário coloca na máquina. O
resultado é privado.

**O que precisa:** os arquivos de referência (D-03).

**Pronto quando:** a comparação e a avaliação de preservação estão geradas
localmente, e o relatório traz só os números.

### F4-12 — Avaliação humana

**Status:** ✅ 2026-12-26: o proprietário avaliou o pacote e **aprovou** a
tradução, com observações qualitativas, sem notas numéricas na planilha:
- **Repetição do original:** o original diz duas vezes a mesma coisa
  ("I-It's the Public Security Armed Forces...! The Public Security Armed Forces
  are here!!"). O proprietário deixaria só uma, ajuste que faria à mão. A
  tradução segue o original; condensar fica com o usuário (L93).
- **Trecho perdido:** o começo da fala sumiu da tradução. A causa **não** foi o
  tamanho do balão: o OCR leu "I-IT'S THE PUBLIC" como "I-TE UC" e o tradutor
  descartou o trecho ilegível. A unidade já saiu marcada para revisão (L92).
- **Balão pequeno:** reduzir a fonte. O ajuste automático já faz isso até o
  mínimo legível; abaixo dele, sinaliza `overflow`, e o editor (PR #13) permite
  mudar tamanho e área.
- `scripts/human_eval.py make` sorteia as páginas com semente fixa e grava, para
  cada uma, a original ao lado da traduzida, mais `avaliacao.csv` e `ROTEIRO.md`.
- `scripts/human_eval.py summarize` mostra só médias e contagens.
- Tudo fica numa pasta local, fora do Git.

**O que é:** um roteiro curto de avaliação, numa planilha local em Markdown ou
CSV, para o proprietário avaliar:
- **Conjunto D:** 10 páginas sorteadas;
- **Conjunto real livre:** 5 páginas;
- **Obra privada:** 10 páginas.

Cada página recebe nota de 1 a 5 em fidelidade, português (gramática e
naturalidade), legibilidade, aparência da
limpeza e preservação da arte.

**O que precisa:** cerca de 1 hora do proprietário.

**Pronto quando:** as notas estão registradas (só as agregadas no repositório) e
os problemas apontados viram tarefas ou limitações.

### F4-13 — Fechamento da fase

**Status:** ✅ 2026-12-26, com todos os critérios de conclusão atendidos.
Relatório final em `reports/2026-12-26_fase-4-final.md`. A tag v0.4.x espera a
decisão D-05.

**O que é:**
- atualizar o ROADMAP (todos os itens da Fase 4), LIMITATIONS, README e o guia
  para agentes;
- fazer o relatório final da Fase 4;
- preparar a versão 0.4.x, publicada com tag só com autorização (D-05).

## Critérios de conclusão da Fase 4

1. O Conjunto D roda inteiro, com:
   - **0 pixel alterado fora das máscaras** e **0 original alterado**;
   - métricas por categoria publicadas no relatório.
2. A meta de cobertura visual é de **≥ 90% nas categorias padrão** do Conjunto D:
   balões claros com texto escuro, fundo liso ou degradê suave.
   - Nas categorias difíceis (texto sobre arte, retícula, explosão), o número é
     relatado como está, com os motivos.
3. Na obra privada, a cobertura é medida de novo depois de F4-03 a F4-08.
   - Por decisão do proprietário (2026-12-26), a meta de 90% vale para a
     **tradução** (cobertura linguística) e **desconsidera efeitos sonoros e
     onomatopeias** (classes `stylized_sfx` e `onomatopoeia`). A parte visual é
     uma proposta automática que o usuário revisa e ajusta no editor (balão,
     posição, tamanho, texto); a cobertura visual continua relatada.
   - Se não for atingida, o relatório mostra quantas unidades faltam e por quê.
   - O proprietário decide se aceita.
4. A avaliação humana (F4-12) está feita pelo proprietário.
5. A suíte de testes, Ruff, mypy e a CI estão verdes, e a documentação está
   atualizada.
6. Nenhum recurso pago foi usado e todas as licenças estão registradas.

### Situação dos critérios em 2026-12-26

| Critério | Situação |
|---|---|
| 1. Conjunto D sem pixel fora das máscaras | ✅ 0 pixel; originais intactos |
| 2. ≥ 90% nas categorias padrão | ✅ 100% (98,1% no total; 62,5% para texto direto sobre a arte, relatado) |
| 3. Obra privada medida de novo | ✅ 2026-12-26: cobertura linguística sem SFX de **95,9%** (962 de 1 003). Os 41 restantes ficaram iguais à origem por serem interjeições, nomes próprios, palavras inventadas ou lixo do OCR. Visual relatada: 77,4% sem SFX, 72,0% com SFX |
| 4. Avaliação humana | ✅ aprovada pelo proprietário em 2026-12-26 (qualitativa, sem notas numéricas); observações em F4-12, L92 e L93 |
| 5. Testes, Ruff, mypy, CI, documentação | ✅ nesta entrega |
| 6. Sem recurso pago, licenças registradas | ✅ (*Pepper&Carrot* CC-BY 4.0, fora do Git) |

## Ordem sugerida

F4-01 → F4-09 → F4-04 → F4-03 → F4-05 → F4-06 → F4-08 → (Fase 6: fila do
F4-07) → F4-02 (depois da autorização) → F4-10 → F4-11 → F4-12 → F4-13
