# Memória de tradução (Fase 3)

A memória é um arquivo **SQLite local** (`translation-memory.sqlite` no projeto, ou compartilhado com `--memory ARQ`). Nada é enviado para fora. Para desativar, use `--no-memory`.

## O que é gravado

| Status | Origem | Reutilização automática |
|---|---|---|
| `approved` | revisão manual aprovada (`review approve` / `set --approve`) | **sim**, se for a única tradução aprovada para aquela frase, ou se o contexto desempatar |
| `reviewed` | correção manual não aprovada | **não**: só sugestão |
| `machine` | tradução automática | **não**: só registro |

A chave de busca é o texto de origem normalizado (NFC, sem diferença de maiúsculas, espaços colapsados) mais o par de idiomas. Cada entrada também guarda o contexto (frase anterior e seguinte), a obra e a unidade.

## Regras de reutilização

1. Uma única tradução aprovada distinta: é reutilizada (`origin: memory`).
2. Várias aprovadas diferentes (por exemplo, "Run!" → "Corra!" e "Fuja!"): é reutilizada a que tiver o **mesmo contexto**. Sem desempate, a memória vira **sugestão** com alternativas, e a unidade é traduzida pela máquina com um aviso.
3. Revisadas e automáticas: nunca são reutilizadas automaticamente; aparecem em `memory.suggestion`.
4. **Retradução pedida** (`review retranslate`): a memória vira só sugestão para aquela unidade.
5. Outro par de idiomas nunca é consultado.

A memória está fora da `translation_key`. Uma nova aprovação só muda a tradução de outras páginas quando elas forem refeitas (por `--force` ou por outra mudança). Isso evita reprocessar a obra inteira a cada aprovação. **Decisão registrada** em `docs/LIMITATIONS.md`.

## Comandos

```powershell
translate-img memory stats saida\translation-memory.sqlite
translate-img memory export saida\translation-memory.sqlite tm.jsonl   # recusa destino existente
translate-img memory import outra.sqlite tm.jsonl                      # valida o cabeçalho
```

Formato JSONL: a primeira linha é `{"schema": "mcp-translate-img/memory", "version": 1}`. Cada linha seguinte traz:
- `source_lang`, `target_lang`
- `source_text`, `translation`, `status`
- `context_prev`, `context_next`
- `work_id`, `unit_id`, `updated_at`

Uma importação maior que 256 MiB é recusada.
