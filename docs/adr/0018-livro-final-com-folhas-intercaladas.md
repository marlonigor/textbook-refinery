# ADR-0018 — Livro final com folhas intercaladas

## Status

Aceito em 24/12/2026.

## Contexto

O app parava nas folhas soltas. A pessoa pediu que o livro adaptado entregue "as atividades ja existentes junto com as mudadas". O PRD já previa inserir folhas sem mexer no layout original (modo A) e gabarito das adaptações no fim.

## Decisão

1. **Nada sai do livro.** O PDF final nasce como cópia do original, com marcadores e links. Toda página original entra na ordem. A atividade adaptada não apaga a original.
2. **Folha logo depois da página.** Cada folha repete o tamanho da página do livro. O rótulo de página vira `12-A`, então o sumário impresso continua valendo.
3. **Aviso em espaço livre.** O mapa diz onde há texto e figura, e o aviso procura um lugar vazio perto da atividade. Página lotada ou girada fica sem aviso. O conteúdo original não é reescrito: o aviso entra como conteúdo adicional.
4. **Rascunho visível.** Folha com conteúdo criado sai marcada até a pessoa aprovar. O livro não espera a revisão: ele é montado de novo depois dela.
5. **Conferência antes de publicar.** O PDF é gravado ao lado, reaberto e comparado página a página. Só então substitui o anterior.
6. **Desenho com reportlab.** O pypdf monta, mas não diagrama texto. O `reportlab` tem licença BSD, compatível com o ADR-0002. A fonte DejaVu Sans Condensed vai no pacote, porque cobre os seis idiomas, o alfabeto fonético e setas, e dá o mesmo resultado no Windows e no CI.

## Consequências

O livro cresce uma página ou mais por atividade adaptada. O pacote ganha 1,3 MB de fonte. Substituir a atividade dentro da página original (modo B) continua fora de escopo.
