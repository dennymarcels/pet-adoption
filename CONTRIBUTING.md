# Como contribuir

## Preparando o ambiente

Siga a seção "Instalação" do [README](README.md).

## Organização do repositório

- `src/pet_adoption/`: o pacote, onde ficam as regras e os cálculos.
- `notebooks/`: o notebook de prova de conceito, que deu origem ao projeto.
- `data/raw/`: a base original, que nunca é alterada.
- `tests/`: os testes automatizados.
- `docs/adr/`: os registros de decisões de arquitetura.

## Regras

- Nomes de pacotes, módulos, funções, variáveis, pastas e arquivos em inglês; documentação, comentários e mensagens em português.
- Toda decisão de arquitetura nova ganha um registro em `docs/adr/`, no formato MADR.
- Toda mudança que afeta quem usa o projeto entra no [registro de mudanças](CHANGELOG.md), na seção "Não lançado".
