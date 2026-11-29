---
status: aceita
date: 2026-11-26
---

# O Gerador de Anúncios com Streamlit, como cliente da API

## Contexto e problema

O modelo em produção responde a outros sistemas pela API (ADR 0015), mas quem anuncia um pet para adoção não programa: não manda um JSON nem lê uma probabilidade. Como dar a essa pessoa um formulário que devolva o anúncio pronto e a chance de adoção rápida, com uma orientação, sem duplicar o modelo, o contrato nem a validação da API, e sem que a interface passe a depender das bibliotecas do modelo?

## Opções consideradas

- Uma página com o Streamlit, que chama a API.
- Uma página com o Gradio, que chama a API.
- Um painel com o Dash.
- Um painel com o Panel.
- Uma página em JavaScript, que chama a API do navegador.

## Decisão

Uma página com o Streamlit, que chama a API por HTTP. O Streamlit monta formulários e painéis em Python, com o menor volume de código: o script é executado de cima a baixo a cada interação, com o formulário, o cache e um testador oficial (`AppTest`). O Gradio monta a interface das entradas e saídas de uma função, o que serve a uma demonstração, mas não a um formulário com o texto gerado e as mensagens; o Dash e o Panel pedem mais código para o mesmo formulário (os *callbacks*, os componentes); uma página em JavaScript traria outra linguagem e outra cadeia de ferramentas ao projeto, além do CORS na API.

O desenho:
- **A interface é um cliente da API, como qualquer outro:** ela chama a rota `/v1/predict` de um servidor em execução, e não a função do pacote. O que a página mostra passou pelo contrato, pela validação e pelos registros da API.
- **A separação garantida pelas dependências:** a interface fica em `app/`, fora do pacote, com o grupo de dependências `ui` (PEP 735), que não instala o projeto: com `uv run --only-group ui`, o scikit-learn, o MLflow e o pacote não estão no ambiente. Um extra do pacote não serviria, porque só acrescenta dependências às do pacote. O `app/ruff.toml` proíbe a importação do `pet_adoption`, do `sklearn` e do `mlflow` em `app/`.
- **O formulário vem do contrato:** as opções das categorias e os limites dos números são lidos da documentação OpenAPI da API (`/openapi.json`). A validação fica só na API: um anúncio recusado volta ao formulário com o motivo dela.
- **A descrição é a que a pessoa escreve:** ela segue para a API, como num cadastro real. O modelo de texto (Jinja, em `configs/listing_template.j2`) gera o anúncio para publicar, com os dados e a descrição, mas não vai para o modelo de ML, que aprendeu com descrições curtas e é sensível ao tamanho delas.
- **O limiar da orientação é uma decisão de produto:** a partir de 0,5, "Está ótimo!"; abaixo, "Pode melhorar!". Ele fica na configuração (`configs/listing_generator.yaml`), com a URL da API e o tempo limite das chamadas.
- **Um identificador por envio:** a interface gera o `X-Request-ID` e o manda à API; o mesmo valor aparece nos registros das duas e na página.

### Consequências

- Bom: quem anuncia usa o modelo sem o código, pelo navegador.
- Bom: uma categoria nova no contrato aparece no formulário sem mudar a interface.
- Bom: a interface e a API sobem, escalam e são publicadas cada uma por si.
- Ruim: a interface precisa da API no ar, e a API, do servidor do MLflow: 3 processos no desenvolvimento.
- Ruim: a configuração e os registros da interface repetem, em poucas linhas, os do pacote, que ela não pode importar.
