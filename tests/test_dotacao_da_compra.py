"""A verba da compra num campo só (contato/dotacao_da_compra.py e contato/verba_da_compra.py, 28 e 31/12/2026).

O caso é o da prova no ar: a CCOAF responde que não há dinheiro, a secretaria troca o código numa parte da requisição, e a tabela que se assina continuava com o velho. Hoje o texto guardado traz só uma
marca, a verba se troca no campo dela, e estes testes leem o PDF de todos os documentos depois de cada troca."""
from __future__ import annotations

import base64
import datetime as dt
import json
import re

import pypdfium2 as pdfium
import pytest

from contato import acesso_do_piloto as acesso
from contato import codigo_da_dotacao, complemento_do_pedido, db, dotacao_da_compra, etapas_da_compra, orcamento_da_prefeitura, processo_da_compra, verba_da_compra
from tests.test_compra_em_andamento import abrir, andar, banco, certo, chamar, escolher, escrever, piloto, quem  # noqa: F401
from tests.test_requisicao_e_liberacoes import ate_a_requisicao, com_precos, documento, escrever_o_edital, liberar  # noqa: F401
from tests.test_tela_da_compra import site  # noqa: F401

VELHA, NOVA, OUTRA_CASA = "1131.10.301.0016.2110.33903000", "1131.10.301.0016.2111.33903000", "1121.12.361.0014.2092.33903000"
INTEIRA, COM_FONTE = "1131.10.301.0016.{}.33903000", "1131.10.301.0016.{}.33903000.01500000"
# todas as escritas do código que apareceram no sistema, nas três conferências e nos documentos publicados de Contagem, com a ação no lugar das chaves: a escrita e a forma única que ela vira
FORMAS = {
    "com pontos": (INTEIRA, INTEIRA),
    "com espaços": ("1131 10 301 0016 {} 33903000", INTEIRA),
    "com hífen": ("1131-10-301-0016-{}-33903000", INTEIRA),
    "com barra": ("1131/10/301/0016/{}/33903000", INTEIRA),
    "com barra vertical": ("1131 | 10 | 301 | 0016 | {} | 33903000", INTEIRA),
    "tudo junto": ("1131103010016{}33903000", INTEIRA),
    "tudo junto, com a fonte": ("1131103010016{}3390300001500000", COM_FONTE),
    "meio junto": ("1131.10301.0016.{}/339030-00 Fonte: 01500000", COM_FONTE),
    "sem os zeros do programa, com barra": ("1131/10/301/16/{}/33903000", INTEIRA),
    "sem os zeros do programa, com espaços": ("1131 10 301 16 {} 33903000", INTEIRA),
    "sem os zeros do programa, com hífen": ("1131-10-301-16-{}-33903000", INTEIRA),
    "a natureza com pontos": ("1131.10.301.0016.{}.3.3.90.30.01500000", COM_FONTE),
    "a natureza com vírgula": ("1131.10.301.0016.{}.33,90.30-00 01500000", COM_FONTE),
    "a fonte pelo nome": ("1131.10.301.0016.{} - 33903000 - Fonte 1500", "1131.10.301.0016.{}.33903000.1500"),
    "a fonte entre parênteses": ("1131.10.301.0016.{}.33903000 (F. 1500)", "1131.10.301.0016.{}.33903000.1500"),
    "a fonte depois de FONTES": ("1131.10.301.0016.{} - 33903001 - FONTES: 31500000", "1131.10.301.0016.{}.33903001.31500000"),
    "a fonte de recurso": ("1131.10.301.0016.{} – 339030.62 – Fonte de Recurso: 01500000", "1131.10.301.0016.{}.33903062.01500000"),
    "o subelemento": ("1131.10.301.0016.{}.339030-01 Fonte: 01500000", "1131.10.301.0016.{}.33903001.01500000"),
    "sem a natureza": ("1131.10.301.0016.{}", "1131.10.301.0016.{}"),
    "só a unidade, a ação e a natureza": ("1131.{}.33903000.1500", "1131.{}.33903000.1500"),
    "a palavra Codigo": ("1131.10.301.0016.{} Codigo 33.90.30.00 Fonte: 01500000", COM_FONTE),
    "o nome de cada pedaço": ("1131.10.301.0016 Projeto Atividade {} Elemento 33903000 Fonte 01500000", COM_FONTE),
    "a unidade com pontos": ("1.13.1 10.301.0016.{}", "1131.10.301.0016.{}"),
    "a unidade com pontos e o subelemento": ("1.13.1 10.301.0016.{} 339030-25 01600000", "1131.10.301.0016.{}.33903025.01600000"),
    "a unidade com pontos, entre hifens": ("1.13.1 - 10.301.0016.{} - 339030 - 01500000", COM_FONTE),
    "a unidade depois do 1 da prefeitura": ("1.1131.10.301.0016.{} NATUREZA 339030-00 FONTE 01500000", COM_FONTE),
    "a unidade como 1113.1": ("1113.1 10.301.0016.{} 33903000", INTEIRA),
    "a unidade como 1.1.13.1": ("1.1.13.1 10.301.0016.{} 33903000", INTEIRA),
    "o quadro inteiro da prefeitura": ("Unidade Orçamentária: 1.13.1 Função programática: 10.301.0016.{} Natureza de Despesa: 339030 Fonte: 01500000", COM_FONTE),
    "sem a unidade": ("10.301.0016.{}.33903000", INTEIRA),
    "sem a unidade, com a fonte": ("10.301.0016.{}.33903000.01500000", COM_FONTE),
    "sem a unidade, com espaços": ("10 301 0016 {} 33903000", INTEIRA),
    "sem a unidade, com barra": ("10/301/0016/{}/33903000", INTEIRA),
    "sem a unidade nem a natureza": ("Programa de Trabalho: 10.301.0016.{}", "1131.10.301.0016.{}"),
    "sem a unidade e com o subelemento": ("10.301.0016.{} 339030-15", "1131.10.301.0016.{}.33903015"),
    "colado de uma linha da planilha": ("1131\t10.301.0016\t{}\t33903000\t01500000", COM_FONTE),
    "colado de uma coluna da planilha": ("1131\n10\n301\n0016\n{}\n33903000\n01500000", COM_FONTE),
    "colado do quadro do PDF": ("1.13.1 \n\n10.301.0016.{} \n\n339030-28 \n\n01500000", "1131.10.301.0016.{}.33903028.01500000"),
}
# com palavra da pessoa no meio: a escrita dela fica na parte que ela corrigiu, e os outros lugares recebem a forma única
COM_NOME = {
    "o nome da ação no meio": ("1131.10.301.0016.{} - Atenção básica - 3.3.90.30.00 - Fonte 1500", "1131.10.301.0016.{}.33903000.1500"),
    "o nome da unidade no meio": ("1131 - Fundo Municipal de Saúde, 10 301 0016 {}, 33903000, fonte 1500", "1131.10.301.0016.{}.33903000.1500"),
    "a sigla da unidade no meio": ("1131 (FMS) 10.301.0016.{} 33903000", INTEIRA),
    "a planilha com a coluna dos nomes": ("1131\tFundo Municipal de Saúde\t10.301.0016\t{}\tAtenção básica\t33903000\t01500000", COM_FONTE),
}
TODAS = {**FORMAS, **COM_NOME}
# o número que parece um pedaço da verba e que o sistema não lê: a correção do texto é recusada, e a página mostra o caminho do campo
NAO_LIDAS = {
    "a ficha": "1131.10.301.0016.2111.33903000 ficha 245",
    "o código reduzido": "1131.10.301.0016.2111.33903000.01500000 código reduzido 1023",
    "duas fontes": "1131.10.301.0016.2111 - 44903900 - FONTES: 22701000 E 31500000",
    "só a unidade e a ação": "1131.2111",
    "só a ação": "ação 2111 da unidade 1131",
    "o programa sem os zeros e sem a unidade": "10.301.16.2111",
}
SEM_DINHEIRO = {"motivo": "A dotação não tem saldo.", "numero": "12/2026"}


