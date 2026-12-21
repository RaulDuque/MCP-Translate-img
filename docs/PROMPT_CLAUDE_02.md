# ORDEM OFICIAL 002 — AUTORIZAÇÃO DE EXECUÇÃO

**Projeto:** MCP Translate IMG
**Organização:** Andvarion Forge
**Direção técnica:** ChatGPT
**Executor:** Claude Code
**Versão pretendida:** 0.2.0

## Autorizações do proprietário

- Licença MIT: autorizada.
- RapidOCR: autorizado.
- ONNX Runtime: autorizado.
- Download dos modelos necessários: autorizado.
- Fase 2: autorizada.

O diretor técnico já realizou o merge do PR #2 diretamente no GitHub.

Commit do merge:
`6417c082010e66cd7712eebe95b8cd62f1d0fdb5`

A tarefa oficial da Fase 2 está registrada em:
https://github.com/RaulDuque/MCP-Translate-img/issues/3

## 1. Sincronização

Verifique o estado local antes de realizar qualquer alteração.

Sincronize a branch main com o GitHub e crie a branch `fase-2-ocr`.

Preserve todos os arquivos locais do proprietário.

Não faça force push.

## 2. Licenciamento

Adicione o arquivo LICENSE com o texto oficial da licença MIT.

Confirme o titular dos direitos autorais e atualize os metadados do pyproject.toml, README e documentação.

Verifique separadamente as licenças das dependências e dos modelos de IA. A licença MIT do projeto não substitui as licenças de terceiros.

## 3. Correções solicitadas pela direção técnica

A auditoria da Fase 1 identificou pontos que devem ser tratados:

- Nomes reservados do Windows.
- Alternate Data Streams.
- Colisões entre caminhos normalizados.
- Colisões Unicode e diferenças de capitalização.
- Junctions no Windows com Python 3.11.
- Limites individuais e totais para diretórios.
- Validação integral da decodificação das imagens.
- Contagem real dos bytes durante extração de ZIP.

Implemente testes de regressão para todos esses pontos.

## 4. Ingestão segura

Implemente processamento funcional de imagens individuais, diretórios e arquivos ZIP.

Utilize diretórios temporários isolados, extração em streaming, limites de segurança e limpeza automática após erros ou cancelamentos.

Nunca modifique os arquivos originais.

## 5. Motor OCR

Implemente RapidOCR com ONNX Runtime utilizando CPU.

Mantenha o motor modular e substituível.

Utilize dependências opcionais, preferencialmente `pip install -e ".[ocr]"`.

Implemente:

- Detecção de regiões textuais.
- Reconhecimento de caracteres.
- Coordenadas e polígonos.
- Confiança do reconhecimento.
- Identificação de regiões duvidosas.
- Detecção de imagens sem texto.
- Reutilização do motor em lotes.
- Agrupamento heurístico de linhas do mesmo balão.
- Ordem de leitura ocidental e oriental configurável.

Não confunda regiões textuais com detecção definitiva de balões.

Avalie inglês, português, japonês, coreano e chinês. Documente quais idiomas foram efetivamente testados e quais ainda possuem limitações.

## 6. Gerenciamento de modelos

O download dos modelos está autorizado.

Não envie modelos ao GitHub.

Registre origem, versão, licença, tamanho e checksum dos modelos quando disponível.

Implemente preparação explícita dos modelos e demonstre funcionamento offline após a instalação.

Nenhuma imagem do usuário deverá ser enviada para serviços externos.

## 7. Detecção de idioma

Implemente detecção local de idioma.

Permita seleção manual com `--from`.

Utilize `und` quando não houver confiança suficiente.

Não force classificações para textos curtos ou ambíguos.

Permita idiomas diferentes na mesma imagem.

## 8. API e CLI

Implemente `analyze_image` e `analyze_batch`.

Disponibilize comandos semelhantes a:

`translate-img analyze reference/image-english.png --output outputs/analysis`

`translate-img analyze chapter.zip --output outputs/chapter-analysis --from en`

Preserve a compatibilidade com os comandos anteriores.

O dry-run deve continuar sem criar arquivos ou carregar modelos.

## 9. Exportação

Gere JSON versionado com:

- Identificador e dimensões da imagem.
- Hash SHA-256.
- Idioma e confiança.
- Texto original reconhecido.
- Coordenadas e polígonos.
- Ordem de leitura.
- Agrupamento de regiões.
- Alertas de revisão.
- Motor e versão do modelo.
- Tempo de processamento.
- Erros individuais.

Implemente, se viável, uma imagem opcional de diagnóstico com caixas numeradas, sem modificar o original.

## 10. Referências visuais

