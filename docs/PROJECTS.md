# Obras, capítulos e retomada (Fases 3 e 4)

Um **projeto** é a pasta de saída de uma obra: OCR + tradução por página, com manifesto persistente, retomada e processamento incremental. **Os originais nunca são alterados.**

## Uso

```powershell
# primeira execução (ou continuação): imagem, pasta, ZIP ou pastas aninhadas
translate-img project run D:\obras\minha-obra --from en --to pt-BR --style pt-BR-v9 `
    --work-glossary glossario.yaml --output D:\saidas\minha-obra

translate-img project run obra.zip --to pt-BR --output saida --dry-run   # plano, nada gravado
translate-img project resume D:\saidas\minha-obra                        # mesmas opções gravadas
translate-img project resume D:\saidas\minha-obra --input E:\obra-movida
translate-img project status D:\saidas\minha-obra
translate-img project export D:\saidas\minha-obra --zip D:\resultado.zip
translate-img project validate D:\saidas\minha-obra\pages\Cap-01\001.png.translation.json
```

Selecionar e refazer páginas:

| Opção | Efeito |
|---|---|
| `--chapters 'Cap-0*'` / `--pages 'Cap-01/00*'` | processa só o que casar (padrões `fnmatch`; repetível) |
| `--force 'Cap-02/*'` | refaz as páginas mesmo válidas |
| `--no-retry-failed` | não tenta de novo páginas com falha |
| `--chapter-depth N` | `0` = obra sem capítulos; `N` = os N primeiros níveis de pasta (ex.: `Volume/Capítulo`); padrão = a pasta que contém a página |
| `--ocr-profile auto\|multi\|korean` | padrão `auto`; veja `docs/OCR_SELECTION.md` |
| `--memory ARQ` / `--no-memory` | memória de tradução compartilhada ou desativada |
| `--reading-order ltr\|rtl` | ordem dos grupos |

API Python:

```python
from mcp_translate_img import translate_project, resume_project

report = translate_project(
    "obra.zip", "saida", target_language="pt-BR", source_language="en", style="pt-BR-v9"
)
report = resume_project("saida")
```

## Estrutura da saída

```text
saida/
  project.json                      manifesto (esquema mcp-translate-img/project 1.0)
  review.json                       correções manuais (opcional; nunca alterado pelo processamento)
  translation-memory.sqlite         memória local (opcional)
  pages/Cap-01/001.png.analysis.json
  pages/Cap-01/001.png.translation.json
  exports/Cap-01/001.png.txt        texto por página
  exports/Cap-01/capitulo.txt       texto do capítulo
  exports/Cap-01/capitulo.script.txt roteiro no formato do manual v9 (só com pt-BR-v9)
  exports/review-report.md          unidades a revisar, motivos e correções órfãs
  visual-review.json                correções visuais (Fase 4; opcional; versionado)
  pages/Cap-01/001.png.render.json  diagnóstico da renderização (Fase 4)
  chapters/Cap-01/001.png           imagem traduzida, PNG sem perdas (Fase 4)
  layers/Cap-01/001.png.*.png       camadas opcionais: comparação, máscaras, limpa (Fase 4)
  .mcp-translate-img.lock           trava contra execução concorrente
  .mcp-translate-img-local.json     dica local do caminho da entrada (não exportada)
  clean/Cap-01/001.png               versão limpa, sem texto (project clean; Fase 6)
  clean/limpeza.md                  o que foi apagado e o que ficou, com o motivo
  .backup/review-<data>.json        cópia de review.json antes de cada gravação (as 200 mais recentes)
  .backup/visual-review-<data>.json cópia de visual-review.json antes de cada gravação
