# ORDEM OFICIAL 004 — MOTOR DE RECONSTRUÇÃO VISUAL E RENDERIZAÇÃO DE OBRAS COMPLETAS

**Projeto:** MCP Translate IMG
**Organização:** Andvarion Forge
**Direção técnica:** ChatGPT
**Desenvolvedor executor:** Claude Code
**Versão atual:** 0.3.0
**Versão pretendida:** 0.4.0

**Repositório:** https://github.com/RaulDuque/MCP-Translate-img
**Diretório local:** D:\Progr\Andvarion-Forge\Mcp-translate-img
**Issue oficial:** https://github.com/RaulDuque/MCP-Translate-img/issues/7

---

# 1. AUTORIZAÇÃO OFICIAL

A Fase 3 e o checkpoint 003-C foram aprovados pela direção técnica.

O proprietário autorizou o merge do PR #6, que já foi realizado pelo ChatGPT após a verificação dos seis jobs do CI do último commit.

Commit integrado à main: `58a9dfda7ee2dea43afd743c4bbe319de1b18c4d`

PR integrado: https://github.com/RaulDuque/MCP-Translate-img/pull/6

CI aprovado: https://github.com/RaulDuque/MCP-Translate-img/actions/runs/50800138786

A Fase 4 está oficialmente liberada.

# 2. DECISÕES DO PROPRIETÁRIO

- Reconstrução visual híbrida, combinando processamento convencional e inteligência artificial local.
- Modelos sem licença declarada somente poderão ser utilizados experimentalmente mediante autorização individual.
- Nenhum modelo de licença desconhecida está especificamente autorizado neste momento.
- Esses modelos não poderão integrar a distribuição oficial.
- Integração de modelos de espanhol com licença verificável autorizada.
- Glossário de exemplo permanece opcional e não verificado.
- Processamento local e offline como padrão.
- Nenhuma API paga.
- Nenhum envio de imagens ou textos privados para serviços externos.
- Nenhuma publicação de obras privadas.

# 3. PREPARAÇÃO DO REPOSITÓRIO

Antes de implementar:

1. Leia CLAUDE.md, README, arquitetura, roadmap, limitações e relatórios anteriores.
2. Verifique git status, branch e remotes.
3. Preserve todos os arquivos locais e privados.
4. Verifique antecipadamente o impacto da sincronização.
5. Sincronize a main.
6. Confirme o commit de merge.
7. Crie a branch `fase-4-renderizacao`.
8. Salve esta ordem em `docs/PROMPT_CLAUDE_04.md`.

Não execute comandos destrutivos, force push ou limpeza indiscriminada.

# 4. OBJETIVO PRINCIPAL

Implementar o pipeline completo de reconstrução visual:

Imagem original → OCR → tradução → detecção de balões → máscaras → limpeza → reconstrução do fundo → composição tipográfica → validação → imagem traduzida.

O sistema deverá funcionar para: imagem individual; pasta de imagens; arquivo ZIP; capítulo completo; obra com múltiplos capítulos; mangás; manhwas; manhuas; webtoons verticais; quadrinhos ocidentais; páginas coloridas e monocromáticas.

Preservar a hierarquia original e a ordem natural das páginas.

Não limitar a arquitetura a um idioma ou estilo de quadrinho.

# 5. ARQUITETURA MODULAR

Implemente componentes independentes e substituíveis para: BubbleDetector; TextMaskGenerator; BackgroundCleaner; InpaintingProvider; FontManager; TextLayoutEngine; ImageRenderer; RenderValidator; RenderProjectManager.

Os nomes são sugestões arquiteturais. Adapte-os às convenções existentes.

Separe contratos, implementações, configurações e testes.

Não concentre toda a lógica em um único arquivo.

O motor deverá ser reutilizável pela futura integração MCP, CLI, interface gráfica e projetos externos.

# 6. DETECÇÃO DE BALÕES

Implemente uma estratégia inicial baseada em processamento convencional de imagens.

Avalie OpenCV, Pillow, NumPy e alternativas compatíveis.

Detecte, quando possível: balões brancos; balões coloridos; balões circulares e ovais; balões retangulares; balões irregulares; balões de grito; balões de pensamento; caixas de narração; textos sem balão; balões conectados; textos sobrepostos à arte; onomatopeias.

