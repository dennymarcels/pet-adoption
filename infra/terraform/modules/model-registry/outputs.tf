output "mlflow_url" {
  description = "O endereço do servidor do MLflow."
  value       = google_cloud_run_v2_service.mlflow.uri
}

output "sql_instance" {
  description = "O nome da instância do Cloud SQL, que o orquestrador também usa."
  value       = google_sql_database_instance.this.name
}

output "sql_connection" {
  description = "O nome da conexão do Cloud SQL, para o socket dos serviços."
  value       = google_sql_database_instance.this.connection_name
}

output "api_password_secret" {
  description = "O segredo da senha da API no MLflow, que a conta da API lê."
  value       = google_secret_manager_secret.this["mlflow-api-password"].id
}