FONTE = ".01600000"          # a da lei de teste, que o código escolhido no campo leva junto
DE_SERVICO = "1131.10.301.0016.2110.33903900"


def confirma(a, usuario, compra, dotacao, por_que="Escrito por quem fez o pedido."):
    """O que a pessoa confirmou no Complete o pedido. Sem o dia e o plano, o papel não sai em PDF."""
    for assunto, valor in (("motivo", {"motivo": "A unidade nova precisa.", "data": "2027-03-15", "prioridade": "alta", "vinculo": ""}), ("plano", {"no_plano": True}),
                           ("entrega", {"endereco": "Rua A, 10", "partes": 1, "cada_dias": None, "prazo_dias": 15, "prazo_uteis": True}), ("dotacao", dotacao)):
        complemento_do_pedido._gravar(a, usuario, compra, assunto, None, valor, [], por_que, confirmado=True)


@pytest.fixture
def lei(banco, quem):  # noqa: F811
    """Uma lei do orçamento com quatro verbas da Saúde e uma da Educação, e o cadastro de quem assina."""
    with db.escrever(banco):
        for n, (unidade, funcional, acao, nome, natureza) in enumerate((("1131", "10.301.0016", "2110", "Atenção básica", "33903000"), ("1131", "10.301.0016", "2111", "Consultas Especializadas", "33903000"),
                                                                        ("1131", "10.301.0016", "2110", "Atenção básica", "33903900"), ("1131", "10.302.0017", "2151", "Urgência do SAMU 192", "33903000"),
                                                                        ("1121", "12.361.0014", "2092", "Merenda", "33903000")), 1):
            banco.execute("INSERT INTO dotacao_do_orcamento VALUES (2026, %s, %s, 'Fundo Municipal de Saúde', %s, %s, %s, %s, '01600000', 1000)", (n, unidade, funcional, acao, nome, natureza))
        banco.execute("UPDATE usuario SET cargo = 'Assistente', matricula = '123'")


def aberta(banco, quem, dotacao):  # noqa: F811
    nova = abrir(quem["saude"])
    with acesso.acao_do_usuario(banco, quem["saude"]) as a:
        confirma(a, quem["saude"], nova, dotacao)
    return nova


@pytest.fixture
def compra(com_precos, lei, banco, quem):  # noqa: F811
    """A requisição pronta, com a verba que a pessoa confirmou no Complete o pedido."""
    return ate_a_requisicao(quem, termo=f"A despesa corre pela dotação {VELHA}. A vigência é de 12 meses.", compra=aberta(banco, quem, {"codigo": VELHA + FONTE}))


def envia_e_aprova(quem, compra, etapa="requisicao"):  # noqa: F811
    assert andar(quem["saude"], compra, etapa, "enviou", "secretaria")["feito"] is True
    assert andar(quem["central"], compra, etapa, "aprovou", "compras")["feito"] is True


def troca(usuario, compra, *codigos, **mais):  # noqa: F811
    return certo("complemento.trocar_verba", usuario_id=usuario, processo_id=compra, dotacao=mais or {"codigos": [c if c.count(".") > 5 else c + FONTE for c in codigos]})


def corrige(usuario, compra, chave, faz, tipo="requisicao"):  # noqa: F811
    p = documento(usuario, compra, tipo)[1][chave]
    return certo("documento.corrigir_parte", usuario_id=usuario, processo_id=compra, tipo=tipo, ordem=p["ordem"], texto=faz(p["texto"]), sobre=p["id"])


def lida(quem, compra):  # noqa: F811
    return certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)


def as_verbas(quem, compra):  # noqa: F811
    return [v["codigo"] for v in lida(quem, compra)["pedido"]["dotacao"]["verbas"]]


def texto_do_pdf(dados: bytes) -> str:
    """O texto do PDF numa linha só."""
    return " ".join(" ".join(p.get_textpage().get_text_range() for p in pdfium.PdfDocument(dados)).split())


def os_papeis(site, compra) -> dict[str, str]:  # noqa: F811
    """O texto de cada PDF que já sai desta compra, baixado pela página, como a pessoa baixa."""
    saem = {}
    for tipo in ("pedido", "estudo_tecnico", "mapa_de_precos", "termo_de_referencia", "requisicao", "edital", "minuta_do_contrato"):
        r = site.abre("central", "/documento/baixar", f"processo={compra}&tipo={tipo}")
        if r["statusCode"] == 200:
            saem[tipo] = texto_do_pdf(base64.b64decode(r["body"]))
    return saem


