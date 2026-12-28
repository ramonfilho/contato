"""O que o termo decide, lido pelo modelo e conferido pelo programa: só vale a palavra que está no parágrafo e que a frase não nega."""
import json
from datetime import date

import pytest

from contato import leitura_do_termo, regras_do_edital, regras_do_termo


def lidos(*textos, chave="selecao_do_fornecedor"):
    return leitura_do_termo.paragrafos([{"chave": chave, "titulo": "Seleção do fornecedor", "texto": t} for t in textos])


def responde(**r):
    return json.dumps({"tecnica": [], "proposta": [], **r})


def test_o_registro_no_crm_entra_pelo_nome_e_o_atestado_negado_nao_entra():
    ps = lidos("A empresa apresenta o registro da empresa no Conselho Regional de Medicina.", "Não se exige atestado de capacidade técnica.")
    r = regras_do_termo.ler(ps, responde(tecnica=[{"p": 1, "documento": "registro da empresa no Conselho Regional de Medicina"}, {"p": 2, "documento": "atestado de capacidade técnica"}, {"p": 1, "documento": "alvará"}]))
    assert r["tecnica"] == [{"documento": "registro da empresa no Conselho Regional de Medicina", "p": 1}]


@pytest.mark.parametrize("campo, frase, vale", [("continuo", "O serviço não tem natureza contínua.", False), ("continuo", "O serviço tem natureza contínua.", True), ("parcelada", "Não serão aceitas entregas parciais, por ordem.", False),
                                                ("economica_dispensada", "Não se exige qualificação econômico-financeira.", True), ("onde_entrega_a_amostra", "A amostra é entregue em até 5 dias úteis.", False)])
def test_a_frase_que_nega_nao_vira_regra(campo, frase, vale):
    assert (campo in regras_do_termo.ler(lidos(frase), responde(**{campo: {"p": 1, "trecho": frase}}))) is vale


def test_quem_diz_que_nao_e_continuo_vence_a_execucao_continua():
    ps = lidos("O serviço não tem natureza contínua.", "O serviço será executado de forma contínua por 10 meses.")
    r = regras_do_termo.ler(ps, responde(continuo={"p": 2, "trecho": "executado de forma contínua por 10 meses"}, nao_continuo={"p": 1, "trecho": "O serviço não tem natureza contínua"}))
    assert "continuo" not in r and "nao_continuo" in r


def test_a_lista_vazia_com_documento_no_termo_pede_a_segunda_leitura():
    ps, tarefas = lidos("A licitante comprova a habilitação com o responsável técnico indicado."), []

    def chama(entrada, tarefa, sistema):
        tarefas.append(tarefa)
        return responde(tecnica=[] if len(tarefas) == 1 else [{"p": 1, "documento": "responsável técnico"}])
    assert regras_do_termo.perguntar(ps, chama)["tecnica"] and tarefas == ["edital_regras", "edital_regras_de_novo"]


def test_o_laudo_pedido_com_a_proposta_entra_mesmo_sem_o_modelo_listar():
    r = regras_do_termo.ler(lidos("O laudo de laboratório é entregue com a proposta. O manual vem na entrega."), responde())
    assert [d["documento"] for d in r["proposta"]] == ["laudo de laboratório é"[:20]] or r["proposta"][0]["documento"].startswith("laudo de laboratório")


@pytest.mark.parametrize("numero, unidade, sai", [("2.400", "quilograma", "2.400 quilogramas"), ("1.460", "plantão", "1.460 plantões"), ("1", "escola", "1 escola"), ("12", "mês", "12 meses"), ("5", "kg", "5 kg"), ("3", "caixa com 12", "3 caixas com 12"), ("2", "unidades", "2 unidades")])
def test_a_unidade_vai_para_o_plural(numero, unidade, sai):
    assert regras_do_edital.quantos(numero, unidade) == sai


def test_o_objeto_ganha_o_artigo_e_a_tela_avisa_da_projecao():
    assert regras_do_edital.com_artigo("aquisição de ração") == "a aquisição de ração" and regras_do_edital.sem_o_registro("registro de Preços para aquisição de café") == "aquisição de café"
    assert "projeção" in regras_do_edital.aviso_do_limite(date(2027, 1, 5))["trecho"] and regras_do_edital.aviso_do_limite(date(2026, 12, 1)) is None


@pytest.mark.parametrize("nota, tabela, sabe", [("30/12/2026", "137.638,20", True), ("29/12/2025", "137.638,20", False), ("30/12/2026", "900,00", False)])
def test_o_valor_do_ano_vem_do_decreto_assim_que_ele_sai(monkeypatch, nota, tabela, sabe):
    monkeypatch.setattr(regras_do_edital, "DO_ART_75_I", dict(regras_do_edital.DO_ART_75_I))
    paginas = {regras_do_edital.PAGINA_DA_LEI: f"<p>Art. 75. É dispensável: I - obras; (Vide Decreto nº 13.900, de {nota})</p>"}
    assert regras_do_edital.busca_o_ato(2027, lambda e: paginas.get(e, f"<td>art. 75, caput, inciso I</td><td>R$ {tabela} (por extenso)</td>")) is sabe
    assert (regras_do_edital.valor_do_art_75_i(2027)[1:] == ("Decreto nº 13.900/2026", True)) is sabe
