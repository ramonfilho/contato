"""A página Complete o pedido no banco de teste, do pedido aberto até o documento de formalização da demanda, com o modelo de mentira (27/12/2026)."""
from __future__ import annotations

import base64
import html
import json
import re
from datetime import date, timedelta
from decimal import Decimal

import pytest

from contato import acesso_do_piloto, complemento_do_pedido, db, orcamento_da_prefeitura, tela_do_complemento, tela_do_documento
from contato import tela_do_piloto as tela
from tests import medidas_de_mentira
from tests.test_dotacao_da_compra import texto_do_pdf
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
    """O que o navegador mandaria se a pessoa dissesse que a compra está no plano e apertasse Confirmar."""
    campos = {m.group(1): html.unescape(m.group(2)) for m in re.finditer(r'<input[^>]*? name="([^"]+)" type="(?:text|date)" value="([^"]*)"', corpo)}
    campos |= {m.group(1): html.unescape(m.group(2)) for m in re.finditer(r'<textarea[^>]*? name="([^"]+)"[^>]*>([^<]*)</textarea>', corpo)}
    campos |= {m.group(1): html.unescape(m.group(2)) for m in re.finditer(r'name="([a-z]+)" type="radio" value="([^"]*)" checked', corpo)}
    for nome, opcoes in re.findall(r'<select id="[^"]+" name="([^"]+)">(.*?)</select>', corpo):
        campos[nome] = html.unescape((re.search(r'value="([^"]*)" selected', opcoes) or re.search(r'value="([^"]*)"', opcoes)).group(1))
    if 'name="plano"' in corpo:
        campos.setdefault("plano", "sim")          # a única pergunta que não vem respondida, e que a página não deixa em branco
    return campos | ({"prazo_uteis": "1"} if 'name="prazo_uteis" type="checkbox" value="1" checked' in corpo else {})


def com_o_cadastro(con) -> None:  # noqa: F811
    """O cargo e a matrícula de quem pede. Sem eles o papel não sai."""
    con.execute("UPDATE usuario SET cargo = 'Assistente', matricula = '123' WHERE email = 'saude@teste.invalid'")
    con.commit()


def no_pdf(fonte, sessao, pedido) -> str:  # noqa: F811
    """O papel que a pessoa baixa, desde 02/01/2027 o único lugar em que o documento do pedido aparece inteiro."""
    r = tratar(fonte, "/documento/baixar", consulta=f"processo={pedido}&tipo=pedido", sessao=sessao)
    assert r["statusCode"] == 200 and r["headers"]["content-type"] == "application/pdf", r["headers"]
    return " ".join(texto_do_pdf(base64.b64decode(r["body"])).split())


def _partes(con, fonte, pedido) -> str:  # noqa: F811
    """O texto do documento do pedido antes de virar PDF, que também existe enquanto falta preencher."""
    quem = con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    return "\n".join(f'{p["titulo"]}\n{p["texto"]}' for p in tela_do_documento._do_pedido(fonte.compra(quem, int(pedido))))


