# MCP Translate IMG — Andvarion Forge

**Estado: Fase 3 (v0.3.0). OCR, análise e tradução de texto offline funcionam. A limpeza e a renderização (imagens traduzidas) ainda NÃO estão implementadas (Fase 4).**

O programa lê imagens, pastas e ZIPs com segurança, inclusive obras inteiras com capítulos em pastas aninhadas. Ele:
- reconhece o texto em CPU (RapidOCR + ONNX Runtime), com seleção automática do reconhecedor coreano;
- detecta o idioma localmente;
- traduz **offline** com CTranslate2 e pacotes OPUS-MT/Argos, aplicando glossários, perfis de estilo (PT-BR v9) e memória de tradução;
- mantém um manifesto por obra, com retomada e processamento incremental;
- aceita revisão manual que nunca é sobrescrita;
- exporta texto, roteiro v9 e JSON versionado.

Nenhuma imagem ou texto é enviado para fora da máquina.

O objetivo do projeto é um pacote instalável para traduzir mangás, manhwas e HQs:
- **Entrada:** PNG, JPEG ou WEBP; uma pasta; ou um ZIP.
- **Saída:** imagens traduzidas, ZIP, manifesto JSON e relatório.
- **Regras:** preservar a arte e a geometria dos balões, e nunca sobrescrever o original.

- Repositório: https://github.com/RaulDuque/MCP-Translate-img
- Pasta local: `D:\Progr\Andvarion-Forge\Mcp-translate-img`

Referências visuais locais: `reference/image-english.png` e `reference/image-portugues.png`. Elas não são versionadas (`reference/*` está no `.gitignore`) e nunca são publicadas.

Documentação:
- `CLAUDE.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `docs/STYLE_GUIDE_PTBR.md`
- Ordens de desenvolvimento: `docs/PROMPT_CLAUDE_01.md`, `docs/PROMPT_CLAUDE_02.md` e `docs/PROMPT_CLAUDE_03.md`
- Fase 3: `docs/PROJECTS.md` (obras e retomada), `docs/TRANSLATION_PROVIDERS.md`, `docs/GLOSSARIES.md`, `docs/TRANSLATION_MEMORY.md`, `docs/REVIEW.md`, `docs/JSON_FORMATS.md`, `docs/OCR_SELECTION.md`, `docs/BUBBLE_DETECTION.md`
- Limitações: `docs/LIMITATIONS.md`
- Licenças de terceiros e de modelos: `docs/THIRD_PARTY_LICENSES.md`
- Relatórios por fase: `reports/`

## O que funciona hoje

| Funcionalidade | Estado |
|---|---|
| Pacote instalável (`pip install -e .`), Python 3.11+, licença MIT | ✅ |
| Ingestão de imagem, pasta e ZIP com extração em streaming, limites reais e temporário isolado | ✅ testado, inclusive contra ZIPs maliciosos |
| Validação de caminhos: traversal, absolutos, unidades, UNC, nomes reservados do Windows, ADS, colisões Unicode e de capitalização, links e junctions | ✅ testado |
| Decodificação integral das imagens; imagens corrompidas ou truncadas são isoladas como erro da página | ✅ testado |
| OCR em CPU (RapidOCR 3.10 + ONNX Runtime): caixas, polígonos, confiança, alertas de baixa confiança, imagens sem texto | ✅ testado com OCR real |
| Imagens muito altas (webtoon) processadas em faixas sobrepostas | ✅ testado |
| Modelos: preparo explícito, SHA-256, manifesto, uso offline comprovado | ✅ testado |
| Idioma local (Unicode + py3langid), `und` quando incerto, `--from` manual, vários idiomas por imagem | ✅ testado |
| Agrupamento heurístico de linhas e ordem de leitura `ltr`/`rtl` | ✅ heurística; **não detecta balões** |
| `analyze_image` / `analyze_batch` e `translate-img analyze` com JSON versionado e diagnóstico opcional | ✅ testado |
| Seleção automática do OCR coreano (perfil `auto`: segunda leitura por evidência, melhor leitura por região) | ✅ testado (sintético) |
| Tradução **offline** (CTranslate2 + OPUS-MT/Argos), rotas com pivô pelo inglês, pacotes com SHA-256 e preparo explícito | ✅ testado com modelo real |
| Glossários global/obra com precedência, nomes preservados, artigo conforme o gênero | ✅ testado com modelo real |
| Perfil PT-BR v9 (só para pt-BR) e modo neutro; roteiro no formato do manual | ✅ testado |
| Obras inteiras: capítulos, ordem natural, manifesto `project.json`, retomada, incremental, invalidação por chave | ✅ testado (100 páginas simuladas + obra real) |
| Memória de tradução local (SQLite), revisão manual (`review.json`) e exportação ZIP textual | ✅ testado |
| Detecção real de balões | ❌ só contratos (Fase 4); hoje há agrupamento heurístico |
| Limpeza de texto, tipografia, renderização (imagens traduzidas) | ❌ Fase 4 |
| Servidor MCP | ❌ Fase 5 |

Idiomas avaliados com OCR real:

| Idioma | Escrita | Resultado | Observação |
|---|---|---|---|
| Inglês | horizontal | 🟢 testado | — |
| Português (com acentos) | horizontal | 🟢 testado | — |
| Japonês | horizontal | 🟢 testado | — |
| Japonês | vertical | 🟡 testado em caso simples | sempre marcado para revisão |
| Chinês | horizontal | 🟢 testado | — |
| Coreano | horizontal | 🟡 perfil `auto` (padrão) ou `korean` | o `multi` não reconhece Hangul; o `auto` relê com o coreano quando há sinal de falha (`docs/OCR_SELECTION.md`) |

Os testes usaram imagens sintéticas próprias e duas referências locais. Não substituem uma avaliação com páginas reais variadas; veja `docs/LIMITATIONS.md`.

## Instalação (Windows / PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[ocr,translate]"          # uso
python -m pip install -e ".[dev,ocr,translate]"      # desenvolvimento
```

