# ORDEM OFICIAL 004-C — CONSOLIDAÇÃO DO MOTOR, OCR AVANÇADO E UNIÃO VIRTUAL

> Texto da ordem oficial recebida em 21/12/2026. O título da obra privada e os
> caminhos locais foram substituídos por `[obra privada de teste]`; o restante
> está como recebido.

**Projeto:** MCP Translate IMG  
**Organização:** Andvarion Forge  
**Direção técnica:** ChatGPT  
**Executor:** Claude Code  
**Versão em desenvolvimento:** 0.4.0  
**Pull Request:** #8  
**Issue:** #7  
**Repositório:** https://github.com/RaulDuque/MCP-Translate-img

---

## 1. Decisões oficiais do proprietário

O proprietário autorizou:

- Motor híbrido como padrão após validação técnica.
- Manutenção dos três motores: rápido, híbrido e contextual.
- Contabilização das preservações intencionais como concluídas, mas não como traduzidas.
- Implementação da segunda passagem seletiva de OCR.
- Implementação da união virtual de imagens consecutivas após a segunda passagem de OCR.
- Meta de pelo menos 90% de cobertura visual dos textos realmente traduzíveis.
- Manutenção da métrica histórica de cobertura total.
- Inclusão oficial da API REST na Fase 5.
- Criação da Fase 7 para implantação web multiusuário.
- Auditoria da exposição de conteúdo privado no histórico do Git antes de qualquer decisão de remoção.

O proprietário examinou as comparações privadas do checkpoint 004-B e percebeu melhorias.

Isso constitui retorno visual positivo, mas não aprovação individual de todas as traduções ou páginas.

Todos os requisitos anteriores de segurança, privacidade, licenciamento, edição manual e preservação dos originais continuam válidos.

Não faça merge do PR #8.

Não inicie a implementação da Fase 5.

## 2. Estado atual verificado pela direção técnica

PR #8 aberto e sem conflitos.

Último commit auditado:

    6d80978d3246d2e0f827e73345e798e7dc5ebabf

CI:

    https://github.com/RaulDuque/MCP-Translate-img/actions/runs/50919284350

Seis jobs aprovados.

Resultados informados pelo executor:

| Métrica | 004-A | 004-B |
|---|---:|---:|
| Imagens | 279 | 279 |
| Unidades de texto | 1.427 | 1.427 |
| Cobertura total | 50,5% | 52,0% |
| Cobertura traduzível | 75,6% | 81,0% |
| Alertas bloqueantes | 223 | 80 |
| Pixels alterados fora das máscaras | 0 | 0 |
| Originais alterados | 0 | 0 |

Testes atuais: 689 aprovados e 6 pulados.

Pico de memória na renderização: 4,6 GB.

Motor rápido: aproximadamente 128 segundos de tradução.

Motor contextual Gemma 4 12B: aproximadamente 34 minutos de tradução com GPU e consumo relatado de 15–17 GB.

Funcionalidades pendentes:

- Segunda passagem seletiva de OCR.
- União virtual funcional.
- Redução do consumo de memória.
- Validação integral do motor híbrido.
- Melhoria adicional da cobertura visual.

Não considere documentação de arquitetura como implementação funcional.

## 3. Proteção inicial do ambiente

Antes de executar alterações:

- Inspecione git status, branch, remotes e commits.
- Confirme a branch atual do PR #8.
- Preserve alterações locais do proprietário.
- Verifique espaço disponível, RAM, CPU e GPU.
- Identifique versões dos motores e modelos instalados.
- Confirme que M-teste e todos os resultados privados estão ignorados pelo Git.
- Preserve os resultados 004-A e 004-B.
- Não apague a pasta teste-074 ou outros arquivos desconhecidos.

Não utilize reset destrutivo, clean destrutivo, force push ou reescrita de histórico.

## 4. Auditoria de privacidade do histórico Git

O commit 35834da removeu trechos derivados da obra privada.

A direção técnica confirmou que houve remoções em:

- src/mcp_translate_img/translation/casing.py.
- tests/test_checkpoint_004b.py.

Remover conteúdo em commits posteriores não elimina automaticamente os registros anteriores.

Realize uma auditoria exclusivamente investigativa.

Verifique:

- Histórico de commits.
- Branches.
- Tags.
- Referências do PR.
- Comentários em issues e pull requests.
- Arquivos de documentação.
- Testes.
- Logs públicos de CI.
- Artefatos publicados, quando acessíveis.
- Arquivos anteriormente rastreados.
- Possíveis referências a diretórios privados.

Classifique as exposições encontradas:

