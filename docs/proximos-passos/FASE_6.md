# Fase 6 — Programa em janela e editor profissional

**Estado:**
- **Primeira entrega feita** (PR #11, `docs/GUI.md`): janela, `.exe`, novo
  projeto, tarefas com progresso, editor de texto com caixas sobre os balões,
  aprovação, aplicar e renderizar a página, exportação e modelos.
- **Segunda entrega** (2026-12-26): F6-01 (E8 aparência e E9 máscaras e
  áreas desenhadas), F6-02 (prévia em memória), F6-03
  (aprovação visual e filtro), F6-04 (buscar e substituir) e F6-05 (restaurar
  versão).
- **Requisitos já atendidos:** E1 a E17 ([EDITOR_REQUIREMENTS.md](../EDITOR_REQUIREMENTS.md)).
  Em E10, desfazer e refazer são feitos pelo "restaurar" do histórico; não há
  Ctrl+Z.
- **Correção:** as caixas sobre os balões apareciam todas no canto da imagem,
  porque a política de segurança da página (CSP) bloqueia `style` vindo de
  `innerHTML`. Agora a posição é aplicada pelo CSSOM.

## Tarefas

| ID | Tarefa | O que precisa | Pronto quando |
|---|---|---|---|
| F6-01 | ✅ **Ajustes visuais na janela (E8/E9):** fonte, tamanho, cor, contorno, posição, rotação e área do balão, arrastando sobre a imagem. Grava no projeto pela API `visual set`, não no navegador (resolve L69 na janela). | Editor do lado a lado como base (JS próprio) | Ajuste gravado com revisão esperada, desfazer e teste |
| F6-02 | ✅ **Prévia em memória (E4):** ver a página com a mudança antes de aplicar, usando `preview_page`. | API existente | Prévia em menos de 2 s numa página comum; páginas virtuais tratadas (L63) |
| F6-03 | ✅ **Aprovação visual (E6)** separada da linguística. | API existente | Estados visíveis na lista e filtro "visual pendente" |
| F6-04 | ✅ **Buscar e substituir (E13)** no projeto inteiro, com prévia da lista de ocorrências. | API do editor | Cada troca é uma edição com histórico |
| F6-05 | ✅ **Restaurar versão** pelo histórico (E10 completo) | `editor.restore` | Botão "restaurar" com revisão esperada |
| F6-06 | **Juntar e separar unidades** | API nova no núcleo (Fase 4) | Testes de integridade da revisão |
| F6-07 | **Páginas virtuais** (união de imagens) no editor | `virtual_render` | Par mostrado como uma página |
| F6-08 | **Fila "confirmar leitura"** (F4-07) | `verify-ocr` | Aceitar ou corrigir com um clique |
| F6-09 | **Instalador gratuito:** Inno Setup (licença própria, gratuita, inclusive para uso comercial) ou zip portátil | Inno Setup | Instala, cria atalho e desinstala sem resto |
| F6-10 | **Assinatura do `.exe`** | **D-06**: gratuita pelo programa para código aberto do SignPath Foundation (exige repositório público e aprovação) ou sem assinatura | Decisão tomada e documentada |
| F6-11 | **Teste em máquina limpa,** sem Python, no Windows 10 e no 11 | Máquina virtual gratuita | Autoteste `--self-test-pipeline` passa |
| F6-12 | **Acessibilidade e idioma da interface:** teclado, contraste, textos em português e inglês | — | Checklist registrado |

## Critérios de conclusão

- O editor atende E1 a E17.
- O `.exe` foi testado em máquina limpa.
- Há um instalador ou zip portátil documentado.
- A documentação de usuário está completa.
- O relatório da fase está pronto.
