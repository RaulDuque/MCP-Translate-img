# Texto lado a lado e editor de balões

Gera uma página HTML local por capítulo:
- à esquerda, a **imagem original sem nenhuma alteração**;
- à direita, o **texto original** e a **tradução (pt-BR)** de cada balão,
  na mesma altura em que ele aparece na imagem.

```powershell
translate-img project run "D:\obras\minha-obra" --from en --to pt-BR --output "D:\saidas\minha-obra"
translate-img project side-by-side "D:\saidas\minha-obra"
```

Depois abra `D:\saidas\minha-obra\exports\lado-a-lado\index.html` no navegador.

Opções:
- `--input PASTA` informa onde está a obra original, se ela mudou de lugar;
- `--to DESTINO` grava em outra pasta;
- `--json` imprime o resumo em JSON.

## Garantias

- As imagens são **copiadas byte a byte** para `lado-a-lado/imagens/`, com
  SHA-256 conferido. Uma imagem que mudou depois da tradução aparece como
  `missing` e fica fora da página.
- Um destino dentro da pasta da obra original é recusado.
- O HTML não usa internet: CSS e script vêm embutidos, sem requisições.
- O texto é escapado: o que o OCR leu nunca vira código na página.
- Tradução automática aparece com o selo **pendente de revisão** (ponto laranja).
- O comando não usa LLM: mostra a tradução que o projeto já tem.

## Leitura

| Controle | Função |
|---|---|
| anterior / próximo / lista | Trocar de capítulo |
| original + tradução / só tradução / só original | O que aparece nos cartões |
| tudo / **só falas** / **só não traduzidos** | "Só falas" mostra balões de fala, pensamento e narração. "Só não traduzidos" mostra o que ficou sem tradução ou igual ao original, marcado em vermelho |
| caixas | Mostra ou esconde as caixas numeradas sobre a imagem |
| A− / A+ / ☾ | Tamanho da letra e tema claro ou escuro |
| buscar texto | Destaca os cartões encontrados; Enter vai para o próximo |
| copiar capítulo / baixar .txt | Todas as traduções do capítulo |

O filtro "só falas" usa a classe do texto (`classification.class`, veja
[COVERAGE_METRICS.md](COVERAGE_METRICS.md)).

## Editor de balões (botão "✎ editar balões")

Cada tradução vira um quadro sobre a imagem.
- **Clique** seleciona o quadro: aparece uma barra em cima dele.
- **Arrastar** move; **o canto inferior direito** redimensiona.
- **Clique duplo** edita o texto.

| Ferramenta | Função |
|---|---|
| + novo balão / 🗑 apagar (Delete) / restaurar | Criar, apagar e voltar ao original. Sem nada selecionado, "restaurar" pede confirmação |
| fonte, a− / a+ | Fonte e tamanho do texto |
| texto ■ / balão ■ / 💧 | Cor da letra e do balão; o conta-gotas pega a cor da tela (Chrome ou Edge) |
| **cor automática** | Balão com a cor do fundo da imagem e letra preta ou branca |
| sem fundo | Balão transparente |
| ⟲ ⟳ / barra | Girar o balão |
| ⤓ exportar imagem / ⤓ exportar capítulo (.zip) | Baixa a imagem com os balões aplicados. JPG continua JPG, PNG continua PNG |

Sem quadro selecionado, as mudanças de estilo valem para todos os quadros da tela.

### Cor automática

Ao gerar a página, o Python lê a imagem original e calcula a **mediana** das
cores dentro de cada caixa. A mediana ignora os traços das letras, que ocupam
a menor parte da caixa. O resultado define as cores:
- **balão:** a cor da mediana;
- **letra:** preta se a luminância for ≥ 140, branca se for menor.

Assim, um fundo preto vira balão preto com letra branca, e um fundo branco vira
balão branco com letra preta.

### Exportação

O PNG ou JPG é desenhado no próprio navegador a partir da imagem original,
com os quadros visíveis: o filtro ativo vale, e os quadros apagados não saem.
O arquivo vai para a pasta de downloads. **Nada é enviado para fora do
computador, e o original não é alterado.**

Com a página aberta direto do disco (`file://`), o navegador não deixa o
script ler a imagem. Nesse caso a página pede que você selecione as imagens na
pasta `imagens/<capítulo>`, todas de uma vez com Ctrl+A, e confere a largura de
cada uma. Servida por um servidor local (`http://127.0.0.1`), a exportação é
direta.

## Limitações

- As edições ficam no **localStorage do navegador**, por página. Elas não
  voltam para o projeto (`review.json` / `visual-review.json`) e se perdem
  se você limpar os dados do navegador.
- O texto exportado é desenhado pelo navegador, sem as métricas tipográficas
  de `project render`. A quebra de linha pode diferir um pouco da tela.
- A cor automática é a mediana da caixa do OCR. Em degradês, retículas ou
  caixas que pegam arte, o resultado pode não agradar; ajuste à mão.
- O conta-gotas depende da API EyeDropper (Chrome e Edge; o Firefox não tem).
- Isto é um editor simples dentro da exportação, não a interface gráfica
  definitiva (Fase 6).