Utilize contornos, componentes conectados, segmentação, características de cor e associação com regiões OCR.

Não confunda automaticamente caixas OCR com contornos de balões.

Cada balão deverá registrar: identificador estável; bounding box; contorno ou polígono; máscara; área interna utilizável; tipo estimado; regiões OCR associadas; unidades de tradução associadas; confiança; método de detecção; alertas.

Se a detecção for ambígua, sinalize para revisão.

Avalie modelos locais de segmentação como opção adicional, sem tornar modelos pesados obrigatórios.

# 7. VALIDAÇÃO GEOMÉTRICA

A auditoria da Fase 3 estabeleceu que render_ready não constitui garantia suficiente de segurança.

Antes de modificar qualquer imagem:

- Confirme o hash da imagem original.
- Confirme suas dimensões e orientação.
- Valide todos os identificadores e referências.
- Valide coordenadas, caixas e polígonos.
- Recuse valores não finitos.
- Detecte polígonos degenerados, inválidos ou fora da página.
- Verifique regiões duplicadas.
- Verifique interseções e conflitos entre unidades.
- Detecte máscaras vazias ou excessivas.
- Valide a correspondência entre imagem, análise e tradução.
- Verifique alterações geométricas desde a aprovação manual.

Amplie a identificação de alterações estruturais para incluir os polígonos, não apenas caixas e textos.

Não utilize dados obsoletos silenciosamente.

Unidades com geometria inválida não deverão modificar a imagem.

# 8. MÁSCARAS DE TEXTO

Implemente máscaras precisas dos pixels ocupados pelo texto original.

A máscara deverá considerar: letras; acentos; pontuação; contornos das letras; sombras; antialiasing; texto inclinado; texto vertical; texto com múltiplas cores.

Avalie limiarização adaptativa, componentes conectados, análise de contraste e operações morfológicas.

Evite utilizar o retângulo OCR inteiro como máscara definitiva.

Restrinja as máscaras à região autorizada.

Não remova contornos de balões, retículas ou desenhos próximos sem autorização explícita.

Permita visualizar e corrigir as máscaras manualmente.

Registre separadamente: máscara de remoção; área permitida para composição do novo texto; máscara final das modificações autorizadas.

# 9. LIMPEZA CONVENCIONAL

Implemente métodos leves para fundos simples: preenchimento uniforme; estimativa de cor local; reconstrução de gradientes simples; interpolação; inpainting convencional, quando apropriado.

Avalie os métodos Telea e Navier-Stokes do OpenCV.

Selecione o método conforme as características do fundo.

Preserve: contornos dos balões; linhas dos personagens; cores; texturas; retículas; transparência, quando existente.

Não aplique preenchimento branco indiscriminadamente.

Se o fundo não puder ser reconstruído com segurança, preserve o texto original e sinalize a região para revisão.

# 10. INPAINTING COM IA LOCAL

Implemente um contrato opcional para reconstrução de fundos complexos.

Avalie modelos locais adequados para: textos sobre desenhos; fundos coloridos; retículas; texturas; onomatopeias integradas à arte; gradientes complexos.

LaMa e outras alternativas podem ser avaliadas, mas não estão previamente aprovadas como dependências definitivas.

Para cada candidato, registre: origem oficial; licença do código; licença dos pesos; revisão; SHA-256; tamanho; requisitos de memória; compatibilidade Windows/Linux; desempenho CPU; suporte GPU opcional; qualidade em quadrinhos.

O funcionamento básico deverá permanecer disponível sem GPU e sem modelos de inpainting.

Não baixe modelos automaticamente.

Não use serviços externos como fallback.

Se não houver modelo adequado com licença verificável, entregue o processamento convencional funcional e documente a limitação.

Não apresente um provedor simulado como inteligência artificial funcional.

# 11. PRESERVAÇÃO DA ARTE ORIGINAL

Esta é uma exigência central.

Nenhum arquivo original poderá ser sobrescrito.

A imagem reconstruída deverá partir de uma cópia do raster original.

Fora da união das máscaras autorizadas de limpeza e composição, os pixels deverão permanecer idênticos no raster de trabalho e na exportação sem perdas.

Se um modelo de inpainting alterar áreas externas à máscara, descarte essas alterações durante a composição final.

