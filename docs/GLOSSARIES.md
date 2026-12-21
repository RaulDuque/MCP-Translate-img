# Glossários (Fase 3)

Os glossários garantem que nomes e termos sejam traduzidos (ou preservados) do mesmo jeito em todas as páginas e capítulos.

## Camadas e precedência

| Camada | Origem | Precedência |
|---|---|---|
| `global` | `--glossary ARQ` | menor |
| `work` (obra) | `--work-glossary ARQ` | média |
| `override` | entradas passadas pela API (`entries_from`) | maior |

Uma camada de precedência maior substitui a entrada com a mesma chave (o termo de origem, normalizado). O glossário só vale quando os idiomas declarados (`source_language`/`target_language`) combinam com o par traduzido.

## Formato (YAML ou JSON)

```yaml
schema: mcp-translate-img/glossary
version: 1
id: minha-obra
source_language: en        # opcional
target_language: pt-BR     # opcional
entries:
  - {source: Jack Valantier, keep: true, category: character}
  - {source: warp drive, target: motor de dobra, category: science, gender: m}
  - source: Ironhold
    keep: true
    category: place
    variants: [Iron Hold]
    notes: cidade natal
```

| Campo | Obrigatório | Significado |
|---|---|---|
| `source` | sim | termo no idioma de origem |
| `target` **ou** `keep: true` | um dos dois | tradução fixa, ou manter o termo original |
| `category` | não | `character`, `place`, `organization`, `technique`, `science`, `medical`, `fantasy`, `term`, `other` |
| `gender` | não | `m`, `f`, `n`; ajusta o artigo português anterior ao termo |
| `variants` | não | outras grafias na origem |
| `accepted` | não | outras formas aceitas no destino (não contam como violação) |
| `case_sensitive` | não | padrão `false` |
| `notes` | não | livre |

Regras de validação:
- campos desconhecidos são recusados;
- termos duplicados na mesma camada são recusados;
- o prefixo `ZXQ` é reservado;
- arquivos com mais de 4 MiB e links são recusados.

## Como é aplicado

1. **Busca:** as ocorrências são procuradas com fronteira de palavra (`(?<![\w-])…(?![\w-])`). Em CJK, a busca é literal. Termos mais longos têm prioridade e as ocorrências não se sobrepõem.
2. **Proteção:** cada ocorrência vira um marcador `ZXQn` antes da tradução (veja `docs/TRANSLATION_PROVIDERS.md`).
3. **Restauração:** o termo do glossário volta no lugar do marcador, e o artigo anterior concorda com o gênero.
4. **Validação:** a tradução final é conferida. Um termo esperado ausente vira `glossary_violations` e a unidade vai para revisão.

Medido na obra sintética: nomes e termos preservados em 13/13 ocorrências e consistentes entre 3 capítulos (5/5 termos).

## Exemplo

`config/glossaries/exemplo-en-ptbr-v9.yaml` traz os termos protegidos do manual v9. **As formas de origem em inglês são suposições do desenvolvedor e precisam da revisão do proprietário.**
