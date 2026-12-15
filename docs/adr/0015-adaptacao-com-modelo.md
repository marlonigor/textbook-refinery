# ADR-0015 — Adaptação das atividades com modelo

## Status

Aceito em 14/12/2026.

## Contexto

A etapa 4 reescreve cada atividade que a revisão marcou como "adaptar" (RF-08). É a primeira etapa que envia trechos do livro a um modelo, então o ADR-0013 passa a valer aqui. Os dois primeiros livros reais mostraram três casos que a adaptação precisa cobrir:

1. Áudio ou vídeo com transcrição no próprio livro.
2. Áudio ou vídeo sem transcrição. O livro de francês só entrega o tapescript ao professor, e o livro de espanhol (Pressbooks) não traz transcrição dos 74 áudios e 40 vídeos.
3. Conteúdo que nem está no PDF. No livro de espanhol, 171 itens são exercícios H5P que ficam só no site, e o PDF mostra apenas o link.

O aplicativo deve servir para textbooks de qualquer idioma, então nenhuma regra do contrato depende do idioma do livro.

## Decisão

1. **Provedor e modelo.** Anthropic, pelo SDK oficial `anthropic`, com `claude-opus-5-5` e esforço `medium` como padrão. Provedor, modelo, esforço, teto de custo e chamadas simultâneas ficam no bloco `modelo` do `config.yaml`. O domínio fala com o modelo por um protocolo, e o SDK fica só no adaptador.
2. **Configuração sem temperatura.** Os modelos Claude atuais recusam temperatura e usam o nível de esforço. As chaves antigas `temperatura_deteccao` e `temperatura_geracao`, e o provedor `pendente`, são aceitas na leitura e descartadas, para que livros já iniciados continuem abrindo.
3. **Texto-base em ordem de preferência.** Transcrição original vinculada pela etapa 3, depois transcrição fornecida pela pessoa em `04_adaptacao/transcricoes/<id>.txt`, depois texto criado pelo modelo no idioma e no nível da unidade. Atividade de link ou aplicativo pode ficar sem texto-base. A origem fica gravada no estado da atividade.
4. **Conteúdo fora do PDF.** Quando a atividade só tem um link (H5P, quiz online), o modelo cria os itens a partir do objetivo e do vocabulário da página e declara `itens_criados`.
5. **Revisão obrigatória.** Texto criado ou itens criados marcam a atividade para revisão obrigatória, porque o conteúdo não veio do livro.
6. **Só texto.** Vai ao modelo o texto da atividade e o da própria página. Imagem fica para um ADR futuro, se o teste real pedir.
7. **Chamadas na hora.** Uma chamada por atividade, com até `simultaneas` em paralelo. A API de lote fica para livros com centenas de atividades.
8. **Revisão separada.** A pessoa revisa numa prévia em HTML e em `04_adaptacao/revisao_adaptacoes.xlsx`, separada da planilha da etapa 3.
9. **Estado por atividade.** Cada atividade grava `04_adaptacao/atividades/<id>.json`, validado por `adaptbook.adaptation.models` com `extra="forbid"`. Retomar pula o que já está pronto ou aprovado.
10. **Fim da etapa.** A etapa 4 termina nas adaptações aprovadas. Inserir folhas no PDF e anexar o gabarito ficam para a etapa 5.

## Consequências

O custo por atividade fica perto de US$ 0,08 com o modelo padrão. O teto padrão de US$ 5 cobre o livro de francês, mas o livro de espanhol, com quase 300 itens dependentes, passa dele: a estimativa avisa antes do envio e a pessoa sobe o teto no `config.yaml` se quiser seguir. Livros sem transcrição geram mais revisão humana, e a planilha mostra isso logo na estimativa.

## Números reais

Pendente: a primeira rodada com o livro de francês preenche esta seção com a
saída de `adaptbook relatorio-adaptacoes` (chamadas, tokens médios, custo por
folha, tentativas e taxa de aprovação). Se o custo por folha ou os tokens de
saída ficarem longe da estimativa, os valores de `adaptation/estimate.py`
mudam junto.
