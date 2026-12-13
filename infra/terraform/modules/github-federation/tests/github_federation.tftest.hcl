# Os testes de plano da federação de identidade, com o provedor do Google
# simulado: cada identidade com a condição dela

mock_provider "google" {}

# o nome do pool, que o Google dá na criação, conhecido já no plano
override_resource {
  target          = google_iam_workload_identity_pool.github
  override_during = plan
  values = {
    name = "projects/123/locations/global/workloadIdentityPools/github"
  }
}

variables {
  project_id        = "projeto-de-teste"
  github_repository = "usuario/pet-adoption"
  state_bucket      = "projeto-de-teste-tfstate"
}

run "so_os_tokens_do_repositorio_entram" {
  command = plan

  assert {
    condition     = google_iam_workload_identity_pool_provider.github.attribute_condition == "assertion.repository == 'usuario/pet-adoption'"
    error_message = "O provedor só aceita os tokens do repositório do projeto."
  }
}

run "cada_acesso_tem_a_sua_condicao" {
  command = plan

  assert {
    condition = strcontains(
      google_iam_workload_identity_pool_provider.github.attribute_mapping["attribute.access"],
      "assertion.workflow_ref.startsWith('usuario/pet-adoption/.github/workflows/terraform.yml@refs/heads/main') && assertion.sub.endsWith(':environment:infrastructure') ? 'apply'",
    )
    error_message = "O apply é só do workflow do Terraform, na main, no ambiente infrastructure."
  }

  assert {
    condition = strcontains(
      google_iam_workload_identity_pool_provider.github.attribute_mapping["attribute.access"],
      "assertion.workflow_ref.startsWith('usuario/pet-adoption/.github/workflows/terraform.yml@refs/heads/main') && assertion.sub.endsWith(':environment:staging') ? 'apply-staging'",
    )
    error_message = "O apply do staging é só do workflow do Terraform, na main, no ambiente staging."
  }

  assert {
    condition = strcontains(
      google_iam_workload_identity_pool_provider.github.attribute_mapping["attribute.access"],
      "assertion.workflow_ref.startsWith('usuario/pet-adoption/.github/workflows/deploy.yml@refs/tags/v') || assertion.workflow_ref.startsWith('usuario/pet-adoption/.github/workflows/deploy.yml@refs/heads/main') ? 'deploy'",
    )
    error_message = "O deploy é só do workflow Deploy, nas tags de versão e no botão, da main."
  }

  assert {
    condition     = endswith(google_iam_workload_identity_pool_provider.github.attribute_mapping["attribute.access"], ": 'none'")
    error_message = "Uma execução de outro workflow ou de outra branch não recebe acesso nenhum."
  }

  assert {
    condition     = endswith(output.deployer_principal, "/attribute.access/deploy")
    error_message = "Os papéis do deploy vão só para as execuções com o acesso deploy."
  }
}

run "as_contas_do_terraform_nao_sao_donas" {
  command = plan

  assert {
    condition = length(setintersection(
      toset([for binding in concat(values(google_project_iam_member.plan), values(google_project_iam_member.apply)) : binding.role]),
      toset(["roles/owner", "roles/editor"]),
    )) == 0
    error_message = "Nenhuma conta do Terraform tem o papel de dono nem o de editor."
  }

  assert {
    condition     = toset([for binding in google_project_iam_member.plan : binding.role]) == toset(["roles/viewer", "roles/iam.securityReviewer"])
    error_message = "A conta do plano só lê."
  }

  assert {
    condition     = google_storage_bucket_iam_member.plan_state.role == "roles/storage.objectViewer"
    error_message = "A conta do plano só lê o estado, sem gravar o bloqueio."
  }
}
