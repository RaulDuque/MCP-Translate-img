# Renderização e reconstrução visual (Fase 4)

O motor de renderização transforma `translation.json` (Fase 3) em imagens traduzidas.
**Os originais nunca são alterados.** A saída é PNG sem perdas, numa pasta separada.
Todo pixel fora das máscaras autorizadas sai idêntico ao original, e isso é verificado
em cada página.

## Uso

```powershell
# imagem, pasta ou ZIP + translation.json → pasta de saída
translate-img render obra\ --translation saida\translation.json --output traduzidas\ --profile pt-BR-v9
translate-img render obra\ --translation t.json --output traduzidas\ --dry-run      # nada é gravado
translate-img render --validate traduzidas\001.render.json                          # confere hashes e arquivos

# obra (projeto da Fase 3): retomada, seleção e isolamento de falhas
translate-img project render  Obra-PTBR\ [--chapters "Capitulo 01"] [--pages "*/001.png"] [--force PADRÃO]
translate-img project render-status Obra-PTBR\ --verify
translate-img project export Obra-PTBR\ --format cbz --to Obra.cbz [--per-chapter] [--exclude-review]
```

API Python (`mcp_translate_img.render.api`): `render_image`, `validate_render`,
`make_options`, `detect_bubbles`, `generate_text_masks`, `clean_image` e `layout_text`.
Para obras: `mcp_translate_img.render.project` (`render_project`, `render_status`,
`export_rendered_project`).

## Pipeline por página

1. **Integridade.** Confere o SHA-256 da imagem contra o `translation.json`. Imagem
   alterada depois da análise: a página é **bloqueada** e nada é desenhado.
2. **Validação geométrica** (`render/geometry.py`). Antes de qualquer modificação:
   - valores não finitos e polígonos degenerados, autointersectados ou fora da página;
   - unidades ou regiões duplicadas;
   - `bbox` diferente da união das regiões;
   - sobreposição acima de 35%;
   - divergência com o `analysis.json` (quando informado).

   Unidade inválida não modifica a imagem.
3. **Balões.** Detecção convencional `flood_v1`, ver [BUBBLE_DETECTION.md](BUBBLE_DETECTION.md).
4. **Máscaras.** Três por unidade, ver [TEXT_MASKING.md](TEXT_MASKING.md):
   - autorizada;
   - remoção;
   - composição.

   Balões com áreas sobrepostas (≥ 50% da menor) formam um **contêiner
   compartilhado**, dividido entre as unidades: cada pixel fica com o texto mais
   próximo. A área de composição exclui o texto de outras unidades (com margem) e
   a arte nítida dentro do contêiner, como separadores e ícones (004-B).
5. **Limpeza.** Métodos uniforme, degradê, suave (`smooth`, média gaussiana do
   fundo vizinho para brilhos suaves e máscaras grandes, 004-B), Telea/NS e IA
   opcional. Se o fundo não for seguro, o original é **preservado**. Ver
   [INPAINTING.md](INPAINTING.md).
6. **Tipografia.** Usa métricas reais das fontes e respeita o contorno do balão.
   *Overflow* vira revisão, e o texto **nunca é reescrito**. Ver
   [TYPESETTING.md](TYPESETTING.md) e [FONTS.md](FONTS.md).
7. **Composição em camadas e verificação** (`render/validate.py`):
   - dimensões, modo e alfa preservados;
   - zero pixels alterados fora das máscaras autorizadas;
   - PNG relido e comparado.

   Se a verificação falhar, a página vira `failed` e a saída é o original.

## Estados

Ver [QUALITY_CONTROL.md](QUALITY_CONTROL.md).

| Unidade | Significado |
|---|---|
| `rendered` | traduzida, limpa e composta |
| `review` | composta, mas precisa de olhar humano (texto fora de balão, tradução não revisada desenhada com `--include-unreviewed`, *overflow* contido) |
| `preserved` | original mantido de propósito (fundo inseguro, máscara vazia, glifos ausentes, marca `preserve_original`/`do_not_translate`, correção visual obsoleta, tradução pendente) |
| `blocked` | geometria inválida |
| `failed` | erro inesperado; isolado da página |

A página fica em `rendered` só quando **todas** as unidades estão em `rendered`. Se
alguma unidade está em `review` ou `preserved`, a página fica em `review`. Se nenhuma
unidade foi desenhada, fica em `preserved`. Uma página com unidades pendentes nunca é
apresentada como concluída.

## Camadas e diagnósticos

`--layers original,masks,clean,text,bubbles,ocr,compare` (ou `all`) grava camadas extras
em `layers/`. Elas são separadas da imagem final:

- **clean:** a página limpa, sem texto novo;
- **text:** o texto novo, RGBA;
- **masks / bubbles / ocr:** sobreposições de diagnóstico;
- **compare:** original e resultado lado a lado.

## Saída

- **Imagem avulsa ou pasta:** `<saída>/<nome>.png` e `<nome>.render.json`. Nomes que
  colidem (`a.jpg` e `a.png`) ficam `a.jpg.png` e `a.png.png`.
