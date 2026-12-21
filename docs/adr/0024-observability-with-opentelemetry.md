---
status: aceita
date: 2026-12-15
---

# A observabilidade da API com o OpenTelemetry, o Prometheus e o Grafana

## Contexto e problema

Os registros contam o que aconteceu em cada requisição (ADR 0006), mas não dizem, sem abri-los, se a API está saudável: quantas requisições ela atende, quanto elas demoram, quantas falham, quanto da memória e da CPU ela usa e o que o modelo está prevendo. Na nuvem, a API roda no Cloud Run, que escala de 0 a 2 instâncias, cada uma com o seu processo: quem coleta as métricas não sabe quantas instâncias existem nem onde elas estão. Como medir a API e o modelo, guardar as medidas, mostrá-las e avisar quando algo vai mal, igual na máquina e na nuvem?

## Opções consideradas

- A telemetria nativa do FastAPI, do OpenTelemetry, com as métricas enviadas ao receptor OTLP do Prometheus.
- O `prometheus-fastapi-instrumentator`, com o `/metrics` lido pelo Prometheus.
- O Google Cloud Monitoring, com as métricas que o Cloud Run já mede.
- Um serviço pago, como o Datadog.

## Decisão

O OpenTelemetry, o padrão aberto de instrumentação, com o Prometheus como destino. O FastAPI já traz a instrumentação dele (as métricas das requisições, nos nomes das convenções semânticas), e o mesmo código serve a qualquer destino que receba o protocolo OTLP. Cada processo envia as próprias métricas: o Prometheus não precisa achar as instâncias, o que no Cloud Run ele não consegue, e nada fica exposto num `/metrics` público. O `prometheus-fastapi-instrumentator` mediria o mesmo que a telemetria nativa, com uma segunda biblioteca, e pediria a leitura de cada instância; o Cloud Monitoring não mede o modelo sem um coletor e não roda na máquina; um serviço pago não roda na máquina.

