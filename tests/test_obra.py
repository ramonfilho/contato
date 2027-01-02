"""A compra de obra: o tipo, o recado para a engenharia, os papéis que chegam e a folha (contato/obra.py e contato/tela_da_obra.py, 31/12/2026)."""
from __future__ import annotations

import base64
import html
import io
import re
import zipfile
from decimal import Decimal

import pytest

from contato import etapas_da_compra, obra, tela_do_documento, tela_do_piloto
from contato import forma_da_compra as formas
from tests.test_compra_em_andamento import abrir, andar, ate, banco, certo, escolher, escrever, piloto, quem  # noqa: F401
from tests.test_consertos_do_qa import CONFIRMA
from tests.test_documento_em_pdf import paginas
from tests.test_forma_da_compra import _banco_do_teste, confirma_o_motivo  # noqa: F401
from tests.test_papel_so_sai_completo import cadastro, responde  # noqa: F401
from tests.test_requisicao_e_liberacoes import com_precos  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401

TELHADO, MANUTENCAO, LIMPEZA, MESA = 19224, 1627, 24023, 13200
DO_CATALOGO = [(TELHADO, "TIPOS ESPECIAIS DE SERVIÇOS DE CONSTRUÇÃO", "CONSTRUCAO / MANUTENCAO / REFORMA - TELHADO"), (MANUTENCAO, "TIPOS ESPECIAIS DE SERVIÇOS DE CONSTRUÇÃO", "MANUTENCAO / REFORMA PREDIAL"),
               (LIMPEZA, "SERVIÇOS DE LIMPEZA", "LIMPEZA PREDIAL"), (MESA, "TIPOS ESPECIAIS DE SERVIÇOS DE CONSTRUÇÃO", "CONFECCAO DE MOVEL DE MADEIRA")]


@pytest.fixture
def catalogo(banco):  # noqa: F811
    for codigo, grupo, descricao in DO_CATALOGO:
        banco.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) VALUES ('servico', %s, %s, 54, %s, 'ativo', '2026-12-20') "
                      "ON CONFLICT DO NOTHING", (codigo, descricao, grupo))
    return banco


def pedir(usuario, texto, codigo=TELHADO, tipo="servico"):
    item = {"texto": texto, "quantidade": "1", "unidade": "unidade", "tipo": tipo if codigo else None, "codigo": codigo, **({"escolha": {"por": "pessoa", "para": texto}} if codigo else {})}
    return certo("pedido.abrir", usuario_id=usuario, secretaria="saude", itens=[item])["id"]


def ler(usuario, compra):
    return certo("compra.ler", usuario_id=usuario, processo_id=compra)


def mudar(usuario, compra, tipo, **mais):
    return certo("compra.mudar_o_tipo", usuario_id=usuario, processo_id=compra, tipo=tipo, **mais)


def momento(usuario, compra):
    return etapas_da_compra.situar(ler(usuario, compra))["momento"]


def texto_do_pdf(resposta):
    return " ".join(paginas(base64.b64decode(resposta["body"])))


# ---------- o sistema reconhece o tipo sozinho ----------

@pytest.mark.parametrize("texto, codigo, tipo", [
    ("reforma do telhado da escola", TELHADO, obra.OBRA), ("construção de uma creche", None, obra.OBRA), ("Pavimentação da Rua Dois", None, obra.OBRA), ("obra de ampliação da escola", None, obra.OBRA),
    ("pequena reforma do banheiro", None, obra.OBRA), ("reforma pequena no banheiro da escola", MANUTENCAO, obra.OBRA),
    ("manutenção predial da escola", MANUTENCAO, obra.ENGENHARIA), ("manutenção predial", None, obra.ENGENHARIA), ("conserto do telhado do posto", TELHADO, obra.ENGENHARIA),
    ("manutenção elétrica, com planilha de engenheiro", LIMPEZA, obra.ENGENHARIA), ("projeto de reforma da escola", TELHADO, obra.ENGENHARIA),
    # a compra comum que cita obra no texto
    ("limpeza com mão de obra", LIMPEZA, obra.COMUM), ("limpeza com mão de obra", None, obra.COMUM), ("limpeza depois da obra da escola", None, obra.COMUM), ("tinta para a reforma da escola", None, obra.COMUM),
    ("capacete para obra", None, obra.COMUM), ("manutenção do elevador da escola", None, obra.COMUM), ("reforma de cadeiras", None, obra.COMUM), ("armário para a obra da creche", MESA, obra.COMUM),
    ("planilha eletrônica", None, obra.COMUM), ("recuperação de obra de arte", None, obra.COMUM), ("papel sulfite", None, obra.COMUM), ("serviço de engenharia para laudo", None, obra.ENGENHARIA), ("engenharia de software", None, obra.COMUM)])
def test_o_tipo_sai_do_item_e_do_comeco_da_frase(catalogo, quem, texto, codigo, tipo):  # noqa: F811
    lida = ler(quem["saude"], pedir(quem["saude"], texto, codigo))
    assert obra.tipo(lida) == tipo and lida["de_obra"] is (tipo != obra.COMUM)


def test_o_material_nunca_e_obra():
    assert not obra.reconhece([{"tipo": "material", "codigo": TELHADO, "texto": "reforma do telhado da escola"}], {TELHADO})


# ---------- o que a obra recebe ----------

