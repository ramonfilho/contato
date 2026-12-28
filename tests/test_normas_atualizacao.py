"""A varredura dos decretos de Contagem (contato/normas_atualizacao.py, item 0.1.7), com páginas escritas aqui e sem rede.

Entrada: páginas falsas da lista pública e da página da norma (o JSON do componente legislacao.view-legislacao), uma pasta de
portfólio pequena num diretório temporário e um cliente falso que devolve essas páginas.
O que acontece: os testes conferem a leitura das páginas, as referências a outras normas, a comparação com o arquivo guardado, a
parada no bloqueio e no login, e a varredura inteira, com e sem gravar.
Saída: um teste reprova quando a varredura baixa o que não devia, deixa de baixar a norma que altera um decreto da base, muda a pasta
sem gravar ou grava depois de um bloqueio.
"""
from __future__ import annotations

import html
import io
import json
import urllib.error

import pytest

from contato import normas_atualizacao as na
from contato import normas_corte, recusas_no_banco
from tests.test_recusas_no_banco import dias_antes

LINK = "https://legislacao.contagem.mg.gov.br/legislacao/view/{}"


def pagina_da_norma(numero: int, reg: int, integra: str, ementa: str = "Dispõe sobre compras.", observacao: str = "",
                    data: str = "2026-12-02") -> str:
    foto = {"data": {"numero": str(numero), "data": data, "ementa": f"<p>{ementa}</p>", "integra": integra,
                     "observacao": observacao, "arquivo": f"DEC{numero}26.docx", "anexo": "", "reg": str(reg)},
            "memo": {"name": na.COMPONENTE_DA_NORMA}}
    outro = {"data": [], "memo": {"name": "layout.menu"}}
    return (f'<div wire:snapshot="{html.escape(json.dumps(outro), quote=True)}"></div>'
            f'<div wire:snapshot="{html.escape(json.dumps(foto), quote=True)}"></div>')


def pagina_da_lista(linhas: list[tuple[str, int, int, str, int]]) -> str:
    corpo = "".join(f"<tr><td>{t}</td><td>{n}</td><td>{a}</td><td>{e}</td><td><a href=\"{LINK.format(i)}\">Ver</a></td></tr>"
                    for t, n, a, e, i in linhas)
    return f"<table><tr><th>Tipo</th><th>Número</th><th>Ano</th><th>Ementa</th></tr>{corpo}</table>"


INTEGRA_10 = "<p>DECRETO Nº 10, DE 5 DE JANEIRO DE 2026</p><p>Art. 1º Fica instituído o plano de compras.</p><p>Art. 2º Este decreto entra em vigor.</p>"
INTEGRA_11 = "<p>DECRETO Nº 11, DE 2 DE DEZEMBRO DE 2026</p><p>Art. 1º Fica alterado o prazo do plano.</p><p>Art. 2º Este decreto entra em vigor.</p>"
OBS_10 = f'<p>Alterado pelo <a href="{LINK.format(205)}">Decreto nº 11, de 2 de dezembro de 2026</a></p>'


class Resposta:
    def __init__(self, corpo: bytes, url: str):
        self._corpo, self._url = corpo, url

    def read(self):
        return self._corpo

    def geturl(self):
        return self._url

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Aberto:
    """O abridor falso do urllib: devolve a página pedida pelo endereço, ou o erro programado."""

    def __init__(self, paginas: dict[str, str], erro_em: str | None = None, codigo: int = 429, login_em: str | None = None):
        self.paginas, self.erro_em, self.codigo, self.login_em = paginas, erro_em, codigo, login_em
        self.pedidos: list[str] = []

    def __call__(self, req, timeout=0):
        url = req.full_url
        self.pedidos.append(url)
        assert req.get_header("User-agent") == na.CLIENTE
        if self.erro_em and self.erro_em in url:
            raise urllib.error.HTTPError(url, self.codigo, "x", {}, io.BytesIO(b""))
        if self.login_em and self.login_em in url:
            return Resposta(b"<html>login</html>", na.BASE + "/login")
        if "/view/" in url and url not in self.paginas:       # a norma que o portal de mentira lista e não tem: ele diz que ela não existe
            raise urllib.error.HTTPError(url, 404, "x", {}, io.BytesIO(b""))
        return Resposta(self.paginas.get(url, "<table></table>").encode(), url)


def cliente(paginas: dict[str, str], **kw) -> na.Cliente:
    return na.Cliente(pausa=0, abre=Aberto(paginas, **kw), dorme=lambda s: None)


