# Registro de limitações e decisões

Atualizado a cada fase. "Decisão" = escolha técnica reversível tomada pelo executor (CLAUDE.md, regra 11).

## Limitações atuais (v0.2.0, Fase 2)

| # | Limitação | Impacto | Fase prevista |
|---|---|---|---|
| L1 | Não há tradução, limpeza nem renderização. `translate_image`/`translate_batch` e a CLI legada sem `--dry-run` falham com código 3. | O produto analisa, mas ainda não traduz. | 3–4 |
| L2 | **Não há detecção de balões.** Os grupos vêm de uma heurística de proximidade de linhas (`heuristic_proximity_v1`): distância vertical ≤ 0,8 × altura da linha, alinhamento e altura parecida. `bubble_id` fica sempre `null`. | Balões encostados podem ser unidos. Linhas muito espaçadas do mesmo balão podem ser separadas. Texto fora de balão (narração, SFX) também é agrupado. | 3 |
| L3 | Ordem de leitura aproximada: linhas de cima para baixo e, dentro de uma faixa, esquerda→direita (`ltr`) ou direita→esquerda (`rtl`). Não entende a ordem dos quadros. | Em páginas com quadros complexos, a ordem pode divergir da leitura humana. | 3 |
| L4 | **Coreano** exige o perfil `korean` (`models prepare --profile korean`, download de 13,5 MB). O perfil padrão `multi` (PP-OCRv6) não tem Hangul: medido CER 1,0, sem nenhum texto. Ainda não há troca automática de perfil por página. | O usuário precisa escolher o perfil ao analisar manhwa. | 3 |
| L5 | **Texto vertical** (japonês e chinês): testado só num caso sintético simples, com CER 0. Colunas são lidas da direita para a esquerda. Furigana, colunas muito juntas e texto vertical misturado com horizontal não foram avaliados. Todo grupo vertical é marcado para revisão. | Mangá real pode ter erros de ordem e de agrupamento. | 3 |
| L6 | Testes de reconhecimento com **imagens sintéticas** (fontes do sistema, fundo limpo) e só duas páginas reais (as referências). Não há medida em páginas reais variadas: retícula, fontes manuscritas, SFX estilizado. | As métricas (CER 0) são otimistas para material real. | contínua |
| L7 | Detecção de idioma: textos latinos com menos de 12 letras, palavra única, onomatopeia ou confiança < 0,8 viram `und`. Han sem kana vira `zh` com confiança no máximo 0,85; com menos de 4 ideogramas vira `und`, porque o japonês também usa kanji. Candidatos latinos: 14 idiomas. | `und` é frequente em balões curtos. A referência inglesa ("NAH, I'D WIN.", 8 letras) dá `und` de propósito. Use `--from`. | — |
| L8 | Imagens muito **largas** (> 2,5 × a altura) não são divididas. Corte vertical partia palavras ("FROM" → "FRO ROM", visto no smoke test). Acima de 2000 px no lado maior, o RapidOCR reduz a imagem internamente. | Texto pequeno em painéis panorâmicos muito largos pode se perder. | 3 |
| L9 | A orientação EXIF é **ignorada**, com aviso no JSON. As coordenadas referem-se aos pixels armazenados. Uma foto girada por EXIF é analisada "deitada". | Raro em scans; o aviso permite corrigir manualmente. | — |
| L10 | Desempenho em CPU (Intel Alder Lake, 24 threads lógicas; ORT com 4 threads): ~1,5 s por página de 1000 px e ~11 s para um webtoon de 720 × 5200. Pico de ~480 MB com dois motores carregados. Sem GPU. | Capítulos longos levam minutos. | 5 |
| L11 | Os testes de symlink são pulados no Windows sem privilégio; rodam no CI Linux. O teste de junction roda no Windows. | — | — |
| L12 | `.env` não é lido automaticamente; só as variáveis de ambiente do processo. | O usuário precisa exportar as variáveis. | a decidir |
| L13 | Perfis de estilo são validados, mas ainda não são aplicados a texto. | Nenhum efeito de estilo ainda. | 3 |
| L14 | TOCTOU na pasta de saída: um processo **do mesmo usuário** que troque `diagnostics/` por um link entre a última verificação e a renomeação não é 100% evitável. Isso exigiria APIs relativas a descritores de diretório (`openat`/`renameat`), que o Python não oferece no Windows. As verificações são repetidas imediatamente antes de cada renomeação, e a pasta de preparo é criada por `mkdtemp` (0700 no POSIX). | Risco residual baixo: exige um processo local malicioso com as mesmas permissões. | — |
| L15 | Se o processo morrer no meio da troca, o estado só é corrigido na **próxima** execução na mesma pasta, pelo diário. Até lá podem existir `.mcp-translate-img-backup-*` e `.mcp-translate-img-staging-*`. Quando a recuperação não consegue comprovar propriedade ou integridade, ela **não apaga nada**: preserva o backup e bloqueia novas análises nessa saída (`OutputRecoveryError`) até a conferência manual. Os casos são: diário ausente, corrompido ou inválido com arquivos no backup; conteúdo divergente; destino ocupado; links no caminho. | Sem perda de dados. Em casos raros, exige ação manual, descrita na mensagem de erro. | — |
| L16 | **Durabilidade:** o marcador e o diário são gravados com `flush` + `fsync` antes de qualquer movimentação; no POSIX, as pastas envolvidas também recebem `fsync`. **Encerramento do processo** (exceção, Ctrl+C, `kill`, travamento) é recuperado de forma determinística. **Perda abrupta de energia ou falha do SO** depende do sistema de arquivos: renomeações recentes podem ou não ter persistido. No Windows, o Python não permite `fsync` de diretórios, e a persistência das renomeações fica a cargo do NTFS. Não há garantia de atomicidade contra queda de energia. Nesse caso, a recuperação conservadora preserva o que não consegue comprovar. | Após queda de energia, pode ser necessária recuperação manual; os dados não são apagados. | — |
| L17 | Pastas com prefixo reservado (`.mcp-translate-img-staging-*` / `-backup-*`) sem marcador válido são preservadas e apenas sinalizadas no log, sem bloquear a análise. Elas não são limpas automaticamente. | O usuário remove manualmente o que for seu, ou sobras de versões antigas. | — |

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

