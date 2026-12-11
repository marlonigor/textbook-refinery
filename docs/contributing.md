# Desenvolvimento

## Preparar o ambiente

```powershell
.\bin\setup.ps1
```

## Dependências

As versões exatas, com hash, ficam em `requirements/dev.lock`. Depois de mudar `pyproject.toml`, gere o lockfile de novo:

```powershell
uv pip compile pyproject.toml --extra dev --universal --python-version 3.13 --generate-hashes -o requirements/dev.lock
```

## Verificar antes do commit

```powershell
.\bin\check.ps1
```

O script funciona a partir de qualquer pasta. No Linux, rode `xvfb-run -a pwsh ./bin/check.ps1`.

## Convenções

- Python 3.13, tipagem estrita e nomes de código em inglês.
- Mensagens, documentação e JSON em português do Brasil.
- Testes são escritos antes da implementação e não acessam rede.
- A camada de domínio não importa widgets nem bibliotecas de provedor de modelo.
- PDFs, áreas de trabalho, chaves e arquivos `.env` não entram no Git.