- Identificação da obra.
- Pequenos trechos textuais.
- Traduções.
- Imagens.
- Informações pessoais.
- Credenciais.
- Outros dados privados.

Não reproduza o conteúdo privado no relatório público.

Registre detalhes sensíveis exclusivamente em relatório local ignorado pelo Git.

O relatório público poderá informar quantidades, categorias, riscos e ações recomendadas.

Não execute git filter-repo, BFG, force push, exclusão de branches ou reescrita de histórico.

Se identificar exposição relevante, apresente um plano de remediação para autorização posterior.

Explique que reescrever o histórico não garante a remoção de cópias, forks, caches ou clones externos.

## 5. Classificação das unidades textuais

O relatório anterior identificou 341 unidades classificadas conjuntamente como arte, efeitos sonoros ou ruído do OCR.

Essa classificação deverá ser refinada.

Diferencie:

- Diálogo.
- Narração.
- Pensamento.
- Avisos e interfaces.
- Texto ambiental.
- Onomatopeias.
- Efeitos sonoros estilizados.
- Créditos.
- Nomes próprios.
- Endereços e URLs.
- Marcas e assinaturas.
- Texto ilegível.
- Texto sobre desenhos.
- Arte sem texto.
- Falso positivo do OCR.
- Região incerta.

Não classifique automaticamente todas as onomatopeias como intraduzíveis.

Não classifique texto difícil como arte apenas para melhorar métricas.

Permita revisão manual da classificação.

Registre a confiança, os motivos e a origem da decisão.

Preserve os dados brutos do OCR.

## 6. Política de preservação intencional

Implemente ou consolide uma política configurável para textos que devem permanecer no idioma original.

Exemplos:

- Nomes próprios.
- URLs.
- Endereços.
- Créditos.
- Assinaturas.
- Marcas.
- Termos definidos pelo glossário.
- Elementos que o usuário decidiu preservar.

Uma preservação intencional válida poderá contar como unidade concluída.

Não poderá contar como unidade traduzida.

Diferencie:

- Preservação por política configurada.
- Preservação aprovada pelo usuário.
- Preservação por falha técnica.
- Preservação por incerteza.
- Preservação por risco visual.

Somente preservações intencionais válidas poderão contribuir para a taxa de conclusão.

No modo profissional, mantenha os requisitos de aprovação humana aplicáveis.

Nenhuma falha técnica poderá ser convertida automaticamente em preservação intencional para aumentar os indicadores.

## 7. Segunda passagem seletiva de OCR — prioridade principal

Implemente efetivamente a segunda passagem de OCR.

Não entregue apenas documentação.

A segunda passagem deverá atuar principalmente em regiões suspeitas, evitando duplicar indiscriminadamente o processamento de todas as imagens.

Investigue regiões com:

- Baixa confiança.
- Texto incompleto.
- Caracteres inesperados.
- Mistura indevida de idiomas.
- Palavras aparentemente cortadas.
- Letras estilizadas.
- Texto pequeno.
- Texto inclinado.
- Texto vertical.
- Letras brancas sobre fundo escuro.
- Contornos e sombras.
- Onomatopeias.
- Balões parcialmente reconhecidos.
- Possíveis áreas textuais sem OCR associado.

Avalie estratégias como:

- Recorte localizado.
- Ampliação controlada.
- Ajuste de contraste.
- Normalização de iluminação.
- Inversão de cores.
- Rotação.
- Binarização seletiva.
- Reconhecimento com perfil de idioma alternativo.
- Segmentação de linhas.
- Segunda tentativa em regiões de interesse.

Não aplique todas as transformações a todas as regiões.

Implemente limites configuráveis de tentativas, tempo e recursos.

## 8. Reconciliação dos resultados de OCR

A segunda passagem não deverá simplesmente substituir o primeiro resultado.

Compare as alternativas considerando:

- Confiança.
- Geometria.
- Sobreposição.
- Consistência textual.
- Idioma esperado.
- Completude.
- Possíveis duplicações.
- Qualidade da segmentação.

Mantenha:

- OCR bruto da primeira passagem.
- OCR bruto das tentativas adicionais.
- Estratégias utilizadas.
- Resultado selecionado.
- Motivo da seleção.
- Alertas.
- Histórico de correções manuais.

Não escolha automaticamente um resultado apenas porque possui maior confiança numérica.

Não substitua OCR corrigido manualmente sem autorização.

Não permita que o motor de tradução invente palavras ausentes do OCR e apresente essas palavras como reconhecimento confirmado.

Quando a leitura continuar incerta, sinalize revisão.

## 9. Detecção de textos ausentes

