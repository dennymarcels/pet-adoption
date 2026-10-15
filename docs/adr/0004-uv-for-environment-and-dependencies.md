---
status: aceita
date: 2026-10-14
---

# uv para o ambiente e as dependências

## Contexto e problema

As dependências do projeto estavam num `requirements.txt`, sem as versões das dependências indiretas e sem a versão do Python. O ambiente não podia ser recriado igual em outra máquina. Como declarar as dependências, travar as versões e criar o ambiente?

## Opções consideradas

- `pip` e `venv`, com o pip-tools para gerar um arquivo de requisitos travado.
- Poetry.
- PDM.
- uv.

## Decisão

uv. Uma ferramenta só cobre o ambiente virtual, a resolução e a trava das dependências e a versão do Python, seguindo os padrões oficiais: as dependências ficam no `pyproject.toml` (PEP 621), as de desenvolvimento num grupo (PEP 735), e as versões exatas, no `uv.lock`.

### Consequências

- Bom: `uv sync` recria o mesmo ambiente em qualquer máquina, inclusive com a versão do Python.
- Bom: o `pyproject.toml` continua legível por outras ferramentas.
- Ruim: quem trabalha no projeto precisa instalar o uv.
