# MCP Translate IMG — Andvarion Forge

> [!IMPORTANT]
> ## Aviso legal e isenção de responsabilidade
>
> **Leia antes de usar.**
>
> - **Ferramenta, não conteúdo.** Este projeto é software livre (licença MIT)
>   que roda **no seu próprio computador**. Ele não contém, não hospeda, não
>   distribui e não indica mangás, manhwas, HQs ou qualquer obra de terceiros.
> - **A responsabilidade é de quem usa.** Você responde integralmente pelas
>   imagens que processa e pelo que faz com o resultado. Confirme que tem
>   direito ou autorização para traduzir, modificar, compartilhar ou publicar
>   cada obra. Respeite os direitos autorais e as leis do seu país.
> - **Sem garantia.** O software é fornecido "COMO ESTÁ", sem garantia de
>   nenhum tipo, conforme a [licença MIT](LICENSE). Os autores e mantenedores
>   **não se responsabilizam** por danos, perdas, uso indevido, violação de
>   direitos de terceiros ou consequências legais do uso do programa ou dos
>   arquivos que ele gera.
> - **Tradução automática pode errar.** O OCR e a tradução são automáticos e
>   podem conter erros de leitura e de sentido. Revise tudo antes de publicar.
> - **Modelos de terceiros têm licenças próprias.** Os modelos de OCR,
>   tradução e IA não vêm neste repositório: cada usuário os baixa à parte e
>   deve cumprir as licenças deles (por exemplo, a CC-BY 4.0 do OPUS-MT exige
>   citar a autoria). Veja [THIRD_PARTY_LICENSES](docs/THIRD_PARTY_LICENSES.md).
>   Os modelos marcados como experimentais (LaMa ONNX e OnnxTR) não têm a
>   licença dos pesos comprovada e não devem ser usados para fins comerciais.
> - **Privacidade.** Nada é enviado para a internet: as imagens e os textos
>   ficam no seu computador. Os downloads de modelos só acontecem quando você
>   pede.
> - **Uso local.** O programa foi feito para uso pessoal, no próprio computador.
>   Ele **não está pronto** para ser oferecido como serviço aberto na internet
>   a várias pessoas (Fase 7). Quem fizer isso assume os riscos de segurança
>   sozinho.
>
> Ao usar este software, você declara que leu e concorda com este aviso.
>
> *English summary: this is a free, local tool (MIT license). It ships no
> third-party content. You are solely responsible for having the rights to
> the images you process and for what you do with the output. The software
> is provided "AS IS", without warranty; the authors accept no liability for
> any use. Third-party models have their own licenses.*

**Estado: Fase 4 (v0.4.0) concluída em 2026-12-26 (meta: tradução; o visual automático é ajustado no editor); Fase 6 em andamento (interface em janela e `.exe`: editor completo de balões). OCR, tradução offline e reconstrução visual (imagens traduzidas) funcionam, com preservação verificada da arte original. O servidor MCP e a API REST são da Fase 5; a implantação web multiusuário, da Fase 7 ([ROADMAP](docs/ROADMAP.md)). O projeto não está pronto para exposição pública na internet.**

O programa lê imagens, pastas e ZIPs com segurança, inclusive obras inteiras com capítulos em pastas aninhadas. Ele:
- reconhece o texto em CPU (RapidOCR + ONNX Runtime), com seleção automática do reconhecedor coreano;
- detecta o idioma localmente;
- traduz **offline** com CTranslate2 e pacotes OPUS-MT/Argos, aplicando glossários, perfis de estilo (PT-BR v9) e memória de tradução;
- mantém um manifesto por obra, com retomada e processamento incremental;
- aceita revisão manual que nunca é sobrescrita;
- exporta texto, roteiro v9 e JSON versionado;
- **gera as imagens traduzidas** (Fase 4):
  - detecta os balões;
  - cria máscaras por pixel;
  - limpa o fundo (com preservação quando o fundo não é seguro);
  - compõe o texto com métricas reais das fontes;
  - verifica que nenhum pixel fora das máscaras mudou;
  - exporta pasta, ZIP ou CBZ.