def test_do_pedido_aberto_ao_documento_da_demanda_em_dois_cliques(con, fonte, saude, pedido, monkeypatch):  # noqa: F811
    """A pessoa diz que a compra está no plano e confirma. O modelo só ordena as opções da verba, e o motivo é um clique, que escreve a frase."""
    orcamento_da_prefeitura.carregar(con)
    ditas = {}
    monkeypatch.setattr(tela, "perguntar_ao_modelo", lambda perguntas, falhas: ditas.update(perguntas) or {"dotacao": "DOTACOES: 2, 1, 3"})
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert "Linha 7" not in corpo and 'type="date"' not in corpo and "data-a-frase hidden" in corpo and 'data-perguntar="dotacao"' in corpo
    assert not re.search(r'name="plano" type="radio" value="[^"]*" checked', corpo), "o sistema não responde pela pessoa"
    primeira, segunda = re.findall(r'name="dotacao" type="radio" value="(1131[\d.]+)"', corpo)[:2]
    trocado = tratar(fonte, "/completar", "POST", {"token": tok(saude), "processo": pedido, "acao": "modelo"}, sessao=saude)["body"]
    assert set(ditas) == {"dotacao"} and set(ditas["dotacao"]) == {"sistema", "texto", "modelo", "esforco"} and trocado.count("<fieldset") == 1
    assert f'value="{segunda}" checked' in trocado and f'value="{primeira}"' in trocado
    # todo pedido do começo do ano passa por isto, e o aviso sumia quando o modelo respondia
    ano = complemento_do_pedido.ano_da_compra(HOJE)
    falta, do_projeto = f"A lei do orçamento de {ano} ainda não está no sistema", "O código está no projeto da lei do orçamento"
    o_que_ha = json.loads(orcamento_da_prefeitura.ARQUIVO.read_text())
    assert (falta in corpo) == (falta in trocado) == (str(ano) not in o_que_ha["anos"]), "com o orçamento do ano no sistema, ninguém diz que ele falta"
    assert (do_projeto in corpo) == (do_projeto in trocado) == (o_que_ha["situacao"][max(a for a in o_que_ha["anos"] if int(a) <= ano)]["situacao"] == "projeto")

    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert "data-perguntar" not in corpo
    campos = _campos(corpo) | {"token": tok(saude), "processo": pedido, "acao": "seguir", "endereco": "Rua Dois, 225", "aconteceu": "contrato"}
    # quem confirma com tudo preenchido é recusada pelo dia que não vale. Quem segue sem preencher não é (02/01/2027)
    cheio = campos | {"acao": "confirmar", "partes": "1", "prazo_dias": "10", "dotacao": segunda, "quem_pede": "fora", "quem_pede_nome": "Rosa Lima", "quem_pede_cargo": "Assistente", "quem_pede_matricula": "123"}
    recusa = tratar(fonte, "/completar", "POST", cheio | {"data": "01/01/2020"}, sessao=saude)
    assert 'value="01/01/2020"' in recusa["body"] and 'value="31/02/2099"' in tratar(fonte, "/completar", "POST", cheio | {"data": "31/02/2099"}, sessao=saude)["body"]
    assert recusa["statusCode"] == 400 and "já passou" in recusa["body"] and 'value="sim" checked' in recusa["body"]
    sem_o_plano = tratar(fonte, "/completar", "POST", {k: v for k, v in campos.items() if k != "plano"} | {"acao": "confirmar"}, sessao=saude)
    assert sem_o_plano["statusCode"] == 400 and re.search(r"data-pergunta-do-que-falta.*?Plano anual.*?deseja seguir sem preencher", sem_o_plano["body"], re.S), "a página pergunta antes de seguir"
    antes = _partes(con, fonte, pedido)
    assert all(falta in antes for falta in complemento_do_pedido.CONFIRMAR.values())
    r = tratar(fonte, "/completar", "POST", campos, sessao=saude)
    assert r["statusCode"] == 303, re.findall(r'message-title">([^<]*)', r["body"])

    assert "[FALTA: o cargo e a matrícula, na tela Usuários]" in _partes(con, fonte, pedido)       # quem assina ainda não tem cargo no cadastro
    com_o_cadastro(con)
    papel = no_pdf(fonte, saude, pedido)
    for frase in ("Documento de formalização da demanda", "A Secretaria Municipal de Saúde precisa de 20 unidades de papel sulfite a4, porque o contrato atual vence.",
                  "Esta compra está no plano anual de contratações.", "Rua Dois, 225", segunda, "A contratação precisa estar pronta até"):
        assert frase.replace(" ", "") in papel.replace(" ", ""), frase
    assert not re.search("prioridade|outro pedido|artigo 7", papel), "os dois dados do GovPlan saíram, e o papel não diz que segue o artigo que os pede"
    lido = _partes(con, fonte, pedido).lower().split("modelo dos documentos")[0]
    assert not re.search(r"confirmar (a|o|os) |não confirmou|sugerida|o que aconteceu para precisar", lido) and "a confirmar pela ccoaf antes da reserva" in lido
    assert "[falta" not in lido and "na tela Usuários" not in papel