def portfolio(tmp_path):
    """A pasta mínima que o corte lê: a Lei 14.133 e o Decreto 10/2026 guardado como a varredura grava."""
    (tmp_path / "modelos_contagem" / "lei").mkdir(parents=True)
    (tmp_path / "modelos_contagem" / "lei" / "l14133.htm").write_bytes(b"<p>Art. 1 Lei um.</p><p>Art. 2 Lei dois.</p>")
    pasta = tmp_path / na.PASTA_DOS_DECRETOS
    pasta.mkdir()
    dados = na.le_norma(pagina_da_norma(10, 100, INTEGRA_10, data="2026-01-05"))
    (pasta / "decreto_10_2026.md").write_text(na.md_da_norma(dados, "decreto", 2026, "2026-12-01"), encoding="utf-8")
    registros, _ = normas_corte.cortar_a_pasta(tmp_path)
    normas_corte.gravar(registros, pasta / na.ARQUIVO_DOS_REGISTROS)
    return tmp_path


def paginas_do_portal(obs_10: str = OBS_10) -> dict[str, str]:
    return {
        na.LISTA.format(pagina=1): pagina_da_lista([
            ("Decreto", 12, 2026, "Dispõe sobre o registro de preços nas secretarias.", 206),
            ("Decreto", 11, 2026, "Altera o Decreto nº 10, de 5 de janeiro de 2026.", 205),
            ("Decreto", 10, 2026, "Institui o plano de compras.", 100),
        ]),
        na.NORMA.format(id=205): pagina_da_norma(11, 205, INTEGRA_11),
        na.NORMA.format(id=100): pagina_da_norma(10, 100, INTEGRA_10, observacao=obs_10, data="2026-01-05"),
    }


# ---------------------------------------------------------------------------------------------------------------------------------
# Leitura das páginas
# ---------------------------------------------------------------------------------------------------------------------------------
def test_le_norma_pega_o_componente_certo_entre_os_snapshots():
    d = na.le_norma(pagina_da_norma(11, 205, INTEGRA_11))
    assert d["numero"] == 11 and d["id"] == "205" and d["data"] == "2026-12-02" and "Art. 1º" in d["integra_html"]
    assert na.tipo_e_ano(d) == ("decreto", 2026)


def test_pagina_sem_o_componente_ou_sem_integra_falha_com_motivo():
    with pytest.raises(na.PaginaSemNorma):
        na.le_norma("<html>nada</html>")
    with pytest.raises(na.PaginaSemNorma):
        na.le_norma(pagina_da_norma(11, 205, ""))


def test_le_lista_tira_tipo_numero_ano_ementa_e_id():
    linhas = na.le_lista(paginas_do_portal()[na.LISTA.format(pagina=1)])
    assert [(x["tipo"], x["numero"], x["ano"], x["id"]) for x in linhas] == [("decreto", 12, 2026, 206), ("decreto", 11, 2026, 205),
                                                                              ("decreto", 10, 2026, 100)]


def test_md_da_norma_tem_o_formato_que_o_corte_le():
    md = na.md_da_norma(na.le_norma(pagina_da_norma(11, 205, INTEGRA_11)), "decreto", 2026, "2026-12-22")
    assert md.startswith("# Decreto 11/2026\n") and f"Link: {LINK.format(205)}" in md and "\nIntegra:\n" in md
    assert "Data Publicação: 02/12/2026" in md and md.rstrip().endswith("Voltar")


# ---------------------------------------------------------------------------------------------------------------------------------
# Referências
# ---------------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("texto, esperado", [
    ("revoga os Decretos nº 1.014, de 2023, e nº 1.577, de 2025", [("decreto", "", 1014, 2023), ("decreto", "", 1577, 2025)]),
    ("conforme o Dec. Nº 1705/2025", [("decreto", "", 1705, 2025)]),
    ("Lei Federal nº 14.133, de 1º de abril de 2021", [("lei", "federal", 14133, 2021)]),
    ("Decreto Federal nº 10.024, de 20 de setembro de 2019", [("decreto", "federal", 10024, 2019)]),
    ("no Decreto nº 424. de 24 de novembro de 2014, ou outro", [("decreto", "", 424, 2014)]),
    ("Decreto nº 1.517, de 9 setembro de 2026", [("decreto", "", 1517, 2026)]),
    ("nos termos da Lei Orgânica do Município", []),
])
def test_referencias(texto, esperado):
    assert [(r["tipo"], r["esfera"], r["numero"], r["ano"]) for r in na.referencias(texto)] == esperado


