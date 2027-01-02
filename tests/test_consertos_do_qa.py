"""Os defeitos que o teste de ponta a ponta de 31/12/2026 achou no ar e que nenhum outro pacote consertava. Cada teste repete o que a pessoa fez quando o defeito apareceu."""
from __future__ import annotations

import html
import importlib.util
import io
import json
import re
import urllib.error
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest

from contato import complemento_do_pedido, compras_por_item, falta_no_pedido, orcamento_da_prefeitura, preparo_dos_precos, publicacao_da_compra, regras_da_publicacao, tela_da_compra, tela_dos_precos
from contato import tela_visual as visual
from contato.compra_em_andamento import CAMPOS_DO_FIM, TAMANHO_DOS_CAMPOS
from contato.jobs import chegada_das_compras_por_item, chegada_dos_precos
from tests.test_compra_em_andamento import abrir, andar, ate, banco, certo, piloto, quem  # noqa: F401
from tests.test_complemento_pela_tela import _campos
from tests.test_compras_para_escolher import _compra
from tests.test_papel_so_sai_completo import baixa, cadastro, no_pdf, responde  # noqa: F401
from tests.test_requisicao_e_liberacoes import NUMEROS, ate_a_requisicao, ate_os_numeros, com_precos  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401
from tests.test_tela_dos_precos import com_servico, dela, item, modelo, texto  # noqa: F401

RAIZ = Path(__file__).resolve().parents[1]
CONFIRMA = {"motivo": {"motivo": "O elevador parou e o paciente não sobe.", "data": (date.today() + timedelta(days=90)).isoformat(), "prioridade": "alta", "vinculo": ""}, "variacoes": [],
            "entrega": {"endereco": "Rua Dois, 225, Centro", "partes": "1", "cada_dias": "30", "prazo_dias": "10", "prazo_uteis": False}, "plano": {"fora_do_plano": True}, "dotacao": {"registro_de_precos": True}}


def test_o_historico_nao_mostra_o_campo_que_e_so_do_sistema(com_precos, site, quem):  # noqa: F811
    """A compra pronta para publicar mostrava a linha "ultima_parte_aprovada: 448"."""
    compra = ate_os_numeros(quem)
    certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos=NUMEROS)
    pagina = site.pagina("central", "/compra", f"processo={compra}")
    assert publicacao_da_compra.APROVADA not in pagina and f'Número do edital: {NUMEROS["numero_do_edital"]}' in pagina
    # e o campo que a pessoa preenche nunca some por falta de nome
    gravados = [{"etapa": "pronto", "campo": c, "valor": "2027-02-01", "usuario_id": quem["central"], "gravado_em": "2027-01-04T10:00:00-03:00"} for c in (*CAMPOS_DO_FIM, *TAMANHO_DOS_CAMPOS)]
    lida = certo("compra.ler", usuario_id=quem["central"], processo_id=compra)
    ditos = [a["oque"] for a in tela_da_compra.acontecimentos({**lida, "campos_gravados": gravados})]
    assert len([d for d in ditos if d.endswith(": 01/02/2027") or d.endswith(": 2027-02-01")]) == len(gravados) and not [d for d in ditos if re.match(r"[a-z]+(_[a-z]+)+:", d)]


def _da_dotacao(site, compra):  # noqa: F811
    pagina = site.pagina("saude", "/completar", f"processo={compra}")
    return re.search(r'<fieldset data-assunto="dotacao" data-da-verba>.*?</fieldset>', pagina, re.DOTALL)[0]


