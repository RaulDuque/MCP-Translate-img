# Relatório de desenvolvimento — 2026-12-29 / Fase 6 (Redesenhar e exportar)

## Resumo executivo

Pedido do proprietário: um "Redraw" (reconstruir a arte quando onomatopeia
cobre personagem, apagar marca d'água, refazer balão sobre o cenário), um
"Clean" com níveis e um botão para exportar o capítulo pelo editor. Este
checkpoint entrega o Redesenhar (pincel) e a exportação. O Clean por níveis
fica para o próximo checkpoint.

## Alterações implementadas

- `visual-review.json → pages[...].redraw`: traços de pincel validados
  (`render/review.py`: `parse_redraw`, `page_redraw`, `set_redraw`;
  `PageOverrides.redraw`).
- `render/redraw.py`: máscara das pinceladas e preenchimento por região
  conectada (MI-GAN se configurado; senão Telea; uma falha da IA cai para o
  Telea, com alerta).
- `render/page.py`: o redesenho é aplicado antes do texto novo. A área entra na
  máscara autorizada, e `check_page` continua valendo.
- `editor.page_redraw` / `editor.set_page_redraw` (recusa traço fora da
  imagem). `GuiBackend.redraw`, `set_redraw`, `inpainting` e `set_inpainting`.
  O MI-GAN fica desligado por padrão, é ligado por projeto e é recusado sem o
  modelo instalado. A renderização e a prévia passam `--inpainting migan` só
  quando ligado.
- Janela: "🖌 Redesenhar" (pincel com tamanho, desfazer traço com Ctrl+Z,
  limpar, aplicar, cancelar com Esc, caixa "IA local (MI-GAN)") e
  "📦 Exportar capítulo" (CBZ, ZIP ou pasta; renderiza o que mudou e exporta,
  depois de confirmar).

## Testes e verificações

- `pytest`: 991 passed, 8 skipped. Ruff, ruff format e mypy limpos.
  `node --check app.js` ok.
- Novos: `tests/test_redraw.py` (validação, máscara, nada muda fora da área
  pintada, imagem trocada) e dois testes em `tests/test_gui.py` (traços
  gravados, recusados e desfeitos; IA desligada por padrão e exigindo o
  modelo).
- Prova manual numa página real (imagem privada, fora do repositório): uma
  onomatopeia grande sobre cenário detalhado. A verificação de pixels passou
  nos dois métodos.

## Evidências e qualidade

O resultado é rascunho. Na área grande do teste, o Telea deixou manchas
borradas e o MI-GAN deixou marcas fantasmas, embora melhores. Áreas pequenas
sobre fundo simples saem bem. Nenhuma imagem da obra foi publicada.

## GitHub

Branch `fase-6-redesenhar-exportar`, com PR aberta para a `main` (sem merge).

## Riscos e bloqueios

- O MI-GAN trabalha no recorte em resolução nativa; buracos grandes ficam com
  artefatos. Um modelo melhor (LaMa) depende de licença verificada e de
  autorização do proprietário.
- Ligar a IA no projeto também a habilita na limpeza automática dos balões
  (comportamento já existente de `--inpainting`).

## Próximo checkpoint

Clean por níveis: limpar todos os balões sem desenhar texto (nível 1) e também
as onomatopeias (nível 2), gerando a versão limpa do capítulo.