A segunda passagem também deverá investigar regiões textuais que não foram detectadas na primeira.

Avalie a utilização de:

- Contornos de balões.
- Regiões de narração.
- Componentes conectados.
- Contraste local.
- Agrupamentos de caracteres.
- Regiões com características tipográficas.

Diferencie ausência de texto de falha de reconhecimento.

Não transforme desenhos ou padrões de retícula em texto.

Crie testes sintéticos anotados para medir recuperação e falsos positivos.

Para a obra privada, utilize uma amostra de regiões verificadas visualmente e informe as limitações dessa avaliação.

Não declare cobertura OCR absoluta sem uma referência anotada adequada.

## 10. União virtual de imagens — implementação obrigatória

Após concluir e testar a segunda passagem de OCR, implemente a união virtual de imagens consecutivas.

Utilize docs/VIRTUAL_PAGES.md como referência arquitetural, revisando o projeto quando necessário.

A funcionalidade deverá:

- Ser automática e opcional.
- Permitir desativação.
- Permitir correção manual.
- Respeitar a ordem natural das imagens.
- Operar somente dentro do mesmo capítulo.
- Preservar os arquivos originais.
- Preservar as dimensões originais.
- Evitar redimensionamentos silenciosos.
- Identificar possíveis continuidades nas fronteiras.
- Manter rastreabilidade das coordenadas.

Não una capítulos diferentes.

Não concatene indiscriminadamente todas as imagens de um capítulo em uma superfície gigantesca.

Utilize regiões próximas às fronteiras e janelas limitadas.

## 11. Detecção de continuidade entre arquivos

Investigue:

- Balões cortados.
- Caixas de narração interrompidas.
- Palavras divididas.
- Linhas de texto interrompidas.
- Contornos contínuos.
- Fundos compatíveis.
- Regiões textuais próximas às bordas.

Verifique a compatibilidade geométrica entre os arquivos.

Imagens de larguras diferentes deverão receber tratamento explícito.

Não deforme imagens para forçar continuidade.

Quando a associação for incerta, mantenha os arquivos independentes e sinalize revisão.

Não combine falas diferentes apenas por proximidade.

## 12. Representação das unidades virtuais

Implemente uma representação versionada para unidades que pertencem a múltiplas imagens.

Registre:

- Identificador estável.
- Capítulo.
- Arquivos participantes.
- Identificadores das regiões.
- Coordenadas virtuais.
- Coordenadas locais.
- Polígonos.
- Máscaras por arquivo.
- Texto original.
- Tradução.
- Ordem de leitura.
- Revisões.
- Dependências.
- Hashes.

A unidade virtual deverá possuir uma única tradução efetiva.

Não duplique traduções em cada imagem participante.

Preserve compatibilidade com projetos anteriores.

Documente migrações necessárias.

## 13. Renderização de unidades virtuais

Renderize a unidade virtual de maneira coerente.

Na exportação:

- Separe novamente os arquivos.
- Preserve as dimensões.
- Preserve a ordem.
- Preserve a hierarquia.
- Não duplique textos.
- Não corte indevidamente caracteres.
- Não perca partes da tradução.
- Não altere pixels fora das máscaras autorizadas.

Alterações em uma unidade virtual deverão invalidar todos os resultados dependentes.

Implemente atualização recuperável das imagens participantes.

Uma falha durante a atualização não poderá deixar metade da unidade como atual e a outra metade como obsoleta sem indicação.

Teste interrupção, recuperação e retomada.

## 14. Manutenção dos três motores de tradução

Mantenha disponíveis:

### Motor rápido

- CTranslate2.
- Modelos OPUS-MT existentes.
- Execução offline.
- Baixo consumo relativo de recursos.

### Motor contextual

- Modelo local via llama.cpp.
- Contexto entre unidades e páginas.
- Glossário.
- Traduções aprovadas.
- Validação estruturada das respostas.

### Motor híbrido

- Motor rápido como primeira etapa.
- Encaminhamento seletivo de unidades suspeitas ao motor contextual.
- Preservação das traduções aprovadas.
- Registro das alternativas.
- Revisão humana quando necessária.

Os três motores deverão compartilhar os mesmos contratos de tradução e revisão.

Não vincule o projeto exclusivamente ao Gemma.

Permita substituição futura por outros modelos compatíveis.

## 15. Validação do motor híbrido

O proprietário autorizou o motor híbrido como padrão após validação.

Isso não significa torná-lo padrão imediatamente.

Primeiro demonstre:

