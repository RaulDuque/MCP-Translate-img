# MCP Translate IMG — Andvarion Forge

**Estado: Fase 2 (v0.2.0). O OCR e a análise funcionam; a tradução ainda NÃO está implementada.**

O programa lê imagens, pastas e ZIPs com segurança. Ele reconhece o texto em CPU (RapidOCR + ONNX Runtime), detecta o idioma localmente, agrupa as linhas de forma heurística e grava um JSON versionado, com imagem de diagnóstico opcional. Tradução, limpeza e renderização ficam para as Fases 3 e 4.

O objetivo do projeto é um pacote instalável para traduzir mangás, manhwas e HQs:
- **Entrada:** PNG, JPEG ou WEBP; uma pasta; ou um ZIP.
- **Saída:** imagens traduzidas, ZIP, manifesto JSON e relatório.
- **Regras:** preservar a arte e a geometria dos balões, e nunca sobrescrever o original.

- Repositório: https://github.com/RaulDuque/MCP-Translate-img
- Pasta local: `D:\Progr\Andvarion-Forge\Mcp-translate-img`

Referências visuais locais: `reference/image-english.png` e `reference/image-portugues.png`. Elas não são versionadas (`reference/*` está no `.gitignore`) e nunca são publicadas.

Documentação:
- `CLAUDE.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `docs/STYLE_GUIDE_PTBR.md`
- Ordens de desenvolvimento: `docs/PROMPT_CLAUDE_01.md` e `docs/PROMPT_CLAUDE_02.md`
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
| Detecção real de balões, tradução, glossário | ❌ Fase 3 |
| Limpeza de texto, tipografia, renderização | ❌ Fase 4 |
| Exportação ZIP, servidor MCP | ❌ Fase 5 |

Idiomas avaliados com OCR real:

| Idioma | Escrita | Resultado | Observação |
|---|---|---|---|
| Inglês | horizontal | 🟢 testado | — |
| Português (com acentos) | horizontal | 🟢 testado | — |
| Japonês | horizontal | 🟢 testado | — |
| Japonês | vertical | 🟡 testado em caso simples | sempre marcado para revisão |
| Chinês | horizontal | 🟢 testado | — |
| Coreano | horizontal | 🟢 só com o perfil `korean` | o perfil padrão `multi` não reconhece Hangul |

Os testes usaram imagens sintéticas próprias e duas referências locais. Não substituem uma avaliação com páginas reais variadas; veja `docs/LIMITATIONS.md`.

## Instalação (Windows / PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[ocr]"          # uso
python -m pip install -e ".[dev,ocr]"      # desenvolvimento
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

Depois de preparados, a análise funciona sem internet. Há um teste que bloqueia os sockets do processo e roda o OCR. **Nenhuma imagem é enviada a serviços externos.**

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
| `--profile multi\|korean` | conjunto de modelos de OCR |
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
| `3` | etapa ainda não implementada (tradução) |
| `4` | falhas nas páginas: parciais (JSON gravado) ou totais com `--overwrite` (resultado anterior preservado) |
| `130` | interrompido (Ctrl+C): resultado anterior intacto, temporários removidos |
| `5` | OCR indisponível: extra `[ocr]` ou modelos ausentes |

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

### Comandos da Fase 1 (continuam válidos)

```powershell
translate-img --help ; translate-img --version ; translate-img --list-styles ; translate-img --show-config --json
translate-img pagina.png --to pt-BR --output saida --style pt-BR-v9 --dry-run
translate-img pagina.png --to pt-BR --output saida   # código 3: a tradução é da Fase 3
```

## Testes e qualidade

```powershell
python -m pytest -v                 # unitários + integração com OCR real (marcador "ocr")
python -m pytest -m "not ocr"       # só unitários (rápidos, sem modelos)
ruff check . ; ruff format --check . ; mypy
python scripts/benchmark_ocr.py --output outputs/bench [--references reference]
```

Os testes de integração preparam os modelos `multi` numa pasta temporária, sem rede. As imagens sintéticas usam fontes do sistema; se faltar a fonte de um idioma, o caso é pulado e aparece como "skipped".

O CI (`.github/workflows/ci.yml`) roda lint, tipagem e todos os testes com OCR real em Ubuntu e Windows (Python 3.11 e 3.13). Ele também instala o wheel num ambiente limpo, fora do checkout, e executa `scripts/smoke_clean_install.py`, que prepara os modelos offline e faz um OCR real.

## Licença

MIT. Veja `LICENSE` (Copyright (c) 2026 Andvarion Forge). Dependências e modelos de IA têm licenças próprias, listadas em `docs/THIRD_PARTY_LICENSES.md`.
