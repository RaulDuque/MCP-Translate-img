# Exportação das imagens traduzidas (Fase 4)

```powershell
translate-img project export Obra-PTBR\ --format images --to D:\saida\Obra-PTBR-imagens
translate-img project export Obra-PTBR\ --format zip    --to D:\saida\Obra-PTBR.zip
translate-img project export Obra-PTBR\ --format cbz    --to D:\saida\Obra-PTBR.cbz
translate-img project export Obra-PTBR\ --format cbz    --to D:\saida\capitulos --per-chapter
translate-img project export Obra-PTBR\ --format zip    --to D:\saida\x.zip --exclude-review
translate-img project export Obra-PTBR\ --format cbz    --to D:\saida\x.cbz --confirm-unreviewed
translate-img project export Obra-PTBR\ --format cbz    --to D:\saida\x.cbz --allow-partial
translate-img project mode   Obra-PTBR\ professional     # automatic | assisted | professional
```

## Modos de trabalho (checkpoint 004-A)

| Modo | Exportação |
|---|---|
| `automatic` | permitida; o relatório declara quantas unidades foram desenhadas **sem revisão humana** |
| `assisted` (padrão) | traduções sem revisão humana exigem `--confirm-unreviewed` |
| `professional` | só páginas finalizadas: cada unidade com aprovação linguística **e** visual, ou com marca manual de manter o original |

Em todos os modos a renderização gera prévias das traduções seguras. O modo só decide o
que pode ser exportado. Ele fica no `project.json` e pode ser trocado a qualquer momento.

## Atualidade e exportação parcial

Uma imagem só entra se for **íntegra e atual** (`render/integrity.py`):

- caminhos do manifesto iguais aos esperados para a página, sem link, junction nem `..`
  em nenhuma pasta;
- `render.json` com o mesmo id, caminho e SHA-256 da página, a mesma saída e a mesma chave;
- SHA-256 conferido nos bytes que são de fato exportados (lidos uma vez só);
- cada componente da chave recalculado: tradução, revisão linguística (`review.json`) e
  visual, fontes, perfil, inpainting e versão do motor.

Uma renderização íntegra mas desatualizada (por exemplo, editada e ainda não
renderizada de novo) é **obsoleta**. O arquivo antigo é mantido, mas não é exportado
como atual. `project render-status --verify` mostra `current`, `stale` e os motivos.

Se alguma página ficar de fora, a exportação é **recusada** e nada é gravado. Com
`--allow-partial`:

- o pacote leva `-PARCIAL` no nome (por capítulo, só os capítulos incompletos);
- o `render-report.md` lista cada página omitida e o motivo.

Um capítulo incompleto nunca parece completo.

A exportação textual da Fase 3 continua igual (`project export <obra> --zip textos.zip`).

## O que entra e o que nunca entra

| Entra | Nunca entra |
|---|---|
| PNGs renderizados, com a estrutura `capítulo/página.png` (ou só `página.png` em `--per-chapter`) | imagens originais |
| `render-report.md` (todos os formatos, inclusive CBZ por capítulo): modo, imagens, páginas omitidas e motivos, unidades sem revisão humana | `project.json`, `render.json`, `visual-review.json`, SQLite, configurações, caminhos absolutos, modelos, caches |

O CBZ leva as imagens em ordem natural e o `render-report.md` (leitores ignoram arquivos
que não são imagens).

## Regras de segurança

- Imagem ausente, adulterada, obsoleta, `failed`, `blocked` ou nunca renderizada: a
  exportação é recusada inteira, a menos que `--allow-partial` seja usado (veja acima).
- Entram só páginas `rendered`, `review` (a menos que `--exclude-review` seja usado) e
  `preserved`.
- Os nomes internos são validados (sem `..`, sem caminho absoluto, sem caracteres
  inválidos no Windows).
- O destino não pode ficar dentro do projeto nem ser um link. Um destino existente
  **não** é sobrescrito sem `--overwrite`, e uma pasta de destino precisa estar vazia.
- ZIP e CBZ são gravados num arquivo temporário (`.part`), uma página por vez, e só
  então renomeados. Uma falha no meio não deixa pacote parcial.
- O resultado informa o SHA-256 de cada pacote gerado.

## Publicação

Exportar não publica nada. Publicar obras de terceiros depende de licença ou permissão
do titular. O projeto não envia imagens nem textos a serviços externos.
