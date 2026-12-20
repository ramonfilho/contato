"""As duas operações da leitura diária pelo modelo da nuvem na função do banco (13/12/2026): a fila dos pares sem
resposta e a gravação das respostas do modelo (contato/classificacao_do_contrato.py). O banco é o Postgres de teste, e
nenhum modelo é chamado."""
from __future__ import annotations

import pytest

from contato import classificacao_do_contrato as classificacao
from contato import criterio_da_classificacao as criterio
from contato import db, publicacao
from contato.lambdas import banco
from contato.publicacao import PedidoInvalido

AGORA = "2026-12-13T12:00:00-03:00"
OUVIDORIA = "Licença de software de ouvidoria"


def chave(numero: int) -> str:
    return f"11111111000111-2-{numero:06d}/2026"


def pub(numero: int, etapa: str = "contrato", objeto: str = OUVIDORIA, **campos) -> dict:
    return {"fonte": "pncp", "chave_origem": chave(numero), "etapa": etapa, "objeto": objeto,
            "cnpj_orgao": "11111111000111", "orgao": "PREFEITURA DE EXEMPLOPOLIS", **campos}


def resposta(numero: int, par: dict, **troca) -> dict:
    base = {"fonte": "pncp", "chave_origem": chave(numero), "produto": par["produto"], "termo": par["termo"],
            "categoria": "licenca", "duvida": False, "motivo": "licença do sistema"}
    base.update(troca)
    return base


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("venda", novo_banco_url())
    yield conexao
    conexao.close()


def _linha(con, numero: int) -> dict:
    return dict(con.execute(
        "SELECT classificacao, em_duvida, motivo, classificada_por, versao_do_criterio, origem "
        "FROM classificacao_do_contrato_potencial WHERE chave_origem = %s", (chave(numero),)).fetchone())


def test_as_duas_operacoes_estao_na_lista_fechada_da_funcao_do_banco():
    assert {"classificacoes.sem_resposta", "classificacoes.gravar_do_modelo"} <= set(banco.OPERACOES)


def test_a_fila_traz_o_par_achado_pelo_termo_com_o_criterio_e_some_com_ele_depois_da_resposta(con):
    publicacao.gravar(con, [pub(1, objeto=OUVIDORIA + " " + "x" * 600), pub(2, objeto="Aquisição de merenda escolar")])
    fila = classificacao.sem_resposta(con, agora=AGORA)
    assert fila["versao_do_criterio"] == criterio.VERSAO and fila["criterio"] == criterio.TEXTO
    assert fila["sem_resposta"] == {"pares": 1, "publicacoes": 1} and fila["proxima"] is None
    (par,) = fila["pares"]
    assert par["chave_origem"] == chave(1) and par["produto"] == "ouvidoria" and par["etapa"] == "contrato"
    assert par["orgao"] == "PREFEITURA DE EXEMPLOPOLIS" and par["nome_do_produto"] and par["termo"]
    assert len(par["objeto"]) == classificacao.OBJETO_PARA_O_MODELO == 400
    gravado = classificacao.gravar_do_modelo(con, criterio.VERSAO, [resposta(1, par)], agora=AGORA)
    assert gravado == {"gravadas": 1, "em_duvida": 0, "ja_tinham_resposta": 0, "sem_publicacao": 0,
                       "versao_do_criterio": criterio.VERSAO}
    assert _linha(con, 1) == {"classificacao": "produto_nosso", "em_duvida": 0, "motivo": "licença do sistema",
                              "classificada_por": classificacao.QUEM_E_O_MODELO_DA_NUVEM,
                              "versao_do_criterio": criterio.VERSAO, "origem": "modelo_da_nuvem"}
    # O par que já tem resposta com a versão vigente nunca volta para a fila.
    depois = classificacao.sem_resposta(con, agora=AGORA)
    assert depois["pares"] == [] and depois["sem_resposta"]["pares"] == 0


def test_a_fila_anda_pelo_cursor_uma_pagina_por_vez(con):
    publicacao.gravar(con, [pub(1), pub(2), pub(3)])
    primeira = classificacao.sem_resposta(con, limite=2, agora=AGORA)
    assert [p["chave_origem"] for p in primeira["pares"]] == [chave(1), chave(2)]
    assert primeira["sem_resposta"]["pares"] == 3 and primeira["proxima"] == ["pncp", chave(2), "ouvidoria"]
    segunda = classificacao.sem_resposta(con, depois_de=primeira["proxima"], limite=2, agora=AGORA)
    assert [p["chave_origem"] for p in segunda["pares"]] == [chave(3)]
    assert segunda["proxima"] is None and "sem_resposta" not in segunda
    for errado in ({"limite": 0}, {"limite": 501}, {"limite": True}, {"depois_de": "pncp"}, {"depois_de": ["a", "b"]}):
        with pytest.raises(PedidoInvalido):
            classificacao.sem_resposta(con, agora=AGORA, **errado)


