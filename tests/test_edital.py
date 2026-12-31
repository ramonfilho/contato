"""O edital e a minuta saem do termo aprovado, dizem a mesma coisa, e nada da compra antiga passa para eles."""
from __future__ import annotations

import json
from datetime import date

import pytest

from contato import edital, redator, regras_do_edital
from contato import edital_conferencia as confere
from contato.modelo import Uso

TERMO = [
    {"ordem": 1, "chave": "objeto", "titulo": "Objeto", "texto": "O objeto da presente contratação é a aquisição de coletes refletivos para os agentes de trânsito, conforme as quantidades deste termo.", "quadros": []},
    {"ordem": 2, "chave": "execucao", "titulo": "Execução do objeto", "texto": "A entrega será feita no almoxarifado central, no prazo de até 20 (vinte) dias úteis, contados da ordem de fornecimento.\n\nO prazo de garantia do produto é de 12 (doze) meses.",
     "quadros": [{"titulo": "Entregas", "cabeca": ["Mês", "Quantidade"], "linhas": [["1", "300"]]}]},
    {"ordem": 3, "chave": "medicao_e_pagamento", "titulo": "Pagamento", "texto": "O recebimento provisório ocorre na entrega, e o definitivo em até 10 (dez) dias úteis.\n\nO pagamento será efetuado em até 30 (trinta) dias, contados da liquidação da despesa."},
    {"ordem": 4, "chave": "obrigacoes", "titulo": "Obrigações das partes", "texto": "Obrigações do contratante\n\nReceber o objeto no prazo.\n\nObrigações do contratado\n\nEntregar o objeto novo e sem uso, conforme o item 5.2 deste Termo de Referência."},
    {"ordem": 5, "chave": "selecao_do_fornecedor", "titulo": "Seleção do fornecedor", "texto": "O critério de julgamento é o menor preço por item.\n\nO licitante apresentará atestado de capacidade técnica de fornecimento de coletes."},
    {"ordem": 6, "chave": "sancoes", "titulo": "Sanções", "texto": "A multa de mora é de 0,5% por dia de atraso, até 15% do valor da parcela.\n\nA multa por inexecução total é de 25% do valor do contrato."},
    {"ordem": 7, "chave": "gestao_e_fiscalizacao", "titulo": "Gestão", "texto": "O fiscal do contrato acompanha as entregas. O contrato terá vigência de 12 (doze) meses."}]
COMPRA = {"titulo": "coletes refletivos", "secretaria_nome": "Secretaria Municipal de Defesa Social", "dotacao": "1111.06.181.0001.2001.33903000",
          "itens": [{"id": 7, "tipo": "material", "texto": "Colete refletivo", "quantidade": 300, "unidade": "unidade"}, {"id": 8, "tipo": "material", "texto": "Colete com luz", "quantidade": 2000, "unidade": "unidade"}],
          "precos": {"total": 230_000.0, "data_base": "2026-12-20", "itens": [{"item_id": 7, "unitario": 100.0, "total": 30_000.0}, {"item_id": 8, "unitario": 100.0, "total": 200_000.0}]}}
ANTIGO = "Pregão 044/2024, da empresa Alfa Beta Ltda, com o fiscal João Pereira da Silva, na Rua das Acácias, nº 55, por R$ 48.120,00."


class Mudo:
    """O modelo que não tem nada a apontar."""
    def __init__(self, resposta="{}", quedas=0):
        self.resposta, self.quedas, self.pedidos = resposta, quedas, []

    def escrever(self, sistema, entrada, *, tarefa):
        self.pedidos.append(entrada)
        if self.quedas:
            self.quedas -= 1
            raise redator.ServicoForaDoAr("fora do ar")
        return redator.Resposta(self.resposta, Uso(entrada=1, saida=1, cache_lidos=0, cache_escritos_5m=0, cache_escritos_1h=0))


def rodar(tipo, compra=COMPRA, termo=TERMO, escritor=None, ja=None, outro=(), hoje=date(2026, 12, 28)):
    gravadas = []
    r = edital.RedacaoDoEdital(tipo, compra, escritor or Mudo(), lambda p, e: gravadas.append(p.ordem), termo=termo, antigo=ANTIGO, hoje=hoje, outro=outro, dormir=lambda s: None)
    return r, r.escrever(ja), gravadas


def texto(r, chave=None):
    return "\n\n".join(p.texto + json.dumps(p.quadros, ensure_ascii=False) for p in r.partes if chave in (None, p.chave))


def dados(r):
    return [p.dados() | {"quadros": p.quadros} for p in r.partes]


