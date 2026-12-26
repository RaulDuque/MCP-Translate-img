# Relatório de desenvolvimento — 2026-12-25 / Fase 4, finalização (checkpoint 1: F4-01 e F4-09)

## Resumo executivo

**Pedidos do proprietário:**
- "a Fase 4 deve servir para várias imagens diferentes";
- "tudo deve ser feito de forma gratuita";
- "criar uma pasta de documentação sobre os próximos passos até a finalização";
- "focar em finalizar a Fase 4".

**O que foi feito:**
1. **Plano completo** em `docs/proximos-passos/`:
   - tarefas, critérios de conclusão, recursos gratuitos e decisões pendentes das
     fases 4 a 7;
   - a Fase 4 está dividida em F4-01 a F4-13.
2. **F4-01, Conjunto D:** um gerador de páginas variadas, sintéticas e publicáveis,
   com gabarito, e uma avaliação por categoria. Ele cobre:
   - 4 formatos, 6 balões, 6 fundos de balão, 7 estilos de texto;
   - 6 degradações e 6 idiomas de origem.
3. **Dois defeitos reais do OCR,** encontrados pelo Conjunto D e corrigidos:
   - um fazia **projetos novos com mais de uma página perderem quase todo o
     texto** depois da primeira página, desde o 004-C;
   - o outro duplicava linhas já lidas.
4. **F4-09, auditoria de generalidade:** nenhuma regra ligada a uma obra.

**Estado:** parcial. F4-01 e F4-09 estão concluídas; as outras tarefas da Fase 4
estão abertas (ver o plano).

## Alterações implementadas

| Arquivo | O quê |
|---|---|
| `docs/proximos-passos/*.md` | README (princípios e ordem), FASE_4 a FASE_7, RECURSOS_GRATUITOS, DECISOES (D-01 a D-11) |
| `tests/diverse_set.py` | Gerador determinístico do Conjunto D. A arte é de formas geométricas e o texto é inventado. As fontes latinas são as embutidas (OFL); as CJK vêm do sistema e são usadas só para gerar. Inclui o gabarito por item e a associação entre unidade do OCR e item (`match_target`) |
| `scripts/eval_diverse.py` | Gera o conjunto, roda o pipeline real (um projeto por idioma) e mede por categoria. Grava `metrics.json` e `resumo.md`; `--reuse` refaz só as métricas |
| `tests/test_diverse_set.py` | Determinismo, cobertura dos eixos, gabarito coerente (caixas dentro da página, tinta presente, itens sem sobreposição), idiomas pulados, associação |
| `src/mcp_translate_img/ocr/rapid.py` | Defeito 1, abaixo. Toda chamada ao RapidOCR informa as etapas (`FULL_PIPELINE`, `LINE_ONLY`). `adapter_version` 2 entra no `describe()` e, por isso, na chave da análise |
| `src/mcp_translate_img/ocr/second_pass.py` | Defeito 2, abaixo. Uma faixa que cobre uma região já lida não vira "texto ausente" (`SECOND_PASS_VERSION` 2) |
| `tests/test_ocr_engines.py`, `tests/test_ocr_integration.py`, `tests/test_ocr_second_pass.py` | Testes de regressão dos dois defeitos: um com um RapidOCR falso que guarda os parâmetros, outro com os modelos reais e o terceiro com uma faixa sobre texto lido |
| `docs/LIMITATIONS.md` | L85 (Conjunto D é sintético) e L86 (alcance do defeito 1) |
| `README.md` | Aponta para o plano |

### Defeito 1: página seguinte lida sem detecção

- **Causa:** o RapidOCR guarda os parâmetros de cada chamada (`update_params`). A
  segunda passagem (004-C) relê linhas com `use_det=False`, e a chamada seguinte,
  sem parâmetros, **continuava sem detecção**.
- **Efeito:** num projeto novo, cada página posterior a uma releitura era lida
  como uma linha só e perdia quase todo o texto. Parte dele voltava pela busca de
  texto ausente, mas mal.
- **Exemplo do diagnóstico:** a mesma página isolada deu 10 linhas; precedida de
  outra página, deu 2.
- **Correção:** cada chamada informa as três etapas. A versão do adaptador mudou a
  chave da análise, e a retomada refaz o OCR de projetos antigos.
- **Alcance:** projetos novos criados entre o 004-C e esta correção.
  - A medição da obra privada (004-C e 004-D) **não** foi afetada: ela
    reaproveitou a primeira passagem do OCR feita antes do defeito.
  - Conferência: as 8 primeiras páginas refeitas do zero, com a correção,
    deram as mesmas unidades e linhas do 004-D.

### Defeito 2: cópia de linha já lida

- **Causa:** a busca de texto ausente aceitava como candidato uma área clara
  grande, como o fundo de um quadro, que já continha texto lido.
- **Efeito:** a faixa da linha, com a largura do quadro, era relida e virava uma
  região nova ("WHOLEFTTHE" sobre "WHO LEFT THE"). Ela entrava no balão e
  poluía o texto de origem.
- **Correção:** a faixa é pulada e registrada.
- **Obra privada (004-D):** 0 regiões desse tipo, contadas por leitura das
  análises.

## Testes e verificações

