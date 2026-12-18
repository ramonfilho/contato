# Os três tetos de permissão (permissions boundary: o limite que a AWS confere por cima de qualquer política) e a
# aplicação desta pasta pela publicação, desde a PR de 11/12/2026.
#
# Entrada: os três arquivos da pasta tetos/, com o número da conta e a região preenchidos aqui.
# O que acontece: cada arquivo vira uma política com nome captacao-teto-*. O papel do GitHub recebe o teto da
# publicação, o usuário dos agentes recebe o teto dos agentes, e os papéis carga-mapa-* recebem o teto dos serviços
# no carga_mapa/terraform. A permissão que vale é sempre a que está na política E no teto.
# Saída: a publicação passa a aplicar esta pasta e a mudar a própria política e a dos agentes por PR, sem conseguir
# sair do teto. Quem muda um teto é só o administrador: o teto da publicação nega a escrita em captacao-teto-*, e a
# PR que mexer num arquivo de tetos/ para na publicação com acesso negado, de propósito.
#
# O que cada teto deixa e o que cada um veda está no README.md desta pasta, seção "Os tetos".

locals {
  tetos = {
    publicacao = "captacao-teto-da-publicacao"
    servicos   = "captacao-teto-dos-servicos"
    agentes    = "captacao-teto-dos-agentes"
  }
}

resource "aws_iam_policy" "teto" {
  for_each    = local.tetos
  name        = each.value
  description = "Teto de permissoes (permissions boundary) da captacao: ${each.key}"
  policy      = templatefile("${path.module}/tetos/${each.key}.json.tftpl", { conta = local.conta, rc = local.rc, regiao = var.regiao })

  lifecycle {
    prevent_destroy = true
  }
}

# O usuário dos agentes nasceu fora deste Terraform em 06/11/2026. Ele entra no estado por importação, e daqui só sai
# o teto: nome, caminho e etiquetas ficam como estão na conta.
import {
  to = aws_iam_user.agentes
  id = var.usuario_agentes
}

resource "aws_iam_user" "agentes" {
  name                 = var.usuario_agentes
  permissions_boundary = aws_iam_policy.teto["agentes"].arn

  lifecycle {
    prevent_destroy = true
    ignore_changes  = [path, tags, tags_all, force_destroy]
  }
}