- Funcionamento real offline.
- Redução de problemas linguísticos.
- Preservação do significado.
- Redução de idioma residual.
- Preservação de negações.
- Consistência terminológica.
- Custo computacional aceitável.
- Ausência de regressões de integridade.
- Preservação de revisões manuais.
- Retomada correta.

Compare o motor rápido, o híbrido e o contextual completo.

Utilize as mesmas amostras e critérios de avaliação.

O motor híbrido deverá encaminhar unidades com possíveis:

- Perdas de negação.
- Idioma residual.
- Omissões.
- Traduções incompletas.
- Inconsistências de glossário.
- Ambiguidades contextuais.
- Mudanças de significado.
- Outros alertas relevantes.

Não encaminhe indiscriminadamente todas as unidades.

Não aceite automaticamente uma tradução contextual apenas porque possui menos alertas.

Registre divergências entre os motores.

Se a qualidade não puder ser demonstrada adequadamente, mantenha o motor rápido como padrão provisório e apresente as razões.

## 16. Seleção de motores e perfis de hardware

Permita configuração por projeto.

Avalie perfis como:

- Econômico: motor rápido.
- Equilibrado: motor híbrido.
- Qualidade contextual: motor contextual completo.

Esses perfis são sugestões de configuração, não novos modos de trabalho.

Os modos automático, assistido e profissional deverão permanecer independentes da escolha do motor.

Um usuário poderá, por exemplo, utilizar o motor rápido no modo profissional ou o motor contextual no modo automático, respeitando as políticas de revisão aplicáveis.

Quando o modelo contextual não estiver instalado ou os recursos forem insuficientes:

- Informe claramente a limitação.
- Não realize downloads silenciosos.
- Permita utilizar o motor rápido.
- Registre o motor efetivamente utilizado.
- Não apresente um fallback como tradução contextual.

## 17. Segurança do servidor de IA local

Audite translation/llm.py e os componentes relacionados.

A direção técnica identificou pontos que precisam de atenção antes da futura integração web.

Verifique:

- Restrição real a loopback.
- Argumentos adicionais de execução.
- Possibilidade de sobrescrever host, porta ou autenticação.
- Validação do executável.
- Identidade do binário e dos modelos.
- Variáveis de ambiente herdadas.
- Configurações de proxy.
- Redirecionamentos HTTP.
- Limites de requisição.
- Limites de resposta.
- Timeouts.
- Limites de contexto.
- Encerramento de processos.
- Concorrência.
- Isolamento entre projetos.

Não permita que argumentos adicionais anulem as proteções estabelecidas.

Prefira parâmetros explicitamente permitidos.

Não aceite caminhos de executáveis ou argumentos arbitrários provenientes de usuários externos.

Verifique que a comunicação local não seja encaminhada por proxies ou redirecionamentos externos.

Não execute comandos provenientes do OCR.

Não habilite ferramentas, acesso arbitrário a arquivos ou execução de código pelo modelo.

Garanta encerramento recuperável do processo iniciado pelo programa.

Documente que loopback e chave aleatória não constituem isolamento completo entre usuários de um mesmo servidor.

## 18. Licenciamento dos modelos contextuais

Reconfirme as licenças específicas dos modelos avaliados.

Inclua:

- Modelo original.
- Pesos originais.
- Versão quantizada.
- Distribuidor.
- Licença aplicável.
- Revisão ou versão.
- SHA-256.
- Restrições de redistribuição.
- Restrições relevantes para uso comercial.
- Requisitos de atribuição.

Não presuma a licença apenas pelo nome da família.

Não utilize somente o cartão do repositório quando houver termos oficiais adicionais aplicáveis.

Modelos sem licença declarada continuam dependendo de autorização experimental individual.

Não inclua pesos no Git.

Não realize downloads silenciosos.

Não envie dados privados para serviços externos.

## 19. Validação das respostas contextuais

Audite os validadores de respostas estruturadas.

Teste:

- JSON inválido.
- IDs ausentes.
- IDs duplicados.
- IDs desconhecidos.
- Campos inesperados.
- Respostas vazias.
- Respostas excessivamente longas.
- Traduções incompletas.
- Conteúdo inventado.
- Instruções maliciosas presentes no OCR.

Identifique duplicações mesmo quando uma das ocorrências contém conteúdo inválido.

Não permita que uma resposta inválida seja apresentada como resultado contextual confirmado.

Mantenha fallback explícito e rastreável.

Não sobrescreva traduções aprovadas.

A redução de alertas automáticos não constitui prova de fidelidade semântica.

## 20. Melhoria da reconstrução visual

Continue investigando as unidades preservadas.

Priorize causas recuperáveis:

