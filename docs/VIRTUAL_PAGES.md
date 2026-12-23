# União virtual de imagens consecutivas (004-C §10 a §13)

**Situação: implementada no checkpoint 004-C, ligada por padrão e desligável**
(`--no-virtual-union`, ou `ProjectOptions.virtual_union=False`). O projeto
técnico e o diagnóstico vêm do 004-B. Os resultados na obra de teste estão no
relatório da Fase 4.

Código:

| Módulo | Papel |
|---|---|
| `virtual.py` | núcleo: plano, janela, continuidade, mapeamento |
| `translation/virtual_project.py` | orquestração no projeto |
| `render/virtual_render.py` | renderização distribuída e consistência do par |

Testes: `tests/test_virtual_union.py`.

## O problema

Capítulos de webtoon chegam como imagens verticais cortadas em alturas
arbitrárias. Um balão pode ser cortado entre a imagem *A* e a *B*. Processadas
isoladamente:

- o OCR lê meio balão em cada imagem, e as linhas cortadas viram lixo ou
  fragmentos;
- o detector de balões não acha o contorno fechado, e a limpeza é recusada.

## Fluxo

1. **Emenda candidata.** *A* e *B* são do **mesmo capítulo**, consecutivas na
   ordem natural dos nomes, e um grupo de texto encosta (até 6 px) na borda de
   baixo de *A* ou na de cima de *B*. A união nunca cruza capítulos.
2. **Elegibilidade explícita.** As duas imagens precisam ter a **mesma largura**
   e o **mesmo modo de cor**. Nada é redimensionado, convertido ou deformado. Se
   não tiverem, o par fica independente e sinalizado em
   `project.json → seams["<A>|<B>"]` (`width_mismatch`, `mode_mismatch`),
   com os grupos da borda listados em `flagged`.
3. **Janela limitada.** A janela junta as últimas `ka` linhas de *A* e as
   primeiras `kb` de *B*. A altura de cada lado é 2,5× a maior altura de grupo
   encostado na borda, limitada entre 320 e 1400 px (nunca a imagem inteira). A
   janela fica só em memória. O digest dos pixels e da forma
   (`window_sha256`) é registrado e conferido de novo na renderização.
4. **OCR na janela.** Usa o mesmo motor, a primeira e a segunda passagem, o
   agrupamento e o idioma das páginas. Uma **unidade virtual** é um grupo da
   janela que **atravessa** a emenda (3 px ou mais de cada lado) **e** cobre
   horizontalmente (30% ou mais) um grupo encostado na borda. Leitura
   implausível ou sem continuidade fica independente e sinalizada (`uncertain`
   com o motivo). Se não sobrar nenhum grupo, o par também fica independente
   (`no_crossing_text`).
5. **Tradução única.** A página virtual `<pasta>/<a>+<b>.virtual` é traduzida
   uma única vez, com o mesmo motor, memória, glossário, estilo, verificações e
   revisão das páginas reais. A unidade tem ID estável
   `<id da página virtual>/gNNN`.
6. **Absorção.** Os grupos de *A* e de *B* cobertos (30% ou mais da área) pela
   unidade virtual saem da tradução da página. Ficam registrados em
   `pages[...].virtual_merged` e em `translation.json → virtual_merged`, com a
   referência à página virtual. As traduções automáticas anteriores são
   reaproveitadas, e o tradutor não é chamado de novo.
7. **Renderização distribuída** (`render/virtual_render.py`):
   - a janela é refeita a partir dos dois originais e conferida pelo digest;
   - o mesmo `render_page` das páginas roda na janela: balão, máscaras, limpeza,
     composição e verificação de pixels;
   - cada arquivo recebe só as **suas** linhas, com a **máscara autorizada** da
     parte. A página aplica a parte e passa pela **própria** verificação de
     pixels: zero pixel alterado fora das máscaras dela;
   - se a parte colide com algo que a página já alterou, ela é recusada
     (`virtual_conflict`).
8. **Consistência do par.** A parte tem de estar aplicada nos **dois** arquivos
   ou em nenhum. Se só um lado aplicou (falha, conflito ou reprovação), a união
   é recusada (`dropped`, com a base registrada) e o lado que aplicou é refeito
   sem ela. A recusa é lembrada: só volta a ser tentada se a tradução ou a
   janela mudarem.
9. **Interrupção.** Antes de renderizar, o manifesto marca `pending`. Se a
   execução parar entre os dois lados:
   - `render-status` mostra `virtual_problem` nas duas páginas;
   - a exportação recusa as duas;
   - a próxima renderização concilia o par.

   Nunca há atualização pela metade sem indicação.