def test_a_obra_espera_a_engenharia_e_nao_pede_modelo_nem_estudo(catalogo, quem, site, monkeypatch):  # noqa: F811
    monkeypatch.setenv(tela_do_documento.VARIAVEL_DO_EXEMPLO, "1")
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    compra = pedir(quem["saude"], "reforma do telhado da escola")
    assert momento(quem["saude"], compra) == "pedido"          # a obra também começa na página do pedido, e só vai para a engenharia depois dela
    responde(catalogo, quem["saude"], compra)
    s = etapas_da_compra.situar(ler(quem["saude"], compra))
    assert (s["momento"], s["vez"], s["falta"]) == ("engenharia", "secretaria", "Falta a engenharia mandar o projeto e a planilha.")
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "Copiar o recado e baixar os PDFs" in pagina and "data-escolhe-o-modelo" not in pagina and "data-adianta-os-precos" not in pagina and "Os papéis chegaram?" in pagina
    assert "Falta a engenharia mandar o projeto e a planilha." in site.pagina("saude", "/compras")
    # nenhuma página de documento diz que o sistema não escreve, nem traz o botão de escrever, com o redator de exemplo ligado
    for tipo in ("estudo_tecnico", "termo_de_referencia", "edital"):
        do_documento = site.pagina("saude", "/documento", f"processo={compra}&tipo={tipo}")
        assert "ainda não escreve" not in do_documento and 'value="escrever"' not in do_documento and "a engenharia traz o projeto e a planilha" in do_documento, tipo


def test_nem_pelo_envio_direto_o_sistema_escreve_em_obra(catalogo, quem):  # noqa: F811
    compra = pedir(quem["saude"], "papel sulfite", None)
    escolher(quem["saude"], compra)
    documento = certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")
    assert documento["chamar"]
    mudar(quem["saude"], compra, obra.OBRA)          # a compra virou obra no meio da escrita
    assert "recusado" in certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico", de_novo=True) and momento(quem["saude"], compra) == "engenharia"
    catalogo.execute("UPDATE documento_do_processo SET chamado_em = '2026-01-01T00:00:00-03:00' WHERE id = %s", (documento["documento_id"],))
    assert certo("documento.retomar", usuario_id=quem["saude"], processo_id=compra, tipo="estudo_tecnico")["chamar"] is False


def test_o_recado_traz_o_pedido_e_os_papeis_da_lei(catalogo, quem, site):  # noqa: F811
    compra = pedir(quem["saude"], "reforma do telhado da escola")
    responde(catalogo, quem["saude"], compra)
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    recado = html.unescape(re.search(r'id="recado-da-obra"[^>]*>(.*?)</textarea>', pagina, re.DOTALL)[1])
    for trecho in ("reforma do telhado da escola (1 unidade)", "Projeto básico completo", "Projeto executivo", "sem ele", "Planilha orçamentária completa", "ART ou RRT", "Licença ambiental prévia", "Só quando couber",
                   "número do processo no SEI", "Secretaria Municipal de Saúde"):
        assert trecho in recado, trecho
    assert "—" not in recado and ";" not in recado