- **Obra:**
  - `chapters/<capítulo>/<página>.png`;
  - `pages/<caminho>.render.json`;
  - estado em `project.json` (`render` em cada página e `render_summary`).

Formato do `render.json`: ver [JSON_FORMATS.md](JSON_FORMATS.md#renderjson-fase-4).
Não contém caminhos absolutos.

## Formatos de imagem

| Entrada | Tratamento |
|---|---|
| RGB, RGBA, L, LA | preservados (canais e alfa; o alfa nunca é alterado) |
| P (paleta) | convertido para RGB/RGBA (registrado em `page.conversions`) |
| 1 (bitmap) | convertido para L (registrado) |
| CMYK, I;16, F e outros | recusados (`UnsupportedImageError`) |
| JPEG | lido; a saída é PNG sem perdas (não recomprime JPEG) |
| perfil ICC | copiado para o PNG de saída |
| EXIF | a orientação é registrada; a imagem **não** é girada, e as coordenadas são as dos pixels armazenados, como no OCR. Os demais metadados EXIF não são copiados |

Limite: 120 milhões de pixels por página (`MAX_RENDER_PIXELS`).

## Cache e validade

A chave (`render_key`) cobre:

- versão do motor;
- SHA-256 da imagem;
- *digest* das unidades;
- `analysis.json`;
- correções visuais da página;
- perfil (*digest*);
- identidade das fontes (SHA-256 de cada arquivo);
- inpainting (modelo + SHA-256);
- método de limpeza, `include_unreviewed` e camadas.

Se qualquer uma mudar, a página é refeita. Na retomada, uma página só é
reaproveitada se a chave coincidir **e** os arquivos baterem com os SHA-256
registrados. Uma saída adulterada é detectada e refeita.

Gravação transacional (`atomic_replace_file`), com a trava da obra adquirida **antes**
de ler o estado. Se a nova renderização falhar, o resultado anterior válido continua
em disco.

## Segurança (auditoria da Ordem 004, §24)

| Ameaça | Proteção | Teste |
|---|---|---|
| *Path traversal*, caminho absoluto | `write_file` recusa `..`, absoluto e vazio; nomes de saída vêm de `output_names` (só caminhos validados na ingestão) | `test_phase4_audit.py::test_write_file_rejects_traversal_and_absolute` |
| Link simbólico, *junction*, *reparse point* em `chapters/`, `layers/` ou `pages/` | `path_kind` em cada subpasta antes de gravar; a página falha isolada e nada é gravado fora | `test_output_through_link_or_junction_is_refused`, `test_project_render_with_linked_chapters_isolates_and_writes_nothing_outside` (junction no Windows, symlink no Linux) |
| *Hard link* no arquivo de saída | troca atômica por renomeação: o outro nome do inode não é alterado | `test_hard_linked_output_is_replaced_not_written_through` |
| Nomes reservados do Windows, Unicode, colisões, ZIP bomb | ingestão das Fases 2 e 3 (reutilizada pela renderização) | `test_ingest.py`, `test_paths.py`, `test_validation.py`, `test_images.py` |
| Imagem grande demais ou truncada | limite de 120 Mpx conferido no **cabeçalho**, antes de decodificar, sem alterar o limite global do Pillow; erro controlado | `test_pixel_limit_checked_from_header_without_global_side_effect`, `test_truncated_image_is_a_controlled_error` |
| Máscara excessiva | removal > 65% da área autorizada → `excessive_mask`, unidade preservada | `test_excessive_manual_mask_preserves_the_unit` |
| Fonte inválida | `FontManager` abre e confere `cmap`; fontes embutidas com SHA-256; `system:` sem `..` | `test_render_core.py::test_invalid_user_font_rejected`, `test_profiles_and_fonts_are_validated` |
| Modelo adulterado | SHA-256 conferido na instalação **e** antes de abrir com o ONNX Runtime | `test_tampered_inpainting_model_is_refused_before_loading` |
| JSON malformado ou adulterado | `visual-review.json` validado inteiro (esquema, versão, tipos, polígonos, tamanho) antes de qualquer gravação; `render.json` adulterado é detectado pelo SHA-256 do manifesto e refeito | `test_malformed_visual_review_stops_before_writing`, `test_malformed_or_tampered_render_json_is_detected_and_redone`, `test_oversized_visual_review_is_refused` |
| Concorrência | trava da obra (`OutputLock`) adquirida **antes** de ler o estado | `test_render_io.py::test_project_render_respects_lock` |
| Interrupção | manifesto gravado após cada página e no `finally`; trava liberada; retomada reaproveita o que terminou | `test_interruption_keeps_finished_pages_and_resumes` |
| Arquivos desconhecidos | nunca apagados nem exportados; a exportação usa só o manifesto | `test_unknown_files_are_preserved_and_never_exported` |
| Código remoto em modelos | só ONNX (sem *pickle*) no inpainting; conversões de tradução inspecionam o *pickle* e usam `weights_only=True` | `test_translation_provider.py` |

Limites residuais (TOCTOU com processo malicioso do mesmo usuário, SQLite, multiusuário,
queda de energia): `docs/LIMITATIONS.md`, L14–L16, L24, L25 e L27. Valem igualmente para
a renderização.
