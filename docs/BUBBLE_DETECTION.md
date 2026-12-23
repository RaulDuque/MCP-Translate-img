# Detecção de balões (Fases 3 e 4)

**Estado (v0.4.0):** a detecção é **convencional**, sem modelo treinado: `flood_v1`, em
`render/bubbles.py`. Ela cumpre o contrato `BubbleDetector` definido na Fase 3
(`mcp_translate_img/bubbles.py`), por meio de `FloodBubbleDetector`. É heurística
(`heuristic: True`), e as unidades com resultado incerto vão para revisão.

O **agrupamento** de linhas em unidades continua sendo o da Fase 2 (proximidade) e pode
ser corrigido com `review merge/split/order`.

## Algoritmo `flood_v1`

Para cada unidade de tradução, já validada geometricamente:

1. **Fundo provável.** Vem do anel de pixels em volta do texto: cor mediana, desvio e
   fração do anel com essa cor (`background_share`).
2. **Preenchimento.** A partir do anel, por pixels parecidos com o fundo (distância RGB
   ≤ 38), numa janela em volta do texto que cresce em três escalas (1,5×, 4× e 12× o
   maior lado). Se o preenchimento encosta na borda da **janela**, a janela é aumentada.
3. **Aceitação como balão.** A região é aceita como balão quando:
   - não vaza para três ou mais bordas da página;
   - tem no máximo 50% da página e 60× a área do texto;
   - contém o texto (no máximo 2% do texto fora).

   Os buracos (as letras) são preenchidos, e o interior vira a área do balão.
4. **Balão cortado pela borda da página.** Só é aceito com anel limpo e forma não
   ambígua; ganha o alerta `touches_page_edge` e perde confiança. Sem essa regra, vãos
   entre hachuras eram tomados por balões.
5. **Forma** (`classify_shape`):

   | Forma | Critério |
   |---|---|
   | `rectangular` | retangularidade > 0,93 |
   | `round` | ajuste de elipse > 0,93 e solidez > 0,95 |
   | `burst` | solidez < 0,8 |
   | `irregular` | demais casos |

   `burst` e `irregular` sempre recebem o alerta `ambiguous_shape`.

6. **Unidades no mesmo balão** (mesmo interior) são unidas num só balão
   (`connected_units`). A área de composição é dividida entre elas por distância
   (transformada de distância), para que um texto não invada o outro.
7. **Sem balão** (`no_bubble`). Quando nada fecha, a área do texto dilatada vira a área
   de trabalho, com os alertas `no_bubble_found` e `textured_background`. O texto novo
   é desenhado com contorno e a unidade vai para revisão.

Cada balão registrado no `render.json` traz:

- `id`, estável: `b` + SHA-256 dos ids de região;
- forma, `kind`, polígono, caixa e área útil;
- fundo, `background_share`, `colored` e confiança;
- alertas: `busy_ring`, `ambiguous_shape`, `colored_background`, `connected_units`,
  `touches_page_edge`.

## Contrato (`mcp_translate_img/bubbles.py`, versão 0.1)

- **`BubbleDetector` (Protocol):** `detect(image, regions) -> BubbleDetection` e
  `describe()`.
- **`Bubble`:** `id`, `bbox`, `polygon`, `shape`, `confidence`, `region_ids`,
  `background`.
- **`BubbleDetection`:** `bubbles`, `method`, `heuristic`, `unassigned_region_ids`,
  `warnings`.
- **`assign_regions`:** associa cada região ao menor balão que contém o seu centro.
- **Implementações:**
  - `NoBubbleDetector` (nula, explícita);
  - `render.bubbles.FloodBubbleDetector` (Fase 4; testada contra o contrato).

## Limites conhecidos

Ver também `docs/LIMITATIONS.md`, L2. Casos que caem em `no_bubble`:

- balões abertos ou sem contorno, comuns em webtoon colorido;
- balões translúcidos ou com degradê forte;
- nuvens de pensamento com bolhas soltas;
- texto tocando o contorno.

Nesses casos, a revisão visual permite informar o polígono do balão
(`visual set --bubble`).

## Estratégias avaliadas e não adotadas

| Estratégia | Motivo |
|---|---|
| Detector treinado (YOLO/RT-DETR em ONNX) | nenhum modelo com licença de pesos **e** de dados verificável foi encontrado; decisão do proprietário exigida |
| Segmentação tipo SAM, guiada pelas caixas do OCR | pesada em CPU, com modelos grandes; pode ser avaliada como extra opcional numa fase futura |
