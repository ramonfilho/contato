"""A página Complete o pedido no banco de teste, do pedido aberto até o documento de formalização da demanda, com o modelo de mentira (27/12/2026)."""
from __future__ import annotations

import html
import json
import re
from datetime import date, timedelta
from decimal import Decimal

import pytest

from contato import acesso_do_piloto, banco_do_piloto, complemento_do_pedido, db, orcamento_da_prefeitura, plano_anual, plano_pdf, secretaria_do_plano, tela_do_complemento
from contato import tela_do_piloto as tela
from tests import medidas_de_mentira
from tests.test_pedido_pelo_catalogo import (  # noqa: F401 - con e fonte são as peças de teste de lá
    CHAVES,
    abre,
    con,
    fonte,
    sessao_de,
    tok,
    tratar,
)

HOJE = date.fromisoformat(db.agora_iso()[:10])
DO_PLANO = (HOJE + timedelta(days=40)).isoformat()
NA_TELA = (HOJE + timedelta(days=40)).strftime("%d/%m/%Y")          # a data se escreve aqui como 31/12/2026, em qualquer navegador


@pytest.fixture
def saude(fonte):  # noqa: F811
    return sessao_de(fonte, "saude")


@pytest.fixture
def pedido(con, fonte, saude):  # noqa: F811
    """O número do pedido já aberto."""
    semear_plano(con)
    r = abre(fonte, saude, [("papel sulfite a4", "20")], escolhas={1: "material:1001"})
    assert r["statusCode"] == 303 and "/completar?processo=" in r["headers"]["location"]
    return re.search(r"processo=(\d+)", r["headers"]["location"]).group(1)


def semear_plano(con) -> None:
    """Um plano de duas linhas da saúde: a 7 é do grupo do papel no Catálogo Federal, e a 8, de outro assunto."""
    with db.escrever(con):
        con.execute("INSERT INTO plano_anual_de_contratacoes (id_pca, cnpj_orgao, ano, total_de_itens, valor_total, lido_em, conferido_em) VALUES ('p', '18715508000131', %s, 2, 30000, %s, %s)",
                    (HOJE.year, db.agora_iso(), db.agora_iso()))
        for n, classe, valor in ((7, "GRUPO", 12000), (8, "TECIDOS", 18000)):
            con.execute("INSERT INTO item_do_plano_anual (id_pca, numero_item, cnpj_orgao, ano, unidade_requisitante, descricao, classe_nome, valor_total, data_desejada, lido_em) "
                        "VALUES ('p', %s, '18715508000131', %s, 'SAÚDE', %s, %s, %s, %s, %s)", (n, HOJE.year, classe, classe, valor, DO_PLANO, db.agora_iso()))
            con.execute("INSERT INTO secretaria_do_item_do_plano (id_pca, numero_item, secretaria_id, nome_lido, origem, como, calculada_em) "
                        "VALUES ('p', %s, (SELECT id FROM secretaria WHERE slug = 'saude'), 'SAÚDE', 'portal', 'portal', %s)", (n, db.agora_iso()))


def _campos(corpo: str) -> dict[str, str]:
    """O que o navegador mandaria se a pessoa só apertasse Confirmar."""
    campos = {m.group(1): html.unescape(m.group(2)) for m in re.finditer(r'<input[^>]*? name="([^"]+)" type="(?:text|date)" value="([^"]*)"', corpo)}
    campos |= {m.group(1): html.unescape(m.group(2)) for m in re.finditer(r'<textarea[^>]*? name="([^"]+)"[^>]*>([^<]*)</textarea>', corpo)}
    campos |= {m.group(1): html.unescape(m.group(2)) for m in re.finditer(r'name="([a-z]+)" type="radio" value="([^"]*)" checked', corpo)}
    for nome, opcoes in re.findall(r'<select id="[^"]+" name="([^"]+)">(.*?)</select>', corpo):
        campos[nome] = html.unescape((re.search(r'value="([^"]*)" selected', opcoes) or re.search(r'value="([^"]*)"', opcoes)).group(1))
    return campos | ({"prazo_uteis": "1"} if 'name="prazo_uteis" type="checkbox" value="1" checked' in corpo else {})


