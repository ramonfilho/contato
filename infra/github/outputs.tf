output "papel_arn" {
  description = "O ARN do papel, que vai na variável AWS_PAPEL_PUBLICACAO do repositório no GitHub."
  value       = aws_iam_role.github.arn
}

output "balde_estado" {
  description = "O bucket do estado, que entra no terraform init das duas pastas."
  value       = aws_s3_bucket.estado.bucket
}

output "politicas" {
  description = "As três políticas do papel."
  value       = [for p in aws_iam_policy.github : p.arn]
}
