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

## Marco 3 — auditoria de dependências

Um livro sintético gerado nos testes (`tests/synthetic_book.py`) traz atividades
nos seis idiomas do MVP, com dependências de áudio, vídeo, link e aplicativo,
atividades resolvíveis com o PDF e uma página de transcrições. Cada atividade
carrega a resposta esperada, que serve de verdade anotada para medir a detecção.

Os testes unitários validam o contrato de `auditoria.json`: chaves
desconhecidas, ids duplicados, atividade dependente sem evidência e transcrição
ligada a uma dependência que não é de áudio nem de vídeo são recusados. Os
testes golden medem recall e falsos positivos nos dois livros reais quando a
variável de ambiente aponta para eles.

