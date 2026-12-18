"""O comando scripts/compras_cria_usuario.py: avisa as regras antes de perguntar, repete só o campo recusado e nunca cria usuário de
verdade nos testes (a chamada à AWS é trocada por uma função falsa)."""
import importlib.util
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SENHA = "uma-senha-longa-123"


def _script():
    espec = importlib.util.spec_from_file_location("compras_cria_usuario", RAIZ / "scripts" / "compras_cria_usuario.py")
    modulo = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(modulo)
    return modulo


def test_o_help_diz_todas_as_regras_do_cadastro():
    saida = subprocess.run([sys.executable, str(RAIZ / "scripts" / "compras_cria_usuario.py"), "--help"], capture_output=True, text=True, timeout=20)
    assert saida.returncode == 0
    for regra in ("mínimo de 10 caracteres", "não aparece enquanto você digita", "minúsculas", "central (vê todas as secretarias", "slug", "--custo",
                  "--redefinir", "de 1 a 120 caracteres", "O papel central não leva secretaria."):
        assert regra in " ".join(saida.stdout.split()), regra


def test_as_regras_do_script_sao_as_do_codigo_do_cadastro():
    from contato import acesso_do_piloto as acesso
    script = _script()
    assert script.SENHA_MINIMA == acesso.TAMANHO_MINIMO_DA_SENHA and script.PAPEIS == acesso.PAPEIS
    assert script.PADRAO_EMAIL.pattern == acesso.PADRAO_EMAIL.pattern and script.PADRAO_SLUG.pattern == acesso.PADRAO_SLUG.pattern


def test_o_aviso_vem_antes_da_primeira_pergunta_e_so_a_senha_e_pedida_de_novo(monkeypatch, capsys):
    script = _script()
    ordem = []
    respostas = iter(["ramon@bring-data.com", "Ramon", "central", ""])  # e-mail, nome, papel, secretaria (vazia)
    monkeypatch.setattr("builtins.input", lambda rotulo: (ordem.append(("pergunta", rotulo)), next(respostas))[1])
    senhas = iter(["curta", SENHA, "outra-senha-diferente", SENHA, SENHA])  # curta, diferentes, depois certa duas vezes
    monkeypatch.setattr(script.getpass, "getpass", lambda rotulo: (ordem.append(("senha", rotulo)), next(senhas))[1])
    enviados = []
    monkeypatch.setattr(script, "chamar", lambda evento, perfil: (enviados.append(evento),
                        {"ok": True, "resultado": {"papel": "central", "redefinido": False, "ve_custo": True}})[1])
    assert script.main(["--perfil", "p", "--custo"]) == 0
    saida = capsys.readouterr()
    assert "mínimo de 10 caracteres, não aparece enquanto você digita" in saida.out
    assert saida.out.index("mínimo de 10 caracteres") < saida.out.index("custo de IA")
    perguntas = [r for tipo, r in ordem if tipo == "pergunta"]
    assert perguntas == ["e-mail: ", "nome: ", "papel (central ou secretaria): ", "slug da secretaria (vazio para central): "]  # nada repetido
    assert "pelo menos 10 caracteres" in saida.err and "as duas senhas diferem" in saida.err
    assert len(enviados) == 1 and enviados[0]["senha"] == SENHA and enviados[0]["ve_custo"] is True and enviados[0]["email"] == "ramon@bring-data.com"
    assert SENHA not in saida.out and SENHA not in saida.err


def test_campo_recusado_e_perguntado_de_novo_sem_perder_os_outros(monkeypatch, capsys):
    script = _script()
    respostas = iter(["Ramon@sem-ponto", "Ramon@Bring-Data.com", "", "Ramon", "gerente", "central", "saude", "", ])
    perguntas = []
    monkeypatch.setattr("builtins.input", lambda rotulo: (perguntas.append(rotulo), next(respostas))[1])
    monkeypatch.setattr(script.getpass, "getpass", lambda rotulo: SENHA)
    enviados = []
    monkeypatch.setattr(script, "chamar", lambda e, p: (enviados.append(e), {"ok": True, "resultado": {"papel": "central", "redefinido": False}})[1])
    assert script.main(["--perfil", "p"]) == 0
    assert perguntas.count("e-mail: ") == 2 and perguntas.count("nome: ") == 2 and perguntas.count("papel (central ou secretaria): ") == 2
    assert perguntas.count("slug da secretaria (vazio para central): ") == 2
    assert enviados[0]["email"] == "ramon@bring-data.com" and "secretaria" not in enviados[0] and "ve_custo" not in enviados[0]
    assert "e-mail fora do formato" in capsys.readouterr().err


def test_custo_so_com_papel_central_e_senha_recusada_pela_funcao_pede_so_a_senha(monkeypatch, capsys):
    script = _script()
    respostas = iter(["a@teste.invalid", "A", "secretaria"])
    monkeypatch.setattr("builtins.input", lambda rotulo: next(respostas))
    monkeypatch.setattr(script, "chamar", lambda e, p: (_ for _ in ()).throw(AssertionError("nao chama a nuvem")))
    try:
        script.main(["--perfil", "p", "--custo"])
        assert False
    except SystemExit as erro:
        assert "central" in str(erro)
    # a função da nuvem recusa a senha uma vez: o comando pede só a senha e manda de novo
    respostas = iter(["a@teste.invalid", "A", "central", ""])
    monkeypatch.setattr("builtins.input", lambda rotulo: next(respostas))
    senhas = iter([SENHA, SENHA, "segunda-senha-valida", "segunda-senha-valida"])
    monkeypatch.setattr(script.getpass, "getpass", lambda rotulo: next(senhas))
    respostas_da_nuvem = iter([{"ok": False, "erro": "a senha precisa ter pelo menos 10 caracteres"},
                               {"ok": True, "resultado": {"papel": "central", "redefinido": False}}])
    enviados = []
    monkeypatch.setattr(script, "chamar", lambda e, p: (enviados.append(e["senha"]), next(respostas_da_nuvem))[1])
    assert script.main(["--perfil", "p"]) == 0
    assert enviados == [SENHA, "segunda-senha-valida"]
