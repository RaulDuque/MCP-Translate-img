# Relatório de desenvolvimento — 2026-12-26 / Fase 4, finalização (checkpoint 3)

Branch `fase-4-conclusao`. A segunda entrega da Fase 6 está na PR #13
(`fase-6-editor-2`), em separado.

## Resumo executivo

- **Obra privada medida de novo (critério 3):**
  - cobertura visual traduzível de **72,0%** (788 de 1 095), contra 70,4% (777
    de 1 104) na 004-D;
  - a meta de 90% **não** foi alcançada: faltam 198 unidades;
  - 0 pixel fora das máscaras em 300 de 300 páginas e janelas;
  - os originais estão intactos, fora o `Capítulo 251.zip`, que já era diferente
    antes da execução (veja Evidências).
- **F4-03 concluída:** o alerta `possible_missed_text` manda para revisão a
  unidade que tem tinta de texto colada a ela que nenhuma unidade leu.
  - Conjunto D: 0 alertas em 167 unidades (0% de falso positivo).
  - *Pepper&Carrot* ep06: 8 de 77 unidades, entre elas o "I..." que ficava sem
    ler.
- **F4-10 concluída:** só na CPU, 8,3 s por página com 2 núcleos e 4,5 s com 4,
  com cerca de 0,7 GB de memória máxima e o mesmo resultado.
- **F4-12, ferramenta pronta:** `scripts/human_eval.py` sorteia as páginas, monta
  original e traduzida lado a lado, e agrega as notas. Falta a avaliação do
  proprietário (D-10).

## Alterações implementadas

| Arquivo | Mudança |
|---|---|
| `render/masks.py` | Conta a tinta da cor do texto até 10 px da unidade, fora dela e fora de outras unidades (`known_text`). A partir de 15 px, alerta `possible_missed_text`. A remoção continua limitada à área autorizada. |
| `render/page.py` | Passa o texto das outras unidades e transforma o alerta em motivo de revisão (exceto se aprovado). |
| `render/document.py` | `RENDER_ENGINE_VERSION = "phase4-f2"`. |
| `scripts/human_eval.py` | `make` (sorteio com semente, lado a lado, CSV e roteiro) e `summarize` (médias e contagens, sem comentários). |
| `scripts/bench_cpu.py` | Pipeline real preso a N núcleos, com memória máxima amostrada. |
| `tests/test_render_f4.py`, `tests/test_human_eval.py` | Alerta presente e ausente, exclusão do texto de outra unidade, montagem e agregação da avaliação. |
| Documentação | FASE_4 (F4-03, F4-10 e F4-12, critério 3), ROADMAP (bloco da finalização), LIMITATIONS (L90 e L91), JSON_FORMATS (`phase4-f2`). |

### Como o alerta evita falsos positivos

- Ele não usa um limiar novo de cor: reaproveita a paleta que já separa tinta e
  fundo. Só conta os traços que `own_strokes` descartou por não tocarem o texto.
- A primeira versão alertava na P05 do ep06 por causa do topo de "Because", que já
  é outra unidade.
- Por isso, o texto das outras unidades da página é descontado. Esse texto é a
  área do OCR, que já existe e não é recalculada.

## Testes e verificações

| Comando | Resultado |
|---|---|
| `pytest` (suíte completa, branch `fase-4-conclusao`) | 952 passaram, 8 pulados |
| `ruff check .` e `ruff format --check .` | limpos |
| `mypy` (src, estrito) | limpo, 85 arquivos |

### Obra privada (cascata Qwen3.5-4B → Gemma 12B, GPU; renderização `phase4-f1`)

A renderização usou o código da `main` (`phase4-f1`), sem o alerta novo. O alerta
não muda o que é desenhado, só o estado de revisão.

