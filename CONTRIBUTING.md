# Como contribuir

## Preparando o ambiente

Siga a seção "Instalação" do [README](README.md) e, em seguida, instale os hooks de pré-commit, que verificam cada commit antes de ele ser criado e rodam os testes rápidos antes de cada push:

```bash
uv run pre-commit install
```

## Organização do repositório

- `src/pet_adoption/`: o pacote, onde ficam as regras e os cálculos.
- `notebooks/`: o notebook de prova de conceito, que deu origem ao projeto.
- `data/raw/`: a base original, que nunca é alterada.
- `tests/`: os testes automatizados.
- `docs/adr/`: os registros de decisões de arquitetura.

## Fluxo de trabalho

O projeto segue o fluxo de trabalho GitHub Flow:

1. Crie uma branch a partir da `main` atualizada, com o tipo de mudança como prefixo. Os tipos são os mesmos das mensagens de commit: `feat`, `fix`, `docs`, `test`, `refactor`, `style`, `perf`, `build`, `ci` e `chore`; o significado de cada um está na [configuração convencional do commitlint](https://github.com/conventional-changelog/commitlint/tree/master/%40commitlint/config-conventional). Exemplos: `feat/train-command`, `fix/fee-limit`.
2. Faça os commits na branch, com mensagens no padrão [Conventional Commits](https://www.conventionalcommits.org/pt-br/v1.0.0/): `tipo(escopo opcional): descrição`. Exemplos: `feat(cli): adiciona o comando de treino`, `fix(data): corrige o limite da taxa de adoção`.
3. Envie a branch e abra um pull request para a `main`, preenchendo o template.
4. Depois da revisão, o pull request é integrado por squash, e a branch é apagada.

A branch `main` é protegida: nenhuma mudança entra nela sem um pull request.

## Regras

- Nomes de pacotes, módulos, funções, variáveis, pastas e arquivos em inglês; documentação, comentários e mensagens em português.
- Toda decisão de arquitetura nova ganha um registro em `docs/adr/`, no formato MADR.
- Toda mudança que afeta quem usa o projeto entra no [registro de mudanças](CHANGELOG.md), na seção "Não lançado".
- Todo código novo vem com testes. A cobertura do pacote não pode cair: quando ela subir, suba o limite `fail_under`, no `pyproject.toml`, para logo abaixo dela.