def test_do_pedido_aberto_ao_documento_da_demanda_em_um_clique(con, fonte, saude, pedido, monkeypatch):  # noqa: F811
    ditas = {}

    def modelo(perguntas):
        ditas.update(perguntas)
        return {"plano": "ASSUNTOS: 2, 1\nSERVEM: 2", "motivo": "A secretaria precisa de papel para imprimir receitas e prontuários. Sem ele, o atendimento volta a ser escrito à mão."}
    monkeypatch.setattr(tela, "perguntar_ao_modelo", modelo)
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert "Linha 7: Grupo" in corpo and f'value="{NA_TELA}"' in corpo and 'type="date"' not in corpo and "para manter os serviços" in corpo
    trocado = tratar(fonte, "/completar", "POST", {"token": tok(saude), "processo": pedido, "acao": "modelo"}, sessao=saude)["body"]
    assert set(ditas) == {"plano", "dotacao", "motivo"} and all(set(p) == {"sistema", "texto", "modelo", "esforco"} for p in ditas.values())
    assert ditas["plano"]["modelo"] == tela_do_complemento.MODELOS["plano"] and "2 Tecidos" in ditas["plano"]["sistema"]
    assert re.search(r'value="8" checked', trocado) and "imprimir receitas" in trocado

    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert "data-perguntar" in corpo                    # a dotação ficou sem resposta, e só ela volta a ser perguntada
    campos = _campos(corpo) | {"token": tok(saude), "processo": pedido, "acao": "confirmar", "endereco": "Rua Dois, 225", "dotacao": "outra", "dotacao_outra": "1131.10.301.0016.2110.33903000"}
    recusa = tratar(fonte, "/completar", "POST", campos | {"data": "01/01/2020"}, sessao=saude)
    assert 'value="01/01/2020"' in recusa["body"] and 'value="31/02/2099"' in tratar(fonte, "/completar", "POST", campos | {"data": "31/02/2099"}, sessao=saude)["body"]
    antes = tratar(fonte, "/documento", consulta=f"processo={pedido}&tipo=pedido", sessao=saude)["body"]      # a linha 8 é só sugestão, e o papel não diz que a compra está nela
    assert "em que esta compra está" not in antes and "R$ 18.000,00" not in antes and "A compra está na linha" not in antes and "A linha sugerida pelo sistema" in antes
    assert all(falta in re.sub(r"<[^>]+>", "", antes) for falta in complemento_do_pedido.CONFIRMAR.values() if falta != "confirmar os tamanhos")
    assert recusa["statusCode"] == 400 and "já passou" in recusa["body"] and "imprimir receitas" in recusa["body"]
    r = tratar(fonte, "/completar", "POST", campos, sessao=saude)
    assert r["statusCode"] == 303, re.findall(r'message-title">([^<]*)', r["body"])

    papel = tratar(fonte, "/documento", consulta=f"processo={pedido}&tipo=pedido", sessao=saude)["body"]
    for frase in ("Documento de formalização da demanda", "A secretaria precisa de papel para imprimir receitas", "prevê R$ 18.000,00 para a linha 8", "A prioridade é média.",
                  "Esta compra não depende de outro pedido.", "Rua Dois, 225", "1131.10.301.0016.2110.33903000", "A contratação precisa estar pronta até"):
        assert frase in papel, frase
    lido = re.sub(r"<[^>]+>", " ", papel).lower().split("documento de formalização")[1].split("modelo dos documentos")[0]
    assert not re.search(r"confirmar (a|o|os) |não confirmou|sugerida", lido) and "a confirmar pela ccoaf antes da reserva" in lido
    assert "o cargo e a matrícula, na tela Usuários" in papel       # quem assina ainda não tem cargo no cadastro, e o papel mostra


def test_a_portaria_do_cadastro_chega_ao_papel_e_a_quem_elabora(con, fonte, saude, pedido):  # noqa: F811
    quem = con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    central = con.execute("SELECT id FROM usuario WHERE email = 'central@teste.invalid'").fetchone()["id"]
    assert fonte.identificar_usuario(central, quem, "Agente administrativo", "1234-5", "Portaria 12/2026") == {"mudou": True}
    papel = tratar(fonte, "/documento", consulta=f"processo={pedido}&tipo=pedido", sessao=saude)["body"]
    assert "saude de teste, Agente administrativo, matrícula 1234-5, Portaria 12/2026" in papel
    assert "[FALTA" not in papel or "confirmar o motivo" in papel
    lida = fonte.compra(quem, int(pedido))
    assert lida["quem_elabora"]["edital"] == {"nome": "saude de teste", "cargo": "Agente administrativo", "matricula": "1234-5", "portaria": "Portaria 12/2026"}
    assert "Portaria 12/2026" in tratar(fonte, "/usuarios", sessao=saude)["body"] or lida["pessoas"][str(quem)]["portaria"] == "Portaria 12/2026"


def test_o_motivo_do_modelo_com_numero_inventado_nao_entra():
    itens = [{"texto": "papel a4", "descricao": None, "quantidade": 20, "unidade": "resma"}]
    assert complemento_do_pedido.motivo_do_modelo("A secretaria precisa de papel para imprimir 5.000 receitas por mês.", itens) is None
    assert complemento_do_pedido.motivo_do_modelo("A secretaria precisa de papel para imprimir receitas.\n\nO pedido parece cortado.", itens) is None
    assert complemento_do_pedido.motivo_do_modelo("A secretaria precisa de papel nas receitas — e sem ele para; tudo à mão.", itens) == "A secretaria precisa de papel nas receitas, e sem ele para, tudo à mão."


def test_a_quantidade_e_dita_no_plural():
    assert [complemento_do_pedido.quantos(*x) for x in ((Decimal("40"), None), (Decimal("12.0"), "mês"), (1, "caixa"), (Decimal("3.5"), "kg"), (200, "resma"))] == [
        "40 unidades", "12 meses", "1 caixa", "3,5 kg", "200 resmas"]


def test_a_data_sai_do_plano_e_a_que_passou_vira_90_dias():
    assert complemento_do_pedido.data_da_compra({"numero": 7, "data": "2027-03-10"}, date(2027, 1, 4)) == ("2027-03-10", "A data é a que o plano anual traz na linha 7.")
    dia, frase = complemento_do_pedido.data_da_compra({"numero": 7, "data": "2027-01-01"}, date(2027, 1, 4))
    assert dia == "2027-04-04" and "já passou" in frase