- **Ambiente:** Windows 11, Python 3.12.10, CPU.
- **Suíte completa** depois do defeito 1 (`python -m pytest -q`): 927 passaram e
  8 foram pulados, em 310 s.
- **Suíte completa final,** com os dois defeitos corrigidos: 928 passaram e 8 foram
  pulados, em 263 s. `tests/test_ocr_second_pass.py`: 32 passaram.
- **Lint e tipos:** `ruff check .` e `ruff format --check .` sem pendências;
  `mypy` (configuração do projeto) sem erros.

**Conjunto D** (`python scripts/eval_diverse.py --work-dir … --out …`): 34
páginas, 158 itens, tudo local, sem modelo de linguagem.

| Medida | Antes das correções | Só o defeito 1 corrigido | Os dois corrigidos |
|---|---|---|---|
| Itens detectados | 78,5% | 98,1% | **99,4%** |
| CER médio do OCR | 0,045 | 0,026 | **0,019** |
| Itens traduzidos | 78,5% | 98,1% | **99,4%** |
| Itens desenhados (cobertura) | 76,6% | 95,6% | **97,5%** |
| Itens padrão desenhados (meta ≥ 90%) | 91,1% | 96,7% | **98,9%** |
| Pixels alterados fora das máscaras | 0 | 0 | **0** |
| Originais alterados | 0 | 0 | **0** |
| Tempo (tradução + renderização) | 118 s | 293 s | 258 s |

O tempo subiu porque agora todas as páginas são lidas de verdade.

**Por categoria** (os dois defeitos corrigidos):
- **Idiomas:** en 96%; es, pt-BR, ja, ko e zh 100%.
- **Formatos:** mangá 100%, HQ 100%, webtoon 93%, tirinha 94%.
- **Fundos de balão:** branco, colorido, degradê, retícula, ruído e escuro, todos
  entre 97% e 100%.
- **Estilos de texto:**
  - claro sobre escuro, pequeno, grande e colorido: 100%;
  - contornado: 89%;
  - girado: 67%.
- **Degradações:** JPEG 60, 85, escala 0,7× e 1,4×: entre 97% e 100%; ruído:
  75%.

**Os 4 itens que faltam:**
- 2 textos girados direto sobre a arte, não desenhados por fundo texturizado.
  Essa é a preservação correta até haver limpeza segura (F4-05).
- 1 texto contornado sobre arte com ruído, com overflow (F4-06).
- 1 texto em Bangers itálica num balão com degradê, que o detector não encontra:
  nem o RapidOCR padrão nem os limiares testados acham.

**Medição da obra privada com OCR do zero** (configuração do 004-D: cascata, GPU):
- iniciada e **interrompida por mim** depois de 8 páginas;
- motivo: o resultado era idêntico ao do 004-D, e as 279 páginas levariam horas
  de GPU para repetir números já medidos;
- o processo e o `llama-server` foram encerrados pelo PID;
- a saída parcial fica em `M-teste/`, privada e ignorada pelo Git.

**Originais da obra privada:** as 279 imagens estão iguais ao instantâneo. O único
arquivo diferente é `Capítulo 251.zip`, que apareceu na pasta depois do
instantâneo; isso já tinha sido registrado no 004-D.

## Evidências e qualidade

- As imagens do Conjunto D são próprias e publicáveis, mas não entram no Git: são
  regeneradas por semente.
- As métricas acima são automáticas e não substituem a avaliação humana (F4-12).
- O Conjunto D é sintético (L85). A confirmação em quadrinhos reais de licença
  livre depende da decisão D-01 (F4-02).

## GitHub

- Branch: `fase-4-finalizacao`, criada da `main` em `4d57ccd`.
- Commits: `0a7bfee` (plano, Conjunto D e defeito 1) e `b9cc2d6` (defeito 2). O
  commit deste relatório, o PR e a CI estão na resposta final.
- O PR #10 (relatório da 004-D) e o PR #11 (interface) continuam abertos.
  `docs/LIMITATIONS.md` recebe linhas novas aqui e no PR #11 no mesmo ponto.
  Quem fizer o segundo merge pode precisar juntar as linhas, sem perda.

## Riscos e bloqueios

| Risco | Impacto | Prioridade | Mitigação |
|---|---|---|---|
| Projetos novos feitos entre o 004-C e esta correção têm OCR incompleto | traduções faltando nesses projetos | alta | retomar (`project resume`): a chave nova refaz o OCR |
| O Conjunto D é mais fácil que quadrinhos reais | cobertura otimista | média | F4-02 (licença livre, D-01) e F4-12 (avaliação humana) |
| Texto sobre a arte e texto girado ainda ficam sem desenho | menos cobertura em SFX e narração sobre a arte | média | F4-05 (limpeza segura), sem afrouxar a regra 17 |

## Próximo checkpoint

1. **F4-04 e F4-03:** detecção de fontes itálicas e condensadas e alerta de texto
   não lido.
2. **F4-05:** limpeza segura de textura e retícula para texto sobre a arte.
3. **F4-06:** overflow sem reescrever.
4. **F4-08:** "idêntico à origem".
5. **Decisões do proprietário:** D-01 (download de *Pepper&Carrot*, CC-BY) e D-10
   (avaliação humana).
