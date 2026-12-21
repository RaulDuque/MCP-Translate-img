# ORDEM OFICIAL 003 — MOTOR DE TRADUÇÃO E PROCESSAMENTO DE OBRAS COMPLETAS

**Projeto:** MCP Translate IMG
**Organização:** Andvarion Forge
**Direção técnica:** ChatGPT
**Desenvolvedor executor:** Claude Code
**Versão atual:** 0.2.0
**Versão pretendida:** 0.3.0

## 1. Autorizações do proprietário

O proprietário autorizou:

- Correção dos problemas identificados na auditoria antes do merge do PR #4.
- Utilização do Argos Translate como primeiro candidato a motor de tradução local.
- Avaliação de motores de tradução alternativos.
- Download explícito dos modelos locais necessários, após verificação de licenças e requisitos.
- Criação de conjuntos de avaliação com obras próprias, imagens sintéticas e obras de domínio público.
- Avaliação privada de páginas fornecidas pelo proprietário.
- Ampliação do projeto para processamento de capítulos e obras completas.

Não está autorizado o envio de imagens ou textos privados para serviços externos.

Não estão autorizadas APIs pagas.

Issue oficial da Fase 3:
https://github.com/RaulDuque/MCP-Translate-img/issues/5

## 2. Etapa obrigatória anterior à Fase 3

Antes de iniciar o motor de tradução, corrija os problemas encontrados pela direção técnica na auditoria do PR #4.

PR atual:
https://github.com/RaulDuque/MCP-Translate-img/pull/4

### 2.1. Preservação dos resultados anteriores

O comportamento atual de `--overwrite` pode remover resultados anteriores antes de confirmar o sucesso da nova análise.

Corrija esse comportamento.

Implemente preparação dos novos resultados em área temporária, validação e substituição segura.

Garanta que:

- Uma falha no OCR não destrua resultados anteriores.
- Uma falha de configuração não destrua resultados anteriores.
- Modelos ausentes não provoquem perda de resultados.
- Uma interrupção não deixe resultados inconsistentes.
- A substituição tenha recuperação adequada em Windows e Linux.
- Arquivos não pertencentes ao programa nunca sejam removidos.

### 2.2. Segurança dos arquivos de saída

Audite todas as operações de escrita, substituição e remoção de arquivos.

Proteja contra:

- Symlinks.
- Junctions.
- Reparse points.
- Hard links perigosos.
- Path traversal.
- Sobrescrita de arquivos originais.
- Colisões de nomes.
- Caminhos temporários previsíveis.
- Alterações concorrentes dos caminhos, dentro dos limites tecnicamente viáveis.

Utilize diretórios temporários exclusivos e arquivos criados com segurança.

Crie testes de regressão que demonstrem que arquivos externos ao diretório de saída não são alterados.

### 2.3. Incidente dos atalhos locais

Registre o incidente anterior envolvendo a remoção dos atalhos da pasta reference.

Antes de futuras sincronizações Git, verifique se arquivos locais importantes poderão ser afetados.

Não execute comandos destrutivos como git clean -fdx ou git reset --hard sem autorização expressa.

### 2.4. Entrega da correção

Execute Ruff, mypy strict, pytest e CI.

Atualize o relatório da Fase 2 com as correções.

Faça commit e push na branch do PR #4.

Apresente evidências e aguarde a revisão da direção técnica.

**Este é um checkpoint obrigatório. Não faça merge do PR #4 e não inicie a implementação da Fase 3 antes da aprovação técnica das correções.**

As seções seguintes constituem a especificação da Fase 3, que deverá ser executada após essa aprovação.

## 3. Objetivo da Fase 3

Transformar o sistema atual de reconhecimento de texto em um motor funcional de tradução de quadrinhos.

O sistema deverá atender:

- Autores independentes.
- Tradutores individuais.
- Equipes de tradução.
- Editoras.
- Desenvolvedores que desejam integrar o motor em outros projetos.

Não desenvolver uma arquitetura limitada a uma única obra, idioma ou estilo.

O núcleo deverá continuar reutilizável como biblioteca Python, CLI e futuro servidor MCP.

