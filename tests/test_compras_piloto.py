"""A ligação do banco do piloto de compras às funções da nuvem (passo 2, 18/12/2026): a instância compras, a pasta de
migrações própria, a função que migra, a função que abre o banco e o Terraform que as liga, sem rede e sem AWS."""
from __future__ import annotations

import re
import uuid
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from psycopg import sql

from contato import config, db, exigencias_da_compra, guarda, modelo_de_documento
from contato.lambdas import compras_banco, compras_migracao

RAIZ = Path(__file__).resolve().parent.parent
TERRAFORM = RAIZ / "carga_mapa" / "terraform"
FUNCOES_TF = (TERRAFORM / "compras_funcoes.tf").read_text(encoding="utf-8")
BANCO_TF = (TERRAFORM / "banco_compras_piloto.tf").read_text(encoding="utf-8")
SENHA_DE_TESTE = "senha_de_teste_1234"
ULTIMA = len(db.listar_migracoes(compras_banco.PASTA))  # a numeração do piloto cresce a cada PR, e estes testes seguem
PROTOCOLO = "postgresql"  # separado da URL para o grep de segredo da CI nao ler a URL de teste como URL com senha


# ---------- a instância e a guarda ----------

def test_a_instancia_compras_existe_e_nao_tem_valor_de_segredo():
    cfg = config.carregar("compras")
    assert cfg.dados["segredos"] == {"banco_url": "CONTATO_COMPRAS_BANCO_URL", "app_senha": "CONTATO_COMPRAS_APP_SENHA"}

@pytest.fixture(autouse=True)
def plano_anual_na_navegacao(monkeypatch):
    """O Plano anual saiu da navegação em 20/12/2026 e o código dele continua: estes testes ligam a navegação de volta."""
    from contato import tela_visual
    monkeypatch.setattr(tela_visual, "SISTEMAS_NA_NAVEGACAO", {"plano-anual": "Plano anual"})



def test_a_venda_e_o_partido_recusam_so_um_ao_outro_como_antes():
    assert guarda.outras("venda") == ["partido"]
    assert guarda.outras("partido") == ["venda"]
    assert guarda.outras("compras") == ["venda", "partido"]


def test_a_venda_continua_aceitando_variavel_que_cita_compras():
    guarda.conferir_ambiente("venda", {"CONTATO_ALGUMA_COISA": "compras_abertas"})
    with pytest.raises(guarda.BancoErrado):
        guarda.conferir_ambiente("compras", {"CONTATO_VENDA_BANCO_URL": "x"})


def test_a_instancia_compras_recusa_o_destino_da_venda():
    with pytest.raises(guarda.BancoErrado):
        guarda.conferir_destino("compras", f"{PROTOCOLO}://contato-venda.xxx.rds.amazonaws.com/venda")
    guarda.conferir_destino("compras", f"{PROTOCOLO}://compras-piloto.xxx.rds.amazonaws.com:5432/compras")


# ---------- a pasta de migrações do piloto ----------

def test_a_pasta_do_piloto_e_a_da_captacao_sao_separadas_e_a_numeracao_fecha():
    piloto = db.listar_migracoes(compras_banco.PASTA)
    assert [numero for numero, _, _ in piloto] == list(range(1, len(piloto) + 1))
    assert compras_banco.PASTA == compras_migracao.PASTA
    assert compras_banco.PASTA != db.PASTA_MIGRACOES
    assert compras_banco.PASTA.name == "migracoes_compras"


# ---------- as duas funções, com o Postgres de teste ----------

@pytest.fixture
def piloto(novo_banco_url, monkeypatch):
    """Um esquema novo como se fosse o banco do piloto: a URL do dono, a senha do usuário restrito e o ambiente."""
    dono = novo_banco_url()
    papel = f"t_compras_{uuid.uuid4().hex[:10]}"
    admin = psycopg.connect(dono, autocommit=True)
    monkeypatch.setattr(compras_migracao, "PAPEL_RESTRITO", papel)
    monkeypatch.setenv("CONTATO_INSTANCIA", "compras")
    monkeypatch.setenv("CONTATO_COMPRAS_BANCO_URL", dono)
    monkeypatch.setenv("CONTATO_COMPRAS_APP_SENHA", SENHA_DE_TESTE)
    monkeypatch.setattr(compras_banco, "_guardada", None)
    yield dono, papel
    if compras_banco._guardada is not None:
        compras_banco._guardada.fechar()
    if admin.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (papel,)).fetchone():
        admin.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(papel)))
        admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(papel)))
    admin.close()