Valide a diferença de pixels automaticamente.

Não redimensione, recorte, comprima com perdas ou altere globalmente a imagem sem solicitação.

Use PNG sem perdas como padrão.

Preserve dimensões, canais de cor e transparência sempre que suportados.

Documente diferenças decorrentes de conversão de formatos, orientação EXIF, perfis de cor e exportação JPEG opcional.

Não prometa reconstrução perfeita de detalhes originalmente ocultos pelo texto.

# 12. GERENCIAMENTO DE FONTES

Implemente FontManager.

Permita: fontes fornecidas pelo usuário; fontes locais instaladas; fontes distribuídas legalmente pelo projeto; configuração global; configuração por obra; configuração por tipo de balão; substituição de fontes sem glifos necessários.

Avalie fontes de licença aberta adequadas a quadrinhos, como Comic Neue, Bangers e famílias Noto, verificando as licenças individualmente.

Não utilize fontes proprietárias sem autorização.

Registre atribuições e licenças.

Verifique cobertura de caracteres: português e acentos; espanhol; inglês; japonês; coreano; chinês; outros alfabetos suportados.

Considere mecanismos de shaping, Unicode, escrita bidirecional e composição vertical.

Não declare suporte completo a uma escrita que não tenha sido testada.

# 13. MOTOR TIPOGRÁFICO

Implemente ajuste automático de texto à área interna do balão.

O motor deverá considerar: tamanho mínimo e máximo de fonte; quebras de linha; espaçamento entre linhas; espaçamento entre caracteres; margens internas; alinhamento; formato do balão; rotação; cor; contorno do texto; contraste; estilo de fala; direção de escrita.

Utilize medidas reais dos glifos, não apenas quantidade de caracteres.

Avalie diferentes distribuições de linhas e tamanhos de fonte.

Em balões circulares ou ovais, adapte a largura disponível de cada linha ao contorno interno.

Evite: texto cortado; texto fora do balão; sobreposição com outros textos; fontes excessivamente pequenas; quebras ilegíveis; palavras divididas inadequadamente; alterações automáticas de sentido.

Se a tradução não couber no tamanho mínimo configurado, marque overflow e solicite revisão.

Não resuma ou reescreva automaticamente uma tradução aprovada para fazê-la caber.

# 14. INTEGRAÇÃO COM O MANUAL PT-BR V9

Mantenha todas as regras já implementadas na Fase 3.

Para o perfil PT-BR v9: preserve o texto em minúsculas; preserve acentos; preserve a pontuação; preserve gagueiras e hífens; respeite os glossários aprovados; utilize informações de emoção e tipo de fala na escolha tipográfica.

As marcações de exportação textual não deverão aparecer literalmente nas imagens quando representarem metadados. Exemplos: `#texto#` pode indicar intensidade emocional; `&texto&` pode indicar narração.

Não remova símbolos que façam parte do conteúdo real.

As três linhas em branco do formato textual v9 não se aplicam à composição dos balões.

Permita um perfil visual neutro e configurações personalizadas.

Não altere traduções aprovadas sem autorização.

# 15. REVISÃO MANUAL

Estenda o sistema de revisão existente.

Permita corrigir: contorno do balão; associação entre balão e unidade; máscara de remoção; área disponível; posição do texto; tamanho da fonte; fonte; cor; rotação; espaçamento; quebras de linha; método de limpeza; método de inpainting.

Permita marcar regiões como: não traduzir; preservar original; aguardando revisão; aprovada; bloqueada para edição automática.

As correções visuais deverão ser persistentes, versionadas e vinculadas à identidade da imagem.

Uma nova execução não deverá apagar aprovações anteriores.

Se a imagem, geometria ou tradução mudar, preserve a correção antiga e sinalize incompatibilidade.

A interface gráfica definitiva pertence à Fase 6. Nesta fase, entregue contratos, arquivos de revisão, CLI e imagens diagnósticas suficientes para validar o funcionamento.

# 16. RENDERIZAÇÃO DE IMAGENS

Implemente renderização final por unidade e por página.

Utilize composição em camadas: 1. imagem original; 2. máscara de remoção; 3. fundo reconstruído; 4. camada de texto traduzido; 5. composição final.

