# Os testes de plano do staging, com o provedor do Google simulado: o staging
# usa a federação da produção e não tem os registros dela

mock_provider "google" {}

# o número do projeto da produção, que o Google dá, conhecido no plano
override_data {
  target = data.google_project.production
  values = {
    number = "123"
  }
}

variables {
  project_id            = "staging-de-teste"
  region                = "southamerica-east1"
  production_project_id = "producao-de-teste"
}

run "o_plano_e_o_da_producao" {
  command = plan

  assert {
    condition     = alltrue([for binding in google_project_iam_member.plan : binding.member == "serviceAccount:pet-adoption-tf-plan@producao-de-teste.iam.gserviceaccount.com"])
    error_message = "O plano do staging é feito pela conta do plano da produção, que só lê."
  }
}

run "o_apply_do_staging_nao_e_dono" {
  command = plan

  assert {
    condition = length(setintersection(
      toset([for binding in google_project_iam_member.apply : binding.role]),
      toset(["roles/owner", "roles/editor"]),
    )) == 0
    error_message = "A conta do apply do staging não tem o papel de dono nem o de editor."
  }

  assert {
    condition     = alltrue([for binding in google_project_iam_member.apply : binding.member == "serviceAccount:pet-adoption-tf-apply-staging@producao-de-teste.iam.gserviceaccount.com"])
    error_message = "Os papéis do apply no staging são só da conta do staging."
  }
}

run "o_staging_nao_tem_banco_nem_registros" {
  command = plan

  assert {
    condition     = !contains(module.project.services, "sqladmin.googleapis.com") && !contains(module.project.services, "artifactregistry.googleapis.com")
    error_message = "O staging usa os registros da produção e não tem banco."
  }
}