## 4. Processamento de obras completas

O sistema deverá aceitar:

- Imagem individual.
- Pasta com imagens.
- ZIP com imagens.
- Pasta contendo vários capítulos.
- ZIP contendo vários capítulos.
- Estruturas aninhadas de diretórios.

Exemplo:

```text
Minha-Obra/
    Capitulo-01/
        001.png
        002.png
    Capitulo-02/
        001.png
        002.png
    Capitulo-03/
        001.png
    Capitulo-04/
        001.png
    Capitulo-05/
        001.png
```

A arquitetura deverá permitir processar toda a obra com uma única operação.

Requisitos:

- Descoberta recursiva de imagens.
- Ordenação natural de capítulos e páginas.
- Preservação de caminhos relativos.
- Identificação estável de capítulos e páginas.
- Suporte a nomes Unicode.
- Prevenção de colisões entre páginas com nomes iguais.
- Preservação da estrutura original.
- Seleção de capítulos específicos.
- Seleção de páginas específicas.
- Processamento em lote.
- Isolamento de falhas por página.
- Progresso individual e global.
- Limites configuráveis de recursos.
- Consumo controlado de memória.

Não assumir que toda pasta representa necessariamente um capítulo. Permitir configuração explícita da estrutura da obra.

Não impor um limite arbitrário de cinco capítulos.

O sistema deverá funcionar com obras pequenas e grandes, respeitando os limites de segurança configurados.

## 5. Gerenciamento de projetos de tradução

Implemente um manifesto versionado para trabalhos de tradução.

Nome sugerido: `project.json`.

O manifesto deverá registrar:

- Identificador da obra.
- Idioma original.
- Idioma de destino.
- Perfil de estilo.
- Glossário selecionado.
- Ordem de leitura.
- Capítulos.
- Páginas.
- Caminhos relativos.
- Hashes SHA-256.
- Motor OCR.
- Motor de tradução.
- Versões dos modelos.
- Estado do processamento.
- Alertas e erros.
- Configurações utilizadas.

Estados sugeridos:

- pending
- analyzing
- analyzed
- translating
- translated
- needs_review
- failed

Reserve estados futuros para renderização, sem implementar renderização nesta fase.

O manifesto não deverá depender de caminhos absolutos de uma máquina específica.

## 6. Retomada e processamento incremental

Implemente checkpoints persistentes.

Se uma obra possuir 100 páginas e o processamento for interrompido na página 80, o usuário deverá poder retomar o trabalho sem repetir desnecessariamente as páginas concluídas.

Implemente:

- Retomada de trabalhos interrompidos.
- Reprocessamento de páginas com falha.
- Reprocessamento seletivo.
- Detecção de páginas novas.
- Detecção de páginas modificadas.
- Invalidação dos resultados quando configurações relevantes mudarem.
- Preservação de correções manuais.
- Proteção contra execução concorrente no mesmo projeto.

A validade dos resultados deverá considerar o hash da imagem, configuração, versões dos motores, modelos, glossário, perfil de estilo e contexto relevante.

Não reutilizar traduções obsoletas silenciosamente.

## 7. Motor de tradução modular

Implemente uma interface independente de provedor.

O núcleo deverá permitir substituir o motor de tradução sem alterar OCR, ingestão ou futura renderização.

Crie inicialmente:

1. MockTranslationProvider para testes.
2. ArgosTranslationProvider para avaliação e tradução real offline.
3. Contratos para futuros provedores.

O provedor simulado nunca deverá ser apresentado como tradução real.

Avalie Argos Translate considerando:

- Qualidade.
- Cobertura de idiomas.
- Licenças dos modelos.
- Compatibilidade Windows/Linux.
- Compatibilidade com Python 3.11 e 3.13.
- Tempo de processamento.
- Consumo de memória.
- Tamanho dos modelos.
- Tradução direta e tradução por idioma intermediário.
- Preservação de nomes próprios.
- Adequação a diálogos de quadrinhos.

Caso Argos apresente incompatibilidades ou qualidade insuficiente, avalie Marian/OPUS-MT, CTranslate2 ou outras alternativas locais tecnicamente justificadas.

