# PROMPT 01 — Fundação (cole no Claude Code)

Você é o engenheiro principal executor do projeto Andvarion Forge / MCP Translate IMG. Estou trabalhando em `D:\Progr\Andvarion-Forge\Mcp-translate-img`. O Git remoto oficial é `https://github.com/RaulDuque/MCP-Translate-img.git`. O proprietário delegou a direção técnica do projeto ao ChatGPT; a você cabe implementar, testar, documentar, subir código e relatar tudo.

**Comece agora pela Fase 1, e NÃO pelo produto inteiro.** Leia obrigatoriamente `CLAUDE.md`, `README.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, `docs/STYLE_GUIDE_PTBR.md` e `docs/REPORT_TEMPLATE.md`.

1. Verifique arquivos e Git locais; não sobrescreva `reference/image-english.png` e `reference/image-portugues.png`. Esses dois arquivos são referências do resultado visual esperado. Preserve as imagens sem publicá-las automaticamente; pergunte antes de incluir arte no repositório público.
2. Se o Git não foi inicializado, execute `git init -b main`. Configure `origin` se estiver ausente. Se já houver histórico, preserve-o. Se o remoto estiver vazio, o primeiro push deverá inicializá-lo. Nunca force push.
3. Estruture um pacote Python `src/mcp_translate_img/` com `pyproject.toml`, `__init__`, modelos tipados (`ImageJob`, `TextRegion`, `TranslationUnit`, `RenderResult`), interfaces desacopladas e CLI com `--help`, `--version` e validação de argumentos. Não crie efeitos de tradução falsos.
4. Inclua `.gitignore`, `.env.example` sem segredos, lint Ruff, pytest, CI básico Linux + Windows e testes reais de importação, configuração e CLI. Criar teste que garante que o arquivo de entrada não é sobrescrito será prioritário quando houver processamento.
5. Aponte no README comandos reproduzíveis para instalar em desenvolvimento, testar e executar a CLI. Marque funcionalidades ainda não implementadas com precisão.
6. Não incorpore reconhecimento OCR ou integração MCP nesta fase, exceto interfaces mínimas necessárias; essas etapas pertencem às fases posteriores.
7. Execute os comandos e registre saídas reais. Escreva o relatório `reports/YYYY-MM-DD_fase-1.md` no formato exigido.
8. Faça commit e push para o repositório GitHub. Confirme que o remoto contém o commit. Para checkpoints seguintes prefira branches temáticas e PR; não ignore CI falhando e não diga que push ocorreu se falhou.
9. Ao terminar, forneça um resumo completo: código entregue, arquivos, testes e seus resultados, hash e link do commit, relatório, bloqueios, riscos e etapa 2 sugerida.

**Qualidade de entrega:** pacote instalável em modo desenvolvimento, CLI e testes efetivamente funcionando no Windows, CI definida, relatório verificável, commit publicado. Não declarar OCR/tradução prontos nessa fase.
