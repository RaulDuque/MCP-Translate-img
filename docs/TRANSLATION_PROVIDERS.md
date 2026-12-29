# Provedores de tradução (Fases 3 e 4)

Tudo roda **localmente, em CPU, sem rede**. Nenhum texto ou imagem é enviado a serviços externos. Provedores remotos não existem nesta versão. O motor recusa qualquer provedor com `is_remote = True`. Não há fallback remoto automático.

**Exceção única, pedida pelo proprietário (2026-12-29):** o botão "✨ Duas versões" do editor pode usar o Gemini (API do Google). Isso não é um provedor do motor: nunca roda em lote, nem no `project run`/`resume`, e nunca substitui outro motor sozinho. Só funciona com a chave da própria pessoa e pede confirmação a cada envio. Vai só o texto dos balões da página, nunca imagens. A sugestão não é gravada até a pessoa escolher e salvar. Código: `translation/versions.py`.

## Provedores disponíveis

| Nome (`--provider`) | Classe | Uso |
|---|---|---|
| `argos` (ou `argos-ct2`) | `translation.argos.ArgosTranslationProvider` | tradução real offline com pacotes OPUS-MT/Argos executados por CTranslate2 |
| `mock` | `translation.base.MockTranslationProvider` | **simulado**, só para testes: devolve `[mock→pt-BR] texto` e marca tudo para revisão |

O contrato é `translation.base.TranslationProvider` (Protocol), com estes membros:
- `route(source, target)`
- `translate_texts(texts, source, target)`
- `describe()`, que entra no manifesto e na chave de validade
- `describe_route(...)`
- `is_remote`
- `is_mock`

Para um novo motor local (por exemplo, NLLB), basta implementar esse contrato.

## Avaliação do Argos Translate e decisão

| Opção | Resultado medido | Decisão |
|---|---|---|
| `argostranslate` 1.11 (biblioteca completa) | A instalação ocupa ~1,1 GB (torch, stanza, spacy). O stanza 1.x **não carrega** com o torch 2.16 (`weights_only`); contornar exigiria liberar *pickle* inseguro. O modo MINISBD funciona. | **Não usada** |
| Pacotes `.argosmodel` executados com **CTranslate2 4.9.4 (MIT) + sentencepiece 0.2.3 (Apache-2.0)** | ~70 MB de dependências. Há wheels para Windows e Linux, Python 3.11 e 3.13. Mesma saída do Argos para os pares testados. | **Adotada** (extra `[translate]`) |
| Modelos Helsinki-NLP OPUS-MT `ko-en` / `ja-en` (cartão apache-2.0; pesos originais CC-BY 4.0, adotada a CC-BY 4.0) convertidos para CTranslate2 int8 | 8/8 frases curtas corretas em ko e em ja, contra 3–4/8 dos pacotes Argos ko/ja (ex.: "괜찮아?" → "Sobre nós") | **Adotada** para ko→en e ja→en (tipo `opus-ct2`) |

Parâmetros de decodificação: feixe 4, `length_penalty` 0,2, `replace_unknowns`, até 256 tokens. O texto é dividido em frases por pontuação, preservando interjeições curtas ("Huh?"). Frases com mais de 400 caracteres são cortadas.

### Rotas

`packages_for_pair` tenta primeiro o par direto. Sem ele, usa **pivô pelo inglês**: `ko→en→pt-BR`. Entre os pacotes instalados, ganha o de menor `rank`:

| rank | tipo | exemplo |
|---|---|---|
| 10 | `opus-ct2` (Helsinki-NLP, CC-BY-4.0) | `opus_ko_en`, `opus_ja_en` |
| 20 | OPUS-MT empacotado pelo Argos (CC-BY-4.0) | `en_pb`, `pb_en`, `zh_en`, `en_zh` |
| 90 | treinado pelo Argos, **licença não declarada** | `en_es`, `ja_en`, `en_ja`, `ko_en`, `en_ko` |

Os modelos OPUS-MT tc-big de espanhol (Fase 4) também têm prioridade 10. O `itc-itc` é multilíngue: o provedor coloca o token de idioma de saída (`>>por<<` ou `>>spa<<`) antes de cada frase, conforme o pacote.

Uma tradução com pivô recebe um aviso na unidade. Par sem rota: a unidade fica `failed`, com o motivo, e o restante continua. Na CLI `translate`, o código de saída é 6 quando o provedor não está disponível.

## Pacotes: preparo explícito, nunca automático

```powershell
translate-img mt-models list                     # catálogo, licenças, estado
translate-img mt-models prepare --package en_pb  # baixa (com SHA-256 fixado) e instala
translate-img mt-models prepare --pair en:pt-BR --from-dir D:\pacotes --offline
translate-img mt-models status --verify          # confere tamanhos e SHA-256
```

- **Pasta:**
  - Windows: `%LOCALAPPDATA%\AndvarionForge\mcp-translate-img\models\translation`
  - Linux: `~/.cache/mcp-translate-img/models/translation`
  - Para mudar, use `--models-dir`.
