# Relatório de desenvolvimento — 2026-12-26 / Fase 4, finalização (checkpoint 2)

Tarefas: F4-02, F4-03, F4-04, F4-05, F4-06 e F4-08.

## Resumo executivo

**Pedido do proprietário:** "pode ir até o final da fase F4". O download do
*Pepper&Carrot* (D-01) também foi autorizado.

**O que foi feito:**
1. **F4-02:** avaliação em quadrinho real de licença livre: *Pepper&Carrot*, de
   David Revoy, CC-BY 4.0, 2 episódios e 16 páginas, fora do Git.
   - O gabarito do texto vem da diferença entre a página em inglês e a página em
     português, e não depende do nosso OCR.
   - A tradução é comparada com a tradução humana pelo chrF.
2. **O quadrinho real mostrou defeitos que o conjunto sintético não mostrava.**
   Balões brancos sem contorno eram recusados por erro. Corrigido sem afrouxar a
   regra 17.
3. **F4-03, F4-06 e F4-08:**
   - uma leitura-lixo deixava de esconder um balão;
   - texto fora de balão ganha área sobre o fundo liso;
   - interjeições e onomatopeias do inglês entram no glossário de SFX.

**Estado:** a Fase 4 **ainda não está concluída**. Faltam dois critérios:
- a nova medição da obra privada (2 a 3 h de CPU, a pedido do proprietário);
- a avaliação humana (D-10).

Também continuam abertos o hifenizador (D-04) e a limpeza de arte pintada.

## Alterações implementadas

| Arquivo | O quê |
|---|---|
| `scripts/fetch_free_comics.py`, `evaluation/free_comics.json` | Download de uma lista fixa: 48 arquivos, só `https://www.peppercarrot.com/`, tamanho e SHA-256 fixados, limite de 8 MiB, atribuição gravada junto. Recusa pasta dentro do repositório, exceto `M-teste/`, que é ignorada pelo Git |
| `scripts/eval_free_comics.py` | Roda en → pt-BR por episódio. Mede as linhas do gabarito encontradas e desenhadas, a cobertura oficial, o chrF contra a tradução humana (com a linha de base "não traduzir"), os pixels fora das máscaras e a integridade dos originais |
| `src/mcp_translate_img/ocr/second_pass.py` | `is_credible`: leitura com confiança < 0,5 **e** plausibilidade < 0,5 não conta como área lida. Quando o texto real é achado dentro dela, a leitura sai e fica registrada em `replaced_regions`. Versão `3` |
| `src/mcp_translate_img/render/masks.py` | **Cor rara não é fundo:** uma cor do anel com menos de 2% dos pixels deixa de ser fundo (`_significant`). **Só os traços próprios:** `own_strokes` remove apenas a tinta que toca o texto da unidade. **Halo em área quase lisa** (≥ 95% do anel numa cor): só pixels cuja cor fica entre o fundo e a tinta, com `_between` (`palette_near_flat`) |
| `src/mcp_translate_img/render/bubbles.py` | `flat_room`: texto fora de balão sobre fundo liso ganha área de composição sobre pixels da cor do fundo, até 1,2 linha em cada direção |
| `src/mcp_translate_img/render/document.py` | `RENDER_ENGINE_VERSION` passou para `phase4-f1`, e as renderizações antigas são refeitas |
| `config/sfx/pt-BR.json`, `translation/classify.py` | 10 entradas do inglês (HEY, WOW, OUCH, OOPS, YAY, PSST, SHH, PLOP, CLAP, QUACK). A sílaba repetida colada passa a ser onomatopeia. Classificação na versão `3` |
| `tests/test_render_f4.py`, `tests/test_free_comics.py`, `tests/test_ocr_second_pass.py`, `tests/test_render_core.py` | Testes novos (ver abaixo). Um teste antigo passou a aceitar `palette_near_flat`, e a verificação de pixels continua igual |
| `docs/LIMITATIONS.md` | L87 a L90 |
| `docs/JSON_FORMATS.md` | Mudanças de formato |
| `docs/proximos-passos/FASE_4.md` | Status das tarefas e dos critérios |

### Por que os balões brancos eram recusados (quadrinho real)

No *Pepper&Carrot*, o balão é uma área branca **sem contorno** que encosta na
calha entre os quadros. O detector não fecha a forma e trata o texto como fora de
balão. A partir daí, a recusa vinha de três defeitos:

1. **Máscara vazia num fundo 100% branco.** O k-means do anel cria 4 grupos de
   cor, mesmo quando 99% do anel é branco. Entre 8 e 45 pixels pretos no anel
   (uma letra que passa da caixa do OCR, ou outra linha) viraram um grupo próprio.
   Com isso, a cor das letras passava por cor de fundo.
2. **"Fundo complexo" em seguida.** O halo claro do JPEG em volta das letras
   ficava na amostra do fundo, e a limpeza recusava o branco.
