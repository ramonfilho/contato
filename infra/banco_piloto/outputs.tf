# Só nomes e endereços. Nenhuma senha nem URL com senha sai daqui.

output "endereco_do_banco" {
  description = "O endereço da instância compras-piloto, sem usuário e sem senha."
  value       = aws_db_instance.compras_piloto.address
}

output "funcoes" {
  description = "As duas funções que abrem o banco do piloto."
  value       = [aws_lambda_function.migracao.function_name, aws_lambda_function.banco.function_name]
}

output "grupos_de_seguranca" {
  description = "O grupo do banco e o grupo das funções."
  value       = { banco = aws_security_group.banco.id, funcoes = aws_security_group.funcoes.id }
}
