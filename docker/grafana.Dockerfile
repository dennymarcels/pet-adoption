# A imagem do Grafana: a oficial, com o provisionamento do projeto (a fonte de
# dados, o painel e os alertas). A mesma imagem roda no ambiente local e na
# produção. Construída a partir da raiz do repositório:
#   docker build -f docker/grafana.Dockerfile -t pet-adoption-grafana .

# a imagem oficial, fixada pelo digest: grafana/grafana:13.4.0
FROM grafana/grafana:13.4.0@sha256:0dcf4655bb133fe9f477dadc16c89b28d3da234b4598221ea693c391ac0d68b2

# a data do dia, passada pelo CI e pelo deploy, como na imagem da API: a camada
# seguinte é refeita uma vez por dia, e as correções de segurança do Alpine
# publicadas depois da imagem base entram no mesmo dia
ARG APT_DATE
USER root
RUN apk upgrade --no-cache

COPY monitoring/grafana/provisioning/ /etc/grafana/provisioning/
COPY monitoring/grafana/dashboards/ /etc/grafana/dashboards/

# sem enviar dados de uso nem procurar versões novas, como o MLflow e o Prefect,
# e sem baixar plugins ao subir: os que o projeto usa vêm na imagem, e a VM da
# produção não acessa a internet
ENV GF_ANALYTICS_REPORTING_ENABLED=false \
    GF_ANALYTICS_CHECK_FOR_UPDATES=false \
    GF_ANALYTICS_CHECK_FOR_PLUGIN_UPDATES=false \
    GF_PLUGINS_PREINSTALL_DISABLED=true

# o usuário sem privilégios da imagem oficial, dito aqui: o processo e a
# varredura do Trivy não dependem do que a imagem base define
USER grafana
