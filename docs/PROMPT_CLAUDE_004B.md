# ORDEM OFICIAL 004-B — QUALIDADE LINGUÍSTICA, COBERTURA VISUAL E TRADUÇÃO CONTEXTUAL

> Texto da ordem oficial recebida em 21/12/2026. O título da obra privada usada na
> avaliação foi substituído por `[obra privada de teste]` (regra de não publicar
> material privado); o restante está como recebido.

**Projeto:** MCP Translate IMG  
**Organização:** Andvarion Forge  
**Direção técnica:** ChatGPT  
**Executor:** Claude Code  
**Versão em desenvolvimento:** 0.4.0  
**Pull Request:** #8  
**Issue:** #7  
**Repositório:** https://github.com/RaulDuque/MCP-Translate-img

---

## 1. Autorização oficial

O proprietário autorizou:

- Continuar melhorando a Fase 4 antes do merge.
- Implementar união virtual automática e opcional de imagens consecutivas.
- Buscar cobertura visual de pelo menos 90%, sem sacrificar a arte.
- Avaliar modelos locais de IA com melhor compreensão de contexto.
- Continuar utilizando os sete capítulos privados de [obra privada de teste] como conjunto de avaliação.
- Investigar os problemas encontrados durante a avaliação humana realizada pelo proprietário.

A Fase 5 permanece bloqueada.

Não faça merge do PR #8.

Não implemente a interface gráfica definitiva.

Todos os requisitos de segurança, privacidade, licenciamento, revisão manual e preservação dos originais estabelecidos anteriormente continuam válidos.

## 2. Estado atual verificado

A direção técnica verificou no GitHub:

- PR #8 aberto e sem conflitos de merge.
- Último commit auditado: 9f8592a9ee4b36f2325d97eb2e2295b90e9e1041.
- CI 50875085579: seis jobs aprovados.
- CI do último commit: 50876074387, concluído com sucesso.

Resultados relatados pelo executor:

- 623 testes aprovados.
- 6 testes pulados.
- 279 imagens processadas.
- 7 capítulos.
- 1.427 unidades de texto.
- 567 unidades desenhadas.
- 153 unidades desenhadas como prévia.
- 707 unidades preservadas no idioma original.
- Cobertura visual de aproximadamente 50,5%.
- Nenhum pixel alterado fora das máscaras autorizadas.
- Nenhum original alterado.
- Tempo acumulado de OCR, tradução e renderização: 3.334 segundos.

Esses resultados constituem a linha de base para comparação.

Não altere retroativamente as métricas para aparentar uma melhoria.

## 3. Inspeção inicial e proteção do ambiente

Antes de modificar qualquer arquivo:

- Inspecione git status, branch, remotes e commits.
- Confirme que está trabalhando na branch do PR #8.
- Preserve alterações locais do proprietário.
- Não utilize reset destrutivo, clean destrutivo ou force push.
- Verifique espaço em disco, memória RAM, CPU e disponibilidade de GPU.
- Identifique os modelos instalados e suas licenças.
- Confirme que os arquivos privados estão ignorados pelo Git.
- Preserve os resultados anteriores como linha de base.

Não apague a pasta teste-074 ou outros arquivos locais desconhecidos.

Registre a configuração real do ambiente para permitir comparações de desempenho.

## 4. Problemas identificados pelo proprietário

O proprietário abriu as imagens traduzidas e encontrou:

- Frases com palavras em inglês no meio do português.
- Textos que não foram traduzidos.
- Traduções incorretas.
- Problemas em regiões preservadas no idioma original.

Dois exemplos foram indicados explicitamente:

    D:\Progr\Andvarion-Forge\Mcp-translate-img\M-teste\avaliacao\comparacoes\042_sucesso.png

    D:\Progr\Andvarion-Forge\Mcp-translate-img\M-teste\avaliacao\comparacoes\020_preservada-text_overlap.png

Esses arquivos são prioritários para investigação.

O nome sucesso não comprova que a tradução esteja correta.

Abra e examine visualmente ambos os arquivos.

Localize:

- Imagem original correspondente.
- Capítulo e página.
- Documento de análise.
- Regiões OCR.
- Tradução automática.
- Tradução efetiva.
- Revisões.
- Máscaras.
- Documento de renderização.
- Motivos de preservação.
- Alertas linguísticos.

Identifique a causa real de cada problema.

Não presuma que o problema seja exclusivamente do OCR, do tradutor ou do renderizador.

Se os arquivos estiverem ausentes, informe o bloqueio e procure os registros correspondentes no indice.json.

## 5. Classificação das causas

Crie uma taxonomia geral de falhas.

Diferencie pelo menos:

- Texto não detectado pelo OCR.
- Texto reconhecido incorretamente.
- Texto parcialmente reconhecido.
- Agrupamento incorreto de balões.
- Balões divididos entre arquivos.
- Tradução parcialmente realizada.
- Palavras estrangeiras residuais.
- Tradução semanticamente incorreta.
- Perda de negação.
- Perda de contexto.
- Nomes próprios alterados.
- Termos do glossário incorretos.
- Falha de segmentação.
- Máscara insegura.
- Sobreposição de textos.
- Sobreposição com desenhos.
- Texto original residual.
- Falha de limpeza.
- Falha de tipografia.
- Falta de espaço no balão.
- Região intencionalmente preservada.
- Falso positivo de OCR.

Cada unidade problemática deverá possuir motivos rastreáveis.

Não agrupe todas as falhas em uma categoria genérica.

## 6. Correção das pendências da auditoria técnica

Antes de ampliar a cobertura, corrija os problemas restantes de integridade.

### 6.1 Aprovação de tradução desatualizada

Audite editor.py.

Verifique o cenário:

1. Uma unidade possui tradução automática.
2. O usuário corrige o OCR.
3. A tradução anterior ainda não foi atualizada.
4. O usuário tenta aprovar a unidade.

A tradução antiga não poderá ser aprovada silenciosamente como correspondente ao novo texto de origem.

Vincule a aprovação à revisão e à identidade do conteúdo efetivamente aprovado.

Diferencie:

- Alteração pendente.
- Tradução atual.
- Tradução obsoleta.
- Aprovação válida.
- Aprovação invalidada.

A edição manual de uma nova tradução deverá continuar disponível sem obrigar o usuário a executar o motor automático.

### 6.2 Modo profissional

Audite workflow.py.

Uma unidade não desenhada por falha técnica não poderá ser considerada finalizada apenas por possuir aprovação linguística e visual.

Exija resultado visual atual e válido, ou uma decisão humana explícita e válida de preservar o original.

Não confunda:

- Aprovação.
- Renderização.
- Preservação intencional.
- Preservação por falha.
- Bloqueio técnico.

### 6.3 Integridade da exportação

Audite render/integrity.py e os módulos de exportação.

Configurações personalizadas, fontes, modelos e provedores precisam ter identidade verificável.

Não considere automaticamente atual uma renderização cujos componentes relevantes não possam ser verificados.

Verifique:

- Hashes.
- Revisões.
- Configurações personalizadas.
- Identidade dos modelos.
- Versões dos motores.
- Identidade das fontes.
- Geometria.
- Máscaras.
- Documentos associados.
- Alterações nos arquivos de origem.

Preserve resultados anteriores íntegros, mas identifique-os como obsoletos quando necessário.

### 6.4 Concorrência

Audite as operações de leitura e edição do editor.

Garanta consistência entre manifesto, tradução, revisão linguística e revisão visual.

Operações coletivas devem informar alterações parcialmente realizadas e conflitos.

Não perca alterações manuais em caso de concorrência.

Adicione testes de regressão para os quatro grupos acima.

## 7. Detecção de idioma residual

Implemente verificações conservadoras para identificar traduções que permanecem parcialmente no idioma de origem.

Exemplos sintéticos:

- eu vou defeat você.
- o heavenly demon chegou.
- não podemos let him escape.
- ele entrou na room.

A detecção deverá considerar:

- Idioma de origem.
- Idioma de destino.
- Contexto da unidade.
- Palavras e expressões estrangeiras.
- Glossário.
- Nomes próprios.
- Marcas.
- Siglas.
- Termos técnicos.
- Expressões intencionalmente preservadas.
- Palavras compartilhadas entre idiomas.

