"""Os avisos de prazo na lista Compras e na página da compra: há quantos dias está com a pessoa, o prazo que passou e o documento devolvido."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

import pytest

from contato import avisos_da_compra as avisos
from contato import tela_da_compra as tc
from tests.test_documento_em_pdf import compra

HOJE = date(2027, 1, 20)


@pytest.fixture(autouse=True)
def dia_20(monkeypatch):
    monkeypatch.setattr(avisos, "hoje", lambda: HOJE)
    monkeypatch.setattr(tc.visual, "pagina_com_casca", lambda titulo, corpo, **_: corpo)


def linha(n: int, grupo: str, ha: int, *, prazo_ha: int | None = None, momento: str = "conferir", motivo: str | None = None, titulo: str = "") -> dict:
    return {"id": n, "titulo": titulo or f"Compra {n}", "referencia": f"Pedido 2027/000{n}", "secretaria": "Educação", "grupo": grupo, "aprovadores": [],
            "desde": "2027-01-20T09:00:00-03:00", "vez_desde": datetime.combine(HOJE - timedelta(days=ha), datetime.min.time(), avisos.FUSO).isoformat(),
            "prazo": None if prazo_ha is None else (HOJE - timedelta(days=prazo_ha)).isoformat(),
            "situacao": {"etapa": "pronto" if grupo == "prontas" else "pesquisa-de-precos", "numero": 4, "nome": "Preços", "momento": momento, "vez": "secretaria", "motivo": motivo,
                         "falta": "A pesquisa de preços voltou para corrigir." if momento == "corrigir" else "Falta conferir os preços e enviar."}}


def pagina(linhas: list[dict]) -> str:
    lista = {"compras": linhas, "pagina": 1, "por": 25, "total": len(linhas), "todas": len(linhas), "opcoes": {f: {} for f in ("situacao", "etapa", "secretaria", "tipo")}, "quantas": {g: sum(c["grupo"] == g for c in linhas) for g in ("minhas", "outras", "prontas")}, **avisos.da_lista(linhas)}
    return tc.pagina_das_compras(base="", cascata={"usuario": {"papel": "secretaria", "nome": "Ana"}}, lista=lista)


def sem_marcas(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", re.sub(r"<svg.*?</svg>", "", html, flags=re.DOTALL)).split())


def test_o_alto_da_lista_avisa_o_devolvido_o_que_passou_do_prazo_e_a_mais_antiga():
    html = pagina([linha(1, "minhas", 0), linha(2, "minhas", 9, titulo="Café <b>"), linha(3, "minhas", 2, momento="corrigir", motivo="Falta o preço do item 2"), linha(4, "minhas", 5, prazo_ha=3),
                   linha(5, "minhas", 0, prazo_ha=0), linha(6, "prontas", 40, prazo_ha=30), linha(7, "outras", 6, prazo_ha=4)])
    bloco = html[html.index("avisos-de-prazo"):html.index("</section>", html.index("avisos-de-prazo"))]
    texto = sem_marcas("<p " + bloco)
    assert "Avisos Outras 3 compras esperam por você. A mais antiga é Café &lt;b&gt;, que está com você há 9 dias." in texto      # a devolvida já tem a linha dela
    assert texto.count("Compra 3") == texto.count("Compra 4") == texto.count("Café") == 1
    assert "Devolvido Compra 3 A pesquisa de preços voltou para corrigir. Está com você há 2 dias. Motivo: Falta o preço do item 2" in texto
    assert "Passou do prazo Compra 4 Está com você há 5 dias. O prazo da etapa Preços era 17/01/2027 e passou há 3 dias." in texto
    assert "Compra 5" not in texto and "Compra 6" not in texto            # o prazo que vence hoje ainda não passou, e a compra pronta não tem mais prazo
    assert texto.index("Compra 3") < texto.index("Compra 4")
    # a que está com outra pessoa também passou do prazo, e quem só acompanha lê com quem ela está e desde quando, sem alarme
    assert "Compra 7" not in texto and sem_marcas(html).count("Passou do prazo") == 2 and "Está com a secretaria há 6 dias. Falta conferir os preços e enviar. Abrir" in sem_marcas(html)
    assert "Está com você há 9 dias." in sem_marcas(html) and "Está com você desde hoje." in sem_marcas(html)


def test_sem_nada_parado_nao_ha_bloco_de_avisos_e_mais_de_cinco_ficam_no_botao_fechado():
    assert "avisos-de-prazo" not in pagina([linha(1, "minhas", 0), linha(2, "minhas", 0, prazo_ha=-2), linha(3, "outras", 9, prazo_ha=8), linha(4, "outras", 9, momento="corrigir", motivo="Falta o preço")])
    html = pagina([linha(n, "minhas", 5, prazo_ha=n) for n in range(1, 9)])
    assert "<summary>Mais 3</summary>" in html and html.index("Compra 8") < html.index("<details>")      # a que passou há mais tempo vem primeiro
    assert html.index("avisos-de-prazo") < html.index("Filtrar as compras") < html.index("grupo-compras")      # os filtros ficam junto da lista que eles mudam


def test_a_compra_que_tem_aviso_nao_aparece_de_novo_na_frase_da_espera():
    das_avisadas = [linha(1, "minhas", 9, prazo_ha=8), linha(2, "minhas", 4, momento="corrigir", motivo="Falta o preço", prazo_ha=3)]      # a devolvida que também passou do prazo tem uma linha só
    lista = avisos.da_lista(das_avisadas)
    assert [c["id"] for c in lista["avisos"]] == [2, 1] and lista["espera"] is None
    assert "Outra compra espera por você há 6 dias." in sem_marcas(pagina([*das_avisadas, linha(3, "minhas", 6)]))
    assert "Uma compra espera por você há 6 dias." in sem_marcas(pagina([linha(3, "minhas", 6)]))


@pytest.mark.parametrize(("prazo", "sai"), [
    ("2027-01-12", "2027-01-13"),        # terça, e avisa na quarta
    ("2027-01-15", "2027-01-18"),        # sexta, e avisa na segunda
    ("2027-01-16", "2027-01-19"),        # sábado: vale até a segunda, e avisa na terça
    ("2026-12-30", "2027-01-04"),        # depois dele vêm o ponto facultativo, o feriado e o fim de semana
    ("2027-03-18", "2027-03-22"),        # o feriado municipal é na sexta, 19/03
    ("2027-10-08", "2027-10-13"),        # a segunda antes do feriado de 12/10 só o decreto do ano decide
])
def test_o_aviso_sai_no_primeiro_dia_util_depois_do_prazo_e_nao_antes(monkeypatch, prazo, sai):
    for dia in (date.fromisoformat(prazo) + timedelta(days=n) for n in range(-3, 15)):
        monkeypatch.setattr(avisos, "hoje", lambda dia=dia: dia)
        assert avisos.atraso(prazo) == ((dia - date.fromisoformat(prazo)).days if dia >= date.fromisoformat(sai) else 0), dia


def test_o_sistema_escrever_um_documento_nao_zera_os_dias_com_a_pessoa():
    c = compra(estudo_tecnico="pronto", andamentos=(("estudo-tecnico", "devolveu", "compras"),))
    c["documentos"]["estudo_tecnico"]["terminou_em"] = "2027-01-19T10:00:00-03:00"
    assert avisos.vez_desde(c) == "2027-01-04T08:30:00-03:00" and avisos.dias(avisos.vez_desde(c)) == 16


def test_a_faixa_do_alto_da_compra_diz_os_dias_e_o_prazo_que_passou():
    c = compra(estudo_tecnico="pronto")
    c["campos"]["estudo-tecnico"]["prazo"] = "2027-01-15"
    c["processo"]["aberta_pelo_central"] = False
    le = lambda papel: sem_marcas(tc.faixa_das_etapas(c, {"id": 7, "papel": papel, "secretaria_id": 1}, "", "compra"))  # noqa: E731
    assert re.search(r"Está com você há 16 dias\. .*O prazo da etapa Estudo técnico era 15/01/2027 e passou há 5 dias\.", le("secretaria"))
    assert "Está com a secretaria há 16 dias. " in le("central") and "prazo" not in le("central")
    c["andamentos"], c["movimentos"], c["processo"]["criado_em"] = [], [], "2027-01-20T08:00:00-03:00"
    assert "Está com você. " in le("secretaria") and "Está com a secretaria desde hoje. " in le("central")