def test_a_dotacao_vazia_nao_diz_que_foi_sugerida(site, quem, banco):  # noqa: F811
    """Sem a lei do orçamento no banco, a página dizia que a verba foi sugerida ao lado do campo vazio. Com ela, a mesma secretaria recebe a sugestão, com a etiqueta e com o código."""
    vazia = _da_dotacao(site, abrir(quem["saude"]))
    assert "Procure a verba." in vazia and re.search(r'value="outra" checked', vazia) and "Sugestão" not in vazia
    orcamento_da_prefeitura.carregar(banco)
    com_a_lei = _da_dotacao(site, abrir(quem["saude"]))
    assert "Sugestão" in com_a_lei and re.search(r'name="dotacao" type="radio" value="113\d\.[\d.]+" checked', com_a_lei)


def test_o_documento_do_pedido_diz_o_valor_depois_que_a_pesquisa_fecha(com_precos, site, quem, banco, cadastro):  # noqa: F811
    """Com o valor fechado em R$ 248.898,50, o papel continuava dizendo que ele sairia da pesquisa de preços."""
    def quanto(compra):
        return re.search(r"Quanto deve custar.*?Até quando", " ".join(no_pdf(baixa(site, "saude", compra, "pedido")).split()))[0]
    aberta, passou = abrir(quem["saude"]), ate_a_requisicao(quem)
    for compra in (aberta, passou):
        responde(banco, quem["saude"], compra)          # o papel só sai com o pedido completo
    total = visual.reais(Decimal(str(certo("compra.ler", usuario_id=quem["saude"], processo_id=passou)["precos"]["total"])))
    assert "O valor da compra sai da pesquisa de preços." in quanto(aberta)
    assert f"O valor estimado da compra é {total}, pela pesquisa de preços" in quanto(passou) and "sai da pesquisa" not in quanto(passou)


def test_quem_volta_ao_pedido_depois_do_estudo_aprovado_le_na_hora_o_que_ainda_muda(com_precos, site, quem, banco):  # noqa: F811
    """A página abria o formulário inteiro e só recusava no fim, depois de a pessoa preencher tudo. Desde 01/01/2027 o endereço e o motivo ainda mudam, e desde 02/01/2027
    o que ninguém preencheu continua aberto. O que já fechou aparece só para ler."""
    avancar, campos = "Avançar para a próxima etapa", ("motivo", "endereco", "data", "partes", "prazo_dias", "plano")
    compra, completa = abrir(quem["saude"]), abrir(quem["saude"])
    responde(banco, quem["saude"], completa)
    for qual, botao in ((compra, avancar), (completa, "Continuar a compra")):          # com o pedido completo, a compra já passou da etapa 1
        pagina = site.pagina("saude", "/completar", f"processo={qual}")
        assert f'name="acao" value="confirmar">{botao}</button>' in pagina and [c for c in campos if f'name="{c}"' not in pagina] == []
        assert not re.search(r'class="so-para-ler" data-assunto="(motivo|entrega|plano|dotacao)"', pagina)
        ate_a_requisicao(quem, compra=qual)
    fechada = site.pagina("saude", "/completar", f"processo={completa}")
    assert avancar not in fechada and [c for c in campos if f'name="{c}"' in fechada] == ["motivo", "endereco"]
    assert [a for a in ("plano", "dotacao") if f'<fieldset class="so-para-ler" data-assunto="{a}">' in fechada] == ["plano", "dotacao"]
    pagina = site.pagina("saude", "/completar", f"processo={compra}")
    assert avancar not in pagina and [c for c in campos if f'name="{c}"' not in pagina] == []          # ninguém tinha respondido nada nesta
    da_compra = site.pagina("saude", "/compra", f"processo={compra}")
    faltam = falta_no_pedido.falta(certo("compra.ler", usuario_id=quem["saude"], processo_id=compra))
    dita = re.search(r"O pedido seguiu sem estes dados: ([^<]*)\.</p>", da_compra)
    assert "dados fecharam" not in da_compra and (dita[1].lower().split(", ") if dita else []) == [falta_no_pedido.NOMES[c].lower() for c in faltam]
    assert "O sistema sugere" not in da_compra
    assert site.abre("obras", "/completar", f"processo={compra}")["statusCode"] == 404


