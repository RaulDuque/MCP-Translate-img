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

## Fase 3 — Tradução, obras e revisão (v0.3.0)
- [x] Provedor mock e provedor real **offline** (CTranslate2 + OPUS-MT/Argos), pacotes com SHA-256, licença e preparo explícito; Argos e alternativas avaliados (`docs/TRANSLATION_PROVIDERS.md`).
- [x] Consumir o `analysis.json` da Fase 2 com validação rigorosa.
- [x] Glossários global e da obra; nomes preservados; consistência entre capítulos medida.
- [x] Perfil PT-BR v9 só para pt-BR; modo neutro para os demais.
- [x] Obras: imagem, pasta, ZIP, capítulos aninhados, ordem natural, seleção, manifesto, retomada, incremental, invalidação.
- [x] Memória de tradução local; revisão manual que preserva aprovadas; exportações e ZIP textual.
- [x] Seleção do OCR coreano (perfil `auto`).
- [x] Contratos de detecção de balões para a Fase 4. Os grupos continuam heurísticos e são corrigíveis na revisão.
- [x] Auditoria 003-C: estado lido após a trava, concorrência entre processos, memória SQLite endurecida, divisão de grupos com geometria própria e `render_ready`, integridade na retomada, glossários por par de idiomas e termos repetidos, licenças por modelo e bloqueio de licenças não declaradas no uso.
- [ ] Decisão do proprietário sobre alternativas en↔es com licença verificável (`docs/THIRD_PARTY_LICENSES.md`).
- [ ] Revisão do proprietário das formas inglesas do glossário de exemplo (hoje `verified: false`).
- [ ] Decisão do proprietário sobre os pacotes Argos sem licença declarada (en_es, ja, ko).
- [ ] Avaliação humana de qualidade em páginas reais (categoria B, local).

## Fase 4 — Remoção, tipografia e renderização
- [ ] Limpar texto sem apagar contornos do balão.
- [ ] Inserir texto conforme área útil; controle de fonte/tamanho/alinhamento.
- [ ] Sinalizar overflow e alterações fora da máscara; modo revisão.
- [ ] Teste comparativo com as imagens de referência sem prometer resultado pixel-perfect.

## Fase 5 — Lote, exportação e MCP
- [x] Processar todas as imagens de pasta/ZIP com erros isolados por página (antecipado na Fase 3, para texto).
- [x] Manifesto JSON e relatório por execução (Fase 3); ZIP de imagens traduzidas fica para depois da Fase 4.
- [ ] MCP com ferramentas documentadas e testes de integração.
- [ ] Exemplo de instalação via `pip install git+https://github.com/RaulDuque/MCP-Translate-img.git` após pacote pronto.

## Fase 6 — Interface e distribuição
- [ ] Interface gráfica com upload/seleção de destino, pré-visualização e correção manual.
- [ ] Versionamento semântico, release, guias de instalação Windows e outros sistemas.
- [ ] Benchmark de qualidade/tempo/memória em lote.

**Definição de pronto:** código + teste executado + documentação + relatório + commit/push confirmados + limitações registradas.
