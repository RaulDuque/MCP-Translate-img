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
- **Consequência:** o defeito existia desde a segunda passagem do 004-C, então os
  números de cobertura do 004-C e do 004-D foram medidos com ele.

**Resultado no Conjunto D** (34 páginas, 158 itens, 6 idiomas; CPU, sem modelo de
linguagem):

| Medida | Antes da correção | Depois |
|---|---|---|
| Itens detectados | 78,5% | **98,1%** |
| CER médio | 0,045 | **0,026** |
| Itens desenhados | 76,6% | **95,6%** |
| Itens padrão desenhados (meta ≥ 90%) | 91,1% | **96,7%** |
| Pixels fora das máscaras | 0 | **0** |
| Originais alterados | 0 | **0** |

**Pontos fracos que restam** (alvos de F4-03 a F4-06):
- texto direto sobre a arte: 62% desenhados (fundo texturizado, overflow);
- texto girado: 67%;
- ruído forte: 75%;
- 3 itens não detectados, em caixas de narração coloridas e retangulares.

**O que é:** um gerador determinístico (`scripts/make_diverse_set.py`). Ele cria
páginas com texto inventado e gabarito: texto, posição, idioma e classe de cada
balão. A cobertura de cada eixo:

| Eixo | Variações |
|---|---|
| **Formato** | página de mangá P&B com leitura da direita para a esquerda; tira longa de webtoon colorido; HQ ocidental colorida com quadros; tirinha horizontal |
| **Balão** | oval, retangular, nuvem (pensamento), explosão (grito), caixa de narração colorida, texto solto sobre a arte, balões encostados |
| **Fundo do balão** | branco, colorido liso, degradê, retícula, textura com ruído, balão escuro com texto claro |
| **Fundo fora do balão** | liso, hachura, retícula, degradê, arte com ruído |
| **Texto** | preto sobre branco, branco sobre preto, colorido, com contorno, caixa alta e mista, várias fontes OFL, de 14 a 48 px, girado, várias linhas |
| **Idioma de origem** | inglês, espanhol e português (fontes latinas embutidas); japonês, coreano e chinês quando houver fonte CJK local (fonte do sistema usada só para gerar, nunca distribuída) |
| **Degradações** | JPEG com qualidade de 60 a 95, escala de 0,6× a 1,5×, ruído leve |
| **Tamanho** | de 800×1100 a 2000×2800; webtoon com 800×6000 |

**Métricas, por categoria e no total:**
- detecção: unidades encontradas sobre unidades do gabarito;
- CER do OCR;
- unidades traduzidas;
- cobertura visual (desenhadas sobre traduzíveis) e motivos de não desenho;
- overflow;
- pixels alterados fora das máscaras (deve ser 0);
- originais intactos;
- tempo por página.

**O que precisa:**
- Pillow e numpy, já instaladas;
- fontes OFL embutidas;
- OCR e pacotes de tradução já preparados.

**Pronto quando:**
- o gerador e a avaliação (`scripts/eval_diverse.py`) rodam com um comando;
- o resultado sai num JSON e num resumo em Markdown por categoria;
- há teste automatizado do gerador (rápido, sem OCR);
- os números entram no relatório.

### F4-02 — Conjunto real de licença livre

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

**O que é:** a segunda passagem do OCR passa a tentar a imagem invertida e o
melhor canal de cor quando o balão é escuro ou o texto é colorido (L58).

**O que precisa:** os mesmos modelos de OCR (Apache-2.0).

**Pronto quando:** no Conjunto D, a categoria de texto claro sobre escuro chega
ao mesmo CER da categoria de texto escuro sobre claro, com tolerância de 5 pontos.

### F4-05 — Limpeza segura de degradê, retícula e textura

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

**O que é:** procurar no código e nas configurações regras que só servem para uma
obra ou um idioma, como limites fixos ajustados à obra de teste ou listas de
palavras. Os perfis de estilo de cada idioma ficam separados: v9 só para pt-BR
(regra 12) e `neutral` para os outros.

**Pronto quando:** o relatório lista o que foi encontrado e o que mudou, e o
Conjunto D roda com origem em inglês, espanhol e português, e em
japonês/coreano/chinês quando houver fonte local.

### F4-10 — Desempenho em computador modesto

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

**O que é:** um roteiro curto de avaliação, numa planilha local em Markdown ou
CSV, para o proprietário avaliar:
- **Conjunto D:** 10 páginas sorteadas;
- **Conjunto real livre:** 5 páginas;
- **Obra privada:** 10 páginas.

Cada página recebe nota de 1 a 5 em legibilidade, fidelidade, aparência da
limpeza e preservação da arte.

**O que precisa:** cerca de 1 hora do proprietário.

**Pronto quando:** as notas estão registradas (só as agregadas no repositório) e
os problemas apontados viram tarefas ou limitações.

### F4-13 — Fechamento da fase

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
   - A meta de 90% continua de pé.
   - Se não for atingida, o relatório mostra quantas unidades faltam e por quê.
   - O proprietário decide se aceita.
4. A avaliação humana (F4-12) está feita pelo proprietário.
5. A suíte de testes, Ruff, mypy e a CI estão verdes, e a documentação está
   atualizada.
6. Nenhum recurso pago foi usado e todas as licenças estão registradas.

## Ordem sugerida

F4-01 → F4-09 → F4-04 → F4-03 → F4-05 → F4-06 → F4-08 → (Fase 6: fila do
F4-07) → F4-02 (depois da autorização) → F4-10 → F4-11 → F4-12 → F4-13
