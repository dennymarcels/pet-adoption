---
status: aceita
date: 2026-10-14
---

# Python 3.12 como versão mínima

## Contexto e problema

O projeto precisa declarar com quais versões do Python funciona. Qual é a versão mínima?

## Opções consideradas

- Python 3.11.
- Python 3.12.
- Python 3.13 ou mais nova.

## Decisão

Python 3.12, declarado em `requires-python = ">=3.12"`. É a versão em que o notebook foi desenvolvido e validado, e a que vem no Ubuntu 24.04, o sistema usado no desenvolvimento.

### Consequências

- Bom: o ambiente de desenvolvimento não precisa de outro Python além do sistema.
- Ruim: quem usa uma versão mais antiga precisa instalar o Python 3.12.
