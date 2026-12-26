# Licenças de terceiros

O código deste projeto usa a licença MIT (`LICENSE`, titular: Andvarion Forge). **A licença MIT não cobre as dependências nem os modelos de IA.** Cada um mantém sua própria licença, listada abaixo.

Os dados vêm dos metadados dos pacotes instalados (`importlib.metadata`, campos `License-Expression`, `License` e classificadores). Foram verificados em 20/12/2026 no ambiente de desenvolvimento (Windows 11, Python 3.12.10). Reconfira ao atualizar versões.

## Dependências obrigatórias

| Pacote | Versão verificada | Licença | Uso |
|---|---|---|---|
| Pillow | 13.0.0 | MIT-CMU | leitura, validação e decodificação de imagens; diagnóstico |
| PyYAML | 6.0.5 | MIT | perfis de estilo |

## Extra `[ocr]`: `pip install -e ".[ocr]"`

| Pacote | Versão verificada | Licença | Uso |
|---|---|---|---|
| rapidocr | 3.10.1 | Apache-2.0 | pipeline de OCR (detecção, orientação, reconhecimento) |
| onnxruntime | 1.32.0 | MIT | execução dos modelos ONNX em CPU |
| py3langid | 0.4.0 | BSD-3-Clause | identificação de idioma para textos em alfabeto latino (modelo embutido no pacote) |

Dependências transitivas instaladas pelo extra:

| Pacote | Versão | Licença |
|---|---|---|
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| opencv-python-headless | 5.1.0.95 | Apache-2.0 (o wheel também inclui bibliotecas de terceiros com licenças próprias; ver os arquivos de licença do pacote) |
| pyclipper | 1.4.0 | MIT |
| shapely | 2.2.0 | BSD-3-Clause |
| omegaconf | 2.4.0 | BSD |
| requests | 2.34.2 | Apache-2.0 (o rapidocr usa para download; **este projeto nunca deixa o rapidocr baixar nada**) |
| tqdm | 4.70.2 | MPL-2.0 AND MIT |
| colorlog | 6.12.0 | MIT |
| six | 1.17.0 | MIT |
| protobuf | 7.37.1 | BSD-3-Clause |
| flatbuffers | 26.12.11 | Apache-2.0 |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |

## Extra `[translate]`: `pip install -e ".[translate]"` (Fase 3)

| Pacote | Versão verificada (21/12/2026) | Licença | Uso |
|---|---|---|---|
| ctranslate2 | 4.9.4 | MIT | execução dos modelos de tradução em CPU (int8) |
| sentencepiece | 0.2.3 | Apache-2.0 | tokenização dos modelos |

Dependências transitivas: numpy (já listado) e PyYAML (já obrigatório).

## Extras `[render]` e `[inpaint]` (Fase 4)

| Pacote | Versão verificada (21/12/2026) | Licença | Uso |
|---|---|---|---|
| opencv-python-headless | 5.1.0.95 | Apache-2.0 (o wheel inclui bibliotecas de terceiros com licenças próprias; ver os arquivos de licença do pacote) | balões, máscaras, limpeza (Telea/NS) |
| numpy | 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | rasters e máscaras |
| fonttools | 4.69.1 | MIT | cobertura de glifos (`cmap`) |
| onnxruntime (só `[inpaint]`) | 1.32.0 | MIT | MI-GAN em CPU |

## Fontes embutidas no pacote (Fase 4)

As fontes ficam em `assets/fonts/` (no wheel, `mcp_translate_img/_data/fonts/`), cada uma com o texto da licença ao lado (`OFL.txt`). A origem é `https://github.com/google/fonts`, commit `ba5b6e57f9ba58c967fbe54dafb5eaa12fcc77c9`. A licença **SIL Open Font License 1.1** permite uso, embutir e redistribuir junto com software. Não permite vender a fonte sozinha, e versões modificadas não podem usar o "Reserved Font Name". As fontes não são modificadas.

