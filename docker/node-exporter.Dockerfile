# A imagem do node_exporter: a oficial, com os coletores que o projeto usa. Mede
# a VM da observabilidade, na produção: a memória, a CPU e o disco. Construída
# a partir da raiz do repositório:
#   docker build -f docker/node-exporter.Dockerfile -t pet-adoption-node-exporter .

# a imagem oficial, fixada pelo digest: prom/node-exporter:v1.13.1
FROM prom/node-exporter:v1.13.1@sha256:7296504d4ada44b7d7ab4431e27e9f9900d8488f8d55842f4b12ae2704e16dfe

# o usuário sem privilégios da imagem oficial, dito aqui, como no Prometheus
USER nobody

# só os coletores do painel e do alerta; o sistema da máquina, montado em /host
# só para leitura, no lugar do sistema do container
CMD ["--path.rootfs=/host", \
     "--collector.disable-defaults", \
     "--collector.cpu", \
     "--collector.meminfo", \
     "--collector.filesystem"]
