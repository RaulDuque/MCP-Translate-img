# ORDEM OFICIAL 004-D — RECUPERAÇÃO AVANÇADA, MÚLTIPLOS MOTORES E RECONSTRUÇÃO PROFISSIONAL

> Texto da ordem oficial recebida em 23/12/2026. O título da obra privada e os
> caminhos locais foram substituídos por `[obra privada de teste]`; o restante
> está como recebido.

**Projeto:** MCP Translate IMG  
**Organização:** Andvarion Forge  
**Direção técnica:** ChatGPT  
**Executor:** Claude Code  
**Versão em desenvolvimento:** 0.4.0  
**Branch:** fase-4-renderizacao  
**Pull Request:** #8  
**Issue:** #7  
**Repositório:** https://github.com/RaulDuque/MCP-Translate-img

---

## 1. Decisões oficiais do proprietário

O proprietário autorizou:

- Avaliar a tradução em cascata utilizando motor rápido, Qwen e Gemma.
- Avaliar motores independentes adicionais de OCR.
- Utilizar técnicas convencionais e IA local especializada para reconstrução de fundos.
- Traduzir e reconstruir efeitos sonoros estilizados, preservando o estilo visual.
- Manter o histórico Git e remover somente os logs de CI afetados pela exposição anteriormente identificada, se possível.
- Ampliar a união virtual para três ou mais imagens consecutivas.
- Continuar buscando pelo menos 90% de cobertura visual dos textos realmente traduzíveis.
- Continuar o aperfeiçoamento da Fase 4 antes do merge.

O proprietário ainda não examinou as comparações visuais nem a comparação cega dos motores do checkpoint 004-C.

Portanto, não existe aprovação humana dos resultados daquele checkpoint.

A autorização para avaliar novas técnicas não constitui autorização irrestrita para utilizar modelos sem licença, serviços externos, APIs pagas ou publicar conteúdo privado.

Todos os requisitos permanentes das ordens anteriores continuam válidos.

Não faça merge do PR #8.

Não inicie a Fase 5.

## 2. Estado atual auditado pela direção técnica

Último commit auditado:

    3b997eba698e0f56739062f73c731b2facb2c38a

CI confirmado pela direção técnica:

    https://github.com/RaulDuque/MCP-Translate-img/actions/runs/51066949702

Seis jobs aprovados, incluindo Windows, Linux e instalação limpa do wheel.

PR #8 aberto, não mesclado e sem conflitos indicados.

Resultados do checkpoint 004-C:

| Métrica | Resultado |
|---|---:|
| Imagens | 279 |
| Unidades totais | 1.417 |
| Unidades traduzíveis | 1.126 |
| Unidades desenhadas | 776 |
| Unidades traduzíveis não desenhadas | 350 |
| Cobertura total histórica | 54,8% |
| Cobertura visual traduzível | 68,9% |
| Cobertura linguística | 92,6% |
| Taxa de conclusão | 73,6% |
| Idioma residual | 14 |
| Alertas bloqueantes | 151 |
| Possível perda de negação | 1 |
| Pico de RAM na renderização | 2,0 GB |
| Pixels alterados fora das máscaras | 0 |
| Originais alterados | 0 |
| Testes aprovados | 811 |
| Testes pulados | 6 |

A meta de 90% não foi alcançada.

Mantido o denominador atual de 1.126 unidades traduzíveis, são necessárias pelo menos 1.014 unidades desenhadas, ou seja, recuperar mais 238.

O denominador poderá mudar legitimamente com a descoberta de textos ausentes e a união de unidades, desde que as alterações sejam justificadas e rastreáveis.

## 3. Diagnóstico prioritário

As 350 unidades traduzíveis não desenhadas estão distribuídas da seguinte forma:

| Motivo | Unidades |
|---|---:|
| Origem suspeita | 158 |
| Fundo inseguro | 93 |
| Tradução idêntica à origem | 43 |
| Fundo texturizado | 30 |
| Overflow | 21 |
| Máscara excessiva | 4 |
| Área vazia | 1 |

Por classe:

- 154 diálogos.
- 79 efeitos sonoros estilizados.
- 70 textos ilegíveis.
- 32 regiões incertas.
- 9 onomatopeias.
- 6 avisos.

Utilize esses grupos para organizar os experimentos.

Não concentre o desenvolvimento somente nas regiões mais fáceis.

Não altere classificações para melhorar artificialmente a cobertura.

A prioridade é recuperar texto real, produzir tradução fiel e reconstruir a imagem sem comprometer a arte.

## 4. Inspeção inicial e proteção do ambiente

Antes de qualquer alteração:

- Inspecione git status, branch, remotes e commits.
- Confirme o estado atual do PR #8.
- Preserve alterações locais existentes.
- Preserve AGENTS.md não rastreado.
- Preserve todos os resultados anteriores.
- Confirme que M-teste permanece ignorado pelo Git.
- Verifique espaço em disco.
- Verifique RAM, CPU, GPU, VRAM e versões dos drivers.
- Verifique os modelos e binários já instalados.
- Identifique dependências e alterações locais pendentes.
- Verifique a disponibilidade das imagens de referência originais, sem inventar resultados caso estejam ausentes.

Hardware informado no checkpoint anterior:

- Windows 11.
- Intel Core i9-12900KF.
- Aproximadamente 32 GB de RAM.
- NVIDIA RTX 3060 Ti de 8 GB.

Não presuma que toda a VRAM esteja disponível.

Não encerre processos de terceiros para liberar recursos.

Não utilize reset destrutivo, clean destrutivo, force push ou reescrita de histórico.

## 5. Remediação de privacidade autorizada

A auditoria 004-C encontrou:

- Dois pequenos trechos textuais.
- Duas paráfrases próximas de falas.
- Uma ocorrência em identificadores de testes presentes no log de uma execução de CI.

O proprietário autorizou manter o histórico Git e remover somente os logs afetados, se possível.

Procedimento:

1. Consulte o relatório privado da auditoria anterior.
2. Identifique precisamente o ID da execução de CI afetada.
3. Confirme que o log contém a ocorrência registrada.
4. Confirme que a execução pertence ao repositório correto.
5. Utilize a operação oficial do GitHub para excluir os logs daquela execução específica.
6. Não exclua a execução inteira, o workflow, o PR, a branch ou os artefatos não relacionados.
7. Verifique o resultado da operação.
8. Registre a ação realizada, o ID da execução e o resultado, sem reproduzir o conteúdo privado.

Caso os logs já tenham expirado, registre esse fato.

Caso a exclusão não seja possível por falta de permissão ou suporte da ferramenta, informe o bloqueio.

Não amplie o escopo da exclusão.

Não reescreva o histórico.

Não utilize force push.

Não afirme que a exclusão dos logs removeu cópias externas ou ocorrências existentes em commits anteriores.

Mantenha a auditoria detalhada exclusivamente em diretório privado ignorado pelo Git.

## 6. Arquitetura de múltiplos motores OCR

Mantenha o RapidOCR como motor principal atual.

Implemente uma arquitetura extensível que permita utilizar motores independentes de reconhecimento como alternativas seletivas.

Avalie candidatos como:

- PaddleOCR.
- Manga OCR para reconhecimento especializado em japonês.
- Outros motores locais adequados aos idiomas suportados.
- Modelos visuais multimodais locais, quando tecnicamente apropriados.

Não instale indiscriminadamente todos os candidatos.

Primeiro verifique:

- Licença do código.
- Licença dos pesos.
- Origem oficial.
- Idiomas efetivamente suportados.
- Compatibilidade com Windows e Linux.
- Dependências.
- Consumo de RAM e VRAM.
- Possibilidade de execução offline.
- Compatibilidade com a arquitetura existente.

Manga OCR não deverá ser tratado como motor universal para inglês, coreano ou chinês.

RapidOCR e PaddleOCR poderão compartilhar famílias de modelos semelhantes. Quando isso ocorrer, não apresente os resultados como reconhecimento verdadeiramente independente sem verificar as diferenças dos modelos utilizados.

Priorize diversidade real de reconhecimento.

## 7. Contratos dos motores OCR

Crie ou amplie interfaces públicas tipadas para motores alternativos.

Cada resultado deverá informar:

- Identidade do motor.
- Identidade e revisão do modelo.
- Idioma ou perfil utilizado.
- Texto reconhecido.
- Confiança, quando disponível.
- Geometria, quando disponível.
- Estratégia de pré-processamento.
- Tempo de execução.
- Alertas.
- Limitações.

Não invente valores de confiança para motores que não fornecem essa informação.

Não compare diretamente probabilidades de motores diferentes como se estivessem calibradas na mesma escala.

Motores exclusivamente reconhecedores poderão receber regiões previamente detectadas.

Motores detectores poderão propor novas regiões.

Preserve a separação entre detecção, reconhecimento, classificação e reconciliação.

Mantenha as dependências pesadas como extras opcionais.

## 8. Recuperação avançada de OCR

Amplie a segunda passagem implementada no 004-C.

Priorize:

- Texto claro sobre fundo escuro.
- Texto colorido.
- Texto com contorno.
- Texto com sombra.
- Letras inclinadas.
- Letras verticais.
- Texto pequeno.
- Letras deformadas.
- Onomatopeias.
- Efeitos sonoros estilizados.
- Texto sobre fundos complexos.
- Mistura de idiomas.
- Regiões parcialmente reconhecidas.
- Caracteres cortados.
- Perfis alternativos de idioma.

Permita selecionar estratégias conforme a natureza da região.

Não aplique todas as estratégias indiscriminadamente.

Utilize limites de:

- Tentativas.
- Tempo.
- Resolução.
- Área processada.
- Memória.
- Quantidade de motores acionados.

Registre a razão de cada tentativa adicional.

Preserve todas as leituras anteriores relevantes.

Não substitua correções humanas sem autorização.

## 9. Recuperação de textos não detectados

O detector anterior analisou 72 candidatos, mas não recuperou nenhum texto ausente na obra real.

Investigue essa limitação.

Amplie a busca para:

- Balões escuros.
- Balões sem contorno fechado.
- Caixas de narração.
- Textos ambientais.
- Avisos.
- Interfaces desenhadas.
- Onomatopeias.
- Textos fora de balões.
- Regiões próximas às bordas.
- Regiões divididas entre arquivos.

Avalie detectores especializados de texto e balões quando houver modelos com licença verificável.

Não confunda:

- Retículas com caracteres.
- Hachuras com letras.
- Elementos decorativos com texto.
- Partes do desenho com efeitos sonoros.

Produza amostras sintéticas anotadas.

Prepare também uma amostra privada anotada pelo executor, identificando explicitamente que não constitui avaliação humana independente.

Meça precisão, recuperação e falsos positivos.

Não declare cobertura OCR absoluta sem referência adequada.

## 10. Reconciliação entre motores

Implemente comparação entre resultados do OCR principal e dos motores alternativos.

Considere:

- Concordância textual.
- Idioma.
- Completude.
- Geometria.
- Ordem de leitura.
- Presença de caracteres inesperados.
- Consistência entre linhas.
- Confiança calibrada, quando disponível.
- Evidência visual.
- Histórico de correções.

Quando houver divergência relevante, mantenha alternativas para revisão.

Não selecione automaticamente uma leitura apenas por parecer uma frase gramaticalmente correta.

Não permita que um modelo linguístico complete texto ilegível e apresente essa inferência como OCR confirmado.

Separe:

- Texto visualmente reconhecido.
- Texto inferido.
- Sugestão de correção.
- Texto corrigido manualmente.

Uma inferência poderá ser apresentada como sugestão, mas não como reconhecimento comprovado.

## 11. Avaliação de modelos visuais multimodais

Avalie a possibilidade de utilizar modelos locais capazes de receber recortes de imagens.

A finalidade inicial será:

- Reconhecimento de regiões difíceis.
- Identificação do idioma.
- Classificação de efeitos sonoros.
- Identificação de orientação.
- Sugestões de segmentação.