As imagens de referência podem ainda não estar disponíveis.

Isso não bloqueia o desenvolvimento.

Utilize imagens sintéticas próprias nos testes automatizados.

Quando as referências reais estiverem disponíveis, execute testes complementares localmente.

Não publique as imagens nem os atalhos do Discord.

## 11. Testes obrigatórios

Execute testes unitários, testes de integração com OCR real e testes de instalação limpa.

Avalie texto pequeno, inclinado, acentuado, múltiplos balões, imagens sem texto, imagens corrompidas, arquivos ZIP maliciosos e processamento em lote.

Registre métricas reais de reconhecimento, tempo e memória quando mensuráveis.

Mantenha Ruff, mypy strict, pytest e CI Windows/Linux funcionando.

## 12. Documentação e publicação

Salve esta ordem em `docs/PROMPT_CLAUDE_02.md`.

Atualize README, ARCHITECTURE, ROADMAP e LIMITATIONS.

Crie o relatório completo `reports/YYYY-MM-DD_fase-2.md`.

Realize commits e push em checkpoints significativos.

Atualize a Issue #3.

Ao finalizar, abra um Pull Request para revisão técnica.

Informe:

- Funcionalidades implementadas.
- Arquivos modificados.
- Dependências e versões.
- Resultados reais dos testes.
- Métricas de OCR.
- Hashes dos commits.
- Link do Pull Request.
- Link do CI.
- Caminho do relatório.
- Limitações e riscos.
- Proposta para a Fase 3.

## Restrições finais

Não utilize APIs pagas.

Não implemente tradução definitiva nesta fase.

Não implemente renderização definitiva nesta fase.

Não faça merge do novo PR sem autorização.

Não inicie a Fase 3 antes da revisão técnica.

Trabalhe com autonomia nas decisões técnicas reversíveis.

A direção técnica autoriza o início imediato da Fase 2.

---

# Anexo — especificação técnica da Fase 2

Texto anterior à autorização ("Ordem de desenvolvimento 002"). Detalha os requisitos técnicos. Em caso de divergência, prevalece a ordem oficial acima.

## Ordem de desenvolvimento 002 — Fase 2

**Projeto:** MCP Translate IMG  
**Organização:** Andvarion Forge  
**Direção técnica:** ChatGPT  
**Desenvolvedor executor:** Claude Code  
**Versão pretendida:** 0.2.0

### 1. Parecer da direção técnica

A revisão do PR #2 confirmou a estrutura modular, os arquivos de implementação e os cinco jobs bem-sucedidos no GitHub Actions.

A Fase 1 recebeu parecer técnico favorável, com ressalvas de segurança que deverão ser resolvidas na Fase 2.

Não faça merge sem autorização do proprietário. Após a autorização, sincronize a main e crie a branch `fase-2-ocr`.

A licença MIT é recomendada, mas não deve ser aplicada sem autorização expressa do proprietário.

### 2. Objetivo principal

Implementar um motor funcional de ingestão segura de imagens, reconhecimento óptico de caracteres e detecção de idioma.

Nesta fase, o programa deverá analisar imagens reais e produzir resultados estruturados em JSON. Não implemente tradução, inpainting ou renderização definitiva.

### 3. Tecnologias autorizadas tecnicamente

- Python.
- RapidOCR.
- ONNX Runtime com execução por CPU.
- Pillow.
- OpenCV, quando necessário.
- Biblioteca local de identificação de idiomas, selecionada mediante avaliação técnica.

Verifique compatibilidade das versões, licenças, modelos e dependências antes de instalar.

Use dependências opcionais, preferencialmente um extra `ocr`, para não obrigar todos os projetos consumidores a instalar modelos de IA.

Não utilize APIs pagas.

### 4. Segurança da ingestão

Implemente a extração segura de ZIP em diretório temporário isolado.

Requisitos obrigatórios:

- Impedir path traversal.
- Rejeitar caminhos absolutos e unidades de disco.
- Rejeitar nomes reservados do Windows, alternate data streams, symlinks e junctions.
- Detectar colisões após normalização de caminhos, Unicode e diferenças entre maiúsculas e minúsculas.
- Impedir sobrescritas.
- Contabilizar os bytes reais durante a extração.
- Aplicar limites individuais e totais.
- Validar o conteúdo e a decodificação das imagens.
- Aplicar os limites também à entrada por diretórios.
- Limpar arquivos temporários após sucesso, erro ou cancelamento.
- Preservar os arquivos originais.
- Não utilizar extractall sem controles adequados.

Crie testes de regressão para cada vulnerabilidade tratada.

### 5. Motor de OCR

