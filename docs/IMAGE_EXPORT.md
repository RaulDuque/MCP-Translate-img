# Exportação das imagens traduzidas (Fase 4)

```powershell
translate-img project export Obra-PTBR\ --format images --to D:\saida\Obra-PTBR-imagens
translate-img project export Obra-PTBR\ --format zip    --to D:\saida\Obra-PTBR.zip
translate-img project export Obra-PTBR\ --format cbz    --to D:\saida\Obra-PTBR.cbz
translate-img project export Obra-PTBR\ --format cbz    --to D:\saida\capitulos --per-chapter
translate-img project export Obra-PTBR\ --format zip    --to D:\saida\x.zip --exclude-review
```

A exportação textual da Fase 3 continua igual (`project export <obra> --zip textos.zip`).

## O que entra e o que nunca entra

| Entra | Nunca entra |
|---|---|
| PNGs renderizados, com a estrutura `capítulo/página.png` (ou só `página.png` em `--per-chapter`) | imagens originais |
| `render-report.md` (pastas e ZIP), com o estado de cada página | `project.json`, `render.json`, `visual-review.json`, SQLite, configurações, caminhos absolutos, modelos, caches |

O CBZ leva só as imagens, em ordem natural, como os leitores esperam.

## Regras de segurança

- Cada imagem é conferida contra o SHA-256 registrado no `project.json`. Se alguma
  estiver ausente ou adulterada, a exportação é **recusada** inteira ("renderize de
  novo").
- Entram só páginas `rendered`, `review` (a menos que `--exclude-review` seja usado) e
  `preserved`. Páginas `failed`, `blocked` ou nunca renderizadas ficam de fora, e o
  relatório as lista.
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