def test_fora_do_plano_o_papel_e_o_lembrete_pedem_a_aprovacao_do_planejamento(fonte, saude, pedido):  # noqa: F811
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert "Fora do plano, a compra precisa da aprovação do secretário de Planejamento" in corpo
    campos = _campos(corpo) | {"token": tok(saude), "processo": pedido, "acao": "seguir", "endereco": "Rua Dois, 225", "dotacao": "registro", "plano": "fora"}
    assert tratar(fonte, "/completar", "POST", campos, sessao=saude)["statusCode"] == 303
    compra = tratar(fonte, "/compra", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert complemento_do_pedido.FORA_DO_PLANO in compra and "Peça o sim do secretário de Planejamento" in compra
    assert "[FALTA" not in compra and "Falta o que aconteceu para precisar agora" in compra          # ela não disse o porquê, e a página mostra


def test_a_portaria_do_cadastro_chega_ao_papel_e_a_quem_elabora(con, fonte, saude, pedido):  # noqa: F811
    quem = con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    central = con.execute("SELECT id FROM usuario WHERE email = 'central@teste.invalid'").fetchone()["id"]
    assert fonte.identificar_usuario(central, quem, "Agente administrativo", "1234-5", "Portaria 12/2026") == {"mudou": True}
    campos = _campos(tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]) | {"token": tok(saude), "processo": pedido, "acao": "confirmar", "endereco": "Rua Dois, 225", "aconteceu": "contrato", "dotacao": "registro"}
    assert tratar(fonte, "/completar", "POST", campos, sessao=saude)["statusCode"] == 303, "com o cadastro completo e tudo preenchido, a página não pergunta nada"
    papel = no_pdf(fonte, saude, pedido)
    assert "saude de teste, Agente administrativo, matrícula 1234-5, Portaria 12/2026" in papel
    assert "[FALTA" not in papel and "confirmar o motivo" not in papel
    lida = fonte.compra(quem, int(pedido))
    assert lida["quem_elabora"]["edital"] == {"nome": "saude de teste", "cargo": "Agente administrativo", "matricula": "1234-5", "portaria": "Portaria 12/2026"}
    assert "Portaria 12/2026" in tratar(fonte, "/usuarios", sessao=saude)["body"] or lida["pessoas"][str(quem)]["portaria"] == "Portaria 12/2026"


def test_a_quantidade_e_dita_no_plural():
    assert [complemento_do_pedido.quantos(*x) for x in ((Decimal("40"), None), (Decimal("12.0"), "mês"), (1, "caixa"), (Decimal("3.5"), "kg"), (200, "resma"))] == [
        "40 unidades", "12 meses", "1 caixa", "3,5 kg", "200 resmas"]


@pytest.mark.parametrize("hoje, sai", [
    (date(2027, 1, 4), date(2027, 4, 5)),             # domingo
    (date(2027, 1, 5), date(2027, 4, 5)),             # segunda, e a sugestão fica nela
    (date(2026, 12, 26), date(2027, 3, 29)),          # Sexta-feira da Paixão
    (date(2027, 8, 4), date(2027, 11, 3)),            # Finados, numa terça
    (date(2027, 10, 2), date(2028, 1, 3)),            # véspera do Ano Novo: a sugestão passa para o ano seguinte, e o plano e a lei são os dele
])
def test_a_data_sugerida_e_sempre_um_dia_util(hoje, sai):
    assert complemento_do_pedido.dia_da_compra(hoje) == sai and complemento_do_pedido.ano_da_compra(hoje) == sai.year
    assert complemento_do_pedido.sugerir_motivo("Secretaria Municipal de Saúde", [], hoje)[0]["data"] == sai.isoformat()


