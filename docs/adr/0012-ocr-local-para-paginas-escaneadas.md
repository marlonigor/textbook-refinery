# ADR-0012 — OCR local para páginas escaneadas

## Status

Aceito em 30/11/2026.

## Contexto

O mapa de páginas precisa extrair palavras e coordenadas tanto de PDFs digitais
quanto de páginas escaneadas. O requisito de processamento local impede enviar
livros a serviços de OCR remotos, e o MVP atende alemão, inglês, francês,
italiano, português e espanhol.

## Decisão

Usar Tesseract OCR 5.4.0 instalado localmente, com os dados `deu`, `eng`,
`fra`, `ita`, `por` e `spa` de `tessdata_fast`, fixados no commit
`87416418657359cb625c412a48b6e1d6d41c29bd`. O Adaptbook prioriza os modelos
por usuário em `%LOCALAPPDATA%\Adaptbook\tessdata`, porque a instalação do
motor em `Program Files` não é gravável sem elevação. O diretório do sistema
continua como fallback quando o local não existe.

O Adaptbook renderiza somente a página sem camada de texto com `pypdfium2`,
executa o binário com limite de 60 segundos e converte a saída TSV em
coordenadas PDF. A opção nativa `tessedit_create_tsv=1` é usada em vez de um
arquivo de configuração, pois ela continua válida quando os modelos ficam na
pasta local.

O código chama o executável diretamente, em vez de adicionar uma abstração
Python adicional. Isso mantém o motor isolado por protocolo próprio, expõe uma
mensagem acionável quando o pré-requisito não existe e evita dependência que não
é necessária no pacote.

## Consequências

O mapa usa texto nativo sempre que disponível e recorre a OCR apenas no
fallback. A instalação do motor e dos idiomas é um pré-requisito local; caso
falte, a interface e a CLI informam o binário e a versão esperados. Todo PDF e
arquivo temporário permanece no computador da pessoa usuária.