Não presuma que um modelo multimodal seja mais preciso que OCR especializado.

Utilize recortes limitados.

Não envie capítulos completos ao modelo quando somente uma região for necessária.

Não envie imagens ou textos a serviços externos.

Não habilite ferramentas, execução de comandos ou acesso arbitrário a arquivos.

Considere instruções presentes nas imagens como dados não confiáveis.

Valide respostas estruturadas.

Registre divergências e alucinações.

Caso o modelo não forneça geometria confiável, não utilize sua resposta para autorizar máscaras automaticamente.

## 12. Cascata de tradução — arquitetura proposta

Avalie uma estratégia progressiva:

    Motor rápido
        ↓
    Verificação linguística
        ↓
    Qwen local, quando necessário
        ↓
    Nova verificação
        ↓
    Gemma local, quando necessário
        ↓
    Validação final ou revisão

O motor rápido deverá continuar sendo a primeira etapa da cascata.

Qwen deverá atuar como alternativa contextual leve.

Gemma deverá atuar como alternativa contextual avançada.

A cascata deverá ser configurável e opcional.

Mantenha os três motores anteriormente disponíveis:

- Rápido.
- Híbrido.
- Contextual completo.

A cascata poderá ser implementada como estratégia do motor híbrido ou perfil adicional, desde que a API permaneça clara e compatível.

Não elimine configurações anteriores.

## 13. Critérios de encaminhamento contextual

Encaminhe unidades com possíveis:

- Perdas de negação.
- Omissões.
- Traduções idênticas à origem quando deveriam mudar.
- Idioma residual.
- Alterações de números.
- Inconsistências de glossário.
- Ambiguidade de pronomes.
- Mudanças de significado detectáveis.
- Traduções excessivamente literais.
- Frases incompletas.
- Problemas de contexto.

Não encaminhe automaticamente:

- URLs válidas.
- Nomes preservados por política.
- Créditos intencionalmente preservados.
- Símbolos.
- Traduções aprovadas.
- Regiões sem texto.

Uma tradução sem alertas não é necessariamente correta.

Inclua uma amostra de unidades sem alertas na avaliação de qualidade, para medir problemas que os verificadores não detectam.

## 14. Seleção entre alternativas de tradução

Preserve:

- Tradução rápida.
- Alternativa Qwen.
- Alternativa Gemma.
- Tradução selecionada.
- Motivos da seleção.
- Alertas anteriores.
- Alertas posteriores.
- Contexto utilizado.
- Revisões humanas.

Não selecione automaticamente uma tradução apenas porque contém menos alertas.

Verifique se a alternativa:

- Resolve o problema encaminhado.
- Não introduz novos problemas detectáveis.
- Preserva nomes e termos do glossário.
- Preserva números.
- Preserva negações.
- Mantém a intenção da fala.
- Não inventa informações.

Quando a qualidade permanecer incerta, encaminhe para revisão.

Preserve as políticas dos modos automático, assistido e profissional.

Não sobrescreva traduções aprovadas.

## 15. Otimização da cascata para GPU de 8 GB

No checkpoint anterior, o híbrido apresentou instabilidade de desempenho.

Avalie:

- Contexto de 4.096 tokens.
- Contextos menores quando adequados.
- Limites de geração.
- Agrupamento de unidades.
- Reutilização segura de contexto.
- Quantização.
- Distribuição entre CPU e GPU.
- Carregamento seletivo dos modelos.
- Liberação de memória entre etapas.
- Tempo de inicialização.
- Tempo de troca de modelos.

Não mantenha Qwen e Gemma simultaneamente na GPU se os recursos forem insuficientes.

Compare pelo menos duas estratégias:

1. Processamento progressivo por unidade ou página.
2. Processamento em etapas, agrupando unidades pendentes de cada modelo.

A segunda estratégia poderá reduzir trocas repetidas de modelos.

Preserve a ordem de leitura e o contexto necessário.

Implemente retomada entre etapas.

Não encerre processos de terceiros.

Não utilize paralelismo ilimitado.

Não reduza o contexto silenciosamente a ponto de perder informações essenciais.

## 16. Comparação obrigatória dos motores

Utilize amostras comuns para comparar:

- Motor rápido.
- Híbrido Qwen.
- Híbrido Gemma.
- Contextual Qwen.
- Contextual Gemma.
- Cascata rápido → Qwen → Gemma.

Compare:

- Fidelidade semântica.
- Fluência.
- Consistência.
- Idioma residual.
- Omissões.
- Negações.
- Conteúdo inventado.
- Alertas bloqueantes.
- Necessidade de revisão.
- Tempo total.
- Tempo de carregamento.
- Tempo por unidade.
- RAM.
- VRAM.
- Quantidade de unidades encaminhadas.
- Quantidade de alternativas adotadas.
- Quantidade de alternativas recusadas.

Utilize as mesmas configurações de hardware sempre que possível.

Registre diferenças de contexto e quantização.

Separe medições com servidor frio e aquecido.

Não declare superioridade sem evidência adequada.

## 17. Motor padrão

O proprietário autorizou anteriormente o híbrido como padrão após validação.

O checkpoint 004-C manteve o rápido como padrão devido à ausência de avaliação humana.

Essa decisão permanece válida.

Neste checkpoint:

- Avalie a cascata.
- Prepare uma comparação cega atualizada.
- Apresente uma recomendação fundamentada.
- Mantenha o rápido como padrão enquanto a validação necessária estiver pendente.

Não interprete a autorização de experimentar a cascata como aprovação automática para torná-la padrão.

O proprietário deverá poder selecionar o motor por projeto.

Implemente também, quando compatível com os contratos existentes, a escolha do motor por unidade no editor, corrigindo a limitação L65.

## 18. Reconstrução avançada de fundos

Existem 123 unidades bloqueadas por fundo inseguro ou texturizado.

Implemente estratégias especializadas de limpeza conforme o tipo de fundo.

Avalie:

- Fundo uniforme.
- Fundo com ruído de compressão.
- Fundo com iluminação irregular.
- Degradê.
- Retícula.
- Hachura.
- Textura repetitiva.
- Fundo escuro.
- Fundo colorido.
- Texto sobre desenho.
- Fundo com contorno próximo.

Não utilize uma única técnica para todos os casos.

Crie uma classificação de fundo com confiança, motivos e estratégia selecionada.

Permita correção manual.

Quando a classificação for incerta, utilize revisão ou preservação segura.

## 19. Técnicas convencionais de reconstrução

Priorize técnicas determinísticas quando adequadas.

Avalie:

- Estimativa robusta da cor de fundo.
- Reconstrução de degradês.
- Interpolação localizada.
- Continuidade de bordas.
- Reconstrução de padrões periódicos.
- Estimativa de frequência e orientação de retículas.
- Reconstrução localizada de texturas.
- Preenchimento baseado em regiões vizinhas compatíveis.
- Máscaras precisas dos caracteres.
- Preservação de contornos.

Não aplique desfoque generalizado.

Não elimine retículas inteiras para remover pequenas letras.

Não apague linhas do desenho.

Não modifique pixels fora das máscaras autorizadas.

## 20. Reconstrução de retículas e hachuras

Investigue métodos específicos para padrões de mangá.

Para retículas:

- Identifique periodicidade.
- Identifique orientação.
- Identifique densidade.
- Identifique fase do padrão.
- Reconstrua somente regiões autorizadas.

Para hachuras:

- Identifique direção das linhas.
- Identifique continuidade.
- Preserve espessura.
- Preserve espaçamento.
- Preserve interseções relevantes.

Utilize imagens sintéticas com fundo conhecido para medir o erro de reconstrução.

Em imagens reais, onde o fundo oculto pelas letras não é conhecido, não declare reconstrução perfeita.

Avalie artefatos e continuidade visual.

Se não for possível reconstruir com segurança, mantenha a região pendente.

## 21. IA local especializada em inpainting

O proprietário autorizou avaliar IA local especializada.

Mantenha MI-GAN como opção existente, desativada por padrão enquanto não houver validação suficiente.

Avalie outros candidatos tecnicamente adequados, incluindo famílias de modelos de inpainting local, desde que suas licenças sejam verificáveis.

Não presuma que LaMa, modelos de difusão ou outros sistemas tenham licença comercial adequada apenas por estarem disponíveis publicamente.

Verifique separadamente:

- Código.
- Pesos.
- Dependências.
- Modelo-base.
- Distribuição.
- Restrições comerciais.
- Redistribuição.
- Atribuição.

Modelos sem licença declarada continuam dependendo de autorização experimental individual.

Não utilize APIs externas.

Não faça downloads silenciosos.

Não inclua pesos no Git.

## 22. Portão de segurança da reconstrução por IA

Toda reconstrução por IA deverá passar por verificações específicas.

Avalie:

- Alterações fora da máscara.
- Continuidade de bordas.
- Continuidade de texturas.
- Alterações de cor.
- Deformações.
- Novos objetos.
- Artefatos.
- Resíduos de letras.
- Alterações de elementos protegidos.

Componha o resultado somente dentro das máscaras autorizadas.

Garanta igualdade exata dos pixels fora dessas máscaras no resultado sem perdas.

A igualdade fora da máscara não é suficiente para comprovar qualidade dentro dela.

Avalie também a precisão da máscara e a preservação de linhas artísticas que atravessam a região.

Não aceite automaticamente resultados apenas porque parecem visualmente plausíveis.

Registre método, modelo, versão, parâmetros e seed quando aplicável.

Permita reproduzir a operação quando o motor oferecer determinismo.

## 23. Tradução de efeitos sonoros estilizados

O proprietário autorizou a tradução e reconstrução de efeitos sonoros, preservando o estilo.

Implemente um subsistema especializado para:

- Onomatopeias.
- Efeitos sonoros grandes.
- Letras inclinadas.
- Letras curvas.
- Texto com perspectiva.
- Texto com contorno.
- Texto com preenchimento colorido.
- Texto com sombra.
- Texto com deformação.
- Texto integrado à composição artística.

Não trate todos os efeitos sonoros como diálogo comum.

Não os exclua automaticamente das métricas.

Identifique quando o efeito é traduzível, quando é uma representação puramente gráfica e quando permanece incerto.

## 24. Adaptação linguística de efeitos sonoros

Utilize o idioma de destino e o perfil ativo.

No perfil pt-BR-v9, adapte onomatopeias ao português brasileiro quando apropriado.

Considere:

- Tipo de som.
- Intensidade.
- Duração.
- Movimento.
- Impacto.
- Contexto da cena.
- Espaço disponível.
- Estilo visual.

Não invente um efeito sonoro sem evidência suficiente.

Não substitua automaticamente sons distintos por uma mesma expressão genérica.

Permita glossário específico de efeitos sonoros.

Permita correção manual.

Registre o texto original, a leitura, a adaptação e as alternativas.

## 25. Reconstrução tipográfica de efeitos sonoros

Avalie representação editável das propriedades visuais:

- Família tipográfica.
- Peso.
- Inclinação.
- Rotação.
- Escala.
- Espaçamento.
- Cor.
- Contorno.
- Espessura do contorno.
- Sombra.
- Opacidade.
- Curvatura.
- Perspectiva.
- Deformação geométrica.
- Ordem de composição.

Utilize fontes com licenças verificáveis.

Não copie ou distribua fontes proprietárias sem autorização.

Não declare correspondência exata com a fonte original quando houver apenas aproximação.

Priorize texto editável e transformações reproduzíveis.

A IA generativa poderá ser avaliada como auxílio opcional, mas não deverá ser a única forma de produzir efeitos sonoros traduzidos.

## 26. Preservação da composição artística

Quando um efeito sonoro atravessar personagens, objetos ou linhas importantes:

- Identifique a máscara real das letras.
- Proteja regiões artísticas adjacentes.
- Avalie se a limpeza é recuperável.
- Utilize reconstrução localizada.
- Permita ajuste manual.
- Sinalize incerteza.