No Linux ou macOS, crie o ambiente com `python3 -m venv .venv && source .venv/bin/activate` e rode os mesmos comandos `pip`.

### Preparar os modelos (passo explícito, uma única vez)

Nenhum modelo é baixado ao importar o pacote ou ao analisar imagens. Prepare-os antes:

```powershell
translate-img models prepare                    # perfil "multi": copiado do pacote rapidocr, sem rede
translate-img models prepare --profile korean   # baixa o modelo coreano (13,5 MB), com SHA-256 conferido
translate-img models prepare --offline          # nunca usa a rede (falha se faltar algo)
translate-img models status
```

Pasta padrão dos modelos:
- **Windows:** `%LOCALAPPDATA%\AndvarionForge\mcp-translate-img\models`
- **Linux:** `~/.cache/mcp-translate-img/models`

Mude a pasta com `--models-dir` ou com a variável `MCP_TRANSLATE_IMG_MODELS_DIR`.

Pacotes de tradução (também explícitos; detalhes em `docs/TRANSLATION_PROVIDERS.md`):

```powershell
translate-img mt-models list
translate-img mt-models prepare --package en_pb     # en → pt-BR (OPUS-MT, CC-BY-4.0), 66 MB
translate-img mt-models status --verify
```

Depois de preparados, a análise e a tradução funcionam sem internet. Há um teste que bloqueia os sockets do processo e roda o OCR. **Nenhuma imagem é enviada a serviços externos.**

## Analisar imagens

```powershell
translate-img analyze reference/image-english.png --output outputs/analysis
translate-img analyze capitulo.zip --output outputs/chapter-analysis --from en
translate-img analyze pasta-do-capitulo --output outputs/cap --reading-order rtl --diagnostics
translate-img analyze capitulo.zip --output outputs/cap --dry-run   # só valida: não grava nada nem carrega modelos
```

| Opção | Efeito |
|---|---|
| `--from LANG` | fixa o idioma de origem e desliga a detecção (`en`, `pt-BR`, `ja`…) |
| `--reading-order ltr\|rtl` | ordem dos blocos: `ltr` é ocidental (padrão); `rtl` é a de mangá |
| `--profile auto\|multi\|korean` | reconhecedor de OCR; `auto` (padrão) relê com o coreano quando há sinal de falha |
| `--diagnostics` | grava cópias com caixas numeradas em `diagnostics/`; o original não é alterado |
| `--overwrite` | refaz uma análise existente; a anterior só é trocada **depois** que a nova termina e é validada, e só arquivos gerados pelo programa são trocados |
| `--json` | imprime o resumo em JSON |

A saída fica em `OUTPUT/analysis.json` (esquema `mcp-translate-img/analysis`, versão `1.0`). Para cada imagem, o JSON traz:
- id, dimensões e SHA-256
- idioma e confiança, total e por grupo
- regiões brutas do OCR: texto, caixa, polígono, confiança, ordem e grupo
- grupos heurísticos
- alertas de revisão, avisos e tempos

O JSON também registra o motor e os modelos, com SHA-256, e erros individuais por página. Há um exemplo em `reports/2026-12-20_fase-2.md`.

