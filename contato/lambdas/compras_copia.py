"""A Lambda carga-mapa-compras-copia: a cópia noturna dos contratos e das compras do cliente, FORA da rede privada (18/12/2026).

Entrada: o relógio das 03:00 de Brasília chama com qualquer evento (o conteúdo é ignorado).
O que acontece: a função do banco do piloto e a da captação ficam as duas na rede privada e uma não alcança a outra
(endpoint de VPC e NAT são recurso pago). Esta função não tem rede privada e não abre banco nenhum. Ela lê da
contato-venda-banco, em páginas pequenas, a operação contratos.ler_do_cliente (só leitura), e manda tudo o que leu à
carga-mapa-compras-banco, na operação contratos_do_cliente.gravar, que grava só o que mudou. A cidade e o nome das duas funções vêm de
instancias/compras.toml ([cliente], [captacao] e [piloto]), e os CNPJs dos órgãos vêm do banco do piloto (orgaos_do_cliente.listar). O papel dela só pode chamar
essas duas funções. Desde 20/12/2026 (item 0.1.14) ela copia também as compras dos órgãos da lista (contato/compras_da_copia.py), lidas
da mesma lista da captação, e o leitor de compras do portal federal deixou de ter relógio. Se a leitura passar do tempo ou o pedido não couber no limite de uma Lambda, nada é gravado e a noite
seguinte tenta de novo.
Saída: {"ok": true, "op": "copiar", "resultado": {as contagens da rodada}}. Quando falha, a função levanta o erro (a invocação
fica marcada como falha no CloudWatch), com o motivo sem segredo.
"""
from __future__ import annotations

import os
import sys

from contato import compras_contratos
from contato.lambdas import falha, ok

INSTANCIA = "compras"


def handler(evento: object = None, contexto: object = None) -> dict:
    try:
        os.environ.setdefault("CONTATO_INSTANCIA", INSTANCIA)
        return ok("copiar", compras_contratos.rotina(INSTANCIA))
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem segredo
        resposta = falha("copiar", erro)
        print(f"[compras-copia] {resposta['erro']}", file=sys.stderr, flush=True)
        raise RuntimeError(resposta["erro"]) from None