def guardado(banco, compra) -> str:  # noqa: F811
    """Tudo o que o banco guarda como parte de agora dos documentos, no texto e nos quadros."""
    return "\n".join((l["texto"] or "") + json.dumps(l["quadros"], ensure_ascii=False) for l in banco.execute(
        "SELECT DISTINCT ON (documento_id, ordem) texto, quadros FROM parte_do_documento WHERE processo_id = %s ORDER BY documento_id, ordem, id DESC", (compra,)).fetchall())


def confere_os_papeis(site, quem, compra, valem, faltam=()):  # noqa: F811
    """Em todo papel que fala da verba estão as de agora, e nenhuma outra em lugar nenhum."""
    papeis, agora = os_papeis(site, compra), as_verbas(quem, compra)
    assert [c.removesuffix(FONTE) for c in agora] == list(valem)
    for tipo, texto in papeis.items():
        ditos = {c.removesuffix(FONTE) for c in codigo_da_dotacao.codigos(texto) if c.count(".") >= 5}
        assert ditos == (set() if tipo in ("mapa_de_precos", "estudo_tecnico") else set(valem)), (tipo, ditos)
    assert not set(faltam) - set(papeis), papeis.keys()
    if "requisicao" in papeis:
        for acao in {v.split(".")[4] for v in valem}:
            assert re.search(rf"{acao} [A-Z]", papeis["requisicao"]), "a tabela que se assina também diz a verba"
    return papeis


def no_edital(quem, compra, corpo=f"A despesa corre pela dotação {VELHA}."):  # noqa: F811
    """A CCOAF disse que há dinheiro, e o edital e a minuta estão escritos."""
    envia_e_aprova(quem, compra)
    assert liberar(quem, compra, "orcamento", "ha_dinheiro", numero="14/2026")["feito"] is True
    escrever_o_edital(quem, compra, corpo=corpo)


# ---- o caminho inteiro

def test_em_toda_etapa_a_verba_trocada_tirada_e_acrescentada_muda_em_todos_os_papeis(com_precos, lei, banco, quem, site):  # noqa: F811
    """Do pedido ao edital, a pessoa troca, acrescenta e tira. Depois de cada clique, o texto de todos os PDFs é lido, e nenhum código que saiu continua em papel nenhum."""
    compra = aberta(banco, quem, {"codigo": VELHA + FONTE})
    a_mais = "1131.10.302.0017.2151.33903000"
    escolhas = [[NOVA], [VELHA, NOVA], [NOVA, a_mais, DE_SERVICO], [DE_SERVICO]]          # troca, acrescenta, tira uma e põe duas, tira duas

    def mexe(quem_troca, *papeis):
        for valem in escolhas:
            assert troca(quem[quem_troca], compra, *valem)["voltou"] == ""
            confere_os_papeis(site, quem, compra, valem, papeis)
        troca(quem[quem_troca], compra, VELHA)
    mexe("saude", "pedido")
    escolher(quem["saude"], compra)
    escrever(quem["saude"], compra, "estudo_tecnico", "O estoque de cadeiras acabou.")
    mexe("saude", "pedido", "estudo_tecnico")
    envia_e_aprova(quem, compra, "estudo-tecnico")
    certo("precos.ler", usuario_id=quem["saude"], processo_id=compra)
    mexe("saude", "pedido", "mapa_de_precos")
    envia_e_aprova(quem, compra, "pesquisa-de-precos")
    escrever(quem["saude"], compra, "termo_de_referencia", f"A despesa corre pela dotação {VELHA}{FONTE} (Atenção básica, material de consumo). A vigência é de 12 meses.")
    mexe("saude", "termo_de_referencia")
    envia_e_aprova(quem, compra, "termo-de-referencia")
    mexe("saude", "termo_de_referencia", "requisicao")
    envia_e_aprova(quem, compra)
    liberar(quem, compra, "orcamento", "nao_ha_dinheiro", **SEM_DINHEIRO)
    mexe("saude", "requisicao")
    no_edital(quem, compra)
    confere_os_papeis(site, quem, compra, [VELHA], ["requisicao", "edital", "minuta_do_contrato"])
    volta = troca(quem["central"], compra, NOVA, a_mais)
    assert NOVA in volta["voltou"] and a_mais in volta["voltou"]
    confere_os_papeis(site, quem, compra, [NOVA, a_mais], ["requisicao", "edital", "minuta_do_contrato", "termo_de_referencia"])
    mexe("saude", "requisicao", "edital", "minuta_do_contrato")
    assert not [c for c in codigo_da_dotacao.achar(guardado(banco, compra)) if c.acao], "nenhum texto guardado traz código"


def confere_a_volta(quem, compra):  # noqa: F811
    """A compra está na requisição, com o motivo na tela, e a resposta de antes não vale."""
    agora = lida(quem, compra)
    ponto = etapas_da_compra.situar(agora)
    assert (ponto["etapa"], ponto["momento"], ponto["vez"]) == ("requisicao", "corrigir", "secretaria") and etapas_da_compra.liberacoes(agora) == {}
    assert VELHA in ponto["motivo"] and NOVA in ponto["motivo"] and "CCOAF" in ponto["motivo"]


def test_a_verba_trocada_depois_do_sim_volta_a_requisicao_e_o_termo_e_aprovado_de_novo_sem_escrever_nada(quem, compra, site):  # noqa: F811
    no_edital(quem, compra)
    assert NOVA in troca(quem["central"], compra, NOVA)["voltou"]
    confere_a_volta(quem, compra)
    # ninguém registra a resposta da CCOAF antes de a requisição nova ser enviada e aprovada, e o edital só anda depois dela
    assert liberar(quem, compra, "orcamento", "ha_dinheiro", numero="15/2026")["feito"] is False
    assert andar(quem["central"], compra, "edital", "enviou", "compras")["feito"] is False
    verba = documento(quem["saude"], compra)[0]["documento"]["a_verba_do_termo"]
    assert (verba["antes"], verba["agora"]) == (VELHA + FONTE, NOVA + FONTE)
    pagina = site.pagina("saude", "/documento", f"processo={compra}&tipo=requisicao")
    assert "O termo de referência precisa ser aprovado de novo." in pagina and "sem escrever nada" in pagina and "Está certo assim" not in pagina
    assert certo("documento.devolver_o_termo", usuario_id=quem["saude"], processo_id=compra)["feito"] is True
    assert "O texto já diz a nova" in etapas_da_compra.situar(lida(quem, compra))["motivo"]
    envia_e_aprova(quem, compra, "termo-de-referencia")
    envia_e_aprova(quem, compra)
    assert liberar(quem, compra, "orcamento", "ha_dinheiro", numero="15/2026")["feito"] is True
    agora = lida(quem, compra)
    assert etapas_da_compra.situar(agora)["etapa"] == "edital" and etapas_da_compra.liberacoes(agora)["orcamento"]["numero"] == "15/2026"
    confere_os_papeis(site, quem, compra, [NOVA])