def test_os_dois_textos_saem_do_mesmo_termo_e_dizem_a_mesma_coisa():
    e, resumo, gravadas = rodar(edital.EDITAL)
    m, da_minuta, _ = rodar(edital.MINUTA, outro=dados(e))
    assert gravadas == [p.ordem for p in e.partes] and all(p.estado == "pronta" for p in e.partes)
    for trecho in ("20 (vinte) dias úteis", "30 (trinta) dias", "0,5% por dia"):
        assert trecho in texto(e) and trecho in texto(m), trecho
    assert "aquisição de coletes refletivos para os agentes de trânsito" in texto(e, "objeto") and "aquisição de coletes refletivos para os agentes de trânsito" in texto(m, "objeto")
    assert [d for d in da_minuta["divergem"] if d["o_que"] != "a quantidade do item 2"] == [] and resumo["padrao"] > 0.8
    assert "item 5 (“Seleção do fornecedor”) do Termo de Referência" in texto(e, "habilitacao")
    assert "São obrigações do contratado, além das que a lei e este Edital trazem, as do item" in texto(e, "responsabilidade_das_partes")
    assert [q["titulo"] for q in next(p for p in e.partes if p.chave == "anexo_i_02").quadros] == ["Entregas"]


def test_a_contradicao_entre_os_dois_e_apontada():
    e, _, _ = rodar(edital.EDITAL)
    m, _, _ = rodar(edital.MINUTA)
    mexida = [{**p, "texto": p["texto"].replace("30 (trinta) dias", "45 (quarenta e cinco) dias").replace("25% do valor do contrato", "20% do valor do contrato")} for p in dados(m)]
    assert {d["o_que"] for d in confere.comparar({"edital": dados(e), "minuta": mexida})} == {"prazo de pagamento", "multa"}


def test_nada_da_compra_antiga_passa():
    for tipo in (edital.EDITAL, edital.MINUTA):
        r, _, _ = rodar(tipo)
        for so_dela in ("044/2024", "Alfa Beta", "João Pereira", "Acácias", "48.120"):
            assert so_dela not in texto(r)


def test_os_numeros_moram_so_na_capa_e_os_valores_vem_prontos():
    e, _resumo, _ = rodar(edital.EDITAL)
    capa = texto(e, "capa")
    assert "[FALTA: o número do edital]" in capa and "[FALTA: o número do processo]" in capa and "[FALTA: o número do pregão]" in capa
    fora = [c for p in e.partes if p.chave != "capa" for c in redator.FALTA.findall(p.texto)]
    assert fora == [], fora
    assert "R$ 230.000,00 (duzentos e trinta mil reais)" in capa and "13/01/2027" in capa          # publicação em 29/12/2026 e 8 dias úteis inteiros
    assert "Só micro e pequena empresa" in capa and "2, cota reservada" in capa and "500 unidade" in capa
    com, _, _ = rodar(edital.EDITAL, {**COMPRA, "capa": {"numero_do_edital": "70/2026"}})
    assert "EDITAL DE LICITAÇÃO Nº 70/2026" in texto(com, "capa")


def test_o_indice_ja_vem_como_o_decreto_manda():
    for tipo in (edital.EDITAL, edital.MINUTA):
        r, _, _ = rodar(tipo)
        t = texto(r)
        assert "Amplo (IPCA)" in t and "1.936/2020" in t and "outro" in t and "20/12/2026" in t


def test_a_data_base_e_o_dia_em_que_a_pesquisa_de_precos_fechou():
    compra = {**COMPRA, "precos": {k: v for k, v in COMPRA["precos"].items() if k != "data_base"}, "andamentos": [{"etapa": "pesquisa-de-precos", "acao": "aprovou", "feito_em": "2027-01-11T10:00:00Z"}]}
    assert "que é 11/01/2027" in texto(rodar(edital.EDITAL, compra)[0], "termo_de_contrato")


def test_cada_exigencia_da_lei_tem_o_artigo_e_o_lugar():
    e, resumo, _ = rodar(edital.EDITAL)
    _m, da_minuta, _ = rodar(edital.MINUTA)
    assert resumo["sem_lugar"] == [] and da_minuta["sem_lugar"] == []
    assert len(resumo["cumpridas"]) >= 40 and len(da_minuta["cumpridas"]) >= 20
    for c in resumo["cumpridas"] + da_minuta["cumpridas"]:
        assert c["fonte"] and c["onde"]["titulo"] and c["onde"]["paragrafo"] >= 1
    partes = [p for p in dados(e) if p["chave"] != "recursos_e_contrarrazoes"]
    _, sem = confere.conferir_a_lei(edital.EDITAL, e.familia, partes, e._fatos(), e.natureza)
    assert sem, "a parte apagada deixa a exigência sem lugar"


