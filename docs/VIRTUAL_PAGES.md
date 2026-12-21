# União virtual de imagens consecutivas (004-B §13 a §15): diagnóstico e projeto

**Situação: não implementada neste checkpoint.** Este documento registra o que
foi medido, o projeto técnico e por que a implementação ficou para depois. Não
há código de união virtual no pacote, e nenhuma métrica de cobertura do 004-B
depende dela.

## O problema

Capítulos de webtoon chegam como imagens verticais cortadas em alturas
arbitrárias. Um balão pode ser cortado entre a imagem *N* e a *N+1*. Hoje cada
imagem é processada isoladamente, então:

- o OCR lê meio balão em cada imagem. As linhas cortadas viram lixo (`ocr_suspect`)
  ou fragmentos sem sentido;
- o detector de balões não acha o contorno fechado (`touches_page_edge`,
  `no_bubble_found`) e a limpeza é recusada ou fica arriscada.

## Medição na obra de teste (privada, só agregados)

Na execução de referência do 004-A (1427 unidades em 279 imagens), **92 unidades
(6,4%)** tinham o balão encostado na borda da imagem: 56 na borda superior e 36
na inferior. Estado delas:

| Estado | Unidades |
|---|---|
| preservada: OCR suspeito | 37 |
| desenhada | 13 + 3 em revisão |
| preservada: idêntica à origem | 12 |
| em revisão: sem balão detectado | 11 |
| preservada: fundo inseguro | 10 |
| preservada: fundo texturizado | 6 |

O ganho máximo estimado é de ~40 a 64 unidades, ou **3 a 4,5 pontos** de
cobertura. Mais da metade exige refazer o **OCR** na emenda; só renderizar a
emenda não basta.

## Projeto técnico (para a implementação)

1. **Elegibilidade**: imagens consecutivas do **mesmo capítulo**, mesma largura
   (tolerância 0 px, configurável), ordem natural dos nomes. A união é
   desligável (`--no-virtual-union`) e nunca cruza capítulos.
2. **Janela de emenda, nunca a imagem gigante**: os últimos *K* px de *N* mais os
   primeiros *K* px de *N+1* (*K* ≈ 1,5× a maior altura de balão da página,
   limitado por memória). A janela fica só em memória, sem gravar arquivo
   intermediário.
3. **OCR na janela**: um grupo de texto que **atravessa** a linha da emenda vira uma
   *unidade virtual* (`virtual_unit`). Ela tem coordenadas na janela e um
   mapeamento para cada arquivo (`parts: [{page_id, offset_y, bbox, polygon}]`).
   As unidades parciais de *N* e *N+1* que ela cobre ficam marcadas como
   `merged_into` (rastreável e reversível na revisão).
4. **Tradução**: a unidade virtual é traduzida uma vez, com o contexto do capítulo.
5. **Renderização**: balão, máscaras e texto são calculados na janela. O
   resultado volta para cada arquivo com a **máscara autorizada de cada parte**.
   `check_page` roda em **cada** arquivo separadamente: zero pixel alterado fora
   das máscaras dele. Se um lado reprovar, os dois voltam ao original.
6. **Invalidação**: o `render_key` dos dois arquivos inclui o digest da unidade
   virtual. Editar a unidade invalida as duas imagens. Uma atualização que falhe
   num dos lados reverte os dois (gravação em par, atômica).
7. **Exportação**: continua com os arquivos originais separados, com os mesmos
   nomes e dimensões.

Testes previstos (arte sintética): balão em 2 e em 3 imagens; larguras
diferentes (sem união); fronteira de capítulo (sem união); falsa continuidade
(arte encostada na borda sem texto); máscaras distribuídas; exportação separada;
invalidação dos dois lados; falha de atualização conjunta.

## Por que não neste checkpoint

A união mexe nas quatro camadas (análise, tradução, renderização, integridade da
exportação) e no formato dos documentos (`parts`, `merged_into`). O ganho medido
(3 a 4,5 pontos) é menor que o de outras causas: OCR suspeito no meio da página,
texto mantido de propósito e fundos texturizados. A prioridade foi corrigir as
causas maiores sem afrouxar nenhuma proteção. A decisão de implementar no
próximo checkpoint fica registrada para a direção técnica e o proprietário.
