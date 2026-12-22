# Arquitetura — v0.4 (Fase 4, checkpoint 004-C)

## Objetivos e interfaces

- Biblioteca Python pip-installable. API pública: `analyze_*` (Fase 2); `translate_analysis`, `translate_project`, `resume_project`, `validate_translation` e `export_translation` (Fase 3); `translate_image` / `translate_batch` (OCR + tradução + imagens traduzidas) e `mcp_translate_img.render.api` / `render.project` para a renderização isolada (Fase 4).
- CLI: `analyze`, `models`, `mt-models`, `translate`, `project` (inclusive `render`, `render-status` e `export --format`), `review`, `memory`, `render`, `visual` e `inpaint-models`. A forma `translate-img INPUT --to pt-BR --output OUTPUT` faz o pipeline completo (Fase 4).
- Servidor MCP separado que expõe ferramentas para analisar imagem, traduzir imagem e traduzir lote, usando caminhos acessíveis ao servidor ou recursos autorizados.
- UI gráfica/web somente após estabilidade do núcleo; não acoplar pipeline ao frontend.

## Pipeline

1. **Ingestão:** validar arquivo único, diretório ou ZIP; extrair para espaço temporário seguro; registrar ordem, hashes e metadados; preservar originais.
2. **Análise visual:** detectar caixas de texto e balões, classificar narrador/fala/pensamento/onomatopeia quando houver evidência, detectar direção de leitura e agrupar trechos do mesmo balão.
3. **OCR:** retornar texto, caixas, confiança, idioma provável por imagem/região, direção e proveniência.
4. **Tradução:** aplicar idioma de destino, glossário, contexto de páginas vizinhas e perfil de estilo; permitir motores intercambiáveis e mock determinístico para testes.
5. **Layout:** quebrar linhas segundo largura e formato do balão, estimar fontes, caixa e contraste. Não modificar o original caso o texto não caiba; sinalizar revisão.
6. **Remoção/composição:** gerar máscara limitada à tinta do texto original; repintar o fundo do balão ou inpainting delimitado; desenhar nova tipografia. Preservar bordas e ilustrações. Aceitar edição manual de regiões/máscaras.
7. **Qualidade:** detectar estouro, contraste ruim, OCR duvidoso, texto restante, alteração fora da máscara, erros de tradução e falta de regiões; gerar JSON e imagem comparativa.
8. **Exportação:** arquivos finais com nomes previsíveis e ZIP opcional; manifesto JSON contendo versões dos modelos, parâmetros, status e resultados por imagem.

## Estrutura implementada (v0.4.0)