def test_a_data_que_a_pessoa_escreve_nao_anda_para_o_dia_util(con, fonte, saude, pedido, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tela, "perguntar_ao_modelo", lambda perguntas, falhas: {})
    domingo = HOJE + timedelta(days=30 + (6 - (HOJE + timedelta(days=30)).weekday()))
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    campos = _campos(corpo) | {"token": tok(saude), "processo": pedido, "acao": "seguir", "endereco": "Rua Dois, 225", "aconteceu": "contrato", "dotacao": "outra", "dotacao_outra": "1131.10.301.0016.2110.33903000"}
    assert tratar(fonte, "/completar", "POST", campos | {"data": domingo.strftime("%d/%m/%Y")}, sessao=saude)["statusCode"] == 303
    with acesso_do_piloto.acao_do_usuario(con, con.execute("SELECT usuario_id FROM complemento_do_pedido WHERE assunto = 'motivo' AND confirmado ORDER BY id DESC LIMIT 1").fetchone()[0]) as a:
        gravada = a.execute("SELECT valor FROM complemento_do_pedido WHERE assunto = 'motivo' AND confirmado ORDER BY id DESC LIMIT 1").fetchone()[0]
    assert domingo.weekday() == 6 and gravada["data"] == domingo.isoformat()


def test_sem_resposta_da_ia_a_pagina_avisa_deixa_a_do_programa_marcada_e_grava_o_motivo(con, fonte, saude, pedido, monkeypatch):  # noqa: F811
    """Entrada 1409 do registro de decisões, de 01/01/2027. O tempo é o que a IA pediu e, sem ele, 30 segundos."""
    orcamento_da_prefeitura.carregar(con)
    consulta, pede = f"processo={pedido}", {"token": tok(saude), "processo": pedido, "acao": "modelo"}
    abre_a_pagina = lambda: tratar(fonte, "/completar", consulta=consulta, sessao=saude)["body"]          # noqa: E731
    primeira = re.search(r'name="dotacao" type="radio" value="([^"]+)" checked', abre_a_pagina()).group(1)
    origens = lambda: [l["origem"] for l in con.execute("SELECT origem FROM complemento_do_pedido WHERE processo_id = %s AND assunto = 'dotacao' ORDER BY id", (pedido,)).fetchall()]          # noqa: E731

    def falha(erro, espera_s=None, resposta=None):
        monkeypatch.setattr(tela, "perguntar_ao_modelo", lambda perguntas, falhas: falhas.update({} if resposta else {"dotacao": {"erro": erro, "espera_s": espera_s}}) or resposta or {})
        return tratar(fonte, "/completar", "POST", pede, sessao=saude)["body"]
    cheia = falha("HTTP 429 rate_limit_error: limite por minuto", 45)
    assert "A IA não respondeu agora." in cheia and "em 45 segundos</span>." in cheia and 'data-tenta-de-novo="45"' in cheia and "Motivo: muitas pessoas usaram o sistema no mesmo minuto." in cheia
    assert f'value="{primeira}" checked' in cheia and "limite por minuto" not in cheia, "a primeira do programa fica marcada, e o erro cru não vai à tela"
    assert len(origens()) == 2 and re.search(r" A IA não ordenou as verbas em \d\d/\d\d/\d{4}, às \d\d:\d\d: muitas pessoas usaram o sistema no mesmo minuto \(HTTP 429\)\.$", origens()[-1])
    falha("HTTP 429 rate_limit_error: limite por minuto", 45)
    assert len(origens()) == 2, "a mesma falha de novo não vira outra linha"
    assert "em 30 segundos" in falha("TimeoutError") and origens()[-1].count("A IA não ordenou") == 1 and origens()[-1].endswith(": a IA passou de 20 segundos sem responder.")
    assert "o serviço de IA está fora do ar." in falha("", resposta={"dotacao": "não sei"}) and "a resposta veio sem a ordem das verbas" in origens()[-1]
    aberta = abre_a_pagina()
    assert "A IA não ordenou" not in aberta and 'data-perguntar="dotacao"' in aberta and "<template data-molde-sem-ia>" in aberta, "a página aberta de novo tenta de novo"
    certa = falha("", resposta={"dotacao": "DOTACOES: 2, 1, 3"})
    assert "data-sem-ia" not in certa and f'value="{primeira}" checked' not in certa and "A IA não ordenou" not in origens()[-1]