Permita exportar opcionalmente: imagem original copiada; diagnóstico de OCR; diagnóstico de balões; máscaras; imagem limpa; camada de texto transparente; imagem traduzida; comparação antes/depois; relatório de revisão.

As camadas intermediárias deverão ser opcionais para evitar consumo excessivo de armazenamento.

Quando uma unidade não puder ser renderizada com segurança, preserve o original naquela região.

Não considere uma página totalmente concluída quando existirem unidades bloqueadas ou pendentes.

# 17. PROCESSAMENTO DE OBRAS COMPLETAS

Integre a reconstrução visual ao gerenciador de projetos da Fase 3.

Exemplo de entrada:

    Minha-Obra/
        Capítulo 001/
            001.png
            002.png
        Capítulo 002/
            001.png
        Capítulo 003/
            001.png

Exemplo de saída:

    Minha-Obra-PTBR/
        project.json
        chapters/
            Capítulo 001/
                001.png
                002.png
            Capítulo 002/
                001.png
            Capítulo 003/
                001.png

Adapte a estrutura ao manifesto existente.

Preserve: hierarquia; ordem natural; identificadores estáveis; nomes de páginas; capítulos; traduções aprovadas; revisões visuais; resultados anteriores íntegros.

Implemente: renderização por página; renderização por capítulo; renderização da obra inteira; retomada após interrupção; reprocessamento seletivo; processamento incremental; progresso por capítulo e página; isolamento de falhas; limites de recursos.

Uma falha em uma página não deverá invalidar toda a obra.

# 18. CACHE E INTEGRIDADE

A chave de validade da renderização deverá considerar: hash da imagem original; hash da análise; hash da tradução; revisões visuais; máscaras; geometria; configuração tipográfica; arquivos de fontes e seus hashes; modelo de inpainting; configuração de limpeza; versão do motor.

Detecte arquivos de saída adulterados, ausentes ou corrompidos.

Não reutilize resultados inválidos silenciosamente.

Utilize gravação transacional, arquivos temporários seguros e os mecanismos de recuperação das fases anteriores.

Adquira a trava antes de carregar estados que serão modificados.

Em caso de dúvida, preserve os dados.

# 19. API PÚBLICA E CLI

Implemente uma API reutilizável. Sugestões de operações: detect_bubbles; generate_text_masks; clean_image; layout_text; render_image; render_project; validate_render; export_rendered_project.

Adapte os nomes às convenções existentes.

Exemplos conceituais de CLI:

    translate-img render image.png --translation translation.json --output outputs/render
    translate-img project render Minha-Obra-PTBR
    translate-img project resume Minha-Obra-PTBR
    translate-img project export Minha-Obra-PTBR --format images
    translate-img project export Minha-Obra-PTBR --format zip
    translate-img render image.png --translation translation.json --dry-run

Preserve compatibilidade com os comandos anteriores.

O dry-run não deverá escrever arquivos, baixar modelos ou executar renderização.

Documente os comandos efetivamente implementados.

# 20. FORMATOS DE DADOS

Crie um esquema JSON versionado para resultados de renderização. Sugestão: render.json.

Registre: identidade da imagem; dimensões; hashes; identidade das unidades; balões; geometria; máscaras e referências; métodos de limpeza; configuração tipográfica; texto utilizado; status; alertas; métricas; versões dos componentes; tempo de execução; identidade do arquivo final.

Não inclua caminhos absolutos privados em relatórios compartilháveis.

Defina migração ou rejeição segura de esquemas incompatíveis.

# 21. CONTROLE DE QUALIDADE VISUAL

Implemente validações automáticas para detectar: alterações fora das máscaras autorizadas; texto cortado; overflow; sobreposição; texto fora do balão; glifos ausentes; contraste insuficiente; máscaras inválidas; perda de transparência; dimensões alteradas; unidades não renderizadas; arquivos finais corrompidos.

Quando apropriado, avalie OCR da imagem final como diagnóstico complementar.

Não trate OCR final como prova absoluta de qualidade visual.

Registre estados distintos para sucesso, revisão necessária, falha e preservação do original.

# 22. EXPORTAÇÃO PROFISSIONAL

Permita exportar: imagens individuais; capítulos completos; ZIP por capítulo; ZIP da obra inteira; relatórios textuais; relatórios JSON; diagnósticos opcionais.