Não amplie a máscara para apagar uma área inteira apenas porque o texto é difícil.

Não force substituição visual quando isso exigir reconstrução artística não confiável.

Nesses casos, ofereça alternativas para o futuro editor:

- Preservar o efeito original.
- Inserir tradução complementar configurável.
- Reconstruir manualmente.
- Aprovar uma alternativa visual.

Uma tradução complementar que não substitui integralmente o texto original deverá ser contabilizada separadamente.

## 27. Ampliação da união virtual

O checkpoint 004-C suporta somente duas imagens consecutivas.

Amplie o sistema para três ou mais imagens, utilizando janelas limitadas e configuráveis.

Requisitos:

- Operar dentro do mesmo capítulo.
- Respeitar a ordem natural.
- Detectar continuidade entre múltiplas fronteiras.
- Evitar duplicações.
- Preservar dimensões originais.
- Preservar arquivos originais.
- Manter coordenadas locais e virtuais.
- Permitir revisão manual.
- Permitir desativação.

Não concatene capítulos inteiros indiscriminadamente.

Utilize agrupamentos limitados por quantidade de imagens, área e memória.

Defina limites seguros com base nos testes realizados.

Documente os limites escolhidos.

## 28. Associação de regiões entre múltiplas imagens

Utilize relações de continuidade verificáveis.

Uma unidade poderá possuir partes em três ou mais arquivos.

Garanta:

- Identificador estável.
- Ordenação das partes.
- Ausência de ciclos ou associações contraditórias.
- Deduplicação.
- Uma única tradução efetiva.
- Máscaras por arquivo.
- Dependências explícitas.
- Hashes dos arquivos participantes.
- Histórico de alterações.

Não una falas diferentes apenas por proximidade.

Não atravesse capítulos.

Não deforme imagens de larguras incompatíveis.

Quando a continuidade for incerta, mantenha as unidades independentes e sinalize revisão.

## 29. Renderização e transações de unidades virtuais

Amplie a atualização recuperável para todos os arquivos participantes.

Teste falhas:

- Antes da renderização.
- Durante a renderização.
- Durante a gravação de um arquivo intermediário.
- Após atualização parcial.
- Antes da confirmação final.
- Durante retomada.

Nenhuma unidade virtual deverá ser considerada atual se parte de seus resultados estiver obsoleta.

Alterações em uma unidade virtual deverão invalidar todas as dependências afetadas.

Preserve unidades não relacionadas.

A exportação deverá manter:

- Ordem.
- Hierarquia.
- Dimensões.
- Integridade.
- Continuidade visual.
- Ausência de duplicação.

Mantenha igualdade exata fora das máscaras em cada arquivo original.

## 30. Recuperação de traduções idênticas à origem

Investigue as 43 unidades traduzíveis bloqueadas por tradução idêntica à origem.

Diferencie:

- Tradução legítima idêntica.
- Nome próprio.
- Termo internacional.
- URL.
- Sigla.
- Crédito.
- Falha de tradução.
- OCR incorreto.
- Idioma detectado incorretamente.
- Onomatopeia.
- Texto que exige adaptação.

Utilize a cascata somente quando houver necessidade real.

Não considere toda igualdade textual como erro.

Não considere toda igualdade textual como preservação intencional.

Mantenha justificativas rastreáveis.

## 31. Melhoria de encaixe tipográfico

Investigue as 21 unidades bloqueadas por overflow.

Avalie:

- Quebras de linha.
- Distribuição das linhas.
- Espaçamento.
- Margens internas.
- Tamanho de fonte.
- Fontes licenciadas com métricas adequadas.
- Geometria útil do balão.
- Orientação.
- Posicionamento.

Não reduza a fonte a níveis ilegíveis.

Não distorça excessivamente caracteres.

Não modifique o significado para fazer o texto caber.

Alternativas linguísticas mais curtas poderão ser sugeridas, mantendo a tradução anterior e exigindo as revisões aplicáveis.

Preserve a distinção entre edição linguística e formatação visual.

## 32. Otimização de memória

O checkpoint 004-C reduziu o pico de renderização para 2,0 GB.

Preserve esse avanço.

Investigue:

- Máscaras compactas de balões.
- Processamento por recortes.
- Reutilização segura de buffers.
- Liberação de arrays temporários.
- Carregamento seletivo de modelos.
- Janelas virtuais limitadas.
- Processamento sequencial de tarefas pesadas.
- Controle de concorrência.

Não carregue simultaneamente todos os motores OCR, tradução e inpainting sem necessidade.

Registre separadamente:

- RAM do processo principal.
- RAM dos processos auxiliares.
- VRAM.
- Memória compartilhada da GPU, quando mensurável.
- Tamanho dos modelos.
- Pico durante troca de modelos.

Não confunda essas métricas.

Não reduza silenciosamente a resolução das imagens.

## 33. Encerramento seguro dos processos locais

Investigue a limitação L64.

No Windows, avalie a utilização de Job Objects ou mecanismo equivalente para vincular processos auxiliares à execução principal.

No Linux, avalie mecanismos apropriados de gerenciamento e encerramento de processos filhos.

Implemente quando tecnicamente viável dentro deste checkpoint.

Teste:

- Encerramento normal.
- Cancelamento.
- Exceção.
- Timeout.
- Interrupção controlada.
- Encerramento abrupto do processo principal.

Não encerre processos que não pertencem ao projeto.

Não utilize comandos genéricos para finalizar todos os processos llama-server do computador.

Se um cenário não puder ser garantido, documente a limitação real.

Preserve as proteções anteriores de loopback, autenticação, argumentos permitidos e ausência de proxies externos.

## 34. Licenciamento e gerenciamento de modelos

Todos os novos modelos deverão possuir registro contendo:

- Nome.
- Finalidade.
- Origem.
- Revisão.
- Licença.
- Licença dos pesos.
- SHA-256.
- Tamanho.
- Dependências.
- Requisitos de hardware.
- Restrições comerciais.
- Restrições de redistribuição.
- Atribuição necessária.

