# Arquitetura — v0.2 (Fase 2)

## Objetivos e interfaces

- Biblioteca Python pip-installable e API pública `translate_image` / `translate_batch`.
- CLI com `translate-img INPUT --to pt-BR --output OUTPUT [--style pt-BR-v9]` (contrato proposto, ainda não implementado).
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

## Estrutura implementada (v0.2.0)

```text
src/mcp_translate_img/
  api.py            # plan_job / translate_* (tradução: Fase 3)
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
    rapid.py        # RapidOcrEngine (CPU, faixas para webtoon, deduplicação)
  language/detect.py  # scripts Unicode + py3langid, "und", agregação
  layout/grouping.py  # heuristic_proximity_v1, ordem ltr/rtl, join_lines
scripts/benchmark_ocr.py, scripts/smoke_clean_install.py
tests/ (unitários com motor falso; integração com OCR real: marcador "ocr")
```

Módulos planejados para as próximas fases: `detection/` (balões), `translation/`, `rendering/`, `quality/`, `export/` e `mcp_server/`.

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
- Tradução: interface `Translator`, implementação mock e provedores opt-in de tradução online/local; glossário e cache com opção de desativar.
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