def test_a_compra_em_andamento_entra_na_fila_com_o_parametro_ligado_e_a_encerrada_fica_fora(con):
    publicacao.gravar(con, [pub(1, etapa="compra", encerra_em="2026-12-20T18:00:00-03:00"),
                            pub(2, etapa="compra", encerra_em="2026-12-01T18:00:00-03:00"), pub(3)])
    assert criterio.LE_A_COMPRA_EM_ANDAMENTO is True
    fila = classificacao.sem_resposta(con, agora=AGORA)
    assert fila["le_a_compra_em_andamento"] is True
    assert [(p["chave_origem"], p["etapa"]) for p in fila["pares"]] == [(chave(1), "compra"), (chave(3), "contrato")]
    so_contrato = classificacao.sem_resposta(con, agora=AGORA, com_compra=False)
    assert [p["chave_origem"] for p in so_contrato["pares"]] == [chave(3)]


def test_o_credenciamento_e_o_concurso_em_andamento_nao_vao_ao_modelo_e_o_pregao_continua_indo(con):
    """Item 0.1.16 (Decisão 37): as duas modalidades que o leitor de hora em hora passou a gravar ficam fora da venda,
    e por isso não gastam chamada do modelo da nuvem."""
    aberta = "2026-12-20T18:00:00-03:00"
    publicacao.gravar(con, [pub(1, etapa="compra", modalidade=12, encerra_em=aberta),
                            pub(2, etapa="compra", modalidade=3, encerra_em=aberta),
                            pub(3, etapa="compra", modalidade=6, encerra_em=aberta),
                            pub(4, etapa="compra", encerra_em=aberta)])  # sem modalidade conhecida, como as antigas
    fila = classificacao.sem_resposta(con, agora=AGORA)
    assert criterio.MODALIDADES_FORA_DA_VENDA == (12, 3)
    assert [p["chave_origem"] for p in fila["pares"]] == [chave(3), chave(4)]


def test_o_que_o_modelo_nao_decide_entra_como_duvida(con):
    publicacao.gravar(con, [pub(1), pub(2), pub(3)])
    pares = {p["chave_origem"]: p for p in classificacao.sem_resposta(con, agora=AGORA)["pares"]}
    gravado = classificacao.gravar_do_modelo(con, criterio.VERSAO, [
        resposta(1, pares[chave(1)], categoria=None, duvida=True, motivo="resposta fora do formato: não sei"),
        resposta(2, pares[chave(2)], categoria="modulo", duvida=True, motivo="pode ser pacote"),
        resposta(3, pares[chave(3)], categoria="curso", duvida=False, motivo=None),
    ], agora=AGORA)
    assert gravado["gravadas"] == 3 and gravado["em_duvida"] == 2
    sem_decisao = _linha(con, 1)
    assert sem_decisao["em_duvida"] == 1 and sem_decisao["classificacao"] == classificacao.CLASSIFICACAO_SEM_DECISAO
    assert sem_decisao["motivo"].startswith(classificacao.MOTIVO_SEM_DECISAO)
    assert (_linha(con, 2)["classificacao"], _linha(con, 2)["em_duvida"]) == ("modulo", 1)
    # O curso fora do treinamento de IA cai em fora pela régua do critério (decisão 980).
    assert (_linha(con, 3)["classificacao"], _linha(con, 3)["em_duvida"]) == ("fora", 0)
    # A dúvida gravada já é resposta com a versão vigente: o modelo não lê de novo, e uma pessoa resolve.
    assert classificacao.sem_resposta(con, agora=AGORA)["pares"] == []


def test_o_modelo_nunca_regrava_o_par_que_ja_tem_resposta_com_a_mesma_versao(con):
    publicacao.gravar(con, [pub(1)])
    (par,) = classificacao.sem_resposta(con, agora=AGORA)["pares"]
    classificacao.gravar(con, [{
        "fonte": "pncp", "chave_origem": chave(1), "produto": par["produto"], "termo": par["termo"],
        "classificacao": "modulo", "em_duvida": False, "motivo": "resolvido por uma pessoa",
        "classificada_por": "pessoa-modelo-forte", "versao_do_criterio": criterio.VERSAO,
        "origem": "pessoa_com_modelo_forte"}], agora=AGORA)
    gravado = classificacao.gravar_do_modelo(con, criterio.VERSAO, [
        resposta(1, par), resposta(999, par)], agora=AGORA)
    assert gravado["gravadas"] == 0 and gravado["ja_tinham_resposta"] == 1 and gravado["sem_publicacao"] == 1
    assert _linha(con, 1)["classificacao"] == "modulo" and _linha(con, 1)["origem"] == "pessoa_com_modelo_forte"