def test_so_ementa_com_verbo_de_alteracao_aponta_decreto_a_baixar():
    assert [r["numero"] for r in na.normas_que_a_ementa_altera("Altera o Decreto nº 10, de 2026.")] == [10]
    assert na.normas_que_a_ementa_altera("Regulamenta o Decreto nº 10, de 2026.") == []
    assert na.normas_que_a_ementa_altera("Altera o Decreto Federal nº 10.024, de 2019.") == []


def test_relacoes_da_observacao_trazem_a_norma_e_o_id():
    r = na.relacoes_da_observacao(OBS_10 + "<p>Regulamenta a Lei nº 1, de 2000</p>")
    assert len(r) == 1 and r[0]["relacao"] == "alterado" and r[0]["ids"] == ["205"]
    assert [(n["numero"], n["ano"]) for n in r[0]["normas"]] == [(11, 2026)]


def test_esta_na_base_so_para_decreto_de_contagem_e_lei_14133():
    base = {("lei", 14133, 2021): "l", ("decreto", 10, 2026): "decretos_contagem/decreto_10_2026.md"}
    assert na.esta_na_base({"tipo": "decreto", "esfera": "", "numero": 10, "ano": 2026}, base)
    assert na.esta_na_base({"tipo": "decreto", "esfera": "", "numero": 10, "ano": None}, base)
    assert na.esta_na_base({"tipo": "lei", "esfera": "federal", "numero": 14133, "ano": 2021}, base)
    assert not na.esta_na_base({"tipo": "decreto", "esfera": "federal", "numero": 10, "ano": 2026}, base)
    assert not na.esta_na_base({"tipo": "lei", "esfera": "municipal", "numero": 14133, "ano": 2021}, base)


# ---------------------------------------------------------------------------------------------------------------------------------
# Comparação
# ---------------------------------------------------------------------------------------------------------------------------------
def test_compara_md_ignora_espaco_e_acha_o_artigo_mudado():
    dados = na.le_norma(pagina_da_norma(10, 100, INTEGRA_10))
    antigo = na.md_da_norma(dados, "decreto", 2026, "2026-12-01")
    assert na.compara_md(antigo, antigo.replace("plano de compras", "plano  de\ncompras")) == {
        "integra": False, "observacoes": False, "artigos_mudados": []}
    mudado = na.md_da_norma(na.le_norma(pagina_da_norma(10, 100, INTEGRA_10.replace("plano de compras", "plano anual"), observacao=OBS_10)),
                            "decreto", 2026, "2026-12-22")
    dif = na.compara_md(antigo, mudado)
    assert dif["integra"] and dif["observacoes"] and dif["artigos_mudados"] == ["1"]


def test_diferenca_dos_registros_conta_por_artigo_e_versao():
    a = [{"norma": "decreto", "numero": 10, "ano": 2026, "artigo": "1", "texto": "x"},
         {"norma": "decreto", "numero": 10, "ano": 2026, "artigo": "2", "texto": "y"}]
    n = [{"norma": "decreto", "numero": 10, "ano": 2026, "artigo": "1", "texto": "x2"},
         {"norma": "decreto", "numero": 11, "ano": 2026, "artigo": "1", "texto": "z"}]
    assert na.diferenca_dos_registros(a, n) == {"novos": 1, "mudados": 1, "saidos": 1,
                                                "normas_tocadas": ["decreto 10/2026", "decreto 11/2026"]}


# ---------------------------------------------------------------------------------------------------------------------------------
# Cliente
# ---------------------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("codigo", [401, 403, 429, 451])
def test_cliente_para_no_bloqueio(codigo):
    with pytest.raises(na.Bloqueio):
        cliente({}, erro_em="/view/", codigo=codigo).pagina_da_norma(1)


def test_cliente_separa_o_login_e_o_captcha():
    with pytest.raises(na.PedeLogin):
        cliente({}, login_em="/view/1").pagina_da_norma(1)
    with pytest.raises(na.Bloqueio):
        cliente({na.NORMA.format(id=2): '<div class="g-recaptcha"></div>'}).pagina_da_norma(2)


def test_cliente_espera_tres_segundos_entre_pedidos():
    esperas: list[float] = []
    relogio = iter([0.0, 0.5, 0.5, 4.0, 4.0]).__next__
    c = na.Cliente(abre=Aberto({}), dorme=esperas.append, relogio=relogio)
    c.pagina_da_lista(1)
    c.pagina_da_lista(2)
    c.pagina_da_lista(3)
    assert esperas == [2.5] and c.pausa == 3.0 and c.pedidos == 3


