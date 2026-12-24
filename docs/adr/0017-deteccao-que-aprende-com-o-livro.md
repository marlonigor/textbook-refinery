# ADR-0017 — Detecção que aprende com cada livro

## Status

Aceito em 24/12/2026. Complementa o ADR-0014.

## Contexto

O Adaptbook precisa servir a qualquer livro didático dos seis idiomas do MVP, com foco em espanhol e inglês. As regras comuns do ADR-0014 conhecem as palavras desses idiomas e os jeitos mais usados de abrir uma atividade. Cada livro novo com outro formato pedia uma regra nova no código: um deles teve 2 atividades achadas em 262 páginas, sem nenhum aviso.

## Decisão

1. **Uma leitura por livro.** Entre o mapa e a auditoria, o Claude da assinatura (ADR-0016) lê uma amostra de 20 páginas. Se ela tem menos de 10 atividades, ele lê outra, até o máximo de 60 páginas. Ele aponta as linhas que abrem atividade, as palavras que o livro usa, a língua ensinada e o nível.
2. **O modelo aponta, o código decide.** O app deriva da amostra regras simples de linha: formato do número, primeira palavra, negrito, tamanho, margem e se logo abaixo começa uma lista numerada. Este último traço separa o exercício do texto quando os dois usam o mesmo título. Ele mede cada opção contra a amostra, deixando uma página de fora por vez, e só troca as regras comuns com ganho de 5 pontos ou mais. Livro que já funciona fica como está.
3. **Aplicação local.** As regras valem para o livro todo sem nova chamada. Elas ficam em `02_mapa/perfil_livro.json`, com o acerto antes e depois, e refazer o mapa as mantém.
4. **Vocabulário conferido.** Uma palavra só entra em `vocabulario_extra` se aparece no livro. Palavra de recurso presente em mais da metade das páginas é recusada.
5. **Sem mexer em trabalho feito.** O app só aprende antes da primeira decisão, folha ou resposta. Se o mapa for refeito depois disso e a detecção mudar, a auditoria mantém o id de cada atividade pelo título e pelo lugar na página. Atividade nova ganha um número livre. Id com folha cuja atividade sumiu nunca passa para outra. Trecho novo que começa dentro de uma atividade com folha continua sendo dela, com a mesma caixa.
6. **Aviso de detecção fraca.** A auditoria avisa quando acha menos de 1 atividade a cada 10 páginas com texto, ou quando o acerto na amostra fica abaixo de 60%. Sem o Claude, o livro segue com as regras comuns e com esse aviso.
7. **Texto do livro é dado.** Valem o ADR-0013 e o isolamento do ADR-0016. A resposta só traz números de linha e palavras, e passa por validação.
8. **Símbolos.** O livro que imprime ♫ no lugar de "ouça" também é entendido: o símbolo entra no vocabulário.
9. **Só os idiomas do MVP.** Outra língua não entra no `config.yaml`, e livro escaneado depende dos seis idiomas do OCR (ADR-0012).

10. **Letras espaçadas.** O mapa junta "A c t i v i d a d 1 7" em "Actividad 17", porque o PDF entrega cada letra como uma palavra. Listas em ordem alfabética, como "A B C D E", ficam como estão.
11. **Aprender soma, não troca.** Livro que abre atividade por instrução em destaque continua assim depois de aprender títulos. Um título aprendido que deixaria a instrução logo acima só com o próprio enunciado não corta. Um termo novo é recusado se apaga mais de 5% das atividades já achadas no livro inteiro, mesmo com ganho na amostra. Título sem número só entra se abre atividade em pelo menos dois terços das vezes na amostra.
12. **Chamadas registradas.** Cada chamada da leitura vai para `logs/modelo.jsonl` como `leitura-da-amostra`, sem texto do livro.

Nenhuma regra cita título ou editora de um livro específico.

## Números reais

Teste de 24/12/2026 com livros abertos. No teste, uma sessão do Claude leu a amostra no lugar do `claude -p`. "Antes" e "Depois" contam as atividades da auditoria. O acerto é o F1 na amostra, medido em páginas fora do aprendizado.

| Livro | Páginas | Antes | Depois | Acerto antes | Acerto depois |
| --- | --- | --- | --- | --- | --- |
| Espanhol inicial, títulos "A c t i v i d a d 1 7" | 415 | 48 | 277 | 0% | 94% |
| Espanhol A1, seções "C. En parejas" | 210 | 134 | 158 | 56% | 63% |
| Inglês oral, títulos "1-13 Discussion" | 150 | 5 | 68 | 0% | 100% |
| Inglês, escrita e argumentação, títulos sem número | 50 | 6 | 33 | 0% | 80% |
| Alemão A1, títulos "● 1.18 Homework" | 123 | 0 | 233 | 0% | 91% |

No primeiro livro, o ganho vem das letras espaçadas, sem regra aprendida. Esse ajuste e o da lista numerada nasceram destes testes, então o acerto dos livros 1 e 4 não é de livro inédito. No segundo livro, o resto do erro vem de explicações com o mesmo formato dos exercícios, como "B. Información extra". No alemão, os títulos de gramática também entram na conta.

Os itens 11 e 12 vêm do teste no Windows com o `claude -p` real. Em "Yo puedo", a primeira versão subiu o acerto na amostra de 33% para 63% e perdeu 24 atividades fora dela, quase todas de vídeo. Uma amostra com 10 atividades não enxerga essa perda. Na versão corrigida, uma área nova vai de 47 para 96 atividades e de 40 para 49 dependentes, sem perder nenhuma. Na área com 40 folhas prontas, todas seguem ligadas à mesma atividade.

Limites que ficaram nesse livro:

- "Comprendamos" abre atividade, e quase sempre é explicação. A maioria não vira folha.
- Quando um título aprendido vem logo abaixo de um enunciado curto, as duas tarefas ficam na mesma atividade (p. 17, 92, 107 e 130). A folha pode juntar as duas.
- Se uma atividade passa a abrir num título logo acima, a anterior perde o fim da caixa (p. 151, 35 pontos).

## Consequências

O item 1 do ADR-0014 dizia que nenhum trecho do livro sai do computador na etapa 3. Agora a amostra sai, uma vez por livro, no fluxo automático. O comando `audit` continua local. A leitura consome de uma a três chamadas do plano por livro, ou o dobro se o Claude errar o formato da resposta. O acerto depende da amostra: um formato que só aparece fora dela pode escapar, e a revisão humana continua obrigatória.