def test_o_termo_aprovado_com_outra_verba_segura_o_edital_ate_ser_aprovado_de_novo(quem, compra, monkeypatch):  # noqa: F811
    depois = (dt.datetime.fromisoformat(db.agora_iso()) + dt.timedelta(minutes=5)).isoformat()
    monkeypatch.setattr(db, "agora_iso", lambda: depois)
    troca(quem["saude"], compra, NOVA)
    na_resposta = (dt.datetime.fromisoformat(depois) + dt.timedelta(minutes=2)).isoformat()
    monkeypatch.setattr(db, "agora_iso", lambda: na_resposta)
    no_edital(quem, compra)
    assert "outra dotação" in chamar("compra.andar", usuario_id=quem["central"], processo_id=compra, etapa="edital", acao="enviou", por="compras")["resultado"]["recusado"]
    assert "Devolva o termo" in chamar("documento.trocar_dado", usuario_id=quem["central"], processo_id=compra, tipo="requisicao", visto="", escolhidas=[])["resultado"]["recusado"]
    assert certo("documento.devolver_o_termo", usuario_id=quem["central"], processo_id=compra)["feito"] is True
    mais_tarde = (dt.datetime.fromisoformat(depois) + dt.timedelta(minutes=5)).isoformat()
    monkeypatch.setattr(db, "agora_iso", lambda: mais_tarde)
    envia_e_aprova(quem, compra, "termo-de-referencia")
    # a CCOAF já respondeu para a verba nova, e a compra volta direto ao edital
    assert etapas_da_compra.situar(lida(quem, compra))["etapa"] == "edital"
    assert andar(quem["central"], compra, "edital", "enviou", "compras")["feito"] is True


def test_a_verba_trocada_no_termo_que_voltou_do_edital_tambem_derruba_o_sim(banco, quem, compra):  # noqa: F811
    """O termo voltou do edital por outro motivo, e a secretaria trocou também a verba. Aprovado, a compra para na requisição, com o motivo."""
    no_edital(quem, compra)
    with acesso.acao_do_usuario(banco, quem["central"]) as a:
        processo_da_compra._mover_em(a, quem["central"], compra, "devolucao", "termo-de-referencia", "O prazo mudou.")
    assert troca(quem["saude"], compra, NOVA)["voltou"] == ""
    envia_e_aprova(quem, compra, "termo-de-referencia")
    confere_a_volta(quem, compra)


def test_a_mesma_verba_nao_derruba_o_sim_e_so_troca_quem_esta_com_a_compra(quem, compra):  # noqa: F811
    assert chamar("complemento.trocar_verba", usuario_id=quem["central"], processo_id=compra, dotacao={"codigos": [NOVA]})["resultado"]["recusado"] == dotacao_da_compra.NAO_PODE
    no_edital(quem, compra)
    assert troca(quem["central"], compra, VELHA) == {"feito": True, "mudou": False, "voltou": ""}
    assert "orcamento" in etapas_da_compra.liberacoes(lida(quem, compra))
    assert chamar("complemento.trocar_verba", usuario_id=quem["saude"], processo_id=compra, dotacao={"codigos": [NOVA]})["resultado"]["recusado"] == dotacao_da_compra.NAO_PODE


def test_o_registro_de_precos_entra_e_sai_do_campo_e_todos_os_papeis_acompanham(quem, compra, site):  # noqa: F811
    troca(quem["saude"], compra, registro_de_precos=True)
    papel = confere_os_papeis(site, quem, compra, [])["requisicao"]
    assert papel.count("a ser indicada na formalização de cada contrato") == 1 and "será indicada na formalização de cada contrato" in papel
    troca(quem["saude"], compra, NOVA, DE_SERVICO)
    papel = confere_os_papeis(site, quem, compra, [NOVA, DE_SERVICO])["requisicao"]
    assert "As dotações indicadas para a despesa são" in papel and "formalização de cada contrato" not in papel


@pytest.mark.parametrize("dotacao,diz", [({"codigos": []}, "escolha a verba"), ({"codigos": [OUTRA_CASA]}, "outra secretaria"), ({"codigos": ["1131.10.301.0016.2110"]}, "pela metade"), ({"codigos": ["2069"]}, "número da unidade"),
                                         ({"codigos": [f"1131.10.301.0016.{n}.33903000" for n in range(3000, 3013)]}, "até 12 verbas")])
def test_a_verba_que_nao_serve_e_recusada_e_nada_muda(quem, compra, dotacao, diz):  # noqa: F811
    assert diz in chamar("complemento.trocar_verba", usuario_id=quem["saude"], processo_id=compra, dotacao=dotacao)["resultado"]["recusado"]
    assert as_verbas(quem, compra) == [VELHA + FONTE]


def test_a_verba_que_nao_esta_na_lei_ainda_vale_e_a_da_lei_ganha_os_nomes(quem, compra):  # noqa: F811
    """O crédito aberto depois da lei não está na lista, e ele não pode parar a compra."""
    troca(quem["saude"], compra, "1131.10.301.0016.2999.33903000.01500000", NOVA)
    fora, da_lei = lida(quem, compra)["pedido"]["dotacao"]["verbas"]
    assert (fora["codigo"], fora["nome_da_acao"]) == ("1131.10.301.0016.2999.33903000.01500000", None) and da_lei["nome_da_acao"] == "Consultas Especializadas"
    [tabela] = [q["linhas"] for q in documento(quem["saude"], compra)[1]["previsao"]["quadros"] if q["titulo"] == "Dotação orçamentária"]
    assert tabela == [["1131", "2999", "33903000", "01500000"], ["Fundo Municipal de Saúde", "2111 Consultas Especializadas", "material de consumo", "01600000"]]


# ---- quem escreve o código no texto