def test_da_pesquisa_de_precos_em_diante_os_dados_nao_mudam_mais():
    assert [e for e in (None, "pedido", "modelo", "estudo-tecnico", "pesquisa-de-precos", "termo-de-referencia", "conferencia", "requisicao", "edital", "contrato")
            if complemento_do_pedido.ainda_muda(e)] == [None, "pedido", "modelo", "estudo-tecnico"]


def test_o_banco_recusa_confirmar_depois_dos_precos(con, fonte, saude, pedido, monkeypatch):  # noqa: F811
    monkeypatch.setattr(complemento_do_pedido, "ainda_muda", lambda _etapa: False)
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    r = tratar(fonte, "/completar", "POST", _campos(corpo) | {"token": tok(saude), "processo": pedido, "acao": "confirmar", "endereco": "Rua Dois, 225", "dotacao": "registro"}, sessao=saude)
    assert r["statusCode"] == 400 and "estes dados não mudam mais" in r["body"]


# As três perguntas que mexem no preço (Decisão 318, 27/12/2026). O exemplo é de mentira, no formato de contato/medidas_do_preco.py
def _pesquisou(con, processo, pesquisa):  # noqa: F811
    quem = con.execute("SELECT id FROM usuario WHERE email LIKE 'saude@%'").fetchone()["id"]
    con.execute("INSERT INTO complemento_do_pedido (processo_id, assunto, valor, opcoes, origem, pelo_modelo, confirmado, usuario_id, gravado_em) VALUES (%s, 'objeto', %s, '[]', %s, true, false, %s, %s)",
                (processo, json.dumps(pesquisa), pesquisa["origem"], quem, db.agora_iso()))
    con.commit()


def test_as_perguntas_do_preco_chegam_depois_ja_respondidas_e_valem_sem_ninguem_mexer(con, fonte, saude, pedido):  # noqa: F811
    pede = {"token": tok(saude), "processo": pedido, "acao": "medidas"}
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert " data-medidas" in corpo and "O que muda o preço" not in corpo
    espera = tratar(fonte, "/completar", "POST", pede, sessao=saude)
    assert (espera["statusCode"], espera["body"]) == (202, "")                                     # a pesquisa do objeto ainda não terminou
    _pesquisou(con, pedido, medidas_de_mentira.PESQUISA)
    chegou = tratar(fonte, "/completar", "POST", pede, sessao=saude)
    assert chegou["statusCode"] == 200 and chegou["body"].count('name="medida_') == 3 and "Qual é a cor?" not in chegou["body"]
    assert 'value="1 visita"' in chegou["body"] and "De onde veio: o valor mais comum em 3 de 4 termos" in chegou["body"]
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert " data-medidas" not in corpo and "O que muda o preço" in corpo                          # quem volta à página já encontra as três
    enviado = _campos(corpo) | {"medida_i1_pecas": "A empresa", "endereco": "Rua Dois, 225", "dotacao": "outra", "dotacao_outra": "1131.10.301"}
    r = tratar(fonte, "/completar", "POST", {"token": tok(saude), "processo": pedido, "acao": "confirmar", **enviado}, sessao=saude)
    assert r["statusCode"] == 303, re.findall(r"Nada foi gravado: [^<]*", r["body"])
    quem = con.execute("SELECT id FROM usuario WHERE email LIKE 'saude@%'").fetchone()["id"]
    ditas = {m["chave"]: (m["sugestao"], m["resposta"]) for m in fonte.compra(quem, int(pedido))["objeto"]["medidas"]}
    assert ditas["i1_visitas_por_mes"] == ("1 visita", "") and ditas["i1_pecas"] == ("", "A empresa")


def test_a_compra_simples_nao_mostra_pergunta_e_a_pesquisa_que_chega_antes_nao_apaga_as_sugestoes(con, fonte, saude, pedido):  # noqa: F811
    _pesquisou(con, pedido, medidas_de_mentira.SIMPLES)
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert "O que muda o preço" not in corpo and " data-medidas" not in corpo and 'data-assunto="entrega"' in corpo and "Dotação orçamentária" in corpo
    chegou = tratar(fonte, "/completar", "POST", {"token": tok(saude), "processo": pedido, "acao": "medidas"}, sessao=saude)
    assert (chegou["statusCode"], chegou["body"]) == (200, "")