```text
src/mcp_translate_img/
  api.py            # plan_job, translate_analysis/project, resume_project, validate/export
  bubbles.py        # contrato BubbleDetector (Fase 3) + associação geométrica
  cli_render.py     # render | visual | inpaint-models | project render/render-status/export/mode
  editor.py         # API do editor (004-A; 004-C: alternativas, classe, estrutura)
  coverage.py       # métricas de cobertura honestas (004-C)
  virtual.py        # emendas entre imagens consecutivas: plano, janela, travessia (004-C)
  workflow.py       # modos de trabalho automatic/assisted/professional e situação das unidades
  cli_translate.py  # mt-models | translate | project | review | memory
  analysis.py       # analyze_image / analyze_batch -> analysis.json (esquema 1.0)
  cli.py            # translate-img [legado] | analyze | models {prepare,status}
  config.py         # AppConfig + variáveis MCP_TRANSLATE_IMG_*
  diagnostics.py    # cópia com caixas numeradas (nunca altera o original)
  errors.py         # exceções com código de saída
  interfaces.py     # Protocols: TextDetector, OcrEngine, LanguageDetector, Translator...
  models.py         # dataclasses: TextRegion, TextGroup, LanguageGuess, OcrResult...
  validation.py     # fachada da Fase 1 (dry-run) sobre ingestion/
  ingestion/
    paths.py        # nomes seguros, colisões, links/junctions, confinamento
    images.py       # cabeçalho -> limite de pixels -> decodificação integral
    ingest.py       # ingest(): imagem | pasta | ZIP -> temporário isolado
  ocr/
    models.py       # catálogo com SHA-256, perfis, prepare_models, manifest.json
    rapid.py        # RapidOcrEngine (CPU, faixas para webtoon, deduplicação, read_line)
    second_pass.py  # segunda passagem seletiva e texto ausente (004-C)
    auto.py         # perfil "auto": segunda leitura coreana por evidência
  translation/
    base.py         # TranslationProvider (Protocol) + MockTranslationProvider
    packages.py     # catálogo de pacotes (SHA-256, licença, rank), rotas, instalação segura
    argos.py        # ArgosTranslationProvider: CTranslate2 + sentencepiece, pivô en
    analysis_input.py # validação rigorosa do analysis.json -> SourceUnit/PageInput
    glossary.py     # camadas, proteção ZXQn, artigos, validação
    style.py        # perfis de estilo (pt-BR-v9) e modo neutro
    engine.py       # translate_units: idioma, memória, glossário, estilo, revisão; híbrido
                    # (004-B; 004-C: encaminhamento e decisão por resolução)
    classify.py     # classe textual e preservação intencional (004-C)
    casing.py       # caixa de frase só na entrada do tradutor (004-B)
    checks.py       # verificações linguísticas conservadoras (sinalizam, não corrigem)
    residual.py     # idioma residual com posições (004-B)
    llm.py          # motor contextual local: llama-server em loopback, resposta validada (004-B)
    memory.py       # memória SQLite (approved/reviewed/machine), JSONL
    review.py       # review.json: correções, aprovação, merge/split/order, órfãs
    export.py       # texto, roteiro v9, relatório de revisão
    project.py      # obras: manifesto, chaves de validade, retomada, incremental,
                    # perfis de motor, fallback explícito, tempos por etapa (004-C)
    virtual_project.py # páginas virtuais: análise e tradução das janelas (004-C)
    pipeline.py     # translate_analysis (transacional), validate, export ZIP
  language/detect.py  # scripts Unicode + py3langid, "und", agregação
  layout/grouping.py  # heuristic_proximity_v1, ordem ltr/rtl, join_lines
  render/             # Fase 4 (extra [render]; IA opcional no extra [inpaint])
    constants.py    # métodos de limpeza, camadas, marcas (importável sem OpenCV)
    geometry.py     # validação geométrica, impressão digital com polígonos
    raster.py       # leitura fiel (modos, ICC, EXIF), PNG sem perdas, máscaras
    bubbles.py      # flood_v1 + FloodBubbleDetector (contrato da Fase 3)
    masks.py        # máscaras autorizada / remoção / composição; tinta por cor
    clean.py        # uniforme, degradê, suave, Telea/NS, IA com portão de qualidade
    inpaint.py      # InpaintingProvider (Protocol) + NoInpainting
    inpaint_models.py # catálogo MI-GAN (MIT), prepare explícito, MiganProvider (ONNX CPU)
    fonts.py        # FontManager: embutidas (OFL, SHA-256), usuário, sistema/CJK; cmap
    profile.py      # perfis visuais (config/render/*.yaml): neutral, pt-BR-v9
    typeset.py      # layout por métricas reais, contorno do balão, vertical, rotação
    page.py         # render_page: pipeline por unidade, composição, estados
    validate.py     # pixels fora das máscaras, alfa, releitura do PNG
    review.py       # visual-review.json versionado, marcas, obsolescência
    document.py     # render.json, chave de cache, gravação atômica
    api.py          # render_image, validate_render, componentes
    project.py      # render_project (retomada, isolamento), status, exportação
    virtual_render.py # partes virtuais por imagem, consistência do par (004-C)
scripts/benchmark_ocr.py, scripts/smoke_clean_install.py,
scripts/convert_opus_mt.py (conversão local OPUS-MT -> CTranslate2), scripts/eval_phase3.py,
scripts/eval_phase4.py (OCR + tradução + renderização reais), scripts/eval_spanish.py
assets/fonts/ (OFL), config/render/ (perfis visuais)
tests/ (unitários com motor falso; integração com OCR real: marcador "ocr")
```

Módulos planejados para as próximas fases (sem implementação antecipada):

- `mcp_server/` e a API REST assíncrona: Fase 5, [WEB_INTEGRATION.md](WEB_INTEGRATION.md);
- a interface gráfica: Fase 6;
- a implantação multiusuário: Fase 7, [MULTIUSER_REQUIREMENTS.md](MULTIUSER_REQUIREMENTS.md).

