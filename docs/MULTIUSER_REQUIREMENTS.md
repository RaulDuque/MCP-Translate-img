# Requisitos para uso multiusuário (planejamento, 004-C §28)

> **Estado:** só requisitos. O projeto **não** está pronto para exposição pública
> na internet. A proteção atual vale para **um usuário no próprio computador**.
> Segurança local não é segurança multiusuário (veja L60). A implementação é da
> **Fase 7**.

## Limites da proteção atual

- O servidor do modelo local fica isolado da rede (loopback, porta e chave
  aleatórias, identidade conferida), mas **não** de outros processos do mesmo
  usuário (L60).
- As travas de saída, os caminhos seguros e a ingestão de ZIP protegem contra
  arquivos maliciosos, não contra usuários concorrentes.
- Não há autenticação, cotas nem separação de dados entre pessoas.

## Requisitos

| Área | Requisito |
|---|---|
| Autenticação | identidade verificada em toda requisição; sessões com expiração; nenhuma credencial em log |
| Autorização | cada projeto pertence a um usuário ou equipe; toda operação confere a posse; administração separada |
| Isolamento por usuário e projeto | armazenamento separado por projeto; nenhum caminho derivado de entrada do usuário; os workers só enxergam os dados da tarefa |
| Filas e workers | tarefas longas em fila; workers sem estado compartilhado; um servidor de modelo por worker ou por contêiner (nunca compartilhado entre usuários sem isolamento) |
| Concorrência | limite por usuário e global; nada de paralelismo ilimitado |
| Upload | tamanho, número de arquivos e pixels por imagem limitados (já configuráveis: `MAX_IMAGE_PIXELS`, `max_input_bytes`, `max_files`, `max_total_bytes`) |
| Armazenamento | cota por usuário; os originais ficam intactos e separados das saídas |
| RAM e VRAM | limite por tarefa; o modelo é escolhido pelo administrador conforme o hardware; uma tarefa acima do limite é recusada, sem reduzir a imagem em silêncio |
| Cancelamento | cooperativo, entre páginas; libera o worker e o servidor do modelo |
| Retenção e exclusão | prazo configurável; exclusão real de originais, saídas, caches e memória de tradução do projeto; comprovante de exclusão |
| Logs | sem texto da obra, sem traduções e sem imagens; só identificadores, contagens, tempos e códigos de erro |
| Monitoramento | fila, tempo por etapa, uso de RAM e VRAM, falhas por tipo; alertas sem conteúdo privado |
| Docker | imagens para CPU e GPU; o modelo é montado só para leitura; usuário sem privilégios; rede do servidor do modelo restrita ao contêiner |
| Modelos | só os do catálogo administrativo, com SHA-256 fixado e licença verificada; nunca enviados ou escolhidos livremente pelo usuário |
| Recuperação | tarefas retomáveis pelo manifesto; worker perdido devolve a tarefa à fila; nenhuma saída parcial é exportada como completa |

## Nunca aceitar de usuários externos

- caminhos do servidor (entrada, saída, memória, glossário, modelo);
- comandos, argumentos do `llama-server` (`--llm-*`, `extra_args`) ou executáveis;
- modelos arbitrários e `--accept-unverified-*`;
- configurações internas: limites, `models_dir`, threads, camadas de GPU.

Essas opções existem hoje só para o **proprietário local**. Numa implantação,
elas ficam na **configuração administrativa**, separada dos dados do usuário, e
a API aceita apenas valores enumerados (veja [WEB_INTEGRATION.md](WEB_INTEGRATION.md)).