@pytest.mark.parametrize("nome,chave", [(n, ("previsao", "dinheiro")[i % 2]) for i, n in enumerate(TODAS)])
def test_o_codigo_escrito_no_texto_leva_ao_campo_e_nenhum_papel_fica_com_dois(quem, compra, nome, chave):  # noqa: F811
    escrita, forma = (x.format(2111) for x in TODAS[nome])
    volta = corrige(quem["saude"], compra, chave, lambda t: t.replace(VELHA + FONTE, escrita))
    assert volta["gravada"] is True and [v.removeprefix("1131.") for v in volta["verba"]] == [forma.removeprefix("1131.")]
    texto = documento(quem["saude"], compra)[1][chave]["texto"]
    assert VELHA + FONTE in texto and "2111" not in texto, "até ela guardar a verba no campo, todos os documentos continuam iguais"


def test_quem_escreve_a_nova_ao_lado_da_velha_leva_as_duas_ao_campo_e_a_mesma_so_fica(quem, compra):  # noqa: F811
    assert corrige(quem["saude"], compra, "dinheiro", lambda t: t.replace(VELHA + FONTE, f"{VELHA}{FONTE} e {NOVA}{FONTE}"))["verba"] == [VELHA + FONTE, NOVA + FONTE]
    assert corrige(quem["saude"], compra, "dinheiro", lambda t: t.replace(VELHA + FONTE, "1131 10 301 0016 2110 33903000"))["verba"] == []
    volta = corrige(quem["saude"], compra, "dinheiro", lambda t: t + "\n\nObservação da secretaria.")
    assert volta["verba"] == [] and "Observação da secretaria." in documento(quem["saude"], compra)[1]["dinheiro"]["texto"]
    troca(quem["saude"], compra, NOVA)          # a parte que ela corrigiu fica como ela escreveu, com a verba nova
    dela = documento(quem["saude"], compra)[1]["dinheiro"]
    assert dela["por"] == "pessoa" and "Observação da secretaria." in dela["texto"] and NOVA in dela["texto"] and VELHA not in dela["texto"]


@pytest.mark.parametrize("nome,chave", [(n, ("previsao", "dinheiro")[i % 2]) for i, n in enumerate(NAO_LIDAS)])
def test_o_numero_que_parece_verba_e_ninguem_le_e_recusado_com_o_caminho_do_campo(quem, compra, nome, chave):  # noqa: F811
    p = documento(quem["saude"], compra)[1][chave]
    volta = corrige(quem["saude"], compra, chave, lambda t: t.replace(VELHA + FONTE, NAO_LIDAS[nome]))
    assert volta["recusado"] == dotacao_da_compra.NO_CAMPO and volta["na_verba"] and documento(quem["saude"], compra)[1][chave]["id"] == p["id"]


UM = {"valor": {"codigo": VELHA}, "confirmado": True}


@pytest.mark.parametrize("depois", [
    "A despesa corre pela dotação {}, do exercício financeiro de 2027, no valor de R$ 10.000,00, por 12 (doze) meses.", "A dotação é a {}, conforme o art. 18 da Lei 14.133/2021 e o processo 1131.123456/2026-10.",
    "A despesa corre pela dotação {}. Medidas: 1200 10 150 mm.", "A despesa corre pela dotação {}. Protocolo 1131.10.301/2026.", "A despesa corre pela dotação {}.\nLote 1131-20-120, com 300 unidades.",
    "A dotação é a {}, do orçamento de 2027, conforme a Lei Orçamentária 5.500/2026 e a reserva nº 14/2026.", "A dotação é a {}, para a compra de 300 cadeiras, do Fundo Municipal de Saúde, CNPJ 12.345.678/0001-90.",
    "Entrega em 30 dias, com 100 unidades.", "A despesa corre pela dotação da saúde."])
def test_o_numero_comum_perto_da_verba_e_apagar_a_frase_passam(depois):
    texto, verba = dotacao_da_compra.do_texto(UM, f"A despesa corre pela dotação {verba_da_compra.MARCA}.", depois.format(VELHA))
    assert verba == [] and VELHA not in texto and (verba_da_compra.MARCA in texto) == ("{}" in depois)


def test_nenhum_pedaco_apagado_do_codigo_deixa_um_codigo_errado_no_texto():
    """Cada trecho possível do código apagado, um por um, e cada escrita da lista ao lado do código: ou a página leva ao campo, ou recusa, ou o texto fica só com a verba da compra. Calada, nunca."""
    inteiro = VELHA + FONTE
    um = {"valor": {"codigo": inteiro}, "confirmado": True}
    escritas = [x.format(2111) for x, _ in TODAS.values()] + list(NAO_LIDAS.values())
    trocas = [inteiro[:i] + inteiro[j:] for i in range(len(inteiro)) for j in range(i + 1, len(inteiro) + 1)] + escritas + [f"{inteiro}. A nova é a {x}" for x in escritas]
    for frase in ("A despesa corre pela dotação {}.", "Dotação orçamentária: {}.\nPrazo de 30 dias."):
        for dito in trocas:
            try:
                texto, verba = dotacao_da_compra.do_texto(um, frase.format(verba_da_compra.MARCA), frase.format(dito))
            except dotacao_da_compra.DotacaoInvalida:
                continue
            resto = verba_da_compra.mostrar(texto, um).replace(inteiro, "").replace("Prazo de 30 dias", "")
            assert not re.search(r"\d", resto), (dito, resto) if not verba else (dito, verba, resto)


@pytest.mark.parametrize("quantas", [1, 2, 3])
def test_o_codigo_com_um_algarismo_errado_nunca_fica_no_texto(quantas):
    """Com duas verbas, 914 de 2.774 erros de um algarismo ficavam no texto, porque a outra verba era lida e a errada passava junto (conferência do pacote 512, 31/12/2026)."""
    verbas = ["1131.10.301.0016.2110.33903000.01600000", "1131.10.302.0017.2151.33903000.01600000", "1131.10.301.0016.2111.33903000.01600000"][:quantas]
    um = {"valor": verba_da_compra.valor_de({"codigo": v} for v in verbas), "confirmado": True}
    antes = f"A despesa corre pela dotação {verba_da_compra.MARCA}. O prazo é de 30 dias."
    na_tela, recusas = verba_da_compra.mostrar(antes, um), 0
    for alvo in verbas:
        erros = {alvo[:n] + d + alvo[n + 1:] for n in range(len(alvo)) if alvo[n] != "." for d in "0123456789"} | {alvo[:n] + alvo[n + 1:] for n in range(len(alvo))} | {alvo[:n] + d + alvo[n:] for n in range(len(alvo) + 1) for d in "05"}
        for errado in erros - {alvo}:
            try:
                texto, _ = dotacao_da_compra.do_texto(um, antes, na_tela.replace(alvo, errado))
            except dotacao_da_compra.DotacaoInvalida:
                recusas += 1
                continue
            assert not re.search(r"\d{3}", texto), errado
    assert recusas > 100