Nenhuma imagem ou texto é enviado para fora da máquina.

O objetivo do projeto é um pacote instalável para traduzir mangás, manhwas e HQs:
- **Entrada:** PNG, JPEG ou WEBP; uma pasta; ou um ZIP.
- **Saída:** imagens traduzidas, ZIP, manifesto JSON e relatório.
- **Regras:** preservar a arte e a geometria dos balões, e nunca sobrescrever o original.

- Repositório: https://github.com/RaulDuque/MCP-Translate-img

Referências visuais locais: `reference/image-english.png` e `reference/image-portugues.png`. Elas não são versionadas (`reference/*` está no `.gitignore`) e nunca são publicadas.

Documentação:
- `CLAUDE.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `docs/STYLE_GUIDE_PTBR.md`
- Ordens de desenvolvimento: `docs/PROMPT_CLAUDE_01.md`, `docs/PROMPT_CLAUDE_02.md` e `docs/PROMPT_CLAUDE_03.md`
- Fase 3: `docs/PROJECTS.md` (obras e retomada), `docs/TRANSLATION_PROVIDERS.md`, `docs/GLOSSARIES.md`, `docs/TRANSLATION_MEMORY.md`, `docs/REVIEW.md`, `docs/JSON_FORMATS.md`, `docs/OCR_SELECTION.md`
- Fase 4: `docs/RENDERING.md` (visão geral), `docs/BUBBLE_DETECTION.md`, `docs/TEXT_MASKING.md`, `docs/INPAINTING.md`, `docs/FONTS.md`, `docs/TYPESETTING.md`, `docs/VISUAL_REVIEW.md`, `docs/IMAGE_EXPORT.md`, `docs/QUALITY_CONTROL.md` e `docs/PROMPT_CLAUDE_04.md`
- Texto lado a lado e editor de balões: `docs/SIDE_BY_SIDE.md`
- Agentes de IA (Claude, Codex, Cursor, Gemini): `docs/AGENTS_CONNECT.md`, `llms.txt` e `translate-img agent guide`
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
| Detecção de balões convencional (`flood_v1`: forma, cor, confiança, balões conectados, texto fora de balão) | ✅ testado (sintético); heurística, sem modelo treinado |
| Validação geométrica antes de qualquer alteração na imagem | ✅ testado |
| Máscaras por pixel (autorizada, remoção, composição): o retângulo do OCR nunca é usado, e contornos e retícula são preservados | ✅ testado |
| Limpeza uniforme, degradê, suave ou Telea/NS; fundo inseguro → original preservado e sinalizado | ✅ testado |
| Contêineres compartilhados (painéis com vários parágrafos) divididos entre as unidades; a composição evita ornamentos e texto alheio | ✅ testado (sintético + piloto privado) |
| Inpainting por IA local opcional (MI-GAN, MIT), com portão de qualidade e sempre com revisão | 🟡 funciona, mas a qualidade em retícula/hachura é fraca (`docs/INPAINTING.md`); desligado por padrão |
| Tipografia com métricas reais, contorno do balão, rotação, vertical CJK; *overflow* sinalizado, texto nunca reescrito | ✅ testado (latim; CJK com fonte do sistema) |
| Perfis visuais `neutral` e `pt-BR-v9` (`#…#`/`&…&` como metadados, minúsculas) | ✅ testado |
| Imagens traduzidas: PNG sem perdas, alfa e ICC preservados, **0 pixel alterado fora das máscaras** (verificado em cada página) | ✅ testado, inclusive com OCR e tradução reais |
| Obras: `chapters/<capítulo>/<página>.png`, retomada, seleção, chave de cache, isolamento de falhas | ✅ testado (100 páginas reais e simuladas) |
| Revisão visual persistente e versionada (`visual-review.json`) e marcas | ✅ testado (CLI; sem GUI) |
| Exportação de imagens: pasta, ZIP ou CBZ, sem originais nem dados internos; só renderizações íntegras **e atuais**; parcial só explícita (`-PARCIAL`) | ✅ testado |
| Modos de trabalho `automatic` / `assisted` (padrão) / `professional` | ✅ testado |
| API de edição para o futuro editor (camadas de texto, revisões, histórico, aprovações separadas, prévia) | ✅ testado (sem GUI; editor gráfico na Fase 6) |
| Verificações linguísticas conservadoras (negação, números, nomes, links, pessoa, idioma residual com posições, repetição, frase incompleta…) e detecção de arte/SFX lida pelo OCR | ✅ testado (sinalizam; não corrigem; `docs/TRANSLATION_QUALITY.md`) |
| Caixa alta normalizada só na entrada do tradutor (corrige omissões do OPUS-MT em texto todo em maiúsculas) | ✅ testado; medido na obra de teste |
| Aprovação vinculada ao conteúdo (editar origem ou tradução invalida a aprovação) | ✅ testado |
| Tradução contextual com modelo **local** (llama.cpp + GGUF fornecido pelo usuário), modos `full` e `hybrid`; perfis `economico`/`equilibrado`/`qualidade`; fallback explícito para o motor rápido | 🟡 validado por métricas automáticas; padrão provisório continua o motor rápido (`docs/CONTEXTUAL_TRANSLATION.md`) |
| Segunda passagem seletiva de OCR (regiões suspeitas, texto ausente em balões claros) | ✅ testado com OCR real (`docs/ADVANCED_OCR.md`) |
| Classificação textual e preservação intencional (créditos, URLs, nomes), separadas de falha | ✅ testado (`docs/COVERAGE_METRICS.md`) |
| Métricas de cobertura honestas (`project metrics`), mantendo a histórica | ✅ testado (`docs/COVERAGE_METRICS.md`) |
| União virtual de duas imagens consecutivas (balão cortado entre arquivos) | ✅ testado (sintético + piloto privado; `docs/VIRTUAL_PAGES.md`) |
| Espanhol: en↔es e es↔pt (OPUS-MT tc-big, CC-BY 4.0, conversão local) | ✅ testado com modelos reais convertidos |
| **Texto lado a lado** (`project side-by-side`): imagem original intacta à esquerda; original e tradução à direita; filtros "só falas" e "só não traduzidos" | ✅ testado (`docs/SIDE_BY_SIDE.md`) |
| Editor de balões no navegador: mover, girar, cor automática pelo fundo, conta-gotas, apagar/criar, exportar imagem ou capítulo (.zip) | ✅ testado no navegador; edições ficam só no navegador (L69) |
| Guia para agentes de IA (`translate-img agent guide / commands / check`, `llms.txt`, skill do Claude Code) | ✅ testado (`docs/AGENTS_CONNECT.md`) |
| **Programa em janela** (`translate-img gui` ou `.exe`): novo projeto, progresso com cancelamento, editor com caixas sobre os balões, aprovação, renderização da página, exportação e modelos | ✅ Fase 6 em andamento (três entregas), testada (`docs/GUI.md`); todas as funções em `docs/FUNCOES.md` |
| Servidor MCP completo e API REST | ❌ Fase 5 (contratos em `docs/WEB_INTEGRATION.md`) |
| Uso multiusuário | ❌ Fase 7 (requisitos em `docs/MULTIUSER_REQUIREMENTS.md`) |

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
python -m pip install -e ".[ocr,translate,render]"            # uso (OCR + tradução + imagens)
python -m pip install -e ".[ocr,translate,render,inpaint]"    # + inpainting por IA local (opcional)
python -m pip install -e ".[dev,ocr,translate,render,inpaint]" # desenvolvimento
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
translate-img project metrics D:\saidas\minha-obra           # cobertura (docs/COVERAGE_METRICS.md)
```

Motor de tradução (004-C): o padrão é o motor rápido. Com um modelo local
instalado, `--engine-profile equilibrado` usa o híbrido. Sem o modelo, o
programa para com uma mensagem clara; com `--contextual-fallback fast`, segue
com o motor rápido e registra isso no manifesto. Detalhes em
`docs/CONTEXTUAL_TRANSLATION.md`.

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

## Gerar as imagens traduzidas (Fase 4)

Tudo de uma vez (OCR + tradução + reconstrução visual), numa imagem, pasta ou ZIP:

```powershell
translate-img D:\obras\minha-obra --from en --to pt-BR --style pt-BR-v9 --output D:\saidas\minha-obra
```

Ou por etapas, sobre um projeto da Fase 3 (com retomada e revisão no meio):

```powershell
translate-img project run    D:\obras\minha-obra --from en --to pt-BR --style pt-BR-v9 --output D:\saidas\minha-obra
translate-img review list    D:\saidas\minha-obra --needs-review           # revisar o texto
translate-img project render D:\saidas\minha-obra --layers compare        # imagens em chapters\
translate-img project render-status D:\saidas\minha-obra --verify
translate-img visual set     D:\saidas\minha-obra p1a2b3c4d5e6/g001 --font-size 20 --mark approved
translate-img project render D:\saidas\minha-obra                          # refaz só o que mudou
translate-img project mode   D:\saidas\minha-obra assisted                 # automatic | assisted | professional
translate-img project export D:\saidas\minha-obra --format cbz --to D:\minha-obra-ptbr.cbz --confirm-unreviewed
```

Avulso, a partir de um `translation.json`:
`translate-img render pagina.png --translation translation.json --output traduzidas`.

Garantias:
- o original nunca é alterado;
- a saída é PNG sem perdas;
- **nenhum pixel fora das máscaras autorizadas muda** (verificado em cada página);
- unidades sem limpeza segura, sem glifos ou que não cabem ficam com o original e são
  sinalizadas; o texto nunca é encurtado para caber;
- em `project render`, traduções pendentes são desenhadas como **prévia** sinalizada
  (`--skip-unreviewed` para não desenhá-las); no `render` avulso, só com
  `--include-unreviewed`;
- unidades cuja origem parece arte/SFX lida pelo OCR, ou cuja "tradução" é igual ao
  original, nunca são desenhadas sem decisão humana;
- a exportação depende do modo: no `assisted` (padrão), traduções sem revisão humana
  exigem `--confirm-unreviewed`; no `professional`, só páginas aprovadas linguística e
  visualmente. Traduções automáticas podem ter erros de sentido que as verificações não
  detectam: revise antes de publicar.

Detalhes:
- `docs/RENDERING.md`, `docs/QUALITY_CONTROL.md` e `docs/VISUAL_REVIEW.md`;
- inpainting por IA opcional: `docs/INPAINTING.md`;
- fontes e licenças: `docs/FONTS.md`.

```python
from mcp_translate_img import translate_batch