def test_sem_verba_sugerida_a_falta_da_ia_nao_e_noticia(fonte, saude, pedido, monkeypatch):  # noqa: F811
    monkeypatch.setattr(tela, "perguntar_ao_modelo", lambda perguntas, falhas: falhas.update({"dotacao": {"erro": "TimeoutError", "espera_s": None}}) or {})
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    volta = tratar(fonte, "/completar", "POST", {"token": tok(saude), "processo": pedido, "acao": "modelo"}, sessao=saude)["body"]
    assert "sem-ia" not in corpo + volta and 'value="outra" checked' in volta


def test_da_pesquisa_de_precos_em_diante_os_dados_nao_mudam_mais():
    assert [e for e in (None, "pedido", "modelo", "estudo-tecnico", "pesquisa-de-precos", "termo-de-referencia", "conferencia", "requisicao", "edital", "contrato")
            if complemento_do_pedido.ainda_muda(e)] == [None, "pedido", "modelo", "estudo-tecnico"]


def test_o_banco_recusa_confirmar_depois_dos_precos(con, fonte, saude, pedido, monkeypatch):  # noqa: F811
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    monkeypatch.setattr(complemento_do_pedido, "ainda_muda", lambda _etapa: False)
    r = tratar(fonte, "/completar", "POST", _campos(corpo) | {"token": tok(saude), "processo": pedido, "acao": "confirmar", "endereco": "Rua Dois, 225", "dotacao": "registro"}, sessao=saude)
    assert r["statusCode"] == 400 and "agora só mudam o endereço e o motivo" in r["body"]


# As três perguntas que mexem no preço (Decisão 318, 27/12/2026). O exemplo é de mentira, no formato de contato/medidas_do_preco.py
def _pesquisou(con, processo, pesquisa):  # noqa: F811
    quem = con.execute("SELECT id FROM usuario WHERE email LIKE 'saude@%'").fetchone()["id"]
    con.execute("INSERT INTO complemento_do_pedido (processo_id, assunto, valor, opcoes, origem, pelo_modelo, confirmado, usuario_id, gravado_em) VALUES (%s, 'objeto', %s, '[]', %s, true, false, %s, %s)",
                (processo, json.dumps(pesquisa), pesquisa["origem"], quem, db.agora_iso()))
    con.commit()


def test_as_perguntas_do_preco_sairam_das_duas_paginas_e_a_pagina_aberta_antes_ainda_grava(con, fonte, saude, pedido):  # noqa: F811
    """Desde 01/01/2027 nenhuma página pergunta nem procura o que muda o preço. A que já estava aberta recebe a resposta vazia, que encerra a procura, e o que a pessoa escreveu nela não se perde."""
    def paginas():
        return "".join(tratar(fonte, onde, consulta=f"processo={pedido}", sessao=saude)["body"] for onde in ("/completar", "/compra"))
    corpo, antes = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"], paginas()
    _pesquisou(con, pedido, medidas_de_mentira.PESQUISA)
    assert not re.search("data-medidas|muda o preço|medida_|Guardar as respostas", antes + paginas())
    chegou = tratar(fonte, "/completar", "POST", {"token": tok(saude), "processo": pedido, "acao": "medidas"}, sessao=saude)
    assert (chegou["statusCode"], chegou["body"]) == (200, "")
    enviado = _campos(corpo) | {"medida_i1_pecas": "A empresa", "endereco": "Rua Dois, 225", "aconteceu": "contrato", "dotacao": "outra", "dotacao_outra": "1131.10.301.0016.2110.33903000"}
    r = tratar(fonte, "/completar", "POST", {"token": tok(saude), "processo": pedido, "acao": "seguir", **enviado}, sessao=saude)
    assert r["statusCode"] == 303, re.findall(r"Nada foi gravado: [^<]*", r["body"])
    quem = con.execute("SELECT id FROM usuario WHERE email LIKE 'saude@%'").fetchone()["id"]
    ditas = {m["chave"]: (m["sugestao"], m["resposta"]) for m in fonte.compra(quem, int(pedido))["objeto"]["medidas"]}
    assert ditas["i1_visitas_por_mes"] == ("1 visita", "") and ditas["i1_pecas"] == ("", "A empresa")