def test_o_numero_no_nome_da_acao_nao_segura_a_correcao():
    um = {"valor": {"codigo": VELHA, "nome_da_acao": "Manutenção do SAMU 192", "natureza": "material de consumo"}, "confirmado": True}
    na_tela = verba_da_compra.mostrar(verba_da_compra.FRASE, um)
    assert "SAMU 192" in na_tela and dotacao_da_compra.do_texto(um, verba_da_compra.FRASE, f"{na_tela} Obrigado.") == (f"{verba_da_compra.FRASE} Obrigado.", [])


def test_a_tela_avisa_leva_ao_campo_e_mostra_o_motivo_da_volta(quem, compra, site):  # noqa: F811
    no_edital(quem, compra)
    p = documento(quem["central"], compra, "minuta_do_contrato")[1]["clausulas"]
    antes = site.pagina("central", "/documento", f"processo={compra}&tipo=minuta_do_contrato&corrigir={p['ordem']}")
    assert antes.count("O código da verba não muda neste texto.") == 1, "só a parte que diz a verba leva o aviso"
    comum = {"processo": str(compra), "tipo": "minuta_do_contrato", "de": "compra", "acao": "corrigir", "ordem": str(p["ordem"]), "sobre": str(p["id"])}
    r = site.abre("central", "/documento", campos={**comum, "texto_da_parte": p["texto"].replace(VELHA + FONTE, NOVA) + " Frase nova."})
    onde = r["headers"]["location"].split("/prefeituras/compras")[-1] if "/prefeituras/compras" in r["headers"]["location"] else r["headers"]["location"]
    assert r["statusCode"] == 303 and f"so=verba&de=minuta_do_contrato&procura={NOVA}" in onde
    campo = site.pagina("central", "/completar", onde.split("?", 1)[1])
    assert "Seu texto foi gravado." in campo and "Trocar a verba leva a compra de volta à requisição" in campo and f'name="dotacao_mais" value="{NOVA}{FONTE}"' in campo and "Consultas Especializadas" in campo
    r = site.abre("central", "/completar", campos={"processo": str(compra), "so": "verba", "de": "minuta_do_contrato", "acao": "verba", "dotacao": "outra", "dotacao_mais": NOVA + FONTE})
    assert r["statusCode"] == 303 and r["headers"]["location"].endswith(f"/compra?processo={compra}&feito=dotacao_mudou")
    depois = {quem_le: site.pagina(quem_le, "/compra", f"processo={compra}&feito=dotacao_mudou") for quem_le in ("central", "saude")}
    assert "A dotação mudou, e a compra voltou para a requisição." in depois["central"] and "Trocar a verba</a>" not in depois["central"] and "Trocar a verba</a>" in depois["saude"]
    for pagina in depois.values():
        assert f"Motivo: A dotação mudou de {VELHA}{FONTE} para {NOVA}{FONTE} depois de a CCOAF responder que há dinheiro" in pagina
    assert "Frase nova." in documento(quem["saude"], compra, "minuta_do_contrato")[1]["clausulas"]["texto"], "o resto do que ela escreveu não se perde"
    assert "14/2026" not in site.pagina("central", "/liberacoes", f"processo={compra}"), "a resposta de antes não aparece como a que vale"
    # o que não se lê volta com o texto dela na caixa e com o caminho do campo
    q = documento(quem["saude"], compra)[1]["dinheiro"]
    ruim = site.abre("saude", "/documento", campos={**comum, "tipo": "requisicao", "ordem": str(q["ordem"]), "sobre": str(q["id"]), "texto_da_parte": "A verba é a ação 2111 da unidade 1131, ficha 245."})
    assert ruim["statusCode"] == 400 and "ficha 245" in ruim["body"] and "a verba não se escreve no texto" in ruim["body"] and "so=verba" in ruim["body"]


def test_guardar_a_verba_volta_ao_documento_de_onde_a_pessoa_veio(quem, compra, site):  # noqa: F811
    envia = lambda **mais: site.abre("saude", "/completar", campos={"processo": str(compra), "so": "verba", "de": "requisicao", "acao": "verba", **mais})          # noqa: E731
    r = envia(dotacao=VELHA + FONTE, dotacao_mais=f"{NOVA}{FONTE}|{DE_SERVICO}{FONTE}")
    assert r["headers"]["location"].endswith(f"/documento?processo={compra}&tipo=requisicao&feito=verba") and as_verbas(quem, compra) == [c + FONTE for c in (VELHA, NOVA, DE_SERVICO)]
    assert "Verba guardada. Todos os documentos já saem com ela." in site.pagina("saude", "/documento", f"processo={compra}&tipo=requisicao&feito=verba")
    campo = site.pagina("saude", "/completar", f"processo={compra}&so=verba")
    assert f'value="{VELHA}{FONTE}" checked' in campo and campo.count("data-tira-a-verba") == 3          # as duas acrescentadas e o molde
    errada = envia(dotacao="outra", dotacao_mais="1121.12.361.0014.2092.33903000")
    assert errada["statusCode"] == 400 and "outra secretaria" in errada["body"] and 'data-verba="1121.12.361.0014.2092.33903000~"' in errada["body"]


# ---- o que o sistema escreve, e a compra de antes

@pytest.mark.parametrize("nome", TODAS)
def test_o_codigo_que_o_redator_escreve_vira_a_marca(banco, quem, compra, nome):  # noqa: F811
    """O redator recebe a marca, e às vezes copia o código de um documento que leu no começo, em qualquer escrita."""
    no_edital(quem, compra, corpo=f"A despesa corre pela dotação {TODAS[nome][0].format(2110)}. O prazo é de 30 dias.")
    p = documento(quem["central"], compra, "edital")[1]["disputa"]["texto"]
    assert p.startswith("A despesa corre pela dotação ") and p.endswith(f"{VELHA}{FONTE}. O prazo é de 30 dias.") and p.count("2110") == 1
    assert not [c for c in codigo_da_dotacao.achar(guardado(banco, compra)) if c.acao]


