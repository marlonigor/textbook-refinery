# Plano de testes

## Comando único

`bin/check.ps1` executa formatação, lint, tipagem, limites de código, testes, cobertura e construção do pacote.

## Pirâmide

| Camada | Objetivo |
| --- | --- |
| Unitária | Configuração, nomes de pasta, validações e mensagens. |
| Integração | CLI e interface usando a mesma regra de criação de área de trabalho. |
| Sintética | PDFs pequenos gerados para detecção, OCR, segmentação e ligação de transcrições. |
| Golden | Dois livros reais mantidos fora do Git, ativados por variável de ambiente. |
| Manual | Acrobat Reader, Chrome e mesa digitalizadora indicada pela pessoa usuária. |

## Marco 1 — fatia inicial

Os testes confirmam que um PDF com caminho contendo espaços cria `config.yaml` e `manifesto.json`, que a entrada não é modificada, que destino existente é recusado sem sobrescrita e que a interface apresenta sucesso ou erro adequadamente.

## Marco 2 — mapa de páginas

Os testes sintéticos confirmam a extração de palavras e coordenadas da camada
nativa, o fallback de OCR por TSV, a conversão de pixels para pontos PDF e a
classificação inicial de unidades, atividades, transcrições e gabaritos. Os
testes de integração confirmam o comando `adaptbook map`, e a interface mostra
o progresso por página e a conclusão da etapa.

## Marco 3 — segmentação de unidades e atividades

Os testes sintéticos confirmam que palavras viram linhas e colunas distantes se
separam, que unidades e atividades terminam no próximo título de mesmo nível ou
superior e que menções no meio da frase, cabeçalhos corridos pequenos e títulos
repetidos não criam segmentos. Os testes do gerador confirmam o esquema versão 2,
a leitura dos limiares em `config.yaml` e o erro acionável para valor inválido.
Os limiares padrão ainda não foram calibrados com livros reais; isso depende do
conjunto golden.
