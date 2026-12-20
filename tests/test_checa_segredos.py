"""O checador de segredo literal em arquivo de configuração (scripts/checa_segredos.py), que o job segredos da CI roda.

Entrada: arquivos montados em pasta temporária, com valores FALSOS que nascem por concatenação, para que nem o grep da
CI nem o próprio checador os achem neste arquivo.
O que se confere: a senha escrita no lugar do nome da variável em [segredos] reprova, a senha literal com espaço em
volta do sinal reprova no TOML, no Terraform, no YAML e no shell, o nome de variável e a referência passam, nenhuma
saída mostra o valor, e o repositório inteiro passa.
"""
import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))
import checa_segredos as checa  # noqa: E402

# Uma senha falsa com a forma de uma de verdade: 25 caracteres de letra e número, como as que o Terraform sorteia.
FALSA = "Zq8" + "kP3" * 7 + "w"
CI = RAIZ / ".github" / "workflows" / "ci.yml"


def _escreve(raiz: Path, caminho: str, texto: str) -> str:
    arquivo = raiz / caminho
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    arquivo.write_text(texto, encoding="utf-8")
    return caminho


def test_senha_no_lugar_do_nome_da_variavel_em_segredos_reprova_sem_mostrar_o_valor(tmp_path, capsys):
    texto = (
        'instancia = "compras"\n\n[segredos]\n'
        'banco_url = "CONTATO_COMPRAS_BANCO_URL"\n'
        'app_senha = "' + FALSA + '"   # a senha do usuário restrito\n'
    )
    caminho = _escreve(tmp_path, "instancias/compras.toml", texto)

    assert checa.main([caminho], raiz=tmp_path) == 1
    saida = capsys.readouterr().out
    assert "instancias/compras.toml:5: [segredos].app_senha" in saida
    assert FALSA not in saida and FALSA[:6] not in saida


def test_nome_de_variavel_em_segredos_passa(tmp_path, capsys):
    texto = (
        '[segredos]\nbanco_url = "CONTATO_COMPRAS_BANCO_URL"   # comentário\n'
        'app_senha = "CONTATO_COMPRAS_APP_SENHA"\n'
    )
    caminho = _escreve(tmp_path, "instancias/compras.toml", texto)
    assert checa.main([caminho], raiz=tmp_path) == 0
    assert "nenhum segredo literal" in capsys.readouterr().out


def test_valor_que_nao_e_texto_em_segredos_tambem_reprova(tmp_path):
    caminho = _escreve(tmp_path, "instancias/x.toml", "[segredos]\nporta = 5432\n")
    assert [a[2] for a in checa.verificar(caminho, (tmp_path / caminho).read_text())] == ["[segredos].porta"]


def test_senha_literal_com_espaco_reprova_em_toml_terraform_yaml_e_shell():
    casos = {
        "infra/x.toml": 'app_senha = "' + FALSA + '"\n',
        "carga_mapa/terraform/x.tf": '  password = "' + FALSA + '"\n',
        ".github/workflows/x.yml": "      api_key: " + FALSA + "\n",
        "scripts/aws/x.sh": "export DB_PASS" + "WORD=" + FALSA + "\n",
        "instancias/x.json": '{"senha": "' + FALSA + '"}\n',
    }
    for caminho, texto in casos.items():
        achados = checa.verificar(caminho, texto)
        assert len(achados) == 1, caminho
        assert FALSA not in " ".join(str(campo) for campo in achados[0])


def test_referencia_nome_de_variavel_e_codigo_passam():
    casos = {
        "carga_mapa/terraform/x.tf": (
            "  password = random_password.dono_compras_piloto.result\n"
            '  CONTATO_COMPRAS_APP_SENHA = "${var.senha_do_app}"\n'
            '  senha_parametro = "/contato/compras/app_senha"\n'
            '  secret_arn = "arn:aws:ssm:us-east-1:000000000000:parameter/contato/x"\n'
        ),
        ".github/workflows/x.yml": "      claude_code_oauth_token: ${{ secrets.CLAUDE_CODE_OAUTH_TOKEN }}\n",
        "scripts/aws/x.sh": 'SENHA="$CONTATO_SENHA"\nsenha = partes.password\nTOKEN=$(cat arquivo)\n',
        "instancias/x.toml": 'secretaria = "Secretaria Municipal de Saude"\nsenha = "curta"\n',
    }
    for caminho, texto in casos.items():
        assert checa.verificar(caminho, texto) == [], caminho


def test_codigo_python_e_pasta_de_testes_ficam_de_fora():
    """O Python é coberto pelo grep da CI (URL com senha, chave da Anthropic), e os testes guardam valores falsos."""
    assert checa.verificar("contato/x.py", 'SENHA = "' + FALSA + '"\n') == []
    assert checa.verificar("tests/dados/x.toml", 'senha = "' + FALSA + '"\n') == []


def test_o_arquivo_de_exemplo_permitido_so_tem_usuario_ficticio():
    """O único arquivo de PERMITIDOS passa porque os usuários dele são fictícios. Se um dia ele ganhar e-mail de verdade,
    a permissão deixa de valer e este teste reprova."""
    for caminho, _chave in checa.PERMITIDOS:
        dados = json.loads((RAIZ / caminho).read_text(encoding="utf-8"))
        emails = [usuario["email"] for usuario in dados["usuarios"]]
        assert emails and all(email.endswith(".invalid") for email in emails)


def test_nenhum_arquivo_versionado_tem_segredo_literal(capsys):
    assert checa.main([]) == 0, capsys.readouterr().out


def test_a_ci_roda_o_checador_e_o_grep_nao_mostra_o_trecho():
    ci = CI.read_text(encoding="utf-8")
    assert "python3 scripts/checa_segredos.py" in ci
    assert "| cut -d: -f1,2" in ci


def test_o_compras_toml_do_repositorio_reprova_se_a_senha_ocupar_o_lugar_do_nome(tmp_path):
    """O caso de 19/12/2026: o instancias/compras.toml de verdade passa, e a mesma linha com uma senha no lugar do nome
    da variável reprova na linha certa."""
    original = (RAIZ / "instancias" / "compras.toml").read_text(encoding="utf-8")
    assert checa.verificar("instancias/compras.toml", original) == []
    linhas = original.splitlines(keepends=True)
    numero = next(i for i, linha in enumerate(linhas, 1) if linha.startswith("app_senha"))
    linhas[numero - 1] = linhas[numero - 1].replace("CONTATO_COMPRAS_APP_SENHA", FALSA)
    achados = checa.verificar("instancias/compras.toml", "".join(linhas))
    assert [(a[1], a[2]) for a in achados] == [(numero, "[segredos].app_senha")]