- Sobreposição de caixas OCR da mesma fala.
- Segmentação incorreta.
- Letras residuais.
- Máscaras excessivamente conservadoras.
- Falsos positivos geométricos.
- Texto incompleto.
- Balões divididos.
- Falhas tipográficas.
- Deslocamento de linhas.

Investigue a limitação L57 registrada no checkpoint anterior, relacionada ao deslocamento da primeira linha de um parágrafo.

Corrija a causa geral.

Não crie exceções específicas para a obra privada.

Mantenha MI-GAN opcional e desativado por padrão.

Não force reconstrução de regiões cuja segurança não possa ser demonstrada.

## 21. Otimização de memória

O pico anterior atingiu 4,6 GB durante a renderização.

Investigue e reduza:

- Cópias integrais de imagens.
- Máscaras de página inteira desnecessárias.
- Arrays temporários.
- Conversões repetidas.
- Processamento simultâneo excessivo.
- Retenção de imagens.
- Buffers de composição.
- Regiões de interesse excessivamente grandes.

Priorize:

- Processamento localizado.
- Janelas limitadas.
- Máscaras compactas.
- Reutilização de buffers quando segura.
- Liberação de recursos.
- Processamento em blocos.
- Limites configuráveis.

A união virtual não poderá aumentar descontroladamente o consumo de memória.

Registre separadamente memória do processo principal, processos auxiliares e VRAM, quando mensuráveis.

Não confunda tamanho dos pesos com consumo total de memória.

Não reduza silenciosamente a resolução das imagens.

## 22. Desempenho e limites de recursos

Compare com as medições anteriores.

Registre:

- Tempo da primeira passagem OCR.
- Tempo da segunda passagem.
- Tempo da união virtual.
- Tempo de tradução rápida.
- Tempo de tradução contextual.
- Tempo de tradução híbrida.
- Tempo de renderização.
- Tempo total.
- Pico de RAM.
- Pico de VRAM, quando disponível.
- Quantidade de tentativas adicionais.
- Quantidade de unidades encaminhadas ao modelo contextual.

Não declare melhoria de desempenho utilizando configurações incomparáveis.

Implemente limites de recursos e cancelamento recuperável.

Não utilize paralelismo ilimitado.

## 23. Novas métricas oficiais

Mantenha a métrica histórica de cobertura total.

Acrescente indicadores independentes.

### Cobertura visual traduzível

Quantidade de unidades traduzíveis integralmente traduzidas e desenhadas, dividida pela quantidade total de unidades realmente traduzíveis.

### Cobertura linguística

Quantidade de unidades traduzíveis com tradução efetiva, independentemente de terem sido desenhadas.

### Taxa de conclusão

Quantidade de unidades concluídas por tradução válida ou preservação intencional válida, dividida pelo total de unidades textuais válidas.

### Taxa de falhas

Quantidade de unidades traduzíveis que permanecem incompletas, preservadas por falha ou bloqueadas.

### Taxa de falsos positivos

Quantidade de regiões incorretamente classificadas como texto.

### Cobertura OCR

Quantidade de textos reais reconhecidos em relação a uma referência anotada, quando disponível.

### Qualidade linguística

Avaliação de fidelidade, fluência, consistência, omissões e idioma residual.

### Integridade visual

Alterações fora das máscaras autorizadas e integridade dos originais.

Separe resultados automáticos, prévias e resultados aprovados.

Documente numeradores, denominadores e critérios de inclusão.

Não misture métricas incompatíveis.

## 24. Meta oficial de cobertura

A meta autorizada é atingir pelo menos 90% de cobertura visual dos textos realmente traduzíveis.

A cobertura total histórica deverá continuar registrada.

Não exclua textos difíceis do denominador apenas porque o sistema não conseguiu processá-los.

Onomatopeias traduzíveis continuam sendo textos válidos.

Falsos positivos poderão ser excluídos mediante classificação fundamentada.

Preservações intencionais poderão contar como concluídas, mas nunca como traduzidas.

Não conte traduções incompletas como integralmente desenhadas.

Se a meta não for atingida com segurança:

- Informe o resultado real.
- Identifique as categorias restantes.
- Apresente exemplos privados.
- Explique as limitações.
- Proponha alternativas.

A meta não autoriza desativar proteções.

## 25. Compatibilidade com o editor profissional

Preserve e amplie os contratos públicos do editor.

Permita:

- Consultar as alternativas de OCR.
- Selecionar um resultado OCR.
- Corrigir manualmente o texto.
- Consultar alternativas de tradução.
- Selecionar motor.
- Retraduzir uma unidade.
- Alterar classificação textual.
- Unir ou separar unidades.
- Revisar unidades virtuais.
- Ajustar máscaras.
- Ajustar tipografia.
- Preservar intencionalmente uma região.
- Aprovar tradução.
- Aprovar visual.
- Consultar histórico.
- Restaurar versões.

Mudanças deverão invalidar somente os resultados dependentes.

Não perca aprovações válidas de unidades não afetadas.

Não implemente a interface gráfica definitiva neste checkpoint.

## 26. Ampliação oficial do roadmap

O proprietário autorizou a expansão do projeto.

Atualize o planejamento para sete fases:

### Fase 1 — Fundação

Concluída.

### Fase 2 — OCR e reconhecimento

Concluída, com melhorias evolutivas.

### Fase 3 — Motor de tradução

Concluída, com melhorias evolutivas.

### Fase 4 — Reconstrução visual e qualidade

Em desenvolvimento, checkpoint 004-C.

### Fase 5 — MCP Server, API REST e integração externa

Planejada e autorizada.

Deverá permitir que outros projetos utilizem o motor sem depender da interface gráfica.

### Fase 6 — Interface gráfica e editor profissional

Planejada.

### Fase 7 — Distribuição e implantação web multiusuário

Planejada e autorizada.

Deverá preparar a utilização do motor em servidores, sites e aplicações públicas ou privadas.

Não implemente antecipadamente as fases 5, 6 ou 7.

## 27. Preparação arquitetural para a API REST

Documente os contratos necessários para futura integração.

A API deverá permitir, futuramente:

- Envio de imagens.
- Envio de arquivos ZIP e CBZ.
- Processamento de múltiplas imagens.
- Seleção de idioma.
- Seleção de motor.
- Seleção de modo de trabalho.
- Seleção de perfil.
- Criação de tarefas.
- Consulta de progresso.
- Cancelamento.
- Retomada.
- Consulta de resultados.
- Edição manual.
- Retradução seletiva.
- Aprovação.
- Exportação.
- Exclusão de dados.

Planeje operações assíncronas para tarefas longas.

Não mantenha uma requisição HTTP bloqueada durante o processamento integral de uma obra.

O núcleo de tradução deverá continuar independente de frameworks web.

A biblioteca Python, CLI, MCP, API REST e futura interface deverão reutilizar o mesmo motor.

Documente contratos e responsabilidades sem implementar o servidor REST neste checkpoint.

## 28. Preparação arquitetural para sites multiusuário

Documente requisitos futuros de:

- Autenticação.
- Autorização.
- Isolamento por usuário.
- Isolamento por projeto.
- Filas de processamento.
- Workers.
- Limites de concorrência.
- Limites de armazenamento.
- Limites de upload.
- Limites de RAM e VRAM.
- Cancelamento de tarefas.
- Retenção configurável.
- Exclusão de arquivos.
- Logs sem conteúdo privado.
- Monitoramento.
- Distribuição por Docker.
- Execução em CPU e GPU.
- Gerenciamento de modelos.
- Recuperação após falhas.

Não permita que usuários externos forneçam:

- Caminhos arbitrários do servidor.
- Comandos.
- Argumentos de execução.
- Executáveis.
- Modelos arbitrários.
- Configurações internas não autorizadas.

Planeje separação entre dados do usuário e configuração administrativa.

Não confunda segurança local com segurança multiusuário.

Não declare o projeto pronto para exposição pública na internet nesta fase.

## 29. Avaliação privada da obra real

Utilize novamente os sete capítulos fornecidos pelo proprietário.

Entrada:

    M-teste/[obra privada de teste]

Capítulos 251 a 257.

Origem: en.

Destino: pt-BR.

Perfil: pt-BR-v9.

Modo: assistido.

Preserve as saídas anteriores:

    M-teste/[obra privada de teste]-PTBR

    M-teste/[obra privada de teste]-PTBR-004B

Utilize uma nova saída:

    M-teste/[obra privada de teste]-PTBR-004C

Utilize um novo diretório de avaliação:

    M-teste/avaliacao-004C

Valide diretórios existentes antes de utilizar mecanismos de retomada.

Não sobrescreva dados desconhecidos.

Não publique conteúdo privado.

## 30. Estratégia de execução

Execute os trabalhos em etapas.

### Etapa A — Auditoria e segurança

- Auditoria do histórico Git.
- Segurança do motor contextual.
- Verificação de licenças.
- Classificação das unidades.
- Definição das métricas.

### Etapa B — OCR avançado

