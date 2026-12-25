# Reconstrução avançada de fundos (checkpoint 004-D)

Complementa [INPAINTING.md](INPAINTING.md), que descreve os métodos da Fase 4, o
MI-GAN e o portão de qualidade da IA. Aqui fica só o que o 004-D acrescentou
(ordem §18–§22): classificação do fundo, reconstrução determinística de tramas
periódicas e o LaMa **experimental**. O princípio não mudou: sem método seguro, o
original é preservado e a unidade é sinalizada (regras 17 e 18 do `CLAUDE.md`).

## Classificação do fundo (`render/clean.py`, `classify_background`)

Cada unidade limpa recebe, em `render.json → units[].clean.background`, um objeto
`{kind, confidence, reasons, strategy}`. A classe é calculada sobre o **contexto**
(anel em volta da tinta, dentro da área autorizada, sem a tinta de outras unidades):

| `kind` | Condição (na ordem) | `confidence` | `strategy` |
|---|---|---|---|
| `flat` | desvio ≤ 2 e textura ≤ 1% | 0,95 | `uniform` |
| `gradient` | resíduo do plano ≤ 6 e textura ≤ 2% | 0,85 | `gradient` |
| `smooth` | desvio ≤ 8 e textura ≤ 2% | 0,75 | `smooth` |
| `periodic` | a reconstrução de trama (abaixo) foi aceita | força da periodicidade (≤ 1) | `pattern` |
| `textured` | desvio ≤ 24 e textura ≤ 2% | 0,6 | `telea` |
| `complex` | nenhum dos anteriores | 0,5 | `ai_or_preserve` |

- `reasons` traz os números usados (desvio, textura, resíduo do plano e, quando
  houver, o período e o erro da autoverificação, ou o motivo da recusa da trama).
- As confianças são **fixas por classe**, exceto em `periodic`. Não são
  probabilidades calibradas.
- `strategy` é a sugestão da classe. O método aplicado é o de `clean.method`; os
  dois podem diferir (por exemplo, `textured` com máscara acima de 60 mil px não
  usa `telea`: vai para a IA, se configurada, ou é preservado).
- **Correção manual:** a classe em si não é editável. A pessoa corrige o
  **método** por unidade com `translate-img visual set PROJETO UNIDADE
  --clean-method <método>` e ajusta a máscara com `--removal-add` /
  `--removal-subtract` (veja [VISUAL_REVIEW.md](VISUAL_REVIEW.md)).
- Classe incerta (`complex`) nunca força limpeza: sem IA configurada, o original
  fica e a unidade vai para revisão.

## Tramas periódicas: retícula, hachura, trama de tela (`render/pattern.py`)

Método `pattern`, determinístico e sem geração de conteúdo: cada pixel da máscara
recebe o valor de um pixel **conhecido** do próprio fundo que ocupa a mesma posição
no padrão.

1. **Período:** autocorrelação normalizada (FFT) calculada só sobre pares de pixels
   conhecidos, numa janela com folga de 48 px em volta da máscara. Procuram-se até
   dois vetores de período não colineares com deslocamento de até 24 px. O pico
   precisa passar de 0,45 do valor na origem (`MIN_STRENGTH`). Isso cobre
   periodicidade, orientação e fase; a densidade vem junto, porque os pixels são
   copiados.
2. **Autoverificação:** um anel de pixels conhecidos (4 px em volta da máscara) é
   reconstruído como se fosse desconhecido. Se o período não cobre ≥ 95% do anel
   ou o erro RGB médio passa de 18 (`MAX_SELF_ERROR`), o método recusa.
3. **Cópia:** cada pixel da máscara recebe o equivalente conhecido mais próximo. Se
   algum ficar sem equivalente, o método recusa.
4. **Portão:** o preenchimento passa pelo mesmo portão estatístico da IA (cor média
   deslocada, cor inventada, textura apagada; veja INPAINTING.md).

No modo `auto`, a trama só é tentada quando o fundo tem textura acima de 2% e não
serve para `uniform`, `gradient` nem `smooth`. Com `--clean-method pattern`, é
sempre tentada; se recusar, a unidade é preservada com o motivo
`trama não reconstruída: …`. O registro guarda `lattice.vectors`,
`lattice.strength`, `self_error` e a versão (`PATTERN_VERSION = "1"`).

