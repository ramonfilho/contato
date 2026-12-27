"""Cada exigência da lei que vale no pregão de material, de serviço ou de registro de preços tem a sua cláusula, e só aparece quando a compra pede."""
from __future__ import annotations

import pytest

from contato import edital, leitura_do_termo
from contato import edital_conferencia as confere
from contato import texto_do_edital as te
from scripts.edital import exigencias_relidas as relidas

PREGOES = ("pregao_licitacao", "pregao_saude")
BASE = {"por_item": True, "por_lote": False, "global": False, "material": True, "servico": False, "consorcio": False}


def _fatos(se: str) -> dict[str, bool]:
    fatos = dict(BASE)
    for c in filter(None, se.split("+")):
        fatos[c.lstrip("!")] = not c.startswith("!")
    if fatos["servico"]:
        fatos["material"] = False
    if not fatos["por_item"]:
        fatos["por_lote"] = True
    return fatos


def _partes(familia: str, fatos: dict[str, bool]) -> list[dict]:
    minuta = familia == "minuta_pregao"
    nivel, base = edital.NIVEL_DO_BLOCO[edital.MINUTA if minuta else edital.EDITAL], 1 if minuta else 2
    frase = "Conforme o Termo de Referência, o prazo e o local da entrega e a multa de 1%."
    blocos = {b: [(str(nivel.get(b, base)), frase)] if fatos.get(f"tem.{b}") else [] for b in [*leitura_do_termo.BLOCOS, "participacao"]}
    prontas = te.montar(familia, fatos, {c: "campo" for c in te.campos_citados(familia)}, blocos, faltas={})
    return [{"ordem": n, "chave": p.chave, "titulo": p.titulo, "texto": p.texto, "quadros": []} for n, p in enumerate(prontas, 1)]


@pytest.mark.parametrize("chave", sorted(k for k, (se, palavras) in relidas.VALEM.items() if palavras))
def test_a_exigencia_que_vale_tem_a_clausula_nas_duas_secretarias(chave):
    se = relidas.VALEM[chave][0]
    tipo, familias = (edital.MINUTA, ("minuta_pregao",)) if chave.endswith("-contrato") else (edital.EDITAL, PREGOES)
    for familia in familias:
        fatos = _fatos(se)
        boas, faltam = confere.conferir_a_lei(tipo, familia, _partes(familia, fatos), fatos, "servico" if fatos["servico"] else "material")
        achada = next((b for b in boas if b["id"] == chave), None)
        assert achada and achada["fonte"] and achada["onde"]["trecho"], (familia, chave, se)
        assert chave not in {f["id"] for f in faltam}


@pytest.mark.parametrize("se", ["amostra", "consorcio", "vistoria", "planilha", "matriz", "pagamento_antecipado", "remuneracao_variavel", "equipamento_sus", "garantia_exigida", "continuado"])
def test_a_clausula_so_entra_quando_a_compra_pede(se):
    chaves = {k for k, (cond, _) in relidas.VALEM.items() if cond == se and k.endswith("-edital")}
    for familia in PREGOES:
        fatos = _fatos("")
        boas, faltam = confere.conferir_a_lei(edital.EDITAL, familia, _partes(familia, fatos), fatos, "material")
        assert chaves.isdisjoint(i["id"] for i in boas + faltam), (familia, se)


def test_a_compra_de_grande_vulto_e_avisada():
    fatos = _fatos("grande_vulto")
    _, faltam = confere.conferir_a_lei(edital.EDITAL, "pregao_licitacao", _partes("pregao_licitacao", fatos), fatos, "material")
    assert {"lei-14133-2021-art-22-par3-edital", "lei-14133-2021-art-25-par4-edital"} <= {f["id"] for f in faltam}


def test_nenhuma_exigencia_ficou_sem_veredito():
    """A que não tem cláusula ligada está em FORA com a razão, e nenhuma está nos dois lados."""
    assert set(relidas.VALEM).isdisjoint(relidas.FORA)
    for documento in ("edital", "contrato"):
        for e in confere.exigencias(documento):
            l = confere.ligacoes()[e["chave"]]
            assert l.get("palavras") or "pregao" in l.get("fora", {}) or l.get("no_pregao") == "grande_vulto", e["chave"]
            if "pregao" in l.get("fora", {}):
                assert e["chave"] in relidas.FORA, e["chave"]


