"""A escolha dos testes de navegador do rascunho e a divisão da bateria inteira (scripts/testes_de_navegador.py)."""
from scripts import testes_de_navegador as nav


def test_nenhum_teste_se_perde_nem_repete_na_divisao():
    nomes = [f"{a}::t{i}" for a in nav.todos() for i in range(25)]
    onde = nav.divide(nomes, 6)
    assert sorted(onde) == sorted(nomes) and set(onde.values()) == set(range(6))
    tempo = [sum(nav.PESO.get(n.split("::")[0], 3) for n in nomes if onde[n] == p) for p in range(6)]
    assert max(tempo) - min(tempo) <= 45


def test_a_tela_mudada_traz_os_testes_dela_e_a_comum_traz_todos():
    assert nav.escolhe(["contato/precos_no_banco.py", "README.md"]) == [nav.FIXO]
    assert nav.T("compra") in nav.escolhe(["contato/tela_da_compra.py"]) and nav.escolhe(["contato/tela_da_compra.py"]) != nav.todos()
    for comum in ("contato/tela_visual.py", "contato/tela_do_piloto.py", "contato/tela_estatica/tela.js", "contato/tela_que_ainda_nao_existe.py"):
        assert nav.escolhe([comum]) == nav.todos()


def test_os_arquivos_citados_existem():
    for testes in nav.TELAS.values():
        assert set(testes) <= set(nav.todos())
    nome, caso = nav.FIXO.split("::")
    assert "def " + caso.split("[")[0] + "(" in (nav.RAIZ / nome).read_text(encoding="utf-8")