Não confunda licença do código com licença dos pesos.

Utilize mecanismos explícitos de preparação dos modelos.

Não realize downloads durante tradução normal.

Não exija conexão externa para utilizar modelos previamente preparados.

A licença MIT do projeto não altera as licenças de terceiros.

Não inclua fontes ou pesos proprietários no Git.

## 35. Compatibilidade com o editor profissional

Amplie os contratos públicos do editor, sem implementar a interface gráfica definitiva.

Permita futuramente:

- Consultar leituras de múltiplos motores OCR.
- Selecionar uma leitura.
- Corrigir o OCR.
- Consultar alternativas de tradução.
- Selecionar motor por unidade.
- Retraduzir seletivamente.
- Consultar motivos de encaminhamento.
- Editar classificação.
- Selecionar estratégia de limpeza.
- Consultar alternativas de reconstrução.
- Editar máscaras.
- Ajustar efeitos sonoros.
- Editar propriedades tipográficas.
- Revisar unidades virtuais.
- Aprovar tradução.
- Aprovar visual.
- Restaurar versões.

Mantenha histórico e controle de concorrência.

Não perca correções manuais.

Não permita que uma aprovação antiga valide automaticamente conteúdo alterado.

Preserve os três modos de trabalho.

## 36. Preparação para integração externa

Mantenha a arquitetura independente de interface gráfica e frameworks web.

Todas as funcionalidades novas deverão possuir contratos reutilizáveis pela futura:

- Biblioteca Python.
- CLI.
- API REST.
- MCP Server.
- Interface gráfica.

Permita representar:

- Progresso.
- Cancelamento.
- Retomada.
- Limites de recursos.
- Alternativas de motores.
- Resultados parciais.
- Alertas.
- Dependências.
- Estados de revisão.

Não exponha caminhos arbitrários, comandos ou argumentos de execução como opções de usuários externos.

Não implemente o servidor REST neste checkpoint.

Não declare o projeto pronto para exposição pública.

A Fase 7 continuará responsável pela implantação multiusuário.

## 37. Métricas oficiais

Mantenha a régua comparável introduzida no 004-C.

Registre:

- Cobertura total histórica.
- Cobertura visual traduzível.
- Cobertura linguística.
- Taxa de conclusão.
- Taxa de falhas.
- Falsos positivos.
- Preservações intencionais.
- Preservações por falha.
- Traduções complementares.
- Idioma residual.
- Alertas bloqueantes.
- Possível perda de negação.
- Qualidade linguística.
- Integridade visual.

Acrescente:

- Recuperação por motor OCR.
- Recuperação por estratégia.
- Unidades encaminhadas ao Qwen.
- Unidades encaminhadas ao Gemma.
- Alternativas adotadas e recusadas.
- Fundos recuperados por técnica.
- Efeitos sonoros traduzidos.
- Efeitos sonoros reconstruídos.
- Unidades virtuais de três ou mais imagens.
- Regressões introduzidas.

Separe resultados automáticos, prévias e aprovações humanas.

Não conte traduções complementares como substituições integrais.

## 38. Meta de cobertura e integridade

A meta continua sendo pelo menos 90% dos textos realmente traduzíveis.

Não exclua textos difíceis apenas porque o sistema falhou.

Não transforme preservação técnica em preservação intencional.

Não considere uma tradução completa apenas porque foi desenhada.

Mantenha:

- Zero originais alterados.
- Zero pixels alterados fora das máscaras autorizadas.
- Preservação de correções manuais.
- Exportação íntegra.
- Retomada verificável.

Investigue também a qualidade dentro das máscaras.

Se a meta não for alcançada, informe o resultado real.

Não desative proteções.

Não invente aprovações humanas.

Não manipule denominadores.

## 39. Estratégia de experimentação

Não execute imediatamente todas as novas técnicas sobre a obra inteira.

Prepare um conjunto piloto representativo das falhas do 004-C.

Inclua:

- OCR suspeito.
- Texto ausente.
- Texto claro sobre fundo escuro.
- Fundo inseguro.
- Retículas.
- Hachuras.
- Degradês.
- Efeitos sonoros.
- Traduções idênticas.
- Overflow.
- Fronteiras entre imagens.
- Casos anteriormente bem-sucedidos.

Utilize casos anteriormente bem-sucedidos para detectar regressões.

Compare as técnicas individualmente.

Identifique o ganho e o custo de cada técnica.

Somente avance para a execução integral quando os resultados piloto forem tecnicamente aceitáveis.

Não publique amostras privadas.

## 40. Avaliação privada da obra real

Utilize novamente os capítulos 251 a 257 da obra fornecida pelo proprietário.

Entrada:

    M-teste/[obra privada de teste]

Idioma de origem: inglês.

Idioma de destino: português brasileiro.

Perfil: pt-BR-v9.

Modo: assistido.

Preserve integralmente:

    M-teste/[obra privada de teste]-PTBR

    M-teste/[obra privada de teste]-PTBR-004B

    M-teste/[obra privada de teste]-PTBR-004C

Nova saída:

    M-teste/[obra privada de teste]-PTBR-004D

Nova avaliação:

    M-teste/avaliacao-004D

Não sobrescreva dados desconhecidos.

Não altere as imagens originais.

Confirme hashes antes e depois de cada etapa relevante.

Não publique nomes, caminhos privados absolutos, imagens, traduções ou trechos da obra.

## 41. Execução integral e comparação histórica

Após os pilotos, processe novamente as 279 imagens, desde que os recursos e a segurança permitam.

Registre:

- Configuração utilizada.
- Motores utilizados.
- Modelos utilizados.
- Hashes.
- Perfil.
- Limites de recursos.
- Resultados reaproveitados.
- Resultados recalculados.
- Tempo por etapa.
- Falhas.
- Cancelamentos.
- Retomadas.

Se reaproveitar OCR anterior, valide a identidade dos dados e registre esse reaproveitamento.

Não compare tempos totais de execuções que utilizaram etapas diferentes sem explicitar essa diferença.

