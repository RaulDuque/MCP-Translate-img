# Roadmap e critérios de aceite

## Fase 1 — Fundação reproduzível
- [x] Inicializar projeto Python (src layout, pyproject.toml, README). Licença MIT aplicada na Fase 2 (titular: Andvarion Forge).
- [x] CLI `--help` funcionando no Windows, API Python mínima e testes de importação.
- [x] Definir modelos tipados e interfaces substituíveis, sem prometer tradução pronta.
- [x] Configuração de provedores e estilos, exemplo sem segredos.
- [x] Ruff e pytest funcionando; CI para Linux e Windows (resultado do CI: ver `reports/2026-12-20_fase-1.md`).
- [x] Primeiro relatório real e push confirmado.

## Fase 2 — Ingestão e análise (v0.2.0)
- [x] Imagem, pasta e ZIP com extração segura: streaming, bytes reais, limites, temporário isolado e limpeza.
- [x] Correções da auditoria da Fase 1, com regressão: nomes reservados, ADS, colisões Unicode e de capitalização, junctions no Python 3.11, limites de pasta, decodificação integral, contagem real no ZIP.
- [x] OCR CPU-first (RapidOCR + ONNX Runtime) com coordenadas, polígonos, confiança, baixa confiança e imagens sem texto.
- [x] Gerenciamento de modelos com SHA-256, manifesto e preparo explícito; OCR offline comprovado.
- [x] Detectar idioma com limiar de confiança, `und` e override manual (`--from`).
- [x] Agrupamento heurístico de linhas e ordem de leitura `ltr`/`rtl`; não é detecção de balões.
- [x] `analyze_image`/`analyze_batch`, `translate-img analyze` e JSON versionado com diagnóstico opcional.
- [x] Testes com amostras sintéticas próprias. Referências do proprietário testadas só localmente.
- [x] Licença MIT e inventário de licenças de terceiros e modelos.

## Fase 3 — Tradução e glossário
- [ ] Provedores mock e real configurável.
- [ ] Glossários preservam nomes próprios e substituições aprovadas.
- [ ] Perfis de estilo por idioma, incluindo PT-BR v9.
- [ ] Manter textos do mesmo balão no mesmo grupo sem fundir balões distintos. Hoje há só a heurística da Fase 2; falta detecção real de balões.
- [ ] Consumir o `analysis.json` da Fase 2 como entrada da tradução.

## Fase 4 — Remoção, tipografia e renderização
- [ ] Limpar texto sem apagar contornos do balão.
- [ ] Inserir texto conforme área útil; controle de fonte/tamanho/alinhamento.
- [ ] Sinalizar overflow e alterações fora da máscara; modo revisão.
- [ ] Teste comparativo com as imagens de referência sem prometer resultado pixel-perfect.

## Fase 5 — Lote, exportação e MCP
- [ ] Processar todas as imagens de pasta/ZIP com erros isolados por página.
- [ ] Manifesto JSON, ZIP exportado e relatório por execução.
- [ ] MCP com ferramentas documentadas e testes de integração.
- [ ] Exemplo de instalação via `pip install git+https://github.com/RaulDuque/MCP-Translate-img.git` após pacote pronto.

## Fase 6 — Interface e distribuição
- [ ] Interface gráfica com upload/seleção de destino, pré-visualização e correção manual.
- [ ] Versionamento semântico, release, guias de instalação Windows e outros sistemas.
- [ ] Benchmark de qualidade/tempo/memória em lote.

**Definição de pronto:** código + teste executado + documentação + relatório + commit/push confirmados + limitações registradas.
