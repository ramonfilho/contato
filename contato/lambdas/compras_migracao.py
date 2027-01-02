"""A Lambda carga-mapa-compras-migracao: aplica as migrações do banco do piloto de compras (passo 2, 18/12/2026).

Entrada: o evento {"op": "estado"} ou {"op": "migrar"}. A URL do usuário dono (compras_admin) vem da variável
CONTATO_COMPRAS_BANCO_URL desta função, e a senha do usuário restrito vem de CONTATO_COMPRAS_APP_SENHA. As duas são
montadas pelo Terraform (carga_mapa/terraform/compras_funcoes.tf) com senhas sorteadas, e nenhuma entra no repositório.
O que acontece:
  usuario.criar  cria um usuário da tela de login (contato/acesso_do_piloto.py, senha em scrypt). Campos: prefeitura, email,
          nome, ve_custo (opcional, só para o central, liga a página de custo de IA), papel, secretaria (só para papel secretaria), senha e, opcional, redefinir. E-mail que já existe é recusado,
          salvo com redefinir verdadeiro, que troca nome, papel, secretaria, ve_custo e senha por UPDATE. Nenhum DELETE. O evento, a senha
          e o hash nunca vão para o log nem para a resposta, que traz só ok, o papel e se foi criação ou redefinição.
  estado  abre o banco só para leitura e devolve a versão do esquema, as migrações que o pacote traz e quantas linhas
          cada tabela tem. Não muda nada.
  migrar  abre o banco com o dono, aplica uma a uma as migrações de contato/migracoes_compras/ acima da versão do banco
          (contato.db.migrar, cada uma na própria transação) e dá ao usuário restrito compras_app o que a função do
          banco precisa: criar o usuário (ou trocar a senha dele pela da variável), SELECT, INSERT e UPDATE nas tabelas
          do esquema e nas que o dono criar daqui em diante, uso das sequências e teto de 10 conexões. Nada de apagar
          linha nem de criar tabela. Por fim grava o cadastro do piloto (a prefeitura, o setor, os sistemas e as
          secretarias de contato/dados/cadastro_do_piloto_de_compras.json), a lista de exigências da lei e dos decretos
          (contato/dados/exigencias_da_lei_e_dos_decretos.jsonl), a das decisões dos tribunais
          (contato/dados/exigencias_das_decisoes.jsonl) e o modelo de documento de Contagem
          (contato/dados/modelo_de_documento_de_contagem.json), só com INSERT e UPDATE. Troca também o rótulo antigo das
          decisões relidas pelo modelo forte (contato/rotulos_das_decisoes.py), uma vez por decisão, e o das 18 decisões que a regra tinha lido
          com o texto cortado (contato/regra_no_texto_completado.py), e conserta o resumo e o artigo de 168 decisões
          (contato/resumo_e_artigo_das_decisoes.py). Rodar de novo não muda nada, fora
          a senha, que volta ao valor da variável.
Saída: {"ok": true, "op": ..., "resultado": {...}} ou {"ok": false, "op": ..., "erro": "..."}, sem senha e sem o
endereço do banco.
"""
from __future__ import annotations

import sys
from pathlib import Path

from psycopg import sql

from contato import acesso_do_piloto, config, db, exigencias_da_compra, modelo_de_documento, regra_no_texto_completado, resumo_e_artigo_das_decisoes, rotulos_das_decisoes
from contato.conexao_da_funcao import OCIOSA_NO_BANCO_S
from contato.lambdas import EventoInvalido, falha, instancia_do_ambiente, ok, operacao
from contato.porta_do_cpf import para_o_log

