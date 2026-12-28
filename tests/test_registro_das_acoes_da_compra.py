"""O registro de acesso diz o que cada pessoa fez dentro da compra (rascunhos 435 e 436): cada botão da página da compra vira uma frase que se lê sozinha."""
from contato import db, registro_de_acesso as registro
from contato import tela_da_compra, tela_dos_acessos
from contato import etapas_da_compra as etapas
from tests.test_compra_em_andamento import abrir, ate, banco, piloto, quem  # noqa: F401
from tests.test_tela_da_compra import com_o_exemplo, site  # noqa: F401


def _frases(banco):  # noqa: F811
    return [(l["usuario_id"], tela_dos_acessos.frase(dict(l), {})) for l in banco.execute("SELECT o_que, pagina, detalhe, resposta, usuario_id FROM registro_de_acesso ORDER BY id").fetchall()]


def test_cada_botao_da_compra_vira_uma_frase_com_o_documento(banco, site, quem, com_o_exemplo):  # noqa: F811
    compra = abrir(quem["saude"])
    faz = lambda pessoa, rota, **campos: site.abre(pessoa, rota, campos={"processo": str(compra), **campos})["statusCode"]  # noqa: E731
    assert faz("saude", "/compra", acao="anotar", etapa="pedido", processo_no_sei="2026.0001-2") == 303
    assert faz("saude", "/compras-parecidas", acao="sem_modelo") == 303
    site.confirma("saude", compra)          # o estudo começa sozinho, e quem quiser outro manda escrever de novo
    assert faz("saude", "/documento", acao="de_novo", tipo="estudo_tecnico") == 303
    assert faz("saude", "/documento", acao="corrigir", tipo="estudo_tecnico", ordem="1", sobre="0", texto_da_parte="Um texto corrigido à mão, com um nome: Maria da Silva.") in (303, 400)
    assert faz("saude", "/documento", acao="enviou", tipo="estudo_tecnico", etapa="estudo-tecnico", por="secretaria") == 303
    assert faz("central", "/compra", acao="devolveu", etapa="estudo-tecnico", por="compras", motivo="") == 400
    assert faz("central", "/compra", acao="aprovou", etapa="estudo-tecnico", por="compras") == 303
    assert faz("central", "/compra", acao="aprovou", etapa="estudo-tecnico", por="compras") == 303      # a mesma aprovação de novo: a compra já tinha andado
    frases = _frases(banco)
    saude, central = quem["saude"], quem["central"]
    esperadas = [(saude, "Anotou o responsável, o prazo ou o número do SEI (Pedido)"), (saude, "Escolheu escrever sem modelo"),
                 (saude, "Confirmou o pedido"), (saude, "Mandou escrever o documento de novo (Estudo técnico)"), (saude, "Enviou: Documento da compra (Estudo técnico)"),
                 (central, "Pediu e o sistema recusou: Página da compra (Estudo técnico)"), (central, "Aprovou: Página da compra (Estudo técnico)"),
                 (central, "Pediu e o sistema recusou: Página da compra (Estudo técnico), porque a compra já tinha andado")]
    assert [f for f in frases if f in esperadas] == esperadas, frases
    assert {l["processo_id"] for l in banco.execute("SELECT processo_id FROM registro_de_acesso").fetchall()} == {compra}
    assert "Maria" not in str(banco.execute("SELECT string_agg(to_jsonb(r)::text, ' ') AS t FROM registro_de_acesso r").fetchone()["t"])


def test_a_resposta_de_fora_do_setor_diz_de_quem_ela_e(banco, site, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "aprovacoes")
    for por in ("juridico", "autoridade"):
        campos = {"processo": str(compra), "por": por, "resposta": {"juridico": "favoravel", "autoridade": "autorizada"}[por], "dia": f"{int(db.agora_iso()[8:10]):02d}/{db.agora_iso()[5:7]}/{db.agora_iso()[:4]}", "numero": "1/2026", "texto_da_liberacao": "Opino pela legalidade da disputa."}
        assert site.abre("central", "/liberacoes", campos=campos)["statusCode"] == 303
    assert [f for _, f in _frases(banco)] == ["Aprovou: As três liberações (parecer do Jurídico)", "Aprovou: As três liberações (autorização da autoridade)"]


def test_todo_nome_de_documento_etapa_e_acao_cabe_no_registro_e_vira_texto():
    assert set(registro.DE_FORA_DO_SETOR) == set(tela_da_compra.AS_APROVACOES) and set(registro.PASSOS_DA_COMPRA) == set(tela_da_compra.O_QUE_FOI_FEITO)
    assert {t.replace("_", "-") for t in etapas.NOMES_DOS_DOCUMENTOS} | set(etapas.ORDEM) == set(registro.DETALHES)
    assert all(isinstance(nome, str) for nome in registro.DETALHES.values())
    for pagina, acoes in registro.ACOES.items():
        for acao, nome in acoes.items():
            for detalhe in (acao, *(f"{acao}-{d}" for d in registro.DETALHES)):
                assert registro.DETALHE.match(detalhe) and tela_dos_acessos.frase({"o_que": "mudou", "pagina": pagina, "detalhe": detalhe}, {}).startswith(nome), detalhe


def test_os_dados_inventados_da_prova_das_telas_entram_e_todo_acesso_deles_vira_texto(banco_url):
    from contato import db
    from contato.lambdas import compras_banco
    from scripts.prova_das_telas import casa
    con = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA)
    numeros = casa._semear(con)
    lido = compras_banco.executar(con, "registro_de_acesso.ler", {"usuario_id": con.execute("SELECT id FROM usuario WHERE email = 'central@prova.invalid'").fetchone()["id"]})
    assert numeros["processo"] and lido["total"] == 60 and all("None" not in tela_dos_acessos.frase(l, {3: "Rosa Lima"}) for l in lido["linhas"])
    con.close()