def test_a_pesquisa_que_chega_antes_da_pagina_nao_apaga_as_sugestoes(con, fonte, saude, pedido):  # noqa: F811
    _pesquisou(con, pedido, medidas_de_mentira.SIMPLES)
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    assert 'data-assunto="entrega"' in corpo and "Verba da compra" in corpo


def test_quem_confirma_volta_a_compra_sem_nenhuma_pergunta_do_preco(con, fonte, saude, pedido):  # noqa: F811
    """A tela de escolha do modelo saiu do caminho em 31/12/2026: o modelo se escolhe na própria página do pedido. Desde 02/01/2027, quem avança sem escolher cai na etapa 2 (contato/tela_do_complemento.py, para_onde_avanca)."""
    def confirma(**mais):
        corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
        campos = _campos(corpo) | {"token": tok(saude), "processo": pedido, "acao": "seguir", "endereco": "Rua Dois, 225", "dotacao": "registro"} | mais
        r = tratar(fonte, "/completar", "POST", campos, sessao=saude)
        assert r["statusCode"] == 303, re.findall(r'message-title">([^<]*)', r["body"])
        return r["headers"]["location"].split("/")[-1]
    assert re.fullmatch(rf"compras-parecidas\?processo={pedido}(&.*)?", confirma())                      # a pesquisa das medidas ainda não terminou, e ninguém espera por ela
    da_compra = lambda: tratar(fonte, "/compra", consulta=f"processo={pedido}&feito=completo", sessao=saude)["body"]
    assert "completo. Os documentos já saem com estes dados." in da_compra()
    _pesquisou(con, pedido, medidas_de_mentira.PESQUISA)          # a pesquisa que chega depois de confirmar também não vira pergunta
    assert not re.search("data-medidas|muda o preço|medida_|Guardar as respostas", da_compra())


