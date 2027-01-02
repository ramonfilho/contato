"""O par de tests/test_campos_limpos.py, com os formulários que a secretaria encontra: o estudo escrito, a justificativa, a divisão em tamanhos e a compra do outro órgão.

Entrada: as telas sobre o banco de teste, com a pessoa da Saúde. Saída: as mesmas chamadas ao banco com os valores limpos e com a marca que não aparece na tela."""
from tests.test_campos_limpos import BASE, _confere_os_envios, _todos, con  # noqa: F401 - con é o banco de teste, que o pytest entrega pelo nome


def test_a_marca_invisivel_nos_formularios_da_secretaria_nao_muda_o_que_vai_ao_banco(con, monkeypatch):  # noqa: F811
    com_chamada, operacoes = _confere_os_envios(_todos(con, monkeypatch)[2:])
    assert com_chamada >= {f"{BASE}/{r}" for r in ("pedido", "busca", "fornecedores", "compras-parecidas")}
    assert operacoes >= {"pedido.encaixar", "pedido.abrir", "compras_para_escolher.escolher"}