O que foi medido: nos testes, uma retícula sintética regular é reconstruída
**exatamente** (pixels iguais ao fundo conhecido) e ruído sem período é recusado.
Hachura entra pelo mesmo mecanismo (um vetor de período), mas **não** tem teste
próprio. Não há preservação explícita de espessura, continuidade nem interseção de
linhas além do que a cópia periódica produz. Em páginas reais, o fundo sob as
letras é desconhecido: nenhuma reconstrução é declarada perfeita, e as unidades
desenhadas continuam sujeitas à revisão visual.

## Métodos disponíveis (`--clean-method`)

`translate-img render ...` e `translate-img project render ...` aceitam
`auto` (padrão), `uniform`, `gradient`, `smooth`, `pattern`, `telea`, `ns`, `ai` e
`preserve`. A ordem do `auto` é: `uniform` → `gradient` → `smooth` → `pattern` →
`telea` (máscara ≤ 60 mil px) → `ai` (só com provedor configurado e desvio ≤ 80) →
`preserve`. Os limiares estão em INPAINTING.md.

## LaMa experimental (`render/inpaint_models.py`)

```powershell
translate-img project render PROJETO --inpainting lama-experimental `
    --inpainting-model CAMINHO\inpainting_lama_2025jan.onnx --accept-experimental-weights
```

- Origem: conversão ONNX do LaMa publicada no OpenCV Zoo
  (`models/inpainting_lama`). Licença dos **pesos** não comprovada integralmente
  (veja [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md)). Uso só para avaliação
  local, com autorização individual do proprietário; fora da distribuição comercial.
- **Nunca** é baixado pelo programa e não aparece em `inpaint-models list` nem em
  `prepare`. A pessoa informa o arquivo; sem `--inpainting-model` **e**
  `--accept-experimental-weights`, o carregamento falha com mensagem clara.
- SHA-256 e tamanho fixados no código (`EXPERIMENTAL`); arquivo diferente é recusado.
- Execução em CPU (ONNX Runtime). O recorte é redimensionado para 512×512 e o
  resultado volta ao tamanho original; a máscara é dilatada em 1 px para cobrir o
  reescalonamento.
- Mesmo caminho do MI-GAN: buraco 4 px maior que a tinta, sempre recortado pela
  área autorizada; só os pixels do buraco são copiados; portão de qualidade
  obrigatório. Unidade aceita recebe `ai_inpainting` **e** `experimental_model`
  (este último fica mesmo com aprovação visual).
- `render.json → settings.inpainting` registra `experimental: true`, arquivo,
  SHA-256 e a licença declarada. Não há semente: a inferência ONNX em CPU não usa
  aleatoriedade.
- Sem avaliação registrada em páginas reais neste documento. Treinado no Places2
  (cenas naturais), não em quadrinhos.

## Garantias de segurança (valem para todos os métodos)

1. A limpeza só escreve dentro da máscara de remoção, que fica dentro da área
   autorizada. O canal alfa nunca é alterado.
2. Ao final, `check_page` (`render/validate.py`) compara a página inteira com o
   original. **Qualquer** pixel alterado fora das máscaras autorizadas reprova a
   página: o estado vira `failed` e a saída volta a ser o original.
3. O PNG gravado é decodificado de novo e comparado pixel a pixel com o raster final.
4. Igualdade fora da máscara não prova qualidade dentro dela. Por isso, a IA e a
   trama passam pelo portão estatístico, e toda unidade limpa por IA vai para
   revisão humana.
5. IA desligada por padrão (`--inpainting none`), sem download automático e sem
   serviço externo como alternativa.
6. `RENDER_ENGINE_VERSION` passou para `phase4-d1`: renderizações anteriores ficam
   obsoletas e são refeitas na próxima execução.

## Pendências

- Hachura, fundo escuro, fundo colorido e texto sobre desenho sem medição própria.
- Sem verificação específica de linhas artísticas que atravessam a máscara nem de
  "novos objetos" gerados pela IA; o portão é estatístico.
- LaMa sem avaliação comparativa publicada; licença dos pesos pendente.
