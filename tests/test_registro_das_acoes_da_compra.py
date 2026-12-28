"""O registro de acesso diz o que cada pessoa fez dentro da compra (rascunhos 435 e 436): cada botão da página da compra vira uma frase que se lê sozinha."""
from contato import baixar_documentos, documento_em_pdf, tela_da_compra, tela_dos_acessos
from contato import registro_de_acesso as registro
from contato import etapas_da_compra as etapas
from tests.test_compra_em_andamento import abrir, ate, banco, piloto, quem  # noqa: F401
from tests.test_tela_da_compra import com_o_exemplo, site  # noqa: F401
from tests.test_telas_das_liberacoes import liberar_pela_tela


def _frases(banco):  # noqa: F811
    return [(l["usuario_id"], tela_dos_acessos.frase(dict(l), {})) for l in banco.execute("SELECT o_que, pagina, detalhe, resposta, usuario_id FROM registro_de_acesso ORDER BY id").fetchall()]


def test_cada_botao_da_compra_vira_uma_frase_com_o_documento(banco, site, quem, com_o_exemplo):  # noqa: F811
    compra = abrir(quem["saude"])
    faz = lambda pessoa, rota, **campos: site.abre(pessoa, rota, campos={"processo": str(compra), **campos})["statusCode"]  # noqa: E731
    assert faz("saude", "/compra", acao="anotar", etapa="pedido", processo_no_sei="2026.0001-2") == 303
    assert faz("saude", "/compras-parecidas", acao="sem_modelo") == 303
    assert faz("saude", "/documento", acao="escrever", tipo="estudo_tecnico") == 303
    assert faz("saude", "/documento", acao="corrigir", tipo="estudo_tecnico", ordem="1", sobre="0", texto_da_parte="Um texto corrigido à mão, com um nome: Maria da Silva.") in (303, 400)
    assert faz("saude", "/documento", acao="enviou", tipo="estudo_tecnico", etapa="estudo-tecnico", por="secretaria") == 303
    assert faz("central", "/compra", acao="devolveu", etapa="estudo-tecnico", por="compras", motivo="") == 400
    assert faz("central", "/compra", acao="aprovou", etapa="estudo-tecnico", por="compras") == 303
    assert faz("central", "/compra", acao="aprovou", etapa="estudo-tecnico", por="compras") == 303      # a mesma aprovação de novo: a compra já tinha andado
    frases = _frases(banco)
    saude, central = quem["saude"], quem["central"]
    esperadas = [(saude, "Anotou o responsável, o prazo ou o número do SEI (Pedido)"), (saude, "Escolheu escrever sem modelo"),
                 (saude, "Mandou escrever o documento (Estudo técnico)"), (saude, "Enviou: Documento da compra (Estudo técnico)"),
                 (central, "Pediu e o sistema recusou: Página da compra (Estudo técnico)"), (central, "Aprovou: Página da compra (Estudo técnico)"),
                 (central, "Pediu e o sistema recusou: Página da compra (Estudo técnico), porque a compra já tinha andado")]
    assert [f for f in frases if f in esperadas] == esperadas, frases
    assert {l["processo_id"] for l in banco.execute("SELECT processo_id FROM registro_de_acesso").fetchall()} == {compra}
    assert "Maria" not in str(banco.execute("SELECT string_agg(to_jsonb(r)::text, ' ') AS t FROM registro_de_acesso r").fetchone()["t"])


def test_a_resposta_de_fora_do_setor_diz_de_quem_ela_e(banco, site, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "aprovacoes")
    for por, resposta, falta, papel in (("juridico", "favoravel", {"texto_da_liberacao": ""}, {"texto_da_liberacao": "Pela legalidade."}), ("autoridade", "autorizada", {"dia": ""}, {"numero": "31/2026"})):
        # pela página da compra ela não entra, porque ali falta o dia e o que veio no papel. Na página certa, sem o parecer ou sem o dia da autorização, também não
        recusa = site.abre("central", "/compra", campos={"processo": str(compra), "acao": "aprovou", "etapa": "aprovacoes", "por": por})
        assert recusa["statusCode"] == 400 and "Nada foi gravado" in recusa["body"]
        assert liberar_pela_tela(site, compra, por, resposta, **falta)["statusCode"] == 400
        assert liberar_pela_tela(site, compra, por, resposta, **papel)["statusCode"] == 303
    assert [f for _, f in _frases(banco) if f.startswith("Aprovou")] == ["Aprovou: As três liberações (parecer do Jurídico)", "Aprovou: As três liberações (autorização da autoridade)"]
    assert banco.execute("SELECT count(*) AS n FROM andamento_da_compra WHERE etapa = 'aprovacoes' AND por <> 'compras' AND (dia IS NULL OR resposta IS NULL)").fetchone()["n"] == 0


def test_todo_nome_de_documento_etapa_e_acao_cabe_no_registro_e_vira_texto():
    assert set(registro.DE_FORA_DO_SETOR) == set(tela_da_compra.AS_APROVACOES) and set(registro.PASSOS_DA_COMPRA) == set(tela_da_compra.O_QUE_FOI_FEITO)
    de_baixar = {baixar_documentos.TODOS, *documento_em_pdf.NA_ORDEM}
    assert {t.replace("_", "-") for t in de_baixar | set(etapas.NOMES_DOS_DOCUMENTOS)} | set(etapas.ORDEM) == set(registro.DETALHES)
    assert all(isinstance(nome, str) for nome in registro.DETALHES.values())
    for pagina, acoes in registro.ACOES.items():
        for acao, nome in acoes.items():
            for detalhe in (acao, *(f"{acao}-{d}" for d in registro.DETALHES)):
                assert registro.DETALHE.match(detalhe) and tela_dos_acessos.frase({"o_que": "mudou", "pagina": pagina, "detalhe": detalhe}, {}).startswith(nome), detalhe


def test_os_dados_inventados_da_prova_das_telas_entram_e_todo_acesso_deles_vira_texto(banco_url):
    from contato import db
    from contato.lambdas import compras_banco
    from scripts.prova_das_telas import casa
    from tests import test_compra_em_andamento as andamento
    con, dos_testes = db.conectar("compras", banco_url, pasta_migracoes=compras_banco.PASTA), andamento.certo
    numeros = casa._semear(con)
    assert andamento.certo is dos_testes       # a semente devolve a função que ela troca, senão os testes seguintes do mesmo trabalhador usam esta conexão, que fecha aqui
    lido = compras_banco.executar(con, "registro_de_acesso.ler", {"usuario_id": con.execute("SELECT id FROM usuario WHERE email = 'central@prova.invalid'").fetchone()["id"]})
    assert numeros["processo"] and lido["total"] == 60 and all("None" not in tela_dos_acessos.frase(l, {3: "Rosa Lima"}) for l in lido["linhas"])
    con.close()
