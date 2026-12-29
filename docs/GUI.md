# Interface em janela (.exe) — Fase 6, primeira entrega

Programa de janela para usar o MCP Translate IMG sem a linha de comando: criar e
processar projetos, revisar balão por balão, renderizar e exportar.

- **Tecnologia:** pywebview (BSD-3), que usa o WebView2 do Windows, e um painel
  em HTML, CSS e JavaScript locais. Não há servidor HTTP nem recurso da internet,
  e uma política de segurança de conteúdo bloqueia conexões.
- **Decisão do proprietário (2026-12-25):**
  - começar a interface antes da Fase 5 (servidor MCP/API);
  - aproveitar o editor e o lado a lado já aprovados;
  - gerar o `.exe` com o PyInstaller.

## Como abrir

| Jeito | Comando |
|---|---|
| Ambiente de desenvolvimento | `python -m pip install -e ".[ocr,translate,render,gui]"` e depois `translate-img gui` |
| Atalho instalado | `translate-img-gui` (sem console) |
| Executável | `dist\MCP-Translate-IMG\MCP-Translate-IMG.exe`, gerado por `python scripts/build_exe.py` (extra `[exe]`) |

O `.exe` usa o modo pasta: a pasta `MCP-Translate-IMG` inteira é o programa,
com cerca de 360 MB.

- **Modelos:** ficam fora do pacote, na pasta de modelos do usuário
  (`%LOCALAPPDATA%\AndvarionForge\mcp-translate-img\models`), e são preparados
  no painel **Modelos**.
- **Arquivos de licença:** o pacote leva `LICENSE` e `THIRD_PARTY_LICENSES.md`.

## Telas