| Métrica | 004-D | **F4 (2026-12-26)** |
|---|---:|---:|
| Desenhadas | 777 | **788** |
| Traduzíveis (denominador) | 1 104 | **1 095** |
| Preservações intencionais | 222 | 222 |
| **Cobertura visual traduzível** | 70,4% | **72,0%** |
| Cobertura linguística | 93,6% | 94,2% |
| Taxa de conclusão | 75,3% | 76,7% |
| Taxa de falhas | 29,6% | 28,0% |
| Desenhadas sem alerta automático | 87,0% | 86,8% |
| Pixels fora das máscaras | 0 | **0** (300 de 300 no `check_page`) |

| Motivo de não desenho | 004-D | F4 |
|---|---:|---:|
| Origem suspeita | 157 | 154 |
| Fundo inseguro | 88 | 85 |
| Idêntica à origem | 31 | 26 |
| Fundo texturizado | 29 | 21 |
| Overflow | 17 | 16 |
| Máscara excessiva | 4 | 4 |
| Área vazia | — | 1 |

- **Tempo:** a tradução levou 21 min, com a cascata na GPU.
  A renderização levou 11 min, para 279 imagens.
- **Leitura honesta:**
  - o ganho foi de 11 unidades desenhadas, e o denominador caiu 9;
  - as melhorias do F4 (texto claro, balões sem contorno, área lisa) foram
    feitas para casos do Conjunto D e do *Pepper&Carrot*, e a obra privada
    tem pouco desses casos;
  - os bloqueios grandes continuam os mesmos:
    - origem suspeita (154), quase toda de SFX estilizados e texto ilegível;
    - fundo inseguro ou texturizado (106).
- **Para chegar a 90%** (986 de 1 095) seria preciso:
  - limpar arte pintada com segurança (inpainting, hoje desligado por padrão e
    com revisão obrigatória);
  - ou ler SFX estilizados.

  Nenhuma das duas cabe sem afrouxar as regras 17 e 22. Fica para a decisão
  D-11.

### F4-10 — desempenho (Conjunto D, inglês, 24 páginas, só CPU)

| Núcleos | s/página | Tradução | Renderização | Memória máxima | Desenhados | Fora das máscaras |
|---:|---:|---:|---:|---:|---:|---:|
| 2 | 8,25 | 175 s | 23 s | 711 MB | 97,2% | 0 |
| 4 | 4,53 | 86 s | 22 s | 682 MB | 97,2% | 0 |

## Evidências e qualidade

- **Originais:** 280 arquivos conferidos antes e depois. Os dois resultados são
  idênticos (`changed: 1`). O único diferente é o `Capítulo 251.zip`, que
  apareceu depois do retrato de SHA-256. A execução não o alterou.
- **Privacidade:**
  - as métricas da obra privada ficam em `M-teste/avaliacao-F4/` (fora do Git);
  - este relatório traz só números agregados;
  - nenhuma imagem, tradução ou nome da obra foi publicado;
  - `git diff --cached` passou pela busca de termos privados em todos os
    commits: 0 ocorrências.
- **Regras 17 e 22:** o alerta só manda para revisão; não aumenta a área
  apagada. Nenhuma proteção foi afrouxada.

## GitHub

- Branch `fase-4-conclusao`, commits deste checkpoint; PR aberta para a `main`
  (o número está na resposta final). Merge só com pedido do proprietário.
- PR #13 (Fase 6, segunda entrega) aberta à parte.

## Riscos e bloqueios

- A meta de 90% na obra privada continua longe. Está documentado; a decisão é a
  D-11.
- O alerta foi medido em dois conjuntos (167 + 77 unidades); a obra privada ainda
  não foi renderizada com ele.
- A medida de desempenho simula só o número de núcleos.
- Dependem do proprietário: D-04 (Pyphen), D-10 (avaliação humana), D-03
  (referências visuais) e D-05 (tag).

## Próximo checkpoint

- F4-12: o proprietário faz a avaliação com `scripts/human_eval.py`, cerca de
  1 hora.
- F4-13: fechamento da Fase 4, depois de D-11 e D-10.
- Fase 6: união e separação de unidades (F6-06), páginas virtuais no editor
  (F6-07) e instalador (F6-09).