def test_os_papeis_que_chegam_entram_na_folha_e_no_documento_do_pedido(catalogo, quem, site, cadastro):  # noqa: F811
    compra = pedir(quem["saude"], "reforma do telhado da escola")
    responde(catalogo, quem["saude"], compra)
    vazia = texto_do_pdf(site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=folha_da_obra"))
    assert "Nenhum papel chegou ainda." in vazia and "Informado pela secretaria, sem conferência do conteúdo." in vazia and "Falta o valor da planilha" in vazia
    campos = {"processo": str(compra), "acao": "obra", "chegou_projeto": "1", "chegou_planilha": "1", "valor_da_planilha": "195.500,00", "data_base": "outubro de 2026", "prazo_da_obra": "180 dias", "sei_da_obra": "2026.01.123"}
    volta = site.abre("saude", "/compra", campos=campos)
    assert volta["statusCode"] == 303 and "baixar=1" in volta["headers"]["location"]
    folha = texto_do_pdf(site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=folha_da_obra"))
    for trecho in ("Chegaram 2 de 5.", "R$ 195.500,00", "10/2026", "180 dias", "SEI: 2026.01.123"):
        assert trecho in folha, trecho
    assert "R$ 195.500,00, pela planilha da engenharia, com data-base de 10/2026" in texto_do_pdf(site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=pedido"))
    pagina = site.pagina("saude", "/compra", f"processo={compra}&feito=obra&baixar=1")
    assert "Faltam 3 papéis da engenharia." in pagina and "Copiar o recado do que falta" in pagina and "data-baixa-sozinho" in pagina and "Papéis da engenharia que chegaram: Projeto básico completo, Planilha" in pagina
    recado = html.unescape(re.search(r'id="recado-da-obra"[^>]*>(.*?)</textarea>', pagina, re.DOTALL)[1])
    assert "O que ainda falta receber:\n1. Projeto executivo" in recado and "Planilha orçamentária completa" not in recado
    # chegou o resto: um campo só liga os cinco, e o segundo envio igual não grava outra linha
    assert site.abre("saude", "/compra", campos={**campos, "chegou_tudo": "1"})["statusCode"] == 303
    quantas = catalogo.execute("SELECT count(*) AS n FROM campo_da_compra WHERE processo_id = %s", (compra,)).fetchone()["n"]
    assert site.abre("saude", "/compra", campos={**campos, "chegou_tudo": "1"})["statusCode"] == 303
    assert catalogo.execute("SELECT count(*) AS n FROM campo_da_compra WHERE processo_id = %s", (compra,)).fetchone()["n"] == quantas
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "Os papéis da engenharia chegaram." in pagina and "data-baixa-sozinho" not in pagina


def test_baixar_todos_leva_o_pedido_e_a_folha_e_a_compra_comum_nao_tem_folha(catalogo, quem, site, cadastro):  # noqa: F811
    compra = pedir(quem["saude"], "reforma do telhado da escola")
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=todos")["body"]))) as z:
        assert z.namelist() == ["1 Folha dos Papéis da Engenharia.pdf"]          # o documento do pedido espera o que falta, e a página diz isso
    assert "Ainda não sai em PDF, porque falta preencher" in site.pagina("saude", "/compras", f"processo={compra}&painel=documentos")
    responde(catalogo, quem["saude"], compra)
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=todos")["body"]))) as z:
        assert z.namelist() == ["1 Documento de Formalização da Demanda.pdf", "2 Folha dos Papéis da Engenharia.pdf"]
    comum = pedir(quem["saude"], "papel sulfite", None)
    assert site.abre("saude", "/documento/baixar", f"processo={comum}&tipo=folha_da_obra")["statusCode"] == 303
    pagina = site.pagina("saude", "/compra", f"processo={comum}")
    assert "Folha dos papéis" not in pagina and "Os papéis chegaram?" not in pagina and "É obra" in pagina


@pytest.mark.parametrize("campo, escrito, frase", [("valor_da_planilha", "muito", "valor total da planilha"), ("valor_da_planilha", "0", "valor total da planilha"), ("data_base", "13/2026", "mês e o ano"),
                                                    ("prazo_da_obra", "6", "em dias ou em meses")])
def test_o_que_nao_da_para_ler_volta_com_o_que_a_pessoa_escreveu(catalogo, quem, site, campo, escrito, frase):  # noqa: F811
    compra = pedir(quem["saude"], "reforma do telhado da escola")
    volta = site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "obra", "chegou_art": "1", campo: escrito})
    assert volta["statusCode"] == 400 and frase in volta["body"] and f'value="{escrito}"' in volta["body"] and re.search(r'id="chegou_art"[^>]* checked', volta["body"])
    assert not catalogo.execute("SELECT 1 FROM campo_da_compra WHERE processo_id = %s", (compra,)).fetchone()


@pytest.mark.parametrize("escrito, lido", [("195,500.00", "195500.00"), ("1,195,500.5", "1195500.5"), ("195.500,00", "195500.00"), ("195500", "195500"), ("195500,5", "195500.5"), ("1.195.500", "1195500"), ("195,500", "195.500"),
                                             ("0.250", "0.250")])
def test_o_valor_copiado_de_uma_planilha_em_ingles_nao_encolhe(escrito, lido):
    assert tela_do_piloto._valor(escrito) == Decimal(lido)


@pytest.mark.parametrize("escrito, lido", [("01/10/2026", "10/2026"), ("10-2026", "10/2026"), ("março/2026", "03/2026"), ("1/2027", "01/2027"), ("0/2026", None), ("ontem", None)])
def test_a_data_base_e_um_mes(escrito, lido):
    assert obra._mes(escrito) == lido


@pytest.mark.parametrize("escrito, lido", [("180 dias", "180 dias"), ("1 mes", "1 mês"), ("12 MESES", "12 meses"), ("90 dias uteis", "90 dias úteis"), ("0 dias", None), ("logo", None)])
def test_o_prazo_tem_dias_ou_meses(escrito, lido):
    assert obra._tempo(escrito) == lido


# ---------- a pessoa muda o tipo ----------

def test_trocar_o_tipo_nos_dois_sentidos_e_um_clique(catalogo, quem, site):  # noqa: F811
    compra = pedir(quem["saude"], "reforma do telhado da escola")
    responde(catalogo, quem["saude"], compra)
    muda = lambda tipo: site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "mudar_o_tipo", "tipo_da_compra": tipo})["statusCode"]  # noqa: E731
    assert muda(obra.COMUM) == 303 and momento(quem["saude"], compra) == "escolher" and ler(quem["saude"], compra)["de_obra"] is False
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "Tipo da compra: compra comum" in pagina and "Os papéis chegaram?" not in pagina
    assert muda(obra.ENGENHARIA) == 303 and momento(quem["saude"], compra) == "engenharia"
    assert muda(obra.OBRA) == 303 and obra.tipo(ler(quem["saude"], compra)) == obra.OBRA
    assert mudar(quem["saude"], compra, obra.OBRA)["mudou"] is False and "recusado" in certo("compra.mudar_o_tipo", usuario_id=quem["saude"], processo_id=compra, tipo="ponte")


def test_a_obra_de_emergencia_espera_a_engenharia_e_so_a_compra_comum_vai_direto_aos_precos(catalogo, quem):  # noqa: F811
    """A emergência passa por cima do estudo (tests/test_forma_da_compra.py), e não por cima do projeto e da planilha."""
    compra = pedir(quem["saude"], "reforma do telhado da escola")
    responde(catalogo, quem["saude"], compra, motivo={"motivo": "O telhado caiu.", "data": "2099-12-31", "prioridade": "alta", "vinculo": ""})
    certo("compra.mudar_a_forma", usuario_id=quem["saude"], processo_id=compra, forma=formas.EMERGENCIA, motivo="A chuva derrubou o telhado.")
    assert momento(quem["saude"], compra) == "engenharia"
    mudar(quem["saude"], compra, obra.COMUM)
    escolher(quem["saude"], compra)
    assert etapas_da_compra.situar(ler(quem["saude"], compra))["etapa"] == "pesquisa-de-precos"
    mudar(quem["saude"], compra, obra.OBRA, ciente=True)
    assert momento(quem["saude"], compra) == "engenharia"


