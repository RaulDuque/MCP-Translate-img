# Integração externa: MCP e API REST (planejamento, 004-C §27)

> **Estado:** só documentação. O servidor MCP completo e a API REST são da
> **Fase 5**, que não foi iniciada. Nada aqui está implementado como serviço.

## Resumo: o que dá para usar hoje e o que falta

| Forma de uso | Hoje | Como |
|---|---|---|
| No próprio computador, com janela | ✅ | `translate-img gui` ou o `.exe` ([GUI.md](GUI.md)) |
| No próprio computador, por comando ou por agente de IA | ✅ | CLI `translate-img` ([AGENTS_CONNECT.md](AGENTS_CONNECT.md)) |
| Dentro de outro programa Python | ✅ | biblioteca `mcp_translate_img` ([FUNCOES.md](FUNCOES.md)) |
| Como servidor MCP (Claude Desktop, outros clientes MCP) | ❌ Fase 5 | contrato abaixo |
| Num site (API REST) | ❌ Fase 5; multiusuário na Fase 7 | contrato abaixo e [MULTIUSER_REQUIREMENTS.md](MULTIUSER_REQUIREMENTS.md) |

A lista completa das funções que esses adaptadores vão expor está em
[FUNCOES.md](FUNCOES.md).

## Como vai funcionar num site (passo a passo previsto)

Nada desta seção está implementado. É o caminho combinado para as Fases 5 e 7.

1. **Servidor MCP local (Fase 5).** Um comando `translate-img mcp` abre o
   servidor no próprio computador, por stdio, para clientes como o Claude
   Desktop. As ferramentas chamam o mesmo núcleo da janela. Um exemplo de
   configuração **futura** no cliente:
   ```json
   { "mcpServers": { "translate-img": { "command": "translate-img", "args": ["mcp"] } } }
   ```
   Hoje esse comando não existe, e registrar o servidor não funciona.
2. **API REST local (Fase 5).** Um servidor HTTP preso a `127.0.0.1`, com
   tarefas assíncronas (`jobs`) e os contratos abaixo. Um site no mesmo
   computador pode chamar a API. Ela não é exposta à internet.
3. **Site multiusuário (Fase 7).** Antes de abrir para a internet, são
   obrigatórios: autenticação, isolamento por usuário e por projeto, filas e
   workers com limites, armazenamento com cota e apagamento, e modelos
   gerenciados pelo administrador. Detalhes em
   [MULTIUSER_REQUIREMENTS.md](MULTIUSER_REQUIREMENTS.md). Até lá, **o projeto
   não está pronto para exposição pública**.

## Ferramentas previstas (MCP) e funções que elas chamam

| Ferramenta prevista | Função atual do núcleo |
|---|---|
| `translate_image`, `translate_batch` | `api.translate_image`, `api.translate_batch` |
| `project_run`, `project_resume`, `project_status` | `api.translate_project`, `api.resume_project`, `translation.project.project_status` |
| `project_render`, `project_export`, `project_metrics` | `render.project.render_project`, `export_rendered_project`, `coverage` |
| `pages_list`, `units_list`, `unit_get`, `unit_history` | `editor.list_pages`, `list_units`, `get_unit`, `history` |
| `unit_edit_source`, `unit_edit_translation`, `unit_retranslate`, `unit_restore` | `editor.edit_source`, `edit_translation`, `request_retranslation`, `restore` |
| `unit_approve`, `page_approve`, `chapter_approve` | `editor.approve`, `approve_page`, `approve_chapter` |
| `unit_set_visual`, `unit_approve_visual` (inclui `force` e `area`) | `editor.set_visual`, `approve_visual` |
| `unit_classify` (não traduzir, excluir) | `editor.set_classification` |
| `unit_add`, `unit_remove_added` | `editor.add_unit`, `remove_added_unit` |
| `page_cuts`, `page_done` | `editor.set_page_cuts`, `set_page_done` |
| `page_preview` | `editor.preview_page` (em memória, sem gravar) |
| `search`, `replace` | `editor.search`, `replace_text` |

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
| edição, aprovação, histórico, restauração, retradução seletiva, aparência, balões criados à mão, cortes, página concluída, prévia | `mcp_translate_img.editor` (revisão esperada para concorrência) |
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