INSTANCIA = "compras"
OPERACOES = ("estado", "migrar", "usuario.criar")
CAMPOS_DO_USUARIO = {"prefeitura", "email", "nome", "papel", "secretaria", "senha", "redefinir", "ve_custo"}
PASTA = db.PASTA_MIGRACOES.parent / "migracoes_compras"
PAPEL_RESTRITO = "compras_app"
PAPEL_DE_LEITURA = acesso_do_piloto.PAPEL_DE_LEITURA  # compras_acesso, criado pela migracao 0004
# O teto passou de 10 para 40 em 27/12/2026 (Decisão 306): na imitação do banco no Mac, 120 pessoas em uso normal passam com 40, e travam com 10.
# Quem segura a memória é o limite de 15 cópias da função do banco (carga_mapa/terraform/compras_funcoes.tf): 15 conexões em uso, e até 30 nos minutos
# depois de uma publicação, com as das cópias antigas paradas. A conta de 23/12/2026: o db.t4g.micro tem 1 GB, e nos 5 dias medidos a memória livre foi de 107 MB na mediana e 63 MB no pior minuto.
# Cada conexão que já fez uma busca gasta uns 3 MB, e as subidas de 4 ou mais conexões custaram até 6 MB cada uma. Na medida de
# 27/12/2026 às 11 h, com 10 em uso, a livre ficou entre 81 e 129 MB, com 72 a 139 MB em disco. Com 2 processadores, a busca para de render perto de 7 ao mesmo tempo.
TETO_DE_CONEXOES = 40
# As funções do dono que o usuário restrito pode rodar. Ele não tem permissão de apagar em tabela nenhuma, e cada função confere sozinha o que pode sair:
# a 0071 só lê as tabelas das telas, depois da carga, a 0037 e a 0047 só o que traz o marcador de teste, a 0060 o registro com mais de 6 meses, uma conta por vez e as contas e os nomes de um teste que acabou sem contrato.
# A documentos_parados (0059, fechada a quem não é da lista na 0069) não apaga nada: só devolve números.
FUNCOES_DO_DONO = ("apagar_dado_de_teste()", "apagar_contas_de_teste(INTEGER[], BOOLEAN)", "apagar_decisao_de_teste()", "limpar_registro_de_acesso()", "limpar_codigos_da_senha()", "limpar_rascunho_do_complemento()", "apagar_conta(INTEGER, TEXT)",
                   "nomes_a_conferir(INTEGER)", "apagar_dados_do_teste(INTEGER, INTEGER, TEXT, TEXT[])", "nomes_que_ficaram(INTEGER)",
                   "decidir_o_que_ficou(INTEGER, INTEGER, INTEGER, BOOLEAN)", "abrir_aviso_do_teste(INTEGER)", "anotar_aviso_do_teste(INTEGER, DATE, TEXT, TEXT)",
                   "documentos_parados(TEXT)", "reler_as_telas()")


def _url_do_dono(instancia: str) -> str:
    return db.url_da_config(config.carregar(instancia))


def _usuario(con: db.Conexao) -> str:
    return str(con.execute("SELECT current_user").fetchone()[0])


def _linhas(con: db.Conexao) -> dict[str, int]:
    contagem: dict[str, int] = {}
    for tabela in db.tabelas(con):
        consulta = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(tabela))
        contagem[tabela] = int(con.execute(consulta).fetchone()[0])
    return contagem


def estado(instancia: str) -> dict:
    pacote = [arquivo.stem for _, _, arquivo in db.listar_migracoes(PASTA)]
    con = db.conectar_leitura(instancia, _url_do_dono(instancia))
    try:
        return {"versao": db.versao_atual(con), "pacote": pacote, "usuario": _usuario(con), "linhas": _linhas(con)}
    finally:
        con.close()