def test_a_compra_comum_que_passou_do_estudo_sem_ter_um_volta_quando_vira_obra(catalogo, quem):  # noqa: F811
    compra = pedir(quem["saude"], "papel sulfite", None)
    escolher(quem["saude"], compra)
    catalogo.execute("INSERT INTO movimento_do_processo (processo_id, tipo, de_etapa, para_etapa, usuario_id, feito_em) VALUES (%s, 'avanco', 'pedido', 'estudo-tecnico', %s, '2026-12-31T08:00:00-03:00'), "
                     "(%s, 'avanco', 'estudo-tecnico', 'pesquisa-de-precos', %s, '2026-12-31T08:00:01-03:00')", (compra, quem["saude"], compra, quem["saude"]))
    assert momento(quem["saude"], compra) == "conferir"
    mudar(quem["saude"], compra, obra.OBRA, ciente=True)
    lida = ler(quem["saude"], compra)
    assert lida["processo"]["etapa"] == "estudo-tecnico" and etapas_da_compra.situar(lida)["momento"] == "engenharia" and "mudou para obra" in lida["movimentos"][-1]["motivo"]


def test_a_obra_que_comecou_antes_com_o_estudo_enviado_segue_de_onde_estava(com_precos, catalogo, quem, site):  # noqa: F811
    compra = pedir(quem["saude"], "papel sulfite", None)
    confirma_o_motivo(quem["saude"], compra)
    ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    catalogo.execute("UPDATE item_do_pedido SET tipo = 'servico', codigo = %s, texto = 'reforma do telhado', descricao = 'TELHADO' WHERE processo_id = %s", (TELHADO, compra))
    s = etapas_da_compra.situar(ler(quem["saude"], compra))
    assert (s["etapa"], s["momento"]) == ("pesquisa-de-precos", "conferir")
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "O próximo passo é a pesquisa de preços." in pagina and f"/precos?processo={compra}" in pagina and "Os papéis chegaram?" in pagina          # segue o caminho dela, e já pode guardar os papéis
    mudar(quem["saude"], compra, obra.ENGENHARIA)
    assert etapas_da_compra.situar(ler(quem["saude"], compra))["etapa"] == "pesquisa-de-precos"
    mudar(quem["saude"], compra, obra.COMUM)
    mudar(quem["saude"], compra, obra.OBRA)
    assert etapas_da_compra.situar(ler(quem["saude"], compra))["etapa"] == "pesquisa-de-precos"


# ---------- duas pessoas na mesma obra ----------

ESCRITO = {"sei_da_obra": "2026.01.123", "valor_da_planilha": "195.500,00", "data_base": "10/2026", "prazo_da_obra": "180 dias"}


def formulario(pagina):
    """O que o navegador manda se a pessoa salvar a página como ela veio: os campos escritos, os escondidos e as caixas ligadas."""
    dentro = re.search(r'<section class="bloco papeis-da-obra".*?</section>', pagina, re.DOTALL)[0]
    campos = {}
    for caixa in re.findall(r"<input [^>]*>", dentro):
        nome, valor = re.search(r' name="([^"]*)"', caixa)[1], re.search(r' value="([^"]*)"', caixa)
        if 'type="checkbox"' not in caixa or " checked" in caixa:
            campos[nome] = html.unescape(valor[1] if valor else "")
    del campos["token"]          # é de cada sessão, e o site de teste põe o de quem envia
    return campos


def na_caixa(site, pessoa, compra):  # noqa: F811
    campos = formulario(site.pagina(pessoa, "/compra", f"processo={compra}"))
    return {c: campos[c] for c in ESCRITO}, {p for p in obra.PAPEIS if f"chegou_{p}" in campos}


def test_a_pagina_aberta_antes_nao_apaga_o_que_outra_pessoa_gravou(catalogo, quem, site):  # noqa: F811
    compra = pedir(quem["saude"], "reforma do telhado da escola")
    velha = formulario(site.pagina("central", "/compra", f"processo={compra}"))          # o setor de compras deixa a página aberta
    dela = formulario(site.pagina("saude", "/compra", f"processo={compra}"))
    assert site.abre("saude", "/compra", campos={**dela, **ESCRITO, "chegou_projeto": "1", "chegou_planilha": "1"})["statusCode"] == 303
    volta = site.abre("central", "/compra", campos={**velha, "chegou_licenca": "1"})
    assert volta["statusCode"] == 303 and "feito=obra_de_duas" in volta["headers"]["location"]
    assert na_caixa(site, "saude", compra) == (ESCRITO, {"projeto", "planilha", "licenca"})
    assert "O que mudou nesta compra enquanto você escrevia também está aqui." in site.pagina("central", "/compra", f"processo={compra}&feito=obra_de_duas")
    assert "apagado" not in site.pagina("saude", "/compra", f"processo={compra}")
    # quem está com a página em dia tira um papel e apaga um campo, e isso vale. O segundo clique igual não muda nada nem diz que outra pessoa mexeu
    em_dia = formulario(site.pagina("saude", "/compra", f"processo={compra}"))
    em_dia.pop("chegou_licenca")
    for _ in range(2):
        assert "feito=obra&" in site.abre("saude", "/compra", campos={**em_dia, "prazo_da_obra": ""})["headers"]["location"]
    assert na_caixa(site, "central", compra) == ({**ESCRITO, "prazo_da_obra": ""}, {"projeto", "planilha"})


