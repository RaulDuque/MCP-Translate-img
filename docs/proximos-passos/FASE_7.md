# Fase 7 — Distribuição e versão web multiusuário

**Objetivo:** permitir que várias pessoas usem o tradutor num servidor próprio,
com isolamento e limites. Os requisitos estão em
[MULTIUSER_REQUIREMENTS.md](../MULTIUSER_REQUIREMENTS.md).

**Custo:** o software é gratuito: Docker Engine, PostgreSQL ou SQLite, Redis ou
uma fila em banco, e Caddy ou Nginx. A hospedagem é escolha do proprietário: o
servidor dele, uma máquina local ou um provedor (D-07). **Até esta fase terminar,
o projeto não deve ficar exposto na internet.**

## Tarefas

| ID | Tarefa | Pronto quando |
|---|---|---|
| F7-01 | **Contas e autenticação:** senha com hash forte, sessão e opção de login por provedor gratuito | Testes de autenticação e bloqueio por tentativas |
| F7-02 | **Autorização e isolamento** por usuário e por projeto: pastas separadas, sem acesso cruzado | Testes de acesso cruzado recusado |
| F7-03 | **Upload seguro:** reaproveitar a ingestão de ZIP (traversal, symlink, bomba de descompressão), com limites por usuário | Testes com arquivos maliciosos |
| F7-04 | **Fila e workers:** concorrência configurável e limites de RAM e VRAM por tarefa | Teste de carga local |
| F7-05 | **Cotas e limpeza:** armazenamento por usuário e expiração de resultados | Teste de cota |
| F7-06 | **Interface web:** reaproveitar o painel da Fase 6 (mesmo HTML e JS) sobre a API da Fase 5 | Fluxo completo no navegador |
| F7-07 | **Docker** para CPU e GPU (NVIDIA Container Toolkit, gratuito) e gerenciamento administrativo de modelos | `docker compose up` funcionando com guia |
| F7-08 | **Recuperação após falha:** retomada de tarefas e backup | Teste de queda do worker |
| F7-09 | **Auditoria de segurança:** cabeçalhos, CSRF, limites de taxa, logs sem dados privados e revisão de dependências (pip-audit, gratuito) | Checklist e relatório |
| F7-10 | **Releases:** versionamento semântico, changelog, artefatos no GitHub Releases (gratuito) e guias de instalação | Release v1.0.0, publicada só com autorização (D-05) |
| F7-11 | **Benchmark em lote:** qualidade, tempo e memória no Conjunto D e no conjunto livre | Números publicados |

## Critérios de conclusão

- A auditoria de segurança foi aprovada.
- O isolamento foi testado.
- O Docker está documentado.
- A release v1.0.0 foi autorizada pelo proprietário.
- Só depois disso o projeto pode ser exposto publicamente.
