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

## Fase 4 — Reconstrução visual e renderização (v0.4.0)
- [x] Detecção de balões convencional (`flood_v1`) no contrato da Fase 3; texto fora de balão sinalizado.
- [x] Validação geométrica antes de qualquer alteração; unidades inválidas não modificam a imagem.
- [x] Máscaras por pixel (autorizada, remoção, composição); contornos e retícula preservados.
- [x] Limpeza convencional (uniforme, degradê, Telea/NS) e preservação em fundo inseguro.
- [x] Inpainting por IA local opcional (MI-GAN, MIT), com portão de qualidade e revisão obrigatória.
- [x] FontManager (embutidas OFL, usuário, sistema/CJK), perfis `neutral` e `pt-BR-v9`.
- [x] Tipografia com métricas reais, contorno do balão, rotação e vertical; *overflow* sinalizado sem reescrever o texto.
- [x] Verificação de pixels fora das máscaras em cada página; PNG sem perdas; alfa e ICC preservados.
- [x] Revisão visual persistente e versionada; marcas `approved`, `pending`, `preserve_original`, `do_not_translate` e `locked`.
- [x] Obras: `chapters/`, retomada, seleção, chave de cache completa, isolamento de falhas, saída adulterada detectada.
- [x] Exportação de imagens: pasta, ZIP ou CBZ, sem originais nem dados internos.
- [x] Espanhol: en↔es e es↔pt com licença verificada (OPUS-MT tc-big, conversão local).
- [x] `translate_image`/`translate_batch` e a CLI principal: pipeline completo.
- [ ] Comparação com as referências reais (ausentes nesta máquina; usado equivalente sintético; L29).
- [ ] Avaliação humana em páginas reais (Conjunto B, local e privado).
- [ ] Interface gráfica de revisão visual (Fase 6).

### Checkpoint 004-A (auditoria final e preparação do editor)
- [x] API de edição (`mcp_translate_img.editor`): camadas de texto separadas, revisão esperada (concorrência), histórico e restauração, aprovações linguística e visual independentes, prévia em memória, retradução seletiva.
- [x] Modos de trabalho `automatic`, `assisted` (padrão) e `professional`, gravados no projeto.
- [x] Exportação só de renderizações íntegras **e atuais**; exportação parcial explícita (`-PARCIAL` + relatório).
- [x] Verificações linguísticas conservadoras (negação, números, unidades, nomes, interrogação, links, lixo, omissão, trecho não traduzido, fragmentos).
- [x] Sinais de confiabilidade da origem (arte/SFX lida pelo OCR): não desenhada sem decisão humana.
- [x] Avaliação em obra real privada (Conjunto B, local; só métricas agregadas no repositório).

### Checkpoint 004-B (qualidade linguística, cobertura visual e tradução contextual)
- [x] Integridade: aprovação vinculada ao conteúdo, tradução revisada obsoleta, modo profissional, componentes não verificáveis, leituras consistentes e lotes sem aborto.
- [x] Caixa alta normalizada na entrada do tradutor (causa da omissão vista pelo proprietário).
- [x] Idioma residual com posições e verificações ampliadas (pessoa, gênero, repetição, frase incompleta, adição, mistura de escritas).
- [x] Motor contextual local opcional (llama.cpp), modos `full` e `hybrid`, com resposta validada e contexto limitado ao capítulo.
- [x] Contêiner compartilhado, composição que evita arte e texto alheio, limpeza suave e halo do JPEG em fundo liso.
- [x] União virtual de imagens consecutivas: feita em 004-C (`docs/VIRTUAL_PAGES.md`).
- [x] Segunda passagem de OCR: feita em 004-C (`docs/ADVANCED_OCR.md`). A meta de 90% está no relatório da Fase 4.

### Checkpoint 004-C (cobertura, motores, memória e preparação das fases 5 a 7)
- [x] Auditoria de privacidade do servidor local e endurecimento (§4, §17-§19).
- [x] Classificação textual e preservação intencional, separadas de falha (§5, §6).
- [x] Segunda passagem seletiva de OCR (§7-§9).
- [x] União virtual de duas imagens consecutivas (§10-§13).
- [x] Validação dos três motores no mesmo conjunto: critério de adoção do híbrido, fallback explícito e perfis de hardware (§14-§16, §31).
- [x] Eixo comum das linhas (L57) e pico de memória da renderização (§20, §21).
- [x] Métricas de cobertura honestas, mantendo a histórica (§23, §24).
- [x] Meta de 90%: por decisão do proprietário, vale para a tradução sem SFX: 95,9% na obra privada. Visual relatada: 77,4% (o usuário ajusta no editor).