O núcleo continua independente de framework web. CLI, MCP, REST e interface
reutilizam o mesmo motor.

## Fase 4: fluxo de renderização

```text
translation.json (+ analysis.json) ──► integridade (SHA-256 da imagem)
  └─► validação geométrica ──► balões (flood_v1) ──► partição da área por unidade
        └─► por unidade: marcas/correções visuais ─► texto (v9: marcadores, caixa)
              ─► layout (métricas reais) ─► máscaras ─► limpeza ─► cores ─► desenho
  └─► sobreposições ─► composição ─► check_page (0 px fora das máscaras) ─► PNG + render.json
```

Detalhes em `docs/RENDERING.md`.

### Edição e exportação (checkpoint 004-A)

```text
editor (API) ─► review.json / visual-review.json  (revisão esperada, histórico, trava)
   └─► refresh ─► tradução da página (reaproveita a máquina) ─► translation.json
         └─► project render ─► render.json + PNG (key_components)
               └─► exportação: integrity.check_page (identidade + SHA-256 + atualidade)
                     └─► modo (automatic | assisted | professional) ─► pasta/ZIP/CBZ
                           (parcial só com --allow-partial: "-PARCIAL" + relatório)
```

O editor gráfico da Fase 6 usa só `mcp_translate_img.editor` ([EDITOR_REQUIREMENTS.md](EDITOR_REQUIREMENTS.md)).

## Fase 3: fluxo de tradução

1. **Entrada:** um `analysis.json` (`translate`) ou uma obra (`project`, que roda a análise da Fase 2 por página). `analysis_input` valida tudo antes de traduzir.
2. **Unidades:** cada grupo de texto vira uma `SourceUnit` (id `<página>/<grupo>`). A revisão (`review.json`) pode unir, dividir e reordenar grupos e trazer correções de OCR, idioma e tradução, aplicadas só se `expected_source` conferir.
3. **`translate_units`**, para cada unidade:
   - aplica a correção manual, que se for final pula a máquina;
   - pula a unidade vazia;
   - trata o idioma: `und` ou igual ao destino vai para revisão; frase curta herda o idioma da página;
   - procura a rota (sem rota, `failed`);
   - consulta a memória (aprovada e única é reutilizada);
   - protege o glossário (`ZXQn`) e traduz em lote por par, com uma unidade por vez se o lote falhar;
   - restaura o glossário e ajusta artigos;
   - aplica o estilo e valida o glossário;
   - verifica proporções e texto idêntico.
4. **Projeto:** o manifesto é regravado após cada página. As chaves de validade decidem entre reaproveitar ou refazer. Ver `docs/PROJECTS.md`.
5. **Saídas:** `translation.json` por página; texto, roteiro e relatório; ZIP só com resultados textuais.

Provedores e modelos: `docs/TRANSLATION_PROVIDERS.md`. Formatos: `docs/JSON_FORMATS.md`.

## Fase 2: fluxo de `analyze`

1. **Validação**, antes de qualquer gravação: entrada, pasta de saída (separada, fora da entrada, sem link) e opções (`--from`, `--reading-order`). O `--dry-run` termina aqui, sem importar o rapidocr, o onnxruntime ou o py3langid. Um teste em subprocesso confere isso.
2. **Motor**: `resolve_models` confere os modelos por SHA-256. Se faltar algo, falha com código 5 e indica o comando `models prepare`, antes de criar a pasta de saída. Uma instância de `RapidOcrEngine` serve o lote inteiro.
3. **Ingestão**: `ingest()` é um gerenciador de contexto. Os passos:
   - Varre a pasta ou o diretório central do ZIP, sem extrair. Valida nomes, tipos, criptografia, colisões e limites declarados.
   - Extrai cada membro em streaming para um nome gerado (`0001.png`), num `TemporaryDirectory` exclusivo, com `open("xb")` e contagem dos bytes reais (limite por arquivo e orçamento total).
   - Decodifica cada imagem por inteiro.

   Violação de segurança aborta a entrada toda. Imagem corrompida vira erro só daquela página. O temporário é removido em sucesso, erro ou `KeyboardInterrupt`.