def test_sem_pergunta_do_preco_quem_confirma_vai_direto_escolher_o_modelo(con, fonte, saude, pedido):  # noqa: F811
    """O clique a menos de 27/12/2026: a parada na página da compra só fica para quem tem pergunta do preço que não estava na tela. A pesquisa que não terminou não segura ninguém."""
    quem = con.execute("SELECT id FROM usuario WHERE email LIKE 'saude@%'").fetchone()["id"]

    def confirma(**mais):
        corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
        campos = _campos(corpo) | {"token": tok(saude), "processo": pedido, "acao": "confirmar", "endereco": "Rua Dois, 225", "dotacao": "registro"} | mais
        r = tratar(fonte, "/completar", "POST", campos, sessao=saude)
        assert r["statusCode"] == 303, re.findall(r'message-title">([^<]*)', r["body"])
        return r["headers"]["location"].split("/")[-1]
    assert confirma() == f"compras-parecidas?processo={pedido}&feito=completo"                      # a pesquisa das medidas ainda não terminou, e ninguém espera por ela
    da_compra = lambda: tratar(fonte, "/compra", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert "data-medidas-da-compra" in da_compra() and "Guardar as respostas" not in da_compra()
    _pesquisou(con, pedido, medidas_de_mentira.PESQUISA)
    assert "Guardar as respostas" in da_compra()                         # a pergunta que ela trouxe espera na página da compra
    assert confirma() == f"compra?processo={pedido}&feito=completo"      # elas chegaram, e não estavam na tela
    assert confirma(medida_i1_visitas_por_mes="2 visitas") == f"compras-parecidas?processo={pedido}&feito=completo"      # respondidas na própria página
    _pesquisou(con, pedido, medidas_de_mentira.SIMPLES)
    assert confirma() == f"compras-parecidas?processo={pedido}&feito=completo"                      # a compra simples não tem nenhuma
    modelo = lambda mais: tratar(fonte, "/compras-parecidas", consulta=f"processo={pedido}{mais}", sessao=saude)["body"]
    assert "completo. Os documentos já saem com estes dados." in modelo("&feito=completo") and "completo. Os documentos" not in modelo("")
    fonte.gravar_escolha(quem, int(pedido), {"tipo": "estudo_tecnico", "origem": "sem_modelo", "mostradas": [], "texto_buscado": "papel", "so_o_documento": False})
    assert confirma() == f"compra?processo={pedido}&feito=completo"                                 # o modelo já está escolhido, e ele só mudou um dado


def test_quem_confirma_antes_da_linha_do_plano_a_encontra_na_pagina_da_compra(con, fonte, saude, pedido, monkeypatch):  # noqa: F811
    """Ninguém espera pela linha do plano. A pessoa confirma bem no meio da resposta do modelo, e o que ela confirmou não muda. Só a linha entra depois, na página da compra."""
    pede = {"token": tok(saude), "processo": pedido}
    envia = lambda **mais: tratar(fonte, "/completar", "POST", pede | mais, sessao=saude)
    compra = lambda: tratar(fonte, "/compra", consulta=f"processo={pedido}", sessao=saude)["body"]
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert 'data-perguntar="plano dotacao motivo"' in corpo and "linha-do-plano" not in compra()
    dela = _campos(corpo) | {"endereco": "Rua Dois, 225", "dotacao": "registro", "plano_depois": "1", "acao": "confirmar"}
    le_a_resposta = complemento_do_pedido.linhas_do_modelo

    def no_meio(*a):
        assert envia(**dela)["headers"]["location"].endswith(f"compras-parecidas?processo={pedido}&feito=guardado")
        assert " data-linha-da-compra" in compra() and "ainda está comparando" in compra() and envia(acao="linha")["statusCode"] == 202
        with monkeypatch.context() as passou:
            passou.setattr(complemento_do_pedido, "ESPERA_DO_PLANO", 0)                    # o modelo não respondeu a tempo: a pessoa escolhe ali mesmo
            assert envia(acao="linha")["statusCode"] == 200 and "Escolha você a linha" in compra() and " data-linha-da-compra" not in compra()
        return le_a_resposta(*a)
    monkeypatch.setattr(complemento_do_pedido, "linhas_do_modelo", no_meio)
    monkeypatch.setattr(tela, "perguntar_ao_modelo", lambda perguntas: {"plano": "ASSUNTOS: 2, 1\nSERVEM: 2", "dotacao": "DOTACOES: 1", "motivo": "A secretaria precisa de papel para imprimir receitas."})
    assert envia(acao="modelo")["statusCode"] == 200
    chegou = envia(acao="linha")
    assert chegou["statusCode"] == 200 and 'value="8" checked' in chegou["body"] and "O sistema preencheu a linha do plano." in chegou["body"]
    assert "O sistema preencheu a linha do plano." in compra() and " data-linha-da-compra" not in compra()
    assert dela["motivo"] in html.unescape(compra()) and "imprimir receitas" not in compra() and "Falta confirmar</span>" not in compra()
    assert "Falta só confirmar a linha do plano anual" in tratar(fonte, "/compras-parecidas", consulta=f"processo={pedido}&feito=guardado", sessao=saude)["body"]
    errada = envia(acao="plano", plano="outra", plano_outra="99")
    assert errada["statusCode"] == 400 and "não está no plano anual" in errada["body"] and 'value="99"' in errada["body"] and 'value="outra" checked' in errada["body"]
    assert "Confirme a linha que você escolheu" in errada["body"] and " data-linha-da-compra" not in errada["body"]
    assert envia(acao="plano", plano="8")["headers"]["location"].endswith(f"compra?processo={pedido}&feito=plano")
    assert "linha-do-plano" not in compra() and "A compra está na linha 8 do plano anual" in compra() and envia(acao="linha")["body"] == ""


def test_cada_secretaria_so_ve_e_so_grava_a_linha_e_a_dotacao_dela(con, fonte, saude, pedido, monkeypatch, usuario_do_ar):  # noqa: F811
    """O caso da conferência de 27/12/2026: a Saúde via a linha 9, da Educação, e o servidor gravava a linha e a dotação mandadas por fora da página. As operações correm com o usuário do ar."""
    with db.escrever(con):
        con.execute("INSERT INTO item_do_plano_anual (id_pca, numero_item, cnpj_orgao, ano, unidade_requisitante, descricao, classe_nome, valor_total, data_desejada, lido_em) SELECT id_pca, n, cnpj_orgao, ano, 'EDUCAÇÃO', "
                    "'GRUPO', 'GRUPO', 99000, data_desejada, lido_em FROM item_do_plano_anual, (VALUES (9), (10)) AS v(n) WHERE numero_item = 7")
        con.execute("INSERT INTO secretaria_do_item_do_plano (id_pca, numero_item, secretaria_id, nome_lido, origem, como, calculada_em) "
                    "VALUES ('p', 9, (SELECT id FROM secretaria WHERE slug = 'educacao'), 'EDUCAÇÃO', 'portal', 'portal', %s)", (db.agora_iso(),))
    antiga = {"chave": "18715508000131-1-000208/2026", "objeto": "papel sulfite", "publicada_em": HOJE.isoformat(), "unidade": "Saúde", "enderecos": [], "prazo": None, "forma": None, "secretaria": "saude",
              "dotacoes": ["1123.12.122.0001.2069.33903000", "1131.10.301.0016.2110.33903000"]}      # a compra feita para as duas secretarias traz a dotação das duas
    monkeypatch.setattr(complemento_do_pedido, "compras_antigas", lambda *a: ([dict(antiga)], [dict(antiga)]))
    monkeypatch.setattr(tela, "perguntar_ao_modelo", lambda perguntas: {"plano": "ASSUNTOS: 1, 2\nSERVEM: 1", "dotacao": "DOTACOES: 1, 2, 3"})
    pede = {"token": tok(saude), "processo": pedido}
    envia = lambda **mais: tratar(fonte, "/completar", "POST", pede | mais, sessao=saude)
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    for visto in (corpo, envia(acao="modelo")["body"]):
        assert "Linha 7: Grupo" in visto and "1131.10.301.0016.2110.33903000" in visto
        assert not re.search(r'name="plano" type="radio" value="(9|10)"|Educa|value="1123', visto)
    certo = _campos(corpo) | {"acao": "confirmar", "endereco": "Rua Dois, 225"}
    da_educacao = "1123.12.122.0001.2069.33901400"
    for mandado, frase in (({"plano": "9"}, "a linha 9 do plano anual é de outra secretaria"), ({"plano": "outra", "plano_outra": "9"}, "é de outra secretaria"), ({"plano": "10"}, "a linha 10 do plano anual está em nome de EDUCAÇÃO"),
                           ({"dotacao": da_educacao}, "esta dotação é de outra secretaria"), ({"dotacao": "outra", "dotacao_outra": da_educacao}, "esta dotação é de outra secretaria"),
                           ({"dotacao": "outra", "dotacao_outra": "2069"}, "começa pelo número da unidade")):
        volta = envia(**certo | mandado)
        assert volta["statusCode"] == 400 and frase in html.unescape(volta["body"]), mandado
    assert envia(acao="plano", plano="9")["statusCode"] == 400
    gravado = lambda: [json.dumps(l["valor"]) for l in con.execute("SELECT valor FROM complemento_do_pedido WHERE assunto IN ('plano', 'dotacao')").fetchall()]
    assert not any(re.search(r'"numero": (9|10)\b|"1123\.', v) for v in gravado())
    assert envia(**certo)["statusCode"] == 303 and any('"numero": 7' in v for v in gravado())


def test_a_linha_sem_secretaria_no_plano_aparece_para_todas_com_o_aviso(con, fonte, saude, pedido, monkeypatch):  # noqa: F811
    """O plano não diz de quem é a linha 11: ela não é de outra secretaria, e a Saúde e a Educação a veem, escolhem e gravam, sem o sistema a sugerir para nenhuma das duas."""
    with db.escrever(con):
        con.execute("INSERT INTO item_do_plano_anual (id_pca, numero_item, cnpj_orgao, ano, unidade_requisitante, descricao, classe_nome, valor_total, data_desejada, lido_em) SELECT id_pca, n, cnpj_orgao, ano, quem, "
                    "'GRUPO', 'GRUPO', 99000, data_desejada, lido_em FROM item_do_plano_anual, (VALUES (10, 'ÓRGÃO QUE O CADASTRO NÃO CONHECE'), (11, NULL)) AS v(n, quem) WHERE numero_item = 7")
    monkeypatch.setattr(tela, "perguntar_ao_modelo", lambda perguntas: {"plano": "ASSUNTOS: 1\nSERVEM: 1"})
    educacao = sessao_de(fonte, "educacao")
    aberto = abre(fonte, educacao, [("papel sulfite a4", "20")], escolhas={1: "material:1001"})
    da_educacao = re.search(r"processo=(\d+)", aberto["headers"]["location"]).group(1)
    for sessao, numero, sugerida, codigo in ((saude, pedido, "7", "1131.10.301.0016.2110.33903000"), (educacao, da_educacao, "fora", "1123.12.122.0001.2069.33903000")):
        pede = {"token": tok(sessao), "processo": numero}
        corpo = tratar(fonte, "/completar", consulta=f"processo={numero}", sessao=sessao)["body"]
        for visto in (corpo, tratar(fonte, "/completar", "POST", pede | {"acao": "modelo"}, sessao=sessao)["body"]):
            assert "Linha 11: Grupo. Sem secretaria no plano<" in visto and "Linha 10:" not in visto
            assert _campos(visto)["plano"] == sugerida and ("Linha 7:" in visto) == (sugerida == "7")
        certo = _campos(corpo) | {"acao": "confirmar", "endereco": "Rua Dois, 225", "dotacao": "outra", "dotacao_outra": codigo}
        assert tratar(fonte, "/completar", "POST", pede | certo | {"plano": "11"}, sessao=sessao)["statusCode"] == 303
        assert re.search(r"A compra está na linha 11 do plano anual de contratações de \d{4}, Grupo, sem secretaria no plano\.", tratar(fonte, "/compra", consulta=f"processo={numero}", sessao=sessao)["body"])


@pytest.mark.parametrize("com_secretaria", [0, 1, 2])      # de 4 linhas
def test_o_plano_novo_sem_secretaria_ainda_nao_chegou_e_a_tela_segue_no_anterior_com_o_aviso(con, fonte, saude, pedido, monkeypatch, com_secretaria):  # noqa: F811
    """O caso da conferência de 31/12/2026: a rotina grava o plano do ano da compra como o portal nacional o publica, sem dizer de quem é cada linha, e a tela dizia que toda compra estava fora do plano.
    Quando a secretaria das linhas chega num arquivo, a tela passa a usar o plano novo."""
    ano = complemento_do_pedido.ano_da_compra(HOJE)
    with db.escrever(con):
        for tabela in ("plano_anual_de_contratacoes", "item_do_plano_anual"):
            con.execute(f"UPDATE {tabela} SET ano = %s WHERE id_pca = 'p'", (ano - 1,))
    itens = [plano_anual.linha_do_item({"numeroItem": n, "descricaoItem": classe, "classificacaoSuperiorNome": classe, "quantidadeEstimada": 1, "valorUnitario": 100 * n, "valorTotal": 100 * n,
                                        "unidadeRequisitante": "FUNDO MUNICIPAL DE SAÚDE" if n - 20 < com_secretaria else None}) for n, classe in ((20, "GRUPO"), (21, "TECIDOS"), (22, "GRUPO"), (23, "TECIDOS"))]
    banco_do_piloto.gravar_plano(con, plano_anual.PlanoLido("novo", "18715508000131", ano, plano_anual.cabecalho_do_plano({"idPcaPncp": "novo", "anoPca": ano}), itens))
    feito = secretaria_do_plano.gravar_do_portal(con, prefeitura="contagem", id_pca="novo")
    assert (feito["itens"], feito["no_cadastro"]) == (4, com_secretaria)
    monkeypatch.setattr(tela, "perguntar_ao_modelo", lambda perguntas: {"plano": "ASSUNTOS: 1\nSERVEM: 1"})
    pede = {"token": tok(saude), "processo": pedido}
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    for visto in (corpo, tratar(fonte, "/completar", "POST", pede | {"acao": "modelo"}, sessao=saude)["body"]):
        assert _campos(visto)["plano"] == "7" and "Linha 20:" not in visto
        assert f"O plano de {ano} ainda não está no sistema, e o que vale aqui é o de {ano - 1}." in visto
    certo = _campos(corpo) | {"acao": "confirmar", "endereco": "Rua Dois, 225", "dotacao": "registro"}
    assert tratar(fonte, "/completar", "POST", pede | certo, sessao=saude)["statusCode"] == 303
    papel = tratar(fonte, "/documento", consulta=f"processo={pedido}&tipo=pedido", sessao=saude)["body"]
    assert "para a linha 7" in papel and complemento_do_pedido.FORA_DO_PLANO not in html.unescape(papel)

    secretaria_do_plano.gravar(con, prefeitura="contagem", id_pca="novo",
                               linhas=[plano_pdf.LinhaDoPdf(n, f"{n}/{ano}", "FUNDO MUNICIPAL DE SAÚDE", i["descricao"], 1, i["valor_unitario"], i["valor_total"], n) for n, i in zip(range(20, 24), itens, strict=True)])
    outro = re.search(r"processo=(\d+)", abre(fonte, saude, [("papel sulfite a4", "20")], escolhas={1: "material:1001"})["headers"]["location"]).group(1)
    visto = tratar(fonte, "/completar", consulta=f"processo={outro}", sessao=saude)["body"]
    assert _campos(visto)["plano"] in ("20", "22") and "ainda não está no sistema, e o que vale aqui" not in visto


def test_quem_nao_tem_unidade_no_orcamento_escreve_a_dotacao_a_mao(con, fonte, monkeypatch):  # noqa: F811
    """A Chefia de Gabinete não tem unidade na lei do orçamento e gasta pela de outro órgão. O servidor recusava todo código, e ela só conseguia marcar registro de preços."""
    assert [s["slug"] for s in acesso_do_piloto.carregar_cadastro()["secretarias"] if not orcamento_da_prefeitura.tem_unidade(s["slug"])] == ["chefia-de-gabinete"]
    semear_plano(con)
    monkeypatch.setitem(CHAVES, "chefia", "chefia-teste-0004")
    acesso_do_piloto.criar_usuario(con, prefeitura="contagem", email="chefia@teste.invalid", nome="Chefia de teste", papel="secretaria", secretaria="chefia-de-gabinete", senha_clara=CHAVES["chefia"])
    chefia = sessao_de(fonte, "chefia")
    aberto = abre(fonte, chefia, [("papel sulfite a4", "20")], escolhas={1: "material:1001"})
    numero = re.search(r"processo=(\d+)", aberto["headers"]["location"]).group(1)
    corpo = tratar(fonte, "/completar", consulta=f"processo={numero}", sessao=chefia)["body"]
    assert _campos(corpo)["dotacao"] == "outra" and "Escreva o código." in corpo
    certo = _campos(corpo) | {"token": tok(chefia), "processo": numero, "acao": "confirmar", "endereco": "Rua Dois, 225", "dotacao": "outra"}
    for escrito, frase in (("", "escreva o código da dotação"), ("2069", "começa pelo número da unidade"), ("1021", "começa pelo número da unidade"), ("material de consumo", "começa pelo número da unidade")):
        volta = tratar(fonte, "/completar", "POST", certo | {"dotacao_outra": escrito}, sessao=chefia)
        assert volta["statusCode"] == 400 and frase in html.unescape(volta["body"]), escrito
    codigo = "1021.04.122.0001.2001.33903000"
    assert tratar(fonte, "/completar", "POST", certo | {"dotacao_outra": codigo}, sessao=chefia)["statusCode"] == 303
    assert f"A dotação indicada para a despesa é a {codigo}, a confirmar pela CCOAF antes da reserva." in tratar(fonte, "/compra", consulta=f"processo={numero}", sessao=chefia)["body"]


def test_a_pagina_recusada_guarda_tudo_o_que_a_pessoa_enviou(con, fonte, saude, pedido):  # noqa: F811
    """O campo que o sistema também preenche volta com o que ela enviou, a escolha que saiu da lista vai para o campo "outra", e o modelo não é perguntado de novo por cima."""
    pede = {"token": tok(saude), "processo": pedido}
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    ruim = _campos(corpo) | pede | {"acao": "confirmar", "data": "2020-01-01", "motivo": "O motivo que a pessoa escreveu.", "endereco": "Rua da Pessoa, 77", "v1": "cor", "v1n0": "azul", "v1q0": ""}
    volta = tratar(fonte, "/completar", "POST", ruim | {"plano": "4321", "dotacao": "1131.10.301.0016.2110.33903000"}, sessao=saude)
    assert volta["statusCode"] == 400 and " data-perguntar" not in volta["body"] and 'data-mexeu="motivo dotacao plano"' in volta["body"]
    voltou = _campos(volta["body"])
    assert (voltou["motivo"], voltou["endereco"], voltou["plano"], voltou["plano_outra"]) == ("O motivo que a pessoa escreveu.", "Rua da Pessoa, 77", "outra", "4321")
    assert (voltou["dotacao"], voltou["dotacao_outra"]) == ("outra", "1131.10.301.0016.2110.33903000")
    pendente = tratar(fonte, "/completar", "POST", ruim | {"plano_depois": "1"}, sessao=saude)["body"]
    assert 'data-perguntar="plano"' in pendente and 'data-mexeu="motivo dotacao"' in pendente and _campos(pendente)["plano"] == "7"
    assert tela_do_complemento.do_formulario(ruim)["variacoes"][0]["partes"] == [{"nome": "azul", "quantidade": ""}]      # o nome sem quantidade também volta
    assert con.execute("SELECT count(*) AS n FROM complemento_do_pedido WHERE confirmado").fetchone()["n"] == 0


def test_a_espera_pelas_perguntas_acaba_e_as_que_chegam_depois_do_envio_ficam_na_pagina_da_compra(con, fonte, saude, pedido):  # noqa: F811
    def compra():
        return tratar(fonte, "/compra", consulta=f"processo={pedido}", sessao=saude)["body"]
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert " data-medidas" not in compra()                                                         # o pedido ainda não foi confirmado, e a pergunta sai na página Complete o pedido
    enviado = _campos(corpo) | {"endereco": "Rua Dois, 225", "dotacao": "outra", "dotacao_outra": "1131.10.301"}
    assert tratar(fonte, "/completar", "POST", {"token": tok(saude), "processo": pedido, "acao": "confirmar", **enviado}, sessao=saude)["statusCode"] == 303
    assert " data-medidas-da-compra" in compra() and "O sistema está vendo se alguma medida muda o preço." in compra()
    antes = con.execute("SELECT criado_em FROM processo WHERE id = %s", (pedido,)).fetchone()["criado_em"]
    con.execute("UPDATE processo SET criado_em = '2026-01-05T10:00:00+00:00' WHERE id = %s", (pedido,))
    con.commit()
    assert "data-medidas" not in compra() and " data-medidas" not in tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]      # a pesquisa que não veio não segura ninguém
    con.execute("UPDATE processo SET criado_em = %s WHERE id = %s", (antes, pedido))
    _pesquisou(con, pedido, medidas_de_mentira.PESQUISA)
    assert compra().count('name="medida_') == 3 and "Guardar as respostas" in compra() and "data-medidas" not in compra()
    r = tratar(fonte, "/completar", "POST", {"token": tok(saude), "processo": pedido, "acao": "precos", **_campos(compra()), "medida_i1_pecas": "A empresa"}, sessao=saude)
    assert r["statusCode"] == 303 and "feito=precos" in str(r["headers"])
    quem = con.execute("SELECT id FROM usuario WHERE email LIKE 'saude@%'").fetchone()["id"]
    ditas = {m["chave"]: m["resposta"] for m in fonte.compra(quem, int(pedido))["objeto"]["medidas"]}
    assert ditas["i1_pecas"] == "A empresa" and ditas["i1_visitas_por_mes"] == "" and 'name="medida_' not in compra()                # respondida uma vez, a página não pergunta de novo