def _pedido_de(pagina, nome):
    return html.unescape(re.search(r'<textarea id="pedido-[^>]*>([^<]+)</textarea>', item(pagina, nome))[1])


def test_o_pedido_de_preco_diz_a_empresa_onde_e_e_o_que_muda_o_preco(com_servico, modelo, dela, quem):  # noqa: F811
    """No telhado a tela dizia que o preço depende da área, e o texto para a empresa trazia só "1 unidade", "Local de entrega: Contagem" e "com o frete"."""
    dela.pede("GET", f"/precos?processo={com_servico}&prepara=1")
    ate(quem["saude"], quem["central"], com_servico, "pesquisa-de-precos")
    antes = _pedido_de(dela.abre(com_servico), "manutenção dos elevadores")
    assert "Local do serviço: Contagem, Minas Gerais" in antes and "frete" not in antes and "entrega" not in antes
    assert "O preço depende do tamanho do trabalho: o número de elevadores. Escreva na proposta a medida que você considerou em cada um." in antes
    assert "escreva no texto antes de copiar, porque o preço depende dela: o número de elevadores." in texto(item(dela.abre(com_servico), "manutenção dos elevadores"))
    muleta = _pedido_de(dela.abre(com_servico, item=re.search(r'id="item-(\d+)"', item(dela.abre(com_servico), "muleta de aluminio"))[1]), "muleta de aluminio")
    assert "Local de entrega: Contagem, Minas Gerais" in muleta and "com o frete e os impostos" in muleta and "O preço depende" not in muleta


def test_o_pedido_de_preco_leva_o_endereco_que_a_pessoa_confirmou(com_servico, modelo, dela, quem):  # noqa: F811
    certo("complemento.ler", usuario_id=quem["saude"], processo_id=com_servico)
    certo("complemento.confirmar", usuario_id=quem["saude"], processo_id=com_servico, **CONFIRMA)
    ate(quem["saude"], quem["central"], com_servico, "pesquisa-de-precos")
    pedido = _pedido_de(dela.abre(com_servico), "muleta de aluminio")
    assert "Rua Dois, 225, Centro" in pedido and "em até 10 dias corridos" in pedido and pedido.count("A cidade é Contagem, Minas Gerais.") == 1 and "Local de entrega" not in pedido


def test_a_frase_do_servico_vai_e_volta():
    for dita in ("Área do telhado, tipo de cobertura (telha ou laje) e estado do prédio.", "número de candidatos", ""):
        frase = preparo_dos_precos.frase_sem_comparacao(dita)
        assert preparo_dos_precos.do_que_depende(frase).lower() == dita.strip(".").lower() and preparo_dos_precos.do_que_depende(None) == ""


GRUPO_DO_TELHADO, GRUPO_DO_SOFTWARE = "TIPOS ESPECIAIS DE SERVIÇOS DE CONSTRUÇÃO", "SERVIÇOS SE ENGENHARIA DE REQUISITOS DE SOFTWARE"


@pytest.mark.parametrize("codigo, grupo, texto, obra", [
    (19224, GRUPO_DO_TELHADO, "reforma do telhado da escola", True), (22225, "SERVIÇOS DE ENGENHARIA", "laudo de engenharia", True), (13200, GRUPO_DO_TELHADO, "armário de madeira sob medida", False),
    (27100, "SERVIÇOS DE INSTALAÇÃO(À EXCEÇÃO DA CONSTRUÇÃO)", "instalação de bebedouro", False), (27200, GRUPO_DO_SOFTWARE, "requisitos de sistema", False)])