Implemente um adaptador RapidOCR compatível com as interfaces da Fase 1.

O motor deverá:

- Detectar regiões de texto.
- Reconhecer caracteres.
- Preservar o texto original reconhecido.
- Retornar coordenadas retangulares e polígonos quando disponíveis.
- Retornar confiança do reconhecimento.
- Registrar regiões de baixa confiança.
- Identificar imagens sem texto.
- Preservar dimensões e sistema de coordenadas.
- Processar imagens em CPU.
- Reutilizar a instância do motor em processamento em lote.

Avalie inglês, português, japonês, coreano e chinês. Não declare suporte a um idioma sem testes reais e modelo adequado.

A identificação de texto vertical deverá ser avaliada e suas limitações documentadas.

### 6. Gerenciamento de modelos

Os modelos deverão permanecer fora do GitHub.

Implemente um mecanismo explícito de preparação ou download dos modelos.

Registre origem, versão, licença, tamanho e checksum quando disponível.

Não envie imagens do usuário para serviços externos.

Depois da preparação dos modelos, demonstre que o OCR funciona sem conexão com a internet.

Não faça downloads silenciosos durante importação do pacote.

### 7. Detecção de idioma

Implemente detecção automática local a partir do texto reconhecido.

Permita seleção manual pelo parâmetro `--from`.

Quando a confiança for insuficiente, retorne idioma indeterminado (`und`) e solicite revisão.

Não force a classificação de textos curtos, nomes próprios ou onomatopeias.

Permita registrar idiomas diferentes em regiões da mesma imagem.

### 8. Agrupamento e ordem de leitura

Implemente uma estratégia inicial para agrupar linhas que provavelmente pertencem ao mesmo balão.

Mantenha separadas as regiões brutas do OCR e as regiões agrupadas.

Não apresente agrupamento heurístico como detecção definitiva de balões.

Considere ordem de leitura ocidental e oriental, com configuração explícita e possibilidade de revisão futura.

### 9. API e CLI

Implemente uma API pública de análise, como `analyze_image` e `analyze_batch`.

Disponibilize um comando semelhante a:

`translate-img analyze reference/image-english.png --output outputs/analysis`

E também:

`translate-img analyze chapter.zip --output outputs/chapter-analysis --from en`

Preserve a compatibilidade dos comandos da Fase 1.

O modo dry-run deverá continuar sem criar arquivos e sem carregar modelos.

### 10. Resultados

Gere JSON versionado contendo:

- Identificador da imagem.
- Dimensões.
- Hash SHA-256 do original.
- Idioma detectado e confiança.
- Texto reconhecido.
- Coordenadas e polígonos.
- Ordem de leitura.
- Agrupamento de regiões.
- Alertas e necessidade de revisão.
- Motor e versão do modelo.
- Tempo de processamento.
- Erros individuais.

Opcionalmente, gere uma cópia de diagnóstico com caixas numeradas sobre as regiões detectadas. Essa cópia não deve alterar a imagem original.

### 11. Testes e evidências

Crie imagens sintéticas próprias para os testes automatizados.

Caso as imagens de referência estejam disponíveis localmente, utilize-as como testes complementares, sem publicá-las.

Avalie pelo menos:

- Texto inglês.
- Texto português com acentos.
- Múltiplos balões.
- Texto pequeno.
- Texto inclinado.
- Imagem sem texto.
- Imagem corrompida.
- ZIP válido e ZIP malicioso.
- Processamento em lote.
- Preservação dos originais.
- Instalação limpa do pacote.
- OCR real sem internet após preparação dos modelos.

Separe testes unitários com mocks de testes de integração com OCR real.

Registre métricas de precisão, tempo de processamento e consumo de memória quando mensuráveis. Não invente resultados.

### 12. Relatório e GitHub

Atualize o README, ROADMAP, ARCHITECTURE e LIMITATIONS.

Crie `docs/PROMPT_CLAUDE_02.md` contendo esta ordem.

Produza relatório completo em `reports/YYYY-MM-DD_fase-2.md`.

Inclua decisões, dependências, versões, testes, resultados, riscos, exemplos de JSON e limitações.

Atualize a documentação do CI com as evidências da última execução bem-sucedida.

Faça commits e push em checkpoints significativos.

Abra um Pull Request ao finalizar.

Não publique modelos, imagens privadas, atalhos do Discord, tokens ou resultados privados.

Não faça force push.

Não inicie a Fase 3 antes da revisão da direção técnica.

Ao concluir, entregue o link do PR, hashes dos commits, resultados do CI, relatório e lista de pendências.

**Prioridade absoluta: reconhecimento real, segurança, preservação dos originais e evidências verificáveis.**