def test_a_compra_de_antes_do_campo_passa_o_codigo_do_termo_para_ele(com_precos, lei, banco, quem, site):  # noqa: F811
    """A compra sem nada no Complete o pedido, com o código escrito à mão no termo, e a que guardou o código como a pessoa digitou."""
    sem_campo = ate_a_requisicao(quem, termo=f"A despesa corre pela dotação 1.13.1 10.301.0016.2110 339030 01600000 e pela {DE_SERVICO}. A vigência é de 12 meses.")
    dela = lida(quem, sem_campo)["pedido"]["dotacao"]
    assert [v["codigo"].removesuffix(FONTE) for v in dela["verbas"]] == [VELHA, DE_SERVICO] and dela["origem"] == complemento_do_pedido.ESTAVA_NOS_DOCUMENTOS and dela["confirmado"]
    troca(quem["saude"], sem_campo, NOVA)
    assert all("2110" not in p["texto"] for p in documento(quem["saude"], sem_campo, "termo_de_referencia")[1].values())
    # o campo que ficou em branco, porque não havia sugestão: o código do termo continua à vista e passa para ele quando a requisição nasce
    em_branco = abrir(quem["saude"])
    with acesso.acao_do_usuario(banco, quem["saude"]) as a:
        complemento_do_pedido._gravar(a, quem["saude"], em_branco, "dotacao", None, {"codigo": ""}, [], "Procure a verba.")
    ate_a_requisicao(quem, termo=f"A despesa corre pela dotação {DE_SERVICO}. A vigência é de 12 meses.", compra=em_branco)
    assert as_verbas(quem, em_branco) == [DE_SERVICO] and DE_SERVICO in documento(quem["saude"], em_branco)[1]["dinheiro"]["texto"]
    digitada = aberta(banco, quem, {"codigo": "1131 10 301 0016 2110 33903000"})
    assert as_verbas(quem, digitada) == [VELHA]


@pytest.mark.parametrize("velho", ["1131.10.301", "a mesma do ano passado", f"{VELHA} ficha 245"])
def test_o_codigo_antigo_que_ninguem_le_deixa_o_campo_vazio_e_a_tela_pede_para_escolher(com_precos, lei, banco, quem, site, velho):  # noqa: F811
    compra = ate_a_requisicao(quem, termo="A vigência é de 12 meses.", compra=aberta(banco, quem, {"codigo": velho}))
    lido, partes = documento(quem["saude"], compra)
    assert as_verbas(quem, compra) == [] and "[FALTA: a dotação orçamentária]" in partes["dinheiro"]["texto"] and "[FALTA: a dotação orçamentária]" in partes["previsao"]["texto"]
    assert lido["documento"]["faltas"] == 2 and velho not in partes["dinheiro"]["texto"]
    campo = site.pagina("saude", "/completar", f"processo={compra}&so=verba")
    assert campo.count('name="dotacao" type="radio" value="1131.') == 3 and not re.search(r'value="1131[^"]*" checked', campo)
    troca(quem["saude"], compra, NOVA)
    lido, partes = documento(quem["saude"], compra)
    assert lido["documento"]["faltas"] == 0 and NOVA in partes["dinheiro"]["texto"]


def test_a_verba_sugerida_e_nao_confirmada_conta_como_falta_ate_alguem_guardar(com_precos, lei, banco, quem):  # noqa: F811
    nova = abrir(quem["saude"])
    with acesso.acao_do_usuario(banco, quem["saude"]) as a:
        confirma(a, quem["saude"], nova, {"registro_de_precos": True})
        complemento_do_pedido._gravar(a, quem["saude"], nova, "dotacao", None, {"codigo": VELHA}, [], "A ação da lei.", confirmado=False)
    ate_a_requisicao(quem, termo="A vigência é de 12 meses.", compra=nova)
    lido, partes = documento(quem["saude"], nova)
    assert lido["documento"]["faltas"] == 1 and "A secretaria ainda não confirmou. [FALTA: confirmar a dotação]" in partes["dinheiro"]["texto"]
    troca(quem["saude"], nova, VELHA)
    assert documento(quem["saude"], nova)[0]["documento"]["faltas"] == 0


# ---- o leitor do código

@pytest.mark.parametrize("nome", TODAS)
def test_toda_escrita_vira_os_mesmos_pedacos_e_a_mesma_forma(nome):
    """A lista inteira num lugar só. Quem achar outra escrita a põe aqui."""
    escrita, forma = TODAS[nome]
    velha, nova = escrita.format(2110), escrita.format(2111)
    [lida] = codigo_da_dotacao.achar(f"A despesa corre pela dotação {velha}.")
    com_unidade = lida.escrito if lida.unidade else f"1131.{lida.escrito}"
    assert com_unidade == forma.format(2110) and not codigo_da_dotacao.tem_sobra(velha)
    assert codigo_da_dotacao.iguais(velha, forma.format(2110)) and codigo_da_dotacao.iguais(forma.format(2110), velha) and codigo_da_dotacao.mesma(velha, forma.format(2110))
    assert not codigo_da_dotacao.iguais(velha, nova) and not codigo_da_dotacao.mesma(velha, forma.format(2111))
    assert codigo_da_dotacao.na_forma_unica(lida.escrito) == lida.escrito, "a forma única se lê e volta igual"
    assert len(codigo_da_dotacao.codigos(f"Dotação: {velha}.\nDotação: {forma.format(2110)}.")) == 1 and len(codigo_da_dotacao.codigos(f"Dotação: {velha}.\nDotação: {forma.format(2111)}.")) == 2


@pytest.mark.parametrize("texto,lido", [
    ("1131 10 301 0016 2111 dias de entrega", "1131.10.301.0016.2111"), ("1131.10.301.0016.2111 - Fonte 1500 dias úteis", "1131.10.301.0016.2111 - Fonte 1500"), ("1131.10.301.0016.2111 3 3 90 30 dias", "1131.10.301.0016.2111.33903000"),
    ("1131.10.301.0016.2111.3.3.90.30 de março", "1131.10.301.0016.2111.33903000"), ("1131.10.301.0016.2111.339030-25\nDias úteis", "1131.10.301.0016.2111.33903025"), ("1131.10.301.0016.2111.33903000.1500 horas", "1131.10.301.0016.2111.33903000.1500"),
    ("1131.10.301.0016.2111.33903000 - 1500 horas de serviço", "1131.10.301.0016.2111.33903000"), ("R$ 1131.10.301.0016.2111.33903000", "1131.10.301.0016.2111.33903000"), ("1131.10.301.0016.2111.339030 - 12 meses", "1131.10.301.0016.2111.33903000"), ("1131.10.301.0016.2111.339030 - 12\nmeses", "1131.10.301.0016.2111.33903000")])