def test_a_obra_le_a_regra_de_preco_dela_e_nao_pede_so_o_pregao(com_precos, site, quem, banco, codigo, grupo, texto, obra):  # noqa: F811
    """A reforma do telhado seguia como compra comum: três empresas no preço, e "Número do pregão eletrônico" e "Nome do pregoeiro" no fim."""
    banco.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) VALUES ('servico', %s, %s, 54, %s, 'ativo', '2026-12-20')", (codigo, texto.upper(), "SERVIÇOS DIVERSOS"))
    compra = abrir(quem["saude"])
    banco.execute("UPDATE item_do_pedido SET tipo = 'servico', codigo = %s, descricao = %s, texto = %s WHERE processo_id = %s", (codigo, texto.upper(), texto, compra))
    ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    banco.execute("UPDATE item_do_catalogo_federal SET grupo_nome = %s WHERE tipo = 'servico' AND codigo = %s", (grupo, codigo))      # a obra nova espera a engenharia (tests/test_obra.py). Esta começou antes
    dos_precos = site.pagina("saude", "/precos", f"processo={compra}")
    assert (tela_dos_precos.DA_OBRA in dos_precos) is obra and "Sinapi" in tela_dos_precos.DA_OBRA
    lida = certo("compra.ler", usuario_id=quem["central"], processo_id=compra)
    nomes = regras_da_publicacao.nomes_dos_campos(lida)
    assert (nomes["numero_do_pregao"][0], nomes["pregoeiro"][0]) == (("Número da concorrência ou do pregão eletrônico", "Nome do agente de contratação ou do pregoeiro") if obra
                                                                      else ("Número do pregão eletrônico", "Nome do pregoeiro"))


def test_o_pronto_para_publicar_da_obra_usa_os_nomes_dela(com_precos, site, quem, banco):  # noqa: F811
    compra = ate_os_numeros(quem)
    assert "Número do pregão eletrônico" in site.pagina("central", "/publicar", f"processo={compra}")
    banco.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) VALUES ('servico', 19224, 'TELHADO', 54, %s, 'ativo', '2026-12-20')", (GRUPO_DO_TELHADO,))
    banco.execute("UPDATE item_do_pedido SET tipo = 'servico', codigo = 19224, descricao = 'TELHADO' WHERE processo_id = %s", (compra,))
    pagina = site.pagina("central", "/publicar", f"processo={compra}")
    assert "Número da concorrência ou do pregão eletrônico" in pagina and "Nome do agente de contratação ou do pregoeiro" in pagina and "Nome do pregoeiro" not in pagina
    certo("compra.deixar_pronta", usuario_id=quem["central"], processo_id=compra, campos=NUMEROS)
    assert "Número da concorrência ou do pregão: " in site.pagina("central", "/compra", f"processo={compra}") and "Agente de contratação ou pregoeiro: " in site.pagina("central", "/compra", f"processo={compra}")


# ---------- a lei do orçamento, que ninguém carregou no ar ----------

_spec = importlib.util.spec_from_file_location("carrega_o_orcamento", RAIZ / "scripts" / "aws" / "carrega_o_orcamento.py")
carga = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(carga)


