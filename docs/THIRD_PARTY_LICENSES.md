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

| Pacote | Par | Origem | Licença | Situação |
|---|---|---|---|---|
| `en_pb` | en → pt-BR | Argos Translate (pacote do modelo OPUS-MT) | **CC-BY-4.0** | verificada; usado no CI |
| `pb_en` | pt-BR → en | Argos (OPUS-MT) | CC-BY-4.0 | verificada |
| `zh_en`, `en_zh` | zh ↔ en | Argos (OPUS-MT) | CC-BY-4.0 | verificada |
| `es_en` | es → en | Argos (OPUS-MT) | CC-BY-4.0 | verificada; tokenizador BPE **não suportado** |
| `opus_ko_en`, `opus_ja_en` | ko/ja → en | Helsinki-NLP OPUS-MT (Hugging Face, revisão fixada) convertido localmente para CTranslate2 | **Apache-2.0** | verificada; conversão por `scripts/convert_opus_mt.py` |
| `en_es`, `ja_en`, `en_ja`, `ko_en`, `en_ko` | vários | treinados pelo Argos Translate | **não declarada** | exige `--accept-unverified-license`; **decisão do proprietário pendente** |

**Atribuição exigida pela CC-BY-4.0** (modelos OPUS-MT): *OPUS-MT — Jörg Tiedemann and Santhosh Thottingal, "OPUS-MT — Building open translation services for the World", EAMT 2020; Language Technology Research Group, University of Helsinki. Empacotado por Argos Translate (argosopentech).* Quem redistribuir traduções ou modelos deve manter essa atribuição. Este repositório não redistribui modelos. O `mt-models list --json` traz a licença e a atribuição de cada pacote.

O script de conversão usa `huggingface_hub`, `torch`, `transformers` e `safetensors` num ambiente separado. Eles **não** são dependências do projeto.

## Fontes usadas nos testes

As imagens sintéticas dos testes são geradas em tempo de execução com fontes **do sistema**: Arial e Comic Sans no Windows; DejaVu e Noto CJK no Linux, instaladas via `apt` no CI. Nenhuma fonte é incluída no repositório nem no pacote. O smoke test da instalação limpa usa a fonte embutida do Pillow.