Não force a adoção do Argos apenas porque foi o primeiro candidato.

Utilize dependências opcionais para tradução.

## 8. Gerenciamento dos modelos de tradução

Implemente preparação explícita dos modelos, seguindo os princípios utilizados no OCR.

Registre:

- Nome.
- Origem.
- Versão.
- Licença.
- Pares de idiomas.
- Tamanho.
- Checksum, quando disponível.
- Método de instalação.

Não faça downloads silenciosos durante importação ou tradução.

Não publique modelos no GitHub.

Demonstre tradução real com a rede bloqueada após a preparação.

Quando um par de idiomas não estiver disponível, informe o erro claramente.

Não utilize serviços remotos como fallback automático.

## 9. Idiomas e reconhecimento de coreano

Avalie tradução entre os idiomas relevantes para quadrinhos:

- Português brasileiro.
- Inglês.
- Espanhol.
- Japonês.
- Coreano.
- Chinês.

Não declare suporte a idiomas sem evidências reais.

Corrija a limitação de seleção do OCR coreano.

O modelo padrão não reconhece Hangul; portanto, não é suficiente procurar Hangul apenas no resultado desse modelo.

Avalie estratégias como:

- Seleção manual pelo idioma original.
- Perfil OCR automático baseado em evidências visuais.
- Segunda tentativa com reconhecedor coreano quando houver sinais de falha.
- Comparação entre resultados dos reconhecedores.
- Seleção por região em páginas multilíngues.

Não carregar ou executar todos os modelos desnecessariamente.

Não baixar modelos automaticamente durante análise.

Documente precisão, custo computacional e limitações da estratégia escolhida.

## 10. Unidades de tradução e contexto

Utilize o `analysis.json` como entrada para a tradução.

Valide rigorosamente o esquema, versões, identificadores, referências entre regiões, dimensões e limites dos dados.

Cada unidade deverá representar um grupo textual ou balão confirmado.

Mantenha:

- Texto original reconhecido.
- Texto original corrigido manualmente.
- Tradução bruta.
- Tradução após aplicação do estilo.
- Tradução final revisada manualmente.
- Identificador da página.
- Identificador do capítulo.
- Identificadores das regiões.
- Coordenadas.
- Ordem de leitura.
- Idioma original.
- Idioma de destino.
- Alertas.

Não misture falas de personagens diferentes.

Permita utilizar contexto das falas anteriores e posteriores quando o provedor oferecer essa capacidade.

Não invente informações narrativas ausentes.

## 11. Glossário por obra

Implemente glossários configuráveis por projeto.

O glossário deverá permitir:

- Nomes de personagens.
- Nomes de lugares.
- Organizações.
- Técnicas especiais.
- Terminologia científica.
- Terminologia médica.
- Termos de fantasia.
- Gênero dos personagens, quando informado.
- Termos que não devem ser traduzidos.
- Traduções preferenciais.
- Variações aceitas.

O glossário deverá manter consistência entre capítulos.

Implemente proteção de termos durante tradução e validação posterior.

Detecte termos omitidos, alterados ou traduzidos incorretamente.

Não aplique substituições ingênuas que alterem palavras não relacionadas.

Permita glossário global, glossário por obra e substituições específicas, com precedência documentada.

## 12. Manual de estilo PT-BR v9

Leia integralmente:

- `docs/STYLE_GUIDE_PTBR.md`
- `config/styles/pt-BR-v9.yaml`

Implemente as regras existentes sem alterar silenciosamente as decisões do proprietário.

Prioridades:

- Letras minúsculas no perfil v9.
- Naturalidade do português brasileiro.
- Preservação de nomes próprios conforme o glossário.
- Preferência por "está" e "estou".
- Uso de expressões coloquiais quando apropriado.
- Evitar abreviações de internet.
- Evitar ênclise conforme o manual.
- Adaptação de onomatopeias.
- Pontuação coerente.
- Gagueiras representadas com hífen.
- Falas do mesmo balão mantidas juntas.
- Preferência por frases curtas adequadas ao espaço dos balões.

