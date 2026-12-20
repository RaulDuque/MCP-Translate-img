# Registro de limitações e decisões

Atualizado a cada fase. "Decisão" = escolha técnica reversível tomada pelo executor (CLAUDE.md, regra 11).

## Limitações atuais (v0.1.0, Fase 1)

| # | Limitação | Impacto | Fase prevista |
|---|---|---|---|
| L1 | Não há OCR, detecção de balões, detecção de idioma, tradução, limpeza nem renderização. `translate_image`/`translate_batch` e a CLI sem `--dry-run` falham com `NotImplementedStageError` (código 3). | O produto ainda não traduz nada. | 2–4 |
| L2 | ZIP é apenas inspecionado (lista central), não extraído. A validação confia nos tamanhos declarados no ZIP; a extração da Fase 2 deve impor os limites também durante a leitura real dos bytes. | Um ZIP com cabeçalhos falsificados só será barrado na extração. | 2 |
| L3 | Pastas: só imagens com extensão `.png/.jpg/.jpeg/.webp` entram na lista; o conteúdo de cada uma ainda não é verificado no `--dry-run` de pasta (só em imagem única). Outros arquivos são ignorados. | Um arquivo corrompido numa pasta só será detectado no processamento. | 2 |
| L4 | Perfis de estilo são carregados e validados, mas suas regras (minúsculas, preferências, glossário) ainda não são aplicadas a nenhum texto. | Nenhum efeito de estilo existe ainda. | 3 |
| L5 | `.env` não é lido automaticamente; só variáveis de ambiente do processo. | O usuário precisa exportar as variáveis. | a decidir |
| L6 | O teste de symlink em pasta é pulado no Windows sem privilégio de criar links; roda no CI Linux. | Cobertura de symlink local no Windows depende do modo desenvolvedor. | — |
| L7 | Licença do projeto não definida. | Repositório não deve ser tratado como open source. | decisão do proprietário |
| L8 | Imagens de referência não estão presentes localmente (só atalhos `.url` do Discord, possivelmente expirados) e não são versionadas. | Comparação visual da Fase 4 depende de o proprietário fornecer os arquivos. | 4 |

## Decisões técnicas (Fase 1)

- **D1 — Pillow como dependência já na Fase 1:** usado só para ler formato/dimensões do cabeçalho (sem decodificar pixels), permitindo limite de pixels real. Será necessário nas fases 2–4 de qualquer forma.
- **D2 — Dataclasses congeladas em vez de Pydantic:** menos dependências; validação em `__post_init__`. Reavaliar se o servidor MCP exigir JSON Schema gerado.
- **D3 — Interfaces como `typing.Protocol`:** motores intercambiáveis sem herança obrigatória; `is_remote` permite barrar provedores remotos sem opt-in.
- **D4 — Perfil vinculado ao locale exato:** `pt-BR-v9` é rejeitado para `en`, `pt-PT` etc. (CLAUDE.md, regra 12). Sem perfil padrão: o estilo só é aplicado quando pedido.
- **D5 — `--output` é sempre uma pasta**, separada da pasta que contém o original, fora da pasta de entrada e sem conter a entrada.
- **D6 — Sem resultados falsos:** etapas não implementadas falham com código 3 e não criam a pasta de saída. `TranslationUnit.translation` é `None` até haver tradução real.
- **D7 — Perfis embutidos no wheel** (`config/styles` → `mcp_translate_img/_data/styles`), com fallback para `config/styles` do checkout em modo editável.
- **D8 — Build com hatchling; classificador `Private :: Do Not Upload`** impede upload acidental ao PyPI.
- **D9 — Atalhos `reference/*.url` removidos do versionamento** para alinhar ao `.gitignore` do proprietário (`reference/*`). Eles continuam no disco e no histórico do primeiro commit (não reescrito: force push é proibido).