### Finalização (F4-01 a F4-13, plano em [proximos-passos/FASE_4.md](proximos-passos/FASE_4.md))
- [x] F4-01: Conjunto D, com imagens variadas e sintéticas com gabarito (4 formatos, 6 balões, 6 fundos, 7 estilos, 6 degradações, 6 idiomas). Corrigiu 2 defeitos do OCR.
- [x] F4-02: quadrinho real de licença livre (*Pepper&Carrot*, CC-BY 4.0), fora do Git, com chrF contra a tradução humana.
- [x] F4-03: leitura-lixo não esconde balão; alerta `possible_missed_text`.
- [x] F4-04: texto claro sobre escuro e texto colorido no mesmo nível do texto escuro.
- [ ] F4-05: balões brancos sem contorno corrigidos; falta arte pintada e balão translúcido.
- [ ] F4-06: área sobre o fundo liso para texto fora de balão; a hifenização depende de D-04.
- [ ] F4-07: fila "confirmar leitura" no editor (Fase 6, D-02).
- [ ] F4-08: interjeições e onomatopeias no glossário de SFX; faltam nomes próprios (L88).
- [x] F4-09: auditoria de generalidade.
- [x] F4-10: desempenho em computador modesto (2 núcleos: 8,3 s/página; 4 núcleos: 4,5 s/página; ~0,7 GB).
- [ ] F4-11: referências visuais (D-03).
- [x] F4-12: avaliação humana feita pelo proprietário (2026-12-26): tradução aprovada, com observações (L92, L93).
- [x] F4-13: fechamento (relatório `reports/2026-12-26_fase-4-final.md`). A tag v0.4.x depende de D-05.

Estado das fases (004-C §26): fases 1 a 4 concluídas, com melhorias evolutivas (a Fase 4 fechou em 2026-12-26 com os critérios de conclusão atendidos; F4-05 a F4-08 e F4-11 seguem como melhorias, e a tag depende de D-05); as fases 5 a 7 estão planejadas e **não** foram implementadas antecipadamente.

## Fase 5 — MCP Server, API REST e integração externa (planejada e autorizada)
Outros projetos devem poder usar o motor sem a interface gráfica. Os contratos estão em [WEB_INTEGRATION.md](WEB_INTEGRATION.md).
- [x] Processar todas as imagens de pasta/ZIP com erros isolados por página (antecipado na Fase 3, para texto).
- [x] Manifesto JSON e relatório por execução (Fase 3); ZIP/CBZ de imagens traduzidas (Fase 4).
- [ ] MCP com ferramentas documentadas e testes de integração.
- [ ] API REST assíncrona (tarefas, progresso, cancelamento, retomada, resultados, edição, exportação, exclusão), sobre o mesmo núcleo.
- [ ] Paralelismo entre páginas na renderização (L36), com limite configurável.
- [ ] Exemplo de instalação via `pip install git+https://github.com/RaulDuque/MCP-Translate-img.git` após pacote pronto.

## Fase 6 — Interface gráfica e editor profissional (em andamento)
Iniciada antes da Fase 5 por decisão do proprietário (2026-12-25). Tecnologia: pywebview + painel local; `.exe` pelo PyInstaller ([GUI.md](GUI.md)).
- [x] Primeira entrega: programa em janela e `.exe`; novo projeto, tarefas com progresso e cancelamento, projeto (métricas, modo, renderizar, exportar, lado a lado), modelos com confirmação, editor com caixas sobre os balões.
- [x] Requisitos atendidos nesta entrega: E1, E2, E3, E5, E7, E10 (só ver o histórico; restaurar continua na API), E11, E12, E14, E15, E16, E17.
- [x] Segunda entrega: E8 (aparência: fonte, tamanho, cor, contorno, posição arrastando, quebras), E9 (área, balão e máscaras desenhados), E4 (prévia em memória, sem gravar), E6 (aprovação visual e filtro "visual pendente"), E10 completo (restaurar versão) e E13 (buscar e substituir com prévia).
- [x] Terceira entrega (2026-12-26): não traduzir, excluir balão, criar balão (OCR da área ou texto escrito), menu do botão direito, prévia ao digitar, filtros com contagem e seleção múltipla com ações em lote, concluir página, cortar faixa, forçar tradução, mover e redimensionar a caixa do texto (na original e na traduzida), sugestões de acento e aprovação de "OCR suspeito".
- [ ] Ainda faltam: união e separação de unidades, páginas virtuais no editor.
- [ ] Assinatura digital e instalador do `.exe`.

## Fase 7 — Distribuição e implantação web multiusuário (planejada e autorizada)
Uso do motor em servidores, sites e aplicações públicas ou privadas. Os requisitos estão em [MULTIUSER_REQUIREMENTS.md](MULTIUSER_REQUIREMENTS.md). O projeto **não** está pronto para exposição pública na internet.
- [ ] Autenticação, autorização e isolamento por usuário e por projeto.
- [ ] Filas, workers e limites (concorrência, upload, armazenamento, RAM e VRAM).
- [ ] Docker para CPU e GPU, gerenciamento administrativo de modelos e recuperação após falhas.
- [ ] Versionamento semântico, release e guias de instalação.
- [ ] Benchmark de qualidade, tempo e memória em lote.

**Definição de pronto:** código + teste executado + documentação + relatório + commit/push confirmados + limitações registradas.