- Segunda passagem seletiva.
- Detecção de textos ausentes.
- Reconciliação.
- Testes.
- Avaliação piloto.

### Etapa C — União virtual

- Detecção de continuidade.
- Coordenadas.
- Unidades virtuais.
- Renderização distribuída.
- Exportação.
- Retomada.
- Testes.

### Etapa D — Motor híbrido

- Seleção de unidades.
- Comparação dos três motores.
- Validação linguística.
- Avaliação de desempenho.
- Decisão fundamentada sobre o padrão.

### Etapa E — Reconstrução e memória

- Recuperação de unidades.
- Correção de falhas visuais.
- Otimização.
- Limites de recursos.

### Etapa F — Avaliação integral

- Processamento dos sete capítulos.
- Comparação com 004-A e 004-B.
- Verificação dos originais.
- Teste de interrupção e retomada.
- Relatório.

### Etapa G — Documentação

- Roadmap de sete fases.
- Contratos futuros de integração.
- Limitações.
- Relatório final.
- CI.

Não avance para processamento integral se o piloto apresentar regressões graves de segurança.

## 31. Comparação dos motores

Avalie os três motores utilizando um conjunto representativo comum.

Inclua:

- Diálogos curtos.
- Diálogos longos.
- Negações.
- Pronomes.
- Humor.
- Ironia.
- Títulos.
- Técnicas marciais.
- Nomes próprios.
- Onomatopeias.
- Contexto entre balões.
- Frases ambíguas.
- OCR imperfeito.

Registre:

- Fidelidade.
- Fluência.
- Idioma residual.
- Omissões.
- Conteúdo inventado.
- Consistência.
- Alertas.
- Tempo.
- RAM.
- VRAM.
- Necessidade de revisão.

Utilize exemplos sintéticos públicos e amostras privadas mantidas localmente.

Separe avaliações automáticas de avaliações humanas.

Não declare que o motor híbrido é superior apenas pela redução de alertas.

Se possível, prepare uma comparação cega local para avaliação posterior do proprietário.

## 32. Comparações visuais locais

Gere um índice HTML estático e JSON.

Diretório:

    M-teste/avaliacao-004C/comparacoes

Disponibilize, quando pertinente:

- Original.
- Resultado 004-A.
- Resultado 004-B.
- Resultado 004-C.
- OCR inicial.
- OCR adicional.
- Tradução rápida.
- Tradução contextual.
- Tradução híbrida.
- Tradução efetiva.
- Máscaras.
- Alertas.
- Motivos de preservação.
- Diagnóstico de unidades virtuais.

Inclua acertos e problemas.

Inclua exemplos de onomatopeias recuperadas, textos anteriormente ausentes e balões cortados entre arquivos, quando encontrados.

Escape corretamente conteúdo inserido no HTML.

Não carregue recursos externos.

Não publique as comparações privadas.

## 33. Testes obrigatórios

Adicione testes de regressão para:

### OCR

- Segunda passagem seletiva.
- Recuperação de texto incompleto.
- Texto pequeno.
- Texto rotacionado.
- Texto estilizado.
- Onomatopeias.
- Texto ausente na primeira passagem.
- Falsos positivos.
- Deduplicação.
- Limites de tentativas.
- Preservação de correções manuais.

### União virtual

- Balão dividido entre duas imagens.
- Unidade distribuída entre múltiplos arquivos, quando suportada.
- Larguras incompatíveis.
- Fronteiras entre capítulos.
- Falsa continuidade.
- Coordenadas locais e virtuais.
- Máscaras distribuídas.
- Exportação separada.
- Invalidação de dependências.
- Falha durante atualização.
- Recuperação e retomada.

### Tradução

- Seleção do motor.
- Estratégia híbrida.
- Fallback explícito.
- Modelo indisponível.
- Recursos insuficientes.
- Respostas inválidas.
- IDs duplicados.
- Idioma residual.
- Preservação de negações.
- Preservação de traduções aprovadas.

### Segurança

- Argumentos adicionais proibidos.
- Tentativa de alterar host.
- Tentativa de alterar autenticação.
- Proxy e redirecionamento externo.
- Limites de requisição.
- Timeout.
- Encerramento de processos.
- Instruções maliciosas no OCR.
- Isolamento lógico entre projetos.

### Métricas e renderização

- Preservação intencional.
- Preservação por falha.
- Falsos positivos.
- Denominadores corretos.
- Texto parcialmente traduzido.
- Imagens verticais extensas.
- Limites de recursos.
- Preservação dos originais.
- Zero pixels alterados fora das máscaras autorizadas.

Utilize arte sintética própria e frases inventadas nos testes públicos.