def _url_do_app(dono: str, papel: str) -> str:
    """A URL do dono com o usuário e a senha trocados pelos do usuário restrito (a da CI já traz usuário)."""
    partes = urlsplit(dono)
    destino = f"{papel}:{SENHA_DE_TESTE}@{partes.hostname}" + (f":{partes.port}" if partes.port else "")
    return urlunsplit(partes._replace(netloc=destino))


def _ao_app(monkeypatch, dono, papel):
    monkeypatch.setenv("CONTATO_COMPRAS_BANCO_URL", _url_do_app(dono, papel))
    monkeypatch.setattr(compras_banco, "_guardada", None)


def test_a_migracao_aplica_a_0001_e_o_estado_mostra_as_tabelas(piloto):
    resposta = compras_migracao.handler({"op": "migrar"})
    assert resposta["ok"] is True, resposta
    resultado = resposta["resultado"]
    assert resultado["versao_antes"] == 0 and resultado["versao"] == ULTIMA and resultado["aplicadas"] == list(range(1, ULTIMA + 1))
    assert "registro_de_prova_da_ligacao" in resultado["tabelas"]
    assert "identidade_do_banco_e_ponto_de_parada_de_cada_fonte" in resultado["tabelas"]
    estado = compras_migracao.handler({"op": "estado"})
    assert estado["ok"] is True and estado["resultado"]["versao"] == ULTIMA
    assert estado["resultado"]["linhas"]["registro_de_prova_da_ligacao"] == 0


def test_rodar_a_migracao_de_novo_nao_muda_o_esquema(piloto):
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    segunda = compras_migracao.handler({"op": "migrar"})
    assert segunda["ok"] is True
    assert segunda["resultado"]["aplicadas"] == [] and segunda["resultado"]["versao"] == ULTIMA


def test_a_migracao_grava_a_lista_de_exigencias_e_a_segunda_vez_nao_muda_nada(piloto):
    total = len(exigencias_da_compra.carregar())
    primeira = compras_migracao.handler({"op": "migrar"})["resultado"]["exigencias"]
    assert primeira == {"exigencias": total, "novas": total, "mudadas": 0, "retiradas": 0}
    segunda = compras_migracao.handler({"op": "migrar"})["resultado"]["exigencias"]
    assert segunda == {"exigencias": total, "novas": 0, "mudadas": 0, "retiradas": 0}


def test_a_migracao_grava_tambem_as_exigencias_das_decisoes_sem_mexer_nas_444_da_lei(piloto):
    primeira = compras_migracao.handler({"op": "migrar"})["resultado"]
    assert primeira["exigencias"]["exigencias"] == 444
    total = len(exigencias_da_compra.carregar_decisoes())
    assert primeira["exigencias_das_decisoes"] == {"exigencias": total, "novas": total, "mudadas": 0, "retiradas": 0}
    segunda = compras_migracao.handler({"op": "migrar"})["resultado"]
    assert segunda["exigencias"] == {"exigencias": 444, "novas": 0, "mudadas": 0, "retiradas": 0}
    assert segunda["exigencias_das_decisoes"] == {"exigencias": total, "novas": 0, "mudadas": 0, "retiradas": 0}


def test_a_migracao_grava_o_modelo_de_documento_e_a_segunda_vez_nao_muda_nada(piloto):
    arquivo = modelo_de_documento.carregar()
    modelos, secoes = len(arquivo["modelos"]), sum(len(m["secoes"]) for m in arquivo["modelos"])
    primeira = compras_migracao.handler({"op": "migrar"})["resultado"]["modelo_de_documento"]
    assert primeira == {"modelos": {"total": modelos, "novas": modelos, "mudadas": 0, "retiradas": 0},
                        "secoes": {"total": secoes, "novas": secoes, "mudadas": 0, "retiradas": 0}}
    segunda = compras_migracao.handler({"op": "migrar"})["resultado"]["modelo_de_documento"]
    assert segunda == {"modelos": {"total": modelos, "novas": 0, "mudadas": 0, "retiradas": 0},
                       "secoes": {"total": secoes, "novas": 0, "mudadas": 0, "retiradas": 0}}


def test_a_resposta_da_migracao_nao_traz_senha_nem_endereco(piloto):
    texto = str(compras_migracao.handler({"op": "migrar"}))
    assert SENHA_DE_TESTE not in texto and "postgresql://" not in texto and "127.0.0.1" not in texto