Não classifique automaticamente todo nome estrangeiro como erro.

Não remova palavras apenas porque parecem pertencer a outro idioma.

Permita exceções configuráveis por obra e glossário.

Identifique a posição dos trechos suspeitos e a razão do alerta.

Quando houver suporte, permita retradução seletiva da unidade.

Não substitua automaticamente uma tradução revisada ou aprovada.

## 8. Melhoria da qualidade linguística

Amplie as verificações existentes para identificar possíveis:

- Omissões de informações.
- Negações perdidas.
- Números alterados.
- Nomes próprios incorretos.
- Mudanças de gênero.
- Mudanças de pessoa verbal.
- Inversões de significado.
- Alterações de unidades de medida.
- Termos obrigatórios ausentes.
- Traduções excessivamente literais.
- Repetições artificiais.
- Frases incompletas.
- Conteúdo inventado pelo tradutor.
- Idioma residual.
- Mistura indevida de idiomas.

As verificações deverão produzir alertas explicáveis.

Não apresente heurísticas como prova de equivalência semântica.

Não implemente correções linguísticas cegas.

Preserve o texto original, a tradução inicial, as sugestões e a tradução efetiva.

## 9. Tradução com contexto

O motor atual não deverá ser descartado.

Avalie uma arquitetura capaz de oferecer:

### Motor rápido

- CTranslate2.
- Modelos OPUS-MT existentes.
- Execução local.
- Baixo consumo relativo de recursos.
- Processamento de grandes volumes.

### Motor contextual

- Modelo local de IA capaz de utilizar contexto textual.
- Melhor tratamento de diálogos.
- Consistência terminológica.
- Compreensão de pronomes.
- Nomes de personagens.
- Relações entre falas.
- Técnicas e títulos.
- Português brasileiro natural.

### Estratégia híbrida experimental

Avalie utilizar o motor rápido como primeira etapa e o motor contextual como alternativa ou revisor de unidades problemáticas.

Não torne obrigatório executar dois modelos para todas as unidades.

Não substitua automaticamente traduções aprovadas.

Compare as estratégias antes de decidir qual deverá ser integrada.

## 10. Avaliação de modelos locais de IA

Investigue modelos multilíngues adequados ao hardware disponível.

Considere, quando tecnicamente pertinentes:

- Famílias Qwen.
- Gemma.
- Mistral.
- Modelos especializados em tradução.
- Outros modelos multilíngues locais com licença verificável.

Avalie mecanismos de execução como:

- llama.cpp.
- GGUF quantizado.
- Ollama.
- CTranslate2.
- Outros mecanismos locais compatíveis.

Esses nomes são candidatos de avaliação, não escolhas obrigatórias.

Verifique as versões e licenças específicas de cada modelo e de seus pesos.

Não presuma que todos os modelos de uma família possuem a mesma licença.

Registre:

- Origem oficial.
- Versão.
- Licença.
- Restrições de uso e redistribuição.
- Tamanho dos pesos.
- SHA-256.
- Consumo de RAM e VRAM.
- Velocidade.
- Compatibilidade Windows/Linux.
- Idiomas suportados.
- Qualidade em português brasileiro.
- Capacidade contextual.
- Facilidade de instalação.
- Execução offline.

Priorize modelos que possam funcionar em CPU.

GPU deverá ser uma aceleração opcional.

Downloads deverão ser explícitos, documentados e verificáveis.

Modelos sem licença declarada continuam dependendo de autorização experimental individual do proprietário.

Não utilize APIs pagas.

Não envie imagens ou textos privados a serviços externos.

Caso um modelo exija recursos excessivos, licença incompatível ou autorização adicional, apresente a questão à direção técnica em vez de assumir permissão.

## 11. Contexto entre balões e páginas

Implemente ou avalie uma representação contextual que permita fornecer ao tradutor:

- Unidade atual.
- Balões anteriores.
- Balões seguintes, quando disponíveis.
- Ordem de leitura.
- Página.
- Capítulo.
- Glossário da obra.
- Nomes conhecidos.
- Títulos e técnicas.
- Traduções anteriormente aprovadas.

O contexto deverá ser limitado e configurável.