| Tela | O que faz |
|---|---|
| **Início** | Mostra o que já está pronto (OCR, tradução, imagens) e os próximos passos. Lista os projetos recentes; "✕" tira um projeto da lista sem apagar nenhum arquivo. |
| **Novo projeto** | Pede a obra (pasta, ZIP ou imagem), a pasta de saída, os idiomas, o estilo, a ordem de leitura, o OCR e o motor (rápido, equilibrado ou qualidade). Pode renderizar ao final. Os estilos v9 só são sugeridos para pt-BR (regra 12). |
| **Projeto** | Mostra as métricas de cobertura e o modo de trabalho. Botões para retomar, renderizar, gerar ou abrir o lado a lado, exportar (CBZ, ZIP ou pasta) e abrir a pasta. Num projeto com modelo local, guarda os caminhos dos modelos e oferece o fallback explícito para o motor rápido. |
| **Editor** | Lista de páginas por capítulo, com filtro de pendentes. Imagem original, traduzida ou as duas lado a lado, com zoom. Caixas clicáveis sobre os balões. Painel do balão: corrigir OCR, editar e salvar tradução, aprovar ou retirar aprovação, pedir nova tradução (motor do projeto, rápido ou modelo local), "✨ Duas versões" (lê todas as falas da página e sugere uma versão informal e uma formal do balão; clicar numa delas a põe na caixa de tradução, nada é gravado sozinho; quem sugere é o modelo local do projeto ou, se a pessoa escolher e tiver salvo a chave em Modelos → Gemini, o Gemini online, que recebe o texto dos balões da página, nunca as imagens, depois de confirmação a cada envio), histórico com "restaurar" (a versão atual continua no histórico), aprovação visual separada da linguística e filtro "visual pendente". "👁 Prévia" (Ctrl+P), e também automaticamente 0,6 s depois de parar de digitar a tradução ou de mexer na aparência, renderiza a página em memória com o texto da caixa e as edições salvas e ainda não aplicadas, sem gravar nada; a imagem aparece com a marca "PRÉVIA — não gravada" (cerca de 0,8 s numa página de 1000×1400 e 1,4 s num webtoon longo, nesta máquina). O painel "Aparência" ajusta fonte (só as embutidas, de licença verificada), tamanho, cor, contorno, rotação, deslocamento, entrelinha, espaço entre letras e quebras de linha (as palavras não mudam); campo vazio é automático. Arrastar a caixa selecionada na imagem original desloca o texto e mostra a prévia. "Salvar aparência" grava no projeto com a versão esperada; "Voltar ao automático" limpa os ajustes. Também se desenham polígonos sobre a imagem original (E9): área do texto, contorno do balão, "apagar também" (texto que a limpeza não pegou) e "preservar" (arte que não pode ser apagada); clique os pontos, duplo clique ou Enter fecha, Esc cancela. A verificação de pixels fora das máscaras continua valendo na prévia e na renderização. "Buscar e substituir" procura na tradução de todas as páginas, mostra as ocorrências marcadas e troca só as confirmadas; cada troca é uma edição com histórico e retira a aprovação da unidade. "🚫 Não traduzir este balão" deixa o balão com o original (preservação decidida pelo usuário, conta como concluída e nunca como traduzida) e "↺ Voltar a traduzir" desfaz; vale ao aplicar a página e nada é apagado. "🗑 Excluir balão" marca uma detecção errada (classe `ocr_false_positive` com preservação decidida pelo usuário): a caixa some da imagem e da lista, a página fica com o original e o filtro "Excluídos" mostra e restaura. O botão direito sobre um balão (na imagem ou na lista) abre um menu com os atalhos do painel: prévia, editar, aprovar, aprovar visual, não traduzir, nova tradução, aparência e histórico. "＋ Criar balão" (barra de cima ou botão direito na imagem original): arraste um retângulo sobre a área; "📖 Ler e traduzir a área" lê o recorte com o OCR local e traduz ao aplicar, "✎ Escrever o texto" põe no balão o texto digitado (tradução da pessoa, fica para revisão). A página é aplicada em seguida. Um balão criado à mão é apagado por "Excluir balão". "⚡ Forçar tradução" (painel, botão direito ou em lote): quando o programa não consegue apagar o texto com segurança e deixaria o original, cobre a área do texto e escreve a tradução. "Cobrir com" escolhe como: cor do fundo ao redor (padrão), desfocar o texto original, ou sem fundo (a tradução vai por cima, com contorno); escolhida pela pessoa, a cobertura vale mesmo onde haveria limpeza segura. "Criar balão" tem a mesma escolha; "↺ Não forçar" desfaz. Só por ordem da pessoa; pixels fora da área continuam protegidos. Caixa do texto: com o balão selecionado (na imagem original ou na traduzida, onde a caixa acompanha o texto), arrastar a caixa move o texto e o quadradinho do canto inferior direito muda o tamanho da área onde a tradução é escrita; a mudança é salva como aparência (campo `area`) e a prévia aparece em seguida. Ortografia: as caixas de tradução usam o corretor do Windows (pt-BR, sublinhado e sugestões no botão direito) e, embaixo, uma lista local de acentos esquecidos ("ja" → "já", "situacao" → "situação"); a troca só acontece se a pessoa clicar. "🏁 Concluir página" marca a página como terminada na lista (bolinha verde e "✔ concluída"); é só acompanhamento, não aprova balões nem muda a imagem, e clicar de novo desmarca. Filtros da lista (com a contagem): Todos, Revisar, OCR suspeito, Aprovados, Visual pendente, Ficou o original, Criados à mão e Excluídos; "marcar todos" marca os mostrados. Vários balões de uma vez: marque a caixinha de cada um na lista (ou Ctrl+clique, Shift+clique para um intervalo, na lista ou na imagem); a barra "N marcados" oferece Aprovar, Excluir, Não traduzir e Restaurar, também pelo botão direito. "✂ Cortar faixa": arraste na imagem original a faixa (largura inteira) que sai da imagem traduzida, como uma página de créditos; as faixas aparecem em vermelho e "↺ Desfazer cortes" volta ao tamanho original. O original nunca muda, e a verificação de pixels roda na página inteira, antes do corte. "Aprovar página" e "Aplicar e renderizar" refazem só a página atual. Texto digitado na caixa de tradução nunca se perde: ao trocar de balão ou de página, ele é salvo sozinho (com aviso), e "✔ Aprovar", "Aprovar página", "Concluir página", "Aprovar visual" e as ações em lote gravam primeiro o texto da caixa (antes, "Aprovar" aprovava o texto antigo). "Correção órfã" (marca vermelha e filtro): o OCR leu a região de outro jeito depois da sua correção, então ela não está valendo; "Religar correção" diz que ela continua certa para a região. "Lado a lado" aceita a obra em pasta ou em ZIP/CBZ. "🖌 Redesenhar" abre o pincel: pinte por cima do que deve sumir (onomatopeia sobre personagem, marca d'água, balão sobre o cenário) e aplique; o fundo é reconstruído só ali, com a IA local MI-GAN se ligada no projeto (caixa "IA local", desligada por padrão) ou com a reconstrução comum. Ctrl+Z desfaz o último traço, e Esc cancela. "🧽 Clean" gera a versão limpa do capítulo, sem texto, na pasta `clean` do projeto. O nível "Balões" apaga fala, narração, pensamento e avisos; "Balões + onomatopeias" apaga também as onomatopeias que o OCR leu. Fundo inseguro mantém o texto, com a lista em `clean/limpeza.md`. Os traços do Redesenhar também valem, e a linha de comando é `translate-img project clean P --level baloes|onomatopeias`. "📦 Exportar capítulo" (CBZ, ZIP ou pasta) renderiza o que mudou e exporta, depois de confirmar o destino. |
| **Modelos** | Perfis de OCR e pacotes de tradução, com tamanho, licença e qualidade. Cada download pede confirmação e é conferido por SHA-256. |
| **Ajuda** | Passo a passo, atalhos e garantias. |

**Atalhos do editor:**
- `PgUp` / `PgDn`: página anterior ou seguinte;
- `Alt+↑` / `Alt+↓`: balão anterior ou seguinte;
- `Ctrl+S`: salvar a tradução;
- `Ctrl+Enter`: aprovar.

## Como funciona por dentro

```
gui/static (painel)  ──ponte pywebview──>  gui/app.GuiApi (diálogos)
                                                 │
                                       gui/backend.GuiBackend
                     ┌───────────────────────────┼─────────────────────────────┐
           editor (contrato)        gui/jobs.JobRunner → cli.main(argv)    coverage / workflow
  (revisão esperada, histórico)   (mesmas validações e consentimentos)    (métricas, modo)
```

- **Tarefas longas** (processar, retomar, renderizar, exportar, lado a lado,
  preparar modelos):
  - rodam a **própria linha de comando** numa thread, com os mesmos argumentos que
    uma pessoa digitaria;
  - valem as mesmas proteções: pixels fora das máscaras, origem suspeita, licenças,
    nada de download automático e fallback só explícito;
  - roda uma tarefa por vez;
  - a saída vira a barra de progresso e o log.
- **Cancelar:**
  - a próxima linha de progresso levanta `JobCancelled`, que segue o caminho do
    Ctrl+C;
  - o manifesto fica gravado, o `llama-server` é encerrado e a retomada continua
    de onde parou;
  - entre duas linhas de progresso o cancelamento espera um ponto seguro; não há
    corte no meio de uma página.
- **Edição:**
  - só pelo contrato de `mcp_translate_img.editor`, com revisão esperada;
  - um conflito (`EditConflictError`) aparece como aviso e nada é gravado;
  - a interface nunca grava os JSON internos.
- **Imagens:** o painel recebe as imagens como `data:` URL.
  - A original vem da pasta ou do ZIP informado, e a renderizada vem da pasta do
    projeto.
  - Caminhos que escapariam dessas pastas, como `..`, são recusados.
  - O limite é de 64 MB por imagem.
- **Estado da interface:**
  - fica num `gui.json`, em `%APPDATA%\AndvarionForge\mcp-translate-img` ou
    `~/.config/mcp-translate-img`, ou no caminho de `MCP_TRANSLATE_IMG_GUI_STATE`;
  - guarda os projetos recentes, o local dos originais e os caminhos dos modelos
    locais de cada projeto;
  - esses caminhos não vão para o `project.json`.

## Autoteste do executável

```
MCP-Translate-IMG.exe --self-test=C:\temp\autoteste.json [--self-test-pipeline]
```

O autoteste abre a janela e confere três coisas: o painel carregado, a ponte e
uma tarefa da linha de comando embutida. Com `--self-test-pipeline`, ele também:
- cria uma imagem sintética com texto inventado;
- processa com OCR e tradução;
- renderiza e grava o resultado.

A janela fecha sozinha no fim. Resultado medido na geração deste checkpoint: OCR
e tradução corretos (en → pt-BR) e a imagem renderizada sem falhas.

## Limitações desta entrega

- **Áreas ainda não cobertas:** edição de máscara, fonte, posição e cor do balão
  (só pela CLI `visual set`), prévia em memória, busca e substituição, união e
  separação de unidades.
- **Lado a lado:** o editor do lado a lado no navegador continua separado e salva
  no navegador (L69).
- **Páginas virtuais** (união de imagens): não aparecem no editor da janela;
  edite pelas imagens reais.
- **Imagem original:** só aparece quando o local dos originais é conhecido. Isso
  vale para projetos criados pela janela ou informados em "Originais em outro
  lugar…".
- **Sistema:** o `.exe` foi gerado e testado só no Windows 11. Precisa do
  WebView2, que já vem no Windows 11.
- **Assinatura:** o `.exe` não tem assinatura digital, e o Windows pode avisar na
  primeira execução.

Ver L80–L84 em [LIMITATIONS.md](LIMITATIONS.md).