def test_cada_secretaria_so_ve_e_so_grava_a_verba_dela(con, fonte, saude, pedido, monkeypatch, usuario_do_ar):  # noqa: F811
    """O servidor gravava a dotação de outra secretaria mandada por fora da página (conferência de 27/12/2026). As operações correm com o usuário do ar."""
    antiga = {"chave": "18715508000131-1-000208/2026", "objeto": "papel sulfite", "publicada_em": HOJE.isoformat(), "unidade": "Saúde", "enderecos": [], "prazo": None, "forma": None, "secretaria": "saude",
              "dotacoes": ["1123.12.122.0001.2069.33903000", "1131.10.301.0016.2110.33903000"]}      # a compra feita para as duas secretarias traz a dotação das duas
    monkeypatch.setattr(complemento_do_pedido, "compras_antigas", lambda *a: ([dict(antiga)], [dict(antiga)]))
    monkeypatch.setattr(tela, "perguntar_ao_modelo", lambda perguntas, falhas: {"dotacao": "DOTACOES: 1, 2, 3"})
    pede = {"token": tok(saude), "processo": pedido}
    envia = lambda **mais: tratar(fonte, "/completar", "POST", pede | mais, sessao=saude)
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    for visto in (corpo, envia(acao="modelo")["body"]):
        assert "1131.10.301.0016.2110.33903000" in visto and 'value="1123' not in visto
    certo = _campos(corpo) | {"acao": "seguir", "endereco": "Rua Dois, 225"}
    da_educacao = "1123.12.122.0001.2069.33901400"
    for mandado, frase in (({"dotacao": da_educacao}, "esta dotação é de outra secretaria"), ({"dotacao": "outra", "dotacao_mais": da_educacao}, "esta dotação é de outra secretaria"),
                           ({"dotacao_mais": da_educacao}, "esta dotação é de outra secretaria"), ({"dotacao": "outra", "dotacao_mais": "2069"}, "começa pelo número da unidade")):
        volta = envia(**certo | mandado)
        assert volta["statusCode"] == 400 and frase in html.unescape(volta["body"]), mandado
    assert envia(acao="verba", so="verba", dotacao="outra", dotacao_mais=da_educacao)["statusCode"] == 400
    gravado = lambda: [json.dumps(l["valor"]) for l in con.execute("SELECT valor FROM complemento_do_pedido WHERE assunto = 'dotacao'").fetchall()]
    assert not any('"1123.' in v for v in gravado())
    assert envia(**certo)["statusCode"] == 303 and any("1131.10.301.0016.2110" in v for v in gravado())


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
    assert _campos(corpo)["dotacao"] == "outra" and "Procure a verba." in corpo
    certo = _campos(corpo) | {"token": tok(chefia), "processo": numero, "acao": "seguir", "endereco": "Rua Dois, 225", "dotacao": "outra"}
    vazia = tratar(fonte, "/completar", "POST", certo | {"dotacao_outra": "", "acao": "confirmar"}, sessao=chefia)
    assert vazia["statusCode"] == 400 and re.search(r"data-pergunta-do-que-falta.*?Verba.*?deseja seguir sem preencher", vazia["body"], re.S), "a página pergunta antes de seguir sem a verba"
    for escrito, frase in (("2069", "começa pelo número da unidade"), ("1021", "começa pelo número da unidade"), ("material de consumo", "começa pelo número da unidade")):
        volta = tratar(fonte, "/completar", "POST", certo | {"dotacao_outra": escrito}, sessao=chefia)
        assert volta["statusCode"] == 400 and frase in html.unescape(volta["body"]), escrito
    codigo = "1021.04.122.0001.2001.33903000"
    assert tratar(fonte, "/completar", "POST", certo | {"dotacao_outra": codigo}, sessao=chefia)["statusCode"] == 303
    assert f"A dotação indicada para a despesa é a {codigo}." in tratar(fonte, "/compra", consulta=f"processo={numero}", sessao=chefia)["body"]


def test_a_pagina_recusada_guarda_tudo_o_que_a_pessoa_enviou(con, fonte, saude, pedido):  # noqa: F811
    """O campo que o sistema também preenche volta com o que ela enviou, a verba que saiu das opções vai para a lista das acrescentadas, e o modelo não é perguntado de novo por cima."""
    pede = {"token": tok(saude), "processo": pedido}
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    ruim = _campos(corpo) | pede | {"acao": "confirmar", "data": "2020-01-01", "motivo": "O motivo que a pessoa escreveu.", "endereco": "Rua da Pessoa, 77", "v1": "cor", "v1n0": "azul", "v1q0": ""}
    volta = tratar(fonte, "/completar", "POST", ruim | {"plano": "fora", "dotacao": "1131.10.301.0016.2110.33903000"}, sessao=saude)
    assert volta["statusCode"] == 400 and " data-perguntar" not in volta["body"] and 'data-mexeu="motivo dotacao plano"' in volta["body"]
    voltou = _campos(volta["body"])
    assert (voltou["motivo"], voltou["endereco"], voltou["plano"]) == ("O motivo que a pessoa escreveu.", "Rua da Pessoa, 77", "fora")
    assert voltou["dotacao"] == "outra" and 'name="dotacao_mais" value="1131.10.301.0016.2110.33903000"' in volta["body"] and 'data-verba="1131.10.301.0016.2110.33903000"' in volta["body"]
    assert tela_do_complemento.do_formulario(ruim)["variacoes"][0]["partes"] == [{"nome": "azul", "quantidade": ""}]      # o nome sem quantidade também volta
    assert con.execute("SELECT count(*) AS n FROM complemento_do_pedido WHERE confirmado").fetchone()["n"] == 0


