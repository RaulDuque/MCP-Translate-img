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
translate-img project resume saida
```

## Garantias

- **Aprovada nunca é sobrescrita:** uma tradução aprovada é usada como final (`status: approved`, `origin: manual`). Nem nova execução, nem troca de provedor, de modelo, de glossário ou de estilo a substituem. Só `review retranslate` (autorização explícita) ou `review clear` fazem isso.
- **Correção órfã:** cada correção guarda `expected_source`, o texto OCR no momento da correção. Se uma nova análise mudar esse texto, a correção **não** é aplicada: ela é preservada no `review.json`, listada como órfã no `review-report.md`, e a unidade vai para revisão.
- **Divisão:** cada parte começa sem texto (`status: skipped`) até receber `--source-text`. O programa não inventa como dividir o texto.
- **Estrutura antiga:** referências a grupos ou regiões que não existem mais são ignoradas, e a página deve ser revista.
- **Concorrência:** a CLI usa a trava do projeto. Não é possível editar a revisão durante um `project run` na mesma pasta.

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

**Campos de página:** `merge`, `split`, `order`.

**Regras:**
- outros campos são recusados;
- `approved` exige `final_translation`;
- o arquivo é limitado a 64 MiB.
