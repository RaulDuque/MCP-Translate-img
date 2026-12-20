# Roadmap e critérios de aceite

## Fase 1 — Fundação reproduzível
- [x] Inicializar projeto Python (src layout, pyproject.toml, README). Licença: **pendente de decisão do proprietário**.
- [x] CLI `--help` funcionando no Windows, API Python mínima e testes de importação.
- [x] Definir modelos tipados e interfaces substituíveis, sem prometer tradução pronta.
- [x] Configuração de provedores e estilos, exemplo sem segredos.
- [x] Ruff e pytest funcionando; CI para Linux e Windows (resultado do CI: ver `reports/2026-12-20_fase-1.md`).
- [x] Primeiro relatório real e push confirmado.

## Fase 2 — Ingestão e análise
- [ ] Imagem, pasta e ZIP com extração segura.
- [ ] OCR CPU-first, coordenadas, confiança e ordem de leitura aproximada.
- [ ] Detectar idioma com limiar de confiança e override manual.
- [ ] Testes com amostras próprias autorizadas.

## Fase 3 — Tradução e glossário
- [ ] Provedores mock e real configurável.
- [ ] Glossários preservam nomes próprios e substituições aprovadas.
- [ ] Perfis de estilo por idioma, incluindo PT-BR v9.
- [ ] Manter textos do mesmo balão no mesmo grupo sem fundir balões distintos.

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