@pytest.fixture
def como_no_ar(con):  # noqa: F811
    """Troca a sessão para um papel com as permissões do usuário da nuvem, que lê, insere e atualiza, e não apaga. Quem dá as permissões é a própria função de migração."""
    from contato.lambdas import compras_migracao

    papel = f"teste_no_ar_{id(con) % 10**8}"
    compras_migracao.conceder(con, "senha-de-teste", papel)
    con.execute(f'SET ROLE "{papel}"')
    con.commit()
    yield papel
    con.rollback()
    con.execute("RESET ROLE")
    con.execute(f'DROP OWNED BY "{papel}"')
    con.execute(f'DROP ROLE "{papel}"')
    con.commit()


def test_tudo_o_que_a_pagina_grava_passa_com_o_usuario_do_ar(con, fonte, saude, pedido, como_no_ar, monkeypatch):  # noqa: F811
    from contato import orcamento_da_prefeitura
    from contato.lambdas import compras_banco

    primeira = compras_banco.executar(con, "complemento.preparar", {"limite": 50})      # a rotina de quem publica: o orçamento e as compras antigas
    assert primeira["gravadas"] > 1000 and compras_banco.executar(con, "complemento.preparar", {"limite": 50})["gravadas"] == 0
    con.execute("UPDATE dotacao_do_orcamento SET valor = valor + 1 WHERE ordem = 1")
    con.commit()
    assert orcamento_da_prefeitura.carregar(con)["gravadas"] > 0 == orcamento_da_prefeitura.carregar(con)["gravadas"]
    r = abre(fonte, saude, [("papel sulfite a4", "30")], escolhas={1: "material:1001"})
    novo = re.search(r"processo=(\d+)", r["headers"]["location"]).group(1)
    pede = {"token": tok(saude), "processo": novo}
    monkeypatch.setattr(tela, "perguntar_ao_modelo", lambda perguntas: {"plano": "ASSUNTOS: 2, 1\nSERVEM: 2", "dotacao": "DOTACOES: 1, 2, 3",
                                                                          "motivo": "A secretaria precisa de papel para imprimir receitas. Sem ele, o atendimento volta a ser escrito à mão."})
    trocado = tratar(fonte, "/completar", "POST", pede | {"acao": "modelo"}, sessao=saude)["body"]
    assert re.search(r'value="8" checked', trocado) and "imprimir receitas" in trocado
    con.execute("RESET ROLE")                                       # a pesquisa das medidas quem grava é outra peça
    _pesquisou(con, novo, medidas_de_mentira.PESQUISA)
    con.execute(f'SET ROLE "{como_no_ar}"')
    con.commit()
    corpo = tratar(fonte, "/completar", consulta=f"processo={novo}", sessao=saude)["body"]
    enviado = _campos(corpo) | {"medida_i1_pecas": "A empresa", "endereco": "Rua Dois, 225", "dotacao": "outra", "dotacao_outra": "1131.10.301"}
    r = tratar(fonte, "/completar", "POST", pede | enviado | {"acao": "confirmar"}, sessao=saude)
    assert r["statusCode"] == 303, re.findall(r"Nada foi gravado: [^<]*", r["body"])
    assert tratar(fonte, "/completar", "POST", pede | {"acao": "precos", "medida_i1_pecas": "A prefeitura"}, sessao=saude)["statusCode"] == 303
    quem, central = (con.execute("SELECT id FROM usuario WHERE email = %s", (f"{n}@teste.invalid",)).fetchone()["id"] for n in ("saude", "central"))
    assert next(m["resposta"] for m in fonte.compra(quem, int(novo))["objeto"]["medidas"] if m["chave"] == "i1_pecas") == "A prefeitura"
    assert fonte.identificar_usuario(central, quem, "Agente administrativo", "1234-5", "Portaria 12/2026") == {"mudou": True}


