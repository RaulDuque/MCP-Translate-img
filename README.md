# MCP Translate IMG — Andvarion Forge

**Estado: Fase 1 (fundação) concluída. O motor de tradução ainda NÃO está implementado** — não há OCR, tradução, limpeza nem renderização. A CLI valida entradas e o modo `--dry-run` mostra o plano; sem `--dry-run`, ela termina com código 3 sem gerar nenhum arquivo.

Projeto instalável para traduzir imagens de mangás, manhwas e HQs. Entrada: PNG/JPEG/WEBP, pasta ou ZIP. Saída: imagens traduzidas, ZIP, manifesto JSON e relatório. Preservar a arte e a geometria dos balões, sem sobrescrever o original.

Repositório: https://github.com/RaulDuque/MCP-Translate-img

Projeto local: `D:\Progr\Andvarion-Forge\Mcp-translate-img`

Referências visuais locais (não versionadas; `reference/*` está no `.gitignore`): `reference/image-english.png` e `reference/image-portugues.png`.

Leia `CLAUDE.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `docs/STYLE_GUIDE_PTBR.md` e `docs/PROMPT_CLAUDE_01.md`. Limitações conhecidas: `docs/LIMITATIONS.md`. Relatórios por fase: `reports/`.

Não considere funções prontas antes de implementá-las e testá-las. O projeto pretende oferecer API Python, CLI e MCP. Interface visual virá depois.

## O que funciona hoje

| Funcionalidade | Estado |
|---|---|
| Pacote Python instalável (`pip install -e .`), Python 3.11+ | ✅ implementado e testado |
| Modelos tipados `ImageJob`, `TextRegion`, `TranslationUnit`, `RenderResult` | ✅ implementado e testado |
| Interfaces substituíveis (`TextDetector`, `OcrEngine`, `LanguageDetector`, `Translator`, `TextRemover`, `Renderer`) | ✅ só contratos (Protocols); sem implementações |
| Configuração por variáveis `MCP_TRANSLATE_IMG_*` (`.env.example`) | ✅ implementado e testado |
| Perfis de estilo YAML (`config/styles/`), vinculados ao idioma (pt-BR-v9 só para pt-BR) | ✅ carregamento e validação; regras **ainda não aplicadas** a texto |
| Validação de imagem pelo conteúdo, limites de bytes/pixels | ✅ implementado e testado |
| Inspeção segura de ZIP (traversal, absolutos, symlinks, duplicatas, bomba de compressão, arquivos inesperados) | ✅ inspeção sem extração; extração é Fase 2 |
| Pasta de saída obrigatoriamente separada da entrada | ✅ implementado e testado |
| CLI `translate-img` (`--help`, `--version`, `--dry-run`, `--json`, `--list-styles`, `--show-config`) | ✅ implementado e testado |
| Extração de ZIP, detecção de balões, OCR, detecção de idioma | ❌ Fase 2 |
| Tradução, glossário aplicado | ❌ Fase 3 |
| Limpeza de texto, tipografia, renderização | ❌ Fase 4 |
| Lote, manifesto, exportação ZIP, servidor MCP | ❌ Fase 5 |

## Desenvolvimento (Windows / PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Linux/macOS: `python3 -m venv .venv && source .venv/bin/activate` e o mesmo `pip install -e ".[dev]"`.

### Testes e qualidade

```powershell
python -m pytest -v        # testes
ruff check .               # lint
ruff format --check .      # formatação
mypy                       # tipagem estrita (src/)
```

O CI (`.github/workflows/ci.yml`) roda tudo isso em Ubuntu e Windows (Python 3.11 e 3.13) e testa o wheel instalado fora do checkout.

### Usando a CLI

```powershell
translate-img --help
translate-img --version
translate-img --list-styles
translate-img --show-config --json

# Valida e mostra o plano (não grava nada):
translate-img pagina.png --to pt-BR --output saida --style pt-BR-v9 --dry-run
translate-img capitulo.zip --to en --output saida --dry-run --json

# Sem --dry-run: valida e termina com código 3 ("etapa não implementada").
translate-img pagina.png --to pt-BR --output saida
```

Também funciona como `python -m mcp_translate_img ...`.

Códigos de saída: `0` ok · `1` erro inesperado · `2` uso/entrada/configuração inválida · `3` etapa ainda não implementada.

### API Python

```python
from mcp_translate_img import plan_job, translate_image

job = plan_job("pagina.png", target_language="pt-BR", output="saida", style="pt-BR-v9")
print(job.to_dict())  # funcional: somente validação, nada é gravado

translate_image("pagina.png", target_language="pt-BR", output="saida")
# -> NotImplementedStageError (prevista para a Fase 2); nenhum arquivo é criado
```

## Licença

Ainda não definida — pendente de decisão do proprietário. Até lá, todos os direitos reservados.