As regras de blocos de código, tags narrativas e três linhas em branco entre falas deverão ser aplicadas nas exportações textuais apropriadas, não diretamente na futura imagem renderizada.

Não invente emoções ou tipos de balão.

Quando não houver evidência suficiente, preserve a classificação desconhecida e sinalize revisão.

O perfil PT-BR v9 deverá ser aplicado somente ao idioma pt-BR.

Permita outros perfis e um modo neutro para usuários profissionais que não desejam utilizar esse estilo.

## 13. Memória de tradução

Implemente uma memória de tradução local e opcional.

Avalie SQLite como armazenamento inicial, sem obrigar a arquitetura a depender exclusivamente dele.

A memória deverá permitir reutilizar traduções aprovadas anteriormente.

Diferencie:

- Tradução automática.
- Tradução revisada.
- Tradução aprovada.
- Sugestão recuperada da memória.

Não reutilize automaticamente frases iguais quando o contexto indicar significados diferentes.

Permita exportar, importar e desativar a memória.

Não envie seu conteúdo para serviços externos.

## 14. Revisão manual

Prepare mecanismos de revisão sem depender de interface gráfica.

Permita:

- Corrigir o texto reconhecido pelo OCR.
- Alterar o idioma original.
- Dividir grupos incorretos.
- Unir grupos pertencentes ao mesmo balão.
- Alterar a ordem de leitura.
- Corrigir traduções.
- Aprovar traduções.
- Marcar unidades para revisão.
- Reprocessar unidades selecionadas.

Preserve as correções manuais durante retomadas.

Nunca sobrescreva uma tradução aprovada sem autorização explícita.

Utilize formatos versionados e documentados.

## 15. Detecção de balões

Mantenha a detecção de balões como módulo independente.

Nesta fase, avalie estratégias iniciais e defina os contratos necessários para a Fase 4.

Não apresente agrupamento por proximidade como detecção real de balões.

Considere balões redondos, retangulares, irregulares, de pensamento, gritos e textos fora de balões.

A implementação completa da reconstrução visual permanece reservada à Fase 4.

## 16. API pública e CLI

Implemente APIs públicas tipadas e documentadas.

Nomes sugeridos:

- `translate_analysis`
- `translate_project`
- `resume_project`
- `validate_translation`
- `export_translation`

Os nomes definitivos poderão ser ajustados conforme a arquitetura existente.

Exemplos conceituais de comandos:

```bash
translate-img translate analysis.json --to pt-BR --provider argos --style pt-BR-v9 --output outputs/translation
```

```bash
translate-img project run "Minha-Obra" --from en --to pt-BR --provider argos --style pt-BR-v9 --output "Minha-Obra-PTBR"
```

```bash
translate-img project run "Minha-Obra.zip" --from en --to pt-BR --output outputs/obra
```

```bash
translate-img project resume outputs/obra
```

```bash
translate-img project status outputs/obra
```

Esses comandos são propostas, não funcionalidades já implementadas.

Preserve a compatibilidade das fases anteriores.

O dry-run não deverá baixar modelos, executar tradução ou gravar arquivos.

## 17. Exportação de resultados

Implemente:

- `translation.json` versionado.
- Manifesto global da obra.
- Resultados por capítulo.
- Resultados por página.
- Exportação textual simples.
- Exportação textual conforme o manual v9.
- Relatório de unidades que precisam de revisão.
- Exportação ZIP dos resultados textuais, quando aplicável.

Preserve a hierarquia original dos capítulos.

Não gere imagens falsamente apresentadas como traduzidas.

Nesta fase, os resultados serão textuais e estruturados, preparados para a futura renderização.

## 18. Conjunto de avaliação

O proprietário autorizou duas categorias complementares.

### Categoria A — Testes compartilháveis

- Imagens sintéticas.
- Obras próprias com autorização de publicação.
- Obras de domínio público verificadas.
- Materiais com licenças compatíveis.

Registre origem, licença e autorização.

### Categoria B — Avaliação privada

- Páginas fornecidas pelo proprietário.
- Mangás próprios.
- Capítulos completos.
- Obras organizadas em múltiplas pastas.
- Materiais de trabalho de tradutores.

