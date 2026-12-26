# Fase 5 — Servidor MCP e API REST

**Objetivo:** permitir que agentes de IA (MCP) e outros programas (REST) usem o
tradutor pelo **mesmo núcleo** da linha de comando e da janela. Os contratos estão
em [WEB_INTEGRATION.md](../WEB_INTEGRATION.md).

**Custo:** gratuito.
- SDK oficial de MCP para Python (MIT).
- FastAPI (MIT) e Uvicorn (BSD), ou a biblioteca padrão.
- Tudo local em `127.0.0.1` por padrão.

## Tarefas

| ID | Tarefa | Pronto quando |
|---|---|---|
| F5-01 | **Camada de serviço comum:** extrair de `gui/backend.py` e `gui/jobs.py` um serviço sem interface (tarefas, progresso, cancelamento, edição). A janela, o MCP e a API usam essa camada. | A janela passa a usar o serviço; os testes continuam verdes |
| F5-02 | **Servidor MCP (stdio):** ferramentas `analyze`, `translate_project`, `project_status`, `list_units`, `edit_translation`, `approve`, `render`, `export`, `side_by_side`, cada uma com esquema e descrição | Teste de integração com cliente MCP local |
| F5-03 | **Segurança do MCP:** caminhos limitados às pastas autorizadas na configuração; texto do OCR tratado como dado; nada de download sem consentimento | Testes de path traversal e de injeção pelo texto |
| F5-04 | **API REST assíncrona:** tarefas (criar, progresso, cancelar, retomar), resultados, edição com revisão esperada, exportação e exclusão | Testes com cliente HTTP; OpenAPI gerado |
| F5-05 | **Autenticação local:** chave aleatória por instalação e só loopback por padrão | Teste: recusa sem chave e fora do loopback |
| F5-06 | **Paralelismo entre páginas** na renderização (L36), com limite configurável e saída idêntica à sequencial | Prova de saída idêntica (regra 26) e tempo medido |
| F5-07 | **Instalação por `pip install git+https://…`** e exemplo de configuração MCP para Claude Code, Codex, Cursor e outros | Instalação limpa testada na CI |
| F5-08 | **Documentação:** `docs/MCP.md`, `docs/API.md`, atualização do guia para agentes e do `llms.txt` | Revisado |

## Critérios de conclusão

- O MCP e a REST cobrem o fluxo completo: criar, traduzir, revisar, renderizar
  e exportar.
- Há testes de integração e de segurança.
- A camada de serviço é a mesma da janela.
- A documentação e o relatório estão prontos.
