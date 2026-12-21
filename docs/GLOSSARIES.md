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
4. **Validação:** a tradução final é conferida **por termo, contando ocorrências**:
   - nenhuma forma esperada no destino → `kind: missing`, a unidade vai para revisão;
   - menos ocorrências no destino do que na origem → `kind: fewer_occurrences`, só **aviso** (o destino pode usar pronome ou elipse legitimamente: "Mira? Mira, responda!" → "Mira? Responda!");
   - nada é imposto: o programa não força substituições que prejudiquem a frase.
5. **Idiomas:** cada entrada guarda o par de idiomas da sua camada. Com detecção automática (`--from` ausente), um glossário `en → pt-BR` só se aplica a falas detectadas como inglês; uma fala coreana usa só entradas `ko`. `pt` aceita `pt-BR`; `pt-BR` exige `pt-BR`.
6. **Entradas não verificadas:** `verified: false` (no arquivo inteiro ou por entrada) marca sugestões. Elas não são protegidas nem impostas; aparecem em `glossary_terms` com `status: sugestão não verificada` e, se ausentes, geram só um aviso (`unverified_missing`).
7. **Marcadores:** o padrão `ZXQn` é reservado: é recusado em `source`, `target`, `variants` e `accepted`; um texto de origem que já contenha `ZXQn` não é protegido. Marcadores de dois dígitos (`ZXQ1` × `ZXQ10`) não colidem.

Medido na obra sintética: nomes e termos preservados em 13/13 ocorrências e consistentes entre 3 capítulos (5/5 termos).

## Exemplo

`config/glossaries/exemplo-en-ptbr-v9.yaml` traz os termos protegidos do manual v9. **Não é uma tradução oficial aprovada pelo proprietário.** As formas em inglês foram deduzidas pelo desenvolvedor e estão marcadas como **sugestões não verificadas** (`verified: false`): não são impostas. O glossário é opcional e configurável por obra; para usar uma forma como termo protegido, copie o arquivo para o glossário da obra e marque a entrada conferida com `verified: true`.