Gravação segura da saída: a nova análise é gerada numa pasta de preparo exclusiva (`.mcp-translate-img-staging-*`) dentro da saída, validada e só então troca a anterior, com diário de recuperação. Falha de OCR, configuração inválida, modelos ausentes ou interrupção **não** apagam o resultado anterior. Arquivos que não foram gerados pelo programa nunca são removidos. Links e junctions no lugar de `analysis.json` ou `diagnostics/` são recusados, e duas execuções na mesma pasta são bloqueadas. O arquivo `.mcp-translate-img.lock` fica na pasta de saída como trava e pode ser ignorado.

Códigos de saída:

| Código | Significado |
|---|---|
| `0` | ok |
| `1` | erro inesperado |
| `2` | entrada, uso ou configuração inválida |
| `3` | etapa ainda não implementada (imagem traduzida: Fase 4) |
| `4` | falhas nas páginas: parciais (JSON gravado) ou totais com `--overwrite` (resultado anterior preservado) |
| `130` | interrompido (Ctrl+C): resultado anterior intacto, temporários removidos |
| `5` | OCR indisponível: extra `[ocr]` ou modelos ausentes |
| `6` | tradução indisponível: extra `[translate]`, pacote ausente ou par de idiomas sem rota |

### API Python

```python
from mcp_translate_img import analyze_batch, analyze_image

report = analyze_image("pagina.png", output="saida", diagnostics=True)
print(report.data["images"][0]["groups"])

report = analyze_batch(
    "capitulo.zip", output="saida-cap", source_language="en", reading_direction="rtl"
)
print(report.data["summary"], report.json_path)
```

Num lote, a mesma instância do motor é reutilizada para todas as páginas. Uma página com erro não interrompe as demais.

## Traduzir (Fase 3)

Um `analysis.json` (da Fase 2):

```powershell
translate-img translate saida\analysis.json --to pt-BR --style pt-BR-v9 --output saida\traducao
translate-img translate saida\analysis.json --to pt-BR --output x --dry-run   # só valida
```

Uma obra inteira (OCR + tradução, com retomada). Veja `docs/PROJECTS.md`:

```powershell
translate-img project run D:\obras\minha-obra --from en --to pt-BR --style pt-BR-v9 `
    --work-glossary glossario.yaml --output D:\saidas\minha-obra
translate-img project resume D:\saidas\minha-obra
translate-img project status D:\saidas\minha-obra
translate-img review list D:\saidas\minha-obra --needs-review
translate-img review set D:\saidas\minha-obra p1a2b3c4d5e6/g001 --translation "cadê o jack?" --approve
translate-img project export D:\saidas\minha-obra --zip D:\resultado.zip
```

Resultados:
- `translation.json` por página, com cada etapa preservada (OCR, OCR corrigido, tradução bruta, com estilo, final revisada) e os motivos de revisão;
- texto por página e por capítulo;
- roteiro v9;
- `review-report.md`.

Com o provedor `mock`, a saída é **simulada** (`[mock→pt-BR] …`) e tudo vai para revisão.

```python
from mcp_translate_img import translate_analysis, translate_project, resume_project

translate_analysis("analysis.json", output="trad", target_language="pt-BR", style="pt-BR-v9")
report = translate_project("obra.zip", "saida", target_language="pt-BR", source_language="en")
```

### Comandos da Fase 1 (continuam válidos)

```powershell
translate-img --help ; translate-img --version ; translate-img --list-styles ; translate-img --show-config --json
translate-img pagina.png --to pt-BR --output saida --style pt-BR-v9 --dry-run
translate-img pagina.png --to pt-BR --output saida   # código 3: imagem traduzida é da Fase 4 (use "project run")
```

## Testes e qualidade

```powershell
python -m pytest -v                 # unitários + integração com OCR e tradução reais
python -m pytest -m "not ocr and not translation"   # só unitários (rápidos, sem modelos)
python scripts/eval_phase3.py --work-dir C:\tmp\obra --out C:\tmp\eval --cjk   # métricas reais
ruff check . ; ruff format --check . ; mypy
python scripts/benchmark_ocr.py --output outputs/bench [--references reference]
```

Os testes de integração preparam os modelos `multi` numa pasta temporária, sem rede. As imagens sintéticas usam fontes do sistema; se faltar a fonte de um idioma, o caso é pulado e aparece como "skipped".

O CI (`.github/workflows/ci.yml`) roda lint, tipagem e todos os testes com OCR real em Ubuntu e Windows (Python 3.11 e 3.13). Ele também instala o wheel num ambiente limpo, fora do checkout, e executa `scripts/smoke_clean_install.py`, que prepara os modelos offline e faz um OCR real.

## Licença

MIT. Veja `LICENSE` (Copyright (c) 2026 Andvarion Forge). Dependências e modelos de IA têm licenças próprias, listadas em `docs/THIRD_PARTY_LICENSES.md`.
