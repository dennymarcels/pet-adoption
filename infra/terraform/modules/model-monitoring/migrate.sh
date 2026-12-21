#!/usr/bin/env bash
# A migração do banco das predições, que o Job roda na rede privada, onde o
# banco está: cria os 2 usuários, com as senhas dos segredos, e dá a cada um só
# o que ele precisa. A API grava com o predictions_writer, dono da tabela, que
# ela cria ao subir; o monitoramento lê com o predictions_reader, que só
# consulta. O Job entra com o usuário da migração, criado pelo Terraform. Pode
# rodar de novo: ele confere o que já existe e acerta as senhas.

# para no primeiro erro e numa variável não definida
set -euo pipefail

# a senha de um endereço postgresql+psycopg://usuario:senha@/...: as senhas do
# Terraform só têm letras e números
password() {
    local rest="${1#*://*:}"
    printf '%s' "${rest%%@*}"
}

psql "$ADMIN_URL" --quiet --set=ON_ERROR_STOP=1 \
    --set=writer_password="$(password "$WRITER_URL")" \
    --set=reader_password="$(password "$READER_URL")" <<'SQL'
-- só os avisos e os erros: rodado de novo, o que já existe não é notícia
SET client_min_messages = warning;

-- os usuários, se ainda não existem, e as senhas, sempre: uma senha nova nos
-- segredos chega ao banco na próxima execução
SELECT 'CREATE ROLE predictions_writer LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'predictions_writer') \gexec
SELECT 'CREATE ROLE predictions_reader LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'predictions_reader') \gexec
ALTER ROLE predictions_writer PASSWORD :'writer_password';
ALTER ROLE predictions_reader PASSWORD :'reader_password';

-- só os 2 entram no banco das predições, além dos usuários do papel
-- cloudsqlsuperuser, dono do banco (o da migração, o do MLflow e o do
-- Prefect): esses entram, mas não leem a tabela, que é da gravação
REVOKE ALL ON DATABASE predictions FROM PUBLIC;
GRANT CONNECT ON DATABASE predictions TO predictions_writer, predictions_reader;

-- a gravação cria a tabela; a leitura só consulta, também as tabelas que a
-- gravação criar depois (os privilégios padrão pedem a migração no papel dela)
GRANT USAGE, CREATE ON SCHEMA public TO predictions_writer;
GRANT USAGE ON SCHEMA public TO predictions_reader;
GRANT predictions_writer TO CURRENT_USER;
ALTER DEFAULT PRIVILEGES FOR ROLE predictions_writer IN SCHEMA public
    GRANT SELECT ON TABLES TO predictions_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO predictions_reader;
SQL
echo "Os usuários do banco das predições estão prontos."