Avalie CBZ como formato opcional compatível com leitores de quadrinhos.

Não inclua automaticamente: imagens originais privadas; bancos SQLite; arquivos de configuração sensíveis; caminhos locais; credenciais; modelos de IA.

Valide todos os nomes internos dos arquivos compactados.

Não sobrescreva exportações anteriores sem autorização.

# 23. INTEGRAÇÃO DO ESPANHOL

O proprietário autorizou modelos com licença verificável.

Avalie Helsinki-NLP/opus-mt-tc-big-en-es e alternativas. Avalie também o sentido es→en.

Confirme individualmente: licença dos pesos; licença dos arquivos originais; atribuição; revisão; SHA-256; compatibilidade com CTranslate2; qualidade; consumo de memória; tamanho.

Integre rotas espanhol↔português quando tecnicamente viáveis, documentando eventual passagem pelo inglês.

Mantenha bloqueados os pacotes sem licença declarada até autorização individual.

Não interprete autorização experimental como licença jurídica.

Não atrase todo o motor visual caso a integração do espanhol encontre um bloqueio de licenciamento. Registre a pendência.

# 24. SEGURANÇA

Reutilize e amplie as proteções existentes.

Audite: path traversal; symlinks; junctions; reparse points; hard links; colisões Unicode; nomes reservados do Windows; ZIP bombs; imagens excessivamente grandes; máscaras excessivas; arquivos de fontes inválidos; modelos adulterados; JSON malformado; concorrência; recuperação após interrupção; preservação de arquivos desconhecidos.

Não execute código remoto proveniente de modelos.

Evite formatos de serialização executáveis quando existirem alternativas seguras.

Mantenha documentadas as limitações TOCTOU, SQLite, ambientes multiusuário e quedas de energia.

# 25. CONJUNTO DE AVALIAÇÃO

Utilize os dois conjuntos autorizados anteriormente.

Conjunto A: imagens sintéticas; obras próprias autorizadas; obras em domínio público; materiais com licença compatível.

Conjunto B: imagens privadas fornecidas pelo proprietário; obras privadas; capítulos reais disponibilizados localmente.

Não publique o conjunto B.

Registre procedência e licenças do conjunto A.

Se disponíveis, utilize as referências: `reference/image-english.png`; `reference/image-portugues.png`.

Avalie a tradução esperada da fala "NAH, I'D WIN." para "não, eu ganharia.".

A comparação deverá considerar conteúdo, limpeza, posicionamento, legibilidade e preservação da arte.

Não exija igualdade visual absoluta com uma referência que possa utilizar fonte ou edição manual diferente.

Se as referências estiverem ausentes, documente a ausência e utilize imagens sintéticas equivalentes. Não invente resultados.

# 26. TESTES OBRIGATÓRIOS

Crie testes unitários, de integração, regressão e avaliação visual.

Inclua cenários de: balão branco; balão colorido; balão oval; balão irregular; balão de grito; narração; texto vertical; texto inclinado; texto sobre retícula; texto sobre desenho; texto longo; tradução que não cabe; fontes sem glifos; português com acentos; japonês, coreano e chinês; transparência; webtoon longo; máscaras inválidas; polígonos adulterados; imagem modificada após análise; arquivos finais adulterados; interrupção e retomada; aprovações manuais preservadas; processamento concorrente; ZIP e capítulos aninhados.

Execute um cenário de gerenciamento com pelo menos 100 páginas distribuídas em cinco capítulos.

Execute também um cenário real de ponta a ponta com OCR, tradução e renderização, em múltiplos capítulos.

Separe claramente resultados reais de resultados simulados.

# 27. CRITÉRIOS DE ACEITAÇÃO

A Fase 4 somente poderá ser considerada entregue quando:

1. Existir renderização real funcional em CPU.
2. Uma imagem simples puder ser traduzida de ponta a ponta.
3. Os arquivos originais permanecerem intactos.
4. Os pixels fora das máscaras autorizadas permanecerem intactos na saída sem perdas.
5. A saída preservar dimensões e organização.
6. O texto não ultrapassar silenciosamente a área disponível.
7. Geometrias inválidas forem bloqueadas.
8. Falhas não destruírem resultados anteriores.
9. Obras completas puderem ser processadas e retomadas.
10. A revisão manual for preservada.
11. Modelos e fontes tiverem licenciamento documentado.
12. O CI estiver aprovado em Windows e Linux.

