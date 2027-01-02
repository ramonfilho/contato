"""Os lembretes do que é feito fora do sistema (Decisão 277) e o botão das exigências da compra inteira (Decisão 270), 27/12/2026."""
from __future__ import annotations

from contato import exigencias_da_compra as base
from contato import exigencias_da_compra_inteira as inteira
from contato import passos_de_fora
from tests.test_baixar_e_avisos_pela_tela import uma_conexao  # noqa: F401
from tests.test_compra_em_andamento import abrir, ate, banco, certo, piloto, quem  # noqa: F401
from tests.test_documento_em_pdf import compra, parte
from tests.test_tela_da_compra import com_o_exemplo, site  # noqa: F401


def falam(c: dict) -> list[str]:
    return [p["norma"].split(",")[0] for p in passos_de_fora.lembretes(c)]


def test_a_compra_comum_nao_tem_lembrete_e_os_dois_so_aparecem_quando_ela_precisa():
    """A consulta às intenções de registro de preços deixou de ser lembrete: o sistema a faz (tests/test_intencoes_de_registro.py)."""
    c = compra()
    assert falam(c) == []
    assert falam({**c, "de_informatica": True}) == ["decreto 1.379/2024"]
    assert falam({**c, "pedido": {"linha_do_plano": {"fora_do_plano": True}}}) == ["decreto 1.316/2024"]
    assert falam({**c, "pedido": {"linha_do_plano": {"no_plano": True}}}) == [] == falam({**c, "pedido": None})


def test_so_aparece_a_exigencia_que_esta_escrita_e_sem_dado_faltando():
    estudo = {"documento": {"estado": "pronto"}, "partes": [parte(8, "ADEQUAÇÃO ORÇAMENTÁRIA", "A despesa sai da dotação [FALTA: a dotação]."), parte(11, "ALINHAMENTO COM O PLANO ANUAL", "Está na linha 214."),
                                                            parte(14, "MAPA DE RISCOS", "Os riscos são estes.")]}
    achadas = inteira.aplicadas({"estudo_tecnico": estudo, "edital": None})
    assert [(x["norma"], x["onde"]) for x in achadas] == [("Lei 14.133/2021, art. 18, X", "Estudo técnico, parte 14")]
    estudo["partes"][0]["texto"] = "A despesa sai da dotação 1211."
    assert len(inteira.aplicadas({"estudo_tecnico": estudo})) == 2
    assert inteira.aplicadas({"estudo_tecnico": {**estudo, "documento": {"estado": "escrevendo"}}}) == [] == inteira.aplicadas({})


def test_o_texto_de_cada_exigencia_e_o_da_base():
    da_base = {e["chave"]: e for e in (*base.carregar(), *base.carregar_decisoes())}
    for chave, texto, norma, _ in inteira.LISTA:
        assert da_base[chave]["documento"] == "processo" and da_base[chave]["exigencia"] == texto and str(da_base[chave]["numero"]) in norma.replace(".", ""), chave


def test_a_pagina_da_compra_lembra_e_abre_as_exigencias_no_botao(site, quem):  # noqa: F811
    nova = abrir(quem["saude"])
    pagina = site.pagina("saude", "/compra", f"processo={nova}")
    assert "Lembretes do que é feito fora do sistema" not in pagina and "Secretaria de Tecnologia" not in pagina and "comprasnet.gov.br" not in pagina
    assert "Ver as exigências da lei já aplicadas" not in pagina            # nenhum documento escrito ainda
    ate(quem["saude"], quem["central"], nova, "aprovacoes")
    pagina = site.pagina("saude", "/compra", f"processo={nova}")
    assert "Lembretes do que é feito fora do sistema" not in pagina and "exigencias=1#h-exigencias" in pagina and "Exigências da lei aplicadas" not in pagina
    aberta = site.pagina("saude", "/compra", f"processo={nova}&exigencias=1")
    assert "Exigências da lei aplicadas na compra inteira" in aberta and ">Fechar</a>" in aberta


def test_o_item_de_informatica_do_catalogo_pede_o_parecer_da_tecnologia(site, quem, banco):  # noqa: F811
    """O grupo do item sai do catálogo federal, lido com o usuário do ar (tests/usuario_do_ar.py)."""
    banco.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) "
                  "VALUES ('material', 3001, 'MICROCOMPUTADOR', 70, 'INFORMÁTICA - EQUIPAMENTOS, PEÇAS, ACESSÓRIOS E SUPRIMENTOS DE TIC', 'ativo', '2026-12-20')")
    for codigo, texto, pede in ((3001, "microcomputador", True), (1001, "papel sulfite A4", False)):
        nova = certo("pedido.abrir", usuario_id=quem["saude"], secretaria="saude", itens=[{"tipo": "material", "codigo": codigo, "quantidade": "2", "texto": texto, "unidade": "unidade", "escolha": {"por": "pessoa", "para": texto}}])["id"]
        assert ("Peça o parecer da Secretaria de Tecnologia da Informação" in site.pagina("saude", "/compra", f"processo={nova}")) is pede, texto
