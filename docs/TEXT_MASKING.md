# Máscaras de texto (Fase 4)

Regra central: **o retângulo inteiro do OCR nunca é usado como máscara.** Contornos de
balão, retícula (*screentone*), hachuras e o resto da arte ficam fora da remoção.

## Três máscaras por unidade (`render/masks.py`)

| Máscara | Conteúdo | Uso |
|---|---|---|
| `authorized` | área do texto (polígonos das regiões) dilatada em `max(3, 0,2 × altura da linha)` px. Dentro de um balão, é recortada pelo interior do balão erodido em 2 px, para que o contorno nunca entre | limite absoluto: **nenhum** pixel fora dela pode mudar |
| `removal` | só os pixels de **tinta** do texto original (letras, contornos das letras, antialiasing), dentro da autorizada | o que a limpeza apaga |
| `composition` | área útil do balão (ou a área do texto, quando não há balão) | onde o texto novo pode ser desenhado |

As três ficam registradas no `render.json` (pixels, caixa, SHA-256) e podem ser vistas
na camada `masks`.

## Como a tinta é separada da arte

- **Balão liso** (≥ 85% do anel em volta do texto com a cor do fundo): é tinta o pixel
  cuja distância RGB ao fundo passa de 45 (`background_distance`).
- **Fundo texturizado ou balão não liso** (`palette`):
  - `k-means` com 4 cores no **anel** em volta do texto, que é a paleta da arte;
  - `k-means` com 3 cores no **núcleo** do texto;
  - tinta é todo cluster do núcleo distante de todas as cores do anel e com pelo menos
    3% dos pixels.

  Assim, hachuras e retícula que também aparecem no anel **não** viram tinta. O caso
  fica sinalizado com `textured_background`.
- **Antialiasing:** a máscara cresce 1–2 px só sobre pixels intermediários entre a tinta
  e o fundo.
- **Cor da tinta** (`ink_color`): mediana da metade mais forte dos pixels de tinta. É
  usada para manter a cor original do texto quando o contraste é bom.

## Alertas que impedem a modificação

| Alerta | Condição | Efeito |
|---|---|---|
| `empty_mask` | menos de 6 pixels de tinta | unidade `preserved` |
| `excessive_mask` | tinta acima de 65% da área autorizada (provável arte) | unidade `preserved` |
| `textured_background` | tinta separada por paleta | informativo; a limpeza decide se é seguro |

## Ajustes manuais (revisão visual)

`translate-img visual set <obra> <unidade> --removal-add '[[[x,y],...]]'` e
`--removal-subtract` acrescentam ou retiram polígonos da remoção, sempre dentro da
máscara autorizada. A máscara resultante é marcada como `manual`. Ver
[VISUAL_REVIEW.md](VISUAL_REVIEW.md).

## Verificação

Depois da composição, `check_page` compara a página final com o original:

- qualquer pixel alterado fora da união das máscaras autorizadas → página `failed`, e a
  saída é o original;
- alfa alterado → página `failed`.

Nos testes e nas avaliações reais da Fase 4, `changed_outside_authorized` foi **0** em
todas as páginas.