# ---------------------------------------------------------------------------------------------------------------------------------
# A varredura inteira
# ---------------------------------------------------------------------------------------------------------------------------------
def test_varredura_sem_gravar_nao_muda_a_pasta_e_diz_o_que_mudaria(tmp_path):
    raiz = portfolio(tmp_path)
    antes = sorted(p.name for p in (raiz / na.PASTA_DOS_DECRETOS).iterdir())
    rel = na.varrer(raiz, cliente(paginas_do_portal()), hoje="2026-12-22", gravar=False)
    assert sorted(p.name for p in (raiz / na.PASTA_DOS_DECRETOS).iterdir()) == antes
    assert rel["lista"] == {"paginas_lidas": 1, "parou_em": "ultima_varredura", "normas_novas": 2}
    assert [b["norma"] for b in rel["baixados"]] == ["decreto 11/2026"]
    assert [c["numero"] for c in rel["candidatas"]] == [12] and rel["candidatas"][0]["termos"] == ["registro de preços"]
    assert [m["arquivo"] for m in rel["mudados"]] == ["decreto_10_2026.md"] and rel["mudados"][0]["observacoes"]
    assert rel["registros"]["novos"] == 2 and rel["bloqueio"] is None and rel["aviso"] == []


def test_varredura_grava_guarda_o_anterior_e_a_segunda_rodada_nao_acha_nada(tmp_path):
    raiz = portfolio(tmp_path)
    pasta = raiz / na.PASTA_DOS_DECRETOS
    rel = na.varrer(raiz, cliente(paginas_do_portal()), hoje="2026-12-22")
    assert (pasta / "decreto_11_2026.md").exists()
    assert (pasta / na.PASTA_DOS_ANTERIORES / "decreto_10_2026_ate_2026-12-22.md").exists()
    assert "Alterado pelo" in (pasta / "decreto_10_2026.md").read_text(encoding="utf-8")
    assert json.loads((pasta / na.ARQUIVO_DA_ULTIMA_VARREDURA).read_text(encoding="utf-8")) == {
        "maior_id_da_lista": 206, "varrida_em": "2026-12-22"}
    registros = [json.loads(x) for x in (pasta / na.ARQUIVO_DOS_REGISTROS).read_text(encoding="utf-8").splitlines()]
    assert {(r["norma"], r["numero"], r["artigo"]) for r in registros} >= {("decreto", 11, "1"), ("decreto", 10, "2"), ("lei", 14133, "1")}
    assert rel["registros"]["novos"] == 2 and rel["registros"]["mudados"] == rel["registros"]["saidos"] == 0

    de_novo = na.varrer(raiz, cliente(paginas_do_portal()), hoje="2026-12-23")
    assert de_novo["lista"]["normas_novas"] == 0 and de_novo["baixados"] == [] and de_novo["mudados"] == []
    assert de_novo["registros"]["novos"] == de_novo["registros"]["mudados"] == de_novo["registros"]["saidos"] == 0


def test_decreto_citado_fora_da_base_vira_aviso(tmp_path):
    raiz = portfolio(tmp_path)
    obs = f'<p>Revogado pelo <a href="{LINK.format(300)}">Decreto nº 50, de 2026</a></p>'
    paginas = paginas_do_portal(obs_10=obs)
    paginas[na.NORMA.format(id=300)] = "<html>sem componente</html>"
    rel = na.varrer(raiz, cliente(paginas), hoje="2026-12-22")
    assert [f["id"] for f in rel["falhas"]] == ["206", "300"]   # o 206 é o decreto de compras sem página no portal falso
    assert any(c["numero"] == 50 and c["decreto_de_contagem"] for c in rel["citadas_fora_da_base"])
    assert any("decreto 50/2026" in a for a in rel["aviso"])
    assert any("não abriram" in a and na.NORMA.format(id=300) in a and na.NORMA.format(id=206) not in a for a in rel["aviso"])   # a página abriu sem o texto, e é pedida de novo