```

As cópias em `.backup/` são a rede de segurança das decisões da pessoa (traduções,
aprovações, cortes, balões criados, ajustes visuais). Para voltar a um ponto
anterior, feche a janela e copie a cópia desejada por cima do arquivo do projeto.
Elas nunca entram em exportações.

A hierarquia da entrada é preservada. Nomes repetidos em capítulos diferentes (`Cap-01/1.png`, `Cap-02/1.png`) não colidem. Nomes Unicode são aceitos depois da validação de segurança da ingestão (Fase 2).

## Renderização da obra (Fase 4)

```powershell
translate-img project render        SAIDA [--chapter C] [--page P] [--profile pt-BR-v9] [--layers compare]
translate-img project render-status SAIDA [--verify]
translate-img project export        SAIDA --format images|zip|cbz --to DESTINO
```

- **Entradas:** a renderização lê a tradução já gravada em `pages/` e o original (pela dica
  local ou por `--input`), sempre conferindo o SHA-256 da página.
- **Chave de cache:** a página só é refeita quando muda alguma destas entradas:
  - a imagem;
  - a tradução;
  - o perfil visual;
  - as fontes (SHA-256);
  - as correções visuais da página;
  - o motor de inpainting e as opções.

  Uma saída alterada fora do programa (SHA-256 diferente do manifesto) é refeita e
  registrada.
- **Isolamento de falhas:** um erro numa página vira `failed` nessa página, e o restante
  continua. Páginas sem tradução ficam `blocked`.
- **Manifesto:** o `project.json` ganha os campos abaixo, ao lado dos dados de tradução,
  que não são alterados.
  - `pages{}.render`: `key`, `state`, `render_file`, `render_sha256`, `output`,
    `output_sha256`, `units`, `seconds`, `errors`;
  - `render_summary`: estados, perfil e última execução.
- **Exportação:** contém só as imagens traduzidas, em `chapters/…`. Não inclui originais,
  JSON interno nem caminhos absolutos. ZIP e CBZ são gravados em fluxo, com destino
  atômico. Páginas `failed` ou `blocked` não são exportadas (aviso no resumo).

Detalhes: `docs/RENDERING.md` e `docs/IMAGE_EXPORT.md`.

## Identificadores e ordem

- **Página:** `p` + 12 dígitos hexadecimais do SHA-256 do caminho relativo. O identificador fica estável entre execuções e não depende da ordem nem do conteúdo.
- **Unidade:** `<id da página>/<id do grupo>`, por exemplo `p1a2b3c4d5e6/g001`.
- **Ordem:** natural (`2.png` antes de `10.png`), por capítulo e por página.
- **Limites:** não há limite de capítulos. Os limites de recursos são os da ingestão (tamanho, pixels, quantidade de arquivos).

## Validade, retomada e processamento incremental

Cada página guarda duas chaves no manifesto.

| Chave | Calculada a partir de |
|---|---|
| `analysis_key` | SHA-256 da imagem + motor OCR e modelos (com SHA-256) + perfil OCR + idioma manual + direção + limiares + versão do esquema e do agrupamento |
| `translation_key` | análise + versão da lógica (`ENGINE_VERSION`) + provedor e **modelos da rota** + idiomas + **conteúdo** do perfil de estilo + **conteúdo** do glossário + correções da página no `review.json` + profundidade de capítulo |

Numa nova execução, a página:

| Situação | O que acontece |
|---|---|
| ambas as chaves iguais e arquivos presentes | é **reaproveitada** (sem OCR nem tradução) |
| imagem modificada (SHA diferente) | OCR e tradução são refeitos |
| motor ou modelo OCR, perfil ou configuração diferentes | OCR e tradução são refeitos |
| glossário, estilo, provedor, modelo de tradução ou revisão diferentes | só a tradução é refeita (o OCR é reaproveitado) |
| página nova | é processada |
| página com falha | é tentada de novo (exceto com `--no-retry-failed`) |
| página removida da entrada | estado `missing`; os resultados são **preservados** |

Nunca se reutiliza tradução obsoleta em silêncio: qualquer diferença na chave refaz a página. A `translation_key` também inclui o limiar de confiança de idioma (`language_min_confidence`).

**Integridade antes de reutilizar:** a existência do arquivo não basta. A análise é refeita se o JSON estiver ilegível, fora do esquema, de outra imagem/caminho ou com digest diferente do manifesto. A tradução é refeita se o SHA-256 do arquivo (`translation_sha256`) não conferir, se o esquema, o identificador ou o caminho da página divergirem, ou se ela vier de uma análise anterior (`translation_analysis_sha256`). As exportações só incluem traduções que passam nessa verificação.

**Manifesto validado:** identificador de página = hash do caminho; caminho relativo seguro (sem `..`, absoluto ou link); estado conhecido; hashes hexadecimais de 64 dígitos. Um `project.json` ilegível ou inválido interrompe a execução **sem sobrescrever nada** (antes, um manifesto corrompido era tratado como projeto novo).

**Falha não destrói resultado anterior:** se a nova tradução de uma unidade falhar, a tradução anterior íntegra é mantida (`preserved_from_previous`, em revisão); se a página inteira falhar, os arquivos anteriores ficam intactos. As aprovações do `review.json` nunca são tocadas.

**Interrupção:** o manifesto é regravado (troca atômica) depois de **cada página**. Ctrl+C perde no máximo a página em andamento, que volta a `pending`. O histórico (`history`) registra cada execução, inclusive as interrompidas.

**Falhas isoladas:** uma página com erro fica `failed`, com a mensagem, e as outras seguem. O código de saída é 4 quando houve falhas.

Estados de página: `pending`, `analyzing`, `analyzed`, `translating`, `translated`, `needs_review`, `failed` e `missing`. Ficam reservados para a Fase 4: `cleaning`, `cleaned`, `rendering`, `rendered`.

## Segurança

- **Trava** (`OutputLock`): duas execuções na mesma saída são recusadas. O manifesto, o `review.json` e a memória só são lidos **depois** da trava, e a pasta é revalidada com ela; uma mudança feita por outro processo antes da trava nunca se perde. A CLI `review` e `project export` usam a mesma trava, esperando até 30 s. O `--dry-run` não cria, trava nem grava nada.
- **Separação:** a saída precisa estar separada da entrada (fora dela, sem contê-la).
- **Pasta alheia:** uma pasta não vazia que não seja um projeto é **recusada**, sem nada alterado; o programa nunca mistura resultados com arquivos do usuário.
- **Gravação:** cada arquivo é gravado por troca atômica (`atomic_replace_file`). Subpastas são criadas uma a uma, e **links ou arquivos no caminho são recusados**, para que nada seja gravado fora da saída.
- **Sem caminhos absolutos:** o `project.json` não guarda nenhum. A dica do local da entrada fica num arquivo local separado, que não é exportado.
- **Recuperação:** trocas interrompidas da Fase 2 são recuperadas pelo mesmo mecanismo (`safe_output.recover`).
- **Concorrência:** a trava não autentica processos. Um processo malicioso do mesmo usuário pode contorná-la; veja `docs/LIMITATIONS.md` (TOCTOU, multiusuário, queda de energia).