O desenho:
- **As métricas das requisições pela telemetria nativa do FastAPI** (`FastAPI(telemetry=...)`), só elas: os rastros e os registros dela ficam desligados, porque os registros do projeto já levam o identificador da requisição (`X-Request-ID`) e o projeto não guarda rastros. As sondas de saúde ficam de fora, como já ficam fora da linha da requisição.
- **As métricas de domínio em `serving/metrics.py`,** pela API de métricas do OpenTelemetry: um histograma da probabilidade, com faixas de 0,1, e um contador das predições pela decisão, os 2 com a versão do modelo, que separa o canário da versão estável. O anúncio e o identificador da requisição nunca viram atributo, para que o número de séries não cresça com eles.
- **A saturação pelas métricas do processo,** pelo instrumentador oficial do OpenTelemetry (`opentelemetry-instrumentation-system-metrics`), no mesmo provedor, enquanto a API está de pé: só a memória residente e o tempo de CPU. As da máquina ficam de fora: no Cloud Run, a máquina é da plataforma, e a API não tem disco (o que ela grava fica na memória e já entra na medida). O instrumentador é um só por processo: ele é desfeito quando a API para, e cada aplicação dos testes mede para o seu provedor.
- **O provedor criado pela API,** com o SDK do OpenTelemetry e o exportador OTLP por HTTP, a partir do grupo `telemetry` da configuração do projeto: o endereço do receptor e o intervalo entre os envios. Sem o endereço, não há provedor, e nada é medido nem enviado. O recurso diz o nome do serviço, a versão do pacote e um identificador gerado por processo, que separa as instâncias. A configuração automática do FastAPI, pelas variáveis `OTEL_*`, ficou de fora: ela cria um provedor global, que só pode ser criado uma vez por processo, e deixaria o endereço fora das camadas validadas da configuração. As dependências vêm do extra `opentelemetry` do FastAPI, o oficial.
- **O Prometheus com o receptor OTLP ligado,** numa imagem própria (`docker/prometheus.Dockerfile`: a oficial, fixada pelo *digest*, com a configuração do projeto), no perfil `obs` do Compose, com as séries num volume e a retenção pelo tamanho. O `service.name` e o `service.instance.id` viram os rótulos `job` e `instance`, e a versão do pacote vira o rótulo `service_version`. O receptor não tem autenticação: fica só na rede do Compose e na porta de `127.0.0.1`.
- **O Grafana mostra o painel e avalia os alertas,** com a fonte de dados, o painel e as regras provisionados por arquivos, numa imagem própria (`docker/grafana.Dockerfile`), no mesmo perfil `obs`: o que está na interface é o que está no repositório. Os alertas são pelos sintomas (os erros 5xx e o p95 da latência), com 5 minutos de espera, e não disparam sem tráfego, porque a API do Cloud Run escala a zero. Ficam no Grafana, e não no Prometheus com o Alertmanager, para não ter um terceiro serviço; o canal dos avisos fica de fora do projeto, porque pede uma conta num serviço de mensagens.
- **A API do Compose envia sempre ao Prometheus,** pelo nome do serviço: sem o perfil `obs`, ela funciona igual, e o exportador registra um erro a cada envio que falha, sem atrasar as requisições.
- **Na produção, o Prometheus e o Grafana numa VM `e2-micro` da rede privada,** sem endereço público, com o Container-Optimized OS (o Docker já instalado, as atualizações do Google e a configuração pelo `cloud-init`), e não no Cloud Run: o Prometheus guarda as séries no disco e precisa ficar sempre ligado, o que no Cloud Run custaria uma instância inteira, sem o disco. A API sai para a rede privada só para os endereços internos e envia ao endereço interno fixo da VM; o firewall só abre o receptor para a sub-rede do Cloud Run, e o Grafana e o SSH para o IAP. Quem opera abre o Grafana pelo túnel do IAP, com o papel do túnel: nada fica na internet. As imagens levam o commit, e não a versão, como a infraestrutura; o deploy as grava nos metadados da VM e a reinicia só quando elas mudam. O staging não tem observabilidade.
- **A VM medida pelo node_exporter,** um terceiro container, na imagem oficial fixada pelo *digest*, só com os coletores da memória, da CPU e do disco, lendo o sistema da VM só para leitura; o Prometheus o lê pela rede dos containers, sem porta aberta na VM. O disco guarda as séries, o banco do Grafana e as imagens de cada deploy: um alerta avisa quando ele passa de 80%, antes de o Prometheus parar de gravar. No ambiente local, ele não existe, e o alvo fica fora do ar, sem outro efeito: a máquina de quem desenvolve não é a da produção.

### Consequências

- Bom: a API e o modelo são medidos pelo mesmo padrão, e o destino troca sem mudar o código.
- Bom: sem o receptor, como nos testes, a API funciona igual, sem enviar nada.
- Bom: cada instância envia as suas métricas, separadas pelo rótulo `instance`.
- Ruim: o envio é menos visível que a leitura do `/metrics`: para ver as métricas, é preciso consultar o Prometheus.
- Bom: o painel e os alertas mudam pelo pull request, revisados como o código.
- Ruim: as imagens do Prometheus e do Grafana são mais 2 a construir, varrer e atualizar.
- Ruim: o painel muda pela exportação do JSON, e não direto na interface.
- Ruim: a VM da produção custa todos os dias, mesmo sem tráfego, e é mais uma máquina a manter, ainda que o sistema se atualize sozinho.

## Atualização

Com o monitoramento do modelo (ADR 0025), o treino deixa de ter a revisão de uma pessoa e só roda quando o monitoramento pede: os fluxos passam a ser medidos como a API, pelo mesmo receptor, com o `job` `pet-adoption-pipelines`. Um fluxo é um processo em lote, que o Prometheus não teria como ler: cada execução envia, no fim, antes de o processo sair, o resultado, a duração, o pico da memória e, com sucesso, o horário do último sucesso; o treino, a proporção da quarentena e a promoção. O alerta do último sucesso fica no monitoramento, que roda toda semana: o treino pode passar semanas sem rodar, sem nada de errado. O pico da memória soma o processo do fluxo ao maior comando que ele rodou (`getrusage`), o teto do que a execução ocupou ao mesmo tempo, sem depender do container.
