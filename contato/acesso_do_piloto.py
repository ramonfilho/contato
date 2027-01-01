"""O cadastro em cascata e o acesso por secretaria do piloto de compras (passo 4).

Entrada: o cadastro (prefeitura, setor de compras dentro dela, sistemas dentro do setor, secretarias da prefeitura), os
usuários (e-mail, senha, papel central ou de secretaria) e os processos de cada secretaria em cada sistema.
Processamento: a cascata prefeitura > setor > sistema é uma cadeia de tabelas, e a secretaria é dono dos processos. Quem
lê não abre o banco como dono: `visao_do_usuario` troca para o papel compras_acesso (SET LOCAL ROLE) e diz ao banco quem
é o usuário (prefeitura, papel e secretaria, em variáveis da transação). A regra de acesso por linha do Postgres (RLS)
faz o resto: o usuário de secretaria só enxerga a própria secretaria e os processos dela, o usuário central enxerga todas
as secretarias da própria prefeitura, e sem usuário na sessão nenhuma linha sai. A função que filtra no Python
(`cascata`, `processos`) é a primeira barreira, e a RLS é a segunda (a que vale mesmo se alguém errar a primeira). A escrita
em nome do usuário (`acao_do_usuario`, migração 0014) passa pela mesma regra: ninguém grava em processo que não vê.
Saída: a cascata do usuário, a lista de processos de um sistema, o login com bloqueio depois de cinco erros seguidos.

A cidade é dado: nenhum programa daqui traz o nome de uma cidade. O cadastro de Contagem mora em
contato/dados/cadastro_do_piloto_de_compras.json, e uma cidade nova é outro arquivo com o mesmo formato.

As tabelas, o papel compras_acesso e a regra de acesso por linha nascem na migração 0004 do banco do piloto
(contato/migracoes_compras/0004_cadastro_em_cascata_e_acesso_por_secretaria.sql). As operações acesso.* ficam na função
do banco do piloto (contato/lambdas/compras_banco.py), e o usuário restrito dela recebe o papel de leitura pela função
de migração (contato/lambdas/compras_migracao.py).
"""
from __future__ import annotations

import base64
import contextlib
import datetime as dt
import hashlib
import hmac
import json
import re
import secrets
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import psycopg

from contato import db, envio_unico

PAPEL_DE_LEITURA = "compras_acesso"
PAPEIS = ("central", "secretaria")
ERROS_PARA_BLOQUEAR = 5
MINUTOS_DE_BLOQUEIO = 15
TAMANHO_MINIMO_DA_SENHA = 10
CADASTRO_PADRAO = Path(__file__).parent / "dados" / "cadastro_do_piloto_de_compras.json"
PADRAO_SLUG = re.compile(r"^[a-z][a-z0-9-]{1,59}$")
PADRAO_EMAIL = re.compile(r"^[a-z0-9._+-]+@[a-z0-9-]+(\.[a-z0-9-]+)+$")

# As variáveis da transação que a regra de acesso por linha lê. Quem as escreve é dizer_ao_banco_quem_e, e mais ninguém.
VARIAVEIS = ("app.prefeitura_id", "app.papel", "app.secretaria_id", "app.usuario_id", "app.cria_acessos")

# A etapa do processo é a do último movimento dele, e processo sem movimento está na primeira (migração 0014).
ETAPA_INICIAL = "pedido"
COLUNAS_DO_PROCESSO = (
    "p.id, p.referencia, p.titulo, p.criado_em, s.slug AS secretaria_slug, s.nome AS secretaria, "
    "CASE WHEN m.tipo = 'assinatura' THEN 'assinado' ELSE p.situacao END AS situacao, e.slug AS etapa, e.nome AS etapa_nome")
TABELAS_DO_PROCESSO = (
    "processo p JOIN secretaria s ON s.id = p.secretaria_id "
    "LEFT JOIN LATERAL (SELECT tipo, para_etapa FROM movimento_do_processo WHERE processo_id = p.id ORDER BY id DESC LIMIT 1) m ON true "
    f"JOIN etapa_do_processo e ON e.slug = COALESCE(m.para_etapa, '{ETAPA_INICIAL}')")



class AcessoNegado(Exception):
    """Login recusado. A mensagem é a mesma para e-mail que não existe e senha errada, para a tela não dizer qual dos dois."""


class SenhaAtualErrada(AcessoNegado):
    """Quem troca a própria senha errou a senha atual. Conta como erro de entrada: na quinta seguida a conta espera."""


class ContaBloqueada(AcessoNegado):
    """Cinco erros de senha seguidos: a conta espera MINUTOS_DE_BLOQUEIO minutos."""


class AcessoFechado(AcessoNegado):
    """A senha está certa, e alguém bloqueou este acesso (migração 0054). Quem erra a senha não fica sabendo."""


class CadastroInvalido(ValueError):
    """Dado de cadastro fora da regra (slug, e-mail, papel, senha curta, secretaria de outra prefeitura)."""


@dataclass(frozen=True)
class Usuario:
    id: int
    email: str
    nome: str
    papel: str
    prefeitura_id: int
    secretaria_id: int | None
    ve_custo: bool = False
    cria_acessos: bool = False

    def como_dict(self) -> dict[str, Any]:
        return {"id": self.id, "email": self.email, "nome": self.nome, "papel": self.papel,
                "prefeitura_id": self.prefeitura_id, "secretaria_id": self.secretaria_id,
                "ve_custo": self.ve_custo, "cria_acessos": self.cria_acessos}


# ---------------------------------------------------------------------------------------------------------
# Senha. Só a biblioteca padrão: scrypt com sal próprio de cada usuário.

_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1


def hash_da_senha(texto: str) -> str:
    if not isinstance(texto, str) or len(texto) < TAMANHO_MINIMO_DA_SENHA:
        raise CadastroInvalido(f"a senha precisa ter pelo menos {TAMANHO_MINIMO_DA_SENHA} caracteres")
    sal = secrets.token_bytes(16)
    resumo = hashlib.scrypt(texto.encode(), salt=sal, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32)
    return "scrypt${}${}${}${}${}".format(
        _SCRYPT_N, _SCRYPT_R, _SCRYPT_P, base64.b64encode(sal).decode(), base64.b64encode(resumo).decode())


