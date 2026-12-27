"""A capa do edital no banco: o número que falta não segura o parecer, segura só o "Pronto para publicar", e a última autorização refaz a data da disputa."""
from __future__ import annotations

from datetime import date

from contato import db, etapas_da_compra, regras_do_edital
from tests.test_compra_em_andamento import abrir, andar, ate, banco, certo, chamar, escrever, ponto, quem  # noqa: F401
from tests.test_compras_piloto import piloto  # noqa: F401

CAPA = [{"ordem": 1, "chave": "capa", "titulo": "Capa e resumo da licitação"}, {"ordem": 2, "chave": "objeto", "titulo": "Objeto"}]


def escrever_o_edital(central, compra, objeto):
    d = certo("documento.comecar", usuario_id=central, processo_id=compra, tipo="edital")
    certo("documento.partes", usuario_id=central, documento_id=d["documento_id"], redator="Redator do edital", partes=CAPA)
    c = regras_do_edital.calendario(date(2020, 1, 6), regras_do_edital.BENS)
    capa = f"EDITAL Nº [FALTA: o número do edital]\n\nA Prefeitura torna pública a abertura, no dia {regras_do_edital.por_extenso(c.disputa)}, às 09h30min."
    quadros = [{"titulo": "Resumo da licitação", "cabeca": ["O que é", "Neste edital"], "linhas": [["Modo de disputa", "Aberto"], *regras_do_edital.linhas_do_calendario(c)]}]
    for ordem, texto, q in ((1, capa, quadros), (2, objeto, [])):
        for estado in ("escrevendo", "pronta"):
            certo("documento.gravar_parte", usuario_id=central, documento_id=d["documento_id"], ordem=ordem, estado=estado, texto=texto, quadros=q)
    certo("documento.terminar", usuario_id=central, documento_id=d["documento_id"])


def a_capa(central, compra):
    return next(p for p in certo("documento.ler", usuario_id=central, processo_id=compra, tipo="edital")["partes"] if p["chave"] == "capa")


def test_o_numero_do_edital_segura_so_o_pronto_para_publicar_e_a_data_e_refeita(quem):  # noqa: F811
    secretaria, central = quem["saude"], quem["central"]
    compra = abrir(secretaria)
    ate(secretaria, central, compra, "edital")
    escrever_o_edital(central, compra, "2.1. [FALTA: o objeto da licitação].")
    escrever(central, compra, "minuta_do_contrato")
    assert "1 dado para preencher" in str(chamar("compra.andar", usuario_id=central, processo_id=compra, etapa="edital", acao="enviou", por="compras"))
    objeto = next(p for p in certo("documento.ler", usuario_id=central, processo_id=compra, tipo="edital")["partes"] if p["chave"] == "objeto")
    certo("documento.corrigir_parte", usuario_id=central, processo_id=compra, tipo="edital", ordem=2, texto="2.1. Coletes.", sobre=objeto["id"])
    enviado = andar(central, compra, "edital", "enviou", "compras")
    assert enviado.get("feito") is True, f"o número da capa não segura o parecer: {enviado}"
    assert andar(central, compra, "aprovacoes", "aprovou", "juridico")["feito"] is True
    recusa = str(chamar("compra.andar", usuario_id=central, processo_id=compra, etapa="aprovacoes", acao="aprovou", por="autoridade"))
    assert "capa do edital ainda tem 1 dado" in recusa and ponto(central, compra)["etapa"] == "aprovacoes"
    capa = a_capa(central, compra)
    corrigida = certo("documento.corrigir_parte", usuario_id=central, processo_id=compra, tipo="edital", ordem=1, texto=capa["texto"].replace("[FALTA: o número do edital]", "70/2027"), sobre=capa["id"])
    assert not corrigida.get("recusado") and etapas_da_compra.CAPA_DO_EDITAL == "capa"
    assert andar(central, compra, "aprovacoes", "aprovou", "autoridade")["feito"] is True and ponto(central, compra)["etapa"] == "pronto"
    capa, hoje = a_capa(central, compra), date.fromisoformat(db.agora_iso()[:10])
    disputa = regras_do_edital.por_extenso(regras_do_edital.calendario(hoje, regras_do_edital.BENS).disputa)
    assert "70/2027" in capa["texto"] and f"no dia {disputa}" in capa["texto"]
    assert {l[0]: l[1] for l in capa["quadros"][0]["linhas"]}["Abertura das propostas e sessão de lances"].startswith(disputa) and capa["quadros"][0]["linhas"][0] == ["Modo de disputa", "Aberto"]
