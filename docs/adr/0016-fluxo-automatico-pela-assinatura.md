# ADR-0016 — Fluxo automático pela assinatura do Claude

## Status

Aceito em 24/12/2026.

## Contexto

A pessoa precisava mediar cada etapa: gerar o mapa, auditar, exportar pedidos, levar a uma sessão do Claude e importar respostas. Ela não quer pagar a API e já tem assinatura do Claude.

A documentação oficial, conferida em 24/12/2026, diz que:

1. O modo sem interação do Claude Code (`claude -p`) com login de assinatura consome os limites do plano ([artigo de suporte](https://support.claude.com/en/articles/15036540-use-the-claude-agent-sdk-with-your-claude-plan)).
2. A pessoa pode entrar no binário oficial, sem alteração, com a própria assinatura. Um aplicativo de terceiros não pode oferecer login do Claude.ai, guardar credencial nem rotear pedidos de outros usuários pela assinatura ([termos de uso](https://code.claude.com/docs/en/legal-and-compliance)).
3. Com `ANTHROPIC_API_KEY` no ambiente, o `claude -p` cobra da API ([autenticação](https://code.claude.com/docs/en/authentication)).

## Decisão

1. **Um botão.** "Adaptar um livro" encadeia mapa, auditoria e folhas. O estado vem dos arquivos do livro, então "Continuar livro" retoma sem refazer o que está em dia.
2. **Claude Code local.** O app chama o `claude` instalado e logado pela própria pessoa, no computador dela. Sem login, o app abre `claude auth login`, que é o fluxo oficial, e continua quando ele termina. O Adaptbook não tem tela de login própria e não lê credencial.
3. **Só assinatura.** O app confere `claude auth status` antes da rodada e tira do ambiente as variáveis que levariam à cobrança por API. Outro tipo de login é recusado.
4. **Sem ferramentas.** A chamada usa `--tools ""`, `--safe-mode`, `--strict-mcp-config` e uma pasta temporária vazia. Vale o ADR-0013: o texto do livro é dado, e a resposta passa pelo mesmo validador. O formato vem de `--json-schema`, a saída estruturada do Claude Code. No `claude.cmd` do npm, que perde as aspas do esquema, valem o esquema do prompt e o validador. Folha reprovada volta com todos os motivos, até três tentativas. Cancelar encerra as chamadas em andamento, e a atividade fica como estava.
5. **Sem confirmação de custo.** O item 4 do ADR-0013 vale para a API paga. Na assinatura não há cobrança por chamada, e a janela avisa o que vai ao Claude: o texto das atividades e a amostra do ADR-0017.
6. **Plano B.** Sem Claude Code, o app exporta os pedidos e importa sozinho as respostas mais novas que o estado da atividade.
7. **Dúvidas não travam.** Atividade "revisar" sem decisão fica marcada na planilha da auditoria, e o resto segue.
8. **Revisão humana no fim.** Continua obrigatória, como no ADR-0015.

## Consequências

O uso é pessoal: quem instalar o Adaptbook usa a própria conta. Distribuir o app como produto pede nova leitura dos termos ou o caminho com chave de API. Livros grandes podem bater no limite do plano. A rodada pausa, guarda o que está pronto e tenta de novo a cada 30 minutos.
