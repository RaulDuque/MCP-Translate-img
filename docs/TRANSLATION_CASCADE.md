# Cascata de tradução (004-D §12 a §17)

**Situação: implementada no checkpoint 004-D, experimental e desligada por
padrão.** O padrão continua o motor rápido (004-C §17; L67). A cascata é mais
um modo do motor contextual (`--contextual cascade`), ao lado de `off`, `full` e
`hybrid`, que continuam iguais ([CONTEXTUAL_TRANSLATION.md](CONTEXTUAL_TRANSLATION.md)).

| Módulo | Papel |
|---|---|
| `translation/project.py` | `_run_cascade`: os dois estágios, o estado no manifesto e a retomada |
| `translation/engine.py` | encaminhamento (`routing_reasons`, `_routed`) e decisão (`decide_second_opinion`) |
| `translation/llm.py` | `LlmContextProvider`: o modelo local, com cache opcional |
| `translation/llm_cache.py` | cache SQLite das respostas do modelo |
| `translation/review.py`, `editor.py` | motor escolhido por unidade (L65) |

## Fluxo

```
motor rápido (todas as unidades)
  → verificações → 1º modelo (--llm-model) só nas unidades encaminhadas
  → verificações → 2º modelo (--cascade-model) só no que continua com problema
  → revisão humana
```

A execução é **em etapas**, para que os dois modelos nunca fiquem na GPU ao
mesmo tempo:

1. **Estágio 1.** O motor rápido traduz todas as páginas, e o 1º modelo revisa as
   unidades encaminhadas de **todas** as páginas. Cada resposta do modelo é
   gravada no cache. No fim, o servidor do 1º modelo é encerrado.
2. **Estágio 2.** As páginas são refeitas. A saída do motor rápido é
   reaproveitada, e o 1º modelo roda **só do cache** (`cache_only`): o servidor
   não é iniciado. O 2º modelo é iniciado e recebe só as unidades que continuam
   com algum motivo de encaminhamento depois do 1º.

O contexto deixado para as páginas seguintes é sempre o do estágio 1
(`cascade_context` no JSON da página). Assim, o pedido refeito ao 1º modelo no
estágio 2 é idêntico ao original e é encontrado no cache, mesmo depois de uma
retomada.

## Encaminhamento

O critério é o do híbrido (004-C §15). Vão ao modelo só as traduções
automáticas, não revisadas, de origem confiável e com estado `translated` ou
`needs_review`, que tenham pelo menos um destes sinais:

- um achado de `REVISABLE_CHECKS`: idioma residual, omissão, negação, pessoa,
  repetição, fragmento, adição, frase incompleta, lixo, número, nome,
  interrogação ou trecho não traduzido;
- tradução idêntica ao original;
- termo de glossário obrigatório ausente ou alterado.

Unidades sem sinal, de origem suspeita, revisadas ou aprovadas nunca são
encaminhadas. No estágio 2, os motivos são recalculados sobre o resultado depois
do 1º modelo. Ambiguidade de pronome, literalismo e mudança de sentido **sem
alerta** não são detectados: uma tradução sem alertas não é necessariamente
correta.

## Seleção entre alternativas

Cada modelo passa por `decide_second_opinion` (regra 23 do `CLAUDE.md`). Ter
menos alertas não basta. A alternativa só é adotada se:

1. não falhar nem vier vazia (`contextual_failed`);
2. não introduzir nenhum problema novo (`introduces_problems`);
3. resolver pelo menos um dos problemas que motivaram o encaminhamento
   (`resolves_routed_problem`; caso contrário, `no_routed_problem_resolved`).

A exceção é o pedido explícito de uma pessoa (`user_requested`, abaixo): a
alternativa é adotada sem exigir problema resolvido, mas continua recusada se
introduzir problema novo.

Cada unidade encaminhada acumula registros em `alternatives`, com `stage` (1 ou
2) na cascata: motor (`llamacpp:<modelo>`), texto, códigos das verificações,
motivos (`routed`), problemas resolvidos e introduzidos, decisão (`adopted`,
`reason`) e se as traduções divergem (`divergent`). Quando uma versão é adotada,
a anterior fica registrada com `replaced_by`. Uma falha do modelo vira registro
`contextual_unavailable`, sem quebrar a página.

**Tudo continua pendente de revisão.** Uma versão adotada recebe o motivo
"tradução contextual adotada: revisar" (regra 21). Traduções revisadas e
aprovadas nunca são tocadas.

