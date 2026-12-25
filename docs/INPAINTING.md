# Limpeza e inpainting (Fase 4)

A limpeza apaga **só** a máscara de remoção (ver [TEXT_MASKING.md](TEXT_MASKING.md)).
Princípio: se não há método seguro para o fundo, **o original é preservado** e a
unidade é sinalizada. Arte não é sacrificada para produzir uma página aparentemente
traduzida.

## Métodos (`--clean-method`, padrão `auto`)

| Método | Quando o `auto` escolhe | Como funciona |
|---|---|---|
| `uniform` | contexto liso: desvio ≤ 2 e textura ≤ 1% | cor mediana do contexto |
| `gradient` | plano ajustado ao contexto com erro RMS ≤ 6 e textura ≤ 2% | plano de cor (x, y) por mínimos quadrados |
| `smooth` (004-B) | desvio ≤ 8 e textura ≤ 2%, em máscara de qualquer tamanho | convolução normalizada: média gaussiana do fundo conhecido, com raio igual à maior distância até ele. Passa pelo portão de qualidade (cor média deslocada) |
| `telea` / `ns` | desvio ≤ 24, textura ≤ 2% e área ≤ 60 mil px | `cv2.inpaint` (Telea / Navier-Stokes), raio 3 |
| `ai` | só se um provedor de IA foi configurado e o desvio é ≤ 80 | modelo local (abaixo), com portão de qualidade |
| `preserve` | nenhum dos anteriores | nada é apagado; a unidade fica `preserved` |

- **Contexto:** anel em volta da tinta, dentro da área autorizada, sem a própria tinta.
  Dentro de um balão liso, a tinta de **outras** unidades também é excluída do
  contexto.
- **Textura:** fração do contexto com resíduo acima de 30 em relação ao plano
  ajustado. Com isso, um degradê suave não conta como textura, mas retícula e hachura
  contam.
- **Alfa:** o canal alfa nunca é tocado. Toda escrita acontece só dentro da máscara,
  que fica sempre dentro da autorizada.

## Inpainting por IA (opcional, local, desligado por padrão)

```powershell
pip install -e ".[inpaint]"                       # onnxruntime (CPU)
translate-img inpaint-models list                 # catálogo, licenças, SHA-256
translate-img inpaint-models prepare migan        # download explícito e conferido
translate-img inpaint-models prepare migan --from-file D:\modelos\migan_pipeline_v2.onnx
translate-img render ... --inpainting migan       # ou project render --inpainting migan
```

Regras:

- **Sem download automático.** Só o `prepare` baixa, e sempre da revisão fixada, com
  tamanho e SHA-256 conferidos.
- **Sem serviço externo** como alternativa. Se o modelo não estiver preparado, a
  opção falha com uma mensagem clara.
- O SHA-256 do arquivo é conferido de novo a cada carregamento.
- O `render.json` registra modelo, revisão, SHA-256 e licença
  (`settings.inpainting`). O provedor de teste usado no CI declara `is_mock` e
  **nunca** é apresentado como IA.

### Catálogo

| Modelo | Licença | Origem | Tamanho / SHA-256 |
|---|---|---|---|
| `migan` (MI-GAN, Picsart AI Research, ICCV 2023) | código MIT; pesos MIT (`LICENSE-WEIGHTS` do repositório oficial, commit `2b793c5e`) | `huggingface.co/andraniksargsyan/migan` @ `406830d0fa60666da0071c342ad2fbc8f30c5c64`, arquivo `migan_pipeline_v2.onnx` | 28.079.181 B, `6f1f3530a1a2324b19752018ce756088b07973cda8d7d890034ace5c8a48c40b` |

O MI-GAN foi treinado no Places2 (cenas naturais), **não** em quadrinhos.

Modelos avaliados e **não** incluídos:

- LaMa: os pesos originais não declaram licença. As versões ONNX com cartão Apache-2.0
  (Carve/LaMa-ONNX, opencv/inpainting_lama) são derivadas desses pesos e têm entrada
  fixa de 512×512. Ficam fora da distribuição por precaução de licença. **004-D:** a
  versão do OpenCV Zoo foi autorizada pelo proprietário só em caráter experimental
  (opcional, desligada por padrão, fora da distribuição comercial); ver
  [ADVANCED_INPAINTING.md](ADVANCED_INPAINTING.md).
- Modelos específicos de mangá: os checkpoints são *pickle*, com dados de treino de
  origem desconhecida ou código GPL.

Nenhum modelo sem licença declarada é usado. Decisão do proprietário: esses modelos
ficam só em caráter experimental, com autorização individual, e nenhum foi autorizado.

### Portão de qualidade (obrigatório)

Depois que o modelo responde, o preenchimento é comparado com o contexto em volta e
**rejeitado** em três casos:

1. **Cor média deslocada:** distância RGB acima de 14.
2. **Textura apagada:** o contexto é texturizado (desvio acima de 8), mas o
   preenchimento tem menos da metade dessa textura. Isso indica uma mancha lisa sobre
   retícula ou hachura, que deixa o "fantasma" das letras.
3. **Cor inventada:** o contexto está em tons de cinza, mas o preenchimento tem croma
   visível.

Rejeitado → nada muda e a unidade fica `preserved`, com o motivo
"resultado da IA rejeitado: …". Aceito → a unidade é composta, mas **sempre** recebe o
motivo `ai_inpainting` e vai para revisão humana.

A IA recebe um buraco 4 px maior que a tinta, sempre recortado pela área autorizada.
Sem essa folga, a franja clara do antialiasing ficava como pixel "conhecido" e o modelo
a espalhava. Isso foi observado na Fase 4: o preenchimento saía com a cor do texto.

### Resultados medidos (CPU; Intel 24 threads, Windows 11; ONNX Runtime 1.32)

| Caso (sintético, texto branco de 40 px) | Resultado |
|---|---|
| retícula regular | **rejeitado** pelo portão: a cor média deslocou 25 (antes da folga, havia cor amarela inventada e fantasma das letras) → original preservado |
| degradê | aceito; mancha muito leve, visível com zoom; revisão |
| hachura diagonal | aceito pelo portão, mas as linhas saem borradas ou curvadas perto do texto; revisão |

- **Tempo:** página de 800×600, 2,3 s; página de 1600×1200, 3,4 s. Carregar o modelo
  leva 0,5 s.
- **Memória:** pico de cerca de 1,19 GB no processo de teste.

**Conclusão:** o MI-GAN ajuda pouco em arte de mangá com textura regular. Por isso, a
IA fica desligada por padrão e é usada só como último recurso, sempre com revisão. A
limpeza convencional e a preservação continuam sendo o caminho principal.
