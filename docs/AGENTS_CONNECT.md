# Usar o translate-img com agentes de IA

Este guia é para **pessoas** que querem que um agente (Claude, Codex, Cursor,
Gemini CLI, Copilot e outros) instale e use o programa. Para o **agente**, o
texto próprio vem embutido no pacote:

```powershell
translate-img agent guide            # guia para o agente: instalar, tarefas, regras
translate-img agent commands --json  # todos os comandos desta versão, gerado da CLI
translate-img agent check --json     # o que está pronto nesta máquina (sem rede)
```

## Como funciona a conexão hoje

- O agente usa o programa pelo **terminal**, com a CLI `translate-img`. Todo
  agente que roda comandos consegue fazer isso, sem configuração extra.
- **Ainda não há servidor MCP nem API REST.** Eles são da Fase 5 (contrato em
  [WEB_INTEGRATION.md](WEB_INTEGRATION.md)). Quando existirem, este guia
  mostrará a configuração MCP. Até lá, não registre "translate-img" como
  servidor MCP: não há o que conectar.
- Tudo roda localmente e de graça. Nenhuma imagem ou texto sai do computador.

Lista de todas as funções (janela, CLI e biblioteca): [FUNCOES.md](FUNCOES.md).

## Como o agente descobre o programa

| Arquivo ou comando | Quem lê |
|---|---|
| [`llms.txt`](../llms.txt) (raiz do repositório) | Qualquer agente que abra o repositório: um índice curto do que ler |
| [`.claude/skills/translate-img/SKILL.md`](../.claude/skills/translate-img/SKILL.md) | Claude Code: a skill é carregada sozinha quando o pedido envolve traduzir imagens |
| `translate-img agent guide` | Qualquer agente com o pacote instalado, mesmo fora do repositório |
| `translate-img agent commands --json` | Agentes que precisam das opções exatas (sempre iguais à versão instalada) |

O `AGENTS.md` da raiz é um arquivo pessoal do proprietário e não faz parte
deste sistema.

## Passo a passo por agente

### Claude Code (terminal, VS Code ou app Claude)

1. Abra a pasta do repositório no Claude Code.
2. Peça, por exemplo: *"instale o translate-img e traduza a pasta D:\obras\x para pt-BR"*.
3. O Claude lê `CLAUDE.md` e a skill `translate-img`, e roda
   `translate-img agent check` para saber o que falta. Ele pede autorização
   antes de baixar modelos.

Para usar fora deste repositório, copie `.claude/skills/translate-img/` para
`%USERPROFILE%\.claude\skills\`. A skill fica disponível em qualquer pasta,
desde que o `translate-img` esteja instalado e no PATH.

### Codex, Cursor, Gemini CLI, Copilot e outros

Abra o repositório e peça a tarefa. Se o agente não achar o `llms.txt` sozinho,
diga: *"leia llms.txt e rode `translate-img agent guide`"*.

### Claude Desktop / claude.ai (sem terminal)

Sem acesso a terminal o agente não consegue rodar o programa. Use o Claude
Code, ou espere o servidor MCP da Fase 5.

## Instalação que o agente vai executar

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[ocr,translate,render]"
translate-img models prepare
translate-img mt-models prepare --package en_pb
```

O último comando baixa 66 MB (inglês → pt-BR, licença CC-BY 4.0). O agente deve
pedir sua autorização antes.

## Limites que o agente segue

As regras completas estão em `translate-img agent guide`. Em resumo:
- não altera os originais;
- não usa serviços pagos ou externos;
- não declara revisão humana que não aconteceu;
- não baixa nada sem consentimento;
- não publica imagens nem traduções.
