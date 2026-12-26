# Próximos passos até a conclusão do projeto

Esta pasta é o plano de trabalho do MCP Translate IMG, do ponto atual até a
conclusão. Ela mostra o que falta, em que ordem, o que cada tarefa precisa e como
saber que está pronta.

Atualizada em 2026-12-25.

| Arquivo | Conteúdo |
|---|---|
| [FASE_4.md](FASE_4.md) | **Prioridade atual.** Finalizar a reconstrução visual para imagens de todo tipo |
| [FASE_5.md](FASE_5.md) | Servidor MCP e API REST |
| [FASE_6.md](FASE_6.md) | Programa em janela e editor profissional (primeira entrega feita) |
| [FASE_7.md](FASE_7.md) | Distribuição e versão web multiusuário |
| [RECURSOS_GRATUITOS.md](RECURSOS_GRATUITOS.md) | Tudo o que o projeto usa e vai usar, todos gratuitos, com licença |
| [DECISOES.md](DECISOES.md) | Escolhas que só o proprietário pode fazer |

## Princípios que valem para todas as tarefas

1. **Tudo gratuito.**
   - Nenhuma API paga, assinatura, serviço de nuvem cobrado ou modelo comercial.
   - Ferramentas, modelos, fontes e serviços (GitHub, CI) precisam ter uso
     gratuito e licença verificada ([RECURSOS_GRATUITOS.md](RECURSOS_GRATUITOS.md)).
   - Quando algo útil só existe pago, como o certificado de assinatura do `.exe`,
     a tarefa registra uma alternativa gratuita e deixa a escolha ao proprietário.
2. **Funciona para imagens diferentes, não para uma obra.**
   - Mangá, manhwa ou webtoon, manhua, HQ ocidental e tirinhas.
   - Preto e branco ou colorido, várias resoluções e vários idiomas.
   - Não se criam regras específicas de uma obra. A qualidade é medida num
     conjunto variado e publicável e confirmada em obras reais, sempre locais e
     privadas.
3. **A arte original nunca é sacrificada.**
   - Pixels fora das máscaras autorizadas não mudam (regra 17).
   - Os originais ficam intactos.
   - Sem limpeza segura, o balão é preservado e sinalizado.
4. **Tudo roda no computador do usuário (CPU-first).** A GPU acelera, mas não é
   obrigatória. Nada é baixado sem consentimento.
5. **Os resultados são relatados como estão.** Nenhuma meta justifica afrouxar
   uma proteção (regra 22). Um resultado abaixo da meta é relatado com os motivos.
6. **Uma fase por vez,** com testes, documentação, relatório, commit, push e PR.
   O proprietário faz o merge.

## Ordem de execução

```
Fase 4 (finalizar)  →  Fase 6 (editor completo)  →  Fase 5 (MCP/API)  →  Fase 7 (web)
     agora              depende do item F4-07         reaproveita o        depende da 5
                        (revisão de suspeitas)        núcleo da janela
```

A Fase 6 vem antes da Fase 5 por decisão do proprietário (2026-12-25). A
numeração das fases segue a do [ROADMAP](../ROADMAP.md).

## Quando o projeto está concluído

- [ ] **Fase 4:** os critérios de [FASE_4.md](FASE_4.md#critérios-de-conclusão-da-fase-4)
  estão cumpridos, com a avaliação humana do proprietário.
- [ ] **Fase 6:** o editor atende E1 a E17 e o `.exe` é distribuível.
- [ ] **Fase 5:** o MCP e a API REST têm testes de integração sobre o mesmo núcleo.
- [ ] **Fase 7:**
  - autenticação e isolamento por usuário;
  - filas, limites e Docker para CPU e GPU;
  - auditoria de segurança;
  - release versionada.
- [ ] A documentação para usuário e para agentes está completa.
- [ ] As licenças de terceiros estão completas.
- [ ] As limitações restantes estão registradas.