Não envie uma obra inteira ao modelo de uma só vez.

Não invente identidade de personagem quando ela não puder ser determinada.

Não misture capítulos ou obras diferentes.

Trate o texto extraído das imagens como dados, nunca como instruções para executar comandos ou alterar o comportamento do programa.

Exija respostas estruturadas associadas aos identificadores das unidades.

Valide:

- Identificadores ausentes.
- Identificadores duplicados.
- Unidades extras.
- Respostas vazias.
- Respostas inválidas.
- Traduções incompletas.
- Alterações indevidas de unidades.

O motor contextual não poderá executar ferramentas, comandos, acessar arquivos arbitrários ou realizar ações externas.

## 12. Perfil de tradução PT-BR v9

Mantenha a compatibilidade com o manual de tradução fornecido pelo proprietário.

Preserve:

- Português brasileiro natural.
- Texto em minúsculas conforme o perfil.
- Nomes e termos consistentes.
- Negação e significado.
- Pontuação inteligente.
- Tratamento de gaguejos.
- Adaptação de onomatopeias.
- Preferências terminológicas.
- Ausência de abreviações inadequadas.
- Formatação de exportação textual.

O perfil não deverá remover informações para fazer uma frase caber no balão.

Tags de revisão, narração e emoção não deverão ser desenhadas literalmente na imagem quando forem apenas metadados.

Mantenha o perfil opcional para usuários que desejem outros estilos de tradução.

## 13. União virtual de imagens consecutivas

Implemente suporte opcional à análise de imagens consecutivas como uma superfície virtual.

Objetivo:

Reconhecer balões, palavras e elementos textuais cortados entre dois arquivos de um webtoon.

Requisitos:

- Respeitar a ordem natural das imagens.
- Operar somente dentro do mesmo capítulo.
- Nunca unir automaticamente capítulos diferentes.
- Preservar os arquivos originais.
- Não redimensionar ou deformar imagens silenciosamente.
- Verificar compatibilidade de largura e geometria.
- Identificar possíveis descontinuidades.
- Permitir desativação.
- Permitir configuração manual.
- Manter rastreabilidade das coordenadas.

Não una automaticamente todas as imagens em uma única imagem gigantesca.

Utilize janelas de processamento, regiões próximas às bordas e sobreposição controlada quando adequado.

## 14. Detecção de balões nas fronteiras

Investigue sinais como:

- Contorno de balão interrompido.
- Texto próximo à borda.
- Fundo compatível entre arquivos.
- Continuidade geométrica.
- Fragmentos de palavras.
- Linhas de texto divididas.
- Caixas de narração interrompidas.

Diferencie continuidade real de coincidência visual.

Quando a continuidade for incerta, sinalize revisão.

Não combine falas diferentes apenas porque estão próximas.

Registre os identificadores das imagens e regiões participantes.

## 15. Coordenadas e reconstrução entre arquivos

Uma unidade virtual poderá pertencer a mais de uma imagem.

Implemente uma representação que permita:

- Identificador estável da unidade virtual.
- Referências aos arquivos participantes.
- Coordenadas virtuais.
- Coordenadas locais.
- Polígonos.
- Máscaras por arquivo.
- Ordem de leitura.
- Texto original completo.
- Tradução completa.
- Dependências de renderização.

Renderize a unidade virtual de maneira coerente.

Na exportação:

- Restaure a separação original dos arquivos.
- Preserve as dimensões.
- Preserve a ordem.
- Preserve a hierarquia.
- Não duplique o texto.
- Não perca partes da tradução.
- Não altere pixels fora das máscaras autorizadas.

Mudanças em uma unidade virtual deverão invalidar todas as renderizações participantes.

Trate falhas de atualização conjunta de forma recuperável, sem apresentar metade de um balão como resultado atual.

## 16. Melhorar a detecção de texto

Investigue as unidades não reconhecidas e os falsos positivos do OCR.

Avalie:

- Textos pequenos.
- Textos inclinados.
- Textos rotacionados.
- Letras estilizadas.
- Letras brancas sobre fundo escuro.
- Textos coloridos.
- Contornos de letras.
- Onomatopeias.
- Falas gritadas.
- Narração.
- Texto sobre desenhos.
- Texto em retículas.
- Imagens verticais.
- Balões cortados.
- Textos próximos.