| Fonte | Arquivo | SHA-256 | Copyright |
|---|---|---|---|
| Comic Neue Regular | `comic-neue/ComicNeue-Regular.ttf` | `a0ee5a37c8b27c4db0700137d928598b1e23b0089e1546a8961909176b779360` | 2014 The Comic Neue Project Authors |
| Comic Neue Bold | `comic-neue/ComicNeue-Bold.ttf` | `3e7e5fccfd7e0788f317b43312151c1bd5cf058c9697a8d83eac3939050bd61e` | 2014 The Comic Neue Project Authors |
| Bangers | `bangers/Bangers-Regular.ttf` | `4160a7311de9342674cce9160cde9fcbb30f48190397d86ff1b70b455af65824` | 2010 The Bangers Project Authors |
| Noto Sans (variável) | `noto-sans/NotoSans[wdth,wght].ttf` | `bfb7bb691513f12e734dc346c03a03f784912432d7e3fa8e56efcf906fe86b3d` | 2022 The Noto Project Authors |

Fontes CJK (Noto Sans JP/KR/SC, Meiryo, Malgun e outras) são usadas **do sistema**, quando existem, e nunca são copiadas nem distribuídas. As Noto CJK trazem o *Reserved Font Name* "Source", da Adobe.

## Modelo de inpainting por IA (Fase 4, opcional)

| Modelo | Arquivo | Tamanho / SHA-256 | Origem | Licença |
|---|---|---|---|---|
| MI-GAN (Sargsyan et al., "MI-GAN: A Simple Baseline for Image Inpainting on Mobile Devices", ICCV 2023, Picsart AI Research) | `migan_pipeline_v2.onnx` | 28.079.181 B, `6f1f3530a1a2324b19752018ce756088b07973cda8d7d890034ace5c8a48c40b` | `https://huggingface.co/andraniksargsyan/migan`, revisão `406830d0fa60666da0071c342ad2fbc8f30c5c64` | código **MIT**; pesos **MIT** (arquivo `LICENSE-WEIGHTS` do repositório oficial `Picsart-AI-Research/MI-GAN`, commit `2b793c5e`) |

O modelo foi treinado no Places2 (cenas naturais). Só é obtido com `translate-img inpaint-models prepare migan`, com SHA-256 conferido. Não fica no repositório.

Modelos avaliados e **recusados**:
- LaMa: os pesos originais não declaram licença; as conversões ONNX com cartão Apache-2.0 derivam deles.
- Modelos de limpeza específicos de mangá: checkpoints *pickle*, dados de treino de origem desconhecida ou código GPL.

Nenhum desses é usado. Decisão do proprietário: modelos sem licença declarada ficam só em caráter experimental, com autorização individual, e nenhum foi autorizado.

> Atualização do 004-D: uma conversão ONNX do LaMa foi autorizada **só** em caráter experimental. Veja "Modelos do checkpoint 004-D" abaixo.

## Motor contextual local (004-B, experimental e opcional)

Nada aqui é dependência do pacote nem vai para o repositório. O usuário instala o
servidor e o modelo por conta própria e informa os caminhos (`--llm-server`,
`--llm-model`). Não há download automático. O catálogo de modelos avaliados
(`translation/llm.py`, `LLM_MODELS`) fixa tamanho e SHA-256. Um modelo fora do
catálogo só roda com `--accept-unverified-model`, que registra uma decisão do
proprietário e **não** é prova de autorização jurídica.

