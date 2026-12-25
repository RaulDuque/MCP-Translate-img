# Verificação de OCR por múltiplos motores (004-D §6 a §10)

**Situação: implementada no checkpoint 004-D como etapa opcional e manual**
(`translate-img project verify-ocr`). Nada roda sozinho durante `project run`.
O RapidOCR continua o motor principal: ele detecta e reconhece a página. Os
outros motores só **releem** recortes já detectados.

Código:

| Módulo | Papel |
|---|---|
| `ocr/engines.py` | contrato `Recognizer`/`OcrReading` e os reconhecedores alternativos |
| `ocr/reconcile.py` | reconciliação das leituras (estados abaixo) |
| `ocr/verify.py` | releitura das unidades suspeitas e `ocr-verification.json` |
| `cli_translate.py` | subcomando `project verify-ocr` |
| `translation/engine.py` | uso do resultado na tradução seguinte (`_verification`) |

## Contrato dos reconhecedores

Um reconhecedor recebe um recorte RGB e devolve uma `OcrReading` com:

- `engine`, `family`, `model`, `profile`: identidade do motor. `family` é a
  linhagem dos pesos. Duas leituras da mesma família não se confirmam;
- `kind`: `visual` (reconhecedor de texto) ou `visual_llm` (modelo de linguagem
  que olha a imagem);
- `text`, `confidence` e `confidence_scale`. A escala diz de onde vem o número.
  Confianças de motores diferentes **nunca** são comparadas. Motor sem confiança
  fica com `confidence: null`: nenhum valor é inventado;
- `preprocessing`, `seconds`, `geometry`, `warnings`, `limitations`;
- `scripts`: escritas que o motor sabe ler (vazio = qualquer uma);
- `extra`: campos próprios do motor (linhas detectadas, classificação do modelo visual).

## Motores disponíveis

| Opção | Motor | Família | Tipo | Situação |
|---|---|---|---|---|
| (sempre) | leitura da primeira passagem, registrada na análise | `pp-ocr` | `visual` | base da comparação |
| `--korean` | RapidOCR com o perfil `korean` (PP-OCRv5), detecção + reconhecimento no recorte | `pp-ocr` | `visual` | estável; **mesma família** da primeira passagem |
| `--parseq ONNX` | PARSeq do docTR em ONNX (OnnxTR); linhas achadas por um detector PP-OCR | `doctr` | `visual` | **experimental** |
| `--vlm-model` + `--vlm-server` + `--vlm-mmproj` | modelo multimodal local no `llama-server` (llama.cpp) com projetor `mmproj` | `vlm:<modelo>` | `visual_llm` | **experimental**; sozinho é só sugestão |

Notas:

- O perfil `korean` é **outra língua da mesma família** PP-OCR. Ele não confirma a
  primeira passagem sozinho. Sem outra família, o estado fica `same_family_only`.
- O PARSeq só reconhece; a detecção das linhas é emprestada do PP-OCR (`korean`
  se pedido, senão `multi`). O vocabulário é latino: ele não lê coreano, japonês
  ou chinês e por isso não contesta leituras nessas escritas.
- O modelo visual recebe um pedido fixo e responde num esquema JSON validado
  (`has_text`, `legible`, `script`, `kind`, `orientation`, `text`). Qualquer
  desvio do esquema é falha da leitura. O texto da imagem é dado, nunca
  instrução. O recorte é reduzido só para o modelo (lado máximo 896 px, até
  600 KB), nunca na saída.

## Licenças

| Motor | Código | Pesos | Distribuição |
|---|---|---|---|
| PP-OCR `korean` | Apache-2.0 (RapidOCR) | Apache-2.0, SHA-256 fixado (`THIRD_PARTY_LICENSES.md`) | permitida |
| PARSeq (`parseq-06b6a44c.onnx`) | Apache-2.0 (OnnxTR, docTR) | **licença não declarada** | uso experimental individual; **fora da distribuição comercial** |
| Projetores `MMPROJ_MODELS` | MIT (llama.cpp) | Apache-2.0 no cartão de cada repositório, SHA-256 fixado | só os do catálogo |

Todos são opcionais, **desligados por padrão** e nada é baixado em silêncio. O
PARSeq com SHA-256 diferente do registro é recusado. Modelo visual ou projetor
fora do catálogo só com `--accept-unverified-model` (decisão do proprietário).

## Reconciliação

Regras de `reconcile.py`, em ordem:

1. Correção manual vence sempre (`manual`); não é comparada com as máquinas.
2. A comparação usa o texto **normalizado** (NFKC, minúsculas, só letras e
   dígitos). Duas leituras concordam com similaridade ≥ 0,85.
3. Só confirma um par de **famílias diferentes** em que ao menos uma leitura é
   `visual`, com 2 caracteres ou mais. Dois modelos de linguagem não se confirmam.
4. **Contestação:** se uma terceira leitura, de outra família, vê **outra
   escrita** (2 letras ou mais) e sabe ler a escrita contestada, a concordância
   não vale. Caso típico: dois leitores latinos "concordam" no mesmo lixo ao ler
   letras coreanas desenhadas.
5. Nunca se escolhe pela confiança nem por "parecer frase correta".

| Estado | Significado | Tira a suspeita? |
|---|---|---|
| `manual` | correção humana | sim |
| `confirmed` | concordância entre famílias independentes | sim, se o texto for o mesmo da origem |
| `contested` | houve concordância, mas outra família lê outra escrita | não |
| `same_family_only` | todas as leituras com texto são da mesma família | não |
| `suggestion_only` | só o modelo visual leu algo | não |
| `disagreement` | famílias independentes divergem | não |
| `no_text` | duas ou mais famílias, com um reconhecedor `visual`, não acham letras | não |
| `unread` | nenhum motor leu o recorte | não |

Nenhum estado autoriza máscara: a geometria continua vindo da análise.

## Uso

```
translate-img project verify-ocr SAIDA --korean
translate-img project verify-ocr SAIDA --korean --parseq C:\modelos\parseq-06b6a44c.onnx
translate-img project verify-ocr SAIDA --vlm-server C:\llm\llama-server.exe \
    --vlm-model C:\llm\<modelo>.gguf --vlm-mmproj C:\llm\<mmproj>.gguf --vlm-gpu-layers 99
```

Outras opções: `--input` (local atual da obra), `--limit N`, `--force` (reler
mesmo com registro válido), `--json`. É preciso escolher ao menos um motor. O
`llama-server` é iniciado e encerrado pelo próprio processo.

Unidades relidas: as que têm alerta de origem suspeita (`ocr_too_few_letters`,
`ocr_script_mismatch`, `ocr_very_low_confidence`, `possible_drawn_sfx`) ou
`ocr_verified`, sem texto corrigido à mão. Cada recorte usa a caixa da unidade
com 6 px de margem. Os originais só são lidos e o SHA-256 da imagem é conferido.

Depois, rode `project resume` (ou `run`): a tradução da página é refeita porque o
digest da verificação entra na chave de validade.

## O que fica gravado

`<saída>/ocr-verification.json` (esquema `mcp-translate-img/ocr-verification`,
versão `1.0`): `engines` (identidade dos motores), `updated_at`, `summary`
(contagem por estado) e `units`, por ID de unidade, com `state`, `text`,
`supported_by`, `lifts_suspicion`, `reason`, `readings` (cada `OcrReading`),
`same_as_source`, `source_digest` e, se houver, `failures`.

Retomada: unidade com o mesmo `source_digest` e os mesmos motores não é relida.
Trocar os motores relê tudo. Registros de unidades não revistas são mantidos.

Na tradução, a unidade ganha `ocr_verification` (`state`, `supported_by` e,
conforme o caso, `lifted` ou `suggestion`):

- `confirmed` com o **mesmo** texto: os alertas suspeitos saem e entra
  `ocr_verified`. A unidade **continua pendente de revisão**;
- `confirmed` com **outro** texto: nada é trocado. A leitura confirmada vira
  motivo de revisão ("motores independentes confirmam outra leitura") e a
  suspeita continua;
- qualquer outro estado (inclusive `contested`): nada muda.

## Limites

- Etapa manual; não há encaminhamento automático durante `project run`.
- Só unidades já detectadas são relidas. Texto que a detecção não achou continua
  fora (a recuperação de texto ausente é da segunda passagem, `ADVANCED_OCR.md`).
- Com só `--korean`, nada é confirmado (mesma família).
- O PARSeq é latino e lê palavra a palavra; o espaço vem da segmentação por vãos.
- O modelo visual pode alucinar e é lento em CPU.
- A sugestão de outra leitura aparece como motivo de revisão; não há campo
  próprio para ela no editor lado a lado.
- `--accept-unverified-model` vale só para o modelo visual: o PARSeq exige o
  SHA-256 registrado.
- Sem avaliação humana independente da precisão dos estados.