def conceder(con: db.Conexao, senha: str, papel: str = PAPEL_RESTRITO) -> list[str]:
    """Cria o usuário restrito (ou renova a senha) e dá a ele o que a função do banco usa. Só o dono chama."""
    esquema = str(con.execute("SELECT current_schema()").fetchone()[0])
    nome, schema = sql.Identifier(papel), sql.Identifier(esquema)
    existe = con.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (papel,)).fetchone()
    verbo = "ALTER" if existe else "CREATE"
    con.execute(sql.SQL("{} ROLE {} LOGIN PASSWORD {} CONNECTION LIMIT {}").format(
        sql.SQL(verbo), nome, sql.Literal(senha), sql.Literal(TETO_DE_CONEXOES)))
    # a cópia da função que a AWS congelou não fecha a conexão dela: o banco derruba a que passa deste tempo parada
    con.execute(sql.SQL("ALTER ROLE {} SET idle_session_timeout = {}").format(nome, sql.Literal(f"{OCIOSA_NO_BANCO_S}s")))
    con.execute(sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(schema, nome))
    con.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA {} TO {}").format(schema, nome))
    con.execute(sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA {} TO {}").format(schema, nome))
    con.execute(sql.SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA {} GRANT SELECT, INSERT, UPDATE ON TABLES TO {}")
                .format(schema, nome))
    con.execute(sql.SQL("ALTER DEFAULT PRIVILEGES IN SCHEMA {} GRANT USAGE, SELECT ON SEQUENCES TO {}")
                .format(schema, nome))
    for funcao in FUNCOES_DO_DONO:
        if con.execute("SELECT 1 WHERE to_regprocedure(quote_ident(current_schema()) || '.' || %s) IS NOT NULL", (funcao,)).fetchone():
            con.execute(sql.SQL("GRANT EXECUTE ON FUNCTION {} TO {}").format(sql.SQL(funcao), nome))
    leitura = con.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (PAPEL_DE_LEITURA,)).fetchone()
    if leitura:  # o papel nasce na migracao 0004, e o usuario restrito troca para ele em cada leitura em nome de um usuario
        con.execute(sql.SQL("GRANT {} TO {}").format(sql.Identifier(PAPEL_DE_LEITURA), nome))
    return [
        f"usuario {papel} com senha da variavel e teto de {TETO_DE_CONEXOES} conexoes, e a parada cai em {OCIOSA_NO_BANCO_S} s",
        f"USAGE no esquema {esquema}",
        f"SELECT, INSERT, UPDATE nas tabelas de {esquema}, as de hoje e as que o dono criar",
        f"USAGE e SELECT nas sequencias de {esquema}",
        *([f"membro do papel de leitura {PAPEL_DE_LEITURA}"] if leitura else []),
    ]


def carregar_cadastro(con: db.Conexao, caminho: Path = acesso_do_piloto.CADASTRO_PADRAO) -> dict:
    """Grava o cadastro do piloto que a publicação leva no pacote. Só INSERT e UPDATE (ON CONFLICT), sem apagar nada, então rodar
    de novo deixa o banco igual. Não cria usuário nem senha: o cadastro não tem nenhum."""
    cadastro = acesso_do_piloto.carregar_cadastro(caminho)
    contagens = acesso_do_piloto.semear_cadastro(con, cadastro)
    return {"prefeitura": cadastro["prefeitura"]["slug"], **contagens}


def criar_usuario(instancia: str, argumentos: dict) -> dict:
    """A operação usuario.criar. A senha só passa por aqui na memória: nada dela é gravado em log nem devolvido."""
    faltam = {"prefeitura", "email", "nome", "papel", "senha"} - set(argumentos)
    sobram = set(argumentos) - CAMPOS_DO_USUARIO
    if faltam or sobram:
        raise EventoInvalido(f"usuario.criar: faltam {sorted(faltam)}, sobram {sorted(sobram)}")
    redefinir = argumentos.get("redefinir", False)
    if not isinstance(redefinir, bool):
        raise EventoInvalido("redefinir tem de ser verdadeiro ou falso")
    ve_custo = argumentos.get("ve_custo", False)
    if not isinstance(ve_custo, bool):
        raise EventoInvalido("ve_custo tem de ser verdadeiro ou falso")
    textos = {c: argumentos.get(c) for c in ("prefeitura", "email", "nome", "papel", "senha", "secretaria")}
    if not all(isinstance(v, str) for c, v in textos.items() if c != "secretaria") or not (
            textos["secretaria"] is None or isinstance(textos["secretaria"], str)):
        raise EventoInvalido("os campos do usuario tem de ser texto")
    con = db.conectar(config.carregar(instancia), migrar_ao_abrir=False, pasta_migracoes=PASTA)
    try:
        email = textos["email"].strip().lower()
        existe = con.execute("SELECT 1 FROM usuario WHERE email = %s", (email,)).fetchone() is not None
        if existe and not redefinir:
            raise acesso_do_piloto.CadastroInvalido("e-mail ja cadastrado (use redefinir para trocar a senha)")
        acesso_do_piloto.criar_usuario(con, prefeitura=textos["prefeitura"], email=email, nome=textos["nome"],
                                       papel=textos["papel"], senha_clara=textos["senha"], secretaria=textos["secretaria"],
                                       ve_custo=ve_custo)
        return {"papel": textos["papel"], "redefinido": existe, "ve_custo": ve_custo}
    finally:
        con.close()


