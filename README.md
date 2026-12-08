# Adaptbook

O Adaptbook transforma um textbook em PDF em um material de estudo que não depende de áudio, vídeo, links ou aplicativos externos. Ele é feito para quem imprime o livro ou escreve em uma mesa digitalizadora e quer resolver tudo apenas com o PDF final.

A primeira entrega cria uma área de trabalho segura para cada livro. O PDF original continua intacto e os próximos resultados serão gravados na pasta `trabalho/` ao lado dele.

## Início rápido

Pré-requisito: Python 3.13 no Windows.

```powershell
.\bin\setup.ps1
.\.venv\Scripts\adaptbook.exe gui
```

Na janela, selecione o PDF do livro. O Adaptbook criará `trabalho/<nome-do-livro>/`, com `config.yaml`, `manifesto.json` e as pastas das próximas etapas.

Em seguida, escolha **Gerar mapa de páginas**. O resultado fica em
`02_mapa/mapa_paginas.json`, com texto posicionado, origem do texto e marcações
iniciais de unidades, atividades, transcrições e gabaritos. O PDF original não
é modificado.

O mapa também lista em `segmentos` onde cada unidade e cada atividade começa e
termina (página e posição vertical), mesmo quando atravessam várias páginas. Um
título só conta quando abre a linha, como "Unidad 2" ou "Exercise 4", e é
grande o bastante em relação ao texto comum. Se o seu livro usa títulos menores
ou maiores, ajuste `razao_titulo_unidade` e `razao_titulo_atividade` na seção
`segmentacao` do `config.yaml` e gere o mapa de novo.

Para páginas escaneadas, instale o Tesseract OCR 5.4.0 para Windows e os dados
de idioma `deu`, `eng`, `fra`, `ita`, `por` e `spa`. O OCR roda localmente; o
PDF não é enviado à internet. Consulte a [instalação oficial do Tesseract](https://github.com/tesseract-ocr/tessdoc/blob/main/Installation.md).

## Também pela linha de comando

```powershell
.\.venv\Scripts\adaptbook.exe init "C:\Livros\espanhol-a2.pdf"
.\.venv\Scripts\adaptbook.exe map "C:\Livros\trabalho\espanhol-a2"
```

## Verificação do projeto

```powershell
.\bin\check.ps1
```

O comando verifica formatação, lint, tipos estritos, limites de código, testes, cobertura mínima de 80% e construção do pacote.

## Privacidade e custos

A seleção do livro e as primeiras etapas rodam localmente. Nenhum PDF é enviado para a internet nesta entrega. Chamadas a modelos, quando forem adicionadas, exigirão configuração explícita, mostrarão estimativa de custo e usarão chave de ambiente, nunca arquivo versionado.

## Solução de problemas

Se a janela não abrir, confirme a instalação do Tkinter com:

```powershell
.\.venv\Scripts\python.exe -m tkinter
```

Se o mapa informar que o Tesseract não está disponível, confirme que o
executável está no `PATH` e que os seis dados de idioma estão instalados.

Consulte [a documentação de desenvolvimento](docs/contributing.md) para preparar o ambiente e contribuir.