## Motor por unidade (L65)

Em `review.json`, cada unidade aceita `engine` = `fast` ou `contextual`. O
`editor.request_retranslation(..., engine=...)` grava o pedido junto com a
retradução.

- `fast`: a unidade nunca vai a nenhum modelo de revisão (`hybrid`/`cascade`).
- `contextual`: a unidade vai ao **1º** modelo mesmo sem problema detectado
  (motivo `user_requested`). Isso não vale para origem suspeita nem para texto
  revisado.
- Sem modelo configurado no projeto, a unidade com `contextual` fica sinalizada
  para revisão, com o pedido explicado.

## Uso

```
translate-img project run <obra> --output <saida> --to pt-BR \
    --contextual cascade --llm-server <pasta-dos-modelos>/llama-server.exe \
    --llm-model <pasta-dos-modelos>/Qwen3.5-4B-Q4_K_M.gguf \
    --cascade-model <pasta-dos-modelos>/gemma-4-12b-it-qat-q4_0.gguf \
    --llm-gpu-layers 99 --llm-context 4096
```

- `--cascade-model` exige `--llm-server` e `--llm-model`. O 2º modelo usa o
  mesmo servidor, contexto e consentimentos do 1º.
- `--cascade-gpu-layers N` define as camadas na GPU do 2º modelo. O padrão é o
  valor do 1º.
- `project resume` retoma o modo e o estágio gravados. Os caminhos de servidor e
  modelos precisam ser informados de novo.

## Perfis e fallback

Os perfis `economico` (rápido), `equilibrado` (`hybrid`) e `qualidade`
(`full`) **não** incluem a cascata: ela só é escolhida com
`--contextual cascade`, que prevalece sobre o perfil.

Se o 1º ou o 2º modelo faltar, vale o padrão: erro claro, sem download. Com
`--contextual-fallback fast`, o projeto inteiro cai para o motor rápido (não
para o híbrido com o modelo restante). O manifesto grava então
`contextual: off`, `contextual_requested: cascade` e o motivo.

## O que fica registrado

- `project.json → settings`: `contextual: cascade`, `contextual_model` e
  `cascade_model` (só os nomes dos arquivos, nunca caminhos).
- `project.json → cascade`: `models`, `stage`, `stage1_started_at`,
  `stage1_finished_at`, `stage1_summary` (processadas, reaproveitadas, com
  falha), `stage2_finished_at`, `stage2_reviser` (motores do estágio 2) e
  `stage1_cache_misses`. `stage` vale 1 ou 2 durante a execução e 3 quando ela
  termina.
- A identidade de tradução de cada página inclui o estágio e o `describe()` de
  cada modelo (nome, SHA-256, licença, temperatura). Trocar um modelo refaz as
  páginas.
- No JSON de cada página: `alternatives` por unidade e `cascade_context`.

## Cache das respostas

O arquivo `llm-cache.sqlite` fica na **pasta de saída** do projeto, que é
privada e nunca vai para o repositório. A chave é o SHA-256 do pedido inteiro:
modelo e seu SHA-256, protocolo, mensagens, esquema, temperatura e teto de
tokens. Qualquer mudança gera outra chave. A resposta guardada passa pelas
mesmas validações de uma resposta nova. Respostas acima de 4 MiB não são
guardadas. Só a cascata usa o cache; os modos `full` e `hybrid` não usam.

## Limitações

- A cascata não tem avaliação humana independente e não é o padrão. Os
  números comparativos (§16) ficam no relatório do checkpoint.
- No modo `full`, `engine: fast` por unidade é ignorado, porque o modelo
  traduz a página inteira.
- (Corrigido no fechamento do 004-D.) Antes, o estágio ficava em 2 depois de
  uma execução completa, e páginas novas de uma execução seguinte só passavam
  pelo 2º modelo. Agora o estágio vira 3 (concluída) e `stage2_reviser` guarda
  os motores do estágio 2. A execução seguinte recomeça pelo estágio 1, que
  reaproveita as páginas já concluídas com esses mesmos motores; só as novas ou
  alteradas vão ao 1º modelo.
- O cache não tem limpeza automática nem limite total de tamanho.
- Recursos, troca de modelos e GPU: [RESOURCE_MANAGEMENT.md](RESOURCE_MANAGEMENT.md).
