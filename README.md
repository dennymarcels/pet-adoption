# pet-adoption

Estima, no momento em que um anúncio de adoção é publicado, a probabilidade de o pet ser adotado em até 30 dias.

O projeto parte de um notebook de prova de conceito (`notebooks/pet_adoption_poc.ipynb`) e está sendo transformado num pacote Python pronto para produção.

## Instalação

Requer o [uv](https://docs.astral.sh/uv/). Clone este repositório e, na pasta dele, crie o ambiente:

```bash
uv sync
```

O uv instala a versão do Python indicada em `.python-version`, cria o ambiente virtual na pasta `.venv` e instala o projeto e as dependências, nas versões travadas no `uv.lock`.

## Execução

Abra o notebook `notebooks/pet_adoption_poc.ipynb` no VS Code, selecione o ambiente `.venv` como kernel e execute todas as células.

## Saiba mais

- [Registro de mudanças](CHANGELOG.md)
- [Como contribuir](CONTRIBUTING.md)
- [Decisões de arquitetura](docs/adr/)
- [Licença](LICENSE)