4. **Por página**:
   - `load_rgb`: converte para RGB, compondo a transparência sobre branco, sem aplicar EXIF.
   - OCR: os quadriláteros do RapidOCR viram `TextRegion`, com bbox e polígono limitados à imagem.
   - `group_regions`: agrupa e define a ordem de leitura.
   - Idioma por grupo e agregado.
   - Alertas de revisão e diagnóstico opcional.
5. **Saída transacional** (`safe_output.py`, auditoria do PR #4):
   - **Trava:** `OutputLock` (`fcntl.flock` / `msvcrt.locking`), liberada se o processo morrer.
   - **Recuperação:** trocas interrompidas são concluídas ou desfeitas pelo diário, com propriedade comprovada por marcador e token, diário validado por inteiro e estado final verificado por SHA-256. Na dúvida, preserva e bloqueia (`OutputRecoveryError`).
   - **Preparo:** tudo é gerado em `mkdtemp(".mcp-translate-img-staging-*")` dentro da saída, no mesmo volume.
   - **Validação:** o JSON relido precisa ser igual ao resultado, e cada diagnóstico referenciado precisa existir, sem arquivos extras.
   - **Troca:** o backup exclusivo começa com o marcador e o `journal.json`, ambos com `fsync`. Os antigos são movidos para lá e os novos entram, com `analysis.json` por último. Qualquer exceção desfaz a troca.
   - **O que nunca acontece:**
     - links não são seguidos;
     - arquivos existentes não são abertos para escrita (hard links são inofensivos);
     - nada além de `analysis.json` (conferido pelo esquema) e `diagnostics/img-NNNN.png` é movido ou removido.
   - **Modelos:** usam a mesma troca atômica, com temporário `mkstemp`. A ingestão de ZIP também usa `mkdtemp` + remoção que não segue links.

Decisões detalhadas e limites: `docs/LIMITATIONS.md` e `reports/2026-12-20_fase-2.md`.

## Tecnologias (propostas; as marcadas com ✅ já estão em uso)

- Python 3.11+; `pyproject.toml` com build e CLI; Pillow, OpenCV.
- ✅ OCR local: RapidOCR 3.10 + ONNX Runtime 1.32 (CPU), atrás do Protocol `OcrEngine`; trocável. Não prometer cobertura perfeita de texto vertical/japonês/coreano.
- ✅ Detecção de idioma: scripts Unicode (ja/ko/zh) + py3langid (latim), por grupo e agregada; `und` quando incerto; `--from` manual.
- ✅ Tradução local: CTranslate2 4.9 + sentencepiece (extra `[translate]`) com pacotes OPUS-MT/Argos; Protocol `TranslationProvider`; mock determinístico; provedores remotos recusados (`is_remote`). Glossário e memória SQLite com opção de desativar.
- Renderização: Pillow/OpenCV; fontes configuráveis e licenciadas, respeitando sistema operacional; algoritmos avançados de inpainting como plugin posterior.
- MCP: SDK oficial `mcp`, integração separada da biblioteca; validar contratos e transporte compatível.
- ✅ Testes: pytest (unitários + marcador `ocr`), Ruff, mypy strict, CI GitHub Actions em Linux e Windows, instalação limpa do wheel.

## Modelos de dados mínimos

`ImageJob`: origem, formato, dimensões, idioma origem estimado, idioma destino, configuração.

`TextRegion`: id, polígono, texto original, idioma, confiança, ordem de leitura, tipo de região, id do balão.

`TranslationUnit`: region ids agrupados, original, tradução, regras aplicadas, notas, confiança.

`RenderResult`: destino, máscaras, regiões processadas, avisos, métricas, alterações fora da região.

## Segurança e qualidade

- Nunca enviar arte para nuvem por padrão; API remota deve exigir opt-in explícito.
- Limitar pixels, quantidade de arquivos e tamanho descompactado antes do processamento.
- Renderizar com fonte disponível e com licença; sem baixar fontes arbitrárias em execução.
- Guardar relatório reproduzível. Especificar quando idioma, posição ou fala são inferidos, não garantidos.
- ZIP de saída nunca deve incluir os arquivos originais sem escolha do usuário.