def test_escreve_de_novo_uma_parte_so():
    e, _, _ = rodar(edital.EDITAL)
    ja = {p.ordem: {**p.dados(), "estado": "pronta", "quadros": p.quadros, "texto": p.texto + "\n\nA pessoa escreveu aqui."} for p in e.partes}
    alvo = next(p.ordem for p in e.partes if p.chave == "habilitacao")
    ja[alvo]["estado"] = "fila"
    de_novo, resumo, gravadas = rodar(edital.EDITAL, ja=ja)
    assert gravadas == [alvo] and resumo["escritas"] == 1
    assert "A pessoa escreveu aqui." not in texto(de_novo, "habilitacao") and "A pessoa escreveu aqui." in texto(de_novo, "capa")


def test_o_modelo_so_aponta_e_o_que_ele_inventa_nao_entra():
    sem_vigencia = [p if p["chave"] != "gestao_e_fiscalizacao" else {**p, "texto": "O fiscal acompanha as entregas. O contrato dura 9 (nove) meses."} for p in TERMO]
    inventa = Mudo(json.dumps({"valores": {"vigencia": {"p": 12, "trecho": "24 meses"}}, "blocos": {}}))
    r, resumo, _ = rodar(edital.MINUTA, termo=sem_vigencia, escritor=inventa)
    assert "24 meses" not in texto(r) and "[FALTA: o prazo de vigência do contrato]" in texto(r, "vigencia") and resumo["chamadas"] == 1
    n = next(p.n for p in r.leitura.paragrafos if "9 (nove) meses" in p.texto)
    aponta = Mudo(json.dumps({"valores": {"vigencia": {"p": n, "trecho": "9 (nove) meses"}}}), quedas=2)
    r, resumo, _ = rodar(edital.MINUTA, termo=sem_vigencia, escritor=aponta)
    assert "vigência de 9 (nove) meses" in texto(r, "vigencia") and resumo["quedas"] == 2


@pytest.mark.parametrize("secretaria, familia, plataforma", [("Secretaria Municipal de Saúde", "pregao_saude", "Portal de Compras Públicas"), ("Secretaria Municipal de Educação", "pregao_licitacao", "Licitar Digital")])
def test_cada_secretaria_tem_o_texto_dela(secretaria, familia, plataforma):
    r, _, _ = rodar(edital.EDITAL, {**COMPRA, "secretaria_nome": secretaria})
    assert r.familia == familia and plataforma in texto(r, "capa")


@pytest.mark.parametrize("hoje, ano, limite", [(date(2026, 12, 21), 2026, 65_492.11), (date(2026, 12, 30), 2027, 68_817.19), (date(2027, 1, 4), 2027, 68_817.19)])
def test_o_equipamento_de_saude_acima_do_inciso_ii_diz_a_capacidade_instalada(hoje, ano, limite):
    """O art. 44-A da Lei 14.133 vale para o valor superior ao do art. 75, II. O ano é o da publicação do edital, e não o do dia em que ele é escrito."""
    for centavo, pede in ((-0.01, False), (0, False), (0.01, True)):
        compra = {**COMPRA, "titulo": "aparelho de raio x", "secretaria_nome": "Secretaria Municipal de Saúde", "precos": {**COMPRA["precos"], "total": round(limite + centavo, 2)}}
        e = edital.RedacaoDoEdital(edital.EDITAL, compra, Mudo(), lambda p, x: None, termo=[], antigo="", hoje=hoje, dormir=lambda s: None)
        assert e.calendario.publicacao.year == ano and e._fatos()["equipamento_sus"] is pede, (hoje, centavo)


def test_o_registro_de_precos_traz_as_secoes_e_a_ata():
    termo = [{**TERMO[0], "texto": "O objeto é o registro de preços para futura e eventual aquisição de coletes refletivos."}, *TERMO[1:]]
    e, resumo, _ = rodar(edital.EDITAL, termo=termo)
    m, _, _ = rodar(edital.MINUTA, termo=termo)
    assert {"registro_de_precos", "ata_de_registro_de_precos"} <= {p.chave for p in e.partes} and resumo["sem_lugar"] == []
    assert any(p.chave == "ata_validade" for p in m.partes) and not any(p.chave == "ata_validade" for p in rodar(edital.MINUTA)[0].partes)


