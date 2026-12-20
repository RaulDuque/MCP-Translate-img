# Arquitetura — proposta técnica v0.1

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

## Estrutura planejada

```text
src/mcp_translate_img/
  __init__.py
  api.py
  cli.py
  config.py
  models.py
  ingestion/
  detection/
  ocr/
  language/
  translation/
  layout/
  rendering/
  quality/
  export/
  mcp_server/
tests/
config/styles/
reference/
reports/
docs/
.github/workflows/
```

## Tecnologias propostas (validar versões antes de instalar)

- Python 3.11+; `pyproject.toml` com build e CLI; Pillow, OpenCV.
- OCR local: protótipo RapidOCR/ONNX Runtime; trocar por outro motor via interface. Não prometer cobertura perfeita de texto vertical/japonês/coreano.
- Detecção de idioma: usar saída OCR e heurística por região; permitir seleção manual quando confiança baixa.
- Tradução: interface `Translator`, implementação mock e provedores opt-in de tradução online/local; glossário e cache com opção de desativar.
- Renderização: Pillow/OpenCV; fontes configuráveis e licenciadas, respeitando sistema operacional; algoritmos avançados de inpainting como plugin posterior.
- MCP: SDK oficial `mcp`, integração separada da biblioteca; validar contratos e transporte compatível.
- Testes: pytest, Ruff, mypy opcional, CI GitHub Actions para Python e Windows.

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