## 34. Documentação obrigatória

Atualize os documentos relevantes:

- README.md.
- CLAUDE.md.
- docs/ROADMAP.md.
- docs/ARCHITECTURE.md.
- docs/LIMITATIONS.md.
- docs/VIRTUAL_PAGES.md.
- docs/CONTEXTUAL_TRANSLATION.md.
- docs/TRANSLATION_QUALITY.md.
- docs/QUALITY_CONTROL.md.
- docs/EDITOR_REQUIREMENTS.md.
- docs/JSON_FORMATS.md.
- docs/THIRD_PARTY_LICENSES.md.

Crie, quando pertinente:

- docs/ADVANCED_OCR.md.
- docs/COVERAGE_METRICS.md.
- docs/WEB_INTEGRATION.md.
- docs/MULTIUSER_REQUIREMENTS.md.
- docs/PROMPT_CLAUDE_004C.md.

A ordem publicada no Git deverá ser sanitizada.

Não inclua caminhos privados absolutos, nomes de obras privadas ou trechos extraídos das imagens.

Documente as alterações de esquema e compatibilidade.

## 35. Commits e checkpoints

Trabalhe na branch atual do PR #8.

Realize commits pequenos e verificáveis.

Sugestão de organização:

1. Segurança e auditoria.
2. Classificação e métricas.
3. Segunda passagem OCR.
4. União virtual.
5. Motor híbrido.
6. Reconstrução e otimização.
7. Avaliação integral.
8. Roadmap e documentação.
9. Relatório final.

Verifique os arquivos staged antes de cada commit.

Não utilize git add indiscriminadamente.

Faça push dos checkpoints concluídos.

Não utilize force push.

Atualize a Issue #7 e o PR #8 com informações agregadas.

## 36. Critérios de aceitação

Execute:

- Ruff.
- Ruff format check.
- mypy strict.
- pytest.
- Instalação limpa do wheel.
- CI Windows/Linux.

Confirme o CI do último commit publicado.

A entrega deverá demonstrar:

- Segunda passagem OCR funcional.
- União virtual funcional e opcional.
- Classificação refinada das unidades.
- Métricas transparentes.
- Avaliação real do motor híbrido.
- Preservação dos três motores.
- Preservação dos três modos.
- Melhorias mensuráveis de cobertura.
- Redução ou diagnóstico fundamentado do consumo de memória.
- Preservação das revisões manuais.
- Integridade dos originais.
- Ausência de alterações fora das máscaras.
- Auditoria de privacidade.
- Roadmap atualizado para sete fases.

A meta de 90% permanece um objetivo técnico.

Não invente resultados para satisfazê-la.

## 37. Relatório comparativo final

Atualize o relatório da Fase 4 com uma seção dedicada ao checkpoint 004-C.

Apresente uma comparação entre:

- 004-A.
- 004-B.
- 004-C.

Inclua:

- Quantidade de imagens.
- Unidades OCR.
- Textos recuperados pela segunda passagem.
- Falsos positivos identificados.
- Unidades virtuais.
- Balões recuperados nas fronteiras.
- Cobertura total histórica.
- Cobertura traduzível.
- Cobertura linguística.
- Taxa de conclusão.
- Preservações intencionais.
- Preservações por falha.
- Alertas.
- Idioma residual.
- Tempo por etapa.
- Consumo de memória.
- Comparação dos três motores.
- Resultados da retomada.
- Originais alterados.
- Pixels alterados fora das máscaras.

Apresente também:

- Funcionalidades implementadas.
- Funcionalidades pendentes.
- Licenças verificadas.
- Resultado agregado da auditoria de privacidade.
- Recomendações de remediação, quando necessárias.
- Commits.
- Hashes.
- Links do CI.
- Localização dos resultados privados.
- Limitações.
- Riscos.
- Decisões que dependem do proprietário.

Mantenha detalhes privados exclusivamente nos relatórios locais.

Não declare avaliação humana inexistente.

## 38. Restrições finais

Não faça merge do PR #8.

Não implemente a Fase 5.

Não implemente a API REST neste checkpoint.

Não implemente a interface gráfica definitiva.

Não implemente a infraestrutura web multiusuário antecipadamente.

Não reescreva o histórico Git.

Não utilize force push.

Não apague resultados anteriores.

Não publique materiais privados.

Não desative proteções.

Não substitua silenciosamente traduções revisadas.

Não transforme metas em resultados fictícios.

As melhorias deverão beneficiar qualquer obra compatível com o programa.

Ao concluir, apresente o relatório completo e aguarde a nova auditoria da direção técnica.