def test_a_publicacao_carrega_a_lei_do_orcamento_sozinha():
    """O passo roda depois da migração do banco do piloto, com a função que tem a operação, e com um limite que ela aceita."""
    fluxo = (RAIZ / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    passo = 'python3 scripts/aws/carrega_o_orcamento.py --funcao "${PREFIXO}-compras-banco"'
    assert fluxo.count(passo) == 1 and fluxo.index("--function-name \"${PREFIXO}-compras-migracao\"") < fluxo.index(passo) < fluxo.index("\n  busca_dos_termos:\n")
    assert "scripts/aws/carrega_o_orcamento.py" in complemento_do_pedido.preparar.__doc__


def test_a_carga_vai_ate_nao_faltar_compra_antiga_e_a_segunda_vez_nao_repete(banco):  # noqa: F811
    for n in range(5):
        _compra(banco, 900 + n, "aquisição de papel")
    banco.commit()
    ditas, chama = [], lambda: {"ok": True, "resultado": certo("complemento.preparar", limite=2)}
    assert carga.roda(chama, 10, ditas.append) == carga.PRONTO
    assert len(ditas) == 4 and "faltam 3" in ditas[0] and f"pronto: {sum(map(len, orcamento_da_prefeitura._do_arquivo()['anos'].values()))} dotações gravadas e 5 compras" in ditas[-1]
    ditas.clear()
    assert carga.roda(chama, 10, ditas.append) == carga.PRONTO and "pronto: 0 dotações gravadas e 0 compras" in ditas[-1]


def test_a_carga_que_cai_tenta_de_novo_e_so_falha_quando_a_lei_pode_nao_ter_entrado():
    bom, mau = {"ok": True, "resultado": {"gravadas": 0, "lidas": 1, "faltam": 1}}, {"ok": False, "erro": "caiu"}
    fim = {"ok": True, "resultado": {"gravadas": 0, "lidas": 1, "faltam": 0}}
    for respostas, volta in (([mau, mau, bom, mau, fim], carga.PRONTO), ([mau] * 9, carga.FALHOU), ([bom, mau, mau, mau, fim], carga.PRONTO), ([bom] * 9, carga.PRONTO), ([None, "x", {}, fim], carga.FALHOU)):
        fila, ditas = list(respostas), []
        assert carga.roda(lambda fila=fila: fila.pop(0), 5, ditas.append, lambda s: None) == volta
        assert ("::error::" in ditas[-1]) is (volta == carga.FALHOU)


def test_o_pedido_aberto_antes_da_carga_recebe_a_sugestao_que_faltou(site, quem, banco):  # noqa: F811
    """A sugestão era gravada uma vez só, na primeira abertura. O pedido aberto sem a lei no banco ficava sem dotação para sempre, mesmo depois da carga."""
    aberto, confirmado = abrir(quem["saude"]), abrir(quem["saude"])
    assert "Procure a verba." in _da_dotacao(site, aberto) and "Procure a verba." in _da_dotacao(site, confirmado)
    certo("complemento.confirmar", usuario_id=quem["saude"], processo_id=confirmado, **{**CONFIRMA, "dotacao": {"codigo": "1131.10.301.0016.2110.33903000"}})
    orcamento_da_prefeitura.carregar(banco)
    depois = _da_dotacao(site, aberto)
    assert re.search(r'name="dotacao" type="radio" value="113\d\.[\d.]+" checked', depois) and "Procure a verba." not in depois
    dela = _da_dotacao(site, confirmado)          # o que a pessoa confirmou não muda, e a página pede a fonte, porque a lei tem três para este código
    assert 'data-verba="1131.10.301.0016.2110.33903000~"' in dela and "A lei do orçamento tem 3 fontes para este código." in dela and 'value="outra" checked' in dela
    antes = banco.execute("SELECT count(*) AS n FROM complemento_do_pedido").fetchone()["n"]
    _da_dotacao(site, aberto)
    assert banco.execute("SELECT count(*) AS n FROM complemento_do_pedido").fetchone()["n"] == antes      # e abrir de novo não grava outra vez


# ---------- a página que passava de 3 segundos ----------

def test_quem_confirma_o_pedido_nao_espera_as_sugestoes_serem_montadas_de_novo(site, quem, monkeypatch, cadastro):  # noqa: F811
    """O botão do fim da página, que hoje é o "Avançar para a próxima etapa", montava a página inteira que a pessoa já tinha preenchido, para jogar fora em seguida, e foi a espera mais longa do teste (7,3 segundos)."""
    pedido = abrir(quem["saude"])
    r = site.abre("saude", "/completar", f"processo={pedido}")
    montadas, ler = [], complemento_do_pedido.ler
    monkeypatch.setattr(complemento_do_pedido, "ler", lambda *a, **k: montadas.append(1) or ler(*a, **k))
    envia = _campos(r["body"]) | {"processo": pedido, "acao": "confirmar", "endereco": "Rua Dois, 225", "aconteceu": "acabou", "dotacao": "registro"}
    recusado = site.abre("saude", "/completar", campos=envia | {"endereco": ""})
    assert recusado["statusCode"] == 400 and "Campo Endereço da entrega não preenchido, deseja seguir sem preencher?" in recusado["body"] and len(montadas) == 1          # a pergunta do campo vazio precisa da página
    aceito = site.abre("saude", "/completar", campos=envia)
    assert aceito["statusCode"] in (302, 303) and len(montadas) == 1


def test_a_pagina_do_pedido_nao_le_o_catalogo_inteiro(quem, banco, monkeypatch):  # noqa: F811
    """O catálogo tem 350 mil itens e 240 MB em disco, e a página o lia inteiro só para saber o tipo de cada assunto do plano anual."""
    pedido, feitas, executar = abrir(quem["saude"]), [], type(banco).execute
    monkeypatch.setattr(type(banco), "execute", lambda self, sql, *a, **k: feitas.append(" ".join(str(sql).split())) or executar(self, sql, *a, **k))
    certo("complemento.ler", usuario_id=quem["saude"], processo_id=pedido)
    do_catalogo = [s for s in feitas if "FROM item_do_catalogo_federal" in s]
    assert feitas and not [s for s in do_catalogo if "WHERE" not in s]


# ---------- o arroz branco que virava integral: as compras do país nunca tinham chegado ao banco ----------

@pytest.fixture
def governo(monkeypatch):
    """O repositório do governo, com os meses que ele tem hoje, no endereço em que ele os publica (conferido em 31/12/2026)."""
    pedidos, tem = [], {"2026/10", "2026/11", "2026/12"}

    def abre(pedido, timeout):
        achou = re.fullmatch(r"https://repositorio\.dados\.gov\.br/seges/comprasgov/pncp/(\d{4}/\d{2})/compra_item_(\d{4}_\d{2})\.csv\.zip", pedido.full_url)
        pedidos.append((pedido.get_method(), achou and achou[1]))
        if not achou or achou[1] not in tem or achou[1].replace("/", "_") != achou[2]:
            raise urllib.error.HTTPError(pedido.full_url, 404, "nao existe", {}, None)
        resposta = io.BytesIO(b"mes")
        resposta.headers = {"Content-Length": "3"}
        return resposta
    monkeypatch.setattr(chegada_das_compras_por_item.urllib.request, "urlopen", abre)
    monkeypatch.setattr(chegada_das_compras_por_item, "PAUSA_S", 0)
    monkeypatch.setattr(chegada_das_compras_por_item.compras, "ler_o_mes", lambda arquivo, descricoes: [])
    return SimpleNamespace(pedidos=pedidos, tem=tem)


def _banco_que_guarda(meses):
    def pedir(op, argumentos):
        if op == "respostas_guardadas.esquecer":
            return meses.update(esquecidas=argumentos["assunto"])
        if op == "compras_por_item.gravar":
            meses[argumentos["mes"]] = argumentos["tamanho"]
        return {"meses": {m: t for m, t in meses.items() if m != "esquecidas"}} if op == "compras_por_item.ja_lidos" else {"itens": 1, "textos": 2, "itens_novos": 0, "palavras": 3}
    return pedir


def test_os_meses_das_compras_por_item_sao_lidos_no_endereco_que_o_governo_usa(governo):
    guardados = {}
    contas = chegada_das_compras_por_item.rodada(_banco_que_guarda(guardados), None, "2027-01")
    assert [c["mes"] for c in contas] == ["2026-12", "2026-11", "2026-10"] and {"2026-10", "2026-11", "2026-12"} < set(guardados)
    assert guardados.pop("esquecidas") == "item_do_pedido"      # o item escolhido com a base incompleta não fica guardado por 180 dias
    del guardados["2026-12"]
    chegada_das_compras_por_item.rodada(_banco_que_guarda(guardados), None, "2027-01")
    assert "2026-12" in guardados and "esquecidas" not in guardados                        # o mês novo de sempre não faz ninguém pagar de novo
    governo.pedidos.clear()
    governo.tem.add("2024/05")      # o mês que nunca entrou volta a ser procurado, e o que já entrou só quando o governo ainda o refaz
    assert [c["mes"] for c in chegada_das_compras_por_item.rodada(_banco_que_guarda(guardados), None, "2027-01")] == ["2024-05"]
    assert ("HEAD", "2026/10") not in governo.pedidos and ("HEAD", "2026/12") in governo.pedidos


def test_a_chegada_que_nao_acha_mes_nenhum_falha_em_vez_de_acabar_certa(governo):
    governo.tem.clear()
    with pytest.raises(RuntimeError, match="o endereço mudou"):
        chegada_das_compras_por_item.rodada(_banco_que_guarda({}), None, "2027-01")
    assert "o endereço mudou" in chegada_dos_precos.das_compras_por_item(_banco_que_guarda({}))["parou"]


def test_a_chegada_diaria_dos_precos_traz_as_compras_por_item(governo, monkeypatch, banco_url):
    guardados = {}
    monkeypatch.setattr(chegada_dos_precos, "rodada", lambda *_: {})
    monkeypatch.setattr(chegada_dos_precos, "cliente_s3", lambda: None)
    monkeypatch.setattr(chegada_dos_precos, "hoje", lambda: date(2027, 1, 2))
    monkeypatch.setattr(chegada_dos_precos.envio, "pela_funcao", lambda funcao: _banco_que_guarda(guardados))
    argumentos = ["--instancia", "venda", "--banco", banco_url, "--balde", "b", "--funcao", "carga-mapa-compras-banco"]
    assert chegada_dos_precos.main(argumentos) == 0 and {"2026-10", "2026-11", "2026-12"} < set(guardados)
    governo.tem.clear()
    guardados.clear()
    assert chegada_dos_precos.main(argumentos) == 1


def test_a_chegada_nao_comeca_outro_mes_depois_da_hora(governo):
    guardados = {}
    assert chegada_das_compras_por_item.rodada(_banco_que_guarda(guardados), None, "2027-01", parar_em=0.0) == [] and not guardados


def test_os_itens_do_mes_entram_em_levas_antes_dele(governo, banco, monkeypatch):  # noqa: F811
    """A primeira carga leva 40 mil itens novos num mês só, e numa gravação ela passa dos 30 segundos da função do banco."""
    banco.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) SELECT 'material', 700000 + n, 'ARROZ, TIPO: ' || n, 89, 'SUBSISTÊNCIA', 'ativo', '2026-12-20' "
                  "FROM generate_series(1, 5) n")
    governo.tem.intersection_update({"2026/12"})
    linhas = [(False, 700000 + n, 10 * n, None) for n in range(1, 6)] + [(False, 700001, 3, "ARROZ branco pacote de 5 kg")]
    monkeypatch.setattr(chegada_das_compras_por_item.compras, "ler_o_mes", lambda arquivo, descricoes: linhas)
    monkeypatch.setattr(chegada_das_compras_por_item, "ITENS_POR_LEVA", 2)
    pedidos = []
    pedir = lambda op, argumentos: pedidos.append((op, len(argumentos.get("itens", [])))) or certo(op, **json.loads(json.dumps(argumentos)))
    [conta] = chegada_das_compras_por_item.rodada(pedir, None, "2026-12")
    assert pedidos[1:] == [("compras_por_item.itens", 2), ("compras_por_item.itens", 2), ("compras_por_item.itens", 1), ("compras_por_item.gravar", 0)]
    assert (conta["itens"], conta["textos"], conta["itens_novos"]) == (5, 1, 0)
    assert compras_por_item.quantos_compraram(banco, [(False, 700005)]) == {(False, 700005): 50}
    assert [a[0] for a in compras_por_item.parecidas(banco, "arroz branco")][:1] == [(False, 700001)]