def test_a_resposta_da_pagina_da_compra_aberta_antes_ainda_grava(con, fonte, saude, pedido):  # noqa: F811
    corpo = tratar(fonte, "/completar", consulta=f"processo={pedido}", sessao=saude)["body"]
    enviado = _campos(corpo) | {"endereco": "Rua Dois, 225", "aconteceu": "contrato", "dotacao": "outra", "dotacao_outra": "1131.10.301.0016.2110.33903000"}
    assert tratar(fonte, "/completar", "POST", {"token": tok(saude), "processo": pedido, "acao": "seguir", **enviado}, sessao=saude)["statusCode"] == 303
    _pesquisou(con, pedido, medidas_de_mentira.PESQUISA)
    r = tratar(fonte, "/completar", "POST", {"token": tok(saude), "processo": pedido, "acao": "precos", "medida_i1_pecas": "A empresa"}, sessao=saude)
    assert r["statusCode"] == 303 and "feito=precos" in str(r["headers"])
    quem = con.execute("SELECT id FROM usuario WHERE email LIKE 'saude@%'").fetchone()["id"]
    ditas = {m["chave"]: m["resposta"] for m in fonte.compra(quem, int(pedido))["objeto"]["medidas"]}
    assert ditas["i1_pecas"] == "A empresa" and ditas["i1_visitas_por_mes"] == ""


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
    monkeypatch.setattr(tela, "perguntar_ao_modelo", lambda perguntas, falhas: {"dotacao": "DOTACOES: 2, 1, 3"})
    trocado = tratar(fonte, "/completar", "POST", pede | {"acao": "modelo"}, sessao=saude)["body"]
    assert re.search(r'name="dotacao" type="radio" value="1131[\d.]+" checked', trocado)
    con.execute("RESET ROLE")                                       # a pesquisa das medidas quem grava é outra peça
    _pesquisou(con, novo, medidas_de_mentira.PESQUISA)
    con.execute(f'SET ROLE "{como_no_ar}"')
    con.commit()
    corpo = tratar(fonte, "/completar", consulta=f"processo={novo}", sessao=saude)["body"]
    enviado = _campos(corpo) | {"medida_i1_pecas": "A empresa", "endereco": "Rua Dois, 225", "aconteceu": "contrato", "dotacao": "outra", "dotacao_outra": "1131.10.301.0016.2110.33903000"}
    r = tratar(fonte, "/completar", "POST", pede | enviado | {"acao": "seguir"}, sessao=saude)
    assert r["statusCode"] == 303, re.findall(r"Nada foi gravado: [^<]*", r["body"])
    assert tratar(fonte, "/completar", "POST", pede | {"acao": "precos", "medida_i1_pecas": "A prefeitura"}, sessao=saude)["statusCode"] == 303
    quem, central = (con.execute("SELECT id FROM usuario WHERE email = %s", (f"{n}@teste.invalid",)).fetchone()["id"] for n in ("saude", "central"))
    duas = {"acao": "verba", "so": "verba", "dotacao": "outra", "dotacao_mais": "1131.10.301.0016.2110.33903000|1131.10.301.0016.2110.33903900"}
    assert tratar(fonte, "/completar", "POST", pede | duas, sessao=saude)["headers"]["location"].endswith(f"/compra?processo={novo}&feito=verba")
    assert len(fonte.compra(quem, int(novo))["pedido"]["dotacao"]["verbas"]) == 2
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