def test_decreto_de_contagem_fora_da_base_avisa_uma_vez_so_e_o_novo_ainda_avisa(tmp_path):
    """Decisão 217.7: o decreto citado e fora da base avisa na primeira varredura que termina, sem depender da chave, e não nas outras."""
    raiz = portfolio(tmp_path)

    def varre(citados, hoje, **kw):
        obs = OBS_10 + "".join(f"<p>Regulamenta o {c}</p>" for c in citados)
        rel = na.varrer(raiz, cliente(paginas_do_portal(obs_10=obs), **kw), hoje=hoje)
        return rel, [a for a in rel["aviso"] if "decretos de Contagem citados" in a]

    seis = [f"Decreto nº {n}, de 2025" for n in range(50, 56)]
    primeira = varre(seis, "2026-12-23")[1]
    assert len(primeira) == 1 and primeira[0].startswith("6 decretos de Contagem citados e fora da base: ")
    segunda, aviso = varre(seis, "2027-01-22")
    assert aviso == [] and sum(c["decreto_de_contagem"] for c in segunda["citadas_fora_da_base"]) == 6   # segue na lista do banco
    assert all(f"decreto {n}/2025" in primeira[0] for n in range(50, 56))   # a lista inteira, porque nenhum volta a avisar
    # o mesmo número em outro ano é outro decreto, e a varredura que para num bloqueio não gasta o aviso dele
    sete = [*seis, "Decreto nº 50, de 2024"]
    pasta = raiz / na.PASTA_DOS_DECRETOS / "decreto_10_2026.md"
    pasta.write_text(pasta.read_text(encoding="utf-8") + "\nDecreto nº 50, de 2024\n", encoding="utf-8")
    parou, aviso = varre(sete, "2027-02-21", erro_em="/view/")
    assert parou["bloqueio"] and aviso == []
    assert varre(sete, "2027-02-22")[1] == ["1 decretos de Contagem citados e fora da base: decreto 50/2024 (citado em decreto 10/2026)"]
    assert varre(sete, "2027-03-24")[1] == []


def test_bloqueio_para_a_varredura_e_nao_grava_a_ultima_varredura(tmp_path):
    raiz = portfolio(tmp_path)
    rel = na.varrer(raiz, cliente(paginas_do_portal(), erro_em="/view/100", codigo=429), hoje="2026-12-22")
    assert rel["bloqueio"] and "429" in rel["bloqueio"] and rel["ultima_nova"] is None
    assert not (raiz / na.PASTA_DOS_DECRETOS / na.ARQUIVO_DA_ULTIMA_VARREDURA).exists()
    assert rel["aviso"][0].startswith("varredura dos decretos parou")


def varredura(raiz, paginas, marcas: dict[str, str], hoje: str, dias: float = 1, **kw) -> tuple[dict, list[str]]:
    """Uma varredura `dias` depois da anterior. Devolve o relatório e as páginas que ela pediu."""
    marcas.update({item: dias_antes(marca, dias) for item, marca in marcas.items()})
    c = cliente(paginas, **kw)
    rel = na.varrer(raiz, c, hoje=hoje, recusas=recusas_no_banco.Fila(marcas))
    return rel, [u.rsplit("/", 1)[1] for u in c._abre.pedidos if "/view/" in u]


def test_a_primeira_norma_recusada_em_tres_varreduras_nao_segura_as_outras(tmp_path):
    """25/12/2026: a varredura parava sempre na mesma norma, não terminava, e as de trás nunca eram relidas."""
    raiz, marcas = portfolio(tmp_path), {}
    paginas = paginas_do_portal()
    paginas[na.NORMA.format(id=206)] = pagina_da_norma(12, 206, INTEGRA_12)
    na.varrer(raiz, cliente(paginas), hoje="2026-12-22")      # a base fica com os decretos 10, 11 e 12
    rel, pedidas = varredura(raiz, paginas, marcas, "2027-01-21", erro_em="/view/100", codigo=403)
    assert rel["bloqueio"] and pedidas == ["100"] and na.le_ultima_varredura(raiz)["varrida_em"] == "2026-12-22"
    rel, pedidas = varredura(raiz, paginas, marcas, "2027-01-22", erro_em="/view/100", codigo=403)
    assert pedidas == ["205", "206", "100"] and rel["bloqueio"] is None and rel["relidos"] == 2
    assert list(rel["entraram_na_lista"]) == ["decreto_10_2026.md"] and len(rel["aviso"]) == 1
    assert "decreto_10_2026.md (o portal recusou 2 vezes" in rel["aviso"][0] and "HTTP 403 em https://legislacao.contagem.mg.gov.br/legislacao/view/100)" in rel["aviso"][0]
    assert na.le_ultima_varredura(raiz) == {"maior_id_da_lista": 206, "varrida_em": "2027-01-22"}
    # a varredura do mês seguinte pede a página de novo, por último, e o botão apertado no mesmo dia também
    for dias in (30, 0.1):
        rel, pedidas = varredura(raiz, paginas, marcas, "2027-02-21", dias, erro_em="/view/100", codigo=403)
        assert pedidas == ["205", "206", "100"] and rel["bloqueio"] is None and rel["ultima_nova"]["varrida_em"] == "2027-02-21"
    rel, pedidas = varredura(raiz, paginas, marcas, "2027-03-23", 30)
    assert rel["relidos"] == 3 and rel["aviso"] == [] and marcas == {}