10. **Exportação.** Os arquivos continuam separados, com os mesmos nomes e
    dimensões dos originais. A página virtual não é exportada como imagem. O
    texto da unidade aparece nas exportações de texto, logo depois de *A*.

## Dependências e invalidação

| Muda | Efeito |
|---|---|
| imagem *A* ou *B*, análise de *A* ou *B*, OCR, configurações da união | a janela é relida (chave `analysis_key` da página virtual) |
| grupos absorvidos | só *A* e *B* são retraduzidas (a chave de tradução inclui `virtual_merged`) |
| tradução ou revisão da unidade virtual | as **duas** imagens são refeitas (a chave de renderização de cada uma inclui o digest da sua parte). As outras páginas são reaproveitadas |
| unidade virtual editada sem renderizar | `render-status --verify` e a exportação acusam: "tradução da união virtual alterada" |

## Representação (versão `1`)

`virtual/<a>+<b>.virtual.analysis.json` é uma análise comum (só os grupos que
atravessam a emenda) mais o bloco `virtual`. O mesmo bloco vai para
`.translation.json`:

```
"virtual": {
  "version": "1",
  "window_sha256": "<pixels+forma>",
  "window": {"width", "height", "mode"},
  "seam": {"width", "seam_y", "a_rows", "b_rows", "a_edge_groups", "b_edge_groups"},
  "parts": [
    {"page_id", "path", "sha256", "offset_y", "window_rows": [y0, y1],
     "file_rows": [y0, y1], "merged": ["g003", ...]},
    {...}
  ],
  "uncertain": [{"group_id", "reason"}],
  "window_groups": N,
  "settings": {...}
}
```

| Onde | O que registra |
|---|---|
| `project.json → virtual[<id>]` | `path`, `chapter`, `pages`, `parts`, `state`, chaves e hashes (`analysis_key`, `analysis_sha256`, `translation_key`, `translation_sha256`), `units`, `needs_review` e `render`. `render` guarda `patches`: página → digest da parte, mais `basis`, `pending`, `dropped`, `reason` e `applied` |
| `project.json → seams["<A>|<B>"]` | diagnóstico de cada emenda candidata: `virtual`, `independent` (com o motivo) ou `failed` |
| `pages[...].render.virtual_applied` | id → digest das partes presentes na imagem renderizada |
| `render.json → key_components.virtual` | as partes oferecidas (id + digest) |
| `render.json → virtual` | `applied`, `conflicts` |

Coordenadas: `janela_y = y_A + offset_y(A)` e `janela_y = y_B + offset_y(B)`. Os
polígonos e caixas da unidade virtual estão em coordenadas da janela.

Compatibilidade: projetos anteriores não têm `virtual`. Na primeira execução
com a união ligada, as emendas são calculadas, e só as páginas com grupos
absorvidos são retraduzidas (sem novo uso do tradutor).

## Correção manual

| Ação | Como |
|---|---|
| desligar uma emenda | `review.json → pages[<id de A>].seam_below = "independent"` (`"auto"` religa) |
| revisar a unidade virtual | como qualquer unidade: `editor.list_units(<id virtual>)`, `edit_translation`, `approve`, `set_visual`... O editor lista as páginas virtuais em `list_pages` com `virtual: true` |
| aplicar as edições | `editor.refresh([<id virtual>])` reprocessa as duas imagens do par |
| desligar tudo | `--no-virtual-union` |

## Testes (arte sintética)

- plano e elegibilidade: borda, largura diferente, janela limitada, digest;
- continuidade: grupo sem continuidade, leitura implausível, absorção;
- tradução única, IDs estáveis, exportação de texto;
- reexecução sem reler nada;
- renderização distribuída: verificação por arquivo, nada fora das linhas da
  janela, dimensões preservadas, exportação separada;
- edição da unidade virtual: só as duas imagens refeitas;
- falha de um lado: o outro volta sem a parte, e a recusa é lembrada;
- interrupção entre os dois lados: sinalizada, exportação recusada, conciliada
  na retomada;
- união desligada e religada; emenda independente por decisão manual;
- falsa continuidade; fronteira de capítulo;
- cobertura conta a unidade virtual uma única vez.

## Limitações

- **L61.** Só uniões de **duas** imagens. Um balão que ocupa três ou mais
  imagens (a do meio inteira dentro do balão) não é unido: cada emenda é tratada
  em separado e a do meio fica sinalizada.
- **L62.** As camadas de diagnóstico (`layers/`) de *A* e *B* não mostram a parte
  virtual. Ela aparece na imagem final e no `render.json` da janela.
- **L63.** A prévia do editor (`preview_page`) recusa páginas virtuais.
  Renderize o par.
