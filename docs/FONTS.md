# Fontes (Fase 4)

O `FontManager` (`render/fonts.py`) resolve fontes de três origens e registra a
identidade de cada uma no `render.json`: arquivo, SHA-256, origem, licença e família.
O SHA-256 entra na chave de cache. Se a fonte mudar, a página é refeita.

## Origens

| Referência | Origem | Validação |
|---|---|---|
| `comic-neue-bold`, `comic-neue-regular`, `bangers`, `noto-sans` | **embutidas** no pacote (`assets/fonts`, `_data/fonts` no wheel) | SHA-256 e tamanho conferidos a cada uso |
| `file:C:\fontes\Minha.ttf` | do **usuário** (perfil, `--profile-overrides` ou `visual set --font`) | extensão `.ttf`/`.otf`/`.ttc`, arquivo comum (sem link), 100 B–64 MB, carregável; o SHA-256 é registrado. A licença é responsabilidade do usuário |
| `system:NotoSansJP-Regular.ttf` | do **sistema**, procurada só nas pastas padrão de fontes | nome simples (sem `/` nem `..`). A fonte é usada no lugar e **nunca** copiada ou distribuída |

## Fontes embutidas (licenças)

Todas vêm de `github.com/google/fonts`, commit `ba5b6e57f9ba58c967fbe54dafb5eaa12fcc77c9`,
sob **SIL Open Font License 1.1**. O texto da licença acompanha cada fonte
(`assets/fonts/*/OFL.txt`).

| Id | Arquivo | SHA-256 | Copyright |
|---|---|---|---|
| `comic-neue-regular` | `ComicNeue-Regular.ttf` (57.248 B) | `a0ee5a37…b779360` | 2014 The Comic Neue Project Authors |
| `comic-neue-bold` | `ComicNeue-Bold.ttf` (55.716 B) | `3e7e5fcc…6bd61e` | 2014 The Comic Neue Project Authors |
| `bangers` | `Bangers-Regular.ttf` (93.148 B) | `4160a731…f65824` | 2010 The Bangers Project Authors |
| `noto-sans` | `NotoSans[wdth,wght].ttf` (2.049.096 B) | `bfb7bb69…86b3d` | 2022 The Noto Project Authors |

Bangers só tem maiúsculas. Por isso o perfil `pt-BR-v9`, que mantém minúsculas, não o
usa.

## Escolha por texto e cobertura de glifos

Para cada unidade, a cadeia de fontes do perfil (por tipo: fala, grito, pensamento,
narração, SFX, placa, sem balão) é percorrida. A escolhida é a primeira que cobre
**todos** os caracteres do texto, verificado pela tabela `cmap` via fontTools. Para
destinos CJK, as fontes do sistema listadas em `SYSTEM_CJK` entram no fim da cadeia.
Como último recurso, para qualquer idioma, entram também as fontes CJK do sistema, que
cobrem ideogramas e símbolos como ♥, ♪ e →. A fonte escolhida vale para o texto inteiro
(não há mistura de fontes por glifo) e fica registrada com origem `system`.

Se nenhuma fonte cobre o texto, a unidade fica `preserved` com
`missing_glyphs: <caracteres>`. **Nunca** são desenhados quadrados de glifo ausente
("tofu").

## Escritas testadas

| Escrita | Estado | Como foi testado |
|---|---|---|
| Latim com acentos (pt, es, en, fr, de) | ✅ suportado | cobertura conferida nas fontes embutidas; renderização nos testes |
| Japonês, coreano, chinês simplificado | ✅ com fonte do sistema | testado no Windows (NotoSansJP/KR/SC). No Linux do CI, com `fonts-noto-cjk`; o teste é **pulado** se a fonte não existir |
| Texto vertical (CJK) | ✅ básico | colunas da direita para a esquerda, um glifo por linha; sem regras de pontuação vertical |
| Árabe, hebraico (RTL), devanágari, tailandês e outras escritas com *shaping* complexo | ❌ **não suportado** | o Pillow instalado não tem `raqm`, sem *shaping* nem bidi. Os glifos podem existir na fonte e mesmo assim sair errados; não há teste |

Nenhuma escrita fora da tabela é declarada suportada.
