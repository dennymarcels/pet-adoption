# A imagem do Prometheus: a oficial, com a configuração do projeto. A mesma
# imagem roda no ambiente local e na produção. Construída a partir da raiz do
# repositório:
#   docker build -f docker/prometheus.Dockerfile -t pet-adoption-prometheus .

# a imagem oficial, fixada pelo digest: prom/prometheus:v3.17.0
FROM prom/prometheus:v3.17.0@sha256:a6f2ddb4d32d78318cb4b13444db5bc15121785be19b74599ae1067a9a20761c

COPY monitoring/prometheus/prometheus.yml /etc/prometheus/prometheus.yml

# o usuário sem privilégios da imagem oficial, dito aqui: o processo e a
# varredura do Trivy não dependem do que a imagem base define
USER nobody

# os argumentos da imagem oficial e mais 2: o receptor OTLP, desligado por
# padrão, e a retenção pelo tamanho, além dos 15 dias padrão, para o disco não
# encher
CMD ["--config.file=/etc/prometheus/prometheus.yml", \
     "--storage.tsdb.path=/prometheus", \
     "--storage.tsdb.retention.size=1GB", \
     "--web.enable-otlp-receiver"]
