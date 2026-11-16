---
status: aceita
date: 2026-11-13
---

# GitHub Actions para a integração contínua e python-semantic-release para os releases

## Contexto e problema

As verificações rodavam só na máquina de quem contribui, nos hooks do pre-commit, que podem ser pulados; e cada versão, o registro de mudanças e a tag eram feitos à mão. Como conferir toda mudança antes de ela chegar à `main` e lançar as versões sem trabalho manual?

## Opções consideradas

- Integração contínua: GitHub Actions, GitLab CI/CD, CircleCI e Jenkins.
- Varredura de vulnerabilidades: Trivy, pip-audit e `uv audit`.
- Releases: python-semantic-release, release-please e o `cz bump` do commitizen.

## Decisão

GitHub Actions, onde o repositório já está, com os mesmos comandos da máquina: os hooks do pre-commit e a receita `just test`, numa matriz com o Python 3.12, 3.13 e 3.14. O Trivy varre as dependências de execução no `uv.lock` e barra as vulnerabilidades altas e críticas com correção publicada; a mesma ferramenta vai varrer a imagem e a infraestrutura. Toda segunda-feira, a varredura roda também sozinha, porque uma vulnerabilidade nova aparece mesmo sem nenhum pull request; o botão "Run workflow" roda a integração contínua inteira à mão. O python-semantic-release calcula a versão pelas mensagens dos commits, atualiza o `pyproject.toml`, o `uv.lock` e o registro de mudanças, cria a tag e o GitHub Release. A `main` é protegida por um *ruleset* que exige o pull request e a verificação "Integração contínua"; a única exceção é a chave de implantação usada pelo release, que empurra o commit da versão e a tag.

### Consequências

- Bom: nenhuma mudança chega à `main` sem passar pelas mesmas verificações, em todas as versões do Python aceitas.
- Bom: as versões e o registro de mudanças seguem as mensagens dos commits, sem esquecimentos.
- Ruim: a base de vulnerabilidades muda todo dia, e uma dependência sem mudança pode barrar a integração contínua; a saída é atualizá-la ou registrar a exceção, com o motivo.
- Ruim: a chave de implantação é um segredo a mais, que precisa ser trocado se vazar.
