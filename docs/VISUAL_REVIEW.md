# Revisão visual (Fase 4)

Correções visuais por unidade ficam em `visual-review.json`, na pasta do projeto. O
arquivo é persistente e versionado. Não há interface gráfica nesta fase (Fase 6): as
correções são feitas pela CLI ou pela API, e o resultado é conferido nas camadas de
diagnóstico (`--layers compare,masks`).

```powershell
translate-img visual list  Obra-PTBR\ [--json]
translate-img visual set   Obra-PTBR\ p1a2b3c4d5e6/g001 --font-size 22 --color "#204080"
translate-img visual set   Obra-PTBR\ p1a2b3c4d5e6/g001 --lines "não,\neu ganharia." --mark approved
translate-img visual set   Obra-PTBR\ p1a2b3c4d5e6/g003 --mark preserve_original
translate-img visual clear Obra-PTBR\ p1a2b3c4d5e6/g001
translate-img project render Obra-PTBR\      # refaz só as páginas com correções novas
```

## Campos

| Campo | Efeito |
|---|---|
| `--font` | fonte da unidade (id embutido, `system:ARQ` ou `file:CAMINHO`) |
| `--font-size` | tamanho fixo (sem busca automática); não cabe → `overflow` |
| `--color`, `--stroke auto\|none\|always` | cor do texto e contorno |
| `--rotation`, `--offset DX DY` | ângulo e deslocamento do bloco |
| `--lines` | quebras exatas com `\n`. **Só a posição das quebras pode mudar.** Desde o checkpoint 004-A, `visual set` e `editor.set_visual` **recusam** quebras com palavras diferentes da tradução atual: mudar palavras é mudança de conteúdo e vai pela revisão linguística (`review set --translation`). Uma correção antiga que deixou de bater com a tradução não é aplicada (`visual_lines_mismatch`). Assim, `review.json`, `translation.json`, `visual-review.json` e `render.json` nunca divergem no texto: o desenhado é sempre a tradução efetiva |
| `--letter-spacing`, `--line-spacing` | espaçamentos |
| `--clean-method` | método de limpeza da unidade (`preserve` mantém o original) |
| `--area`, `--bubble` | polígono da área de texto ou do balão, quando a detecção errou |
| `--removal-add`, `--removal-subtract` | polígonos somados ou retirados da máscara de remoção, sempre dentro da autorizada |

## Marcas

| Marca | Efeito na renderização |
|---|---|
| `approved` | **aprovação visual**: uma pessoa conferiu a aparência. Os motivos "brandos" de revisão visual (`no_bubble_found`, `ai_inpainting`) não são adicionados. **Não aprova o conteúdo** (checkpoint 004-A): uma tradução pendente continua pendente até a aprovação linguística (`review approve` / `editor.approve`). Falhas de segurança continuam valendo: fundo inseguro, *overflow*, máscara vazia, glifos ausentes, origem suspeita |
| `pending` | a unidade não é desenhada (`visual_review_pending`) |
| `preserve_original` | o original é mantido, sem pedir revisão |
| `do_not_translate` | igual a `preserve_original`, para texto que não deve ser traduzido (nomes, placas) |
| `locked` | execuções automáticas não mudam a unidade. Os pixels do **resultado anterior** íntegro da mesma imagem (conferido por SHA-256) são mantidos, só dentro da área da unidade. Sem resultado anterior, o original é mantido. O resto da página é renderizado normalmente |

## Validade e versões

Cada correção fica vinculada:

- **à página**, pelo SHA-256 da imagem;
- **à unidade**, pela impressão digital da geometria (regiões, retângulos, polígonos) e
  do texto traduzido usado (`basis`); e também só pela geometria (`geometry`).

Se **só a tradução** mudou (o balão é o mesmo), a correção continua valendo:
posição, área, fonte e efeitos ajustados pela pessoa são aplicados ao texto novo. As
quebras de linha manuais (`lines`), que guardam as palavras antigas, são ignoradas, e
a unidade fica em `review` com `visual_approval_outdated` (a aprovação visual, se
havia, deixa de valer). Decisão do proprietário, 2026-12-29: antes, trocar o texto de
um balão ajustado o deixava com o original. Correções gravadas antes do campo
`geometry` são reconhecidas se a `basis` antiga bate com a geometria atual e um texto
que a unidade já teve (tradução da máquina ou origem).

Se a imagem ou a geometria mudarem, a correção **não é apagada nem aplicada**. A
unidade fica `preserved` com `stale_visual_review`, e a correção continua no arquivo
para a pessoa decidir.

Cada `set` cria uma nova versão (`version`), e as anteriores ficam em `history` (até
50). O `render.json` registra a versão aplicada em cada unidade
(`visual_review_version`). A versão das correções da página entra na chave de cache,
então só as páginas corrigidas são refeitas.

Os comandos `visual` adquirem a trava do projeto antes de ler o arquivo e gravam de
forma atômica.

## Forçar tradução (`force`, Fase 6)

`"force": true` num balão: se a limpeza segura falhar (fundo complexo, máscara vazia ou excessiva), a área do texto (retângulo do texto mais 4 px) é coberta com a mediana das cores ao redor e a tradução é desenhada. O `render.json` marca a unidade com `forced: true`, máscara `forced_cover` e limpeza `cover`. A verificação de pixels continua: nada fora da área coberta e da área de composição pode mudar. `force` não é aparência: continua valendo quando a tradução muda.

`"cover"` (com `force`): `color` (padrão, mediana das cores ao redor), `blur` (desfoque gaussiano forte só dentro do retângulo; máscara `forced_blur`) ou `none` (nada é removido, a tradução vai por cima com contorno; máscara `forced_none`). Com `cover` escolhido, a cobertura vale mesmo quando haveria limpeza segura.

## Redesenhar (`redraw`, Fase 6)

No editor, "🖌 Redesenhar" abre o pincel. A pessoa pinta o que deve sumir
(onomatopeia sobre personagem, marca d'água, balão sobre o cenário), e o fundo
é reconstruído só ali, na próxima renderização da página.

- A área pintada é uma decisão explícita da pessoa. Entra na máscara autorizada
  da página e continua sujeita à verificação de pixels (regra 17). Nada fora
  dela muda.
- Preenchimento: "IA local (MI-GAN)", licença MIT, desligada por padrão e
  ligada por projeto; sem ela, a reconstrução comum do OpenCV (Telea). Nada é
  baixado e nenhum serviço externo é usado. Uma falha da IA cai para o Telea,
  com alerta `redraw_ai_failed`.
- O resultado é um rascunho. Áreas pequenas sobre fundo simples (marca d'água,
  onomatopeia sobre o céu) saem bem; áreas grandes sobre desenho detalhado
  ficam borradas (Telea) ou com marcas (MI-GAN). Revise e ajuste.
- "Limpar tudo" seguido de "Aplicar redesenho" desfaz. O original nunca muda.