def test_o_prazo_e_o_valor_nao_se_confundem_com_um_pedaco(texto, lido):
    assert codigo_da_dotacao.codigos(texto) == [lido]


def test_as_escritas_dizem_a_mesma_dotacao_entre_si():
    """Cada escrita contra todas as outras: as que têm os mesmos pedaços são iguais, e a ação trocada nunca é."""
    for escrita, forma in TODAS.values():
        for outra, dela in TODAS.values():
            assert codigo_da_dotacao.iguais(escrita.format(2110), outra.format(2110)) == codigo_da_dotacao.iguais(forma.format(2110), dela.format(2110)), (escrita, outra)
            assert not codigo_da_dotacao.mesma(escrita.format(2110), outra.format(2111)), (escrita, outra)


def test_na_lei_do_orcamento_cada_acao_e_de_uma_unidade_so():
    """É por isso que o código sem a unidade é o mesmo do que a tem. A lei nova que mudar isso para aqui."""
    lei, donas = json.loads(orcamento_da_prefeitura.ARQUIVO.read_text()), {}
    for ano, linhas in lei["anos"].items():
        for l in (dict(zip(lei["campos"], x, strict=True)) for x in linhas):
            donas.setdefault((ano, l["funcional"], l["acao"]), set()).add(l["unidade"])
    assert len(donas) > 200 and [k for k, v in donas.items() if len(v) > 1] == []


@pytest.mark.parametrize("escrito,gravado", [
    *((e.format(2110), f.format(2110)) for n, (e, f) in TODAS.items() if not n.startswith("sem a unidade")), ("1131.10.301", "1131.10.301"),
    ("1131.10.301.0016.2110.33903000 (material de consumo)", "1131.10.301.0016.2110.33903000 (material de consumo)"), ("Dotação: 1131 10 301 16 2110", "1131.10.301.0016.2110")])
def test_o_codigo_digitado_na_busca_grava_a_forma_unica(escrito, gravado):
    assert complemento_do_pedido._codigo_conferido(escrito, "saude") == gravado


@pytest.mark.parametrize("escrito,diz", [
    *((x, "não reconheceu.*Escreva a dotação só com números e pontos") for n, x in NAO_LIDAS.items() if n not in ("só a ação", "o programa sem os zeros e sem a unidade")),
    ("1131 dotação da saúde", "não reconheceu"), ("1131.33903000", "não reconheceu"), ("1131-10-301", "não reconheceu"), (f"{VELHA} {'de consumo ' * 6}1500", "não reconheceu"),
    (f"{VELHA} e {NOVA}", "um código de cada vez"), *((e.format(2110), "começa pelo número da unidade") for n, (e, _) in FORMAS.items() if n.startswith("sem a unidade")), ("ação 2111 da unidade 1131", "começa pelo número da unidade")])
def test_o_codigo_digitado_na_busca_recusa_o_que_o_sistema_nao_le(escrito, diz):
    with pytest.raises(complemento_do_pedido.ComplementoInvalido, match=diz):
        complemento_do_pedido._codigo_conferido(escrito, "saude")


@pytest.mark.parametrize("texto", ["dia 01.10.2026 a 31.12.2026", "CNPJ 12.345.678/0001-90", "R$ 1.131.103,00", "telefone 3391 10 301", "processo 1131.123456/2026-10", "2069", "1.131 unidades em 10.301 metros",
                                   "Medidas: 1200 10 150 mm.", "Protocolo 1131.10.301/2026.", "Lote 1131-20-120.", "telefones 3393-7338/339437 90 3393", "processo SEI 1250.01.0001904/2023-40", "CNPJ 17.194.994/0001-27", "3 1.327,50 709,68 1.419,36"])
def test_o_que_nao_e_dotacao_nao_e_lido_como_uma(texto):
    assert codigo_da_dotacao.codigos(texto) == []


@pytest.mark.parametrize("a,b,iguais,mesma", [
    (VELHA, FORMAS['com espaços'][0].format(2110), True, True), (VELHA, "1131.10.301.0016.2110.339030", True, True), (VELHA, FORMAS['sem a natureza'][0].format(2110), False, True), (VELHA, NOVA, False, False),
    (f"{VELHA} - Fonte 1500", f"{VELHA}.01500000", True, True), (f"{VELHA} - Fonte 1500", f"{VELHA} - Fonte 1600", False, False), (f"{VELHA} - Fonte 1500", f"{VELHA} - Fonte 150", False, False), (f"{VELHA} - Fonte 1500", f"{VELHA} - Fonte 15000", False, False), ("1131.10.301", VELHA, False, True), ("", VELHA, False, False)])
def test_quando_dois_codigos_dizem_a_mesma_dotacao(a, b, iguais, mesma):
    assert (codigo_da_dotacao.iguais(a, b), codigo_da_dotacao.mesma(a, b)) == (codigo_da_dotacao.iguais(b, a), codigo_da_dotacao.mesma(b, a)) == (iguais, mesma)


def test_todo_codigo_da_lei_do_orcamento_e_aceito_inteiro():
    """A lista do Complete o pedido sai da lei, e nenhum código dela pode ser recusado."""
    lei = json.loads(orcamento_da_prefeitura.ARQUIVO.read_text())
    codigos = {orcamento_da_prefeitura.codigo(dict(zip(lei["campos"], l, strict=True))) for linhas in lei["anos"].values() for l in linhas}
    assert len(codigos) > 1000 and [c for c in codigos if codigo_da_dotacao.tem_sobra(c) or len(codigo_da_dotacao.codigos(c)) != 1] == []


def test_o_subelemento_que_so_uma_escrita_diz_e_da_mesma_verba():
    """O termo que diz 339030-25 fala da verba 33903000."""
    com, outro = "1131.10.301.0016.2110.339030-25", "1131.10.301.0016.2110.339030-15"
    assert codigo_da_dotacao.mesma(VELHA, com) and codigo_da_dotacao.mesma(com, VELHA) and not codigo_da_dotacao.mesma(com, outro)
    assert not codigo_da_dotacao.mesma(com, "1131.10.301.0016.2110.339039-25")
