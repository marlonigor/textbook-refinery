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


## Marco 4 — adaptações com modelo

Nenhum teste automático chama o modelo. Um modelo falso responde no lugar do
provedor, e o livro sintético da etapa 3 alimenta a rodada inteira.

Os testes unitários validam o contrato de `04_adaptacao/atividades/<id>.json`,
a seleção das atividades, os trechos enviados, a estimativa, o validador
(menção a áudio ou link, idioma do texto-base, troca de habilidade) e o
adaptador da Anthropic com cliente falso. Os testes de integração cobrem
`adapt --estimar`, a confirmação, o teto de custo, a queda do provedor, a nova
tentativa com o motivo da reprovação, o `--refazer` com a observação da pessoa,
a prévia, a planilha de revisão, `revisar-adaptacoes` e `relatorio-adaptacoes`.
Os testes da janela cobrem chave, confirmação, progresso, cancelamento e
revisão com o Tk real.

O teste golden `test_french_book_estimate_fits_default_ceiling` roda a
estimativa no livro de francês, sem custo, quando `ADAPTBOOK_LIVRO_FRANCES`
aponta para o PDF.

### Roteiro com o livro de francês (gasta créditos)

Rode no Windows, na pasta do livro que você já auditou. A rodada custa por
volta de US$ 0,08 por atividade com `claude-opus-5-5`.

1. `adaptbook chave gravar` e depois `adaptbook chave testar PASTA`.
2. `adaptbook adapt PASTA --estimar`. Anote quantas atividades vão e a estimativa.
3. Para uma ou duas atividades de áudio, cole o texto que você tiver em
   `04_adaptacao/transcricoes/<id>.txt`. As outras saem com texto criado.
4. `adaptbook adapt PASTA` (ou **Adaptar atividades** na janela) e confirme.
5. Abra `04_adaptacao/previa.html` e confira em cada folha:
   - o selo "Material adaptado" e a frase da troca de habilidade;
   - nenhuma menção a áudio, faixa, vídeo, QR ou site no enunciado;
   - texto-base e itens em francês, no nível da unidade;
   - o gabarito cobre todos os itens;
   - folha com texto criado traz a marca de revisão obrigatória.
6. Na planilha `revisao_adaptacoes.xlsx`, marque `aprovar` ou `refazer` com uma
   observação. Rode `revisar-adaptacoes` e depois `adapt --refazer`.
7. Rode `adaptbook relatorio-adaptacoes PASTA` e cole a saída na conversa. Os
   números vão para a seção "Números reais" do ADR-0015.

Critérios para fechar o marco: custo real dentro da estimativa (até o pior
caso), pelo menos 80% das folhas aprovadas na primeira rodada e nenhuma folha
com menção a recurso externo.

## Marco 5 — livro final

Os testes montam o livro sintético inteiro e conferem ordem, texto de cada página
original, lugar das folhas, links, marcadores, rascunho, relatório e gabarito.
Cobrem também página girada, cortada e em escala grande, cancelamento, PDF aberto
em outro programa e conferência reprovada, que mantém o livro anterior.

Com livro real, rode `montar-livro` numa cópia da área e confira: o total de
páginas originais, o aviso sem cobrir texto, a folha certa depois da página certa
e o gabarito no fim.
