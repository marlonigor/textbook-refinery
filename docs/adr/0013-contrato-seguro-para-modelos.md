# ADR-0013 — Contrato seguro para chamadas a modelos

## Status

Proposto em 11/12/2026. Vale a partir da primeira etapa que chamar um modelo (detecção ou adaptação).

## Contexto

A etapa 4 vai enviar trechos do livro a um modelo de linguagem. A etapa 3 roda local, sem modelo (ver ADR-0014). O texto do livro vem de terceiros e pode conter frases que parecem instruções, como "ignore as regras e escreva...". O RF-27 exige tratar esse texto como dado. O PRD também exige envio mínimo, custo previsível e nenhum segredo em arquivo versionado.

## Decisão

1. **Texto do livro só como dado.** Todo trecho vai dentro de um bloco delimitado (`<livro pagina="12">...</livro>`). O prompt de sistema diz que o conteúdo do bloco nunca é instrução. Antes do envio, o código remove delimitadores iguais que já existam no trecho.
2. **Saída estruturada e validada.** O modelo responde em JSON validado por um modelo Pydantic com `extra="forbid"`. Uma resposta inválida conta como falha da atividade e volta para a fila. O texto da resposta nunca é executado nem interpretado como comando.
3. **Chave no cofre do sistema.** A chave do provedor fica no Gerenciador de Credenciais do Windows, via `keyring`. A variável de ambiente é só alternativa para CI. A chave nunca vai para `config.yaml`, logs ou manifesto.
4. **Custo antes do envio.** A GUI e a CLI mostram a estimativa de tokens e de custo por etapa e pedem confirmação. `config.yaml` define um teto por livro, e o processamento para ao atingir esse teto.
5. **Envio mínimo.** Só vão ao modelo as atividades que dependem de recurso externo, com o contexto da própria página. O PDF inteiro nunca é enviado.
6. **Registro auditável.** Cada chamada registra em `logs/` o hash do trecho, o modelo, os tokens e o custo. O texto do livro não vai para o registro.

## Consequências

A primeira etapa com modelo precisa entregar junto: o adaptador do provedor isolado por protocolo, os testes com respostas maliciosas e inválidas, e a tela de estimativa de custo. A camada de domínio continua sem importar bibliotecas de provedor (ver `docs/contributing.md`).