## Decisões técnicas (Fase 2)

- **D10 — Licença MIT**, autorizada pelo proprietário; titular "Andvarion Forge". O classificador `Private :: Do Not Upload` continua no pyproject para impedir upload acidental ao PyPI; removê-lo é decisão de publicação.
- **D11 — Violação de segurança aborta a entrada inteira; imagem corrompida isola só a página.** Um ZIP com traversal ou bomba é hostil, e processar "o resto" seria arriscado. Uma página truncada é acidente comum.
- **D12 — Membros de ZIP extraídos para nomes gerados** (`0001.png`) e não para o nome original. Elimina traversal, nomes reservados e colisões no disco. O nome original segue só no JSON.
- **D13 — Contagem real de bytes no ZIP:** o `zipfile` do CPython já para no tamanho declarado e verifica o CRC. Nosso contador é uma segunda barreira, independente, com orçamento total do lote, testada com um arquivo simulado que mente sobre o tamanho.
- **D14 — Junctions detectadas por `st_file_attributes & FILE_ATTRIBUTE_REPARSE_POINT`**, que funciona no Python 3.11 (`Path.is_junction` só existe a partir do 3.12).
- **D15 — Modelos do perfil `multi` copiados do wheel `rapidocr`**, sem rede, com SHA-256 fixado no catálogo. Só o coreano exige download, e só com `models prepare`. O RapidOCR recebe `model_path` explícito e nunca baixa nada sozinho.
- **D16 — PP-OCRv6 small como reconhecedor padrão**: um único modelo para latim, chinês e japonês, embutido no wheel. O PP-OCRv5 mobile coreano é o perfil separado.
- **D17 — 4 threads no ONNX Runtime por padrão.** Medido num CPU de 24 threads lógicas e 16 núcleos: 1 thread → 4,2 s; 2 → 2,1 s; 4 → 1,29 s; 6 → 1,39 s; 8 → 1,6 s; padrão do ORT → 2,9 s. Configurável por `MCP_TRANSLATE_IMG_OCR_THREADS`.
- **D18 — Imagem entregue ao RapidOCR como array BGR**, e não como caminho: evita a rotação EXIF implícita e mantém as coordenadas no espaço do arquivo.
- **D19 — Webtoon em faixas horizontais** quando altura > 2,5 × largura. A faixa tem 2 × a largura, com sobreposição de 15% e no mínimo 256 px. Caixas duplicadas são removidas por IoU de contenção ≥ 0,5.
- **D20 — Detecção de idioma em duas camadas:** regras de escrita Unicode para CJK, onde estatística de n-gramas erra em textos curtos, e py3langid (BSD, modelo embutido, sem rede) restrito a 14 idiomas latinos, com probabilidades normalizadas. A preferência é por `und` a um palpite.
- **D21 — Regiões brutas e grupos separados no JSON.** Cada região guarda o texto e as coordenadas originais do OCR. O grupo traz `text` (linhas separadas por `
`) e `text_joined` (sem espaço entre caracteres CJK).
- **D22 — `--overwrite` troca só os arquivos gerados** (`analysis.json`, conferido pelo esquema, e `diagnostics/img-NNNN.png`). Sem a flag, uma análise existente é recusada. *Revisado na auditoria do PR #4: veja D23.*
- **D23 — Saída transacional** (`safe_output.py`). Na v0.2.0 original, `--overwrite` apagava o resultado anterior **antes** do OCR, e uma falha posterior o perdia. Agora a troca acontece só depois do sucesso: preparo isolado, validação e troca com diário. A recuperação automática acontece na próxima execução.
- **D24 — Falha total com `--overwrite` não troca nada.** Se nenhuma página foi analisada e havia resultado anterior, ele é preservado (código 4). Falha parcial troca o resultado: o usuário pediu `--overwrite`, e o JSON registra os erros. A mesclagem por página fica para a retomada incremental da Fase 3.
- **D25 — Hard links:** arquivos existentes nunca são abertos para escrita; são renomeados para o backup. Um hard link para um arquivo externo, inclusive o original, não altera o conteúdo externo (teste de regressão).
- **D26 — Trava por arquivo do sistema** (`.mcp-translate-img.lock`, mantido na pasta). Apagá-lo depois de liberar abriria uma corrida entre processos, por isso ele fica.
- **D28 — Propriedade comprovada (checkpoint 003-A):** toda pasta de trabalho recebe um marcador (`.mcp-translate-img-workdir.json`) com esquema, tipo, nome da própria pasta e token aleatório. O diário (esquema `mcp-translate-img/journal` v2) repete o token e registra o SHA-256 dos arquivos antigos e dos novos. O prefixo do nome não prova propriedade.
- **D29 — Recuperação conservadora (checkpoint 003-A):** um backup só é removido depois de verificar, por SHA-256, o estado final da saída e que o backup não contém nada além do descrito no diário. A única exceção é o backup sem nenhum arquivo além dos próprios metadados, que é removido. Conflito ou dúvida → preserva, relata e bloqueia.
- **D27 — Proteção do Git:** `scripts/git_sync_guard.py` e as regras 15 e 16 do `CLAUDE.md`, após o incidente dos atalhos de `reference/`.