Mantenha esses arquivos exclusivamente no ambiente local.

Não publique imagens, textos privados, traduções privadas ou caminhos pessoais no GitHub.

Não baixe obras protegidas de fontes não autorizadas.

Utilize relatórios agregados e anonimizados para documentar resultados privados.

## 19. Testes obrigatórios

Implemente testes unitários, integração e regressão.

Inclua um cenário sintético com cinco capítulos, cada um contendo vinte páginas, totalizando cem páginas.

Teste:

- Nomes de páginas repetidos em capítulos diferentes.
- Ordenação natural.
- Estrutura de diretórios aninhados.
- Entrada por ZIP.
- Entrada por pasta.
- Retomada após interrupção.
- Falha individual de página.
- Alteração de uma página.
- Inclusão de novas páginas.
- Mudança de glossário.
- Mudança de modelo.
- Mudança de perfil.
- Preservação de traduções manuais.
- Consistência de nomes entre capítulos.
- Tradução offline.
- Idioma indeterminado.
- Pares de idiomas indisponíveis.
- Coreano.
- Exportação textual v9.
- Segurança de entrada e saída.
- Preservação dos originais.

O cenário de cem páginas poderá utilizar mocks para testes rápidos de orquestração.

Execute separadamente testes com OCR e tradução reais, incluindo um lote com múltiplos capítulos.

Não apresente métricas de mocks como desempenho real.

## 20. Métricas de qualidade

Registre resultados reais de:

- Tempo por página.
- Tempo por capítulo.
- Tempo total.
- Consumo de memória.
- Quantidade de falhas.
- Quantidade de unidades que precisam de revisão.
- Preservação de nomes.
- Consistência terminológica.
- Adequação ao perfil de estilo.
- Qualidade linguística.
- Desempenho da retomada.

Utilize traduções de referência anotadas quando disponíveis.

Não considere uma tradução correta apenas porque o provedor retornou texto.

Diferencie avaliação automática de avaliação humana.

Documente limitações e exemplos de traduções problemáticas.

## 21. Documentação e GitHub

Após aprovação e merge da Fase 2, sincronize a main e crie a branch `fase-3-traducao`.

Salve esta ordem em:

`docs/PROMPT_CLAUDE_03.md`

Atualize:

- README.md
- CLAUDE.md, quando necessário e sem remover regras existentes
- docs/ARCHITECTURE.md
- docs/ROADMAP.md
- docs/LIMITATIONS.md
- docs/THIRD_PARTY_LICENSES.md

Crie documentação específica para:

- Gerenciamento de obras.
- Glossários.
- Provedores de tradução.
- Memória de tradução.
- Revisão manual.
- Formatos JSON.

Produza relatório completo em:

`reports/YYYY-MM-DD_fase-3.md`

Faça commits e push em checkpoints significativos.

Atualize a Issue #5.

Mantenha Ruff, mypy strict, pytest e CI Windows/Linux.

Ao finalizar, abra um Pull Request para revisão técnica.

Apresente hashes, links, evidências, resultados, métricas, decisões técnicas, riscos e pendências.

## 22. Restrições finais

- Não iniciar a Fase 3 antes da aprovação das correções do PR #4.
- Não fazer merge sem autorização.
- Não fazer force push.
- Não utilizar APIs pagas.
- Não enviar conteúdo privado a serviços externos.
- Não publicar modelos ou obras privadas.
- Não modificar imagens originais.
- Não implementar renderização definitiva nesta fase.
- Não iniciar a Fase 4 sem revisão técnica.
- Não inventar resultados de testes.
- Não esconder limitações ou falhas.

Trabalhe com autonomia nas decisões técnicas reversíveis.

**Objetivo final: construir um motor profissional, modular, seguro e reutilizável, capaz de traduzir desde uma única fala até uma obra completa com centenas de capítulos.**

**Inicie agora somente a etapa obrigatória de correções da Fase 2. Ao concluí-la, publique as alterações no PR #4 e aguarde a direção técnica.**

---

# Anexo A — Checkpoint 003-A (revisão final da segurança da Fase 2)