| Componente | Arquivo | Tamanho / SHA-256 | Origem (verificada em 21/12/2026) | Licença |
|---|---|---|---|---|
| llama.cpp `llama-server` b13581 | `llama-b13581-bin-win-cuda-13.5-x64.zip` / `…-win-cpu-x64.zip` | `aa26af619f0e…6324` / `9760b160c061…03a4` (digests da página de release no GitHub, conferidos localmente) | https://github.com/ggml-org/llama.cpp/releases/tag/b13581 | MIT |
| CUDA runtime redistribuível (só para GPU) | `cudart-llama-bin-win-cuda-13.5-x64.zip` | `c2bf4cc202bf…9cba` | mesma release | NVIDIA CUDA EULA (componentes redistribuíveis) |
| Qwen3.5-4B (Q4_K_M) | `Qwen3.5-4B-Q4_K_M.gguf` | 3.032.091.584 B, `217002fa8008ef4fc6d548353a3aebef055a96e6ff8e0e2c0953ef8254a89c14` | `ggml-org/Qwen3.5-4B-GGUF` @ `8d43d974efc4`; base `Qwen/Qwen3.5-4B` @ `851bf6e806ef` | **Apache-2.0** (cartão do GGUF e arquivo `LICENSE` do repositório base) |
| Gemma 4 12B it, QAT Q4_0 | `gemma-4-12b-it-qat-q4_0.gguf` | 6.975.879.296 B, `93567e57a8fe10b23569b9d9ec38cd005deedf71e29477c421a4b83f418a538b` | `google/gemma-4-12B-it-qat-q4_0-gguf` @ `29d097773436` (repositório oficial do Google, não restrito) | **Apache-2.0** (cartão: `license: apache-2.0`, `license_link` https://ai.google.dev/gemma/docs/gemma_4_license) |
| Gemma 4 26B-A4B it (MoE), Q4_0 | `gemma-4-26B-A4B-it-Q4_0.gguf` | 14.618.145.824 B, `d208665ab1cd3a69f7a9a4bc59430e8448c8093d9b06334f566ac59d6d504a03` | `ggml-org/gemma-4-26B-A4B-it-GGUF` @ `1ca99aae748b`; base `google/gemma-4-26B-A4B-it` @ `4d7ae4984b7d` | **Apache-2.0** (cartão do GGUF e do modelo base) |

O executável `llama-server.exe` extraído dos dois pacotes é o mesmo arquivo
(SHA-256 `a6be94f5286fddb4f9de13ab16b3d48b912c576f61178fc809a7a8ceda71051e`). Ele
está fixado em `LLAMA_SERVER_BINARIES`. Outro binário só roda com
`--accept-unverified-server` (004-C §17). As DLLs `ggml-*` ao lado dele não são
conferidas uma a uma (limitação L59).

### Reconfirmação nos termos oficiais (004-C §18, 21/12/2026)

Os termos foram lidos nas páginas oficiais, não só no cartão do repositório.

| Item | Qwen3.5-4B | Gemma 4 12B it (QAT) | Gemma 4 26B-A4B it |
|---|---|---|---|
| Modelo e pesos originais | `Qwen/Qwen3.5-4B` (Alibaba Cloud) | Google DeepMind (família Gemma 4) | `google/gemma-4-26B-A4B-it` |
| Versão quantizada e distribuidor | GGUF Q4_K_M de `ggml-org` (conversão da comunidade llama.cpp) | GGUF Q4_0 com QAT publicado pelo **próprio Google** | GGUF Q4_0 de `ggml-org` |
| Licença | Apache 2.0. O arquivo `LICENSE` do modelo base é o texto padrão ("Copyright 2026 Alibaba Cloud") | Apache 2.0. A página oficial da licença do Gemma 4 (`ai.google.dev/gemma/docs/gemma_4_license`) redireciona para o texto Apache 2.0 em gemma.ai. Os *Gemma Terms of Use* (01/04/2026) remetem o Gemma 4 a essa licença | igual ao Gemma 4 12B |
| Termos adicionais | nenhum no cartão do modelo | a *Prohibited Use Policy* do Gemma entra pelos *Gemma Terms of Use*, cujo apêndice **não** lista o Gemma 4. Não encontramos cláusula que a aplique ao Gemma 4. Mesmo assim, respeitá-la é a conduta recomendada | igual |
| Redistribuição | permitida; entregar cópia da licença, manter avisos de copyright e marcar arquivos modificados (Apache §4) | igual (Apache §4) | igual |
| Uso comercial | sem restrição na licença | sem restrição na licença | sem restrição na licença |
| Atribuição | avisos de copyright e `NOTICE`, se houver; citação pedida no cartão é opcional | avisos de copyright; `NOTICE`, se houver | igual |
| Revisão e SHA-256 | veja a tabela acima | veja a tabela acima | veja a tabela acima |

Este projeto **não redistribui** nenhum desses pesos: o usuário os obtém, e o
catálogo só confere o arquivo. Esta leitura é técnica e **não** é parecer jurídico.

Modelos vistos e **não usados**: Qwen2.5-3B (licença "other", Qwen Research), a família
Gemma 3 (licença própria "gemma", com termos de uso adicionais), Ministral-3-8B e
Qwen3-8B (não avaliados por falta de tempo, não por licença) e Qwen3.6-35B-A3B (19 GB,
acima do orçamento de memória). A avaliação está em `docs/CONTEXTUAL_TRANSLATION.md`.

## Modelos do checkpoint 004-D (opcionais)

Nenhum destes arquivos vai para o repositório, e o programa não baixa nenhum deles:
o usuário obtém o arquivo e informa o caminho. Tamanho e SHA-256 estão fixados no
código. Os hashes abaixo foram reconferidos em 25/12/2026 contra cópias locais dos
arquivos.

### Projetores multimodais (mmproj)

Catálogo `MMPROJ_MODELS` em `translation/llm.py`. O projetor deixa o mesmo
`llama-server` ler recortes de imagem (`translate-img project verify-ocr
--vlm-model … --vlm-mmproj …`). Arquivo fora do catálogo só roda com
`--accept-unverified-model`.

| Componente | Arquivo | Tamanho / SHA-256 | Origem | Licença declarada |
|---|---|---|---|---|
| Projetor do Qwen3.5-4B (Q8_0) | `mmproj-Qwen3.5-4B-Q8_0.gguf` | 366.894.560 B, `5a5ba634d46f9888599963bfc52194eadf099e1efdbee46d71957d911cf62654` | `huggingface.co/ggml-org/Qwen3.5-4B-GGUF` @ `8d43d974efc4` | Apache-2.0 (cartão do repositório; base `Qwen/Qwen3.5-4B`) |
| Projetor do Gemma 4 12B it (QAT Q4_0) | `mmproj-gemma-4-12b-it-qat-q4_0.gguf` | 175.115.616 B, `cb018338a7538a9814d994bfe54644c71eb7ed54e31eae2f721e45fd3c260da7` | `huggingface.co/google/gemma-4-12B-it-qat-q4_0-gguf` @ `29d097773436` | Apache-2.0 (cartão do repositório oficial do Google) |

**Situação:** autorizados pelo proprietário para avaliação e integração, **sujeitos**
a validação técnica e à confirmação da licença. Os termos do modelo-base (seção
"Reconfirmação nos termos oficiais", acima) valem também para o projetor.

### Experimentais (licença dos pesos não comprovada)

| Componente | Arquivo | Tamanho / SHA-256 | Origem | Código | Pesos |
|---|---|---|---|---|---|
| LaMa, conversão ONNX (`lama-experimental`, `render/inpaint_models.py → EXPERIMENTAL`) | `inpainting_lama_2025jan.onnx` | 92.591.623 B, `7df918ac3921d3daf0aae1d219776cf0dc4e4935f035af81841b40adcf74fdf2` | OpenCV Zoo (`models/inpainting_lama`), conversão ONNX do LaMa | Apache-2.0 (LaMa, `advimman/lama`) | **não comprovada integralmente**: os pesos originais não declaram licença; o cartão Apache-2.0 da conversão não basta |
| PARSeq do docTR via OnnxTR (`onnxtr-parseq`, `ocr/engines.py → PARSEQ_MODEL`) | `parseq-06b6a44c.onnx` | 96.486.255 B, `06b6a44c2d38a52ce49d5f779d8a30ab2d76ff69acf8d148cd151d5aa9fb9c9e` | https://github.com/felixdittrich92/OnnxTR/releases/tag/v0.9.0 | Apache-2.0 (OnnxTR, docTR) | **não declarada** |

**Situação:** só experimentais, com autorização individual do proprietário para
avaliação local. São opcionais, ficam desligados por padrão e estão **fora de
qualquer distribuição comercial** até a licença dos pesos ser regularizada.

- LaMa: só com `--inpainting lama-experimental --inpainting-model ARQ
  --accept-experimental-weights`. Toda unidade limpa por ele recebe o motivo
  `experimental_model`. Treinado no Places2 (cenas naturais). Detalhes em
  [ADVANCED_INPAINTING.md](ADVANCED_INPAINTING.md).
- PARSeq: só com `translate-img project verify-ocr --parseq ARQ`. Um arquivo com
  SHA-256 diferente do fixado é recusado. As leituras ficam em
  `ocr-verification.json` (motor `onnxtr-parseq`, família `doctr`). Diferente do
  LaMa, o PARSeq não exige uma opção de consentimento à parte: informar o arquivo
  já é a escolha explícita.

Esta leitura é técnica e **não** é parecer jurídico.

## Extras `[gui]` e `[exe]` (Fase 6)

| Pacote | Versão verificada | Licença | Uso |
|---|---|---|---|
| pywebview | 6.2.1 | BSD-3-Clause | janela (WebView2 do Windows) |
| pythonnet | 3.2.1 | MIT | ponte do pywebview com o .NET no Windows |
| proxy_tools | 0.1.0 | MIT | dependência do pywebview |
| bottle | 0.13.5 | MIT | dependência do pywebview (o painel não usa servidor HTTP) |
| PyInstaller | 6.22.3 | GPL-2.0-or-later **com exceção** que permite distribuir programas gerados, inclusive comerciais | só para gerar o `.exe`; não vai dentro do programa |

O WebView2 é componente do Windows (Microsoft). O `.exe` gerado contém as
bibliotecas dos extras `[ocr,translate,render]` já listadas acima e os arquivos
`LICENSE` e `THIRD_PARTY_LICENSES.md`. Nenhum modelo de tradução, de linguagem
ou experimental entra no pacote; os modelos de OCR embutidos são os do próprio
pacote rapidocr (Apache-2.0), como na instalação por pip.

## Extra `[dev]`: só para desenvolvimento

pytest (MIT), ruff (MIT), mypy (MIT), build 1.6.1 (MIT), psutil 7.2.2 (BSD-3-Clause, usado para medir memória no benchmark) e types-PyYAML (Apache-2.0).

## Modelos de IA

Os modelos **não ficam no GitHub**. São preparados com `translate-img models prepare` na pasta do usuário. Cada arquivo é conferido por tamanho e SHA-256, e o `manifest.json` registra origem, versão, licença, tamanho e checksum.

| Arquivo | Função | Tamanho (bytes) | SHA-256 | Origem | Licença |
|---|---|---|---|---|---|
| `PP-OCRv6_det_small.onnx` | detecção de texto (multilíngue) | 9.929.594 | `090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f` | copiado do wheel `rapidocr` 3.10.1 (offline) | Apache-2.0 (PaddleOCR / RapidOCR) |
| `ch_ppocr_mobile_v2.0_cls_mobile.onnx` | orientação 0°/180° | 585.532 | `e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c` | copiado do wheel `rapidocr` 3.10.1 (offline) | Apache-2.0 |
| `PP-OCRv6_rec_small.onnx` | reconhecimento: latim, chinês, japonês (sem Hangul) | 21.234.383 | `6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884` | copiado do wheel `rapidocr` 3.10.1 (offline) | Apache-2.0 |
| `korean_PP-OCRv5_rec_mobile.onnx` | reconhecimento coreano (perfil `korean`) | 13.488.748 | `cd6e2ea50f6943ca7271eb8c56a877a5a90720b7047fe9c41a2e541a25773c9b` | download explícito: `https://www.modelscope.cn/models/RapidAI/RapidOCR/resolve/v3.10.0/onnx/PP-OCRv5/rec/korean_PP-OCRv5_rec_mobile.onnx` | Apache-2.0 |

Os modelos são conversões ONNX, feitas pelo projeto RapidOCR (RapidAI), dos modelos PaddleOCR (PaddlePaddle), ambos publicados sob Apache-2.0. Quem redistribuir os modelos precisa manter os avisos da Apache-2.0. Este repositório não redistribui nenhum modelo.

## Modelos de tradução (Fase 3)

Os modelos de tradução **não ficam no GitHub**. São preparados com `translate-img mt-models prepare` na pasta do usuário (`models/translation`), com URL, tamanho e SHA-256 fixados no catálogo (`translation/packages.py`).

Verificação **por modelo**, feita em 21/12/2026 (auditoria 003-C), lendo só `README.md`, `LICENSE` e `metadata.json` (sem baixar pesos). Nenhuma licença foi presumida por pertencer à mesma organização.

| Pacote | Par | Origem | Licença adotada | Fontes consultadas | Situação |
|---|---|---|---|---|---|
| `en_pb`, `pb_en`, `zh_en`, `en_zh` (Argos 1.9) | en↔pt-BR, zh↔en | modelo OPUS-MT reempacotado pelo Argos | **CC-BY-4.0** | `README.md` de cada pacote (`https://argos-net.com/v1/translate-<par>-1_9.argosmodel`): *"The original OPUS model from which this packaged model is derived is licensed CC-BY 4.0"*; https://github.com/Helsinki-NLP/OPUS-MT-train (README: modelos sob CC-BY 4.0) | verificada; o pacote não identifica a versão exata do modelo OPUS de origem e o reempacotamento Argos não declara licença própria |
| `es_en` (Argos 1.9) | es → en | OPUS-MT (mesmo texto no README) | CC-BY-4.0 | `README.md` do pacote | **não suportado** (tokenizador BPE); o README traz título "version 1.0" e 285 MB, inconsistente com os demais |
| `opus_ko_en` | ko → en | Helsinki-NLP/opus-mt-ko-en, revisão `e42d1f41b661`; Tatoeba-Challenge `kor-eng` opus-2020-06-17 | **CC-BY-4.0** (a mais restritiva) | cartão: https://huggingface.co/Helsinki-NLP/opus-mt-ko-en/raw/e42d1f41b66194e6d10512f8a27bebc1f4f5097e/README.md (**apache-2.0**); `LICENSE` dentro de https://object.pouta.csc.fi/Tatoeba-MT-models/kor-eng/opus-2020-06-17.zip (**CC-BY 4.0**) | verificada, **com divergência** entre fontes; conversão local |
| `opus_ja_en` | ja → en | Helsinki-NLP/opus-mt-ja-en, revisão `0770961a39ba`; OPUS-MT-train `ja-en` opus-2019-12-18 | **CC-BY-4.0** (a mais restritiva) | cartão: https://huggingface.co/Helsinki-NLP/opus-mt-ja-en/raw/0770961a39ba6bd66305b149c3f4110bcafca2e6/README.md (**apache-2.0**); `LICENSE` dentro de https://object.pouta.csc.fi/OPUS-MT-models/ja-en/opus-2019-12-18.zip (**CC-BY 4.0**) | verificada, **com divergência**; conversão local |
| `en_es` 1.0, `ja_en` 1.1, `en_ja` 1.1, `ko_en` 1.1, `en_ko` 1.1 (Argos) | vários | treinados pelo Argos Translate (dados compilados pelo OPUS, Stanza) | **não declarada** | `README.md` de cada pacote e o índice https://raw.githubusercontent.com/argosopentech/argospm-index/main/index.json (sem campo de licença) | **bloqueados por padrão** (instalação e uso); fora da distribuição oficial; **decisão do proprietário pendente** |

Observações:

- A licença MIT/CC0 do Argos Translate e do índice `argospm` cobre o código e os metadados, **não** os modelos.
- O repositório Tatoeba-Challenge tem LICENSE CC BY-NC-SA 4.0, que cobre os **dados** de treino, não os modelos. A licença dos modelos vem do README do OPUS-MT-train e do `LICENSE` de cada zip.
- `--accept-unverified-license` **não** é prova de autorização jurídica: só registra a decisão do proprietário para aquela execução.

**Atribuição exigida pela CC-BY-4.0** (todos os modelos OPUS-MT acima): *OPUS-MT — Jörg Tiedemann and Santhosh Thottingal, "OPUS-MT — Building open translation services for the World", EAMT 2020; Language Technology Research Group, University of Helsinki.* Para `opus_ko_en` (Tatoeba-Challenge), cite também *Jörg Tiedemann, "The Tatoeba Translation Challenge — Realistic Data Sets for Low Resource and Multilingual MT", WMT 2020*. Nos pacotes Argos, acrescente *empacotado por Argos Translate (argosopentech)*. Quem redistribuir traduções ou modelos deve manter essa atribuição. Este repositório não redistribui modelos. O `mt-models list --json` traz licença, fontes e notas de cada pacote.

### Modelos de espanhol (Fase 4, integrados)

Licença **verificada nas duas fontes**: o cartão do Hugging Face e o `LICENSE` dentro do zip original dos pesos (Tatoeba-MT-models) dizem **CC-BY 4.0**. Os modelos exigem conversão local (`scripts/convert_opus_mt.py <modelo> SAIDA/`, ambiente separado com torch), que confere a revisão fixada e o SHA-256 dos pesos.

| Pacote(s) | Par | Modelo (Hugging Face) e revisão | Pesos (SHA-256) | Zip original (LICENSE CC-BY 4.0) |
|---|---|---|---|---|
| `opus_tc_en_es` | en → es | `Helsinki-NLP/opus-mt-tc-big-en-es` @ `8f4d4924189681076e9c642b2fd85278d793fd4d` | `model.safetensors`, 465.549.630 B, `1cc0d454aed713ccd07b4cb7801f08f72c1f885c79c6fd76d2b0d99ea0d3cd2b` | `https://object.pouta.csc.fi/Tatoeba-MT-models/eng-spa/opusTCv20210807+bt_transformer-big_2022-03-13.zip` |
| `opus_tc_es_en` | es → en | `Helsinki-NLP/opus-mt-tc-big-cat_oci_spa-en` @ `bf61da0ad53492bb780ec0b2c52981b9c95332e9` | `pytorch_model.bin` (pickle inspecionado, carregado com `weights_only=True`), 577.085.891 B, `cbd1e70a9eb5ec95aaf1407319e91acfbe0e1b0d5f7855b3e4f3cfd2422ba7e3` | `https://object.pouta.csc.fi/Tatoeba-MT-models/cat+oci+spa-eng/opusTCv20210807+bt_transformer-big_2022-03-13.zip` |
| `opus_itc_es_pt`, `opus_itc_pt_es`, `opus_itc_pb_es` | es → pt, pt/pt-BR → es | `Helsinki-NLP/opus-mt-tc-big-itc-itc` @ `a185ba7b3cac07bbd692dd517577b8c2dc7abb2c` (multilíngue; token `>>por<<`/`>>spa<<`) | `model.safetensors`, 425.074.422 B, `cba1cffd937f8e492097a15d07442edfe00b7cfadecd881c353dfe67d26debb5` | `https://object.pouta.csc.fi/Tatoeba-MT-models/itc-itc/opusTCv20210807_transformer-big_2022-08-10.zip` |

**Atribuição (CC-BY 4.0), conforme os cartões dos modelos:** *Jörg Tiedemann and Santhosh Thottingal, "OPUS-MT — Building open translation services for the World", EAMT 2020; Jörg Tiedemann, "The Tatoeba Translation Challenge — Realistic Data Sets for Low Resource and Multilingual MT", WMT 2020; Language Technology Research Group, University of Helsinki.*

`Helsinki-NLP/opus-mt-en-es` e `opus-mt-es-en` (apache-2.0 no cartão) **não** foram usados: o zip original com o LICENSE dos pesos não está mais disponível (HTTP 404), e a licença dos pesos não pôde ser confirmada.

O script de conversão usa `huggingface_hub`, `torch`, `transformers` e `safetensors` num ambiente separado. Eles **não** são dependências do projeto.

## Fontes usadas nos testes

As imagens sintéticas dos testes de OCR são geradas com fontes **do sistema**: Arial e Comic Sans no Windows; DejaVu e Noto CJK no Linux, instaladas via `apt` no CI. Os testes de renderização (Fase 4) usam as fontes embutidas (OFL, acima). Os testes de destino CJK usam fontes do sistema e são pulados quando elas não existem. O smoke test da instalação limpa usa a fonte embutida do Pillow para a imagem de entrada.
