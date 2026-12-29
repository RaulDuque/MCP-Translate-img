# Todas as funções do MCP Translate IMG (v0.4.0)

Este documento reúne, num lugar só, tudo o que o programa faz hoje e por onde
cada função é chamada: **janela** (`translate-img gui` ou o `.exe`),
**linha de comando** (`translate-img ...`) e **biblioteca Python**
(`mcp_translate_img.*`).

Para levar o programa a sites e a outros aplicativos (servidor MCP e API REST),
veja [WEB_INTEGRATION.md](WEB_INTEGRATION.md). **Hoje não existe servidor MCP
nem API REST**: eles são da Fase 5. Tudo abaixo roda localmente, de graça e sem
enviar imagens ou textos para fora.

## 1. Fluxo em uma linha

Entrada (imagem, pasta, ZIP ou CBZ) → ingestão segura → OCR local → idioma e
agrupamento por balão → tradução local (rápida, contextual ou híbrida) →
revisão (na janela ou na CLI) → renderização (limpeza do texto original e
composição da tradução, com verificação de pixels) → exportação.

## 2. Janela (editor)

Abra com `translate-img gui` ou com `MCP-Translate-IMG.exe`.
Detalhes em [GUI.md](GUI.md).

### Início, projeto e tarefas
| Função | O que faz |
|---|---|
| Novo projeto | Escolhe a entrada (imagem, pasta, ZIP ou CBZ), os idiomas, o motor e o modo de trabalho, e processa |
| Projetos recentes | Reabre ou esquece um projeto |
| Tarefas | Progresso, cancelar e retomar (`project resume`) |
| Motor | Rápido (Argos), contextual (modelo local llama.cpp) ou híbrido |
| Modo de trabalho | Troca o modo da obra |
| Renderizar, exportar, lado a lado | Gera as imagens traduzidas, exporta imagens, ZIP ou CBZ, e gera a página "lado a lado" |
| Modelos | Prepara os modelos de OCR e de tradução, sempre com confirmação e nada baixado em silêncio |

### Páginas
| Função | O que faz |
|---|---|
| Lista de páginas | Por capítulo, com contagem de pendências e o filtro "só pendentes" |
| 🏁 Concluir página | Marca a página como terminada (bolinha verde e "✔ concluída"); clicar de novo desmarca |
| ✔ Aprovar página | Aprova a tradução de todos os balões da página |
| ⟳ Aplicar e renderizar | Aplica as edições e redesenha só a página atual. Antes, salva a tradução digitada e ainda não salva |
| ✂ Cortar faixa / ↺ Desfazer cortes | Tira faixas inteiras (por exemplo, a página de créditos) só da imagem traduzida |
| Original / Traduzida / Lado a lado, zoom | Modos de visualização |
| 🔍 Buscar e substituir | Na tradução de todas as páginas, com prévia e confirmação de cada troca |

### Balões (lista e caixas sobre as imagens)
| Função | O que faz |
|---|---|
| Caixas clicáveis | Ficam na imagem original e na traduzida; a da traduzida acompanha o deslocamento do texto e os cortes |
| Mover e redimensionar | Arrastar a caixa selecionada move o texto; o quadradinho do canto muda o tamanho da área do texto. A mudança é salva e a prévia aparece |
| Filtros | Todos, Revisar, OCR suspeito, Aprovados, Visual pendente, Ficou o original, Criados à mão e Excluídos, cada um com a contagem |
| Seleção múltipla | Caixinha na lista, Ctrl+clique (alterna), Shift+clique (intervalo) e "marcar todos" (os mostrados pelo filtro) |
| Ações em lote | ✔ Aprovar, ⚡ Forçar, 🗑 Excluir, 🚫 Não traduzir, ↺ Restaurar |
| Botão direito | Menu com os atalhos do painel (e as ações em lote quando há vários balões marcados) |
| ＋ Criar balão | Marca uma área; "Ler e traduzir a área" (OCR local) ou "Escrever o texto". Sem limpeza segura, o fundo é coberto, como em "Forçar" |

