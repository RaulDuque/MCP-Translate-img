# Revisão manual (Fase 3)

As correções ficam em `review.json`, na pasta do projeto. O processamento **lê** esse arquivo e **nunca o altera**. As mudanças valem na próxima `project resume`: a correção muda a `translation_key` da página, que então é refeita. As outras páginas são reaproveitadas.

## Comandos

```powershell
translate-img review list saida --needs-review
translate-img review set saida p1a2b3c4d5e6/g001 --translation "cadê o jack?" --approve
translate-img review set saida p1a2b3c4d5e6/g002 --source-text "WHERE IS HE?"   # corrigir OCR
translate-img review set saida p1a2b3c4d5e6/g003 --language en                 # corrigir idioma
translate-img review approve saida p1a2b3c4d5e6/g004        # aprova a tradução atual
translate-img review flag saida p1a2b3c4d5e6/g005           # marcar para revisão
translate-img review retranslate saida p1a2b3c4d5e6/g001    # autoriza substituir a aprovada
translate-img review clear saida p1a2b3c4d5e6/g001          # remove as correções da unidade
translate-img review merge saida p1a2b3c4d5e6 g001 g002     # une grupos do mesmo balão
translate-img review split saida p1a2b3c4d5e6 g003 --part r005 --part r006
translate-img review order saida p1a2b3c4d5e6 g002 g001     # nova ordem de leitura
translate-img review history saida p1a2b3c4d5e6/g001        # versões anteriores
translate-img review restore saida p1a2b3c4d5e6/g001 2      # volta à versão 2 (cria versão nova)
translate-img project resume saida
```

## API do editor (checkpoint 004-A)

O futuro editor gráfico (Fase 6) e qualquer integração usam `mcp_translate_img.editor`,
nunca o JSON diretamente. Requisitos e contrato: [EDITOR_REQUIREMENTS.md](EDITOR_REQUIREMENTS.md).

```python
from mcp_translate_img import editor

unit = editor.get_unit(projeto, "p1a2b3c4d5e6/g001")  # camadas + revisão + histórico
editor.edit_translation(
    projeto, unit["id"], "cadê o jack?", expected_revision=unit["revision"]
)  # conflito → EditConflictError
editor.refresh(projeto, ["p1a2b3c4d5e6"])  # aplica (reaproveita a máquina)
```

- **Versões:** cada unidade do `review.json` tem `revision`, `updated_at` e `history` (até
  100 versões anteriores). Toda alteração da CLI ou da API cria uma versão; `restore` também.
  Esses metadados **não** invalidam a tradução: só o conteúdo entra na `review_digest`.
- **Aprovação cai com o conteúdo:** mudar o OCR corrigido ou a tradução retira a aprovação
  (salvo aprovação explícita na mesma operação). Com o OCR corrigido, a tradução revisada é
  mantida e volta para revisão.
- **Tradução automática preservada:** a unidade revisada guarda `raw_translation`/`styled_translation`
  anteriores; editar não exige o tradutor (a automática é reaproveitada quando a origem não mudou).

## Garantias

- **Aprovada nunca é sobrescrita:** uma tradução aprovada é usada como final (`status: approved`, `origin: manual`). Nem nova execução, nem troca de provedor, de modelo, de glossário ou de estilo a substituem. Só `review retranslate` (autorização explícita) ou `review clear` fazem isso.
- **Correção órfã:** cada correção guarda `expected_source`, o texto OCR no momento da correção. Se uma nova análise mudar esse texto, a correção **não** é aplicada: ela é preservada no `review.json`, listada como órfã no `review-report.md`, e a unidade vai para revisão.
- **Divisão:** cada parte recebe o retângulo, os polígonos e o texto OCR **das suas próprias regiões** (não mais o retângulo do grupo original). O texto pode ser corrigido com `--source-text`.
- **União:** o retângulo é a união das regiões; `source_group_ids` guarda os grupos originais e `regions[]` mantém cada polígono para a Fase 4.
- **Validação na CLI:** `merge`, `split` e `order` são recusados (nada é gravado) se citarem grupos ou regiões inexistentes, repetirem grupos ou regiões, tiverem partes vazias ou uma divisão que não cubra todas as regiões do grupo.
- **Correção inválida ou obsoleta:** nunca é ignorada em silêncio. A CLI grava em `basis` a impressão digital (regiões, retângulos, texto OCR) dos grupos citados. Se uma reanálise mudar o grupo, ou se a correção for inválida (por exemplo, editada à mão), ela **não é aplicada nem apagada**: aparece em `structure_issues` da página e no `review-report.md`, as unidades afetadas ficam em revisão e a página fica `needs_review`.
- **Geometria inválida:** unidade com retângulo fora da página, vazio ou incoerente com suas regiões recebe `geometry_valid: false` e nunca fica `render_ready`.
- **Concorrência otimista (API):** as funções do editor exigem `expected_revision`; se outra edição chegou antes, nada é gravado (`EditConflictError`).
- **Concorrência:** a CLI lê e grava o `review.json` sob a trava do projeto e espera até 30 s se outra execução estiver em andamento. Processos simultâneos de revisão não perdem atualizações (teste com 4 processos).

## Formato de `review.json`

```json
{
  "schema": "mcp-translate-img/review",
  "version": 1,
  "units": {
    "p1a2b3c4d5e6/g001": {
      "expected_source": "WHERE IS JACK?",
      "final_translation": "cadê o jack?",
      "approved": true,
      "note": "tom informal"
    }
  },
  "pages": {
    "p1a2b3c4d5e6": {"merge": [["g001", "g002"]], "split": {"g003": [["r005"], ["r006"]]},
                      "order": ["g002", "g001"]}
  }
}
```

**Campos de unidade:**
- `expected_source`, `source_text`, `source_language`
- `final_translation`, `approved`, `needs_review`
- `retranslate`, `note`
- `text_class` (004-C): corrige a classe automática da unidade (uma de `TEXT_CLASSES`; ver [COVERAGE_METRICS.md](COVERAGE_METRICS.md)). A origem fica `manual`.
- `preserve` (004-C): `true` mantém a unidade no idioma original por decisão do usuário (`preservation.kind: user_approved`); `false` anula a política do projeto para a unidade.
- `approved_basis` (004-B): 16 hexadecimais, digest de (origem efetiva, tradução) no
  momento da aprovação. Se a origem ou a tradução mudarem depois, a aprovação fica
  **invalidada** (`approval_state: invalidated`) e a unidade volta para revisão.
  Aprovações antigas, sem esse campo, aparecem como `legacy`.
- `translation_source` (004-B): a origem efetiva em que a tradução revisada foi
  escrita. Quando a origem muda, a tradução revisada fica **obsoleta**
  (`translation_state: obsolete`). Ela é preservada, não é aprovada e volta para
  revisão; nunca é substituída automaticamente.

**Campos de página:** `merge`, `split`, `order`, `basis` (grupo → impressão digital de 16 hexadecimais, gravada pela CLI).

**Regras:**
- outros campos são recusados;
- `approved` exige `final_translation`;
- o arquivo é limitado a 64 MiB.