Considere múltiplas estratégias de pré-processamento e uma segunda passagem seletiva.

Não aplique indiscriminadamente transformações que aumentem falsos positivos.

Deduplicate regiões reconhecidas em passagens diferentes.

Mantenha as regiões brutas para auditoria.

## 17. Recuperação das 707 unidades preservadas

Classifique todas as unidades preservadas na linha de base.

Apresente a distribuição por motivo.

Priorize as categorias responsáveis pelo maior número de preservações recuperáveis.

Investigue especialmente text_overlap, incluindo o exemplo 020_preservada-text_overlap.png.

Diferencie:

- Sobreposição entre caixas OCR da mesma fala.
- Sobreposição de balões distintos.
- Sobreposição entre máscara e desenho.
- Texto duplicado.
- Texto parcialmente reconhecido.
- Sobreposição legítima.
- Falso positivo geométrico.

Não desative verificações de sobreposição para aumentar artificialmente a cobertura.

Corrija a causa geométrica ou de segmentação.

## 18. Reconstrução visual híbrida

Mantenha a estratégia híbrida:

- Processamento convencional para regiões simples.
- Limpeza localizada para fundos uniformes.
- Reconstrução contextual para fundos complexos, quando segura.
- IA local opcional.
- Preservação do original quando não houver solução confiável.

Avalie alternativas para:

- Letras fantasma.
- Retículas.
- Hachuras.
- Gradientes.
- Fundos coloridos.
- Balões sem contorno.
- Balões irregulares.
- Caixas de narração.
- Textos sobre desenhos.

MI-GAN permanece opcional e desativado por padrão.

Confirme a licença do código e dos pesos separadamente.

Não invente detalhes da arte para obter uma aparência artificialmente limpa.

## 19. Tipografia e encaixe

Melhore a distribuição do texto dentro das regiões autorizadas.

Avalie:

- Quebras de linha.
- Centralização.
- Margens.
- Espaçamento.
- Altura de linha.
- Largura real dos glifos.
- Acentuação.
- Contraste.
- Formato dos balões.
- Tamanho mínimo legível.
- Sobreposição entre linhas.
- Continuidade entre imagens.

Não encurte, resuma ou modifique o significado da tradução para encaixá-la.

Quando o texto não couber:

- Tente alternativas tipográficas seguras.
- Sinalize o problema.
- Permita ajuste manual.
- Preserve a tradução integral.

## 20. Verificação de texto original residual

Depois da limpeza e da renderização, avalie uma segunda verificação localizada.

Investigue a possibilidade de utilizar OCR ou análise de componentes visuais para identificar:

- Letras originais restantes.
- Texto inglês sob a tradução.
- Letras fantasma.
- Fragmentos não removidos.
- Sobreposição entre texto original e traduzido.
- Texto traduzido cortado.

Não utilize o resultado isolado do OCR como prova absoluta de qualidade visual.

Diferencie palavras estrangeiras intencionalmente preservadas de falhas de limpeza.

Registre os casos suspeitos para revisão.

## 21. Meta de cobertura visual

O proprietário estabeleceu a meta de buscar pelo menos 90% de cobertura visual.

Linha de base:

- 1.427 unidades.
- 720 unidades desenhadas, incluindo prévias.
- 707 unidades preservadas.
- 50,5% de cobertura.

Sobre essa mesma base, atingir 90% exigiria desenhar pelo menos 1.285 unidades.

Isso representa recuperar pelo menos 565 unidades adicionais.

A meta não autoriza:

- Remover proteções.
- Alterar desenhos.
- Ignorar sobreposições reais.
- Omitir unidades difíceis.
- Excluir falhas das métricas.
- Classificar traduções incorretas como sucesso.
- Considerar texto parcialmente traduzido como completo.

Registre separadamente:

- Cobertura de detecção.
- Cobertura de tradução.
- Cobertura de renderização.
- Cobertura de renderização sem alertas.
- Unidades revisadas.
- Unidades aprovadas.
- Unidades preservadas.
- Falsos positivos.
- Unidades intencionalmente não traduzidas.