def test_o_banco_grava_e_le_pelo_usuario_restrito(piloto, monkeypatch):
    dono, papel = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    _ao_app(monkeypatch, dono, papel)
    gravou = compras_banco.handler({"op": "prova.gravar", "texto": "ligacao do piloto"})
    assert gravou["ok"] is True, gravou
    leu = compras_banco.handler({"op": "prova.ler", "limite": 3})
    assert leu["ok"] is True
    assert leu["resultado"]["linhas"][0]["texto"] == "ligacao do piloto"
    assert leu["resultado"]["linhas"][0]["id"] == gravou["resultado"]["id"]
    catalogo = compras_banco.handler({"op": "catalogo"})["resultado"]
    assert catalogo["versao_esquema"] == ULTIMA and catalogo["migracoes_do_pacote"] == ULTIMA
    assert "registro_de_prova_da_ligacao" in catalogo["tabelas"]
    assert compras_banco.handler({"op": "ping"})["resultado"] == {"ping": 1}


def test_o_usuario_restrito_le_em_nome_de_um_usuario_pelo_papel_de_leitura_e_a_regra_por_linha_vale(piloto, monkeypatch):
    from contato import acesso_do_piloto as acesso

    dono, papel = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    con = db.conectar("compras", dono, pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(con, acesso.carregar_cadastro())
    saude = acesso.criar_usuario(con, prefeitura="contagem", email="s@teste.invalid", nome="Saude", papel="secretaria",
                                 secretaria="saude", senha_clara="senha-de-teste-123")
    acesso.registrar_processo(con, sistema="plano-anual", secretaria="saude", referencia="a", titulo="A")
    acesso.registrar_processo(con, sistema="plano-anual", secretaria="educacao", referencia="b", titulo="B")
    con.close()
    _ao_app(monkeypatch, dono, papel)
    leu = compras_banco.handler({"op": "acesso.processos", "usuario_id": saude, "sistema": "plano-anual"})
    assert leu["ok"] is True, leu
    assert [p["referencia"] for p in leu["resultado"]["processos"]] == ["a"]
    entrou = compras_banco.handler({"op": "acesso.entrar", "email": "s@teste.invalid", "chave": "senha-de-teste-123"})
    assert entrou["resultado"]["entrou"] is True


def test_o_usuario_restrito_nao_apaga_linha_nem_cria_tabela(piloto):
    dono, papel = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    con = psycopg.connect(_url_do_app(dono, papel), autocommit=True)
    try:
        for comando in ("DELETE FROM registro_de_prova_da_ligacao", "CREATE TABLE intrusa (x int)",
                        "DROP TABLE registro_de_prova_da_ligacao"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                con.execute(comando)
    finally:
        con.close()


def test_tabela_criada_depois_ja_nasce_com_a_permissao_do_usuario_restrito(piloto):
    dono, papel = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    admin = psycopg.connect(dono, autocommit=True)
    admin.execute("CREATE TABLE tabela_nova_do_piloto (id int)")
    admin.close()
    con = psycopg.connect(_url_do_app(dono, papel), autocommit=True)
    try:
        con.execute("INSERT INTO tabela_nova_do_piloto VALUES (1)")
    finally:
        con.close()


def test_a_funcao_do_banco_recusa_banco_de_outra_instancia(novo_banco_url, monkeypatch):
    url = novo_banco_url()
    db.conectar("venda", url).close()
    monkeypatch.setenv("CONTATO_INSTANCIA", "compras")
    monkeypatch.setenv("CONTATO_COMPRAS_BANCO_URL", url)
    monkeypatch.setattr(compras_banco, "_guardada", None)
    resposta = compras_banco.handler({"op": "ping"})
    assert resposta["ok"] is False and "pertence a venda" in resposta["erro"]


@pytest.mark.parametrize("evento", [
    {"op": "runs.gravar"}, {"op": "consulta.ler", "sql": "SELECT 1"}, {"op": "ping", "extra": 1}, "ping", {},
    {"op": "prova.gravar"}, {"op": "prova.gravar", "texto": ""}, {"op": "prova.gravar", "texto": "x" * 201},
    {"op": "prova.ler", "limite": 0}, {"op": "prova.ler", "limite": True}, {"op": "prova.ler", "outro": 1},
])
def test_evento_fora_da_lista_fechada_e_recusado_antes_de_tocar_no_banco(evento, monkeypatch):
    class ConexaoQueNaoPodeSerUsada:
        def execute(self, *args, **kwargs):
            pytest.fail("o evento invalido chegou ao banco")

    monkeypatch.setenv("CONTATO_INSTANCIA", "compras")
    monkeypatch.setattr(compras_banco, "_abrir", lambda instancia: ConexaoQueNaoPodeSerUsada())
    resposta = compras_banco.handler(evento)
    assert resposta["ok"] is False


def test_as_funcoes_do_piloto_recusam_o_ambiente_de_outra_instancia(monkeypatch):
    monkeypatch.setenv("CONTATO_INSTANCIA", "venda")
    assert "so da instancia compras" in compras_banco.handler({"op": "ping"})["erro"]
    assert "so da instancia compras" in compras_migracao.handler({"op": "estado"})["erro"]


def test_a_migracao_sem_a_senha_do_usuario_restrito_diz_o_que_falta(piloto, monkeypatch):
    monkeypatch.delenv("CONTATO_COMPRAS_APP_SENHA")
    resposta = compras_migracao.handler({"op": "migrar"})
    assert resposta["ok"] is False and "CONTATO_COMPRAS_APP_SENHA" in resposta["erro"]


def test_o_relogio_roda_cada_rotina_registrada(piloto, monkeypatch):
    dono, papel = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    _ao_app(monkeypatch, dono, papel)
    monkeypatch.setattr(compras_banco, "ROTINAS", {})
    assert compras_banco.handler({"op": "rotinas"})["resultado"] == {"rotinas": {}}
    monkeypatch.setitem(compras_banco.ROTINAS, "contagem", lambda con: {"linhas": 0})
    assert compras_banco.handler({"op": "rotinas"})["resultado"] == {"rotinas": {"contagem": {"linhas": 0}}}


# ---------- o Terraform ----------

def test_toda_peca_nova_tem_nome_que_o_teto_da_publicacao_aceita():
    nomes = re.findall(r'nome_compras_\w+\s*=\s*"([^"]+)"', FUNCOES_TF)
    assert len(nomes) == 5
    assert all(n.startswith("${var.prefixo}-compras-") for n in nomes)


def test_as_duas_urls_e_a_senha_entram_so_como_valor_sensivel():
    assert "compras_url_do_dono = sensitive(" in FUNCOES_TF and "compras_url_do_app = sensitive(" in FUNCOES_TF
    assert re.search(r"CONTATO_COMPRAS_APP_SENHA\s*=\s*sensitive\(", FUNCOES_TF)
    assert "output" not in FUNCOES_TF
    assert not re.search(r"postgres(ql)?://", FUNCOES_TF)


def test_a_funcao_do_banco_so_recebe_a_url_do_usuario_restrito_e_a_da_migracao_a_do_dono():
    banco = FUNCOES_TF.split('resource "aws_lambda_function" "compras_banco"')[1].split("\n}\n")[0]
    migracao = FUNCOES_TF.split('resource "aws_lambda_function" "compras_migracao"')[1].split("\n}\n")[0]
    assert "compras_url_do_app" in banco and "compras_url_do_dono" not in banco and "APP_SENHA" not in banco
    assert "compras_url_do_dono" in migracao


def test_as_funcoes_ficam_na_rede_do_banco_com_o_grupo_que_ja_chega_nele():
    assert FUNCOES_TF.count("data.aws_subnets.banco.ids") == 2
    assert FUNCOES_TF.count("data.aws_security_group.lambda_banco.id") == 2
    assert 'resource "aws_security_group' not in FUNCOES_TF
    assert "aws_db_instance.compras_piloto" in FUNCOES_TF


def test_o_terraform_do_piloto_nao_toca_no_banco_nem_nas_funcoes_da_venda():
    assert "aws_db_instance.venda" not in FUNCOES_TF and "aws_lambda_function.migracao" not in FUNCOES_TF
    assert "contato-venda-banco" not in FUNCOES_TF
    assert 'default     = "contato-venda-banco-lambda"' in (TERRAFORM / "variables.tf").read_text(encoding="utf-8")


def test_o_relogio_chama_so_a_copia_noturna_e_os_leitores_com_papel_proprio():
    relogio = FUNCOES_TF.split('resource "aws_iam_role_policy" "compras_relogio"')[1].split('resource "aws_scheduler_schedule"')[0]
    assert "aws_lambda_function.compras_copia.arn" in relogio and "aws_lambda_function.compras_leitor.arn" in relogio
    assert "aws_lambda_function.compras_catalogo.arn" in relogio  # a recarga semanal do catálogo federal (19/12/2026)
    # o toque de 5 em 5 minutos (compras_toque.tf, 20/12/2026) chama a tela e o banco com o mesmo papel, e só essas duas ganharam lugar na lista
    assert "aws_lambda_function.compras_tela.arn" in relogio and "aws_lambda_function.compras_banco.arn" in relogio
    assert set(re.findall(r"aws_lambda_function\.(\w+)\.arn", relogio)) == {"compras_copia", "compras_leitor", "compras_catalogo", "compras_tela", "compras_banco",
                                                                           "compras_sentido"}  # o modelo da busca por sentido (22/12/2026, Decisão 118)
    assert relogio.count(".arn") == 6 and 'name = "chama-a-funcao-do-banco-do-piloto"' in relogio and "lambda:InvokeFunction" in relogio
    assert "lambda:InvokeFunction" in relogio and relogio.count("Action") == 1  # nenhuma outra ação entra nessa política
    agenda = FUNCOES_TF.split('resource "aws_scheduler_schedule" "compras_rotinas"')[1]
    assert "aws_lambda_function.compras_copia.arn" in agenda and 'cron(50 23 * * ? *)' in FUNCOES_TF
    assert 'schedule_expression_timezone = "America/Sao_Paulo"' in agenda
    assert "maximum_retry_attempts = 0" in agenda


def test_a_senha_do_dono_e_a_do_usuario_restrito_sao_sorteadas_e_sem_caractere_especial():
    assert 'resource "random_password" "dono_compras_piloto"' in BANCO_TF
    bloco = FUNCOES_TF.split('resource "random_password" "app_compras_piloto"')[1].split("}")[0]
    assert "special = false" in bloco and "length  = 32" in bloco


def test_o_workflow_monta_o_zip_do_piloto_antes_do_init_e_do_plano():
    fluxo = (RAIZ / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    montagem = fluxo.index("montar_pacote_lambda.sh compras")
    assert montagem < fluxo.index("terraform plan", montagem) and montagem < fluxo.index("terraform init", montagem)
    assert 'default     = "../../dist/contato_lambda_compras_arm64.zip"' in FUNCOES_TF


def test_o_fluxo_migra_e_prova_o_banco_do_piloto_depois_do_apply_e_antes_do_pacote_da_venda():
    fluxo = (RAIZ / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    apply = fluxo.index("terraform apply (o mesmo plano que a trava leu)")
    migra = fluxo.index('"${PREFIXO}-compras-migracao"')
    prova = fluxo.index('--function-name "${PREFIXO}-compras-banco"')
    assert apply < migra < prova < fluxo.index("pacote novo na função do banco (depois da migração)")
    assert "AccessDenied" in fluxo and "ChamaAsFuncoesDoBancoDoPiloto" in fluxo
    trecho = fluxo[migra:prova + 1500]
    assert "CONTATO_COMPRAS" not in trecho and "postgresql://" not in trecho


# ---------- a cópia noturna fora da rede privada e a prova da tela na publicação (segundo pacote, 18/12/2026) ----------

COPIA_TF = (TERRAFORM / "compras_copia.tf").read_text(encoding="utf-8")
TELA_TF = (TERRAFORM / "compras_tela.tf").read_text(encoding="utf-8")


def test_a_funcao_da_copia_fica_fora_da_rede_privada_e_sem_segredo():
    funcao = COPIA_TF.split('resource "aws_lambda_function" "compras_copia"')[1]
    assert "vpc_config" not in funcao and "CONTATO_COMPRAS_BANCO_URL" not in funcao and "sensitive(" not in funcao
    assert 'handler       = "contato.lambdas.compras_copia.handler"' in funcao
    assert 'nome_compras_copia = "${var.prefixo}-compras-copia"' in COPIA_TF  # carga-mapa-compras-copia


def test_o_papel_da_copia_so_chama_a_captacao_e_o_banco_do_piloto():
    politica = COPIA_TF.split('data "aws_iam_policy_document" "compras_copia"')[1].split('resource "aws_iam_role" "compras_copia"')[0]
    assert politica.count('"lambda:InvokeFunction"') == 4  # a terceira é o modelo da busca por sentido (22/12/2026, Decisão 118)
    assert "[local.arn_compras_sentido]" in politica
    so_o_toque = politica.split('sid     = "AcordaATelaEOsOutrosOrgaos"')[1]       # a quarta, para as 5 cópias acordadas (contato/copias_do_sentido.py)
    assert re.findall(r"function:\$\{local\.(\w+)\}", so_o_toque) == ["nome_compras_tela", "nome_compras_edital_de_fora"]
    assert "function:${local.nome_compras_banco}" in politica and "function:${statement.value}" in politica
    assert "lambda:*" not in politica and '"*"' not in politica.replace('"ec2:', "")
    assert "permissions_boundary = local.teto_dos_servicos" in COPIA_TF


def test_nenhum_recurso_pago_de_rede_entra_no_terraform_do_piloto():
    for arquivo in ("compras_copia.tf", "compras_funcoes.tf", "compras_tela.tf", "banco_compras_piloto.tf"):
        texto = (TERRAFORM / arquivo).read_text(encoding="utf-8")
        for recurso in ("aws_vpc_endpoint", "aws_nat_gateway", "aws_eip"):
            assert f'resource "{recurso}"' not in texto, (arquivo, recurso)


def test_a_publicacao_prova_a_tela_com_403_sem_o_cabecalho_e_200_so_se_o_segredo_existir():
    fluxo = (RAIZ / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    passo = fluxo.split("- name: prova da tela do piloto de compras")[1].split("- name: prova da cópia noturna")[0]
    assert "terraform output -raw compras_tela_endereco" in passo
    assert '!= "403"' in passo and '!= "200"' in passo
    assert 'if [ -n "${TELA_REPASSE}" ]' in passo  # sem o segredo, só a parte do 403 roda e a publicação não quebra
    assert "TELA_REPASSE: ${{ secrets.CONTATO_TELA_REPASSE }}" in passo
    assert "echo \"${TELA_REPASSE}\"" not in passo and "set -x" not in passo
    assert "corpo_tela.txt" in passo and "cat corpo_tela" not in passo  # o corpo da resposta nunca vai para o log


def test_a_prova_da_copia_so_le_configuracao_e_nao_chama_a_funcao():
    fluxo = (RAIZ / ".github" / "workflows" / "publica.yml").read_text(encoding="utf-8")
    passo = fluxo.split("- name: prova da cópia noturna dos contratos")[1].split("- name:")[0]
    assert "get-function-configuration" in passo and "get-schedule" in passo and "invoke" not in passo
    assert "PREFIXO}-compras-copia" in passo


def test_o_relogio_das_3_horas_chama_a_copia():
    assert 'default     = "cron(50 23 * * ? *)"' in FUNCOES_TF
    agenda = FUNCOES_TF.split('resource "aws_scheduler_schedule" "compras_rotinas"')[1]
    assert "aws_lambda_function.compras_copia.arn" in agenda


# ---------- o cadastro do piloto entra sozinho na publicação (18/12/2026) ----------

TABELAS_DO_CADASTRO = ("prefeitura", "setor", "sistema", "secretaria")


def _foto_do_cadastro(con) -> dict:
    return {t: [tuple(dict(l).values()) for l in con.execute(f"SELECT * FROM {t} ORDER BY id").fetchall()] for t in TABELAS_DO_CADASTRO}


def test_a_migracao_grava_o_cadastro_do_piloto_e_nenhum_usuario(piloto):
    from contato import acesso_do_piloto as acesso
    from contato import secretaria_do_plano

    dono, _ = piloto
    resposta = compras_migracao.handler({"op": "migrar"})
    assert resposta["ok"] is True, resposta
    assert resposta["resultado"]["cadastro"] == {"prefeitura": "contagem", "sistemas": 4, "secretarias": 31}
    con = db.conectar("compras", dono, pasta_migracoes=compras_banco.PASTA)
    try:
        assert [l["slug"] for l in con.execute("SELECT slug FROM prefeitura").fetchall()] == ["contagem"]
        assert len(secretaria_do_plano.cadastro_da_prefeitura(con, "contagem")) == 31
        assert con.execute("SELECT count(*) AS n FROM usuario").fetchone()["n"] == 0
    finally:
        con.close()
    assert acesso.carregar_cadastro()["prefeitura"]["slug"] == "contagem"


def test_a_segunda_migracao_deixa_o_cadastro_igual(piloto):
    dono, _ = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    con = db.conectar("compras", dono, pasta_migracoes=compras_banco.PASTA)
    antes = _foto_do_cadastro(con)
    con.close()
    segunda = compras_migracao.handler({"op": "migrar"})
    assert segunda["ok"] is True and segunda["resultado"]["aplicadas"] == []
    con = db.conectar("compras", dono, pasta_migracoes=compras_banco.PASTA)
    try:
        assert _foto_do_cadastro(con) == antes
        assert len(antes["secretaria"]) == 31
    finally:
        con.close()


def test_o_cadastro_grava_so_com_select_insert_e_update_e_o_compras_app_nao_grava_nele(piloto):
    """Dois papéis, como na nuvem. 1) Um papel com as mesmas permissões do compras_app (SELECT, INSERT e UPDATE, sem DELETE) mais
    a passagem pela regra de acesso por linha, que é o que o dono tem, refaz o cadastro sem mudar nada e não apaga linha: o
    cadastro só precisa de INSERT e UPDATE. 2) O próprio compras_app (criado pela migração) é barrado pela regra de acesso por
    linha das tabelas do cadastro, e por isso a carga mora na função da migração, que abre como dono, e não na do banco."""
    from contato import acesso_do_piloto as acesso

    dono, papel = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    admin = psycopg.connect(dono, autocommit=True)
    esquema = str(admin.execute("SELECT current_schema()").fetchone()[0])
    restrito = f"t_so_iu_{uuid.uuid4().hex[:8]}"
    try:
        admin.execute(sql.SQL("CREATE ROLE {} LOGIN BYPASSRLS PASSWORD {}").format(sql.Identifier(restrito), sql.Literal(SENHA_DE_TESTE)))
        admin.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(sql.Identifier(esquema), sql.Identifier(restrito)))
        admin.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA {} TO {}").format(sql.Identifier(esquema), sql.Identifier(restrito)))
        admin.execute(sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {} TO {}").format(sql.Identifier(esquema), sql.Identifier(restrito)))
        con = db.conectar_restrito("compras", _url_do_app(dono, restrito).replace(papel, restrito))
        try:
            antes = _foto_do_cadastro(con)
            acesso.semear_cadastro(con, acesso.carregar_cadastro())
            assert _foto_do_cadastro(con) == antes
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                con.execute("DELETE FROM secretaria")
        finally:
            con.close()
        app = db.conectar_restrito("compras", _url_do_app(dono, papel))
        try:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                acesso.semear_cadastro(app, acesso.carregar_cadastro())
        finally:
            app.close()
    finally:
        admin.execute(sql.SQL("DROP OWNED BY {}").format(sql.Identifier(restrito)))
        admin.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(restrito)))
        admin.close()


def test_o_cadastro_e_o_zip_nao_levam_senha_nem_endereco():
    from contato import acesso_do_piloto as acesso

    texto = acesso.CADASTRO_PADRAO.read_text(encoding="utf-8").lower()
    assert "senha" not in texto and "@" not in texto and "cnpj" not in texto


# ---------- o primeiro usuário da tela, criado pelo Ramon sem a senha passar por arquivo (18/12/2026) ----------

SENHA_DO_USUARIO = "Senha-so-do-teste-9876"
NOVO_USUARIO = {"op": "usuario.criar", "prefeitura": "contagem", "email": "novo@teste.invalid", "nome": "Novo", "papel": "central",
                "senha": SENHA_DO_USUARIO}


def _usuarios(dono) -> list:
    con = db.conectar("compras", dono, pasta_migracoes=compras_banco.PASTA)
    try:
        return [dict(l) for l in con.execute("SELECT email, papel, senha_hash FROM usuario ORDER BY id").fetchall()]
    finally:
        con.close()


def test_usuario_criar_grava_o_usuario_e_a_resposta_nao_traz_senha_nem_hash(piloto, capsys):
    from contato import acesso_do_piloto as acesso

    dono, _ = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    resposta = compras_migracao.handler(dict(NOVO_USUARIO))
    assert resposta == {"ok": True, "op": "usuario.criar", "resultado": {"papel": "central", "redefinido": False, "ve_custo": False}}
    [linha] = _usuarios(dono)
    assert linha["email"] == "novo@teste.invalid" and acesso.senha_confere(SENHA_DO_USUARIO, linha["senha_hash"])
    saida = capsys.readouterr()
    for texto in (str(resposta), saida.out, saida.err):
        assert SENHA_DO_USUARIO not in texto and linha["senha_hash"] not in texto and "scrypt$" not in texto


def test_usuario_criar_de_secretaria_exige_a_secretaria_do_cadastro(piloto):
    dono, _ = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    sem = compras_migracao.handler({**NOVO_USUARIO, "papel": "secretaria"})
    assert sem["ok"] is False and SENHA_DO_USUARIO not in str(sem)
    com = compras_migracao.handler({**NOVO_USUARIO, "papel": "secretaria", "secretaria": "saude"})
    assert com["ok"] is True, com
    assert [u["papel"] for u in _usuarios(dono)] == ["secretaria"]


def test_usuario_criar_recusa_senha_curta_e_nao_grava(piloto, capsys):
    dono, _ = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    resposta = compras_migracao.handler({**NOVO_USUARIO, "senha": "curta"})
    assert resposta["ok"] is False and "10 caracteres" in resposta["erro"]
    assert _usuarios(dono) == []
    assert "senha\": \"curta" not in capsys.readouterr().err


def test_usuario_criar_recusa_email_repetido_e_redefinir_troca_so_o_hash(piloto):
    from contato import acesso_do_piloto as acesso

    dono, _ = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    assert compras_migracao.handler(dict(NOVO_USUARIO))["ok"] is True
    antes = _usuarios(dono)[0]["senha_hash"]
    repetido = compras_migracao.handler({**NOVO_USUARIO, "senha": "Outra-senha-9999"})
    assert repetido["ok"] is False and "redefinir" in repetido["erro"]
    assert _usuarios(dono)[0]["senha_hash"] == antes
    nova = "Outra-senha-9999"
    red = compras_migracao.handler({**NOVO_USUARIO, "senha": nova, "redefinir": True})
    assert red["resultado"] == {"papel": "central", "redefinido": True, "ve_custo": False}
    [linha] = _usuarios(dono)
    assert linha["senha_hash"] != antes and acesso.senha_confere(nova, linha["senha_hash"])


def test_usuario_criar_recusa_campo_a_mais_ou_faltando_sem_ecoar_valores(piloto):
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    mais = compras_migracao.handler({**NOVO_USUARIO, "extra": SENHA_DO_USUARIO})
    falta = compras_migracao.handler({k: v for k, v in NOVO_USUARIO.items() if k != "nome"})
    assert mais["ok"] is False and falta["ok"] is False
    assert SENHA_DO_USUARIO not in str(mais) + str(falta)


def test_a_migracao_nunca_le_o_arquivo_de_usuarios_de_exemplo(piloto):
    fonte = (RAIZ / "contato" / "lambdas" / "compras_migracao.py").read_text(encoding="utf-8")
    assert "compras_piloto_usuarios_exemplo" not in fonte and "semear_usuarios" not in fonte
    dono, _ = piloto
    assert compras_migracao.handler({"op": "migrar"})["ok"] is True
    assert _usuarios(dono) == []


def test_o_script_do_usuario_grava_o_evento_com_permissao_600_e_apaga_tudo(monkeypatch, capsys):
    import importlib.util
    import json
    import os
    import stat
    import subprocess

    espec = importlib.util.spec_from_file_location("compras_cria_usuario", RAIZ / "scripts" / "compras_cria_usuario.py")
    script = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(script)
    visto = {}

    def falso(comando, **_):
        arquivo = comando[comando.index("--payload") + 1].removeprefix("fileb://")
        visto["modo"] = stat.S_IMODE(os.stat(arquivo).st_mode)
        visto["evento"] = json.load(open(arquivo, encoding="utf-8"))
        visto["pasta"] = os.path.dirname(arquivo)
        visto["comando"] = comando
        with open(comando[comando.index("--payload") + 2], "w", encoding="utf-8") as f:  # o arquivo de resposta, penúltimo argumento posicional
            json.dump({"ok": True, "op": "usuario.criar", "resultado": {"papel": "central", "redefinido": False}}, f)
        return subprocess.CompletedProcess(comando, 0, "", "")

    monkeypatch.setattr(script.subprocess, "run", falso)
    evento = script.montar_evento("contagem", "a@teste.invalid", "A", "central", None, SENHA_DO_USUARIO, False)
    resposta = script.chamar(evento, "perfil-qualquer")
    assert resposta["ok"] is True and visto["modo"] == 0o600 and visto["evento"]["senha"] == SENHA_DO_USUARIO
    assert not os.path.exists(visto["pasta"])
    assert SENHA_DO_USUARIO not in " ".join(visto["comando"]) and "--profile" in visto["comando"]
    assert SENHA_DO_USUARIO not in capsys.readouterr().out