3. **Uma linha não lida ("I...") seria apagada pela metade.** Agora ela fica
   intacta. Há teste para isso.

**Prova visual (privada, não publicada):**
- a tinta saiu;
- o "I..." ficou;
- a arte ao lado não mudou;
- o resíduo é de 2 a 5 níveis por canal, como o ruído do próprio JPEG.

## Testes e verificações

**Ambiente:** Windows 11, Python 3.12.10, CPU, sem modelo de linguagem.

**Suíte completa:**
- 1 falha corrigida: o teste antigo que esperava o nome do método `palette`;
- suíte final: 940 testes passaram e 8 foram pulados, em 291 s;
- testes de renderização: 73 passaram;
- `ruff check .`, `ruff format --check .` e `mypy`: sem pendências.

**Testes novos que falham sem a correção** (conferido desligando cada mudança):

| Teste | Sem a correção |
|---|---|
| Linha vizinha não lida | `empty_mask` |
| Halo | 229 pixels de halo, contra 2 |
| Área sobre fundo liso | fonte 17 em vez de 24 |
| Leitura-lixo | o balão não era procurado |

### Conjunto D (34 páginas, 158 itens, 6 idiomas)

| Medida | Checkpoint 1 | Agora |
|---|---|---|
| Detectados | 99,4% | **100%** |
| CER médio | 0,019 | 0,019 |
| Desenhados | 97,5% | **98,1%** |
| Itens padrão desenhados (meta ≥ 90%) | 98,9% | **100%** |
| Pixels fora das máscaras / originais alterados | 0 / 0 | **0 / 0** |

**Os 3 itens que faltam:**
- 2 textos girados direto sobre a arte com ruído (`textured_background`, a
  preservação correta);
- 1 texto contornado sobre arte com ruído (`overflow`).

### *Pepper&Carrot* en → pt-BR (motor rápido, perfil pt-BR-v9)

| Episódio | Linhas do gabarito | Encontradas | Desenhadas | Cobertura oficial | chrF contra a humana (linha de base sem traduzir) |
|---|---|---|---|---|---|
| ep06 (11 páginas) | 210 | 85,7% | 70,5% → **74,3%** | 63,6% → **71,1%** | 56,4 → **57,5** (31,4) |
| ep01 (5 páginas) | 31 | 83,9% | 19,4% | 25,0% → **33,3%** | 61,2 (51,0) |

- 0 pixels fora das máscaras e originais intactos.
- Tempo: 136 s de tradução e 51 s de renderização para 16 páginas.

**O ep01 é quase só capa, título desenhado e efeitos sonoros.** Cinco deles agora
são preservação intencional (PLOP, SHH): contam como concluídos e nunca como
traduzidos (regra 25).

**O que ainda falta no ep06** (número de unidades):
- `unsafe_background` 9: texto sobre arte pintada, balão translúcido, créditos
  sobre ilustração;
- `textured_background` / `empty_mask` 4;
- `identical_to_source` 4: nomes próprios (L88) e "cc" da licença;
- `ocr_suspect` 3;
- `overflow` 1.

### Obra privada

Não foi medida de novo neste checkpoint. A chave da análise mudou, e as 279
páginas teriam o OCR refeito: cerca de 2 a 3 h de CPU no computador do
proprietário. Fica para quando ele escolher (critério 3).

## Evidências e qualidade

- As imagens do *Pepper&Carrot* e os resultados ficam fora do Git
  (`M-teste/livre/` e a pasta temporária). O repositório guarda só a lista com
  SHA-256 e a atribuição.
- As métricas são automáticas. O chrF mede proximidade de caracteres com **uma**
  tradução humana, não a qualidade. A avaliação humana (F4-12) continua
  pendente.

## GitHub

- Branch `fase-4-finalizacao`, sobre o checkpoint 1 (PR #12, aberto).
- O commit deste relatório e a CI estão na resposta final.

## Riscos e bloqueios

| Risco | Impacto | Prioridade | Mitigação |
|---|---|---|---|
| Texto fora de balão em área "quase lisa" que na verdade é arte clara | limpeza ou composição sobre a arte | média | o halo só entra se a cor estiver entre o fundo e a tinta; a área cresce só sobre pixels da cor do fundo; `check_page` continua obrigatório; teste de texto sobre a arte sem crescimento |
| Leitura com confiança < 0,5 e texto plausível descartada | — | baixa | ela não é descartada: só a leitura implausível **e** de confiança baixa deixa de contar como área lida |
| Obra privada não medida de novo | o critério 3 fica aberto | média | rodar quando o proprietário quiser |

## Próximo checkpoint

1. Nova medição da obra privada (critério 3).
2. Avaliação humana (D-10).
3. Hifenização (D-04).
4. Limpeza de arte pintada e de balão translúcido (F4-05).
5. Alerta de linha não lida (F4-03).