Fundos complexos que não puderem ser reconstruídos com segurança deverão permanecer como pendência explícita.

Não declare qualidade profissional universal com base apenas em imagens sintéticas.

# 28. MÉTRICAS E EVIDÊNCIAS

Registre: precisão da detecção de balões; IoU das máscaras quando houver referência anotada; alterações fora das máscaras; taxa de overflow; taxa de unidades renderizadas; taxa de unidades encaminhadas à revisão; tempo por página; consumo de RAM; consumo de VRAM, quando aplicável; tamanho dos modelos; tamanho das saídas; desempenho da retomada; avaliação de legibilidade.

Produza comparações antes/depois utilizando apenas imagens autorizadas para publicação.

Não invente métricas.

Não confunda avaliação automática com avaliação humana.

# 29. CHECKPOINTS DE DESENVOLVIMENTO

- **4.1 — Geometria e detecção de balões:** contratos, validação, detecção convencional e diagnósticos.
- **4.2 — Máscaras e limpeza:** remoção precisa do texto, reconstrução convencional e preservação da arte.
- **4.3 — Inpainting local:** avaliação de modelos, licenciamento, provedor opcional e testes reais quando viáveis.
- **4.4 — Fontes e tipografia:** FontManager, composição, ajuste de texto e perfil visual v9.
- **4.5 — Renderização final:** camadas, composição, validação e revisão visual.
- **4.6 — Obras completas:** manifesto, cache, retomada, renderização em lote e exportações.
- **4.7 — Espanhol e integração:** modelos licenciados, rotas de tradução e compatibilidade.
- **4.8 — Avaliação e entrega:** testes completos, métricas, documentação, CI e versão 0.4.0.

Faça commits e push após checkpoints significativos. Atualize a Issue #7.

# 30. DOCUMENTAÇÃO

Atualize: README.md; CLAUDE.md; docs/ARCHITECTURE.md; docs/ROADMAP.md; docs/LIMITATIONS.md; docs/THIRD_PARTY_LICENSES.md; docs/PROJECTS.md; docs/JSON_FORMATS.md; docs/BUBBLE_DETECTION.md.

Crie, conforme necessário: docs/RENDERING.md; docs/TEXT_MASKING.md; docs/INPAINTING.md; docs/FONTS.md; docs/TYPESETTING.md; docs/VISUAL_REVIEW.md; docs/IMAGE_EXPORT.md; docs/QUALITY_CONTROL.md.

Documente instalação básica e dependências opcionais. Não torne GPU obrigatória.

# 31. ENTREGA FINAL

Ao concluir:

1. Execute Ruff.
2. Execute verificação de formatação.
3. Execute mypy strict.
4. Execute pytest.
5. Confirme instalação limpa do wheel.
6. Confirme CI Windows/Linux.
7. Execute o pipeline real offline.
8. Demonstre renderização de múltiplos capítulos.
9. Demonstre preservação dos originais.
10. Demonstre retomada.
11. Registre comparações visuais autorizadas.
12. Atualize a versão para 0.4.0.
13. Crie `reports/YYYY-MM-DD_fase-4.md`.
14. Faça commit e push.
15. Atualize a Issue #7.
16. Abra um Pull Request para revisão técnica.

O relatório deverá apresentar: resumo executivo; arquitetura implementada; decisões técnicas; dependências; licenças; commits; links; resultados dos testes; métricas reais; evidências visuais; limitações; riscos; pendências; próximos passos.

# 32. RESTRIÇÕES FINAIS

Não faça merge do PR da Fase 4.

Não inicie a Fase 5.

Não implemente a interface gráfica definitiva.

Não publique materiais privados.

Não declare funcionalidades que não foram testadas.

Não esconda erros ou limitações.

Não sacrifique a arte original para produzir uma imagem aparentemente traduzida.

A prioridade é construir um motor de tradução visual confiável, modular, gratuito, local e reutilizável por profissionais e outros projetos.

**A Fase 4 está oficialmente autorizada. Inicie a execução da Ordem Oficial 004.**