def test_as_duas_mudaram_o_mesmo_campo_e_quem_salva_por_ultimo_ve_os_dois(catalogo, quem, site):  # noqa: F811
    compra = pedir(quem["saude"], "reforma do telhado da escola")
    velha = formulario(site.pagina("central", "/compra", f"processo={compra}"))
    assert site.abre("saude", "/compra", campos={**velha, **ESCRITO, "chegou_projeto": "1"})["statusCode"] == 303
    volta = site.abre("central", "/compra", campos={**velha, "valor_da_planilha": "200.000,00", "chegou_art": "1"})
    pagina = html.unescape(volta["body"])
    assert volta["statusCode"] == 400 and "Outra pessoa mudou o mesmo campo enquanto você escrevia." in pagina
    assert 'data-ui-erro="Enquanto você escrevia, outra pessoa gravou 195.500,00. Confira qual vale e salve."' in pagina and pagina.count(' data-ui-erro="') == 1
    assert na_caixa(site, "saude", compra) == (ESCRITO, {"projeto"})          # nada foi trocado ainda
    # a página que volta tem o que ela escreveu, e os campos em que ela não mexeu já estão com o que a outra gravou
    agora = formulario(volta["body"])
    assert {c: agora[c] for c in ESCRITO} == {**ESCRITO, "valor_da_planilha": "200.000,00"} and "chegou_projeto" in agora and "chegou_art" in agora
    assert site.abre("central", "/compra", campos=agora)["statusCode"] == 303
    assert na_caixa(site, "saude", compra) == ({**ESCRITO, "valor_da_planilha": "200.000,00"}, {"projeto", "art"})


def test_a_pagina_recusada_continua_com_a_linha_de_antes(catalogo, quem, site):  # noqa: F811
    """Ela escreveu um prazo que o sistema não lê, e outra pessoa gravou antes de ela corrigir."""
    compra = pedir(quem["saude"], "reforma do telhado da escola")
    velha = formulario(site.pagina("central", "/compra", f"processo={compra}"))
    assert site.abre("saude", "/compra", campos={**velha, **ESCRITO, "prazo_da_obra": "", "chegou_projeto": "1"})["statusCode"] == 303
    volta = site.abre("central", "/compra", campos={**velha, "prazo_da_obra": "logo"})
    assert volta["statusCode"] == 400 and re.search(r'name="prazo_da_obra"[^>]* data-ui-erro="Escreva o prazo', volta["body"])
    assert site.abre("central", "/compra", campos={**formulario(volta["body"]), "prazo_da_obra": "180 dias"})["statusCode"] == 303
    assert na_caixa(site, "saude", compra) == (ESCRITO, {"projeto"})


def test_a_pagina_que_nao_diz_a_linha_nao_apaga_nada(catalogo, quem, site):  # noqa: F811
    compra = pedir(quem["saude"], "reforma do telhado da escola")
    assert site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "obra", "chegou_tudo": "1", **ESCRITO})["statusCode"] == 303
    assert site.abre("central", "/compra", campos={"processo": str(compra), "acao": "obra", **dict.fromkeys(ESCRITO, "")})["statusCode"] == 303
    assert na_caixa(site, "saude", compra) == (ESCRITO, set(obra.PAPEIS))


def test_o_numero_do_sei_gravado_pela_pagina_da_compra_comum_tambem_conta(catalogo, quem, site):  # noqa: F811
    compra = pedir(quem["saude"], "reforma do telhado da escola")
    velha = formulario(site.pagina("central", "/compra", f"processo={compra}"))
    assert certo("compra.anotar", usuario_id=quem["saude"], processo_id=compra, etapa="pedido", campos={"processo_no_sei": "2026.09.999"})["mudaram"]
    assert site.abre("central", "/compra", campos={**velha, "chegou_art": "1"})["statusCode"] == 303
    assert na_caixa(site, "saude", compra)[0]["sei_da_obra"] == "2026.09.999"


def test_o_formulario_dos_papeis_pergunta_antes_de_perder_o_que_foi_escrito(catalogo, quem, site):  # noqa: F811
    compra = pedir(quem["saude"], "reforma do telhado da escola")
    assert re.search(r'<section class="bloco papeis-da-obra".*?<form [^>]*data-guarda="papeis-da-obra', site.pagina("saude", "/compra", f"processo={compra}"), re.DOTALL)


# ---------- quem pode ----------

def test_quem_nao_e_da_secretaria_dona_nao_ve_nem_grava(catalogo, quem, site):  # noqa: F811
    compra = pedir(quem["saude"], "reforma do telhado da escola")
    assert site.abre("obras", "/compra", f"processo={compra}")["statusCode"] == 404
    assert site.abre("obras", "/documento/baixar", f"processo={compra}&tipo=folha_da_obra")["statusCode"] == 404
    for acao in ({"acao": "mudar_o_tipo", "tipo_da_compra": obra.COMUM}, {"acao": "obra", "chegou_tudo": "1"}):
        assert site.abre("obras", "/compra", campos={"processo": str(compra), **acao})["statusCode"] == 404
    assert not catalogo.execute("SELECT 1 FROM campo_da_compra WHERE processo_id = %s", (compra,)).fetchone()
    assert certo("compra.anotar_a_obra", usuario_id=quem["central"], processo_id=compra, campos={obra.VALOR: "100000"})["mudou"]          # o setor de compras também anota
    assert obra.valor(ler(quem["saude"], compra)) == Decimal("100000.00")