def test_a_resposta_de_pessoa_nunca_e_relida_nem_regravada_quando_a_versao_do_criterio_muda(con, monkeypatch):
    """O par 1 tem resposta de pessoa com modelo forte e o par 2 tem resposta do modelo da nuvem, os dois na versão
    de hoje. Com a versão nova do critério, só o par 2 volta para a fila e só ele é regravado."""
    publicacao.gravar(con, [pub(1), pub(2)])
    pares = {p["chave_origem"]: p for p in classificacao.sem_resposta(con, agora=AGORA)["pares"]}
    antiga = criterio.VERSAO
    da_pessoa = {
        "fonte": "pncp", "chave_origem": chave(1), "produto": pares[chave(1)]["produto"],
        "termo": pares[chave(1)]["termo"], "classificacao": "modulo", "em_duvida": False,
        "motivo": "resolvido por uma pessoa", "classificada_por": "pessoa-modelo-forte",
        "versao_do_criterio": antiga, "origem": classificacao.ORIGEM_DA_PESSOA_COM_MODELO_FORTE}
    classificacao.gravar(con, [da_pessoa], agora=AGORA)
    classificacao.gravar_do_modelo(con, antiga, [resposta(2, pares[chave(2)], categoria="modulo")], agora=AGORA)
    assert classificacao.sem_resposta(con, agora=AGORA)["pares"] == []
    antes = _linha(con, 1)

    nova = "2027-01-15"
    assert nova != antiga
    monkeypatch.setitem(criterio.TEXTOS, nova, criterio.TEXTO)
    monkeypatch.setattr(criterio, "VERSAO", nova)
    fila = classificacao.sem_resposta(con, agora=AGORA)
    assert fila["versao_do_criterio"] == nova
    assert [p["chave_origem"] for p in fila["pares"]] == [chave(2)]           # a resposta de pessoa não volta para a fila
    assert fila["sem_resposta"] == {"pares": 1, "publicacoes": 1}
    # Mesmo se a resposta do modelo para o par da pessoa chegar por engano, a gravação não toca na linha dela.
    gravado = classificacao.gravar_do_modelo(con, nova, [
        resposta(1, pares[chave(1)]), resposta(2, pares[chave(2)])], agora="2027-01-15T12:00:00-03:00")
    assert gravado["gravadas"] == 1 and gravado["ja_tinham_resposta"] == 1
    assert _linha(con, 1) == antes and antes["origem"] == "pessoa_com_modelo_forte"
    assert antes["versao_do_criterio"] == antiga and antes["classificacao"] == "modulo"
    do_modelo = _linha(con, 2)
    assert (do_modelo["versao_do_criterio"], do_modelo["classificacao"], do_modelo["origem"]) == (
        nova, "produto_nosso", "modelo_da_nuvem")


@pytest.mark.parametrize("errado", [
    {"categoria": "talvez"}, {"duvida": 1}, {"motivo": 7}, {"produto": "R"}, {"termo": " "}, {"a_mais": 1}])
def test_a_resposta_fora_da_regra_recusa_o_pedido_sem_gravar_nada(con, errado):
    publicacao.gravar(con, [pub(1), pub(2)])
    pares = {p["chave_origem"]: p for p in classificacao.sem_resposta(con, agora=AGORA)["pares"]}
    with pytest.raises(PedidoInvalido):
        classificacao.gravar_do_modelo(con, criterio.VERSAO, [
            resposta(1, pares[chave(1)]), resposta(2, pares[chave(2)], **errado)], agora=AGORA)
    assert con.execute("SELECT COUNT(*) FROM classificacao_do_contrato_potencial").fetchone()[0] == 0


def test_a_versao_desconhecida_e_a_lista_vazia_sao_recusadas(con):
    for versao, respostas in (("2020-01-01", [{}]), (None, [{}]), (criterio.VERSAO, []), (criterio.VERSAO, "x")):
        with pytest.raises(PedidoInvalido):
            classificacao.gravar_do_modelo(con, versao, respostas)


def test_as_operacoes_da_funcao_do_banco_recusam_campo_a_mais_e_fazem_o_pedido_certo(con):
    publicacao.gravar(con, [pub(1)])
    with pytest.raises(banco.EventoInvalido):
        banco.executar(con, "classificacoes.sem_resposta", {"limite": 10, "com_compra": False})
    with pytest.raises(banco.EventoInvalido):
        banco.executar(con, "classificacoes.gravar_do_modelo", {"respostas": []})
    fila = banco.executar(con, "classificacoes.sem_resposta", {"limite": 10})
    (par,) = fila["pares"]
    gravado = banco.executar(con, "classificacoes.gravar_do_modelo", {
        "versao_do_criterio": fila["versao_do_criterio"], "respostas": [resposta(1, par)]})
    assert gravado["gravadas"] == 1 and _linha(con, 1)["origem"] == classificacao.ORIGEM_DO_MODELO_DA_NUVEM