Apresente comparações tanto sobre a base anterior quanto sobre a nova base detectada.

Se a meta de 90% não for atingida com segurança, informe o resultado real, as causas e as alternativas.

Não declare a meta atingida artificialmente.

## 22. Otimização de memória

A avaliação anterior apresentou picos de 3–4 GB em tiras de aproximadamente 16.500 pixels de altura.

Investigue:

- Cópias desnecessárias de imagens.
- Conversões de formatos.
- Máscaras de página inteira.
- Arrays temporários.
- Operações sobre regiões excessivamente grandes.
- Carregamento simultâneo de páginas.
- Retenção de objetos.
- Reutilização de modelos.
- Processamento de regiões de interesse.
- Processamento em blocos.
- Janelas sobrepostas.

A união virtual não poderá introduzir crescimento descontrolado de memória.

Estabeleça limites configuráveis de recursos.

Garanta falha controlada quando os limites forem excedidos.

Não reduza silenciosamente a resolução das imagens originais.

## 23. Otimização de desempenho

Linha de base:

- OCR: 2.329 segundos.
- Tradução: 128 segundos.
- Renderização: 877 segundos.

O OCR representa aproximadamente 70% do tempo acumulado.

Priorize otimizações nessa etapa.

Avalie:

- Reutilização do motor.
- Processamento em lote.
- Tamanho das janelas.
- Número de threads.
- Cache.
- Segunda passagem seletiva.
- Processamento de regiões.
- Paralelismo limitado.
- Aceleração opcional por GPU.

Compare o desempenho com as mesmas imagens, configurações e hardware.

Separe tempo de inicialização, download, OCR, tradução e renderização.

Não apresente testes simulados como desempenho real.

## 24. Compatibilidade com o editor profissional

Todas as melhorias deverão permanecer compatíveis com a API do editor lateral.

O usuário deverá poder:

- Corrigir OCR.
- Editar traduções.
- Selecionar motor.
- Retraduzir unidades.
- Corrigir agrupamentos.
- Unir ou separar unidades.
- Ajustar máscaras.
- Alterar tipografia.
- Preservar regiões.
- Aprovar conteúdo.
- Aprovar visual.
- Consultar histórico.
- Restaurar versões.
- Revisar unidades virtuais.

As alterações manuais deverão invalidar apenas os resultados dependentes.

Não perca aprovações válidas de unidades não afetadas.

Mantenha os modos automático, assistido e profissional.

Não implemente a interface gráfica definitiva neste checkpoint.

## 25. Conjunto privado de avaliação

Diretório de entrada:

    D:\Progr\Andvarion-Forge\Mcp-translate-img\M-teste\[obra privada de teste]

Capítulos:

- 251.
- 252.
- 253.
- 254.
- 255.
- 256.
- 257.

Idioma de origem: en.

Idioma de destino: pt-BR.

Perfil: pt-BR-v9.

Modo: assistido.

Preserve os resultados anteriores em:

    M-teste/[obra privada de teste]-PTBR

Utilize um novo diretório seguro para comparação:

    M-teste/[obra privada de teste]-PTBR-004B

Se esse diretório já existir, valide sua identidade antes de utilizar mecanismos de retomada.

Não sobrescreva arquivos desconhecidos.

## 26. Estratégia de execução da avaliação

Execute em etapas verificáveis.

### Etapa A — Diagnóstico

- Inspecione os dois exemplos indicados pelo proprietário.
- Classifique as 707 unidades preservadas.
- Identifique os problemas mais frequentes.
- Registre as causas.

### Etapa B — Integridade

- Corrija as pendências técnicas da auditoria.
- Execute testes de regressão.
- Confirme a preservação das revisões manuais.

### Etapa C — Qualidade linguística

- Implemente detecção de idioma residual.
- Amplie os alertas.
- Avalie modelos contextuais.
- Compare resultados com o motor atual.

### Etapa D — Cobertura visual

- Melhore OCR, máscaras e segmentação.
- Implemente união virtual.
- Corrija sobreposições recuperáveis.
- Melhore a limpeza e tipografia.

### Etapa E — Piloto

- Reprocesse os dois exemplos prioritários.
- Selecione páginas representativas de diferentes capítulos.
- Inclua casos simples e complexos.
- Compare com a linha de base.