@pytest.mark.parametrize(("texto", "fato", "vale"), [
    ("Será exigida amostra da primeira colocada, entregue em até 5 dias úteis depois da convocação.", "amostra", True),
    ("Não será exigida amostra. O objeto é serviço, cuja qualidade não se demonstra por um exemplar.", "amostra", False),
    ("Não se exige amostra.", "amostra", False),
    ("A exigência desses documentos substitui de forma eficaz a necessidade de apresentação de amostras.", "amostra", False),
    ("A contratada entregará as amostras biológicas no laboratório em até 2 horas.", "amostra", False),
    ("Entende-se necessária a realização de prova de conceito como etapa de validação da solução.", "amostra", True),
    ("Não haverá em nenhuma hipótese, pagamento antecipado.", "pagamento_antecipado", False),
    ("Haverá pagamento antecipado de 30% do valor, com garantia adicional.", "pagamento_antecipado", True),
    ("O licitante poderá realizar vistoria prévia no local, com agendamento.", "vistoria", True),
    ("O fiscal fará a vistoria final do palco antes do evento.", "vistoria", False),
    ("Não será adotada matriz de riscos nesta contratação.", "matriz", False),
    ("O pagamento seguirá o Instrumento de Medição de Resultado do Anexo A.", "remuneracao_variavel", True),
])
def test_o_termo_diz_o_que_a_compra_pede(texto, fato, vale):
    lido = leitura_do_termo.pelo_programa([{"chave": "requisitos", "titulo": "Requisitos", "texto": "4.1. " + texto, "quadros": []}], {"titulo": "Compra"})
    assert lido.fatos[fato] is vale


def test_a_lista_vem_junto_da_frase_que_a_abre():
    termo = [{"chave": "requisitos", "titulo": "Requisitos", "quadros": [], "texto": "4.1. O contratado deverá apresentar, conforme o art. 96 da Lei nº 14.133/2021, uma das modalidades de garantia, no valor de 5% do contrato:\n\n"
              "4.1.1. Seguro-garantia;\n\n4.1.2. Caução em dinheiro; ou\n\n4.1.3. Fiança bancária.\n\n4.2. Outra regra."}]
    lido = leitura_do_termo.pelo_programa(termo, {"titulo": "Compra"})
    assert [t for _, t in leitura_do_termo.linhas_do_bloco(lido, "garantia", 1)][1:] == ["Seguro-garantia;", "Caução em dinheiro; ou", "Fiança bancária."]
    assert lido.fatos["garantia_exigida"]


def test_o_titulo_do_assunto_nao_se_repete_e_o_ponto_nao_dobra():
    termo = [{"chave": "subcontratacao", "titulo": "Subcontratação", "quadros": [], "texto": "Subcontratação\n\nNão será admitida a subcontratação, nem por meio de prepostos.;"}]
    lido = leitura_do_termo.pelo_programa(termo, {"titulo": "Compra"})
    assert leitura_do_termo.linhas_do_bloco(lido, "subcontratacao", 2) == [("2", "Não será admitida a subcontratação, nem por meio de prepostos.")]


def test_o_item_da_lista_traz_a_frase_que_a_abre_e_o_campo_so_aceita_duracao():
    termo = [{"chave": "obrigacoes_da_contratada", "titulo": "Obrigações", "quadros": [], "texto": "8.3. São expressamente vedadas à contratada:\n\n8.3.1. A veiculação de publicidade sobre o contrato;\n\n"
              "8.3.2. A subcontratação total ou parcial do objeto.\n\n8.4. A vigência contratual fica vinculada ao recebimento definitivo do objeto."}]
    lido = leitura_do_termo.pelo_programa(termo, {"titulo": "Compra"})
    assert leitura_do_termo.linhas_do_bloco(lido, "subcontratacao", 2) == [] and lido.blocos["subcontratacao"] == []       # a colagem não responde, e o texto padrão diz que não se admite
    leitura_do_termo.completar(lido, '{"valores": {"vigencia": {"p": 4, "trecho": "A vigência contratual fica vinculada ao recebimento definitivo do objeto"}}}', ["vigencia"])
    assert "vigencia" not in lido.valores
    solto = [{"chave": "condicoes", "titulo": "Condições", "quadros": [], "texto": "A subcontratação total ou parcial do objeto a que se refere este termo."}]
    assert "subcontratacao" not in leitura_do_termo.pelo_programa(solto, {"titulo": "Compra"}).blocos