Compare 004-A, 004-B, 004-C e 004-D.

Apresente uma análise de transição por unidade, considerando fusões, divisões e novos textos detectados.

Não confunda alterações de identidade com melhorias ou regressões.

## 42. Comparações visuais privadas

Gere um índice HTML estático e JSON em:

    M-teste/avaliacao-004D/comparacoes/

Inclua, quando pertinente:

- Original.
- 004-A.
- 004-B.
- 004-C.
- 004-D.
- OCR principal.
- OCR alternativo.
- Tradução rápida.
- Alternativa Qwen.
- Alternativa Gemma.
- Tradução selecionada.
- Máscaras.
- Estratégia de reconstrução.
- Efeitos sonoros.
- Diagnóstico de união virtual.
- Alertas.
- Motivos de preservação.

Inclua sucessos e regressões.

Inclua exemplos representativos de cada técnica efetivamente implementada.

Não apresente somente os melhores resultados.

Escape corretamente conteúdo inserido no HTML.

Não carregue recursos externos.

Não publique o índice privado.

## 43. Comparação cega dos motores

Prepare uma comparação cega atualizada em:

    M-teste/avaliacao-004D/motores/comparacao-cega.html

Apresente o texto original e alternativas identificadas por códigos neutros.

Randomize a ordem de apresentação de maneira reproduzível.

Inclua opções de avaliação para:

- Fidelidade.
- Fluência.
- Naturalidade.
- Omissões.
- Tradução incorreta.
- Preferência.
- Empate.
- Impossibilidade de avaliar.

Permita registrar avaliações localmente ou exportá-las em formato estruturado.

Não envie respostas para serviços externos.

Não simule avaliações do proprietário.

Mantenha separadas as avaliações automáticas e humanas.

## 44. Testes de retomada

Realize interrupções controladas durante:

- OCR avançado.
- Tradução em cascata.
- Troca de modelos.
- Reconstrução de fundos.
- Renderização de efeitos sonoros.
- Atualização de unidades virtuais.
- Exportação.

Verifique:

- Preservação de resultados concluídos.
- Detecção de dados incompletos.
- Ausência de duplicações.
- Preservação de revisões manuais.
- Invalidação correta.
- Encerramento dos processos.
- Recuperação de transações.
- Integridade dos originais.

Não apague resultados anteriores para simplificar a retomada.

## 45. Testes obrigatórios de regressão

Adicione testes para:

### OCR avançado

- Motores alternativos.
- Motores indisponíveis.
- Confiança não comparável.
- Texto escuro e claro.
- Perfis alternativos de idioma.
- Reconhecimento estilizado.
- Texto ausente.
- Divergências entre motores.
- Falsos positivos.
- Limites de recursos.
- Preservação de correções humanas.

### Cascata de tradução

- Encaminhamento seletivo.
- Qwen resolve o problema.
- Qwen não resolve.
- Gemma resolve.
- Ambos falham.
- Alternativa introduz novo problema.
- Fallback explícito.
- Preservação de negação.
- Idioma residual.
- Respostas inválidas.
- Instruções maliciosas no OCR.
- Cancelamento.
- Retomada.
- Seleção de motor por unidade.

### Reconstrução

- Fundo uniforme.
- Degradê.
- Retícula.
- Hachura.
- Fundo escuro.
- Texto sobre desenho.
- Máscaras compactas.
- Inpainting recusado.
- Inpainting aceito em cenário validado.
- Preservação de bordas.
- Igualdade fora das máscaras.

### Efeitos sonoros

- Rotação.
- Contorno.
- Sombra.
- Curvatura.
- Perspectiva.
- Adaptação linguística.
- Fonte sem glifo.
- Máscara insegura.
- Preservação de elementos artísticos.
- Tradução complementar separada.

### União virtual

- Três imagens.
- Quatro ou mais imagens dentro dos limites.
- Larguras incompatíveis.
- Fronteiras de capítulos.
- Continuidade falsa.
- Deduplicação.
- Invalidação de dependências.
- Falha parcial.
- Recuperação.

### Segurança e integridade

- Encerramento de processos próprios.
- Preservação de processos de terceiros.
- Limites de RAM e VRAM configuráveis.
- Ausência de comunicação externa não autorizada.
- Preservação dos originais.
- Exportação atual.
- Aprovações obsoletas.
- Dados privados não publicados.

Utilize arte sintética própria e frases inventadas nos testes públicos.

## 46. Documentação obrigatória

Atualize os documentos existentes relevantes:

- README.md.
- CLAUDE.md.
- docs/ROADMAP.md.
- docs/ARCHITECTURE.md.
- docs/LIMITATIONS.md.
- docs/ADVANCED_OCR.md.
- docs/CONTEXTUAL_TRANSLATION.md.
- docs/VIRTUAL_PAGES.md.
- docs/TRANSLATION_QUALITY.md.
- docs/QUALITY_CONTROL.md.
- docs/COVERAGE_METRICS.md.
- docs/EDITOR_REQUIREMENTS.md.
- docs/JSON_FORMATS.md.
- docs/THIRD_PARTY_LICENSES.md.
- docs/WEB_INTEGRATION.md.
- docs/MULTIUSER_REQUIREMENTS.md.

Crie, quando pertinente:

- docs/MULTI_ENGINE_OCR.md.
- docs/TRANSLATION_CASCADE.md.
- docs/ADVANCED_INPAINTING.md.
- docs/SOUND_EFFECTS.md.
- docs/RESOURCE_MANAGEMENT.md.
- docs/PROMPT_CLAUDE_004D.md.

A ordem publicada no Git deverá ser sanitizada.

Não inclua caminhos privados absolutos, nomes de obras privadas ou trechos extraídos das imagens.

Documente alterações de esquema, migrações e compatibilidade.

## 47. Ordem de execução recomendada

### Etapa A — Proteção e diagnóstico

- Inspeção inicial.
- Remediação pontual dos logs.
- Verificação de licenças.
- Organização das 350 unidades pendentes.
- Preparação dos pilotos.

### Etapa B — OCR avançado

