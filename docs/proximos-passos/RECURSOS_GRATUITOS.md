# Recursos: tudo gratuito

**Regra:** o projeto só usa o que tem uso gratuito e licença verificada. A fonte
detalhada, com versões e SHA-256, é
[THIRD_PARTY_LICENSES.md](../THIRD_PARTY_LICENSES.md). Esta página resume o que
está em uso e o que as próximas tarefas vão precisar.

## Em uso hoje

| Função | Recurso | Licença | Custo |
|---|---|---|---|
| OCR | RapidOCR + modelos PP-OCR (PaddleOCR) | Apache-2.0 | R$ 0 |
| Tradução rápida | CTranslate2 + pacotes Argos/OPUS-MT | MIT / CC-BY-4.0 | R$ 0 |
| Tradução contextual local | llama.cpp + Qwen3.5-4B e Gemma 4 12B (GGUF) | MIT / Apache-2.0 | R$ 0 |
| Imagens | Pillow, numpy, OpenCV | MIT-CMU / BSD / Apache-2.0 | R$ 0 |
| Inpainting por IA (opcional) | MI-GAN em onnxruntime | MIT | R$ 0 |
| Fontes | Bangers, Comic Neue, Noto Sans | OFL | R$ 0 |
| Janela e `.exe` | pywebview, pythonnet, PyInstaller | BSD / MIT / GPL com exceção | R$ 0 |
| Testes e qualidade | pytest, Ruff, mypy | MIT | R$ 0 |
| Código e CI | GitHub e GitHub Actions | gratuitos no plano atual | R$ 0 |

**Experimentais:** LaMa ONNX (pesos sem licença comprovada) e OnnxTR/PARSeq (pesos
sem licença declarada). Ficam desligados por padrão e **fora da distribuição**
até a licença ser regularizada.

## Necessários nas próximas tarefas

| Tarefa | Recurso | Licença | Custo | Situação |
|---|---|---|---|---|
| F4-01 Conjunto D | fontes OFL embutidas; fontes CJK do sistema só para gerar localmente | OFL / licença do Windows (não redistribuídas) | R$ 0 | pronto |
| F4-02 Conjunto real livre | *Pepper&Carrot* (David Revoy) | CC-BY 4.0 | R$ 0 | download depende de D-01 |
| F4-03 a F4-05 | OpenCV, numpy | Apache-2.0 / BSD | R$ 0 | pronto |
| F4-06 Hifenização | Pyphen + dicionários do LibreOffice | GPL/LGPL/MPL (tripla) | R$ 0 | licença a verificar (D-04) |
| F5 MCP e API | SDK MCP para Python, FastAPI, Uvicorn | MIT / MIT / BSD | R$ 0 | — |
| F6-09 Instalador | Inno Setup | licença própria, gratuita | R$ 0 | — |
| F6-10 Assinatura | SignPath Foundation (código aberto) | gratuito para projetos de código aberto aprovados | R$ 0 | depende de D-06 |
| F7 Web | Docker Engine, PostgreSQL/SQLite, Redis, Caddy | Apache / PostgreSQL / BSD / Apache | R$ 0 | — |
| F7-09 Auditoria | pip-audit | Apache-2.0 | R$ 0 | — |

## O que não será usado

- APIs pagas de OCR, tradução ou edição de imagem.
- Serviços de nuvem cobrados por uso.
- Modelos com licença que proíba o uso pretendido.
- Downloads automáticos sem consentimento.

A hospedagem da Fase 7 é a única despesa possível, e ela é opcional: o
proprietário pode usar o próprio computador ou servidor (D-07).