Executado na branch do PR #4 antes da liberação da Fase 3; registrado aqui por completude.

## CHECKPOINT 003-A — REVISÃO FINAL DA SEGURANÇA

A direção técnica verificou os commits 548d233 e 8e7be37 do PR #4 e confirmou os seis jobs bem-sucedidos do CI associado às correções.

A arquitetura transacional foi considerada adequada, mas foram identificados problemas adicionais em `src/mcp_translate_img/safe_output.py`.

### 1. Recuperação de diretórios temporários

A função `recover()` remove diretórios com os prefixos STAGING_PREFIX e BACKUP_PREFIX.

Não considere apenas o prefixo como prova de que um diretório pertence ao programa.

Implemente identificação e validação dos diretórios administrados.

Diretórios desconhecidos, inválidos ou não reconhecidos deverão ser preservados e sinalizados.

Crie testes com diretórios do usuário que possuam nomes semelhantes aos temporários do programa.

### 2. Diário de recuperação inválido

A função `_finish_or_rollback()` pode remover o backup quando `_read_journal()` retorna None.

Um diário ausente, corrompido ou inválido não é prova suficiente de que nenhum arquivo anterior foi movido.

Adote recuperação conservadora:

- Preserve backups de estado desconhecido.
- Valide integralmente o esquema do diário.
- Valide os caminhos e arquivos administrados.
- Rejeite caminhos com componentes intermediários que sejam links.
- Rejeite caminhos fora da área administrada.
- Informe claramente quando for necessária recuperação manual.
- Não remova dados cuja propriedade ou integridade não possa ser comprovada.

### 3. Conflitos durante restauração

Atualmente, se um arquivo antigo estiver no backup e o caminho de destino estiver ocupado, a restauração pode ignorá-lo e posteriormente remover o backup.

Corrija esse comportamento.

Quando houver conflito:

- Não sobrescreva arquivos desconhecidos.
- Preserve o backup.
- Registre o conflito.
- Informe como recuperar os dados.
- Não considere a recuperação concluída.

Valide todos os arquivos necessários antes de remover o backup.

### 4. Durabilidade

Avalie a gravação durável do diário antes de movimentar arquivos.

Utilize flush e fsync quando apropriado.

Documente a diferença entre recuperação após encerramento do processo e recuperação após perda abrupta de energia.

Não prometa garantias que o sistema de arquivos não oferece.

### 5. Testes

Adicione testes de regressão para:

- Diretório do usuário com prefixo reservado.
- Diário ausente.
- Diário corrompido.
- Diário com esquema inválido.
- Caminhos intermediários com links.
- Backup contendo arquivos anteriores e diário inválido.
- Destino ocupado durante restauração.
- Recuperação interrompida novamente.
- Preservação dos arquivos em todos os casos de conflito.

Execute Ruff, mypy strict, pytest e CI Windows/Linux.

### 6. Entrega

Faça commit e push na branch atual do PR #4.

Atualize o relatório da Fase 2 e apresente os resultados.

Não altere o escopo da Ordem Oficial 003.

Não faça merge.

Não inicie a Fase 3 até a aprovação da direção técnica.

Prioridade: em situações ambíguas, preservar os dados é mais importante do que limpar automaticamente os arquivos temporários.

---

# Anexo B — Ordem Oficial 003-B (liberação da Fase 3)

## ORDEM OFICIAL 003-B — LIBERAÇÃO DA FASE 3

**Projeto:** MCP Translate IMG
**Organização:** Andvarion Forge
**Direção técnica:** ChatGPT
**Desenvolvedor executor:** Claude Code
**Versão atual:** 0.2.0
**Versão pretendida:** 0.3.0

### 1. Aprovação da direção técnica

O checkpoint 003-A foi revisado diretamente no GitHub e aprovado pela direção técnica.

O proprietário autorizou expressamente o merge do PR #4 e o início da Fase 3.

O merge já foi realizado pelo ChatGPT.

Commit integrado à main:

`df4954feb67d69a35a6664fd58dc0839f0551b01`

PR aprovado:
https://github.com/RaulDuque/MCP-Translate-img/pull/4

