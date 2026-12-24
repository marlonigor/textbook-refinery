# ADR-0014 — Auditoria de dependências local, sem modelo

## Status

Aceito em 12/12/2026. Complementado pelo [ADR-0017](0017-deteccao-que-aprende-com-o-livro.md): no fluxo automático, o Claude lê uma amostra do livro antes da auditoria.

## Contexto

A etapa 3 precisa achar as atividades que dependem de áudio, vídeo, link ou aplicativo (RF-04 a RF-07). O ADR-0013 define como chamar um modelo com segurança, mas cada chamada custa dinheiro e envia trechos do livro para fora do computador. A maior parte das dependências deixa rastros que regras locais reconhecem: verbos de instrução ("Listen", "Escucha", "Écoutez"), números de faixa ("1.05", "Track 12"), endereços web e ícones repetidos.

## Decisão

1. **Detecção por regras locais.** A etapa 3 combina vocabulário de instrução nos seis idiomas do MVP, padrões de recurso (faixas, URLs, QR, nomes de aplicativo) e grupos de ícones repetidos. Nenhum trecho do livro sai do computador nesta etapa.
2. **Viés para recall.** Um sinal fraco gera o status `revisar`, não `resolvivel`. Um falso positivo custa uma linha na planilha; uma dependência perdida chega ao aluno.
3. **Revisão humana em XLSX.** A pessoa confirma as decisões numa planilha gerada com `openpyxl` (licença MIT). A planilha também rotula os grupos de ícones uma vez por livro. Texto vindo do livro que começa com `=`, `+`, `-` ou `@` é gravado como texto puro, para não virar fórmula.
4. **Contrato versionado.** O resultado fica em `03_auditoria/auditoria.json`, validado por modelos Pydantic com `extra="forbid"` em `adaptbook.audit.models`.

## Consequências

A etapa 3 tem custo zero por livro e roda sem chave de provedor. O ADR-0013 continua proposto e passa a valer na etapa 4 (adaptação). Livros escaneados chegam como uma imagem por página, então neles a detecção usa só o texto do OCR e as faixas; a planilha avisa que os ícones não foram analisados. Se o teste golden mostrar recall abaixo de 100% com regras, um novo ADR decide se o modelo entra como segunda opinião nos casos `revisar`.
