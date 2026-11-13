output "balde" {
  description = "O bucket do arquivo bruto, do cursor e dos fluxos."
  value       = aws_s3_bucket.dados.bucket
}

output "repositorios" {
  description = "Para onde o docker push manda cada imagem."
  value       = { for nome, repo in aws_ecr_repository.imagem : nome => repo.repository_url }
}

output "barramento" {
  description = "O barramento onde o alerta da tarefa 16 pendura o alvo dele na regra compra-aberta."
  value       = aws_cloudwatch_event_bus.captacao.arn
}

output "ritmo_do_laco" {
  description = "A expressão do relógio do laço do PNCP."
  value       = local.ritmo
}

output "job_receita" {
  description = "O job do Glue que filtra a Receita, chamado pelo contêiner da varredura."
  value       = aws_glue_job.receita.name
}
