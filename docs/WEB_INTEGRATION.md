# Integração externa: MCP e API REST (planejamento, 004-C §27)

> **Estado:** só documentação. O servidor MCP completo e a API REST são da
> **Fase 5**, que não foi iniciada. Nada aqui está implementado como serviço.

## Princípio: um só núcleo

A biblioteca Python, a CLI, o MCP, a futura API REST e a futura interface usam
**o mesmo motor**. O núcleo não depende de framework web:

| Camada | Responsabilidade | Não faz |
|---|---|---|
| Núcleo (`mcp_translate_img.*`) | ingestão segura, OCR, tradução, renderização, revisão, exportação, métricas | HTTP, autenticação, filas, usuários |
| Adaptadores (CLI, MCP, REST) | traduzir pedidos em chamadas do núcleo; validar a entrada externa; formatar respostas | lógica de tradução ou de imagem própria |
| Execução (workers, Fase 5/7) | rodar tarefas longas fora da requisição; limites; cancelamento | decidir regras de qualidade |

Uma regra do núcleo (verificação de pixels, recusa de origem suspeita, trava de
revisões aprovadas) nunca é reimplementada ou desligada por um adaptador.

## Entradas atuais do núcleo que a API vai reutilizar

| Operação futura | Função atual |
|---|---|
| traduzir uma imagem ou um lote pequeno | `mcp_translate_img.api` (`translate_image`, `translate_batch`) |
| processar uma obra (análise + tradução) | `translation.project.run_project` (retomável, com trava de saída) |
| renderizar | `render.project.render_project` |
| estado e progresso | `translation.project.project_status`, `render.project.render_status` |
| métricas de cobertura | `coverage.compute` |
| edição, aprovação, histórico, restauração, retradução seletiva | `mcp_translate_img.editor` (revisão esperada para concorrência) |
| exportação | `render.project.plan_export`, `export_rendered_project` |

## Contratos da API REST (futura)

Toda operação longa é **assíncrona**: a requisição cria uma tarefa e devolve
logo o identificador. Nenhuma requisição HTTP fica bloqueada durante o
processamento de uma obra.

| Recurso | Operações |
|---|---|
| `projects` | criar (idiomas, motor, modo de trabalho, perfil de estilo), consultar, excluir com todos os dados |
| `projects/{id}/uploads` | enviar imagens, ZIP ou CBZ. A ingestão segura atual é reaproveitada: sem caminhos, links, *path traversal*, descompressão excessiva ou sobrescrita |
| `projects/{id}/jobs` | criar uma tarefa (`analyze`, `translate`, `render`, `export`), consultar progresso, cancelar, retomar |
| `projects/{id}/pages`, `units` | listar, consultar alternativas de OCR e de tradução, editar, retraduzir, alterar classificação, aprovar (linguística e visual), histórico, restaurar |
| `projects/{id}/exports` | baixar uma exportação íntegra e atual (parcial só se pedida explicitamente) |

Requisitos dos contratos:

- **Idempotência e concorrência**: as edições levam a revisão esperada
  (`expected_revision`), como no editor atual. Um conflito devolve um erro, sem
  sobrescrever.
- **Progresso**: por etapa (OCR, segunda passagem, união virtual, tradução,
  renderização), com contagens e tempos, sem texto da obra.
- **Cancelamento**: cooperativo, entre páginas. A retomada usa as chaves de
  cache do manifesto, como `project resume`.
- **Escolhas externas limitadas a valores enumerados**: idioma, motor
  (`off`/`hybrid`/`full`), perfil de motor, modo de trabalho e perfil de estilo.
  Nunca caminho, comando, argumento de servidor, executável ou modelo (veja
  [MULTIUSER_REQUIREMENTS.md](MULTIUSER_REQUIREMENTS.md)).
- **Motor efetivo**: a resposta informa o motor pedido e o usado. O fallback
  nunca é apresentado como tradução contextual (004-C §16).
- **Erros controlados**: códigos estáveis, sem rastro de pilha nem caminhos do
  servidor.

## MCP (Fase 5)

O servidor MCP expõe as mesmas operações como ferramentas, com os mesmos
limites e validações da API. Hoje existe só a base da Fase 1 (diagnóstico e
utilitários). Ferramentas de processamento longo seguem o mesmo modelo de
tarefas.

## O que falta no núcleo antes da Fase 5

- Cancelamento cooperativo explícito (hoje: interrupção do processo e retomada).
- Eventos de progresso estruturados (hoje: mensagens de texto e o manifesto).
- Paralelismo entre páginas com limite configurável (L36).
