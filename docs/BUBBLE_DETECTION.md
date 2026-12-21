# Detecção de balões — avaliação e contratos (Fase 3)

**Estado: não existe detecção de balões.** Os grupos de texto vêm de uma heurística de proximidade de linhas (`heuristic_proximity_v1`, Fase 2). Ela **não** é detecção de balões e não é apresentada como tal. A revisão manual (`review merge/split/order`) corrige os grupos.

## Contrato definido para a Fase 4 (`mcp_translate_img/bubbles.py`)

- **`BubbleDetector` (Protocol):** `detect(image, regions) -> BubbleDetection` e `describe()`. Recebe a imagem e as regiões do OCR, em pixels.
- **`Bubble`:** `id`, `bbox`, `polygon` (contorno interno = área segura para o texto), `shape`, `confidence`, `region_ids` e `background` (cor uniforme estimada, para a limpeza).
- **`BubbleShape`:**
  - `round` (fala);
  - `rectangular` (narração);
  - `irregular`;
  - `thought` (nuvem);
  - `burst` (grito);
  - `outside` (texto fora de balão: SFX, cenário, narração solta);
  - `unknown`.
- **`BubbleDetection`:** `bubbles`, `method`, `heuristic` (`True` exige revisão), `unassigned_region_ids` e `warnings`. Versão do contrato: `0.1`.
- **`assign_regions(bubbles, regions)`:** associa cada região ao **menor** balão que contém o seu centro (polígono, se houver; senão a caixa). Geometria pura, testada.
- **`NoBubbleDetector`:** implementação nula explícita. Devolve zero balões e o aviso "não implementada (Fase 4)".

## Estratégias avaliadas (análise; nenhuma implementada)

| Estratégia | Pontos fortes | Pontos fracos | Custo |
|---|---|---|---|
| Contornos clássicos (OpenCV): limiarização do fundo claro + `findContours` + preenchimento a partir das caixas do OCR | sem modelo, rápido em CPU, bom em balões brancos fechados | falha em balões abertos, translúcidos, sobre arte clara, nuvens de pensamento e gritos serrilhados; texto fora de balão vira falso balão | baixo |
| Semeadura por OCR + *flood fill* a partir do centro de cada grupo, parando no contorno escuro | usa a evidência que já temos e dá o polígono interno | balões sem contorno (webtoon) vazam para a arte; exige limiares por obra | baixo |
| Detector treinado (YOLO/RT-DETR em ONNX, CPU) com classes balão / texto livre | melhor generalização; classifica forma e tipo | precisa de modelo com **licença verificada** e de dados de avaliação; risco de licença dos *datasets* | médio; decisão do proprietário (licença) |
| Segmentação (ex.: modelos tipo SAM) com *prompts* pelas caixas do OCR | contornos precisos, inclusive irregulares | pesado em CPU, modelos grandes | alto |

**Recomendação para a Fase 4** (a decidir com a direção técnica):
1. Começar pela semeadura por OCR + contorno clássico, marcada `heuristic: True`. As unidades ficam em revisão quando o balão não fecha.
2. Avaliar um detector treinado só depois de verificar a licença do modelo e dos dados.

Em todos os casos, `assign_regions` faz a ligação com as unidades de tradução, e `outside` cobre narração solta e SFX.