### Painel do balão
| Função | O que faz |
|---|---|
| Corrigir OCR | Corrige o texto de origem; a página é traduzida de novo ao aplicar |
| Tradução + Salvar tradução | Edição manual, com espaços das pontas removidos |
| Ortografia | Corretor do Windows (pt-BR) e sugestões de acentos esquecidos ("ja" → "já"), trocadas só com clique |
| 👁 Prévia | Renderiza a página em memória, sem gravar; também roda sozinha 0,6 s depois de parar de digitar |
| ✔ Aprovar / Retirar aprovação | Aprovação linguística. Num balão com "OCR suspeito", aprovar confirma a leitura do OCR |
| Pedir nova tradução | Escolhe o motor: o do projeto, o rápido ou o modelo local |
| ✨ Duas versões | Lê todas as falas da página e sugere uma versão **informal** (português falado, de quadrinho) e uma **formal** (dramática) do balão; clicar numa delas a põe na caixa de tradução, para ajustar e salvar. Nada é gravado sozinho. Quem sugere: o modelo local (nada sai do computador) ou o Gemini (online, opcional: envia o texto dos balões da página ao Google, com a chave da pessoa, e pede confirmação a cada vez) |
| Histórico | Versões anteriores, com "restaurar" (a atual continua no histórico) |
| ✔ Aprovar visual | Aprovação do desenho, separada da linguística. Deixa de valer se o texto mudar, e o balão volta a ser desenhado no automático |
| ⚡ Forçar tradução / ↺ Não forçar | Quando o programa deixaria o original por não conseguir apagar com segurança: cobre a área do texto e escreve. "Cobrir com": cor do fundo, desfocar o texto original ou sem fundo (tradução por cima, com contorno) |
| 🚫 Não traduzir / ↺ Voltar a traduzir | O balão fica com o original (conta como concluído, nunca como traduzido) |
| 🗑 Excluir balão / ↺ Restaurar | Detecção errada: some da lista e da imagem, e fica o original. Um balão criado à mão é apagado |
| Aparência | Fonte (só as embutidas, de licença verificada), tamanho, cor, contorno, sombra, rotação, curvatura, perspectiva, deslocamento, entrelinha, espaço entre letras e quebras de linha |
| Polígonos | Área do texto, contorno do balão, "apagar também" e "preservar" |

## 3. Linha de comando

Todos os comandos e as opções exatas: `translate-img agent commands --json`.
Resultados legíveis por máquina com `--json`.

Códigos de saída:

| Código | Significado |
|---|---|
| 0 | ok |
| 1 | erro inesperado |
| 2 | entrada inválida |
| 3 | não implementado |
| 4 | parcial |
| 5 | OCR indisponível |

| Comando | Subcomandos |
|---|---|
| `translate-img analyze` | OCR, idioma e agrupamento de imagem, pasta ou ZIP → `analysis.json` |
| `translate-img translate` | `analysis.json` → `translation.json` |
| `translate-img render` | Imagens traduzidas a partir de `translation.json` |
| `translate-img project` | `run`, `resume`, `status`, `render`, `render-status`, `export` (`--zip` ou `--format images\|zip\|cbz`), `mode`, `validate`, `metrics`, `side-by-side`, `verify-ocr` |
| `translate-img review` | `list`, `set`, `approve`, `flag`, `retranslate`, `clear`, `history`, `restore`, `merge`, `split`, `order` |
| `translate-img visual` | `list`, `set`, `clear` (aparência persistente em `visual-review.json`) |
| `translate-img memory` | `stats`, `export`, `import` (memória de tradução local em SQLite) |
| `translate-img models` | `prepare`, `status` (OCR) |
| `translate-img mt-models` | `list`, `prepare`, `status` (pacotes de tradução Argos/CTranslate2, com SHA-256) |
| `translate-img inpaint-models` | `list`, `prepare`, `status` (inpainting por IA, opcional e desligado por padrão) |
| `translate-img agent` | `guide`, `commands`, `check` (para agentes de IA) |
| `translate-img gui` | Abre a janela |

## 4. Biblioteca Python

| Módulo | Funções |
|---|---|
| `mcp_translate_img.api` | `plan_job`, `translate_image`, `translate_batch`, `translate_project`, `resume_project` |
| `mcp_translate_img.translation.project` | `run_project` (retomável), `project_status` |
| `mcp_translate_img.render.project` | `render_project`, `render_status`, `plan_export`, `export_rendered_project` |
| `mcp_translate_img.coverage` | Métricas de cobertura (com e sem efeitos sonoros) |
| `mcp_translate_img.editor` | `list_pages`, `list_units`, `get_unit`, `history`, `search`, `replace_text`, `edit_source`, `edit_translation`, `clear_translation`, `approve`, `unapprove`, `approve_page`, `approve_chapter`, `request_retranslation`, `restore`, `alternatives`, `select_ocr_alternative`, `select_translation_alternative`, `set_classification`, `page_structure`, `set_page_structure`, `set_visual`, `approve_visual`, `unapprove_visual`, `add_unit`, `remove_added_unit`, `set_page_done`, `page_cuts`, `set_page_cuts`, `preview_page`, `refresh` |

As edições levam a revisão esperada (`expected_revision` ou
`expected_version`): um conflito devolve erro e nada é sobrescrito.

## 5. Garantias que valem em todas as entradas

- Os originais nunca são alterados; a saída vai para uma pasta separada.
- Pixels fora das áreas autorizadas não mudam (`check_page`); uma página reprovada volta ao original.
- A tradução nunca é encurtada para caber: o excesso é sinalizado como `overflow`.
- Nada de serviço pago ou externo; nenhum modelo é baixado sem consentimento.
- Tradução revisada ou aprovada nunca é sobrescrita pela automática.
