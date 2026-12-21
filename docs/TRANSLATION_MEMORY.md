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

## Segurança e limites

- **Links e hard links:** o banco e os arquivos auxiliares do SQLite (`-journal`, `-wal`, `-shm`) precisam ser arquivos comuns com um único nome, ou não existir. Symlink, junction, reparse point, pasta e hard link são recusados, porque o SQLite gravaria no alvo. Dentro do projeto, nenhum componente entre a pasta do projeto e o banco pode ser link; numa memória externa (`--memory`), a pasta que contém o arquivo precisa ser comum.
- **Identidade:** dispositivo e inode (índice de arquivo no Windows) são conferidos antes e depois da abertura.
- **Conteúdo:** um arquivo existente precisa ter o cabeçalho `SQLite format 3`, no máximo 2 GiB e só o esquema esperado. Gatilhos, visões e tabelas estranhas são recusados. `trusted_schema=OFF`, `journal_mode=DELETE` (nunca WAL/SHM), `quick_check` na abertura e limite de páginas.
- **Concorrência:** gravações em `BEGIN IMMEDIATE` com espera de até 30 s; vários processos podem gravar na mesma memória sem perder entradas (teste com 4 processos).
- **Importação:** tudo ou nada, numa transação. Cada linha é validada: JSON objeto, campos de texto, status conhecido, tags de idioma válidas, até 4000 caracteres por campo e 64 KiB por linha, até 1 000 000 de entradas e 256 MiB por arquivo. Qualquer erro cancela a importação inteira ("nada foi importado").
- **Limites residuais:** `docs/LIMITATIONS.md` (L27). Entradas `approved` importadas passam a ser reutilizadas: importe só memórias de origem confiável.