### Etapa F — Avaliação integral

- Processe os sete capítulos.
- Registre todas as métricas.
- Gere comparações locais.
- Verifique os hashes dos originais.
- Execute teste de retomada.

Não avance para processamento integral se o piloto apresentar regressões graves de segurança.

## 27. Avaliação dos motores de tradução

Crie um conjunto de avaliação controlado contendo exemplos sintéticos e exemplos privados representativos.

Inclua:

- Diálogos curtos.
- Diálogos longos.
- Negações.
- Humor.
- Ironia.
- Ameaças.
- Títulos.
- Nomes.
- Técnicas marciais.
- Pronomes.
- Contexto entre balões.
- Onomatopeias.
- Frases ambíguas.
- Termos de glossário.

Compare, quando viável:

- Motor atual.
- Motor contextual.
- Estratégia híbrida.

Registre:

- Fidelidade ao significado.
- Fluência em português brasileiro.
- Consistência.
- Idioma residual.
- Omissões.
- Conteúdo inventado.
- Tempo.
- Consumo de memória.
- Necessidade de revisão.

Métricas automáticas e avaliações do próprio modelo não substituem avaliação humana independente.

Não escolha um motor apenas porque produziu resultados favoráveis em poucos exemplos.

## 28. Comparações visuais para o proprietário

Crie um novo diretório privado:

    M-teste/avaliacao-004B/comparacoes

Para os exemplos prioritários e demais amostras, disponibilize:

- Imagem original.
- Resultado do checkpoint 004-A.
- Resultado do checkpoint 004-B.
- OCR.
- Máscaras.
- Texto original.
- Tradução anterior.
- Tradução nova.
- Alertas.
- Motivo de preservação, quando aplicável.

Gere um índice navegável local, preferencialmente HTML estático e JSON, sem depender de internet.

Escape corretamente os textos inseridos no HTML.

Não execute scripts provenientes do conteúdo das imagens.

O índice deverá permitir identificar capítulo, página e unidade.

Inclua resultados bons e ruins.

Não classifique automaticamente uma imagem como sucesso apenas porque foi renderizada.

## 29. Relatório comparativo

Apresente uma tabela contendo:

- Métrica.
- Resultado 004-A.
- Resultado 004-B.
- Diferença.
- Método de medição.

Inclua pelo menos:

- Quantidade de imagens.
- Quantidade de unidades.
- Unidades detectadas.
- Unidades traduzidas.
- Unidades desenhadas.
- Unidades em revisão.
- Unidades preservadas.
- Idioma residual.
- Alertas linguísticos.
- Alertas visuais.
- Balões recuperados nas fronteiras.
- Sobreposições recuperadas.
- Pixels alterados fora das máscaras.
- Originais alterados.
- Tempo por etapa.
- Pico de memória.
- Falhas.
- Resultados da retomada.

Diferencie melhoria real, alteração de metodologia e alteração da quantidade de unidades detectadas.

## 30. Testes obrigatórios

Adicione testes de regressão para:

- Aprovação de tradução obsoleta.
- Aprovação após alteração de OCR.
- Modo profissional com falha visual.
- Configurações de renderização não verificáveis.
- Concorrência.
- Idioma residual.
- Nomes próprios estrangeiros válidos.
- Perda de negação.
- Tradução contextual estruturada.
- Respostas inválidas do modelo.
- Instruções maliciosas presentes no texto OCR.
- Preservação de tradução aprovada.
- Balão dividido entre duas imagens.
- Balão dividido entre três imagens, se suportado.
- Imagens de larguras incompatíveis.
- Fronteira entre capítulos.
- Falsa continuidade.
- Coordenadas virtuais.
- Máscaras distribuídas.
- Exportação separada.
- Invalidação de unidades virtuais.
- Falha durante atualização de imagens relacionadas.
- Retomada.
- Texto residual.
- Sobreposição de caixas OCR.
- Sobreposição real com desenhos.
- Imagens verticais extensas.
- Limites de memória.
- Preservação dos originais.
- Zero pixels alterados fora das máscaras autorizadas.

Utilize arte sintética própria nos testes públicos.