- **Conferência:** cada arquivo do catálogo tem URL, tamanho e SHA-256 fixados. A extração é feita assim:
  - recusa caminhos com `\`, absolutos, com `:`, fora da pasta raiz, links e arquivos inesperados;
  - impõe limite de tamanho e de taxa de compressão;
  - confere os códigos de idioma e a versão do `metadata.json`;
  - grava `install.json` e só então renomeia a pasta.

  Uma instalação inválida existente é preservada ("Nada foi alterado").
- **Licença não declarada:** bloqueada por padrão na instalação **e no uso**: esses pacotes ficam fora das rotas, mesmo se instalados. `--accept-unverified-license` (em `mt-models prepare`, `translate`, `project run/resume`) registra uma decisão do proprietário para aquela execução; **não é prova de autorização jurídica** e não é gravado no manifesto. Esses pacotes não fazem parte de nenhuma distribuição oficial. **Decisão pendente do proprietário.**
- **Licença por modelo:** cada pacote do catálogo traz `license`, `license_sources` (fontes oficiais consultadas) e `license_note` (divergências). Detalhes em `docs/THIRD_PARTY_LICENSES.md`.
- **`opus-ct2`:** não há pacote pronto. O proprietário converte localmente:

  ```powershell
  python scripts/convert_opus_mt.py ko     D:\convertidos      # opus_ko_en
  python scripts/convert_opus_mt.py en_es  D:\convertidos      # opus_tc_en_es (Fase 4)
  python scripts/convert_opus_mt.py es_en  D:\convertidos      # opus_tc_es_en
  python scripts/convert_opus_mt.py itc    D:\convertidos      # opus_itc_es_pt, _pt_es, _pb_es
  ```

  O script baixa os arquivos fixados por revisão e SHA-256 do Hugging Face. Pesos em safetensors são usados diretamente. Antes de carregar um *pickle* legado, o script inspeciona os opcodes, permitindo apenas `collections.OrderedDict`, `torch.FloatStorage` e `torch._utils._rebuild_tensor_v2`, e carrega com `weights_only=True`. Em seguida converte para CTranslate2 int8 (~77–79 MB nos modelos ko/ja; maior nos tc-big) e grava `conversion.json`. A pasta gerada leva o nome do repositório (`opus-mt-tc-big-en-es` etc.). Por fim:

  ```powershell
  translate-img mt-models prepare --package opus_ko_en --from-dir D:\convertidos
  ```

  A instalação exige que `conversion.json` traga o SHA-256 do catálogo. Requer um ambiente separado com torch e transformers, que não fazem parte do projeto.
- **Garantias:** o provedor **nunca baixa nada**. Sem o pacote, a mensagem traz o comando exato de preparo.

## Glossário dentro da tradução

Os termos do glossário são protegidos com marcadores `ZXQn` antes da tradução e restaurados depois. Teste com o modelo real `en_pb`:

| Marcador | Termos preservados |
|---|---|
| `⟦T0⟧` | 0/4 |
| `<x0>` | 2/4 |
| `ZXQ0` | 4/4 |
| nome real | 4/4, mas altera o gênero |

**Decisão:** usar `ZXQn` e ajustar o artigo português anterior ao gênero da entrada (`o`/`a`, `do`/`da`…). Se o modelo perder um marcador, a unidade é retraduzida sem proteção e marcada para revisão.

## Desempenho medido (CPU, Windows 11, 4 threads)

| Medida | Valor |
|---|---|
| en→pt-BR, 6 linhas, incluindo a carga do modelo | 0,46 s; 133 MiB de RSS |
| ko/ja→pt-BR (pivô), 8 linhas | 0,4–0,7 s |
| Obra sintética, OCR + tradução, 11 páginas, 5 capítulos | 1,03 s/página em média; pico de 577 MiB |

Detalhes e qualidade: `reports/2026-12-21_fase-3.md`.

## Idiomas: o que há de evidência

| Par | Rota | Evidência |
|---|---|---|
| en → pt-BR | `en_pb` (OPUS, CC-BY-4.0) | obra sintética: chrF 79,4 com `--from en`; nomes 13/13 |
| ko → pt-BR | `opus_ko_en` + `en_pb` | 8/8 frases curtas corretas no inglês intermediário; na obra sintética, o gargalo foi o OCR |
| ja → pt-BR | `opus_ja_en` + `en_pb` | 8/8 frases curtas no inglês intermediário; obra sintética: 2/3 linhas iguais à referência |
| zh → pt-BR | `zh_en` + `en_pb` | só teste de fumaça; **sem avaliação de qualidade** |
| en → es | `opus_tc_en_es` (tc-big, CC-BY-4.0) | chrF 96,1 em 10 falas curtas (`scripts/eval_spanish.py`, referências do desenvolvedor) |
| es → en | `opus_tc_es_en` (tc-big cat/oci/spa→en) | chrF 74,2 nas mesmas falas (diferenças de registro: "Nah, I'd" → "No, I would") |
| es → pt | `opus_itc_es_pt` (itc-itc, token `>>por<<`) | chrF 81,4; **gera português europeu** ("Quem és tu?", "Espera por mim!") |
| es → pt-BR | `opus_tc_es_en` + `en_pb` (pivô) | chrF 98,1; preferido ao itc-itc por manter o pt-BR |
| pt-BR → es | `opus_itc_pb_es` (itc-itc, token `>>spa<<`) | chrF 100 nas 10 falas |
| pt-BR → en | `pb_en` | **não avaliado** |

As medições de espanhol usam uma amostra pequena e referências escritas pelo desenvolvedor, não uma avaliação nativa (`docs/LIMITATIONS.md`, L35).

Nenhum outro suporte é declarado sem medição.
