"""A busca fora de Contagem (contato/busca_fora_de_contagem.py e contato/compra_de_fora.py, migração 0025), com respostas gravadas do portal
no formato que ele devolve (campos conferidos em 19/12/2026 contra https://www.pncp.gov.br/api/search/) e sem rede. O banco é o Postgres de
teste, pelas mesmas operações que o leitor de fora da rede chama.

Cobre: a compra de fora gravada com origem, esfera, município e UF (e sem duplicar), a recusa de órgão da lista do cliente, a ordem (Minas antes
do resto do país, semelhança e depois a publicação mais recente, só de 2024 em diante), a busca só quando Contagem não tem compra parecida
ou (Decisão 16) quando falta o tipo pedido, a chave desligável, o federal sempre, o que já está guardado não ser baixado de novo, o material de
fora separado do de Contagem com a indicação, e o portal que falha sem derrubar a resposta de Contagem."""
from __future__ import annotations

import json
import urllib.parse

import pytest

from contato import acesso_do_piloto as acesso
from contato import base_de_leitura, db
from contato import busca_fora_de_contagem as busca
from contato import documentos_da_compra_leitor as leitor
from contato.lambdas import EventoInvalido, compras_banco
from tests import documentos_de_mentira as mentira
from tests.test_base_de_leitura import MUNICIPIO, TR, ETP, _compra_com_partes, _parte, _texto

OUTRO = "18602011000107"          # Patos de Minas, fora da lista do cliente
BRASIL = "01611213000112"         # Ouroeste (SP)
UNIAO = "00394452000103"          # Comando do Exército
CONTAGEM_LISTADA = "18715508000131"   # a Prefeitura de Contagem (a TransCon, 08435854000102, saiu da lista pela migração 0026)


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    yield conexao
    conexao.close()


