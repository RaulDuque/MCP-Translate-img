# Relatório de desenvolvimento — 2026-12-26 / Fase 6, terceira entrega do editor

## Resumo executivo
Objetivo: deixar o editor da janela usável no capítulo real do proprietário, a
partir dos pedidos feitos durante o uso. **Estado: entrega concluída**; a Fase 6
continua em andamento (faltam união e separação de unidades, páginas virtuais no
editor, assinatura e instalador do `.exe`). Também foram escritos o guia de
todas as funções ([docs/FUNCOES.md](../docs/FUNCOES.md)) e o passo a passo
previsto para levar o programa a sites ([docs/WEB_INTEGRATION.md](../docs/WEB_INTEGRATION.md)).
O servidor MCP e a API REST continuam na Fase 5, que não foi iniciada.

## Alterações implementadas
- **Balões:**
  - "🚫 Não traduzir", "🗑 Excluir balão" (detecção errada) e "＋ Criar balão" (OCR local da área ou texto escrito; `review.json` → `add`, unidades `m###`);
  - menu do botão direito;
  - filtros com contagem;
  - seleção múltipla com ações em lote (aprovar, forçar, excluir, não traduzir, restaurar).
- **Caixa do texto:** mover e redimensionar na imagem original e na traduzida (campo `area`, salvo na hora, com prévia).
- **Páginas:**
  - "🏁 Concluir página" (`visual-review.json` → `pages[].done`);
  - "✂ Cortar faixa" (`pages[].cuts`, aplicado só à imagem final e depois da verificação de pixels).
- **⚡ Forçar tradução** (decisão do proprietário, registrada em `docs/proximos-passos/DECISOES.md`):
  - quando a pessoa manda, balão a balão, a área do texto é coberta com a mediana das cores ao redor e a tradução é desenhada;
  - balão criado à mão já conta como ordem;
  - o automático continua preservando o original;
  - `check_page` continua valendo fora da área.
- **Revisão:**
  - a aprovação visual dada a outro texto deixa de valer e o balão é desenhado no automático (antes ficava o original);
  - aprovar um balão com "OCR suspeito" confirma a leitura;
  - "Aplicar e renderizar" salva antes a tradução digitada;
  - prévia ao digitar;
  - sugestões de acento ("ja" → "já") e corretor do Windows em pt-BR.
- **Documentação:** `docs/GUI.md`, `docs/JSON_FORMATS.md`, `docs/VISUAL_REVIEW.md`, `docs/FUNCOES.md` (novo), `docs/WEB_INTEGRATION.md`, `docs/AGENTS_CONNECT.md`, `docs/ROADMAP.md`, `README.md`, `llms.txt`.

## Testes e verificações
- `pytest -q` (Windows 11, Python 3.12, CPU): **960 passed, 8 skipped** (4 min 38 s), na versão com "Forçar tradução".
- Os commits seguintes passaram nos testes de editor, renderização e janela (`tests/test_added_units.py`, `tests/test_render_core.py`, `tests/test_render_io.py`, `tests/test_gui.py`).
- `ruff check`, `ruff format --check` e `mypy src` (estrito): sem problemas.
- `node --check` no `app.js`.
- Testes novos:
  - balões criados à mão;
  - cortes (a imagem final perde a faixa, o original e a verificação não mudam);
  - aprovação de leitura suspeita;
  - página concluída;
  - gravar e retirar `force`;
  - balão forçado cobre só a área e `changed_outside == 0`;
  - aprovação visual antiga.
- **Não executado:** cliques reais dentro da janela (arrastar a alça, menus, lote). O proprietário usou a janela no capítulo real durante a sessão. A prévia do balão criado à mão na página 008 foi conferida sem gravar: desenhado, estado `review`.

## Evidências e qualidade
- Uso real no capítulo privado do proprietário. Imagens da obra não vão para o repositório nem para este relatório.
- O "Forçar" é visivelmente um retângulo quando a caixa não cobre toda a letra original; a pessoa ajusta a caixa ou desfaz.

## GitHub
- Branch `fase-6-editor-2`, PR #13; os commits desta entrega vão de `3053ece` ao commit deste relatório.
- Merge na `main` pedido pelo proprietário em 2026-12-26, junto com a PR #14 (Fase 4).

## Riscos e bloqueios
- "Forçar tradução" afrouxa, por ordem da pessoa, a regra de preservar o original quando não há limpeza segura. Mitigação: só balão a balão, reversível, e a verificação fora da área continua.
- As sugestões de acento são uma lista local pequena. O corretor completo depende do pacote de idioma do Windows.
- O `.exe` não é assinado (D-06).

## Próximo checkpoint
- Fonte por tipo de balão, com maiúsculas por tipo (lista do proprietário). Fontes de terceiros só como `system:`/`file:`, nunca embutidas.
- Moldes de balão.
- União e separação de unidades no editor.
- Fase 5 (MCP/REST) quando o proprietário decidir começar.