def test_o_portal_das_normas_fora_do_ar_para_a_varredura_e_nao_perde_nenhuma(tmp_path):
    raiz, marcas = portfolio(tmp_path), {}
    paginas = paginas_do_portal()
    paginas[na.NORMA.format(id=206)] = pagina_da_norma(12, 206, INTEGRA_12)
    na.varrer(raiz, cliente(paginas), hoje="2026-12-22")
    for dia, esperadas in ((21, ["100"]), (22, ["205"]), (23, ["206"]), (24, ["100", "205"])):      # duas recusas seguidas param
        rel, pedidas = varredura(raiz, paginas, marcas, f"2027-01-{dia}", erro_em="/view/", codigo=403)
        assert rel["bloqueio"] and pedidas == esperadas and na.le_ultima_varredura(raiz)["varrida_em"] == "2026-12-22"
    rel, _ = varredura(raiz, paginas, marcas, "2027-01-25")
    assert rel["relidos"] == 3 and rel["bloqueio"] is None and marcas == {}


def test_a_norma_nova_que_o_portal_recusa_nao_se_perde_quando_a_varredura_termina(tmp_path):
    """A norma nova só aparece uma vez na lista. Recusada na segunda varredura, ela é pedida de novo na seguinte, até entrar."""
    raiz, marcas = portfolio(tmp_path), {}
    paginas = paginas_do_portal(obs_10="")
    assert varredura(raiz, paginas, marcas, "2026-12-22", erro_em="/view/205", codigo=403)[0]["bloqueio"]
    rel, _ = varredura(raiz, paginas, marcas, "2026-12-23", erro_em="/view/205", codigo=403)
    assert rel["bloqueio"] is None and rel["ultima_nova"]["maior_id_da_lista"] == 206 and list(rel["entraram_na_lista"]) == ["205"]
    rel, _ = varredura(raiz, paginas, marcas, "2027-01-22", 30)
    assert rel["lista"]["normas_novas"] == 0 and [b["norma"] for b in rel["baixados"]] == ["decreto 11/2026"] and marcas == {}


def test_o_decreto_novo_de_compras_recusado_avisa_quando_o_portal_o_entrega(tmp_path):
    """Conferência de 26/12/2026: recusado em duas varreduras, ele entrava na base 30 dias depois, sem o aviso de decreto novo de compras."""
    paginas = paginas_do_portal(obs_10="")
    paginas[na.NORMA.format(id=206)] = pagina_da_norma(12, 206, INTEGRA_12, ementa="Dispõe sobre o registro de preços nas secretarias.")      # a mesma da lista
    direto = na.varrer(portfolio(tmp_path / "direto"), cliente(paginas), hoje="2026-12-22")
    assert [x["numero"] for x in direto["decretos_de_compras_novos"]] == [12]
    raiz, marcas = portfolio(tmp_path / "recusado"), {}
    for dia in (22, 23):
        rel, _ = varredura(raiz, paginas, marcas, f"2026-12-{dia}", erro_em="/view/206", codigo=403)
        assert rel["decretos_de_compras_novos"] == []
    rel, _ = varredura(raiz, paginas, marcas, "2027-01-22", 30)
    assert marcas == {} and [(x["numero"], x["ano"], x["ementa"], x["termos"]) for x in rel["decretos_de_compras_novos"]] == [
        (x["numero"], x["ano"], x["ementa"], x["termos"]) for x in direto["decretos_de_compras_novos"]]
    do_decreto = [a for a in direto["aviso"] if "12/2026" in a]
    assert do_decreto and [a for a in rel["aviso"] if "12/2026" in a] == do_decreto                # o mesmo aviso, palavra por palavra


