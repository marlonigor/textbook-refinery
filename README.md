# Adaptbook

O Adaptbook transforma um textbook em PDF em um material de estudo que não depende de áudio, vídeo, links ou aplicativos externos. Ele é feito para quem imprime o livro ou escreve em uma mesa digitalizadora e quer resolver tudo apenas com o PDF final.

O resultado é um PDF com o livro inteiro: todas as páginas e atividades originais, na ordem de sempre, e cada atividade adaptada logo depois da página dela. O PDF original não é alterado. Tudo fica na pasta `trabalho/`, ao lado dele.

## Início rápido

Pré-requisito: Python 3.13 no Windows.

```powershell
.\bin\setup.ps1
.\.venv\Scripts\adaptbook.exe gui
```

Clique em **Adaptar um livro** e escolha o PDF. O Adaptbook faz o mapa, a
auditoria, as folhas e o livro adaptado em sequência, e abre o PDF final. **Cancelar**
para a qualquer momento e **Continuar livro** retoma do ponto em que parou, sem
refazer o que está pronto. Os livros abertos ficam na lista **Seus livros**.

As folhas são escritas pelo Claude Code instalado no seu computador, com a sua
assinatura, sem chave de API. Instale o [Claude Code](https://code.claude.com/docs/en/setup).
Se faltar o login, o Adaptbook abre o do próprio Claude Code no navegador e
continua o livro depois que você entrar. O uso conta nos limites
do plano. No limite, o Adaptbook guarda o que está pronto e tenta de novo a cada
30 minutos com a janela aberta. Sem o Claude Code, ele deixa os pedidos em
`04_adaptacao/pedidos` e importa sozinho as respostas que aparecerem em
`04_adaptacao/respostas`.

A sua parte é a revisão. Marque `aprovar` ou `refazer` na planilha de adaptações e,
se quiser, decida as atividades em dúvida na planilha da auditoria. Salve, feche o
Excel e clique em **Continuar livro**: as escolhas entram sozinhas e o PDF final é
montado de novo.

### Qualquer livro

O Adaptbook atende livros de espanhol, inglês, alemão, francês, italiano e
português, de qualquer editora ou formato. Antes da auditoria, o Claude lê uma
amostra de 20 a 60 páginas e aponta como aquele livro abre as atividades. O
Adaptbook mede se isso melhora a detecção e aplica o padrão ao livro todo. O
resultado fica em `02_mapa/perfil_livro.json`. A mesma leitura preenche o idioma
ensinado e o nível, enquanto você não editar o `config.yaml`.

Se a detecção ficar fraca, o resumo avisa. Sem o Claude Code, valem as regras
comuns, com o mesmo aviso. Livro com decisão ou folha pronta mantém a detecção
antiga. Os detalhes estão no [ADR-0017](docs/adr/0017-deteccao-que-aprende-com-o-livro.md).

### Etapas avulsas

**Etapas avulsas** mostra um botão por etapa, para refazer só uma delas.

**Só selecionar PDF** prepara o livro sem rodar nada. O Adaptbook criará `trabalho/<nome-do-livro>/`, com `config.yaml`, `manifesto.json` e as pastas das próximas etapas.

Antes de criar a pasta, o Adaptbook confere se o arquivo é mesmo um PDF, se abre sem senha e se tem páginas. O `manifesto.json` guarda o caminho do livro relativo à área e o SHA-256 do PDF. Você pode mover a pasta do livro junto com `trabalho/`. Se trocar o PDF por outro arquivo, as próximas etapas avisam e pedem uma nova área.

Em seguida, escolha **Gerar mapa de páginas**. O mapa roda em segundo plano: a barra mostra a página atual e **Cancelar** interrompe sem gravar arquivo pela metade. O resultado fica em
`02_mapa/mapa_paginas.json`, com texto posicionado, origem do texto, imagens e marcações
iniciais de unidades, atividades, transcrições e gabaritos. O PDF original não
é modificado.

Para páginas escaneadas, instale o Tesseract OCR 5.4.0 para Windows e os dados
de idioma `deu`, `eng`, `fra`, `ita`, `por` e `spa`. O OCR roda localmente; o
PDF não é enviado à internet. Consulte a [instalação oficial do Tesseract](https://github.com/tesseract-ocr/tessdoc/blob/main/Installation.md).

Com o mapa pronto, escolha **Auditar atividades**. A janela mostra quantas
atividades dependem de áudio, vídeo, link ou aplicativo, quantas precisam de
revisão e quantas já funcionam só com o PDF. **Abrir planilha da auditoria** abre
`03_auditoria/revisao.xlsx` no Excel para você conferir e decidir.

Depois da auditoria aparece o bloco **Adaptações**. **Adaptar atividades** pede a
chave da Anthropic na primeira vez (ela fica no Gerenciador de Credenciais do
Windows), mostra a estimativa de custo e só envia se você confirmar. A barra
mostra a atividade atual e **Cancelar** para antes da próxima; o que já ficou
pronto fica salvo. **Abrir prévia** mostra as folhas adaptadas, **Abrir planilha
de adaptações** abre a revisão, **Importar revisão** lê aprovar e refazer, e
**Refazer marcadas** reenvia só as marcadas, com a sua observação. Os botões de
revisão aparecem quando o arquivo deles existe.

Para continuar um livro depois de fechar o programa, escolha o livro em **Seus livros** ou use **Abrir livro iniciado** com a pasta do PDF, a `trabalho` ou a do livro. O seletor do Windows só mostra pastas, por isso a pasta do livro parece vazia nele. Selecionar de novo o mesmo PDF também reabre a área existente.

## Também pela linha de comando

```powershell
.\.venv\Scripts\adaptbook.exe init "C:\Livros\espanhol-a2.pdf"
.\.venv\Scripts\adaptbook.exe map "C:\Livros\trabalho\espanhol-a2"
.\.venv\Scripts\adaptbook.exe audit "C:\Livros\trabalho\espanhol-a2"
.\.venv\Scripts\adaptbook.exe review "C:\Livros\trabalho\espanhol-a2"
```

O `audit` lê o mapa e grava `03_auditoria/auditoria.json`, com cada atividade
marcada como `dependente`, `revisar` ou `resolvivel`, o recurso externo
detectado (áudio, vídeo, link ou aplicativo), a evidência na página e a
transcrição original, quando existe. Tudo roda localmente, sem modelo de
linguagem (ADR-0014). Mapas gerados antes desta versão precisam ser refeitos
com `map`. Páginas listadas em `paginas_gabarito` no `config.yaml` ficam de fora.

O `audit` também grava `03_auditoria/revisao.xlsx`. Na aba **Atividades**,
escolha a decisão de cada linha (`adaptar`, `manter` ou `ignorar`) e anote o que
quiser em `observacao`. Na aba **Icones**, diga o que cada ícone repetido indica
(`audio`, `video`, `link`, `app` ou `nenhum`): uma vez por livro basta. Salve,
feche o Excel e rode `review`. Ele grava as decisões em `revisao.json` e refaz a
auditoria com os rótulos de ícone. Rodar `audit` de novo preserva tudo que você
já decidiu.

O mapa e a auditoria procuram termos por idioma guardados em
`src/adaptbook/vocabulario.yaml`: títulos de unidade e atividade, páginas de
transcrição e gabarito, palavras de áudio, vídeo e aplicativo. Para um idioma
novo, copie um bloco do arquivo e traduza. Para um livro com termos próprios,
acrescente no `config.yaml` do livro e rode `map` e `audit` de novo:

```yaml
livro:
  idiomas_vocabulario: [fr]
  vocabulario_extra:
    atividade: [Práctica]
    audio: [réécoutez]
```

Alguns livros não dão título às atividades: elas abrem direto no comando, como
"Completa con la palabra correcta", em negrito ou em letra maior que o texto. Os
comandos ficam em `instrucao`. Eles abrem atividade quando a linha começa com
maiúscula e o livro tem mais instruções em destaque do que atividades com
título. Num livro com "Exercise 3", a instrução já está dentro da atividade.
Página lida por OCR fica de fora, porque o OCR não informa negrito.

Títulos de atividade sem número, como "¡A practicar!", entram em
`atividade_sem_numero` e só contam no começo da linha. Rodapé e cabeçalho que se
repetem em três páginas ou mais não viram unidade nem atividade. Link de mídia
que ficou só na versão online (H5P, `#audio-…`) conta como dependência; se ele
estiver fora de qualquer atividade, entra na aba **Recursos** da planilha, só
para consulta. Unidade conta na primeira vez que aparece abrindo uma linha, com
maiúscula, fora do sumário.

Livros reais ficam fora do repositório. Para conferir os números congelados de
um deles, aponte a variável para o PDF e rode o teste:

```powershell
$env:ADAPTBOOK_LIVRO_ESPANHOL = "C:\Livros\voy-en-camino.pdf"
.\.venv\Scripts\python.exe -m pytest tests/integration/test_real_books.py
```

Sem `idiomas_vocabulario`, o mapa procura os termos de todos os idiomas do
arquivo. Com a lista, procura só esses idiomas e o inglês, que aparece em muitos
enunciados. Isso corta falsos positivos de palavras de outras línguas.

### Adaptações com modelo (etapa 4)

```powershell
.\.venv\Scripts\adaptbook.exe chave gravar
.\.venv\Scripts\adaptbook.exe adapt "C:\Livros\trabalho\espanhol-a2" --estimar
.\.venv\Scripts\adaptbook.exe adapt "C:\Livros\trabalho\espanhol-a2"
.\.venv\Scripts\adaptbook.exe revisar-adaptacoes "C:\Livros\trabalho\espanhol-a2"
.\.venv\Scripts\adaptbook.exe adapt "C:\Livros\trabalho\espanhol-a2" --refazer
```

O `adapt` envia ao modelo só as atividades marcadas `adaptar` na revisão da
auditoria, mostra a estimativa de custo e pede confirmação. Ele para no
`teto_custo_usd` do `config.yaml`. No fim, grava `04_adaptacao/previa.html`, com
cada folha adaptada e o gabarito, e `04_adaptacao/revisao_adaptacoes.xlsx`. Na
coluna `decisao`, marque `aprovar` ou `refazer` e explique em
`observacao_pessoa`. Salve, feche o Excel e rode `revisar-adaptacoes`. Depois,
`adapt --refazer` envia só as marcadas, com a sua observação. Folha com
`revisao_obrigatoria` igual a `sim` tem conteúdo que não veio do livro.
`relatorio-adaptacoes` mostra chamadas, tokens, custo por folha e a situação de
cada atividade, sem texto do livro.

### Modo assinatura, sem chave de API

Quem não quer pagar a API pode usar uma sessão do Claude da própria assinatura:

```powershell
.\.venv\Scripts\adaptbook.exe exportar-pedidos "C:\Livros\trabalho\espanhol-a2"
.\.venv\Scripts\adaptbook.exe importar-respostas "C:\Livros\trabalho\espanhol-a2"
```

O `exportar-pedidos` grava em `04_adaptacao/pedidos/` um `LEIA-ME.md`, com as
regras e o esquema da folha, e um pedido por atividade. Abra uma sessão do
Claude com acesso à pasta do livro e peça para seguir o `LEIA-ME.md`. Cada folha
vai para `04_adaptacao/respostas/<id>.json`. O `importar-respostas` passa as
folhas pelo mesmo validador da API e grava prévia e planilha. Folha reprovada
mostra o motivo na planilha: corrija o JSON e importe de novo. O
`--refazer` funciona nos dois comandos, com a sua observação no pedido.
Na janela, o bloco **Adaptações** tem os botões **Exportar pedidos (sem chave)**,
que grava os pedidos e abre a pasta, e **Importar respostas**, que confere as
folhas e atualiza prévia e planilha. Nenhum dos dois pede chave.

### Livro adaptado (etapa 5)

```powershell
.\.venv\Scripts\adaptbook.exe montar-livro "C:\Livros\trabalho\espanhol-a2"
```

Grava `05_livro/<nome-do-livro>-adaptado.pdf`:

- As páginas originais entram inteiras e na ordem. Um aviso pequeno, em espaço
  livre da página, leva à versão adaptada.
- A folha adaptada vem logo depois da página da atividade, no mesmo tamanho, com
  linhas para responder à mão. O leitor de PDF mostra `12` e depois `12-A`.
- O gabarito das adaptações fica no fim, com links de ida e volta.
- Folha com conteúdo criado sai marcada como rascunho até você aprovar.

Antes de publicar, o Adaptbook reabre o PDF e confere se nenhuma página do livro
mudou ou sumiu. O `relatorio.json` da mesma pasta lista onde cada folha ficou e
quais atividades ficaram sem folha.

## Verificação do projeto

```powershell
.\bin\check.ps1
```

O comando verifica formatação, lint, tipos estritos, limites de código, testes, cobertura mínima de 80% e construção do pacote.

## Privacidade e custos

A seleção do livro e as primeiras etapas rodam localmente. O PDF nunca sai do computador. Duas etapas chamam o modelo: a leitura da amostra, pelo Claude Code com a sua assinatura, e a das folhas, pelo Claude Code ou pelo `adapt` com chave de API. O Claude Code recebe só o texto da amostra, das atividades e das páginas delas, sem ferramentas e sem acesso aos seus arquivos. O `adapt` envia o texto da atividade e da página, mostra a estimativa antes, respeita o teto de custo e lê a chave do Gerenciador de Credenciais do Windows (`adaptbook chave gravar`), nunca de arquivo versionado. O registro `logs/modelo.jsonl` guarda custo e tokens, sem texto do livro.

## Solução de problemas

Se a janela não abrir, confirme a instalação do Tkinter com:

```powershell
.\.venv\Scripts\python.exe -m tkinter
```

Se o mapa informar que o Tesseract não está disponível, confirme que o
executável está no `PATH` e que os seis dados de idioma estão instalados.

Consulte [a documentação de desenvolvimento](docs/contributing.md) para preparar o ambiente e contribuir.