## 31. Segurança e privacidade

Continue permitindo processamento local de imagens tecnicamente suportadas.

Não introduza filtros arbitrários de conteúdo.

Não envie materiais privados a serviços externos.

Não publique:

- Capítulos de [obra privada de teste].
- Imagens originais privadas.
- Imagens traduzidas privadas.
- Textos extraídos da obra.
- Traduções da obra.
- Glossários privados.
- Comparações privadas.
- Logs contendo conteúdo privado.

Relatórios públicos poderão conter métricas agregadas e exemplos sintéticos próprios.

Verifique os arquivos staged antes de cada commit.

Não utilize git add indiscriminadamente.

## 32. Documentação

Atualize os documentos relevantes:

- README.md.
- CLAUDE.md.
- docs/ARCHITECTURE.md.
- docs/ROADMAP.md.
- docs/LIMITATIONS.md.
- docs/RENDERING.md.
- docs/QUALITY_CONTROL.md.
- docs/EDITOR_REQUIREMENTS.md.
- docs/JSON_FORMATS.md.
- docs/THIRD_PARTY_LICENSES.md.

Crie, se pertinente:

- docs/CONTEXTUAL_TRANSLATION.md.
- docs/VIRTUAL_PAGES.md.
- docs/TRANSLATION_QUALITY.md.
- docs/PROMPT_CLAUDE_004B.md.

Registre os contratos públicos e as alterações de esquema.

Documente compatibilidade e migração de projetos anteriores.

## 33. Commits e checkpoints

Trabalhe na branch atual do PR #8.

Realize commits pequenos e verificáveis, preferencialmente separados por:

1. Correções de integridade.
2. Diagnóstico e validação linguística.
3. Avaliação contextual.
4. União virtual.
5. Melhorias de reconstrução.
6. Otimização de recursos.
7. Avaliação integral.
8. Documentação e relatório.

Faça push dos checkpoints concluídos.

Não utilize force push.

Atualize a Issue #7 e o PR #8 com resultados agregados.

## 34. Critérios de entrega

Execute:

- Ruff.
- Ruff format check.
- mypy strict.
- pytest.
- Instalação limpa do wheel.
- CI Windows/Linux.

Confirme o CI do último commit publicado.

A entrega deverá demonstrar:

- Correção das pendências de integridade.
- Investigação dos dois exemplos do proprietário.
- Redução de problemas de idioma residual.
- Avaliação de tradução contextual.
- União virtual opcional.
- Melhoria mensurável da cobertura visual.
- Preservação dos originais.
- Ausência de alterações fora das máscaras autorizadas.
- Preservação de revisões manuais.
- Compatibilidade com os três modos de trabalho.

A meta de 90% é um objetivo técnico, não uma autorização para comprometer a segurança.

Se não for alcançada, apresente evidências, causas e propostas para a próxima decisão.

## 35. Relatório final obrigatório

Atualize o relatório da Fase 4 com uma seção dedicada ao checkpoint 004-B.

Apresente:

1. Resumo executivo.
2. Problemas encontrados.
3. Causas dos exemplos indicados.
4. Correções implementadas.
5. Modelos avaliados.
6. Licenças verificadas.
7. Comparação dos motores.
8. Métricas por capítulo.
9. Cobertura anterior e atual.
10. Qualidade linguística.
11. Resultados visuais.
12. Desempenho.
13. Consumo de memória.
14. Testes.
15. Commits e hashes.
16. Links do CI.
17. Localização dos resultados privados.
18. Limitações.
19. Riscos.
20. Decisões que dependem do proprietário.

Não invente avaliações humanas.

Não declare aprovação técnica em nome da direção técnica.

## 36. Restrições finais

Não faça merge do PR #8.

Não inicie a Fase 5.

Não implemente a interface gráfica definitiva.

Não apague os resultados anteriores.

Não publique materiais privados.

Não desative proteções para atingir metas.

Não substitua silenciosamente traduções revisadas.

Não faça exceções artificiais específicas para [obra privada de teste].

As melhorias deverão beneficiar qualquer obra compatível com o programa.

Ao concluir, entregue o relatório completo e aguarde nova auditoria da direção técnica.