def test_a_lista_publica_recusada_nao_deixa_as_normas_guardadas_sem_releitura(tmp_path):
    """A lista é a primeira página de toda varredura. Recusada sempre, ela escondia todas as normas."""
    raiz, marcas = portfolio(tmp_path), {}
    paginas = paginas_do_portal(obs_10="")
    rel, pedidas = varredura(raiz, paginas, marcas, "2026-12-22", erro_em="legislacaop?page=", codigo=403)
    assert rel["bloqueio"] and pedidas == [] and list(marcas) == [na.ITEM_DA_LISTA]
    rel, pedidas = varredura(raiz, paginas, marcas, "2026-12-23", erro_em="legislacaop?page=", codigo=403)
    assert rel["bloqueio"] is None and pedidas == ["100"] and rel["relidos"] == 1 and "lista_publica (o portal recusou 2 vezes" in rel["aviso"][0]
    # o lugar da lista não anda: a varredura seguinte traz as normas novas que esta não viu
    assert rel["ultima_nova"]["maior_id_da_lista"] is None
    rel, _ = varredura(raiz, paginas, marcas, "2027-01-22", 30)
    assert rel["lista"]["normas_novas"] > 0 and rel["ultima_nova"]["maior_id_da_lista"] == 206 and marcas == {}


def test_a_norma_que_passa_a_dar_404_sai_da_lista_dos_recusados(tmp_path):
    raiz, marcas = portfolio(tmp_path), {}
    paginas = paginas_do_portal(obs_10="")
    for dia in (22, 23):
        varredura(raiz, paginas, marcas, f"2026-12-{dia}", erro_em="/view/100", codigo=403)
    assert list(marcas) == ["decreto_10_2026.md"]
    rel, _ = varredura(raiz, paginas, marcas, "2027-01-22", 30, erro_em="/view/100", codigo=404)
    assert marcas == {} and "HTTP Error 404" in rel["falhas"][0]["erro"] and rel["bloqueio"] is None


def test_norma_que_pede_login_fica_de_fora_e_o_resto_segue(tmp_path):
    raiz = portfolio(tmp_path)
    rel = na.varrer(raiz, cliente(paginas_do_portal(), login_em="/view/205"), hoje="2026-12-22", gravar=False)
    assert [p["id"] for p in rel["pedem_login"]] == ["205"] and rel["relidos"] == 1 and rel["bloqueio"] is None


def test_linha_de_comando_devolve_1_no_bloqueio(tmp_path, monkeypatch):
    raiz = portfolio(tmp_path)
    bloqueado = cliente(paginas_do_portal(), erro_em="legislacaop", codigo=403)
    monkeypatch.setattr(na, "Cliente", lambda: bloqueado)
    saida = tmp_path / "rel.json"
    assert na.main(["varrer", str(raiz), "--sem-gravar", "--hoje", "2026-12-22", "--relatorio", str(saida)]) == 1
    assert "403" in json.loads(saida.read_text(encoding="utf-8"))["bloqueio"]


INTEGRA_12 = "<p>DECRETO Nº 12, DE 10 DE DEZEMBRO DE 2026</p><p>Art. 1º O registro de preços segue este decreto.</p>"


def test_decreto_novo_de_compras_entra_inteiro_e_avisa(tmp_path):
    """Decisão 100 (22/12/2026, "Decisão 100 sim, ele entra."): o decreto novo de compras que não altera nenhum guardado é baixado."""
    raiz = portfolio(tmp_path)
    paginas = paginas_do_portal()
    paginas[na.NORMA.format(id=206)] = pagina_da_norma(12, 206, INTEGRA_12, ementa="Dispõe sobre o registro de preços nas secretarias.")
    rel = na.varrer(raiz, cliente(paginas), hoje="2026-12-22")
    assert [b["norma"] for b in rel["baixados"]] == ["decreto 12/2026", "decreto 11/2026"] and rel["candidatas"] == []
    assert [x["numero"] for x in rel["decretos_de_compras_novos"]] == [12]
    assert (raiz / na.PASTA_DOS_DECRETOS / "decreto_12_2026.md").exists()
    assert "decreto 12/2026" in rel["registros"]["normas_tocadas"]
    assert rel["aviso"] and rel["aviso"][0].startswith("1 decretos novos de compras entraram na base: decreto 12/2026")
    sem = na.varrer(portfolio(tmp_path / "outra"), cliente(paginas), hoje="2026-12-22", baixar_decreto_de_compras=False)
    assert [c["numero"] for c in sem["candidatas"]] == [12] and sem["decretos_de_compras_novos"] == []


def test_norma_de_fora_so_avisa_com_a_chave_da_decisao_99(tmp_path):
    obs = OBS_10 + "<p>Regulamenta o Decreto Federal nº 11.462, de 31 de março de 2023</p>"
    rel = na.varrer(portfolio(tmp_path / "a"), cliente(paginas_do_portal(obs_10=obs)), hoje="2026-12-22")
    assert any(c["numero"] == 11462 and not c["decreto_de_contagem"] for c in rel["citadas_fora_da_base"])
    assert not any("normas de fora" in a for a in rel["aviso"])
    ligado = na.varrer(portfolio(tmp_path / "b"), cliente(paginas_do_portal(obs_10=obs)), hoje="2026-12-22", aviso_de_norma_de_fora=True)
    assert any(a.startswith("1 normas de fora citadas e fora da base: decreto 11462/2023") for a in ligado["aviso"])


