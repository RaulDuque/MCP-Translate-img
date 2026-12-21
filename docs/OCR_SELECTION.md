# Seleção do reconhecedor OCR (coreano) — Fase 3

## Problema

O reconhecedor padrão (`multi`, PP-OCRv6 small) não tem Hangul no dicionário. Em texto coreano ele devolve outros caracteres com confiança baixa ou **nada**: o RapidOCR descarta linhas cujo reconhecimento sai vazio. Por isso, procurar Hangul no resultado do `multi` nunca funciona.

O reconhecedor `korean` (PP-OCRv5 mobile) lê Hangul e latim, mas **estraga japonês** (0/5 linhas).

## Estratégia adotada: perfil `auto` (padrão em `analyze` e `project`)

1. **Idioma informado** (`--from`): `ko` usa o perfil `korean` direto; os demais idiomas usam `multi`. Não há segunda leitura.
2. **Sem idioma**: a página é lida com `multi`. Há **sinal de falha** quando:
   - alguma região tem confiança < 0,75; ou
   - a página não tem nenhuma linha reconhecida.

   Com sinal de falha e o perfil `korean` preparado, a página é relida com o reconhecedor coreano.
3. **Comparação por região**:
   - as caixas são associadas por IoU ≥ 0,3;
   - o coreano só vence com folga (confiança maior que a do `multi` + 0,05);
   - regiões que só o coreano encontrou entram se a confiança for ≥ 0,75;
   - páginas multilíngues ficam com a melhor leitura de cada região.
4. **Limite de confiança**: no modo `auto`, os leitores rodam sem limite. O limite configurado (`ocr_min_score`) é aplicado **depois** da comparação, porque as linhas que ele descartaria eram justamente o sinal de falha.
5. **Downloads**: nada é baixado. Sem o perfil `korean` preparado, a página fica com o `multi` e recebe um aviso com o comando de preparo.

A escolha de cada página fica registrada no `analysis.json`: o motor `rapidocr-auto` e o aviso "segunda leitura com reconhecedor coreano: N substituída(s), M acrescentada(s)".

## Medição (páginas sintéticas próprias, 5 linhas cada, Windows 11 CPU)

| perfil | página | linhas corretas (CER ≤ 0,1) | CER total | tempo (s) |
|---|---|---|---|---|
| multi | ko | 0/5 | 0,95 | 2,16 |
| multi | en | 5/5 | 0,00 | 2,01 |
| multi | ja | 5/5 | 0,00 | 1,90 |
| multi | mista ko+en | 2/5 | 0,33 | 2,03 |
| korean | ko | 2/5 | 0,58 | 2,19 |
| korean | en | 5/5 | 0,00 | 2,11 |
| korean | ja | 0/5 | 0,93 | 1,89 |
| korean | mista ko+en | 4/5 | 0,08 | 2,09 |
| **auto** | ko | 2/5 | 0,53 | 4,44 |
| **auto** | en | 5/5 | 0,00 | 1,99 |
| **auto** | ja | 5/5 | 0,00 | 1,91 |
| **auto** | mista ko+en | 4/5 | 0,08 | 4,13 |

O `auto` iguala ou supera o melhor perfil isolado em todas as páginas. O custo extra (uma segunda leitura, ~2 s numa página de 800 × 1100) aparece **só** nas páginas com sinal de falha. Num caso de teste com uma única frase coreana em fonte maior, o `auto` acertou a frase inteira (CER ≤ 0,05), como o perfil `korean`.

## Limitações

- **Página mista com Hangul descartado:** numa página com texto latino ou japonês confiável, linhas em Hangul descartadas por inteiro pelo `multi` não geram sinal. Nesse caso, use `--from ko` ou `--ocr-profile korean`.
- **Limite do modelo:** o próprio reconhecedor coreano errou 3 de 5 linhas curtas na página sintética (ex.: "괜찮아?" e "고마워."). É um limite do modelo, não da seleção, e as unidades erradas vão para revisão pela tradução. Não há avaliação em manhwa real.
- **Página em branco:** custa uma segunda leitura.
- **Seleção por região:** é feita pela leitura da página inteira com os dois reconhecedores; não há recorte por região (mais barato, mas exigiria acesso interno ao RapidOCR).
