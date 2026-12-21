# Manual de estilo e glossário consolidado v9 — PT-BR

O texto foi normalizado a partir do material fornecido pelo proprietário. É uma **configuração opcional de tradução PT-BR**, não uma regra universal do motor e não um estilo obrigatório da documentação ou código.

## Formatação textual
- Todo texto traduzido em minúsculas, inclusive nomes e início de frases. Para tradução *dentro de imagens*, aplicar ao texto renderizado, não ao nome dos arquivos.
- Quando entregar somente traduções em chat, usar blocos de código monoespaçados; isso não significa renderizar fonte monoespaçada dentro do balão. Usar tipografia visual apropriada à arte.
- Sem colchetes para mensagens de sistema; integrar naturalmente.
- Em balão redondo, preferir sinônimos curtos (ex.: 'agora' em vez de 'imediatamente').
- Manter falas de um mesmo balão numa unidade lógica. A renderização poderá inserir quebras visuais adaptativas sem separar a unidade de tradução.
- Em exportações de roteiro, separar balões por 3 linhas em branco, quando o formato comportar. Essa regra NÃO deve criar espaços vazios físicos no desenho.

## Naturalidade
- PT-BR coloquial e fluido: 'me dá', 'vem cá', 'esse', 'isso'; evitar ênclise ('encontrar ele', 'ver ela').
- Preferir 'para a' e 'para lá' a 'pra'.
- Escrever 'você', 'porque', 'também' por extenso; não usar abreviações de internet.
- Contrações podem soar naturais ('né', 'pro'), mas **priorizar 'está' sobre 'tá' e 'estou' sobre 'tô'** conforme instrução final do proprietário. Em conflito, vale a instrução mais recente.
- Adaptar onomatopeias ao contexto (vrummm, clanc, argh, urgh, hum?).

## Pontuação, continuidade e tipos
- Respeitar intenção e quebras do original quando viáveis; priorizar legibilidade.
- Usar '?' quando o contexto for pergunta; hesitação/gagueira como 'o-o que foi?'.
- Falas normais: texto limpo.
- Emoção/grito: proposta de metadado `emotion=shout` e representação textual `#texto#` apenas para exportação quando o perfil exigir; nunca imprimir marcadores literais dentro da imagem por padrão.
- Narrador: metadado `region_type=narration`; representação textual `&texto&` apenas na exportação de roteiro; não imprimir `&` na imagem.
- Pensamentos/melancolia: as instruções originais não definem marcadores textuais completos; usar metadados `thought`/`melancholy` e nenhuma tag visível até decisão do proprietário.
- Notas de tradução: 'n/t:' fora dos blocos de tradução, nunca inseridas no balão automaticamente.

## Glossário protegido
- Sci-fi: tomahawk; spark; pegasus; motor de dobra; sistema miragem; blocos de energia padrão; cristais de energia; emaranhamento quântico.
- Murim: planícies centrais; banco; mestre do clã; demônio celestial; culto de sangue; aura da espada.
- Ye Xiao: grande tumba; sussurro das trevas; presa gélida; nível soberano; nível besta gigante.
- Outros: stardust (f); egostic (m); jack valantier; cel (f); vanguarda; margrave.
- Médico: 'noti' = 'aviso' ou 'relatório', conforme contexto.

**Cuidado:** 'não traduzir nomes' diz respeito a nomes próprios identificados, não impede que termos técnicos do glossário tenham tradução canônica. Nunca traduzir um nome próprio por homônimo sem contexto. Regras do glossário podem exigir aprovação por obra e idioma.