def migrar(instancia: str) -> dict:
    cfg = config.carregar(instancia)
    senha = config.segredo(cfg, "app_senha")
    pacote = [arquivo.stem for _, _, arquivo in db.listar_migracoes(PASTA)]
    con = db.conectar(cfg, migrar_ao_abrir=False, pasta_migracoes=PASTA)
    try:
        antes = db.versao_atual(con)
        aplicadas = db.migrar(con, PASTA)
        concedido = conceder(con, senha, PAPEL_RESTRITO)
        cadastro = carregar_cadastro(con)
        exigencias = exigencias_da_compra.gravar(con, exigencias_da_compra.carregar())
        das_decisoes = exigencias_da_compra.gravar(
            con, exigencias_da_compra.carregar_decisoes(), exigencias_da_compra.CAMPOS_DECISAO,
            exigencias_da_compra.NORMAS_DAS_DECISOES)
        modelo = modelo_de_documento.gravar(con, modelo_de_documento.carregar())
        rotulos = rotulos_das_decisoes.gravar(con, rotulos_das_decisoes.carregar())
        texto_completado = regra_no_texto_completado.gravar(con, regra_no_texto_completado.carregar())
        resumo_e_artigo = resumo_e_artigo_das_decisoes.gravar(con, resumo_e_artigo_das_decisoes.carregar())
        return {
            "versao_antes": antes,
            "versao": db.versao_atual(con),
            "aplicadas": aplicadas,
            "pacote": pacote,
            "usuario": _usuario(con),
            "papel": PAPEL_RESTRITO,
            "permissoes": concedido,
            "cadastro": cadastro,
            "exigencias": exigencias,
            "exigencias_das_decisoes": das_decisoes,
            "modelo_de_documento": modelo,
            "rotulos_das_decisoes": rotulos,
            "regra_no_texto_completado": texto_completado,
            "resumo_e_artigo_das_decisoes": resumo_e_artigo,
            "tabelas": db.tabelas(con),
        }
    finally:
        con.close()


def handler(evento: object, contexto: object = None) -> dict:
    op = evento.get("op") if isinstance(evento, dict) else None
    try:
        instancia = instancia_do_ambiente()
        if instancia != INSTANCIA:
            raise EventoInvalido(f"esta funcao e so da instancia {INSTANCIA}, e o ambiente diz {instancia!r}")
        op, argumentos = operacao(evento, OPERACOES)
        if op == "usuario.criar":
            resultado = criar_usuario(instancia, argumentos)
            print(para_o_log(f"[compras-migracao] usuario.criar: papel {resultado['papel']}, redefinido {resultado['redefinido']}"), flush=True)
            return ok(op, resultado)
        if argumentos:
            raise EventoInvalido(f"a operacao {op} nao aceita {sorted(argumentos)}")
        if op == "estado":
            return ok(op, estado(instancia))
        resultado = migrar(instancia)
        print(para_o_log(f"[compras-migracao] versao {resultado['versao_antes']} -> {resultado['versao']}, "
              f"aplicadas {resultado['aplicadas']}, cadastro {resultado['cadastro']}, "
              f"exigencias {resultado['exigencias']}, modelo de documento {resultado['modelo_de_documento']}, "
              f"rotulos das decisoes {resultado['rotulos_das_decisoes']}, "
              f"regra no texto completado {resultado['regra_no_texto_completado']}, "
              f"resumo e artigo das decisoes {resultado['resumo_e_artigo_das_decisoes']}"), flush=True)
        return ok(op, resultado)
    except Exception as erro:  # noqa: BLE001 - toda falha volta como resposta, sem senha
        resposta = falha(op, erro)
        if op == "usuario.criar" and not isinstance(erro, (EventoInvalido, acesso_do_piloto.CadastroInvalido)):
            resposta["erro"] = f"{type(erro).__name__}: falha ao gravar o usuario"  # nada do evento volta, nem por erro do banco
        print(para_o_log(f"[compras-migracao] {resposta['op']}: {resposta['erro']}"), file=sys.stderr, flush=True)
        return resposta