def test_a_data_e_refeita_quando_a_ultima_autorizacao_sai():
    e, _, _ = rodar(edital.EDITAL)
    capa = next(p for p in dados(e) if p["chave"] == "capa")
    capa["texto"] = capa["texto"].replace("[FALTA: o número do edital]", "70/2026")
    nova = regras_do_edital.refazer_a_data(capa, date(2027, 1, 29))
    linhas = {l[0]: l[1] for q in nova["quadros"] for l in q["linhas"]}
    assert linhas["Divulgação no Portal Nacional de Contratações Públicas"] == "01/02/2027" and linhas["Abertura das propostas e sessão de lances"].startswith("17/02/2027")
    assert "no dia 17/02/2027" in nova["texto"] and "70/2026" in nova["texto"] and "13/01/2027" not in json.dumps(nova)
    assert "137.634,36" in nova["avisos"][0]["porque"], "escrito em 2026 e publicado em 2027"
    assert regras_do_edital.refazer_a_data({**nova, "avisos": []}, date(2027, 2, 10))["avisos"] == []
    assert regras_do_edital.refazer_a_data({"texto": "x", "quadros": []}, date(2027, 1, 29)) is None


# --- o que o sistema ainda não escreve -----------------------------------------------------------------------------------------------------------------------
def _so_o_termo(*frases):
    return [TERMO[0], {"ordem": 2, "chave": "selecao_do_fornecedor", "titulo": "Seleção do fornecedor", "texto": "\n\n".join(frases), "quadros": []}]


OBRA = {**COMPRA, "titulo": "Reforma da escola municipal do bairro Eldorado", "itens": [{"id": 1, "tipo": "servico", "texto": "Reforma do telhado", "quantidade": 1, "unidade": "serviço"}]}


@pytest.mark.parametrize(("compra", "termo", "antigo", "palavra"), [
    ({**COMPRA, "titulo": "Credenciamento de clínicas veterinárias"}, TERMO, "", "credenciamento"),
    (COMPRA, _so_o_termo("A contratação será feita por dispensa de licitação, pelo art. 75, inciso II."), "", "dispensa"),
    (COMPRA, _so_o_termo("A seleção será feita por credenciamento de prestadores."), "", "credenciamento"),
    (COMPRA, _so_o_termo("O vencedor é o de menor preço por item."), "PREFEITURA DE CONTAGEM AVISO DE CONTRATAÇÃO DIRETA Nº 012/2026", "dispensa"),
    (OBRA, TERMO, "", "obra"),
    (COMPRA, _so_o_termo("O objeto é serviço comum de engenharia."), "", "engenharia"),
    (COMPRA, _so_o_termo("O julgamento será pelo maior desconto sobre a tabela."), "", "maior desconto"),
])
def test_a_compra_fora_do_pregao_comum_recebe_uma_frase_e_nunca_um_documento_errado(compra, termo, antigo, palavra):
    for tipo in (edital.EDITAL, edital.MINUTA):
        gravadas = []
        r = edital.RedacaoDoEdital(tipo, compra, Mudo(), lambda p, e: gravadas.append(p.ordem), termo=termo, antigo=antigo, hoje=date(2026, 12, 28), dormir=lambda s: None)
        resumo = r.escrever()
        assert gravadas == [1] and len(r.partes) == 1 and resumo["chamadas"] == 0 and resumo["quebras"] == [] and resumo["sem_lugar"] == []
        frase, falta = r.partes[0].texto.split("\n\n")
        assert frase == resumo["nao_faz"] and frase.count(".") == 1 and "ainda não escreve" in frase and palavra in frase
        assert falta.startswith("[FALTA: ") and "PREGÃO" not in r.partes[0].texto


@pytest.mark.parametrize(("frases", "antigo"), [
    (["A seleção será por pregão eletrônico, porque a dispensa de licitação não cabe pelo valor."], ""),
    (["A modalidade é o pregão eletrônico, com critério de menor preço."], "AVISO DE CONTRATAÇÃO DIRETA Nº 012/2026"),
    (["O credenciamento da licitante na plataforma é condição para participar."], ""),
    (["O critério de julgamento é o menor preço por item, e não o maior desconto."], ""),
])
def test_o_pregao_comum_segue_mesmo_quando_o_texto_fala_das_outras_formas(frases, antigo):
    r = edital.RedacaoDoEdital(edital.EDITAL, COMPRA, Mudo(), lambda p, e: None, termo=_so_o_termo(*frases), antigo=antigo, hoje=date(2026, 12, 28), dormir=lambda s: None)
    assert r.nao_faz is None and r.partes[0].chave == edital.CAPA


def test_a_obra_da_secretaria_de_obras_tem_o_edital_da_concorrencia_e_a_frase_no_lugar_do_contrato():
    compra = {**OBRA, "secretaria_nome": "Secretaria Municipal de Obras e Serviços Urbanos"}
    r, resumo, _ = rodar(edital.EDITAL, compra)
    assert r.nao_faz is None and resumo["quebras"] == [] and "CONCORRÊNCIA" in r.partes[0].texto
    r, resumo, _ = rodar(edital.MINUTA, compra)
    assert "ainda não escreve o contrato de obra" in resumo["nao_faz"] and len(r.partes) == 1