def test_a_compra_comum_recusa_os_papeis_e_o_campo_que_nao_existe(catalogo, quem):  # noqa: F811
    comum = pedir(quem["saude"], "papel sulfite", None)
    assert "compra comum" in certo("compra.anotar_a_obra", usuario_id=quem["saude"], processo_id=comum, campos={obra.VALOR: "10"})["recusado"]
    assert "recusado" in certo("compra.anotar_a_obra", usuario_id=quem["saude"], processo_id=comum, campos={obra.TIPO: obra.OBRA})


# ---------- a forma da compra, com o valor da planilha e o limite da engenharia ----------

@pytest.mark.parametrize("tipo, valor, forma, artigo", [
    (obra.OBRA, "100000", formas.DISPENSA, "artigo 75, I)"), (obra.ENGENHARIA, "137634.35", formas.DISPENSA, "artigo 75, I)"), (obra.OBRA, "137634.36", formas.LICITACAO, ""), (obra.OBRA, None, formas.LICITACAO, "")])
def test_a_obra_usa_o_limite_do_inciso_i_e_o_valor_da_planilha(tipo, valor, forma, artigo):
    compra = {"processo": {"etapa": "pedido"}, "obra": {"escolha": {"valor": tipo}, "valor": valor}, "andamentos": [], "itens": [], "campos": {},
              # a pesquisa de preços que alguém fez antes não vale para a obra que espera a planilha
              "precos": {"total": "50000", "itens": [{"total": "50000", "precos": 3}]}}
    vale = formas.da_compra(compra, 2027)
    assert vale["forma"] == forma and "137.634,36" in vale["porque"] and artigo in formas.razao(compra, 2027)
    assert "concorrência" in formas.formas_de(compra)[formas.LICITACAO][1]
    comum = {**compra, "obra": {"escolha": {"valor": obra.COMUM}, "valor": valor}, "precos": {"total": "100000", "itens": [{"total": "100000", "precos": 3}]}}
    assert formas.da_compra(comum, 2027)["forma"] == formas.LICITACAO and "68.817,19" in formas.da_compra(comum, 2027)["porque"] and formas.formas_de(comum) == formas.FORMAS


def test_mudar_a_forma_da_obra_nao_tira_ela_da_espera_da_engenharia(catalogo, quem, site):  # noqa: F811
    compra = pedir(quem["saude"], "papel sulfite", None)
    escolher(quem["saude"], compra)
    mudar(quem["saude"], compra, obra.OBRA)
    assert site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "mudar_a_forma", "forma": formas.DISPENSA})["statusCode"] == 303
    lida = ler(quem["saude"], compra)
    assert formas.da_compra(lida)["forma"] == formas.DISPENSA and etapas_da_compra.situar(lida)["momento"] == "engenharia"
    assert certo("compra.seguir_a_sugestao", usuario_id=quem["saude"], processo_id=compra) == {"andou": False}
    # quando ela volta a ser compra comum, a forma que a pessoa escolheu vale, e a dispensa espera a justificativa de seguir sem estudo
    mudar(quem["saude"], compra, obra.COMUM)
    assert momento(quem["saude"], compra) in ("justificar", "justificativa")
    # e volta a esperar a engenharia quando vira obra outra vez
    mudar(quem["saude"], compra, obra.ENGENHARIA)
    assert momento(quem["saude"], compra) == "engenharia"


def test_a_pessoa_decide_o_limite_e_a_compra_misturada_fica_com_o_menor():
    escolhe = lambda tipo: {"escolha": {"valor": tipo}} if tipo else {}  # noqa: E731
    base = {"processo": {}, "andamentos": [], "itens": [{"tipo": "servico"}], "de_servico": [{"texto": "reforma do telhado"}], "obra_no_catalogo": True, "so_obra": True, "inciso_i": True}
    inciso = lambda tipo=None, **muda: formas.limite({**base, "obra": escolhe(tipo), **muda}, 2027)[2]  # noqa: E731
    assert (inciso(), inciso(obra.ENGENHARIA), inciso(obra.COMUM)) == ("I", "I", "II")
    # obra junto com cadeira: vale o menor, até alguém dizer que a compra é de obra
    com_cadeira = {"itens": [{"tipo": "servico"}, {"tipo": "material"}], "inciso_i": False}
    assert (inciso(**com_cadeira), inciso(obra.OBRA, **com_cadeira)) == ("II", "I")
    # o conserto de veículo é compra comum e tem o limite maior, com a escolha da pessoa ou sem ela
    veiculo = {"obra_no_catalogo": False, "so_obra": False}
    assert (inciso(**veiculo), inciso(obra.COMUM, **veiculo)) == ("I", "I")


def test_a_coleta_de_lixo_nao_e_obra_mesmo_no_grupo_da_construcao(catalogo, quem):  # noqa: F811
    catalogo.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) VALUES ('servico', 14265, 'COLETA DE LIXO', 54, "
                     "'SERVIÇOS GERAIS DE CONSTRUÇÃO DOS EDIFÍCIOS', 'ativo', '2026-12-20') ON CONFLICT DO NOTHING")
    assert obra.tipo(ler(quem["saude"], pedir(quem["saude"], "coleta de lixo", 14265))) == obra.COMUM