CI aprovado:
https://github.com/RaulDuque/MCP-Translate-img/actions/runs/50712808589

Issue oficial da Fase 3:
https://github.com/RaulDuque/MCP-Translate-img/issues/5

### 2. Sincronização obrigatória

Antes de iniciar:

- Verifique o estado do Git local.
- Preserve imagens, atalhos, configurações e demais arquivos privados.
- Verifique quais arquivos poderão ser afetados pela sincronização.
- Sincronize a main com o GitHub.
- Confirme a presença do commit de merge.
- Crie a branch `fase-3-traducao`.
- Não faça force push.
- Não execute comandos destrutivos sem autorização.

### 3. Liberação da Ordem Oficial 003

A restrição que impedia o início da Fase 3 está oficialmente encerrada.

Execute integralmente a Ordem Oficial 003 — Motor de Tradução e Processamento de Obras Completas, fornecida anteriormente.

Não reduza seu escopo.

Caso a ordem ainda não esteja salva no repositório, salve-a em `docs/PROMPT_CLAUDE_03.md`.

As autorizações anteriores permanecem válidas.

### 4. Prioridades de desenvolvimento

- Motor de tradução modular, local e offline.
- Avaliação do Argos Translate e alternativas.
- Processamento de imagens, ZIPs, capítulos e obras completas.
- Preservação da hierarquia de pastas.
- Manifesto persistente por obra.
- Retomada e processamento incremental.
- Glossários globais e por obra.
- Manual de estilo PT-BR v9.
- Memória de tradução local.
- Revisão manual e preservação de traduções aprovadas.
- Seleção adequada do OCR coreano.
- Exportações textuais e JSON versionado.
- Segurança de entrada e saída.
- Testes com obras próprias, sintéticas, domínio público e materiais privados autorizados.

O sistema deverá permitir que tradutores profissionais processem obras com dezenas ou centenas de capítulos, sem perder a organização original.

### 5. Regras permanentes de segurança

Reutilize os mecanismos de segurança e recuperação aprovados na Fase 2.

Quando não for possível comprovar a integridade ou a propriedade de um arquivo, preserve os dados e solicite revisão.

Não trate marcadores locais como autenticação contra processos maliciosos.

Mantenha documentadas as limitações relacionadas a TOCTOU, ambientes multiusuário e quedas de energia.

Não sobrescreva originais ou traduções aprovadas.

Não publique materiais privados.

Não envie imagens ou textos para serviços externos.

Não utilize APIs pagas.

### 6. Estratégia de execução

Divida a implementação em checkpoints verificáveis:

1. Avaliação e implementação do provedor de tradução.
2. Unidades de tradução, glossários e perfil PT-BR v9.
3. Gerenciamento de obras e múltiplos capítulos.
4. Retomada, processamento incremental e memória de tradução.
5. Revisão manual e exportações.
6. Integração, avaliação de qualidade, segurança e documentação.

Realize commits e push após checkpoints significativos.

Atualize a Issue #5 com o progresso.

Não sacrifique segurança ou qualidade para concluir rapidamente.

Se encontrar incompatibilidades técnicas, documente-as e avalie alternativas locais antes de solicitar uma decisão do proprietário.

### 7. Entrega final

Ao concluir a Fase 3:

- Execute Ruff, mypy strict e pytest.
- Confirme o CI Windows/Linux.
- Execute tradução real offline.
- Execute testes com múltiplos capítulos.
- Demonstre retomada de trabalhos interrompidos.
- Demonstre consistência terminológica entre capítulos.
- Registre métricas reais de qualidade e desempenho.
- Atualize toda a documentação.
- Crie `reports/YYYY-MM-DD_fase-3.md`.
- Faça commit e push.
- Abra um Pull Request para revisão técnica.

Apresente links, hashes, resultados dos testes, métricas, decisões técnicas, limitações e pendências.

Não faça merge do novo PR.

Não implemente renderização definitiva.

Não inicie a Fase 4 sem aprovação da direção técnica.

**A Fase 3 está oficialmente autorizada. Inicie imediatamente a execução da Ordem Oficial 003.**
