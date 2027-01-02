"""O que o sistema entrega a quem escreve o estudo e o termo (contato/entrada_da_escrita.py), e a chave única da escrita nova (31/12/2026)."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from contato import acesso_do_piloto, complemento_do_pedido, db, entrada_da_escrita, escrita_da_compra
from contato.escrita_da_compra import ESTUDO, TERMO
from tests.test_compra_em_andamento import (  # noqa: F401
    abrir,
    ate,
    banco,
    certo,
    com_precos,
    escolher,
    escrever,
    piloto,
    quem,
)

TERRAFORM = Path(__file__).parent.parent / "carga_mapa" / "terraform"
MOTIVO = {"motivo": "A unidade recebe 40 pacientes por mês e tem uma cadeira só", "data": "2099-12-31", "prioridade": "alta", "vinculo": ""}
ENTREGA = {"endereco": "Rua de Teste, 10, Centro", "partes": 2, "cada_dias": 30, "prazo_dias": 15, "prazo_uteis": True}
DOTACAO = {"codigo": "1131.10.301.0002.2074.33903000", "fonte": "01500000", "nome_da_acao": "", "natureza": "material de consumo"}
LINHA = {"ano": 2099, "numero": 37, "classe": "CADEIRAS", "classe_codigo": "1", "secretaria": "Secretaria Municipal de Saúde", "valor": 5000.0, "data": "2099-03-01"}


@pytest.fixture
def ligada(monkeypatch):
    monkeypatch.setenv(escrita_da_compra.VARIAVEL_DA_VERSAO, "sem_ia")


def completa(banco, usuario, compra, confirmado=True, **troca):  # noqa: F811
    """O que a página Complete o pedido grava."""
    with acesso_do_piloto.acao_do_usuario(banco, usuario) as a:
        for assunto, valor in {"motivo": MOTIVO, "entrega": ENTREGA, "plano": LINHA, "dotacao": DOTACAO, **troca}.items():
            complemento_do_pedido._gravar(a, usuario, compra, assunto, None, valor, [], "A última compra (da secretaria) usou isto. Confira.", confirmado=confirmado)


def pacote(usuario, compra, tipo=TERMO):
    return certo("documento.entrada", usuario_id=usuario, processo_id=compra, tipo=tipo)


def test_desligada_ou_com_valor_estranho_a_operacao_recusa_e_as_duas_versoes_recebem_a_mesma_entrada(quem, banco, monkeypatch):  # noqa: F811
    compra = abrir(quem["saude"])
    pede = {"usuario_id": quem["saude"], "processo_id": compra, "tipo": TERMO}
    for valor in (None, "", "desligada", "Sem_IA", "1"):
        monkeypatch.delenv(escrita_da_compra.VARIAVEL_DA_VERSAO, raising=False) if valor is None else monkeypatch.setenv(escrita_da_compra.VARIAVEL_DA_VERSAO, valor)
        assert escrita_da_compra.versao() == "" and certo("documento.entrada", **pede) == {"recusado": entrada_da_escrita.DESLIGADA}
    saem = []
    for valor in escrita_da_compra.VERSOES:
        monkeypatch.setenv(escrita_da_compra.VARIAVEL_DA_VERSAO, valor)
        saem.append(certo("documento.entrada", **pede))
    assert saem[0] == saem[1] and saem[0]["entrada"]["pedido"]["itens"][0]["texto"] == "cadeira de rodas"
    assert certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)["documentos"] == {}


def test_a_chave_nasce_desligada_e_chega_igual_as_tres_funcoes():
    redator = (TERRAFORM / "compras_redator.tf").read_text(encoding="utf-8")
    dela = re.search(r'variable "escrita_da_compra" \{.*?\n\}', redator, re.S)[0]
    assert re.search(r'default\s+= "desligada"', dela) and re.findall(r'"(\w+)"', re.search(r"contains\((.*?)\]", dela)[1]) == ["desligada", *escrita_da_compra.VERSOES]
    for variavel in (escrita_da_compra.VARIAVEL_DA_VERSAO, escrita_da_compra.VARIAVEL_POR_COMPRA, escrita_da_compra.VARIAVEL_POR_DOCUMENTO):
        assert re.search(rf"\b{variavel}\b\s+= (?:var|tostring)", redator), variavel
    padroes = re.findall(r'variable "perguntas_por_\w+" \{.*?default\s+= (\d+)', redator, re.S)
    assert padroes == [str(escrita_da_compra.PADRAO)] * 2
    for arquivo, funcao in (("compras_redator.tf", "compras_redator"), ("compras_tela.tf", "compras_tela"), ("compras_funcoes.tf", "compras_banco")):
        bloco = re.search(rf'resource "aws_lambda_function" "{funcao}" \{{.*?\n\}}', (TERRAFORM / arquivo).read_text(encoding="utf-8"), re.S)[0]
        assert "merge(local.escrita_da_compra, {" in bloco, funcao


def test_o_pedido_confirmado_chega_com_o_motivo_a_forma_a_fonte_de_cada_preco_e_o_codigo_da_secretaria(quem, banco, ligada):  # noqa: F811
    banco.execute("UPDATE usuario SET cargo = 'Enfermeira chefe' WHERE id = %s", (quem["saude"],))
    banco.commit()
    compra = abrir(quem["saude"])
    completa(banco, quem["saude"], compra)
    ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    com_precos(quem["saude"], compra)
    e, hoje = pacote(quem["saude"], compra)["entrada"], date.fromisoformat(db.agora_iso()[:10]).strftime("%d/%m/%Y")
    assert (e["data_da_compra"], e["documento_pedido"]) == (hoje, "estudo e termo")
    assert (e["forma_da_compra"], e["base_legal"]) == ("pregão eletrônico, menor preço [forma da compra]", "Lei 14.133/2021, art. 28, I [forma da compra]")
    p = e["pedido"]
    assert p["codigo_da_secretaria"] == "saude" and p["itens"] == [{"numero": 1, "texto": "cadeira de rodas", "quantidade": 2, "unidade": "unidade", "codigo_do_catalogo_federal": "VAZIO"}]
    assert p["motivo"] == "A unidade recebe 40 pacientes por mês e tem uma cadeira só. [pedido]"
    assert (p["data_em_que_precisa"], p["prioridade"], p["depende_de_outro_pedido"]) == ("31/12/2099 [pedido]", "alta [pedido]", "não [pedido]")
    assert (p["endereco"], p["numero_de_entregas"], p["intervalo_entre_entregas"]) == ("Rua de Teste, 10, Centro [pedido]", "2 [pedido]", "30 dias [pedido]")
    assert p["prazo_de_entrega_ou_inicio"] == "15 dias úteis, contados da ordem de fornecimento [pedido]"
    assert p["dotacao"] == "1131.10.301.0002.2074, natureza 33903000, fonte 01500000 [pedido]" and p["confirmado_pelo_servidor"] == "sim"
    assert e["plano_anual"] == {"linha": "2099 | item 37 | cadeiras | Secretaria Municipal de Saúde [pedido]", "valor_e_data_da_linha": "R$ 5.000,00, para 01/03/2099 [plano anual]"}
    assert e["precos"]["por_item"] == [{"numero": 1, "valor_de_um": "R$ 110,00 [pesquisa de preços]", "total": "R$ 220,00 [pesquisa de preços]", "quantos_precos": 3}]
    assert e["precos"]["total_da_compra"] == "R$ 220,00 [pesquisa de preços]" and e["precos"]["justificativa_com_menos_de_3"] == "não se aplica"
    assert all(f"R$ {v},00, resposta de empresa ao pedido de preço, em {hoje}" in e["precos"]["fontes"] for v in (100, 110, 120)) and "Empresa A" not in e["precos"]["fontes"]
    assert e["alem_das_seis"]["quem_elabora"] == "Enfermeira chefe [cadastro]" and "Sara" not in str(e)


def test_o_que_falta_vai_vazio_e_quem_nao_tem_cargo_no_cadastro_tambem(quem, ligada):  # noqa: F811
    e = pacote(quem["saude"], abrir(quem["saude"]))["entrada"]
    assert {k for k, v in e["pedido"].items() if v == "VAZIO"} == {
        "motivo", "data_em_que_precisa", "prioridade", "depende_de_outro_pedido", "endereco", "numero_de_entregas", "intervalo_entre_entregas", "prazo_de_entrega_ou_inicio", "dotacao",
        "medidas_que_mudam_o_preco"}
    assert e["pedido"]["confirmado_pelo_servidor"].startswith("não, falta confirmar: motivo")
    assert e["precos"]["total_da_compra"] == e["precos"]["fontes"] == e["plano_anual"]["linha"] == e["alem_das_seis"]["quem_elabora"] == e["compra_parecida"]["compra"] == "VAZIO"


def test_a_sugestao_que_ninguem_confirmou_chega_a_tela_como_sugestao(quem, banco, ligada):  # noqa: F811
    compra = abrir(quem["saude"])
    completa(banco, quem["saude"], compra, confirmado=False)
    p = pacote(quem["saude"], compra)["entrada"]["pedido"]
    assert p["endereco"] == "Rua de Teste, 10, Centro (sugestão: a última compra da secretaria usou isto, e a secretaria ainda não confirmou)" and p["depende_de_outro_pedido"] == "VAZIO"
    texto = f"1. OBJETO\n\n1.1. A entrega é neste endereço: {p['endereco']}.\n"
    escrita = escrita_da_compra.converter({TERMO: texto}, "")[TERMO]
    assert escrita["partes"][0]["texto"] == "1.1. A entrega é neste endereço: Rua de Teste, 10, Centro." and "a última compra da secretaria" in escrita["sugestoes"][0]["origem"]


@pytest.mark.parametrize("forma, motivo, nome, base, documento, norma", [
    ("dispensa_por_valor", None, "dispensa, menor preço", "art. 75, II", "termo", "art. 95, I"),
    ("fornecedor_unico", "Só o fabricante vende a peça original.", "inexigibilidade", "art. 74. O inciso é VAZIO", "termo", "art. 23, § 4º"),
    ("emergencia", "A chuva derrubou o telhado da unidade.", "dispensa de emergência, menor preço", "art. 75, VIII", "termo", "art. 4º, § 2º, IV"),
    ("compra_por_ata", "Ata 12/2026, da Administração", "compra por ata de registro de preços", "846/2023", "estudo e termo", "arts. 82 a 86"),
    ("licitacao", None, "pregão eletrônico, menor preço", "art. 28, I", "estudo e termo", "973/2023")])
def test_a_forma_que_o_servidor_muda_troca_a_base_legal_o_documento_e_a_norma(quem, banco, ligada, forma, motivo, nome, base, documento, norma):  # noqa: F811
    compra = abrir(quem["saude"], forma="emergencia" if forma == "licitacao" else "licitacao") if forma != "licitacao" else abrir(quem["saude"], forma=None)
    completa(banco, quem["saude"], compra)
    escolher(quem["saude"], compra)
    certo("compra.mudar_a_forma", usuario_id=quem["saude"], processo_id=compra, forma=forma, **({"motivo": motivo} if motivo else {}))
    e = pacote(quem["saude"], compra)["entrada"]
    normas = " ".join(e["lei"]["normas_na_data_da_compra"])
    assert e["forma_da_compra"].startswith(nome) and base in e["base_legal"] and e["documento_pedido"] == documento and norma in normas
    assert e["alem_das_seis"].get("motivo_da_forma", "") == (motivo.rstrip(".") + " [forma da compra]" if motivo else "")
    assert ("A aprovação da autoridade é VAZIO" in e["alem_das_seis"]["estudo_da_mesma_compra"]) == (documento == "termo" and forma != "emergencia")          # na emergência ninguém aprova a justificativa


def test_o_limite_e_a_norma_seguem_o_dia_do_documento_e_o_registro_de_precos_sai_da_dotacao(quem, banco, ligada):  # noqa: F811
    compra = abrir(quem["saude"], forma="dispensa_por_valor")
    completa(banco, quem["saude"], compra)
    lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)
    normas = {dia: " ".join(entrada_da_escrita.montar(lida, tipo=TERMO, dia=dia)["lei"]["normas_na_data_da_compra"]) for dia in (date(2026, 12, 31), date(2027, 1, 1))}
    assert "R$ 65.492,11" in normas[date(2026, 12, 31)] and "R$ 80.000,00 em 2026" in normas[date(2026, 12, 31)]
    assert "R$ 68.817,19" in normas[date(2027, 1, 1)] and "R$ 137.634,36 em 2027" in normas[date(2027, 1, 1)] and "80.000" not in normas[date(2027, 1, 1)]
    na_ata = abrir(quem["saude"])
    completa(banco, quem["saude"], na_ata, dotacao={"registro_de_precos": True})
    e = pacote(quem["saude"], na_ata)["entrada"]
    assert "com registro de preços" in e["forma_da_compra"] and "arts. 82 a 86" in e["base_legal"] and e["pedido"]["dotacao"] == "registro de preços [pedido]"


def test_o_termo_recebe_o_estudo_as_perguntas_dele_e_as_respostas(quem, banco, ligada):  # noqa: F811
    compra = abrir(quem["saude"])
    completa(banco, quem["saude"], compra)
    escolher(quem["saude"], compra)
    documento = escrever(quem["saude"], compra, ESTUDO, texto="1.1. A unidade precisa de [FALTA: prazo].")
    pergunta = {"id": "p1", "numero": 1, "assunto": "prazo", "texto": "Há estoque?", "ja_feita": False, "lugares": [], "partes": [], "opcoes": [{"rotulo": "Sim", "entra": {}, "pede": []}, {"rotulo": "Não", "entra": {}, "pede": []}]}
    ficha = {**escrita_da_compra.na_ficha({}, ESTUDO, {"partes": [], "perguntas": [pergunta], "sugestoes": []}),
             "respostas": {"p1": {"opcao": 1, "valores": {}}, "p2": {"opcao": None, "valores": {"prazo": "20 dias úteis"}}}}
    certo("documento.guardar_ficha", usuario_id=quem["saude"], documento_id=documento, ficha=ficha)
    lido = pacote(quem["saude"], compra)
    assert lido["texto_do_estudo"].startswith("1. Por que comprar\n\n1.1. A unidade precisa de [FALTA: prazo].") and [q["id"] for q in lido["perguntas_do_estudo"]] == ["p1"]
    assert lido["respostas"] == ficha["respostas"]
    assert lido["entrada"]["respostas_ja_dadas"] == [{"dado": "Há estoque?", "resposta": "Não"}, {"dado": "prazo", "resposta": "20 dias úteis"}]
    do_estudo = pacote(quem["saude"], compra, ESTUDO)
    assert do_estudo["texto_do_estudo"] == "" and do_estudo["perguntas_do_estudo"] == []


def test_a_compra_parecida_vem_com_o_nome_a_data_e_o_termo_dela(quem, banco, ligada, monkeypatch):  # noqa: F811
    banco.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, orgao, ano_da_compra, numero_da_compra, processo, modalidade_nome, objeto, valor_estimado, publicada_em, link_do_portal, lido_em, "
                  "atualizado_em) VALUES ('k', '1', 'MUNICIPIO DE CONTAGEM', 2025, '56', '181', 'Pregão - Eletrônico', 'Cadeiras de rodas', 1000, '2025-11-06', 'https://exemplo.example/1', 'x', 'x')")
    banco.commit()
    compra = abrir(quem["saude"])
    lido = {"escolha": {"origem": "contagem", "chave_compra": "k", "objeto": "Cadeiras de rodas", "orgao": "MUNICIPIO DE CONTAGEM"}, "partes": [{"vale": True, "texto": "O termo dela."}, {"vale": False, "texto": "Repetido."}]}
    monkeypatch.setattr(entrada_da_escrita.compras_para_escolher, "modelo", lambda *_, **__: lido)
    r = pacote(quem["saude"], compra)
    assert r["entrada"]["compra_parecida"] == {"compra": "Pregão 56/2025, processo 181, Cadeiras de rodas", "data_dela": "06/11/2025", "orgao": "MUNICIPIO DE CONTAGEM",
                                               "documento_dela": "https://exemplo.example/1", "o_que_ela_tem_de_diferente": "O valor estimado dela era R$ 1.000,00"}
    assert r["texto_da_parecida"] == "O termo dela." and r["parecida_de_fora"] is None
    lido.update(escolha={"origem": "outro_orgao", "chave_compra": "de-fora", "objeto": "Cadeiras", "orgao": "Prefeitura, Outra"}, partes=[])
    r = pacote(quem["saude"], compra)
    assert r["parecida_de_fora"] == "de-fora" and r["entrada"]["compra_parecida"]["compra"] == "Compra de Prefeitura Outra, Cadeiras"


def test_a_fonte_do_preco_publico_diz_o_orgao_o_dia_e_a_correcao_e_item_sem_preco_deixa_o_total_vazio():
    publico = {"vale": 95.0, "preco": 90.0, "conta": {"vezes": 1.05}, "dia": "2025-10-10", "orgao": "Prefeitura de Teste", "cidade": "Teste", "uf": "MG", "fonte": "Portal Nacional", "usa": True}
    item = {"precos": [publico, {**publico, "usa": False, "orgao": "Outra"}], "cotacoes": [], "valem": 1, "falta": None, "justificativa": "Só há uma compra igual.", "unitario": Decimal("95.00"), "total": Decimal("190.00"), "espera": False}
    dele = entrada_da_escrita._dos_precos({"itens": [item], "total": Decimal("190.00")})
    assert "R$ 95,00, que era R$ 90,00 e foi corrigido pelo IPCA, compra pública de Prefeitura de Teste, Teste/MG, em 10/10/2025, Portal Nacional" in dele["fontes"] and "Outra" not in dele["fontes"]
    assert dele["justificativa_com_menos_de_3"] == "Item 1: Só há uma compra igual." and dele["total_da_compra"] == "R$ 190,00 [pesquisa de preços]"
    assert [entrada_da_escrita._um(v) for v in ("0.9600", "0.0550", "0.0123", 1371.5, 2)] == ["R$ 0,96", "R$ 0,055", "R$ 0,0123", "R$ 1.371,50", "R$ 2,00"]
    sem = {**item, "precos": [], "valem": 0, "falta": "sem_preco", "justificativa": "", "unitario": None, "total": None}
    dele = entrada_da_escrita._dos_precos({"itens": [item, sem], "total": Decimal("190.00")})
    assert dele["total_da_compra"] == "VAZIO" == dele["justificativa_com_menos_de_3"] and "Item 2: VAZIO." in dele["fontes"] and dele["por_item"][1]["valor_de_um"] == "VAZIO"


def test_a_compra_de_outra_secretaria_e_o_documento_que_nao_e_da_escrita_nova_sao_recusados(quem, ligada):  # noqa: F811
    compra = abrir(quem["saude"])
    assert "recusado" in pacote(quem["obras"], compra) and "recusado" in pacote(quem["saude"], compra, "edital")


def test_a_norma_do_objeto_vai_como_sugestao_porque_a_tabela_casa_por_palavra(quem, ligada):  # noqa: F811
    lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=abrir(quem["saude"]))
    lida["itens"][0]["texto"] = "Antena telescópica de 5 estágios"
    regulado = entrada_da_escrita.montar(lida, tipo=TERMO, dia=date(2027, 1, 4))["lei"]["objeto_regulado"]
    escrita = escrita_da_compra.converter({TERMO: f"1. REQUISITOS\n\n1.1. {regulado}.\n"}, "")[TERMO]
    assert "Lei 11.788/2008" in regulado and "tabela das normas por objeto" in escrita["sugestoes"][0]["origem"] and "sugestão" not in escrita["partes"][0]["texto"]


@pytest.mark.parametrize("plano, dita", [({"no_plano": True}, "Está no plano anual de contratações. O número da linha é VAZIO. [pedido]"), ({"fora_do_plano": True}, "não está no plano [pedido]")])
def test_o_sim_ou_nao_do_plano_e_as_varias_verbas_chegam_a_quem_escreve(quem, banco, ligada, plano, dita):  # noqa: F811
    compra = abrir(quem["saude"])
    completa(banco, quem["saude"], compra, plano=plano, dotacao={**DOTACAO, "outras": [{"codigo": "1131.10.302.0002.2075.33903000", "fonte": ""}]})
    e = pacote(quem["saude"], compra)
    assert e["entrada"]["plano_anual"]["linha"] == dita
    assert e["entrada"]["pedido"]["dotacao"] == "1131.10.301.0002.2074, natureza 33903000, fonte 01500000 e 1131.10.302.0002.2075, natureza 33903000 [pedido]. A fonte do dinheiro é VAZIO"
    assert e["verba"]["um"]["confirmado"] is True and len(e["verba"]["valores"]) == 1


@pytest.mark.parametrize("objeto", ["Detergente neutro de 500 ml", "Soro fisiológico de 500 ml", "Transporte escolar"])
def test_quem_escreve_nao_parte_a_exigencia_no_meio_e_o_papel_sai_sem_a_marca(quem, ligada, objeto):  # noqa: F811
    lida = certo("compra.ler", usuario_id=quem["saude"], processo_id=abrir(quem["saude"]))
    lida["itens"][0]["texto"] = objeto
    regulado = entrada_da_escrita.montar(lida, tipo=TERMO, dia=date(2027, 1, 4))["lei"]["objeto_regulado"]
    assert regulado.count("(sugestão: ") > 1
    # a versão sem IA separa as exigências assim, e juntava só os pedaços com a palavra "licença" ou "alvará"
    assert re.split(r", (?=[a-zà-ú]+)| e (?=(?:alvará|licença|registro|certificado|produto)\b)", regulado) == [regulado]
    e = escrita_da_compra.converter({TERMO: f"1. REQUISITOS\n\n1.1. {regulado}.\n"}, f"1. A norma vale? {regulado} (a) sim (b) não\n")[TERMO]
    assert escrita_da_compra.NAO_SEPARA in regulado and escrita_da_compra.NAO_SEPARA not in str(e) and "\\u2060" not in str(e)
    assert ", art. " in e["partes"][0]["texto"] and e["partes"][0]["texto"].count("(") == e["partes"][0]["texto"].count(")") and "sugest" not in e["partes"][0]["texto"]


@pytest.mark.parametrize("itens, codigo, servico", [
    ([("material", "Aluguel de cadeira", "unidade")], "", False), ([("servico", "Cadeira", "unidade")], "", True), ([("servico", "Limpeza", "mês"), ("material", "Sabão", "caixa")], "", False),
    ([(None, "Cadeira de rodas", "unidade")], "1131.10.301.0002.2074.33903900", True), ([(None, "Limpeza de vidro", "unidade")], "1131.10.301.0002.2074.44905200", False),
    ([(None, "Licença de programa", "unidade")], "1131.10.301.0002.2074.33904000", False), ([(None, "Prestação de serviços de lavagem de roupa", "quilo")], "", True),
    ([(None, "Produto de limpeza", "caixa")], "", False), ([(None, "Carro de som", "hora")], "", True), ([(None, "Curso", "vaga"), (None, "Apostila", "unidade")], "", False), ([(None, "Cadeira", "unidade")], "", False)])
def test_o_item_sem_codigo_e_servico_pela_dotacao_e_depois_pelo_que_a_pessoa_escreveu(itens, codigo, servico):
    compra = {"itens": [{"tipo": t, "texto": x, "unidade": u} for t, x, u in itens], "pedido": {"dotacao": {"codigo": codigo}}}
    assert entrada_da_escrita.e_servico(compra) is servico