# ---------- o que a conferência de 31/12/2026 achou ----------

def confirmar(usuario, compra):
    """A pessoa confirma o que o sistema sugeriu no Complete o pedido, com o prazo de 15 dias úteis que ele já traz."""
    certo("complemento.ler", usuario_id=usuario, processo_id=compra)
    certo("complemento.confirmar", usuario_id=usuario, processo_id=compra, **{**CONFIRMA, "entrega": {**CONFIRMA["entrega"], "prazo_dias": "15", "prazo_uteis": True}})


def test_o_papel_da_obra_diz_o_lugar_e_o_prazo_e_so_o_da_planilha(catalogo, quem, site, cadastro):  # noqa: F811
    """O documento do pedido dizia 15 dias úteis, e a folha que ia no mesmo arquivo dizia 180 dias."""
    compra = pedir(quem["saude"], "reforma do telhado da escola")
    confirmar(quem["saude"], compra)
    do_pedido = lambda: texto_do_pdf(site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=pedido"))  # noqa: E731
    papel, pagina = do_pedido(), site.pagina("saude", "/compra", f"processo={compra}")
    assert "O serviço será feito neste endereço: Rua Dois, 225, Centro. O prazo vem da planilha da engenharia." in papel
    for dito in ("15 dias", "ordem de fornecimento", "A entrega será"):
        assert dito not in papel and dito not in pagina, dito
    assert certo("compra.anotar_a_obra", usuario_id=quem["saude"], processo_id=compra, campos={obra.PRAZO: "180 dias"})["mudou"]
    assert "Rua Dois, 225, Centro. O prazo é de 180 dias, pela planilha da engenharia." in do_pedido() and "15 dias" not in do_pedido()
    # a compra comum continua com o prazo que a pessoa confirmou
    mudar(quem["saude"], compra, obra.COMUM)
    assert "em até 15 dias úteis" in do_pedido() and "180 dias" not in do_pedido()


def test_a_requisicao_da_obra_tambem_nao_traz_o_prazo_da_entrega(com_precos, catalogo, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    confirmar(quem["saude"], compra)
    ate(quem["saude"], quem["central"], compra, "requisicao")
    diz = lambda: " ".join(p["texto"] for p in certo("documento.ler", usuario_id=quem["saude"], processo_id=compra, tipo="requisicao")["partes"])  # noqa: E731
    assert "em até 15 dias úteis" in diz()
    mudar(quem["saude"], compra, obra.OBRA)          # a requisição que ninguém enviou é montada de novo
    assert "15 dias" not in diz() and "O prazo vem da planilha da engenharia." in diz()


def test_a_requisicao_da_obra_diz_o_valor_da_planilha(com_precos, catalogo, quem, site):  # noqa: F811
    """A requisição dizia o valor da pesquisa de preços, e o documento do pedido da mesma compra dizia o da planilha."""
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "requisicao")
    diz = lambda: {p["chave"]: p for p in certo("documento.ler", usuario_id=quem["saude"], processo_id=compra, tipo="requisicao")["partes"]}  # noqa: E731
    antes = diz()
    da_pesquisa = re.search(r"R\$ [\d.,]+\d", antes["itens"]["texto"])[0]
    assert "pesquisa de preços" in antes["itens"]["texto"] and da_pesquisa in antes["previsao"]["texto"] and len(antes["itens"]["quadros"][0]["cabeca"]) == 7
    mudar(quem["saude"], compra, obra.OBRA)
    assert certo("compra.anotar_a_obra", usuario_id=quem["saude"], processo_id=compra, campos={obra.VALOR: "195500"})["mudou"]
    agora = diz()
    assert "R$ 195.500,00" in agora["itens"]["texto"] and "Ele vem da planilha da engenharia." in agora["itens"]["texto"] and "R$ 195.500,00" in agora["previsao"]["texto"]
    assert "a planilha orçamentária da engenharia" in agora["junto"]["texto"] and da_pesquisa not in str(agora)
    assert all(len(l) == 5 for l in (agora["itens"]["quadros"][0]["cabeca"], *agora["itens"]["quadros"][0]["linhas"]))
    pagina = site.pagina("saude", "/compra", f"processo={compra}")
    assert "Valor da compra: <strong>R$ 195.500,00</strong>" in pagina and f"Valor da compra: <strong>{da_pesquisa}" not in pagina
    documentos = site.pagina("saude", "/compras", f"processo={compra}&painel=documentos")
    assert "O valor vem da planilha da engenharia." in documentos and f"Valor da compra: {da_pesquisa}" not in documentos
    assert "R$ 195.500,00" in site.pagina("central", "/liberacoes", f"processo={compra}")
    mudar(quem["saude"], compra, obra.COMUM)          # a compra que volta a ser comum volta ao valor da pesquisa
    assert da_pesquisa in diz()["itens"]["texto"] and "195.500,00" not in str(diz())


def sem_estudo_ate(quem, banco, etapa):  # noqa: F811
    """Uma compra sem estudo enviado, que já está na etapa. O caminho inteiro da dispensa está em tests/test_forma_da_compra.py."""
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    anterior = "pedido"
    for n, para in enumerate(("estudo-tecnico", "pesquisa-de-precos", "termo-de-referencia", "requisicao", "edital")):
        banco.execute("INSERT INTO movimento_do_processo (processo_id, tipo, de_etapa, para_etapa, usuario_id, feito_em) VALUES (%s, 'avanco', %s, %s, %s, %s)", (compra, anterior, para, quem["saude"], f"2026-12-31T08:00:0{n}-03:00"))
        anterior = para
        if para == etapa:
            return compra


@pytest.mark.parametrize("etapa", ["pesquisa-de-precos", "termo-de-referencia", "requisicao", "edital"])
@pytest.mark.parametrize("pessoa", ["saude", "central"])
def test_a_troca_que_faz_a_compra_voltar_pergunta_antes(catalogo, quem, site, etapa, pessoa):  # noqa: F811
    compra = sem_estudo_ate(quem, catalogo, etapa)
    pagina = site.pagina(pessoa, "/compra", f"processo={compra}")
    assert pagina.count('data-ui-pergunta="A compra volta para o estudo técnico. Mudar mesmo assim?"') == 2 and f"Ela está em {etapas_da_compra.NOMES[etapa]}" in pagina
    # a página que estava aberta desde antes não tem a pergunta, e o servidor não deixa passar
    campos = {"processo": str(compra), "acao": "mudar_o_tipo", "tipo_da_compra": obra.OBRA}
    volta = site.abre(pessoa, "/compra", campos=campos)
    assert volta["statusCode"] == 400 and "volta para o estudo técnico" in html.unescape(volta["body"]) and ler(quem["saude"], compra)["processo"]["etapa"] == etapa
    assert not catalogo.execute("SELECT 1 FROM campo_da_compra WHERE processo_id = %s AND campo = %s", (compra, obra.TIPO)).fetchone()
    assert site.abre(pessoa, "/compra", campos={**campos, "ciente": "1"})["statusCode"] == 303 and momento(quem["saude"], compra) == "engenharia"
    # daqui a troca não tira a compra do lugar, e não há o que perguntar
    assert "data-ui-pergunta=\"A compra volta" not in site.pagina(pessoa, "/compra", f"processo={compra}")


@pytest.mark.parametrize("etapa, pessoa, frase", [("termo-de-referencia", "saude", "O termo de referência desta obra é feito fora do sistema."), ("edital", "central", "O edital e a minuta desta obra são feitos fora do sistema.")])
def test_a_obra_com_o_estudo_aprovado_nao_tem_botao_de_escrever(com_precos, catalogo, quem, site, monkeypatch, etapa, pessoa, frase):  # noqa: F811
    """A caixa mandava escrever o termo, a página do termo mandava ver o que falta, e a pessoa voltava à mesma caixa."""
    monkeypatch.setenv(tela_do_documento.VARIAVEL_DO_EXEMPLO, "1")
    monkeypatch.delenv("AWS_LAMBDA_FUNCTION_NAME", raising=False)
    compra = abrir(quem["saude"])
    confirma_o_motivo(quem["saude"], compra)
    ate(quem["saude"], quem["central"], compra, etapa)
    assert f"O próximo passo é {etapas_da_compra.O_QUE_SE_ESCREVE[etapa]}." in site.pagina(pessoa, "/compra", f"processo={compra}")
    assert "data-ui-pergunta=\"A compra volta" not in site.pagina(pessoa, "/compra", f"processo={compra}")          # ela tem estudo, e não sai do lugar
    mudar(quem["saude"], compra, obra.OBRA)
    s = etapas_da_compra.situar(ler(quem["saude"], compra))
    assert (s["etapa"], s["falta"]) == (etapa, frase)
    tipo = etapas_da_compra.DOCUMENTOS[etapa][0]
    for quem_ve in ("saude", "central"):
        pagina, do_documento = site.pagina(quem_ve, "/compra", f"processo={compra}"), site.pagina(quem_ve, "/documento", f"processo={compra}&tipo={tipo}")
        assert frase in pagina and frase in do_documento and frase in site.pagina(quem_ve, "/compras")
        for errado in ("Escrever o termo", "Escrever o edital", "mandar escrever", "O sistema escreve", "Falta escrever"):
            assert errado not in pagina and errado not in do_documento, errado
    dela = site.pagina(pessoa, "/compra", f"processo={compra}")
    assert "Copiar o recado e baixar os PDFs" in dela
    certo("compra.anotar_a_obra", usuario_id=quem["saude"], processo_id=compra, campos={obra.CHEGARAM: list(obra.PAPEIS)})
    dela = site.pagina(pessoa, "/compra", f"processo={compra}")
    assert "Baixar a folha" in dela and "Copiar o recado" not in dela and frase in dela
    # o servidor que errou desfaz com um clique, e a compra está no mesmo ponto
    mudar(quem["saude"], compra, obra.COMUM)
    assert (etapas_da_compra.situar(ler(quem["saude"], compra))["etapa"], momento(quem["saude"], compra)) == (etapa, "escrever")


def test_a_compra_que_vira_obra_no_meio_da_escrita_do_termo_nao_fica_esperando(com_precos, catalogo, quem, site):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "termo-de-referencia")
    assert certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo="termo_de_referencia")["chamar"]
    mudar(quem["saude"], compra, obra.OBRA)
    pagina, do_termo = site.pagina("saude", "/compra", f"processo={compra}"), site.pagina("saude", "/documento", f"processo={compra}&tipo=termo_de_referencia")
    for lugar in (pagina, do_termo):
        assert "feito fora do sistema" in lugar and "está escrevendo" not in lugar and "separando as partes" not in lugar
    mudar(quem["saude"], compra, obra.COMUM)
    assert momento(quem["saude"], compra) == "escrevendo"