report = translate_batch("obra.zip", target_language="pt-BR", output="saida", style="pt-BR-v9")
print(report.render.states)  # {"rendered": 18, "review": 2}
```

## Ver o texto lado a lado (sem mexer na imagem)

```powershell
translate-img project run "D:\obras\minha-obra" --from en --to pt-BR --output "D:\saidas\minha-obra"
translate-img project side-by-side "D:\saidas\minha-obra"
```

Abra `D:\saidas\minha-obra\exports\lado-a-lado\index.html` no navegador.

- Cada capítulo mostra a imagem original à esquerda e, à direita, o texto
  original com a tradução, na altura do balão.
- Os filtros "só falas" e "só não traduzidos" (em vermelho) ajudam a revisar.
- Em **"✎ editar balões"**, a tradução vira um quadro que você move, gira,
  recolore, apaga ou cria. A cor automática segue o fundo: fundo preto dá
  balão preto com letra branca.
- O resultado sai como imagem ou como capítulo em `.zip`.

Tudo local e gratuito. Detalhes em `docs/SIDE_BY_SIDE.md`.

## Programa em janela (.exe)

Para quem não quer usar a linha de comando:

```powershell
python -m pip install -e ".[ocr,translate,render,gui]"
translate-img gui
```

Ou gere o executável (Windows) e abra `dist\MCP-Translate-IMG\MCP-Translate-IMG.exe`:

```powershell
python -m pip install -e ".[ocr,translate,render,exe]"
python scripts/build_exe.py
```

Na janela: **Modelos** (preparar OCR e baixar o pacote de tradução, sempre com
confirmação), **Novo projeto** (escolher a obra e a pasta de saída), **Editor**
(clicar no balão, corrigir, aprovar, "Aplicar e renderizar") e **Projeto**
(exportar CBZ/ZIP/pasta). Tudo roda nesta máquina. Detalhes em `docs/GUI.md`.

## Próximos passos

O plano até a conclusão do projeto, com todas as tarefas, recursos (todos
gratuitos) e decisões pendentes, está em [`docs/proximos-passos/`](docs/proximos-passos/README.md).

## Usar com agentes de IA (Claude, Codex, Cursor, Gemini…)

O agente usa o programa pelo terminal. Para ele aprender a usá-lo:

```powershell
translate-img agent guide            # como instalar, tarefas comuns e regras
translate-img agent commands --json  # todos os comandos e opções desta versão
translate-img agent check --json     # o que já está pronto nesta máquina
```

- O `llms.txt` (raiz) e a skill `.claude/skills/translate-img` fazem os agentes
  acharem o programa sozinhos.
- O passo a passo para cada agente está em `docs/AGENTS_CONNECT.md`.
- Ainda não há servidor MCP (Fase 5).

### Comandos da Fase 1 (continuam válidos)

```powershell
translate-img --help ; translate-img --version ; translate-img --list-styles ; translate-img --show-config --json
translate-img pagina.png --to pt-BR --output saida --style pt-BR-v9 --dry-run   # só valida; nada é gravado
```

## Testes e qualidade

```powershell
python -m pytest -v                 # unitários + integração com OCR e tradução reais
python -m pytest -m "not ocr and not translation and not inpaint"   # só unitários (sem modelos)
python scripts/eval_phase3.py --work-dir C:\tmp\obra --out C:\tmp\eval --cjk   # métricas reais (texto)
python scripts/eval_phase4.py --work-dir C:\tmp\obra4 --out C:\tmp\eval4 --side-by-side   # imagens
python scripts/eval_spanish.py --out C:\tmp\eval-es.json   # rotas de espanhol
ruff check . ; ruff format --check . ; mypy
python scripts/benchmark_ocr.py --output outputs/bench [--references reference]
```

Os testes de integração preparam os modelos `multi` numa pasta temporária, sem rede. As imagens sintéticas usam fontes do sistema; se faltar a fonte de um idioma, o caso é pulado e aparece como "skipped".

O CI (`.github/workflows/ci.yml`) roda lint, tipagem e todos os testes com OCR real em Ubuntu e Windows (Python 3.11 e 3.13). Ele também instala o wheel num ambiente limpo, fora do checkout, e executa `scripts/smoke_clean_install.py`. Esse script prepara os modelos offline, faz um OCR real, traduz (simulado) e renderiza com as fontes e os perfis embutidos no wheel.

## Licença

MIT. Veja `LICENSE` (Copyright (c) 2026 Andvarion Forge). Dependências e modelos de IA têm licenças próprias, listadas em `docs/THIRD_PARTY_LICENSES.md`.
