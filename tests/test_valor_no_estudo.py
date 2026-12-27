"""O valor em reais no estudo técnico: a conta com preço público, a previsão do plano anual, o lugar pronto sem valor nenhum, e o preço que chega depois de o estudo pronto."""
from contato import valor_preliminar as valor
from tests.test_redator_na_nuvem import caso, certo  # noqa: F401
from tests.test_redator_na_nuvem import banco, quem  # noqa: F401
from tests.test_compra_em_andamento import SENHA, abrir, ate, banco, certo, escolher, piloto, quem  # noqa: F401, F811

COM = {"unitario": 10.5, "total": 1050.0, "precos": 4, "publicos": 3, "respostas": 1, "antigos": 1, "menor": 9.0, "maior": 12.0, "de": "2026-02-01", "ate": "2026-11-30", "compras": [],
       "fontes": ["do Tribunal de Contas de Minas Gerais"], "motivo": ""}
SEM = {**COM, "unitario": None, "total": None, "precos": 0, "publicos": 0, "respostas": 0, "antigos": 0, "menor": None, "maior": None, "de": None, "ate": None, "fontes": []}
LINHA = {"numero": 12, "ano": 2026, "classe": "SERVIÇOS DE EVENTOS", "secretaria": "Secretaria Municipal de Esportes", "valor": 80000.0, "confirmado": True}


def compra(*itens, linha=None):
    todos = all(i["total"] for i in itens)
    return {"titulo": "compra", "secretaria": "esportes", "secretaria_nome": "Secretaria Municipal de Esportes", "pedido": {"linha_do_plano": linha or {}},
            "itens": [{"texto": f"item {n}", "quantidade": 100, "unidade": "unidade"} for n, _ in enumerate(itens, 1)],
            "preliminar": {"feita_em": "2026-12-27", "itens": list(itens), "faltam": 0, "total": sum(i["total"] for i in itens) if todos else None}}


def test_com_preco_publico_a_conta_fecha_e_a_origem_aparece():
    c = compra(COM, COM)
    t = valor.texto(c)
    assert "é de R$ 2.100,00" in t and "3 preços de compras públicas concluídas e 1 resposta de empresas" in t and "Tribunal de Contas" in t and "previsão" not in t
    assert valor.quadro(c)["linhas"][-1] == ["Total", "", "", "R$ 2.100,00", ""] and valor.origem(c)[0]["trecho"] == "R$ 2.100,00"


def test_sem_preco_publico_vale_o_plano_dito_como_previsao_e_o_valor_sai_de_tres_empresas():
    c = compra({**SEM, "motivo": "O preço da corrida depende do percurso"}, linha=LINHA)
    t = valor.texto(c)
    assert "R$ 80.000,00" in t and "é uma previsão" in t and "linha 12 do plano" in t and "pelo menos três empresas" in t and "depende do percurso" in t
    assert "Ninguém confirmou" in valor.origem(compra(SEM, linha={**LINHA, "confirmado": False, "ano": valor.regras_por_tipo.data_do_documento(c).year}))[0]["porque"]


def test_sem_preco_e_sem_plano_nenhum_numero_e_inventado_e_o_lugar_fica_pronto():
    c = compra(SEM)
    assert "R$" not in valor.texto(c) and "pelo menos três empresas" in valor.texto(c) and valor.quadro(c) is None and valor.origem(c) == []          # sem preço nenhum não há tabela, para nenhum campo ficar em aberto


def _parte(caso):  # noqa: F811
    return next(p for p in certo("documento.ler", **caso.compra)["partes"] if p["chave"] == "valor_estimado")


def test_o_preco_que_chega_depois_troca_so_a_parte_do_valor(caso):  # noqa: F811
    assert caso.rodar()["situacao"] == "pronto"
    antes, outras = _parte(caso), {o: x[0] for o, x in caso.conteudos().items()}
    assert "R$" not in antes["texto"] or "previsão" in antes["texto"]
    dela = {k: caso.compra[k] for k in ("usuario_id", "processo_id")}
    for i in certo("precos.a_preparar", **dela)["itens"]:
        certo("precos.guardar", **dela, item_id=i["item_id"], sem_comparacao="O preço depende do tamanho deste serviço.")
    agora = _parte(caso)
    assert agora["id"] != antes["id"] and "depende do tamanho deste serviço" in agora["texto"]
    assert {o for o, x in caso.conteudos().items() if x[0] != outras[o]} == {agora["ordem"]}


def test_o_usuario_do_ar_abre_a_pagina_complete_o_pedido(quem):  # noqa: F811
    """A leitura do cadastro valia só dentro de uma transação, e com o usuário restrito a página recusava a prefeitura (contato/secretaria_do_plano.py)."""
    assert "pedido" in certo("complemento.ler", usuario_id=quem["saude"], processo_id=abrir(quem["saude"]))
