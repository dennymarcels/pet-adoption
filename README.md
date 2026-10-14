# pet-adoption

Estima, no momento em que um anúncio de adoção é publicado, a probabilidade de o pet ser adotado em até 30 dias.

O projeto parte de um notebook de prova de conceito (`notebooks/pet_adoption_poc.ipynb`) e está sendo transformado num pacote Python pronto para produção.

## Instalação

Requer Python 3.12 ou mais novo.

Clone este repositório e, na pasta dele, crie o ambiente e instale o projeto:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

## Execução

Abra o notebook `notebooks/pet_adoption_poc.ipynb` no VS Code, selecione o ambiente `.venv` como kernel e execute todas as células.

## Saiba mais

- [Registro de mudanças](CHANGELOG.md)
- [Como contribuir](CONTRIBUTING.md)
- [Decisões de arquitetura](docs/adr/)
- [Licença](LICENSE)
