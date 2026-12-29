# Decisões do proprietário

Estas escolhas não são técnicas: envolvem licença, download, custo, publicação ou
avaliação humana. Enquanto uma decisão não é tomada, a tarefa ligada a ela espera,
e as demais seguem.

| ID | Decisão | Opções | Tarefa | Estado |
|---|---|---|---|---|
| D-01 | Autorizar o download de episódios de *Pepper&Carrot* (CC-BY 4.0) para avaliação local, fora do Git | sim / não / outra obra livre | F4-02 | **sim** (2026-12-26) |
| D-02 | O que fazer com uma leitura de OCR confirmada por dois leitores independentes | (a) continua exigindo revisão humana (padrão atual); (b) entra na fila com prioridade; (c) desenha marcada como pendente | F4-07 | pendente |
| D-03 | Colocar `reference/image-english.png` e `reference/image-portugues.png` na máquina | sim / não | F4-11 | pendente |
| D-04 | Usar o Pyphen (licença tripla) para hifenização | sim / não, só fonte menor e área inteira | F4-06 | pendente |
| D-05 | Publicar versões com tag (v0.4.x, v1.0.0) no GitHub | sim / não | F4-13, F7-10 | pendente |
| D-06 | Assinatura do `.exe` | SignPath Foundation (gratuito, exige repositório público e aprovação) / sem assinatura / certificado pago | F6-10 | pendente |
| D-07 | Onde rodar a versão web | computador próprio / servidor próprio / provedor | F7 | pendente |
| D-08 | Apagar o Gemma 4 26B, que não é usado, de `local-llm` | sim / não | — | pendente |
| D-09 | Pacotes de tradução sem licença declarada (ja, ko, en→es do Argos) | manter desligados / remover do catálogo | F4-09 | pendente |
| D-10 | Fazer a avaliação humana (cerca de 1 hora) | quando houver tempo | F4-12 | **feita** (2026-12-26): aprovada, com observações |
| D-11 | Aceitar a Fase 4 se a obra privada ficar abaixo de 90% | aceitar com o relatório / continuar | F4-13 | **decidida** (2026-12-26): a meta é a tradução; o visual é ajustado pelo usuário |

**Já decidido:**
- **2026-12-26:** D-01 — download de *Pepper&Carrot* autorizado (fora do Git).
- **2026-12-26:** a meta de cobertura da Fase 4 desconsidera efeitos sonoros e
  onomatopeias (`translatable_visual_coverage_without_sfx`). A métrica com SFX
  continua publicada ao lado; as proteções não mudam.
- **2026-12-26:** o foco é a tradução correta. A meta de 90% é a cobertura
  linguística sem SFX. A parte visual é automática e o usuário revisa e ajusta
  no editor (balão pequeno: o usuário aumenta; a tradução nunca é encurtada).
- **2026-12-25:** a Fase 6 vem antes da Fase 5.
- **2026-12-25:** a janela usa pywebview e o `.exe` é gerado pelo PyInstaller.
- **2026-12-25:** tudo deve ser gratuito.
- **2026-12-25:** a Fase 4 deve funcionar para imagens variadas e é a prioridade.
- **2026-12-29:** Redesenhar. Pincel por página, gravado em
  `visual-review.json`. O preenchimento usa o MI-GAN (MIT, já no catálogo com
  SHA-256 fixado) só quando a pessoa liga a IA no projeto; sem ela, o Telea. O
  LaMa continua experimental (licença dos pesos não comprovada) e fora da
  janela. A área pintada entra na máscara autorizada, porque é escolha
  explícita da pessoa, e a verificação de pixels continua igual.
- **2026-12-29:** perda de trabalho na janela. Texto digitado e não salvo era
  descartado ao trocar de balão, e "Aprovar" aprovava o texto antigo, enquanto a
  prévia mostrava o novo. Agora o texto é salvo antes, `review.json` e
  `visual-review.json` ganham cópia em `.backup/` antes de cada gravação, e uma
  correção que o OCR deixou órfã aparece marcada, com "Religar correção".
- **2026-12-29:** trocar o texto de um balão que tinha ajuste visual (posição, área,
  fonte) não devolve mais o balão ao original: o ajuste continua valendo no texto
  novo e o balão fica para conferir o visual. Mudança de imagem ou de geometria
  continua preservando o original.
- **2026-12-29:** a pedido do proprietário, o Gemini (API do Google) entra como
  opção do botão "✨ Duas versões" do editor. Só com a chave da própria pessoa
  (guardada no computador dela, fora do projeto e do Git), com confirmação a cada
  envio; vai só o texto dos balões da página, nunca as imagens. Desligado por
  padrão; não substitui o motor do projeto nem é usado em lote. No plano grátis
  o Google pode usar o que é enviado para melhorar os produtos dele.
- **2026-12-26:** "⚡ Forçar tradução" no editor. Quando a pessoa manda, balão a balão, o texto entra mesmo sem limpeza segura: a área do texto é coberta com a cor do fundo ao redor. Se ficar ruim, a pessoa desfaz ou exclui o balão. O automático continua preservando o original; a verificação de pixels fora da área continua valendo.