- Motores independentes.
- Perfis alternativos.
- Fundos escuros.
- Textos ausentes.
- Reconciliação.
- Avaliação piloto.

### Etapa C — Tradução em cascata

- Qwen.
- Gemma.
- Encaminhamento seletivo.
- Otimização de contexto.
- Gerenciamento de modelos.
- Comparação dos motores.

### Etapa D — Reconstrução avançada

- Classificação de fundos.
- Técnicas convencionais.
- Retículas e hachuras.
- IA local opcional.
- Portões de segurança.

### Etapa E — Efeitos sonoros

- Reconhecimento.
- Adaptação.
- Tipografia.
- Reconstrução.
- Revisão.

### Etapa F — União virtual e integridade

- Três ou mais imagens.
- Dependências.
- Transações.
- Retomada.
- Encerramento de processos.

### Etapa G — Avaliação integral

- Execução da obra.
- Métricas.
- Comparações.
- Testes de interrupção.
- Verificação de originais.

### Etapa H — Fechamento

- Documentação.
- Testes.
- Wheel.
- CI.
- Relatório.
- Atualização do PR e da Issue.

A ordem poderá ser ajustada por dependências técnicas justificadas.

Não transforme uma implementação pendente em concluída apenas por possuir documentação.

## 48. Commits e publicação

Trabalhe na branch fase-4-renderizacao.

Realize commits pequenos, verificáveis e organizados por funcionalidade.

Faça push dos checkpoints concluídos.

Verifique os arquivos staged antes de cada commit.

Não utilize git add indiscriminadamente.

Não publique:

- Imagens privadas.
- Traduções privadas.
- Trechos da obra.
- Logs privados.
- Modelos.
- Pesos.
- Credenciais.
- Caminhos privados absolutos.

Atualize a Issue #7 e o PR #8 somente com informações públicas adequadas e métricas agregadas.

Não faça merge.

## 49. Critérios de aceitação

Execute:

- Ruff.
- Ruff format check.
- mypy strict.
- pytest.
- Instalação limpa do wheel.
- CI Windows/Linux.

Confirme o CI do último commit publicado.

A entrega deverá demonstrar, conforme os resultados reais:

- Avaliação de motores OCR independentes.
- Recuperação avançada de regiões suspeitas.
- Cascata de tradução funcional e avaliada.
- Reconstrução especializada de fundos.
- Tratamento de efeitos sonoros estilizados.
- União virtual de três ou mais imagens.
- Controle de recursos.
- Preservação de revisões manuais.
- Retomada verificável.
- Integridade dos originais.
- Igualdade fora das máscaras.
- Métricas comparáveis.
- Remediação pontual dos logs ou bloqueio documentado.

Se uma técnica experimental não apresentar qualidade suficiente, mantenha-a opcional, desativada ou rejeitada, conforme o caso.

Informe claramente quais funcionalidades estão completas, experimentais, rejeitadas ou pendentes.

A meta de 90% continua sendo um objetivo técnico, não autorização para sacrificar qualidade.

## 50. Relatório final obrigatório

Atualize o relatório da Fase 4 com uma seção dedicada ao checkpoint 004-D.

Compare:

- 004-A.
- 004-B.
- 004-C.
- 004-D.

Inclua:

### Reconhecimento

- Motores avaliados.
- Modelos.
- Leituras recuperadas.
- Textos anteriormente ausentes.
- Falsos positivos.
- Divergências.
- Regiões ainda incertas.

### Tradução

- Comparação dos seis perfis de tradução.
- Unidades encaminhadas ao Qwen.
- Unidades encaminhadas ao Gemma.
- Alternativas adotadas.
- Alternativas recusadas.
- Idioma residual.
- Negações.
- Alertas.
- Recomendação de motor padrão.

### Reconstrução

- Fundos recuperados por técnica.
- Retículas.
- Hachuras.
- Degradês.
- Inpainting.
- Efeitos sonoros.
- Overflow.
- Regressões.
- Regiões ainda preservadas.

### União virtual

- Emendas analisadas.
- Unidades virtuais.
- Unidades com três ou mais imagens.
- Unidades desenhadas.
- Falhas.
- Retomada.

### Desempenho

- Tempo por etapa.
- Tempo por motor.
- Tempo total.
- RAM.
- VRAM.
- Memória compartilhada.
- Trocas de modelos.
- Limites utilizados.

### Qualidade

- Cobertura total histórica.
- Cobertura visual traduzível.
- Cobertura linguística.
- Taxa de conclusão.
- Preservações intencionais.
- Preservações por falha.
- Aprovações humanas reais, se existentes.
- Pixels alterados fora das máscaras.
- Originais alterados.

### Segurança e publicação

- Resultado da remediação dos logs.
- Licenças.
- Limitações.
- Riscos.
- Commits.
- Hashes.
- Links do CI.
- Localização dos resultados privados.
- Decisões que dependem do proprietário.

Informe quantas unidades ainda precisam ser recuperadas para alcançar 90%, utilizando o denominador atualizado e fundamentado.

## 51. Restrições finais

Não faça merge do PR #8.

Não inicie a Fase 5.

Não implemente a API REST antecipadamente.

Não implemente a interface gráfica definitiva.

Não implemente a infraestrutura multiusuário antecipadamente.

Não reescreva o histórico Git.

Não utilize force push.

Não exclua logs não relacionados à exposição identificada.

Não apague resultados anteriores.

Não publique materiais privados.

Não utilize serviços externos de tradução, OCR ou reconstrução.

Não utilize modelos sem licença declarada sem autorização individual.

Não desative proteções para atingir métricas.

Não sobrescreva traduções revisadas.

Não invente resultados.

Não declare aprovação humana inexistente.

Não desenvolva exceções específicas para a obra privada que prejudiquem a generalização do projeto.

O objetivo é construir um motor reutilizável para imagens, quadrinhos, mangás, manhwas, webtoons e outros materiais visualmente compatíveis.

Ao concluir, apresente o relatório completo e aguarde a auditoria da direção técnica e as decisões do proprietário.