@pytest.fixture
def usuario(con):
    return acesso.criar_usuario(con, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central", senha_clara="c" * 20)


def item(cnpj: str, ano: int, seq: int, objeto: str, *, uf="MG", esfera="M", municipio="Patos de Minas", publicada="2025-06-01T10:00:00",
         cancelado=False) -> dict:
    return {"numero_controle_pncp": f"{cnpj}-1-{seq:06d}/{ano}", "orgao_cnpj": cnpj, "orgao_nome": f"ORGAO {cnpj}", "unidade_nome": "UNIDADE",
            "unidade_codigo": "1", "ano": str(ano), "numero": str(seq), "modalidade_licitacao_id": "6", "modalidade_licitacao_nome": "Pregão - Eletrônico",
            "description": objeto, "situacao_nome": "Divulgada", "cancelado": cancelado, "data_publicacao_pncp": publicada,
            "data_atualizacao_pncp": publicada, "esfera_id": esfera, "municipio_nome": municipio, "uf": uf, "codigo_ibge": "3148004",
            "item_url": f"/compras/{cnpj}/{ano}/{seq}", "document_type": "edital"}


def lista_de(tipo_id: int, nome: str, n: int = 1) -> list[dict]:
    return [{"sequencialDocumento": n, "tipoDocumentoId": tipo_id, "tipoDocumentoNome": nome, "titulo": f"{nome}.pdf", "statusAtivo": True}]


class Portal:
    """O portal gravado. `busca` mapeia o filtro de esfera e UF ao que ele devolve, `arquivos` a chave da compra à lista, `corpos` ao arquivo."""

    def __init__(self):
        self.busca: dict[tuple, list[dict]] = {}
        self.arquivos: dict[str, list[dict]] = {}
        self.corpos: dict[str, bytes] = {}
        self.pedidos: list[str] = []
        self.falhas: list = []           # cada item: um código HTTP ou uma exceção, entregue ao próximo pedido

    def __call__(self, url: str, maximo: int):
        self.pedidos.append(url)
        if self.falhas:
            f = self.falhas.pop(0)
            if isinstance(f, Exception):
                raise f
            return f, b"", False
        assert url.startswith("https://www.pncp.gov.br/"), url
        p = urllib.parse.urlsplit(url)
        q = dict(urllib.parse.parse_qsl(p.query))
        if p.path == "/api/search/":
            chave = (q.get("esferas"), q.get("ufs"))
            achadas = [i for i in self.busca.get(chave, []) if i["document_type"] == q.get("tipos_documento") and all(w.lower() in i["description"].lower() for w in q["q"].split())]
            return 200, json.dumps({"items": achadas, "total": len(achadas)}).encode(), False
        partes = p.path.split("/")
        if partes[-1] == "arquivos":
            chave = f"{partes[5]}-{'2' if partes[6] == 'contratos' else '1'}-{int(partes[8]):06d}/{partes[7]}"
            return 200, json.dumps(self.arquivos.get(chave, [])).encode(), False
        chave = f"{partes[5]}-{'2' if partes[6] == 'contratos' else '1'}-{int(partes[8]):06d}/{partes[7]}#{partes[10]}"
        return 200, self.corpos[chave], False


# A separação reconhece o termo e o estudo pelos assuntos, e por isso o texto de mentira tem de tratar deles
O_TERMO, O_ESTUDO, O_EDITAL = mentira.arquivo(mentira.termo("TERMO DE REFERÊNCIA")), mentira.arquivo(mentira.estudo()), mentira.arquivo(mentira.edital())


def texto_tr(assunto: str) -> str:
    return O_TERMO.replace("canecas de louça esmaltada", assunto)


def texto_etp(assunto: str) -> str:
    return O_ESTUDO.replace("canecas de louça esmaltada", assunto)


def montar(con, portal: Portal, **extra) -> busca.Contexto:
    ritmo = leitor.Ritmo(lambda s: portal.pedidos.append(f"espera {s:.1f}"), lambda: 0.0)
    return busca.Contexto(banco=lambda op, args: compras_banco.executar(con, op, args), baixar=portal, ritmo=ritmo,
                          ler_texto=lambda corpo: corpo.decode(), ano_de_hoje=2026, **extra)


def prepara(portal: Portal, esfera_uf, item_, tipo_id, nome, texto):
    portal.busca.setdefault(esfera_uf, []).append(item_)
    chave = item_["numero_controle_pncp"]
    portal.arquivos[chave] = lista_de(tipo_id, nome)
    portal.corpos[f"{chave}#1"] = texto.encode()


def compras_gravadas(con):
    return {r["chave_origem"]: dict(r) for r in con.execute(
        "SELECT chave_origem, origem, esfera, municipio, uf, codigo_ibge FROM compra_publicada_do_orgao WHERE origem = 'busca_fora'").fetchall()}


def contagem_com_cafe(con):
    return _compra_com_partes(con, MUNICIPIO, 10, "Aquisição de café torrado e moído para as secretarias", _parte(TR, 1, [_texto(1), _texto(2)]))


# --------------------------------------------------------------------------------------------------------------- o banco

def test_gravar_a_compra_de_fora_com_esfera_e_municipio_sem_duplicar(con):
    c = busca.compra_do_item(item(OUTRO, 2025, 113, "Limpeza de piscina"))
    assert compras_banco.executar(con, "compra_de_fora.gravar", {"compra": c})["gravada"] is True
    assert compras_banco.executar(con, "compra_de_fora.gravar", {"compra": c})["gravada"] is False
    (linha,) = compras_gravadas(con).values()
    assert (linha["origem"], linha["esfera"], linha["municipio"], linha["uf"], linha["codigo_ibge"]) == ("busca_fora", "municipal", "Patos de Minas", "MG", "3148004")
    assert con.execute("SELECT count(*) AS n FROM compra_publicada_do_orgao").fetchone()["n"] == 1


def test_recusa_orgao_da_lista_do_cliente_esfera_e_uf_faltando(con):
    ok = busca.compra_do_item(item(OUTRO, 2025, 1, "x"))
    for ruim in ({**ok, "cnpj_orgao": MUNICIPIO, "chave_origem": f"{MUNICIPIO}-1-000001/2025"}, {**ok, "esfera": None}, {**ok, "uf": None}, {**ok, "chave_origem": "abc"},
                 {**ok, "campo_novo": 1}):
        with pytest.raises(EventoInvalido):
            compras_banco.executar(con, "compra_de_fora.gravar", {"compra": ruim})
    assert compras_gravadas(con) == {}


def test_a_compra_de_fora_nao_entra_na_rotina_nem_na_contagem_de_contagem(con):
    contagem_com_cafe(con)
    compras_banco.executar(con, "compra_de_fora.gravar", {"compra": busca.compra_do_item(item(OUTRO, 2025, 1, "x"))})
    pendentes = compras_banco.executar(con, "documentos_da_compra.pendentes", {})["compras"]
    assert all(not c["chave_compra"].startswith(OUTRO) for c in pendentes)
    assert compras_banco.executar(con, "documentos_da_compra.contar", {})["compras"] == 1


def test_semelhanca_e_as_palavras_da_mais_rara_para_a_mais_comum(con):
    contagem_com_cafe(con)
    r = compras_banco.executar(con, "compra_de_fora.semelhanca", {"objeto": "Aquisição de café torrado e piscina", "candidatas": [
        {"chave_compra": "a", "objeto": "compra de piscina e cafe torrado", "cnpj_orgao": OUTRO},
        {"chave_compra": "b", "objeto": "limpeza", "cnpj_orgao": MUNICIPIO}]})
    pesos = {p["palavra"]: p["peso"] for p in r["palavras_do_pedido"]}
    assert pesos["piscina"] > 0 and pesos["piscina"] >= max(pesos.values()) - 1e-9    # a palavra que nenhum documento de Contagem tem pesa o máximo
    ordem = [p["palavra"] for p in r["palavras_do_pedido"]]
    assert ordem[0] == "piscina" or pesos[ordem[0]] == pesos["piscina"]
    assert all(pesos[a] >= pesos[b] for a, b in zip(ordem, ordem[1:]))
    a, b = r["candidatas"]
    assert a["semelhanca"] > b["semelhanca"] and a["de_contagem"] is False and b["de_contagem"] is True


def test_semelhanca_da_candidata_usa_a_regra_do_radical(con):
    """A mesma conta da base de leitura: usina no pedido e usinado na candidata só batem pelo radical e contam a fração."""
    contagem_com_cafe(con)
    r = compras_banco.executar(con, "compra_de_fora.semelhanca", {"objeto": "usina nuclear", "candidatas": [
        {"chave_compra": "a", "objeto": "concreto usinado a quente", "cnpj_orgao": OUTRO},
        {"chave_compra": "b", "objeto": "manutenção de usinas", "cnpj_orgao": OUTRO}]})
    a, b = r["candidatas"]
    assert a["semelhanca"] == pytest.approx(base_de_leitura.FRACAO_DO_SO_RADICAL * b["semelhanca"], abs=1e-4) and b["semelhanca"] > 0


# ------------------------------------------------------------------------------------------------------------ a busca

def test_contagem_sem_compra_parecida_busca_primeiro_em_minas_e_guarda_com_a_origem(con, usuario):
    contagem_com_cafe(con)
    p = Portal()
    prepara(p, ("M", "MG"), item(OUTRO, 2025, 113, "Limpeza e tratamento de piscina"), 4, "Termo de Referência", texto_tr("limpeza de piscina"))
    prepara(p, ("M", None), item(BRASIL, 2025, 70, "Limpeza de piscina em Ouroeste", uf="SP", municipio="Ouroeste"), 4, "Termo de Referência", texto_tr("piscina"))
    r = busca.buscar(montar(con, p), usuario, tipo=TR, objeto="Limpeza de piscina", incluir_federal=False)
    assert r["sinal"]["contagem_tem_compra_parecida"] is False
    assert r["busca_fora"]["rodou"] is True and r["busca_fora"]["grupos"][0]["etapa"] == "MG" and r["busca_fora"]["grupos"][0]["chave_compra"] == f"{OUTRO}-1-000113/2025"
    assert not any("ufs=" not in u and "esferas=M" in u for u in p.pedidos if "/api/search/" in u)      # a busca do resto do pais nem rodou
    assert r["compras_parecidas"] == [] and r["trechos"] == []                                          # a lista de Contagem fica sem material de fora
    (compra,) = r["outra_esfera"]["compras_parecidas"]
    assert (compra["origem"], compra["esfera"], compra["municipio"], compra["uf"]) == ("busca_fora", "municipal", "Patos de Minas", "MG")
    assert {t["origem"] for t in r["outra_esfera"]["trechos"]} == {"busca_fora"} and r["outra_esfera"]["trechos"][0]["uf"] == "MG"
    assert list(compras_gravadas(con)) == [f"{OUTRO}-1-000113/2025"]
    assert con.execute("SELECT esfera FROM documento_da_compra WHERE chave_compra = %s", (f"{OUTRO}-1-000113/2025",)).fetchone()["esfera"] == "municipal"


def test_pausa_de_3_segundos_entre_pedidos_e_host_com_www(con, usuario):
    p = Portal()
    prepara(p, ("M", "MG"), item(OUTRO, 2025, 113, "Limpeza de piscina"), 4, "Termo de Referência", texto_tr("piscina"))
    esperas = []
    ritmo = leitor.Ritmo(lambda s: esperas.append(s), lambda: 0.0)
    ctx = busca.Contexto(banco=lambda op, a: compras_banco.executar(con, op, a), baixar=p, ritmo=ritmo, ler_texto=lambda b: b.decode())
    busca.buscar(ctx, usuario, tipo=TR, objeto="Limpeza de piscina", incluir_federal=False)
    n = len([u for u in p.pedidos if u.startswith("https://www.pncp.gov.br/")])
    assert n >= 3 and len(esperas) == n - 1 and all(s == 3.0 for s in esperas)


def test_resto_do_pais_so_quando_minas_nao_tem(con, usuario):
    p = Portal()
    prepara(p, ("M", None), item(BRASIL, 2025, 70, "Limpeza de piscina em Ouroeste", uf="SP", municipio="Ouroeste"), 4, "Termo de Referência", texto_tr("piscina"))
    r = busca.buscar(montar(con, p), usuario, tipo=TR, objeto="Limpeza de piscina", incluir_federal=False)
    assert [g["etapa"] for g in r["busca_fora"]["grupos"]] == ["MG", "Brasil"]
    assert r["busca_fora"]["grupos"][1]["achou"] is True and r["outra_esfera"]["compras_parecidas"][0]["uf"] == "SP"


def test_ordem_semelhanca_depois_publicacao_e_so_de_2024_em_diante(con, usuario):
    p = Portal()
    antiga = item(OUTRO, 2023, 5, "Limpeza de piscina", publicada="2023-03-01T10:00:00")
    recente = item("18008193000192", 2025, 46, "Limpeza de piscina municipal e quadras", publicada="2025-12-01T10:00:00")
    velha = item("18242784000120", 2024, 26, "Limpeza de piscina", publicada="2024-03-11T10:00:00")
    nova = item("17935412000116", 2025, 111, "Limpeza de piscina", publicada="2025-11-05T10:00:00")
    for i in (antiga, recente, velha, nova):
        prepara(p, ("M", "MG"), i, 4, "Termo de Referência", texto_tr("piscina"))
    r = busca.buscar(montar(con, p), usuario, tipo=TR, objeto="Limpeza de piscina", incluir_federal=False)
    assert r["busca_fora"]["grupos"][0]["chave_compra"] == recente["numero_controle_pncp"]      # empate de semelhança (a medida cobre as palavras do pedido): a mais recente
    assert antiga["numero_controle_pncp"] not in compras_gravadas(con)                         # 2023 nunca é tentada
    assert not any(f"orgaos/{OUTRO}" in u for u in p.pedidos)


def test_compra_sem_o_tipo_pedido_passa_para_a_proxima(con, usuario):
    p = Portal()
    sem = item(OUTRO, 2025, 113, "Limpeza de piscina", publicada="2025-12-01T10:00:00")
    com = item("17935412000116", 2025, 111, "Limpeza de piscina", publicada="2025-01-01T10:00:00")
    prepara(p, ("M", "MG"), sem, 2, "Edital", "EDITAL DE PREGAO\nobjeto limpeza de piscina\f2 texto qualquer do edital aqui")
    prepara(p, ("M", "MG"), com, 4, "Termo de Referência", texto_tr("piscina"))
    r = busca.buscar(montar(con, p), usuario, tipo=TR, objeto="Limpeza de piscina", incluir_federal=False)
    g = r["busca_fora"]["grupos"][0]
    assert g["chave_compra"] == com["numero_controle_pncp"] and g["tentadas"] == [sem["numero_controle_pncp"], com["numero_controle_pncp"]]
    assert any(f"orgaos/{OUTRO}/compras/2025/113/arquivos/1" in u for u in p.pedidos)     # o edital tambem e lido (o termo costuma ir dentro dele), e nao tem parte de termo


def test_o_termo_publicado_como_outros_documentos_e_achado_pelo_titulo(con, usuario):
    # 24/12/2026: o órgão que publica o termo com outro tipo ficava sem ele aqui também, como na leitura das compras de Contagem
    p = Portal()
    compra = item(OUTRO, 2025, 113, "Limpeza de piscina")
    chave = compra["numero_controle_pncp"]
    p.busca[("M", "MG")] = [compra]
    p.arquivos[chave] = [{**lista_de(16, "Outros Documentos", 1)[0], "titulo": "Relatorio de analise do termo de referencia.pdf"},
                         {**lista_de(16, "Outros Documentos", 2)[0], "titulo": "TERMO_DE_REFER_NCIA_piscina.pdf"}, *lista_de(2, "Edital", 3)]
    p.corpos = {f"{chave}#2": texto_tr("piscina").encode(), f"{chave}#3": b"EDITAL DE PREGAO\nobjeto limpeza de piscina"}
    r = busca.buscar(montar(con, p), usuario, tipo=TR, objeto="Limpeza de piscina", incluir_federal=False)
    assert r["busca_fora"]["grupos"][0]["chave_compra"] == chave
    assert [u.rsplit("/", 1)[1] for u in p.pedidos if "/arquivos/" in u] == ["2", "3"]


def test_o_termo_que_traz_um_quarto_do_objeto_e_aceito_na_compra_de_outro_orgao(con, usuario):
    # 25/12/2026: o objeto tem 10 palavras próprias e o termo traz 3. Com a exigência de Contagem, de um terço, ele ficaria duvidoso e não chegaria a quem escreve
    p = Portal()
    prepara(p, ("M", "MG"), item(OUTRO, 2025, 113, mentira.OBJETO_QUASE_DE_OUTRA_COMPRA), 4, "Termo de Referência", O_TERMO)
    r = busca.buscar(montar(con, p), usuario, tipo=TR, objeto="Canecas", incluir_federal=False)
    assert r["busca_fora"]["grupos"][0]["achou"] is True
    assert [l["separacao"] for l in con.execute("SELECT separacao FROM parte_do_documento_da_compra WHERE vigente").fetchall()] == ["segura"]


def test_o_texto_com_documentos_de_fora_e_o_que_parou_no_teto_ficam_marcados_como_cortados(con, usuario, monkeypatch):
    from contato import documentos_da_compra, referencia_ao_plano
    from contato import partes_do_documento_da_compra as partes
    p = Portal()
    for seq, publicada in ((113, "2025-01-01T10:00:00"), (114, "2025-12-01T10:00:00")):   # a 114 vem primeiro, não serve, e a busca passa à 113
        prepara(p, ("M", "MG"), item(OUTRO, 2025, seq, "Limpeza de piscina", publicada=publicada), 2, "Edital",
                f"EDITAL DE PREGAO {seq}\nlimpeza de piscina\f" + texto_tr("piscina"))
    ctx = montar(con, p)
    inteiro = len(texto_tr("piscina")) + len("EDITAL DE PREGAO 113\nlimpeza de piscina\f") + partes.FOLGA_DO_TETO
    for modulo in (busca, documentos_da_compra):
        monkeypatch.setattr(modulo, "MAXIMO_DO_TEXTO", inteiro)
    # a 113 é um ZIP com 2 documentos que a leitura não abriu, e o texto da 114 passa do teto do banco
    ctx.ler_texto = lambda corpo: (referencia_ao_plano.TextoLido(None, corpo.decode(), documentos_de_fora=2) if b"PREGAO 113" in corpo else corpo.decode() + "e mais " * 40)
    busca.buscar(ctx, usuario, tipo=TR, objeto="Limpeza de piscina", incluir_federal=False)
    linhas = con.execute("SELECT d.chave_compra, t.truncado, d.motivo, p.separacao FROM documento_da_compra d JOIN texto_do_documento_da_compra t USING (chave_compra, sequencial_documento) "
                         "JOIN parte_do_documento_da_compra p USING (chave_compra, sequencial_documento) WHERE p.tipo = %s ORDER BY 1", (TR,)).fetchall()
    assert [tuple(l) for l in linhas] == [
        (f"{OUTRO}-1-000113/2025", True, "2 documento(s) de dentro do arquivo compactado ficaram sem ler", "segura"), (f"{OUTRO}-1-000114/2025", True, None, "duvidosa")]


def test_termo_dentro_do_pdf_do_edital_serve(con, usuario):
    p = Portal()
    dentro = item(OUTRO, 2025, 120, "Aquisicao de computadores desktop")
    prepara(p, ("M", "MG"), dentro, 2, "Edital", "EDITAL DE PREGAO\nobjeto computadores\f" + texto_tr("computadores desktop"))
    r = busca.buscar(montar(con, p), usuario, tipo=TR, objeto="Aquisicao de computadores desktop", incluir_federal=False)
    assert r["busca_fora"]["grupos"][0]["chave_compra"] == dentro["numero_controle_pncp"]
    assert {t["tipo_da_parte"] for t in r["outra_esfera"]["trechos"]} == {TR}


def test_nao_baixa_de_novo_o_que_ja_esta_guardado(con, usuario):
    p = Portal()
    prepara(p, ("M", "MG"), item(OUTRO, 2025, 113, "Limpeza de piscina"), 4, "Termo de Referência", texto_tr("piscina"))
    busca.buscar(montar(con, p), usuario, tipo=TR, objeto="Limpeza de piscina", incluir_federal=False)
    antes = len(p.pedidos)
    r = busca.buscar(montar(con, p), usuario, tipo=TR, objeto="Limpeza de piscina", incluir_federal=False)
    assert len(p.pedidos) == antes and r["busca_fora"]["grupos"][0]["ja_guardada"] is True and r["busca_fora"]["pedidos_ao_portal"] == 0
    assert r["outra_esfera"]["trechos"]


def test_contagem_tem_parecida_com_o_tipo_nao_busca_municipio_mas_busca_federal(con, usuario):
    contagem_com_cafe(con)
    p = Portal()
    prepara(p, ("F", None), item(UNIAO, 2025, 9, "Aquisição de café torrado", uf="GO", esfera="F", municipio="Cristalina"), 4, "Termo de Referência", texto_tr("cafe torrado"))
    r = busca.buscar(montar(con, p), usuario, tipo=TR, objeto="café torrado e moído")
    assert r["sinal"]["contagem_tem_compra_parecida"] and r["sinal"]["tem_documento_do_tipo"]
    assert [g["grupo"] for g in r["busca_fora"]["grupos"]] == ["federal"]
    assert not any("esferas=M" in u for u in p.pedidos)
    (c,) = [c for c in r["outra_esfera"]["compras_parecidas"] if c["origem"] == "busca_fora"]
    assert (c["esfera"], c["uf"]) == ("federal", "GO") and r["compras_parecidas"][0]["origem"] == "contagem"
    assert con.execute("SELECT esfera FROM documento_da_compra WHERE chave_compra = %s", (f"{UNIAO}-1-000009/2025",)).fetchone()["esfera"] == "federal"


def test_decisao_16_busca_fora_quando_falta_o_tipo_e_a_chave_desliga(con, usuario):
    contagem_com_cafe(con)                    # Contagem tem o termo de referencia do cafe, e nenhum estudo tecnico
    p = Portal()
    prepara(p, ("M", "MG"), item(OUTRO, 2025, 7, "Aquisição de café torrado e moído"), 7, "Estudo Técnico Preliminar", texto_etp("cafe torrado e moido"))
    desligada = busca.buscar(montar(con, p), usuario, tipo=ETP, objeto="café torrado e moído", incluir_federal=False, buscar_fora_se_faltar_o_tipo=False)
    assert desligada["sinal"]["contagem_tem_compra_parecida"] and desligada["busca_fora"]["grupos"] == [] and p.pedidos == []
    ligada = busca.buscar(montar(con, p), usuario, tipo=ETP, objeto="café torrado e moído", incluir_federal=False)
    g = ligada["busca_fora"]["grupos"][0]
    assert "Decisao 16" in g["motivo_de_rodar"] and g["achou"] is True
    assert ligada["trechos"] == [] and ligada["outra_esfera"]["trechos"][0]["tipo_da_parte"] == "estudo_tecnico"       # de Contagem nada, de fora com origem
    assert ligada["compras_parecidas"][0]["origem"] == "contagem" and ligada["compras_parecidas"][0]["tem_documento_do_tipo"] is False


def test_a_chave_vem_ligada_por_padrao():
    assert busca.DECISAO_16 is True


def test_orgao_da_lista_do_cliente_nao_vira_material_de_fora(con, usuario):
    p = Portal()
    prepara(p, ("M", "MG"), item(CONTAGEM_LISTADA, 2025, 4, "Limpeza de piscina", municipio="Contagem"), 4, "Termo de Referência", texto_tr("piscina"))
    r = busca.buscar(montar(con, p), usuario, tipo=TR, objeto="Limpeza de piscina", incluir_federal=False)
    assert compras_gravadas(con) == {} and r["busca_fora"]["grupos"][0]["achou"] is False


def test_portal_bloqueia_a_resposta_de_contagem_sai_com_o_aviso(con, usuario):
    contagem_com_cafe(con)
    p = Portal()
    p.falhas = [429]
    ctx = montar(con, p)
    r = busca.buscar(ctx, usuario, tipo=ETP, objeto="café torrado e moído")
    assert r["busca_fora"]["rodou"] is False and "429" in r["busca_fora"]["aviso"]
    assert r["sinal"]["contagem_tem_compra_parecida"] is True and r["compras_parecidas"][0]["origem"] == "contagem"
    assert len(p.pedidos) == 1 and compras_gravadas(con) == {}                     # parou no primeiro 429, sem tentar de novo


def test_conexao_derrubada_e_tentada_uma_vez_e_depois_vira_aviso(con, usuario):
    p = Portal()
    prepara(p, ("M", "MG"), item(OUTRO, 2025, 113, "Limpeza de piscina"), 4, "Termo de Referência", texto_tr("piscina"))
    p.falhas = [ConnectionResetError("reset")]
    ok = busca.buscar(montar(con, p), usuario, tipo=TR, objeto="Limpeza de piscina", incluir_federal=False)
    assert ok["busca_fora"]["rodou"] is True and ok["busca_fora"]["grupos"][0]["achou"] is True
    p2 = Portal()
    p2.falhas = [ConnectionResetError("a"), ConnectionResetError("b")]
    r = busca.buscar(montar(con, p2), usuario, tipo=TR, objeto="Desentupimento de esgoto", incluir_federal=False)
    assert r["busca_fora"]["rodou"] is False and "duas vezes" in r["busca_fora"]["aviso"]


def test_guarda_de_qualidade_do_texto_recusa_o_arquivo(con, usuario):
    p = Portal()
    prepara(p, ("M", "MG"), item(OUTRO, 2025, 113, "Limpeza de piscina"), 4, "Termo de Referência", texto_tr("piscina"))
    r = busca.buscar(montar(con, p, aceita_texto=lambda t: False), usuario, tipo=TR, objeto="Limpeza de piscina", incluir_federal=False)
    assert r["busca_fora"]["grupos"][0]["achou"] is False and compras_gravadas(con) == {}


# ------------------------------------------------------------------------------------------------------ contrato de órgão federal

def contrato(cnpj: str, ano: int, seq: int, objeto: str) -> dict:
    return {**item(cnpj, ano, seq, objeto, uf="DF", esfera="F", municipio="Brasília"), "numero_controle_pncp": f"{cnpj}-2-{seq:06d}/{ano}",
            "document_type": "contrato", "item_url": f"/contratos/{cnpj}/{ano}/{seq}"}


def test_contrato_federal_entra_com_esfera_numa_parte_so_e_so_na_etapa_federal(con, usuario):
    portal = Portal()
    c = contrato(UNIAO, 2025, 77, "Contratação de serviço de vigilância patrimonial armada")
    portal.busca[("F", None)] = [c]
    portal.arquivos[c["numero_controle_pncp"]] = [{"sequencialDocumento": 1, "tipoDocumentoNome": "Termo Aditivo", "titulo": "aditivo.pdf"},
                                                  {"sequencialDocumento": 2, "tipoDocumentoNome": "Contrato", "titulo": "contrato.pdf"}]
    portal.corpos[c["numero_controle_pncp"] + "#2"] = ("CONTRATO Nº 77/2025\nCláusula primeira: vigilância patrimonial armada.\f"
                                                        "Cláusula segunda: do preço e do pagamento.").encode()
    r = busca.buscar(montar(con, portal), usuario, tipo="contrato", objeto="Contratação de serviço de vigilância patrimonial armada")
    assert r["busca_fora"]["rodou"] and [g["grupo"] for g in r["busca_fora"]["grupos"]] == ["federal"]
    assert not any("esferas=M" in u for u in portal.pedidos if isinstance(u, str)), "contrato nao busca em municipio"
    assert any("tipos_documento=contrato" in u for u in portal.pedidos if isinstance(u, str))
    assert any(f"/orgaos/{UNIAO}/contratos/2025/77/arquivos" in u for u in portal.pedidos if isinstance(u, str))
    assert not any(u.endswith("/arquivos/1") for u in portal.pedidos if isinstance(u, str)), "o aditivo nao e contrato"
    (linha,) = compras_gravadas(con).values()
    assert (linha["esfera"], linha["uf"]) == (("federal", "DF"))
    partes = [dict(x) for x in con.execute("SELECT tipo, separacao, pagina_inicial, pagina_final FROM parte_do_documento_da_compra").fetchall()]
    assert partes == [{"tipo": "contrato", "separacao": "segura", "pagina_inicial": 1, "pagina_final": 2}]
    achados = r["outra_esfera"]["trechos"]
    assert achados and {t["esfera"] for t in achados} == {"federal"} and {t["tipo_da_parte"] for t in achados} == {"contrato"}
    # segunda busca: nada baixado de novo
    portal.pedidos.clear()
    r2 = busca.buscar(montar(con, portal), usuario, tipo="contrato", objeto="Contratação de serviço de vigilância patrimonial armada")
    assert r2["busca_fora"]["grupos"][0]["ja_guardada"] and not [u for u in portal.pedidos if isinstance(u, str) and "/arquivos" in u]


# --------------------------------------------------------------------------------------------------- a conferência da prova no ar

def _prova():
    import importlib.util
    from pathlib import Path
    pasta = Path(__file__).resolve().parent.parent / "scripts"
    import sys
    sys.path.insert(0, str(pasta))
    especificacao = importlib.util.spec_from_file_location("prova_da_busca_fora_de_contagem", pasta / "prova_da_busca_fora_de_contagem.py")
    modulo = importlib.util.module_from_spec(especificacao)
    especificacao.loader.exec_module(modulo)
    return modulo


def test_conferencia_no_ar_vale_o_grupo_do_resto_do_pais_quando_minas_nao_achou(con, usuario):
    prova = _prova()
    p = Portal()
    jacarei = item("46694139000183", 2026, 862, "Desentupimento de rede de esgoto", uf="SP", municipio="Jacareí")
    prepara(p, ("M", None), jacarei, 4, "Termo de Referência", texto_tr("desentupimento de rede de esgoto"))
    r = busca.buscar(montar(con, p), usuario, tipo=TR, objeto="Desentupimento de rede de esgoto", incluir_federal=False)
    etapas = [(g["grupo"], g["etapa"], g["achou"]) for g in r["busca_fora"]["grupos"]]
    assert etapas == [("municipal", "MG", False), ("municipal", "Brasil", True)]
    caso = next(c for c in prova.gabarito.CASOS if "desentupimento" in c["nome"])
    assert prova.confere_no_ar(caso, r) == []


def test_conferencia_no_ar_olha_o_grupo_federal_nos_casos_federais(con, usuario):
    prova = _prova()
    p = Portal()
    c = item(UNIAO, 2026, 5, "Contratação de serviços de vigilância patrimonial armada", uf="DF", esfera="F", municipio="Brasília")
    prepara(p, ("F", None), c, 7, "Estudo Técnico Preliminar", texto_etp("vigilância patrimonial armada"))
    r = busca.buscar(montar(con, p), usuario, tipo=ETP, objeto="Contratação de serviços de vigilância patrimonial armada", incluir_municipal=False)
    caso = next(c for c in prova.gabarito.CASOS if "vigilância" in c["nome"])
    assert prova.confere_no_ar(caso, r) == []