def senha_confere(texto: str, guardado: str) -> bool:
    try:
        formato, n, r, p, sal, resumo = guardado.split("$")
        if formato != "scrypt":
            return False
        calculado = hashlib.scrypt(texto.encode(), salt=base64.b64decode(sal), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(calculado, base64.b64decode(resumo))
    except (ValueError, TypeError):
        return False


_HASH_FALSO = hash_da_senha("senha-de-mentira-so-para-gastar-o-mesmo-tempo")


# ---------------------------------------------------------------------------------------------------------
# Cadastro. Escreve o dono do banco (a migração, a carga), nunca o papel de leitura.

def _slug(campo: str, valor: Any) -> str:
    if not isinstance(valor, str) or not PADRAO_SLUG.match(valor):
        raise CadastroInvalido(f"{campo} tem de ser texto com minusculas, numeros e hifen, de 2 a 60 caracteres")
    return valor


def _nome(campo: str, valor: Any) -> str:
    if not isinstance(valor, str) or not 1 <= len(valor.strip()) <= 120:
        raise CadastroInvalido(f"{campo} tem de ser texto de 1 a 120 caracteres")
    return valor.strip()


def carregar_cadastro(caminho: Path = CADASTRO_PADRAO) -> dict[str, Any]:
    return json.loads(caminho.read_text(encoding="utf-8"))


def semear_cadastro(con: db.Conexao, cadastro: Mapping[str, Any]) -> dict[str, int]:
    """Grava a prefeitura, o setor, os sistemas e as secretarias de um arquivo de cadastro. Rodar de novo atualiza o nome e
    não duplica linha. Devolve as contagens gravadas."""
    pref = _slug("prefeitura.slug", cadastro["prefeitura"]["slug"])
    # A prefeitura dona da lista orgao_do_cliente (migração 0018): a que liga compra publicada a processo. Uma só por banco.
    dona = cadastro["prefeitura"].get("dona_da_lista_de_orgaos", False)
    if dona is not True and dona is not False:
        raise CadastroInvalido("prefeitura.dona_da_lista_de_orgaos tem de ser verdadeiro ou falso")
    setor = cadastro["setor"]
    with db.escrever(con):
        prefeitura_id = con.execute(
            "INSERT INTO prefeitura (slug, nome, dona_da_lista_de_orgaos) VALUES (%s, %s, %s) ON CONFLICT (slug) DO UPDATE SET "
            "nome = EXCLUDED.nome, dona_da_lista_de_orgaos = EXCLUDED.dona_da_lista_de_orgaos RETURNING id",
            (pref, _nome("prefeitura.nome", cadastro["prefeitura"]["nome"]), dona)).fetchone()["id"]
        setor_id = con.execute(
            "INSERT INTO setor (prefeitura_id, slug, nome) VALUES (%s, %s, %s) "
            "ON CONFLICT (prefeitura_id, slug) DO UPDATE SET nome = EXCLUDED.nome RETURNING id",
            (prefeitura_id, _slug("setor.slug", setor["slug"]), _nome("setor.nome", setor["nome"]))).fetchone()["id"]
        for ordem, s in enumerate(cadastro["sistemas"], start=1):
            con.execute(
                "INSERT INTO sistema (setor_id, slug, nome, descricao, ordem) VALUES (%s, %s, %s, %s, %s) "
                "ON CONFLICT (setor_id, slug) DO UPDATE SET nome = EXCLUDED.nome, descricao = EXCLUDED.descricao, "
                "ordem = EXCLUDED.ordem",
                (setor_id, _slug("sistema.slug", s["slug"]), _nome("sistema.nome", s["nome"]), s.get("descricao"), ordem))
        for s in cadastro["secretarias"]:
            if s.get("administracao") not in ("direta", "indireta"):
                raise CadastroInvalido("secretaria.administracao tem de ser direta ou indireta")
            apelidos = s.get("apelidos", [])
            if not isinstance(apelidos, list) or not all(isinstance(a, str) and a.strip() for a in apelidos):
                raise CadastroInvalido("secretaria.apelidos tem de ser uma lista de nomes")
            con.execute(
                "INSERT INTO secretaria (prefeitura_id, slug, nome, administracao, apelidos) VALUES (%s, %s, %s, %s, %s) "
                "ON CONFLICT (prefeitura_id, slug) DO UPDATE SET nome = EXCLUDED.nome, administracao = EXCLUDED.administracao, "
                "apelidos = EXCLUDED.apelidos",
                (prefeitura_id, _slug("secretaria.slug", s["slug"]), _nome("secretaria.nome", s["nome"]), s["administracao"],
                 json.dumps([a.strip() for a in apelidos], ensure_ascii=False)))
    return {"sistemas": len(cadastro["sistemas"]), "secretarias": len(cadastro["secretarias"])}


def _validar_o_basico_do_usuario(email: Any, papel: Any, secretaria: Any) -> str:
    """O e-mail limpo (minúsculas, sem espaço nas pontas). Levanta CadastroInvalido para e-mail fora do formato, papel fora da
    lista e secretaria que não bate com o papel. É a mesma regra do cadastro por script e do cadastro pela tela."""
    email = email.strip().lower() if isinstance(email, str) else email
    if not isinstance(email, str) or not PADRAO_EMAIL.match(email):
        raise CadastroInvalido("e-mail fora do formato")
    if papel not in PAPEIS:
        raise CadastroInvalido(f"papel fora de {list(PAPEIS)}")
    if (papel == "secretaria") != (secretaria is not None):
        raise CadastroInvalido("usuario de secretaria leva a secretaria, e usuario central nao leva")
    return email


def criar_usuario(con: db.Conexao, *, prefeitura: str, email: str, nome: str, papel: str, senha_clara: str,
                  secretaria: str | None = None, ve_custo: bool = False) -> int:
    """Cria o usuário, ou troca a senha, o nome e o papel dele quando o e-mail já existe. Usuário de secretaria exige a
    secretaria, e a secretaria tem de ser da mesma prefeitura dele (a chave estrangeira composta do esquema também confere)."""
    email = _validar_o_basico_do_usuario(email, papel, secretaria)
    if ve_custo is not False and ve_custo is not True:
        raise CadastroInvalido("ve_custo tem de ser verdadeiro ou falso")
    if ve_custo and papel != "central":
        raise CadastroInvalido("so o usuario central pode ver o custo de IA")
    senha_guardada = hash_da_senha(senha_clara)
    with db.escrever(con):
        linha_p = con.execute("SELECT id FROM prefeitura WHERE slug = %s", (prefeitura,)).fetchone()
        if linha_p is None:
            raise CadastroInvalido(f"prefeitura {prefeitura!r} fora do cadastro")
        secretaria_id = None
        if secretaria is not None:
            linha_s = con.execute("SELECT id FROM secretaria WHERE prefeitura_id = %s AND slug = %s",
                                  (linha_p["id"], secretaria)).fetchone()
            if linha_s is None:
                raise CadastroInvalido(f"secretaria {secretaria!r} fora do cadastro desta prefeitura")
            secretaria_id = linha_s["id"]
        # a senha nova fecha as sessões abertas, e quem muda de secretaria ou de perfil perde o poder de criar acessos. Antes da migração 0054 as duas colunas não existem
        tem_as_colunas = con.execute("SELECT to_jsonb(u) ? 'cria_acessos' AS tem FROM (SELECT (jsonb_populate_record(NULL::usuario, '{}')).*) u").fetchone()["tem"]
        do_poder = (f", sessoes_valem_desde = {_sessoes_desde_agora()}, cria_acessos = usuario.cria_acessos AND usuario.secretaria_id IS NOT DISTINCT FROM EXCLUDED.secretaria_id"
                    if tem_as_colunas else "")
        return con.execute(
            "INSERT INTO usuario (prefeitura_id, email, nome, senha_hash, papel, secretaria_id, ve_custo) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (email) DO UPDATE SET nome = EXCLUDED.nome, "
            "senha_hash = EXCLUDED.senha_hash, papel = EXCLUDED.papel, secretaria_id = EXCLUDED.secretaria_id, "
            f"prefeitura_id = EXCLUDED.prefeitura_id, ve_custo = EXCLUDED.ve_custo, erros_seguidos = 0, bloqueado_ate = NULL{do_poder} RETURNING id",
            (linha_p["id"], email, _nome("nome", nome), senha_guardada, papel, secretaria_id, ve_custo)).fetchone()["id"]


class EmailJaCadastrado(CadastroInvalido):
    """O e-mail já tem usuário. Quem cadastra pela tela não sobrescreve ninguém: o cadastro por script (criar_usuario) é que troca."""


def _quem_cuida(quem: Usuario | None) -> Usuario:
    """Cuida dos usuários o central e, dentro de uma secretaria, só quem tem o poder de criar acessos (migração 0054). O resto leva AcessoNegado."""
    if quem is None:
        raise AcessoNegado("usuario fora do cadastro")
    if quem.papel != "central" and not quem.cria_acessos:
        raise AcessoNegado("so o usuario central, ou quem ele autorizou na secretaria, cuida dos usuarios")
    return quem


def quem_cuida(con: db.Conexao, quem_id: int) -> Usuario:
    """Quem pede, se cuida dos usuários. O registro de acesso usa a mesma regra."""
    return _quem_cuida(usuario_por_id(con, quem_id))


def usuarios_da_prefeitura(con: db.Conexao, quem_id: int) -> list[dict[str, Any]]:
    """Os usuários de quem cuida deles (nome, e-mail, perfil, secretaria, se cria acessos e se está bloqueado, nunca a senha), em ordem de nome: os da prefeitura
    para o central e os da própria secretaria para quem tem o poder. `muda` diz se quem pede pode mudar aquele usuário, e `troca_senha` se pode trocar a senha dele.
    O usuário comum leva AcessoNegado, e o Postgres também não devolveria linha a ele."""
    quem = _quem_cuida(usuario_por_id(con, quem_id))
    with visao_do_usuario(con, quem_id) as v:
        return [dict(l) for l in v.execute(
            "SELECT u.id, u.nome, u.email, u.papel, s.slug AS secretaria_slug, s.nome AS secretaria, u.cria_acessos, u.acesso_bloqueado_em AS bloqueado_em, u.cargo, u.matricula, u.portaria, "
            "u.papel = 'secretaria' AND (%(central)s OR NOT u.cria_acessos) AS muda, "
            "(u.papel = 'secretaria' AND (%(central)s OR NOT u.cria_acessos)) OR (%(central)s AND u.papel = 'central' AND NOT u.ve_custo AND u.id <> %(quem)s) AS troca_senha, "
            "ARRAY(SELECT a.tipo FROM aprovador_do_documento a WHERE a.usuario_id = u.id AND a.retirado_em IS NULL ORDER BY a.tipo) AS aprova, "
            "(SELECT x.nome FROM aprovador_do_documento a JOIN secretaria x ON x.id = a.secretaria_id WHERE a.usuario_id = u.id AND a.retirado_em IS NULL LIMIT 1) AS aprova_em "
            "FROM usuario u LEFT JOIN secretaria s ON s.id = u.secretaria_id WHERE u.apagada_em IS NULL ORDER BY lower(u.nome), u.id",
            {"central": quem.papel == "central", "quem": quem.id}).fetchall()]


def apagar_conta(con: db.Conexao, quem_id: int, alvo_id: int) -> dict[str, Any]:
    """Apaga de verdade a conta de um usuário: o nome, o e-mail, a senha e o que mais disser quem ele é saem do banco, e no lugar do nome ficam o cargo e a secretaria.
    A linha fica, porque o histórico das compras aponta para ela. O alcance é o mesmo de mudar_usuario: a conta do setor de compras e a de fora do alcance levam
    AcessoNegado. Não há volta. `nos_textos` falso quer dizer que o nome ficou escrito em algum documento (nome de uma palavra só, ou que aparece no de outra conta), e espera em nomes_que_ficaram."""
    quem = quem_cuida(con, quem_id)
    if isinstance(alvo_id, bool) or not isinstance(alvo_id, int):
        raise CadastroInvalido("o usuario que sai tem de vir pelo numero")
    alcance = "TRUE" if quem.papel == "central" else "secretaria_id = %(dela)s AND NOT cria_acessos AND id <> %(quem)s"
    with acao_do_usuario(con, quem_id) as a:
        dele = a.execute(f"SELECT id FROM usuario WHERE id = %(alvo)s AND papel = 'secretaria' AND apagada_em IS NULL AND {alcance}",
                         {"alvo": alvo_id, "dela": quem.secretaria_id, "quem": quem.id}).fetchone()
        if dele is None:
            raise AcessoNegado("usuario fora do alcance de quem pede")
        a.execute("RESET ROLE")          # o alcance já foi conferido pela regra do banco, e quem apaga é a função do dono (migração 0060)
        return a.execute("SELECT apagar_conta(%s, %s) AS r", (alvo_id, db.agora_iso())).fetchone()["r"]


def _quem_ve_tudo(con: db.Conexao, quem_id: int) -> Usuario:
    quem = quem_cuida(con, quem_id)
    if quem.papel != "central":      # os trechos são de compras de todas as secretarias
        raise AcessoNegado("so o setor de compras confere os nomes que ficaram")
    return quem


def quantos_nomes_ficaram(con: db.Conexao, quem_id: int) -> int:
    """Quantos nomes de contas apagadas esperam alguém do setor de compras. Para os outros perfis, zero."""
    quem = quem_cuida(con, quem_id)
    return con.execute("SELECT count(*) AS n FROM usuario WHERE prefeitura_id = %s AND nome_que_ficou IS NOT NULL", (quem.prefeitura_id,)).fetchone()["n"] if quem.papel == "central" else 0


def nomes_que_ficaram(con: db.Conexao, quem_id: int) -> list[dict[str, Any]]:
    """Os nomes de contas apagadas que continuam escritos nas compras, cada um com todos os trechos em que aparece (migração 0060)."""
    nomes: dict[int, dict[str, Any]] = {}
    for l in con.execute("SELECT conta, nome, compra, trecho FROM nomes_que_ficaram(%s)", (_quem_ve_tudo(con, quem_id).prefeitura_id,)).fetchall():
        nomes.setdefault(l["conta"], {"conta": l["conta"], "nome": l["nome"], "trechos": []})["trechos"].append({"compra": l["compra"], "trecho": l["trecho"]})
    return list(nomes.values())


def decidir_o_que_ficou(con: db.Conexao, quem_id: int, conta_id: int, *, quantos: int, sai: bool) -> bool:
    """Tira o nome de todos os trechos que a pessoa viu, ou o deixa. Falso quando os trechos mudaram desde então, e aí nada é gravado."""
    quem = _quem_ve_tudo(con, quem_id)
    with db.escrever(con):
        return con.execute("SELECT decidir_o_que_ficou(%s, %s, %s, %s) AS r", (quem.prefeitura_id, conta_id, quantos, sai)).fetchone()["r"]


def cadastrar_usuario(con: db.Conexao, quem_id: int, *, email: str, nome: str, papel: str, senha_clara: str,
                      secretaria: str | None = None, cria_acessos: bool = False) -> int:
    """Quem cuida dos usuários cria um. Diferente de criar_usuario (do dono, upsert), isto só insere: e-mail que
    já existe levanta EmailJaCadastrado e nada é trocado. O central cria qualquer um na própria prefeitura, e só ele cria já com o poder de criar acessos. Quem tem esse
    poder cria só usuário comum, e só na própria secretaria: qualquer outro pedido dele leva AcessoNegado. A gravação roda no papel compras_acesso, e por isso o Postgres
    confere tudo de novo (migração 0054). O usuário nasce sem a permissão de ver o custo de IA."""
    quem = _quem_cuida(usuario_por_id(con, quem_id))
    if quem.papel != "central" and (papel != "secretaria" or cria_acessos is not False):
        raise AcessoNegado("quem cria os acessos da secretaria cria so usuario comum dela")
    email = _validar_o_basico_do_usuario(email, papel, secretaria)
    if cria_acessos is not False and (cria_acessos is not True or papel != "secretaria"):
        raise CadastroInvalido("so usuario de secretaria recebe o poder de criar acessos")
    nome = _nome("nome", nome)
    senha_guardada = hash_da_senha(senha_clara)
    try:
        with acao_do_usuario(con, quem_id) as a:
            secretaria_id = None
            if secretaria is not None:
                linha = a.execute("SELECT id FROM secretaria WHERE slug = %s", (secretaria,)).fetchone()
                if quem.papel != "central" and (linha is None or linha["id"] != quem.secretaria_id):
                    raise AcessoNegado("quem cria os acessos da secretaria cria so na dela")
                if linha is None:
                    raise CadastroInvalido(f"secretaria {secretaria!r} fora do cadastro desta prefeitura")
                secretaria_id = linha["id"]
            return a.execute(
                "INSERT INTO usuario (prefeitura_id, email, nome, senha_hash, papel, secretaria_id, cria_acessos) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (quem.prefeitura_id, email, nome, senha_guardada, papel, secretaria_id, cria_acessos)).fetchone()["id"]
    except psycopg.errors.UniqueViolation:
        raise EmailJaCadastrado("ja existe usuario com este e-mail") from None


DOCUMENTOS_QUE_ALGUEM_APROVA = ("estudo_tecnico", "termo_de_referencia")


def nomear_aprovador(con: db.Conexao, quem_id: int, alvo_id: int, *, tipos: list[str], secretaria: str | None = None) -> None:
    """Diz o que a pessoa aprova: o estudo técnico, o termo de referência, os dois ou nada (lista vazia). O usuário de secretaria aprova só os da secretaria dele, e o do setor de
    compras, os da `secretaria` escolhida. Nomeia quem cuida dos usuários: o central, qualquer pessoa, e quem tem o poder na secretaria, só a gente dela."""
    quem = _quem_cuida(usuario_por_id(con, quem_id))
    if not isinstance(tipos, list) or set(tipos) - set(DOCUMENTOS_QUE_ALGUEM_APROVA):
        raise CadastroInvalido(f"a pessoa aprova so estes documentos: {DOCUMENTOS_QUE_ALGUEM_APROVA}")
    alvo = usuario_por_id(con, alvo_id) if isinstance(alvo_id, int) and not isinstance(alvo_id, bool) else None
    if alvo is None or alvo.prefeitura_id != quem.prefeitura_id or (quem.papel != "central" and alvo.secretaria_id != quem.secretaria_id):
        raise AcessoNegado("usuario fora do alcance de quem pede")
    with acao_do_usuario(con, quem_id) as a:
        linha = {"id": alvo.secretaria_id} if alvo.papel == "secretaria" else a.execute("SELECT id FROM secretaria WHERE slug = %s", (secretaria,)).fetchone()
        if linha is None:
            raise CadastroInvalido("escolha a secretaria dos documentos que a pessoa aprova")
        agora = db.agora_iso()
        # quem é do setor de compras aprova por uma secretaria de cada vez: escolher outra troca a de antes
        a.execute("UPDATE aprovador_do_documento SET retirado_em = %s WHERE usuario_id = %s AND retirado_em IS NULL AND (secretaria_id <> %s OR tipo <> ALL(%s))",
                  (agora, alvo.id, linha["id"], tipos))
        for tipo in dict.fromkeys(tipos):
            a.execute("INSERT INTO aprovador_do_documento (usuario_id, secretaria_id, tipo, nomeado_por, nomeado_em) VALUES (%s, %s, %s, %s, %s) "
                      "ON CONFLICT (secretaria_id, tipo, usuario_id) WHERE retirado_em IS NULL DO NOTHING", (alvo.id, linha["id"], tipo, quem.id, agora))


def _sessoes_desde_agora() -> int:
    """A hora desde a qual as sessões valem: o segundo seguinte. A sessão guarda a hora em segundos inteiros, e a que abriu no mesmo segundo da troca é de antes dela."""
    return int(time.time()) + 1


def _com_a_senha_nova(senha_clara: str) -> dict[str, Any]:
    """O que muda na linha quando a senha é trocada: a guardada, os erros voltam a zero, e a sessão aberta antes desta hora não vale mais."""
    return {"senha_hash": hash_da_senha(senha_clara), "erros_seguidos": 0, "bloqueado_ate": None, "sessoes_valem_desde": _sessoes_desde_agora()}


def trocar_a_propria_senha(con: db.Conexao, quem_id: int, *, atual: str, nova: str, agora: dt.datetime | None = None) -> int:
    """A pessoa troca a senha dela mesma, de qualquer perfil, dizendo a atual. A atual errada conta como erro de entrada, com a mesma espera de 15 minutos na quinta: quem
    achou um computador aberto não fica tentando. Devolve a hora desde a qual as sessões valem, e a tela abre com ela a sessão nova de quem trocou."""
    agora = agora or _agora()
    if isinstance(quem_id, bool) or not isinstance(quem_id, int):
        raise AcessoNegado("usuario fora do cadastro")
    with db.escrever(con):
        linha = con.execute("SELECT id, senha_hash, erros_seguidos, bloqueado_ate FROM usuario WHERE id = %s AND apagada_em IS NULL AND acesso_bloqueado_em IS NULL FOR UPDATE",
                            (quem_id,)).fetchone()
        if linha is None:
            raise AcessoNegado("usuario fora do cadastro")
        _espera_acabou(linha, agora)
        if senha_confere(atual if isinstance(atual, str) else "", linha["senha_hash"]):
            if nova == atual:
                raise CadastroInvalido("a senha nova e igual a atual")
            campos = _com_a_senha_nova(nova)
            con.execute(f"UPDATE usuario SET {', '.join(f'{c} = %({c})s' for c in campos)} WHERE id = %(id)s", {**campos, "id": linha["id"]})
            return campos["sessoes_valem_desde"]
        _contar_o_erro(con, linha, agora)
    raise SenhaAtualErrada("a senha atual nao confere")


def identificar_usuario(con: db.Conexao, quem_id: int, alvo_id: int, *, cargo: str, matricula: str, portaria: str = "") -> None:
    """Grava o cargo, a matrícula e a portaria de nomeação, que saem com o nome da pessoa nos documentos da compra (mudança 0062). Vazio apaga. Vale o mesmo alcance de nomear_aprovador: o central,
    qualquer pessoa, e quem tem o poder na secretaria, só a gente dela."""
    quem = _quem_cuida(usuario_por_id(con, quem_id))
    limpos = {}
    for nome, valor, maximo in (("cargo", cargo, 120), ("matrícula", matricula, 30), ("portaria", portaria, 120)):
        limpos[nome] = " ".join(valor.split()) if isinstance(valor, str) else ""
        if not isinstance(valor, str) or len(limpos[nome]) > maximo:
            raise CadastroInvalido(f"{'o' if nome == 'cargo' else 'a'} {nome} pode ter até {maximo} letras e números")
    alvo = usuario_por_id(con, alvo_id) if isinstance(alvo_id, int) and not isinstance(alvo_id, bool) else None
    if alvo is None or alvo.prefeitura_id != quem.prefeitura_id or (quem.papel != "central" and alvo.secretaria_id != quem.secretaria_id):
        raise AcessoNegado("usuario fora do alcance de quem pede")
    with acao_do_usuario(con, quem_id) as a:
        if a.execute("SELECT compras_identifica_usuario(%s, %s, %s, %s) AS id", (alvo.id, *(limpos[c] or None for c in ("cargo", "matrícula", "portaria")))).fetchone()["id"] is None:
            raise AcessoNegado("usuario fora do alcance de quem pede")


def mudar_usuario(con: db.Conexao, quem_id: int, alvo_id: int, *, cria_acessos: bool | None = None, bloqueado: bool | None = None,
                  senha_clara: str | None = None) -> None:
    """Uma mudança por vez num usuário que já existe: dar ou tirar o poder de criar acessos, bloquear ou desbloquear, ou trocar a senha.
    O poder só o central dá e tira. O bloqueio e a senha são do central, para qualquer usuário de secretaria, e de quem tem o poder, só para o usuário comum da própria
    secretaria. Usuário central, usuário de outra secretaria e outro que tem o poder ficam fora do alcance dele, e a resposta é a mesma de usuário que não existe.
    A senha de outra pessoa do setor de compras o central também troca (migração 0060). A dele mesmo ele troca em trocar_a_propria_senha, dizendo a atual, e a da conta da
    Bring, que vê o custo de IA, só o dono dela troca.
    O bloqueio vale na hora: usuario_por_id deixa de achar quem está bloqueado. A troca da senha derruba as sessões abertas antes dela."""
    quem = _quem_cuida(usuario_por_id(con, quem_id))
    if sum(x is not None for x in (cria_acessos, bloqueado, senha_clara)) != 1:
        raise CadastroInvalido("uma mudanca por vez: o poder de criar acessos, o bloqueio ou a senha")
    if cria_acessos is not None and quem.papel != "central":
        raise AcessoNegado("so o usuario central da e tira o poder de criar acessos")
    if any(x is not None and not isinstance(x, bool) for x in (cria_acessos, bloqueado)):
        raise CadastroInvalido("a mudanca tem de ser verdadeiro ou falso")
    if isinstance(alvo_id, bool) or not isinstance(alvo_id, int):
        raise CadastroInvalido("o usuario que muda tem de vir pelo numero")
    if senha_clara is not None:
        campos: dict[str, Any] = _com_a_senha_nova(senha_clara)
    elif bloqueado is not None:
        campos = {"acesso_bloqueado_em": db.agora_iso() if bloqueado else None, **({"sessoes_valem_desde": _sessoes_desde_agora()} if bloqueado else {})}
    else:
        campos = {"cria_acessos": cria_acessos}
    alcance = "papel = 'secretaria'" + ("" if quem.papel == "central" else " AND secretaria_id = %(dela)s AND NOT cria_acessos AND id <> %(quem)s")
    if senha_clara is not None and quem.papel == "central":
        alcance += " OR (papel = 'central' AND NOT ve_custo AND id <> %(quem)s)"
    with acao_do_usuario(con, quem_id) as a:
        mudou = a.execute(f"UPDATE usuario SET {', '.join(f'{c} = %({c})s' for c in campos)} WHERE id = %(alvo)s AND apagada_em IS NULL AND ({alcance}) RETURNING id",
                          {**campos, "alvo": alvo_id, "dela": quem.secretaria_id, "quem": quem.id}).fetchone()
        if mudou is None:
            raise AcessoNegado("usuario fora do alcance de quem pede")


def semear_usuarios(con: db.Conexao, usuarios: list[Mapping[str, Any]], prefeitura: str) -> int:
    """Cria os usuários de um arquivo de exemplo (instancias/compras_piloto_usuarios_exemplo.json)."""
    for u in usuarios:
        criar_usuario(con, prefeitura=prefeitura, email=u["email"], nome=u["nome"], papel=u["papel"],
                      senha_clara=u["senha"], secretaria=u.get("secretaria"))
    return len(usuarios)


# ---------------------------------------------------------------------------------------------------------
# Login.

def _agora() -> dt.datetime:
    return dt.datetime.now(db.FUSO)


def _usuario(linha: Mapping[str, Any]) -> Usuario:
    return Usuario(id=linha["id"], email=linha["email"], nome=linha["nome"], papel=linha["papel"],
                   prefeitura_id=linha["prefeitura_id"], secretaria_id=linha["secretaria_id"],
                   ve_custo=bool(linha["ve_custo"]), cria_acessos=bool(linha["cria_acessos"]))


# As três colunas da migração 0054, lidas pela linha inteira. Entre a troca do código e a migração, na publicação, elas ainda não existem, e o sistema segue como antes.
CRIA_ACESSOS = "COALESCE((to_jsonb(usuario) ->> 'cria_acessos')::boolean, FALSE) AS cria_acessos"
BLOQUEADO_EM = "to_jsonb(usuario) ->> 'acesso_bloqueado_em'"
SESSOES_DESDE = "COALESCE((to_jsonb(usuario) ->> 'sessoes_valem_desde')::bigint, 0) AS desde"


def usuario_por_id(con: db.Conexao, usuario_id: int) -> Usuario | None:
    """O usuário que pode usar o sistema agora. Quem está bloqueado conta como quem não existe, e por isso nenhuma operação responde a ele."""
    linha = con.execute(f"SELECT id, email, nome, papel, prefeitura_id, secretaria_id, ve_custo, {CRIA_ACESSOS} FROM usuario "
                        f"WHERE id = %s AND {BLOQUEADO_EM} IS NULL", (usuario_id,)).fetchone()
    return None if linha is None else _usuario(linha)


def _espera_acabou(linha: Mapping[str, Any], agora: dt.datetime) -> None:
    if linha["bloqueado_ate"] is not None and dt.datetime.fromisoformat(linha["bloqueado_ate"]) > agora:
        raise ContaBloqueada("conta bloqueada por erros seguidos de senha")


def _contar_o_erro(con: db.Conexao, linha: Mapping[str, Any], agora: dt.datetime) -> None:
    """Mais um erro de senha. No quinto seguido a conta espera MINUTOS_DE_BLOQUEIO minutos."""
    erros = linha["erros_seguidos"] + 1
    ate = (agora + dt.timedelta(minutes=MINUTOS_DE_BLOQUEIO)).isoformat(timespec="seconds") if erros >= ERROS_PARA_BLOQUEAR else None
    con.execute("UPDATE usuario SET erros_seguidos = %s, bloqueado_ate = COALESCE(%s, bloqueado_ate) WHERE id = %s", (0 if ate else erros, ate, linha["id"]))


def conferir_sessao(con: db.Conexao, sessao: Any) -> None:
    """A sessão que a tela diz ter ainda vale: a conta existe, o acesso não está bloqueado e ela abriu depois da última troca da senha. Senão a recusa é a de quem está fora do
    cadastro, e a tela fecha a sessão. A tela guarda o acesso por 60 segundos, e quem sabe na hora é o banco."""
    quem, aberta = (sessao.get("usuario_id"), sessao.get("aberta_em")) if isinstance(sessao, dict) else (None, None)
    linha = None if type(quem) is not int or type(aberta) is not int else con.execute(
        f"SELECT {BLOQUEADO_EM} AS bloqueado, {SESSOES_DESDE} FROM usuario WHERE id = %s", (quem,)).fetchone()
    if linha is None or linha["bloqueado"] or aberta < linha["desde"]:
        raise AcessoNegado("usuario fora do cadastro")


def sessoes_valem_desde(con: db.Conexao, usuario_id: int) -> int:
    return con.execute(f"SELECT {SESSOES_DESDE} FROM usuario WHERE id = %s", (usuario_id,)).fetchone()["desde"]


def conta_do_email(con: db.Conexao, email: Any) -> dict[str, int]:
    """De que conta é a tentativa de entrar que não deu certo, só para o registro de acesso. Vazio quando o e-mail está fora do cadastro. A tela não mostra a ninguém."""
    linha = con.execute("SELECT id FROM usuario WHERE email = %s", (email.strip().lower() if isinstance(email, str) else "",)).fetchone()
    return {"conta": linha["id"]} if linha else {}


def numero_da_prefeitura(con: db.Conexao, usuario_id: int) -> int:
    """O número, no banco, da prefeitura desta pessoa. Ele entra no nome da resposta guardada do modelo: o que uma prefeitura digitou nunca responde a outra."""
    usuario = usuario_por_id(con, usuario_id)
    if usuario is None:
        raise AcessoNegado("usuario fora do cadastro")
    return usuario.prefeitura_id


def autenticar(con: db.Conexao, email: str, senha_digitada: str, agora: dt.datetime | None = None) -> Usuario:
    """O usuário do par e-mail e senha. Erra de três jeitos, todos com a mesma recusa: e-mail que não existe, senha errada e
    conta bloqueada (esta com ContaBloqueada, só para o registro de acesso). Cinco senhas erradas seguidas bloqueiam a conta
    por 15 minutos, e o bloqueio vale mesmo para a senha certa. O e-mail que não existe e a conta bloqueada gastam o mesmo
    tempo de uma senha errada, e a tela responde igual aos três: nada diz se o e-mail está cadastrado."""
    agora = agora or _agora()
    chave = email.strip().lower() if isinstance(email, str) else ""
    texto = senha_digitada if isinstance(senha_digitada, str) else ""
    with db.escrever(con):
        linha = con.execute(
            f"SELECT id, email, nome, papel, prefeitura_id, secretaria_id, ve_custo, {CRIA_ACESSOS}, senha_hash, erros_seguidos, bloqueado_ate, {BLOQUEADO_EM} AS acesso_bloqueado_em "
            "FROM usuario WHERE email = %s FOR UPDATE", (chave,)).fetchone()
        if linha is None:
            senha_confere(texto, _HASH_FALSO)
            raise AcessoNegado("e-mail ou senha incorretos")
        certa = senha_confere(texto, linha["senha_hash"])       # antes da espera, para a conta bloqueada não responder mais depressa
        _espera_acabou(linha, agora)
        if certa:
            if linha["acesso_bloqueado_em"] is not None:
                raise AcessoFechado("acesso bloqueado por quem cuida dos usuarios")
            con.execute("UPDATE usuario SET erros_seguidos = 0, bloqueado_ate = NULL WHERE id = %s", (linha["id"],))
            return _usuario(linha)
        _contar_o_erro(con, linha, agora)
    raise AcessoNegado("e-mail ou senha incorretos")


# ---------------------------------------------------------------------------------------------------------
# Leitura e escrita em nome do usuário.

def dizer_ao_banco_quem_e(con: db.Conexao, usuario: Usuario) -> None:
    """Troca para o papel compras_acesso e escreve as variáveis que a regra de acesso lê, só até o fim da transação aberta."""
    con.execute("SET LOCAL ROLE compras_acesso")
    valores = (usuario.prefeitura_id, usuario.papel, usuario.secretaria_id, usuario.id, "sim" if usuario.cria_acessos else None)
    for nome, valor in zip(VARIAVEIS, valores, strict=True):
        con.execute("SELECT set_config(%s, %s, true)", (nome, "" if valor is None else str(valor)))


@contextlib.contextmanager
def visao_do_usuario(con: db.Conexao, usuario_id: int) -> Iterator[db.Conexao]:
    """Uma transação só de leitura, no papel compras_acesso, com o usuário dito ao banco. Dentro dela o Postgres devolve só
    as linhas que a regra de acesso permite a esse usuário. Termina sempre em ROLLBACK, e o papel volta ao de antes.
    Usuário que não existe levanta AcessoNegado."""
    if con.in_transaction:
        raise RuntimeError("visao_do_usuario abre a propria transacao")
    usuario = usuario_por_id(con, usuario_id)
    if usuario is None:
        raise AcessoNegado("usuario fora do cadastro")
    con.execute("BEGIN READ ONLY")
    try:
        dizer_ao_banco_quem_e(con, usuario)
        yield con
    finally:
        con.execute("ROLLBACK")


@contextlib.contextmanager
def leitura_do_sistema(con: db.Conexao, papel: str, prefeitura_id: int | None = None) -> Iterator[db.Conexao]:
    """Uma transação só de leitura do próprio sistema, quando não há uma pessoa pedindo: a rotina do dia e a tentativa de entrar com e-mail fora do cadastro. No ar, a
    regra de acesso por linha não devolve nenhuma prefeitura nem secretaria a quem não diz quem é. O papel é 'carga', que lê o cadastro inteiro (migração 0008), ou
    'fim_do_teste', que lê o de uma prefeitura só (migração 0060). Vale só dentro desta transação, que termina sempre em ROLLBACK."""
    if con.in_transaction:
        raise RuntimeError("leitura_do_sistema abre a propria transacao")
    con.execute("BEGIN READ ONLY")
    try:
        con.execute("SELECT set_config('app.papel', %s, true), set_config('app.prefeitura_id', %s, true)", (papel, "" if prefeitura_id is None else str(prefeitura_id)))
        yield con
    finally:
        con.execute("ROLLBACK")


@contextlib.contextmanager
def acao_do_usuario(con: db.Conexao, usuario_id: int) -> Iterator[db.Conexao]:
    """Uma transação de escrita em nome do usuário, com a trava de db.escrever e a mesma regra de acesso da leitura: o Postgres
    recusa a linha de processo que esse usuário não vê. Termina em COMMIT, ou em ROLLBACK quando o bloco levanta exceção, e nos
    dois casos o papel volta ao de antes. Usuário que não existe levanta AcessoNegado."""
    if con.in_transaction:
        raise RuntimeError("acao_do_usuario abre a propria transacao")
    with db.escrever(con):
        usuario = usuario_por_id(con, usuario_id)
        if usuario is None:
            raise AcessoNegado("usuario fora do cadastro")
        envio_unico.marcar(con)            # o mesmo envio da tela, chegando de novo, para aqui
        dizer_ao_banco_quem_e(con, usuario)
        yield con


def cascata(con: db.Conexao, usuario_id: int) -> dict[str, Any]:
    """O que o usuário alcança, na ordem da cascata: a prefeitura, o setor de compras, os sistemas (com quantos processos ele
    vê em cada um) e as secretarias que ele enxerga (todas para o central, só a dele para o de secretaria)."""
    quem = usuario_por_id(con, usuario_id)
    if quem is None:
        raise AcessoNegado("usuario fora do cadastro")
    with visao_do_usuario(con, usuario_id) as v:
        prefeitura = v.execute("SELECT slug, nome FROM prefeitura").fetchone()
        setor = v.execute("SELECT slug, nome FROM setor ORDER BY id").fetchone()
        if prefeitura is None or setor is None:
            raise AcessoNegado("usuario sem prefeitura ou setor no cadastro")
        sistemas = [dict(l) for l in v.execute(
            "SELECT s.slug, s.nome, s.descricao, s.ordem, "
            "(SELECT count(*) FROM processo p WHERE p.sistema_id = s.id) AS processos "
            "FROM sistema s ORDER BY s.ordem").fetchall()]
        secretarias = [dict(l) for l in v.execute(
            "SELECT slug, nome, administracao FROM secretaria ORDER BY nome").fetchall()]
    sessoes = con.execute(f"SELECT {SESSOES_DESDE} FROM usuario WHERE id = %s", (usuario_id,)).fetchone()["desde"]
    return {"usuario": {"nome": quem.nome, "papel": quem.papel, "ve_custo": quem.ve_custo, "cria_acessos": quem.cria_acessos, "sessoes_valem_desde": sessoes}, "prefeitura": dict(prefeitura), "setor": dict(setor), "sistemas": sistemas, "secretarias": secretarias}


def processos(con: db.Conexao, usuario_id: int, sistema_slug: str) -> dict[str, Any] | None:
    """Os processos de um sistema que o usuário pode ver, com a secretaria e a etapa de cada um. Sistema que não existe devolve
    None."""
    with visao_do_usuario(con, usuario_id) as v:
        sistema = v.execute("SELECT id, slug, nome, descricao FROM sistema WHERE slug = %s", (sistema_slug,)).fetchone()
        if sistema is None:
            return None
        linhas = [dict(l) for l in v.execute(
            f"SELECT {COLUNAS_DO_PROCESSO} FROM {TABELAS_DO_PROCESSO} WHERE p.sistema_id = %s "
            "ORDER BY p.criado_em DESC, p.id DESC", (sistema["id"],)).fetchall()]
    return {"sistema": {"slug": sistema["slug"], "nome": sistema["nome"], "descricao": sistema["descricao"]},
            "processos": linhas}


def registrar_processo(con: db.Conexao, *, sistema: str, secretaria: str, referencia: str, titulo: str,
                       situacao: str = "aberto") -> int:
    """Grava um processo de uma secretaria num sistema da mesma prefeitura (escrita do dono do banco, para as cargas dos passos
    seguintes). Os slugs se repetem entre prefeituras, e a secretaria diz de qual delas é o sistema. Só vale para slug de
    secretaria único no banco: quando duas prefeituras tiverem a mesma, quem carrega precisa de outra entrada."""
    with db.escrever(con):
        linha = con.execute(
            "SELECT si.id AS sistema_id, se.id AS secretaria_id FROM secretaria se "
            "JOIN setor st ON st.prefeitura_id = se.prefeitura_id JOIN sistema si ON si.setor_id = st.id "
            "WHERE si.slug = %s AND se.slug = %s", (sistema, secretaria)).fetchone()
        if linha is None:
            raise CadastroInvalido("sistema ou secretaria fora do cadastro")
        return con.execute(
            "INSERT INTO processo (sistema_id, secretaria_id, referencia, titulo, situacao, criado_em) "
            "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (sistema_id, secretaria_id, referencia) DO UPDATE SET "
            "titulo = EXCLUDED.titulo, situacao = EXCLUDED.situacao RETURNING id",
            (linha["sistema_id"], linha["secretaria_id"], referencia, titulo, situacao, db.agora_iso())).fetchone()["id"]