def test_o_orcamento_cortado_que_nao_soma_o_total_declarado_e_recusado(con, tmp_path):  # noqa: F811
    from contato import orcamento_da_prefeitura as orcamento

    orcamento.carregar(con)
    guardado = json.loads(orcamento.ARQUIVO.read_text(encoding="utf-8"))
    ano = next(iter(guardado["anos"]))
    menor = tmp_path / "menor.json"
    menor.write_text(json.dumps({**guardado, "anos": {ano: guardado["anos"][ano][:-1]}}), encoding="utf-8")
    with pytest.raises(orcamento.OrcamentoInvalido, match="declara lei com total"):
        orcamento.carregar(con, menor)


def test_a_pagina_recusada_volta_com_a_linha_e_a_dotacao_que_a_pessoa_escreveu(con, fonte, saude, pedido):  # noqa: F811
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    enviado = _campos(corpo) | {"endereco": "Rua Dois, 225", "plano": "outra", "plano_outra": "5555", "dotacao": "outra", "dotacao_outra": "1131.10.301"}
    r = tratar(fonte, "/completar", "POST", {"token": tok(saude), "processo": pedido, "acao": "confirmar", **enviado}, sessao=saude)
    assert r["statusCode"] == 400 and "Nada foi gravado" in r["body"]
    assert re.findall(r'name="(plano|dotacao)" type="radio" value="([^"]*)" checked', r["body"]) == [("plano", "outra"), ("dotacao", "outra")]
    assert 'name="plano_outra" type="text" value="5555"' in r["body"] and 'name="dotacao_outra" type="text" value="1131.10.301"' in r["body"]
