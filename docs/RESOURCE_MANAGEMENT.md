# Gerenciamento de recursos (004-D §15, §32 a §34)

Este documento descreve como o programa controla processos auxiliares, modelos e
memória. Tudo roda na máquina local. Nada é baixado durante a tradução.

| Módulo | Papel |
|---|---|
| `procguard.py` | prende o processo filho ao processo principal |
| `translation/llm.py` | `LlamaServer`, catálogos `LLM_MODELS` e `MMPROJ_MODELS` |
| `translation/project.py` | encerramento dos motores e troca de modelos na cascata |
| `config.py`, `ingestion/images.py`, `render/raster.py`, `virtual.py` | limites de tamanho e memória |

## Processos locais

O `llama-server` (llama.cpp) é o único processo auxiliar. Ele é iniciado pelo
próprio programa, só quando o primeiro pedido ao modelo precisa dele, e:

- escuta só em `127.0.0.1`, numa porta livre aleatória e com chave de acesso
  aleatória. Ele precisa provar a identidade (chave e modelo servido) antes de
  receber texto;
- recebe só as variáveis de ambiente de uma lista de permissão e só argumentos
  extras de uma lista fechada ([CONTEXTUAL_TRANSLATION.md](CONTEXTUAL_TRANSLATION.md));
- é encerrado pelo **objeto do processo** que o programa criou (`terminate`, e
  `kill` depois de 20 s). Nada procura ou encerra processos por nome, e
  processos de terceiros nunca são tocados.

### Encerramento (§33, L64)

| Situação | O que encerra o servidor |
|---|---|
| fim normal, exceção, Ctrl+C | `finally` do projeto (`_close_engines`) e `weakref.finalize`, que também roda na saída do interpretador |
| principal morto à força no Windows | *Job Object* com `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`: quando o principal morre, o Windows encerra o job |
| principal morto à força no Linux | `PR_SET_PDEATHSIG` (`SIGKILL`), pedido no filho logo antes do `exec` |
| outros sistemas (macOS) | sem garantia (`guard_supported()` devolve False); só o encerramento normal |

Se o Windows recusar o *Job Object*, o servidor continua funcionando sem a
proteção, e um aviso com o PID vai para o log. Nesse caso, encerre o processo
restante **pelo PID**, nunca por nome.

## Modelos (§34)

- **Catálogo com SHA-256 fixado.** `LLM_MODELS` (Qwen3.5-4B Q4_K_M, Gemma 4 12B
  QAT Q4_0, Gemma 4 26B-A4B Q4_0) e `MMPROJ_MODELS` (projetores multimodais do
  Qwen3.5-4B e do Gemma 4 12B) registram arquivo, repositório de origem,
  licença dos pesos, tamanho e SHA-256. Tamanho e SHA-256 são conferidos antes
  do uso. Arquivo do catálogo com hash diferente é recusado.
- **Fora do catálogo** só com `--accept-unverified-model` (consentimento do
  proprietário, por execução). O binário `llama-server` também é conferido por
  SHA-256; outro binário exige `--accept-unverified-server`.
- **Sem download automático.** Os modelos de linguagem nunca são baixados pelo
  programa: a pessoa coloca os arquivos em `<pasta-dos-modelos>` e informa os
  caminhos. Os modelos de OCR, os pacotes de tradução e o modelo de inpainting
  só são baixados pelos comandos explícitos de preparação (`models prepare`,
  `mt-models prepare`, `inpaint-models prepare`), sempre com SHA-256 conferido.
- **Pesos fora do Git.** O manifesto grava só o nome do arquivo do modelo,
  nunca o caminho. Licenças: [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).

## GPU de 8 GB (§15, L68)

- **Contexto:** `--llm-context 4096` é o padrão da CLI e o recomendado. Com
  8192 tokens e o Gemma 4 12B, a VRAM transborda para a memória compartilhada,
  e o tempo por pedido fica instável (L68). Quem usa a API Python precisa
  informar `context_tokens=4096`, porque o padrão de `LlmSettings` é 8192.
- **Camadas na GPU:** `--llm-gpu-layers 0` (padrão) roda só na CPU. Com
  `--llm-gpu-layers 99`, o modelo inteiro vai para a GPU. Medido no 004-C: o
  Qwen3.5-4B ocupou ~3,6 GB de VRAM e o Gemma 4 12B, ~7,3 GB.
- **Teto de geração:** cada pedido gera no máximo metade do contexto, com até
  24 unidades por pedido.
- **Feche outros programas** que usam a GPU. O projetor multimodal do Gemma 12B
  transborda os 8 GB.

## Troca de modelos na cascata

Na cascata ([TRANSLATION_CASCADE.md](TRANSLATION_CASCADE.md)), os dois modelos
**nunca** ficam carregados ao mesmo tempo:

1. o estágio 1 inicia o servidor do 1º modelo, processa todas as páginas e
   encerra o servidor;
2. o estágio 2 lê as respostas do 1º modelo no cache, sem iniciar o servidor, e
   só então inicia o servidor do 2º modelo.

Há uma única troca por execução, em vez de uma troca por página. O estágio fica
gravado em `project.json → cascade.stage`, e a retomada continua dele.

## Cache

`llm-cache.sqlite` fica na pasta de saída do projeto (privada, nunca no
repositório). Ele guarda as respostas brutas do modelo, por SHA-256 do pedido
completo, e é usado só pela cascata. Não há limpeza automática: apagar o arquivo
força o estágio 1 a consultar o modelo de novo.

## Memória (§32; regra 26)

A resolução nunca é reduzida em silêncio. Acima do limite, a imagem é recusada.

| Limite | Padrão | Onde | Efeito |
|---|---|---|---|
| `max_image_pixels` | 64 000 000 px | ingestão | imagem recusada |
| `max_input_bytes` | 200 MiB por arquivo | ingestão | arquivo recusado |
| `max_total_bytes` | 2 GiB por lote | ingestão (pasta ou ZIP) | lote recusado |
| `max_files` | 1000 | ingestão | lote recusado |
| `MAX_RENDER_PIXELS` | 120 000 000 px | renderização | página não renderizada |
| `max_window_pixels` | 12 000 000 px | união virtual | par fica independente (`window_too_large`) |
| pedido / resposta do modelo | 1 MiB / 2 MiB | canal local | pedido falha; as unidades ficam sem resposta do modelo |

Os quatro primeiros podem ser alterados pelas variáveis
`MCP_TRANSLATE_IMG_MAX_IMAGE_PIXELS`, `_MAX_INPUT_BYTES`, `_MAX_TOTAL_BYTES` e
`_MAX_FILES`. O limite de pixels é conferido pelo cabeçalho, antes de
decodificar a imagem.

## Limitações

- O *Job Object* é atribuído logo depois de o processo ser criado. Se o
  principal morrer exatamente nesse intervalo, o filho pode sobrar.
- No Linux, o `PDEATHSIG` está ligado à *thread* que criou o filho: se ela
  terminar antes do processo principal, o servidor também é encerrado.
- O resultado do vínculo (`LlamaServer.guarded`) não é gravado no manifesto nem
  no relatório. Só a falha no Windows aparece no log.
- A RAM do processo principal, a RAM do servidor e a VRAM são medidas nos
  relatórios de avaliação, não pelo programa durante a execução.