def _de_fora(rel: dict) -> list[str]:
    return [a for a in rel["aviso"] if "normas de fora" in a]


def test_norma_de_fora_avisa_uma_vez_so_e_a_citacao_nova_avisa(tmp_path):
    """Decisão 214: a norma citada e não guardada não gera aviso em toda varredura."""
    raiz = portfolio(tmp_path)
    obs = OBS_10 + "<p>Regulamenta a Lei Federal nº 9.784, de 29 de janeiro de 1999</p>"

    def varre(obs_10, hoje, **kw):
        return na.varrer(raiz, cliente(paginas_do_portal(obs_10=obs_10)), hoje=hoje, **{"aviso_de_norma_de_fora": True, **kw})

    assert _de_fora(varre(obs, "2026-12-22", aviso_de_norma_de_fora=False)) == []     # a chave desligada não anota nada
    assert _de_fora(varre(obs, "2026-12-23", gravar=False))                           # o ensaio mostra e não anota
    assert _de_fora(varre(obs, "2026-12-23")) == ["1 normas de fora citadas e fora da base: lei 9784/1999"]
    segunda = varre(obs, "2027-01-22")
    assert _de_fora(segunda) == [] and segunda["normas_de_fora_novas"] == []
    assert any(c["numero"] == 9784 for c in segunda["citadas_fora_da_base"])          # ela continua na lista do banco
    # a mesma lei escrita sem o ano e sem a esfera não é nova, e a lei que ninguém citava é
    outra = obs + "<p>Conforme a Lei nº 9.784 e a Lei Federal nº 13.709, de 2018</p>"
    assert _de_fora(varre(outra, "2027-02-21")) == ["1 normas de fora citadas e fora da base: lei 13709/2018"]
    varre(outra, "2027-03-23", aviso_de_norma_de_fora=False)                          # desligar e religar não apaga a memória
    assert _de_fora(varre(outra, "2027-04-22")) == []


def test_varredura_bloqueada_nao_gasta_o_aviso_da_norma_de_fora(tmp_path):
    raiz = portfolio(tmp_path)
    obs = OBS_10 + "<p>Regulamenta a Lei Federal nº 9.784, de 29 de janeiro de 1999</p>"
    paginas = paginas_do_portal(obs_10=obs)
    na.varrer(raiz, cliente(paginas), hoje="2026-12-22")
    parou = na.varrer(raiz, cliente(paginas, erro_em="/view/"), hoje="2026-12-23", aviso_de_norma_de_fora=True)
    assert parou["bloqueio"] and parou["citadas_fora_da_base"] and _de_fora(parou) == []
    assert _de_fora(na.varrer(raiz, cliente(paginas), hoje="2026-12-24", aviso_de_norma_de_fora=True))


def test_as_9_federais_da_decisao_106_avisam_uma_vez_na_base_de_verdade():
    """A base da semente cita as 9 normas federais que a Decisão 106 deixou "citada, não guardada". Depois do primeiro aviso, nenhuma
    norma de fora dela é nova."""
    from contato import atualizacao_da_noite
    citadas = na.citadas_fora_da_base(atualizacao_da_noite.SEMENTE_DOS_DECRETOS)
    novas = na.normas_de_fora_novas(citadas, [])
    as_nove = {("lei", 9069, 1995), ("lei", 9784, 1999), ("lei", 12527, 2011), ("lei", 12846, 2013), ("lei", 13105, 2015),
               ("lei", 13709, 2018), ("decreto-lei", 4657, 1942), ("decreto", 9830, 2019), ("decreto", 8660, 2016)}
    assert as_nove <= {(c["tipo"], c["numero"], c["ano"]) for c in novas}
    assert na.normas_de_fora_novas(citadas, novas) == []


def test_registros_das_normas_traz_a_norma_inteira():
    registros = [{"norma": "decreto", "numero": 10, "ano": 2026, "artigo": "1"}, {"norma": "lei", "numero": 14133, "ano": 2021, "artigo": "1"},
                 {"norma": "decreto", "numero": 10, "ano": 2026, "artigo": "2"}]
    assert [r["artigo"] for r in na.registros_das_normas(registros, ["decreto 10/2026"])] == ["1", "2"]
