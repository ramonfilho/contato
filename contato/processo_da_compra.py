"""O processo de cada compra, do pedido da secretaria até a assinatura (item 0.5 do fluxo da compra, 19/12/2026).

Entrada: o usuário que age (o id que o login devolveu), o processo e o que ele faz com ele.
Processamento: o processo nasce na etapa do pedido e anda por movimentos. O avanço leva a uma etapa posterior, que quem
chama diz qual é, porque a compra direta não passa por todas. A devolução leva a uma etapa anterior e só existe com motivo. A
assinatura fecha a última etapa, e depois dela o processo não anda mais. Nenhum movimento é apagado nem corrigido. O setor
central liga ao processo a compra que saiu no portal (compra_publicada_do_orgao), e só a compra de órgão da prefeitura do
processo (migração 0018: o CNPJ na lista orgao_do_cliente, e a prefeitura dona dessa lista).
Saída: o processo com a etapa em que está, o histórico com a data de cada movimento e o motivo de cada devolução, e as compras
publicadas que saíram dele.

Toda leitura e toda escrita acontecem em nome do usuário, com a regra de acesso por linha do banco (acesso_do_piloto.py): o
processo de outra secretaria responde igual ao processo que não existe. As tabelas são das migrações 0014 e 0018 do banco do
piloto, e as operações processo.* e prova.processo ficam na função do banco (contato/lambdas/compras_banco.py). Qual papel pode
mover em cada etapa ainda não está decidido (passos 6.2 e 9.1.1): hoje quem vê o processo pode mover, e o movimento guarda quem foi.

`prova` é a prova no banco do ar sem deixar resto: grava, lê e tenta o acesso cruzado numa transação só, que termina sempre em
ROLLBACK, e devolve o que viu em cada passo.
"""
from __future__ import annotations

import dataclasses
import hashlib
import secrets
from decimal import Decimal, InvalidOperation
from collections.abc import Callable
from typing import Any

import psycopg

from contato import acesso_do_piloto, db, ia_sem_resposta
from contato.cpf_no_texto import sem_cpf

TAMANHO_DA_REFERENCIA = 80
TAMANHO_DO_TITULO = 300
TAMANHO_DO_MOTIVO = 2000
FORA_DO_ALCANCE = "processo fora do alcance do usuario"  # a mesma frase para o de outra secretaria e o que não existe
COMPRA_DE_FORA = "compra publicada fora das compras da prefeitura do processo"
COLUNAS_DA_COMPRA = ("chave_origem", "unidade", "ano_da_compra", "numero_da_compra", "processo", "modalidade_nome", "objeto",
                     "valor_estimado", "valor_final", "situacao", "cancelada", "publicada_em", "link_do_portal")


# até o edital ficar pronto, a compra só anda pela página dela (compra_em_andamento.andar), que confere quem responde por cada etapa. Os movimentos soltos valem daqui em diante
PRIMEIRA_ETAPA_FORA_DA_PAGINA = "publicacao-e-disputa"
ANDA_PELA_PAGINA = "ate o edital ficar pronto, a compra so anda pela pagina dela (compra.andar)"
FALTAM_OS_NUMEROS = "faltam os numeros do edital, que se gravam no Pronto para publicar (compra.deixar_pronta)"
SISTEMA_DO_PEDIDO = "edital-com-ia"  # o produto de redação e tramitação (passos 2 a 10 do fluxo): o pedido é o primeiro passo dele
MAXIMO_DE_ITENS_DO_PEDIDO = 50
QUANTIDADE_MAXIMA = Decimal(10) ** 9


class ProcessoInvalido(ValueError):
    """Pedido que a regra do processo recusa: etapa fora da ordem, devolução sem motivo, processo fora do alcance."""


class ItemPorConferir(ProcessoInvalido):
    """O item de alguma linha não foi escolhido para o texto dela. `linhas` são os lugares dessas linhas no pedido, a partir de 0."""

    def __init__(self, linhas: list[int]) -> None:
        super().__init__("o item de alguma linha ainda nao foi escolhido para o texto dela")
        self.linhas = linhas


def _ha_onde_gravar(a: Any) -> bool:
    """A coluna sem_ia chega com a migração 0077. Até ela rodar, o pedido abre sem dizer que a IA não respondeu."""
    return bool(a.execute("SELECT to_regclass('troca_do_item') IS NOT NULL AS tem").fetchone()["tem"])


def _campo(nome: str, valor: Any, maximo: int) -> str:
    if not isinstance(valor, str) or not 1 <= len(valor.strip()) <= maximo:
        raise ProcessoInvalido(f"{nome} tem de ser um texto de 1 a {maximo} caracteres")
    return valor.strip()


# ---------------------------------------------------------------------------------------------------------
# O que cada operação faz, numa conexão que já diz ao banco quem é o usuário (acao_do_usuario, visao_do_usuario ou a prova).

def _abrir_em(a: db.Conexao, *, sistema: str, secretaria: str, referencia: str, titulo: str) -> int:
    onde = a.execute("SELECT si.id AS sistema_id, se.id AS secretaria_id FROM sistema si, secretaria se "
                     "WHERE si.slug = %s AND se.slug = %s", (sistema, secretaria)).fetchone()
    if onde is None:
        raise ProcessoInvalido("sistema ou secretaria fora do alcance do usuario")
    novo = a.execute(
        "INSERT INTO processo (sistema_id, secretaria_id, referencia, titulo, criado_em) VALUES (%s, %s, %s, %s, %s) "
        "ON CONFLICT (sistema_id, secretaria_id, referencia) DO NOTHING RETURNING id",
        (onde["sistema_id"], onde["secretaria_id"], referencia, titulo, db.agora_iso())).fetchone()
    if novo is None:
        raise ProcessoInvalido("a secretaria ja tem um processo com essa referencia")
    return novo["id"]


def _mover_em(a: db.Conexao, usuario_id: int, processo_id: int, tipo: str, para_etapa: str | None, motivo: str | None) -> dict[str, Any]:
    atual = a.execute(f"SELECT m.tipo, e.slug, e.passo FROM {acesso_do_piloto.TABELAS_DO_PROCESSO} WHERE p.id = %s",
                      (processo_id,)).fetchone()
    if atual is None:
        raise ProcessoInvalido(FORA_DO_ALCANCE)
    if atual["tipo"] == "assinatura":
        raise ProcessoInvalido("o processo ja foi assinado e nao anda mais")
    passos = {l["slug"]: l["passo"] for l in a.execute("SELECT slug, passo FROM etapa_do_processo").fetchall()}
    if tipo == "assinatura":
        para_etapa = atual["slug"]
        if atual["passo"] != max(passos.values()):
            raise ProcessoInvalido("so a ultima etapa recebe a assinatura")
    elif para_etapa not in passos:
        raise ProcessoInvalido(f"etapa fora da lista: {sorted(passos, key=passos.__getitem__)}")
    elif tipo == "avanco" and passos[para_etapa] <= atual["passo"]:
        raise ProcessoInvalido(f"o processo esta em {atual['slug']}, e o avanco so leva a uma etapa posterior")
    elif tipo == "devolucao" and passos[para_etapa] >= atual["passo"]:
        raise ProcessoInvalido(f"o processo esta em {atual['slug']}, e a devolucao so leva a uma etapa anterior")
    feito_em = db.agora_iso()
    a.execute("INSERT INTO movimento_do_processo (processo_id, tipo, de_etapa, para_etapa, motivo, usuario_id, feito_em) "
              "VALUES (%s, %s, %s, %s, %s, %s, %s)", (processo_id, tipo, atual["slug"], para_etapa, motivo, usuario_id, feito_em))
    return {"id": processo_id, "etapa": para_etapa, "feito_em": feito_em}


def _ligar_em(a: db.Conexao, usuario_id: int, processo_id: int, chave_compra: str) -> bool:
    if a.execute("SELECT 1 FROM processo WHERE id = %s", (processo_id,)).fetchone() is None:
        raise ProcessoInvalido(FORA_DO_ALCANCE)
    if not a.execute("SELECT compra_e_da_prefeitura_do_processo(%s, %s) AS cabe", (chave_compra, processo_id)).fetchone()["cabe"]:
        raise ProcessoInvalido(COMPRA_DE_FORA)
    entrou = a.execute(
        "INSERT INTO compra_publicada_do_processo (processo_id, chave_compra, usuario_id, ligada_em) VALUES (%s, %s, %s, %s) "
        "ON CONFLICT (processo_id, chave_compra) DO NOTHING RETURNING processo_id",
        (processo_id, chave_compra, usuario_id, db.agora_iso())).fetchone()
    return entrou is not None


def _ler_em(v: db.Conexao, processo_id: int) -> dict[str, Any] | None:
    processo = v.execute(
        f"SELECT {acesso_do_piloto.COLUNAS_DO_PROCESSO}, si.slug AS sistema FROM {acesso_do_piloto.TABELAS_DO_PROCESSO} "
        "JOIN sistema si ON si.id = p.sistema_id WHERE p.id = %s", (processo_id,)).fetchone()
    if processo is None:
        return None
    historico = [dict(l) for l in v.execute(
        "SELECT tipo, de_etapa, para_etapa, motivo, feito_em FROM movimento_do_processo WHERE processo_id = %s ORDER BY id",
        (processo_id,)).fetchall()]
    ligadas = {l["chave_compra"]: l["ligada_em"] for l in v.execute(
        "SELECT chave_compra, ligada_em FROM compra_publicada_do_processo WHERE processo_id = %s", (processo_id,)).fetchall()}
    return {"processo": dict(processo), "historico": historico, "ligadas": ligadas}


# ---------------------------------------------------------------------------------------------------------
# As operações, cada uma na própria transação em nome do usuário.

def abrir(con: db.Conexao, usuario_id: int, *, sistema: str, secretaria: str, referencia: str, titulo: str) -> dict[str, Any]:
    """Abre o processo de uma secretaria, na etapa do pedido. A secretaria abre o dela, e o setor central abre por qualquer uma."""
    referencia = _campo("referencia", referencia, TAMANHO_DA_REFERENCIA)
    titulo = _campo("titulo", titulo, TAMANHO_DO_TITULO)
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        novo = _abrir_em(a, sistema=sistema, secretaria=secretaria, referencia=referencia, titulo=titulo)
    return {"id": novo, "etapa": acesso_do_piloto.ETAPA_INICIAL}


def _mover(con: db.Conexao, usuario_id: int, processo_id: int, tipo: str, para_etapa: str | None, motivo: str | None) -> dict[str, Any]:
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        _so_depois_do_edital(a, processo_id, para_etapa)
        return _mover_em(a, usuario_id, processo_id, tipo, para_etapa, motivo)


def _so_depois_do_edital(a: db.Conexao, processo_id: int, para_etapa: str | None) -> None:
    """Sem esta trava, quem vê a compra pulava a pesquisa de preços com um avanço, ou desfazia uma aprovação com uma devolução."""
    passos = {l["slug"]: l["passo"] for l in a.execute("SELECT slug, passo FROM etapa_do_processo").fetchall()}
    atual = a.execute(f"SELECT e.passo FROM {acesso_do_piloto.TABELAS_DO_PROCESSO} WHERE p.id = %s", (processo_id,)).fetchone()
    limite = passos[PRIMEIRA_ETAPA_FORA_DA_PAGINA]
    if atual is not None and (atual["passo"] < limite or passos.get(para_etapa or "", limite) < limite):
        raise ProcessoInvalido(ANDA_PELA_PAGINA)
    # quem grava a linha dos números é contato/publicacao_da_compra.py. O processo que nunca passou pelas páginas da compra não tem andamento nenhum, e a conta volta vazia
    if atual is not None and atual["passo"] == limite and a.execute("SELECT bool_or(etapa = %s AND acao = 'aprovou') AS numeros FROM andamento_da_compra WHERE processo_id = %s",
                                                                    (PRIMEIRA_ETAPA_FORA_DA_PAGINA, processo_id)).fetchone()["numeros"] is False:
        raise ProcessoInvalido(FALTAM_OS_NUMEROS)


def avancar(con: db.Conexao, usuario_id: int, processo_id: int, para_etapa: str) -> dict[str, Any]:
    return _mover(con, usuario_id, processo_id, "avanco", para_etapa, None)


def devolver(con: db.Conexao, usuario_id: int, processo_id: int, para_etapa: str, motivo: str) -> dict[str, Any]:
    return _mover(con, usuario_id, processo_id, "devolucao", para_etapa, _campo("motivo", motivo, TAMANHO_DO_MOTIVO))


def assinar(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any]:
    return _mover(con, usuario_id, processo_id, "assinatura", None, None)


def ligar_compra(con: db.Conexao, usuario_id: int, processo_id: int, chave_compra: str) -> dict[str, Any]:
    """Liga ao processo a compra que saiu no portal, pela chave dela. Só o setor central liga, e só compra de órgão da prefeitura
    do processo. Repetir a ligação não muda nada."""
    try:
        with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
            nova = _ligar_em(a, usuario_id, processo_id, chave_compra)
    except psycopg.errors.InsufficientPrivilege:
        raise ProcessoInvalido("so o setor central liga a compra publicada ao processo") from None
    return {"id": processo_id, "chave_compra": chave_compra, "nova": nova}


def listar(con: db.Conexao, usuario_id: int, limite: int = 200) -> list[dict[str, Any]]:
    """Os processos que o usuário pode ver, do mais novo ao mais velho, com o sistema, a secretaria e a etapa de cada um. Quem
    decide o que sai é a regra de acesso por linha do banco: a secretaria recebe só os dela e o setor central recebe os da
    prefeitura inteira. O limite corta a lista em 200 por padrão."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        return [dict(l) for l in v.execute(
            f"SELECT {acesso_do_piloto.COLUNAS_DO_PROCESSO}, si.slug AS sistema_slug, si.nome AS sistema "
            f"FROM {acesso_do_piloto.TABELAS_DO_PROCESSO} JOIN sistema si ON si.id = p.sistema_id "
            "ORDER BY p.criado_em DESC, p.id DESC LIMIT %s", (limite,)).fetchall()]


TAMANHO_DO_TEXTO_DO_PEDIDO = 500
TAMANHO_DA_UNIDADE = 40


def _itens_do_pedido(itens: Any) -> list[tuple[str | None, int | None, Decimal, str, str | None]]:
    """Os itens do pedido já conferidos no formato: de 1 a 50, cada um com tipo, código, quantidade maior que zero, o texto livre que a
    secretaria escreveu e a unidade que ela escolheu. O mesmo item pode vir em mais de uma linha (migração 0048). O tipo e o código são os do item em que o texto foi encaixado (ou
    que a pessoa trocou depois), e vêm os dois vazios quando o catálogo não tem o que ela pediu (migração 0056). A unidade falta só no pedido da página aberta antes de 26/12/2026."""
    if not isinstance(itens, list) or not 1 <= len(itens) <= MAXIMO_DE_ITENS_DO_PEDIDO:
        raise ProcessoInvalido(f"o pedido leva de 1 a {MAXIMO_DE_ITENS_DO_PEDIDO} itens")
    saida: list[tuple[str | None, int | None, Decimal, str, str | None]] = []
    for item in itens:
        if not isinstance(item, dict) or set(item) - {"unidade", "escolha", "sem_ia"} != {"tipo", "codigo", "quantidade", "texto"}:
            raise ProcessoInvalido("cada item do pedido leva tipo, codigo, quantidade, o texto escrito, a unidade e quem o escolheu")
        texto = item["texto"]
        if not isinstance(texto, str) or not 1 <= len(texto.strip()) <= TAMANHO_DO_TEXTO_DO_PEDIDO:
            raise ProcessoInvalido(f"o texto do item tem de ter de 1 a {TAMANHO_DO_TEXTO_DO_PEDIDO} caracteres")
        tipo, codigo, unidade = item["tipo"], item["codigo"], item.get("unidade")
        if (tipo, codigo) != (None, None) and (
                tipo not in ("material", "servico") or isinstance(codigo, bool) or not isinstance(codigo, int) or not 1 <= codigo < 2**31):
            raise ProcessoInvalido("item do pedido com tipo ou codigo fora do catalogo")
        if unidade is not None and (not isinstance(unidade, str) or not 1 <= len(unidade.strip()) <= TAMANHO_DA_UNIDADE):
            raise ProcessoInvalido(f"a unidade do item tem de ter de 1 a {TAMANHO_DA_UNIDADE} caracteres")
        if item.get("sem_ia") not in (None, *ia_sem_resposta.MOTIVOS):
            raise ProcessoInvalido("o motivo de a ia nao ter escolhido o item esta fora da lista")
        try:
            quantidade = Decimal(str(item["quantidade"]))
        except InvalidOperation:
            raise ProcessoInvalido("a quantidade tem de ser um numero") from None
        if not quantidade.is_finite() or not 0 < quantidade < QUANTIDADE_MAXIMA or quantidade != quantidade.quantize(Decimal("0.001")):
            raise ProcessoInvalido("a quantidade tem de ser maior que zero, com no maximo 3 casas decimais")
        saida.append((tipo, codigo, quantidade, texto.strip(), unidade.strip() if unidade else None))
    return saida


QUEM_ESCOLHE = ("sistema", "pessoa")


def _por_conferir(con: db.Conexao, usuario_id: int, itens: list[dict[str, Any]]) -> list[int]:
    """As linhas com item que ninguém escolheu para o texto delas (28/12/2026: a sugestão da busca entrou no pedido antes de a escolha do modelo chegar, e a cadeira de banho virou cadeira de
    locomoção). Cada item diz em `escolha` quem o escolheu ("sistema" ou "pessoa") e para qual texto. A pessoa pode ficar com o que quiser. O do sistema tem de ser o primeiro da resposta
    guardada daquele texto, quando ela já está guardada: a guarda não faz a página esperar, e pode chegar depois do pedido."""
    from contato import item_ja_escolhido, respostas_guardadas  # só aqui: quem não abre pedido não paga a importação
    faltam, do_sistema = [], {}
    for n, item in enumerate(itens):
        if item["codigo"] is None:
            continue
        quem, texto = item.get("escolha"), item["texto"].strip()
        if not isinstance(quem, dict) or set(quem) != {"por", "para"} or quem["por"] not in QUEM_ESCOLHE or not isinstance(quem["para"], str) or quem["para"].strip() != texto:
            faltam.append(n)
        elif quem["por"] == "sistema":
            do_sistema[n] = texto
    pessoa = acesso_do_piloto.usuario_por_id(con, usuario_id) if do_sistema else None
    textos, guardadas = list(dict.fromkeys(do_sistema.values())), {}
    for i in range(0, len(textos) if pessoa else 0, respostas_guardadas.MAXIMO_POR_VEZ):
        guardadas.update(item_ja_escolhido.ler(con, textos[i:i + respostas_guardadas.MAXIMO_POR_VEZ], pessoa.prefeitura_id))
    outro = [n for n, texto in do_sistema.items() if texto in guardadas and _qual(guardadas[texto]["itens"][0]) != _qual(itens[n])]
    return sorted([*faltam, *outro])


def _qual(item: dict[str, Any]) -> tuple[str, int]:
    return item["tipo"], item["codigo"]


def _titulo_do_pedido(linhas: list[tuple[str | None, int | None, str | None, Decimal, str, str | None]]) -> str:
    """Com a descrição do catálogo ou, no item que ele não tem, com o texto da secretaria, sem o CPF que ela possa ter escrito."""
    _, _, descricao, quantidade, texto_dela, _ = linhas[0]
    numero = f"{quantidade.normalize():f}".replace(".", ",")      # 1.125 no título seria lido como mil cento e vinte e cinco
    texto = f"Pedido de {numero} x {descricao or sem_cpf(texto_dela)}"
    if len(linhas) > 1:
        texto = f"{texto[:TAMANHO_DO_TITULO - 20]} e mais {len(linhas) - 1}"
    return texto[:TAMANHO_DO_TITULO]


def conferir_itens(con: db.Conexao, usuario_id: int, itens: Any) -> list[tuple[str | None, int | None, str | None, Decimal, str, str | None]]:
    """As linhas do pedido já conferidas com o catálogo, cada uma com a descrição dele: (tipo, codigo, descricao, quantidade, texto, unidade). Serve a quem abre o pedido e a quem troca o item dele."""
    conferidos = _itens_do_pedido(itens)
    achados = {(l["tipo"], l["codigo"]): l for l in con.execute(
        "SELECT tipo, codigo, descricao, situacao, fora_do_arquivo_em FROM item_do_catalogo_federal "
        "WHERE (tipo, codigo) IN (SELECT * FROM unnest(%s::text[], %s::int[]))",
        ([c[0] for c in conferidos], [c[1] for c in conferidos])).fetchall()}
    linhas = []
    for tipo, codigo, quantidade, texto, unidade in conferidos:
        if tipo is None:
            linhas.append((None, None, None, quantidade, texto, unidade))
            continue
        achado = achados.get((tipo, codigo))
        if achado is None:
            raise ProcessoInvalido(f"o item {codigo} ({tipo}) nao esta no catalogo")
        if achado["situacao"] != "ativo" or achado["fora_do_arquivo_em"] is not None:
            raise ProcessoInvalido(f"o item {codigo} ({tipo}) nao esta ativo no catalogo")
        linhas.append((tipo, codigo, achado["descricao"], quantidade, texto, unidade))
    if por_conferir := _por_conferir(con, usuario_id, itens):
        raise ItemPorConferir(por_conferir)
    return linhas


def abrir_pedido(con: db.Conexao, usuario_id: int, *, secretaria: str, itens: Any, pagina: str = "") -> dict[str, Any]:
    """O pedido da secretaria pelo catálogo (item 2.1 do fluxo): abre o processo na etapa do pedido, no sistema SISTEMA_DO_PEDIDO, e
    guarda cada item com a quantidade, tudo numa transação só em nome do usuário. A secretaria abre o dela e o setor central abre por
    qualquer uma, pela mesma regra de processo.abrir (a do outro responde igual ao que não existe). Cada item traz o texto livre da
    secretaria, a quantidade, a unidade e o item do catálogo em que o texto foi encaixado (contato/encaixe_no_catalogo.py). Só entra item ativo no
    catálogo federal, ou nenhum, quando ele não tem o que ela pediu, e só o que foi escolhido para aquele texto (_por_conferir). A referência é gerada (PED, o ano e seis caracteres), porque o servidor não a digita.
    `pagina` é o número da página aberta no navegador. O segundo clique dela com o mesmo pedido devolve o processo que o primeiro gravou: os seis
    caracteres saem da página e do pedido, e a trava de db.escrever faz o segundo esperar o primeiro. Outra página, ou outro pedido, abre outro."""
    linhas = conferir_itens(con, usuario_id, itens)
    conteudo = [(tipo, codigo, texto, quantidade, unidade) for tipo, codigo, _, quantidade, texto, unidade in linhas]
    assinatura = hashlib.sha256(repr((usuario_id, pagina, conteudo)).encode()).hexdigest() if pagina else secrets.token_hex(3)
    referencia = f"PED-{db.agora_iso()[:4]}-{assinatura[:6].upper()}"
    with acesso_do_piloto.acao_do_usuario(con, usuario_id) as a:
        antes = a.execute("SELECT p.id FROM processo p JOIN sistema si ON si.id = p.sistema_id JOIN secretaria se ON se.id = p.secretaria_id "
                          "WHERE si.slug = %s AND se.slug = %s AND p.referencia = %s", (SISTEMA_DO_PEDIDO, secretaria, referencia)).fetchone()
        if antes is not None:
            gravado = [(l["tipo"], l["codigo"], l["texto"], l["quantidade"], l["unidade"]) for l in a.execute(
                "SELECT tipo, codigo, texto, quantidade, unidade FROM item_do_pedido WHERE processo_id = %s ORDER BY id", (antes["id"],)).fetchall()]
            if gravado == conteudo:
                return {"id": antes["id"], "referencia": referencia, "etapa": acesso_do_piloto.ETAPA_INICIAL, "itens": len(linhas)}
            referencia = f"PED-{db.agora_iso()[:4]}-{secrets.token_hex(3).upper()}"      # os seis caracteres coincidiram com os de outro pedido
        novo = _abrir_em(a, sistema=SISTEMA_DO_PEDIDO, secretaria=secretaria, referencia=referencia, titulo=_titulo_do_pedido(linhas))
        for item, (tipo, codigo, descricao, quantidade, texto, unidade) in zip(itens, linhas, strict=True):
            sem_ia = {"sem_ia": item["sem_ia"]} if item.get("sem_ia") and _ha_onde_gravar(a) else {}          # só vai quando há o que gravar: nos minutos da publicação a coluna da migração 0077 ainda não existe
            a.execute(f"INSERT INTO item_do_pedido (processo_id, tipo, codigo, texto, descricao, quantidade, unidade{''.join(f', {c}' for c in sem_ia)}) VALUES (%s, %s, %s, %s, %s, %s, %s{', %s' * len(sem_ia)})",
                      (novo, tipo, codigo, texto, descricao, quantidade, unidade, *sem_ia.values()))
    return {"id": novo, "referencia": referencia, "etapa": acesso_do_piloto.ETAPA_INICIAL, "itens": len(linhas)}


def itens_do_pedido(con: db.Conexao, usuario_id: int, processo_id: int) -> list[dict[str, Any]]:
    """Os itens do pedido de um processo que o usuário vê (vazio para o que ele não vê: a regra de acesso por linha decide). O item que o catálogo não tem vem com
    tipo, código e descrição vazios, e o texto é o que vale."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        return [dict(l) for l in v.execute(
            "SELECT tipo, codigo, texto, descricao, quantidade, unidade FROM item_do_pedido WHERE processo_id = %s ORDER BY id", (processo_id,)).fetchall()]


def ler(con: db.Conexao, usuario_id: int, processo_id: int) -> dict[str, Any] | None:
    """O processo que o usuário pode ver, com a etapa, o histórico e as compras publicadas. Fora do alcance dele devolve None.
    As compras são lidas depois, pelas chaves que a regra de acesso deixou passar, como na busca do piloto."""
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        lido = _ler_em(v, processo_id)
    if lido is None:
        return None
    ligadas = lido.pop("ligadas")
    compras = con.execute(f"SELECT {', '.join(COLUNAS_DA_COMPRA)} FROM compra_publicada_do_orgao WHERE chave_origem = ANY(%s) "
                          "ORDER BY publicada_em, chave_origem", (list(ligadas),)).fetchall()
    return {**lido, "compras_publicadas": [{**dict(c), "objeto": sem_cpf(c["objeto"]), "ligada_em": ligadas[c["chave_origem"]]} for c in compras]}


# ---------------------------------------------------------------------------------------------------------
# A prova no banco do ar, sem resto.

MOTIVO_DA_PROVA = "Prova de gravacao: a cotacao passou de 6 meses."
COMPRA_DO_CLIENTE = ("SELECT c.chave_origem FROM compra_publicada_do_orgao c "
                     "JOIN orgao_do_cliente o ON o.cnpj = c.cnpj_orgao AND o.situacao = 'incluido' "
                     "ORDER BY c.publicada_em DESC NULLS LAST, c.chave_origem LIMIT 1")


def _tentar(con: db.Conexao, acao: Callable[[], Any]) -> str:
    """Roda a ação dentro de um SAVEPOINT e diz quem recusou: o programa, o banco, ou ninguém. Outro erro sobe."""
    con.execute("SAVEPOINT tentativa_da_prova")
    try:
        acao()
    except ProcessoInvalido as erro:
        con.execute("ROLLBACK TO SAVEPOINT tentativa_da_prova")
        return f"o programa recusou: {erro}"
    except psycopg.errors.InsufficientPrivilege as erro:
        con.execute("ROLLBACK TO SAVEPOINT tentativa_da_prova")
        return f"o banco recusou: {str(erro).splitlines()[0]}"
    con.execute("RELEASE SAVEPOINT tentativa_da_prova")
    return "aceitou"


def prova(con: db.Conexao, usuario_id: int, *, sistema: str, secretaria: str, outra: str) -> dict[str, Any]:
    """Prova no banco do ar que o processo grava e que outra secretaria não lê nem altera, sem deixar linha nenhuma.

    Numa transação só, com a trava de escrita: o usuário central abre um processo da `secretaria`, avança, devolve com motivo, liga
    a compra mais recente do cliente (se houver uma no banco) e lê tudo de volta. Depois as variáveis do banco passam a dizer
    "secretaria `outra`", com o mesmo usuário (assim ninguém cria usuário), e a prova tenta ler, avançar, devolver, ligar compra,
    mudar o título e apagar o histórico, pelo programa e por SQL direto. A transação termina em ROLLBACK em todo caminho, também no
    erro, e no fim uma leitura nova confere que o processo da prova não ficou. Devolve cada passo com o esperado, o visto e se bateu."""
    if con.in_transaction:
        raise RuntimeError("a prova abre a propria transacao")
    if secretaria == outra:
        raise ProcessoInvalido("a prova precisa de duas secretarias diferentes")
    referencia = f"prova-{secrets.token_hex(6)}"
    passos: list[dict[str, Any]] = []

    def anotar(passo: str, esperado: Any, visto: Any) -> None:
        passos.append({"passo": passo, "esperado": esperado, "visto": visto, "certo": esperado == visto})

    con.execute("BEGIN")
    try:
        con.execute(db.SQL_TRAVA)
        usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
        if usuario is None:
            raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
        if usuario.papel != "central":
            raise ProcessoInvalido("a prova roda com um usuario central")
        compra = con.execute(COMPRA_DO_CLIENTE).fetchone()  # antes de trocar o papel, que não lê as compras
        acesso_do_piloto.dizer_ao_banco_quem_e(con, usuario)
        alvo = con.execute("SELECT id FROM secretaria WHERE slug = %s", (outra,)).fetchone()
        if alvo is None:
            raise ProcessoInvalido(f"secretaria {outra!r} fora do alcance do usuario")

        # 1- Como o setor central: grava e lê de volta.
        pid = _abrir_em(con, sistema=sistema, secretaria=secretaria, referencia=referencia, titulo="Prova de gravacao, desfeita no fim")
        _mover_em(con, usuario.id, pid, "avanco", "conferencia", None)
        _mover_em(con, usuario.id, pid, "devolucao", "pesquisa-de-precos", MOTIVO_DA_PROVA)
        if compra is not None:
            anotar("central liga a compra mais recente do cliente", True, _ligar_em(con, usuario.id, pid, compra["chave_origem"]))
        lido = _ler_em(con, pid)
        anotar("central le a etapa", "pesquisa-de-precos", lido and lido["processo"]["etapa"])
        anotar("central le o historico", [("avanco", "pedido", "conferencia", None),
                                          ("devolucao", "conferencia", "pesquisa-de-precos", MOTIVO_DA_PROVA)],
               [(m["tipo"], m["de_etapa"], m["para_etapa"], m["motivo"]) for m in (lido or {}).get("historico", [])])
        anotar("central le a compra ligada", [] if compra is None else [compra["chave_origem"]], sorted((lido or {}).get("ligadas", {})))
        retrato = (lido or {}).get("historico"), (lido or {}).get("ligadas")

        # 2- Como a outra secretaria: nada aparece e nada entra.
        acesso_do_piloto.dizer_ao_banco_quem_e(con, dataclasses.replace(usuario, papel="secretaria", secretaria_id=alvo["id"]))
        anotar(f"{outra} le o processo pelo programa", None, _ler_em(con, pid))
        for tabela, coluna in (("processo", "id"), ("movimento_do_processo", "processo_id"), ("compra_publicada_do_processo", "processo_id")):
            anotar(f"{outra} conta as linhas de {tabela} por SQL direto", 0,
                   con.execute(f"SELECT count(*) AS n FROM {tabela} WHERE {coluna} = %s", (pid,)).fetchone()["n"])
        recusa = f"o programa recusou: {FORA_DO_ALCANCE}"
        chave = compra["chave_origem"] if compra is not None else "compra-inexistente"
        for passo, acao in (("avanca", lambda: _mover_em(con, usuario.id, pid, "avanco", "edital", None)),
                            ("devolve", lambda: _mover_em(con, usuario.id, pid, "devolucao", "pedido", "Tentativa de outra secretaria.")),
                            ("liga compra", lambda: _ligar_em(con, usuario.id, pid, chave))):
            anotar(f"{outra} {passo} pelo programa", recusa, _tentar(con, acao))
        agora = db.agora_iso()
        for passo, sql, valores in (
                ("grava movimento", "INSERT INTO movimento_do_processo (processo_id, tipo, de_etapa, para_etapa, usuario_id, feito_em) "
                                    "VALUES (%s, 'avanco', 'pesquisa-de-precos', 'edital', %s, %s)", (pid, usuario.id, agora)),
                ("liga compra", "INSERT INTO compra_publicada_do_processo (processo_id, chave_compra, usuario_id, ligada_em) "
                                "VALUES (%s, %s, %s, %s)", (pid, chave, usuario.id, agora))):
            visto = _tentar(con, lambda sql=sql, valores=valores: con.execute(sql, valores))
            anotar(f"{outra} {passo} por SQL direto", True, visto.startswith("o banco recusou") and "row-level security" in visto)
        for passo, sql in (("muda o titulo", "UPDATE processo SET titulo = 'x' WHERE id = %s"),
                           ("apaga o historico", "DELETE FROM movimento_do_processo WHERE processo_id = %s")):
            anotar(f"{outra} {passo} por SQL direto", True, _tentar(con, lambda sql=sql: con.execute(sql, (pid,))).startswith("o banco recusou"))

        # 3- De volta ao setor central: as tentativas não deixaram nada.
        acesso_do_piloto.dizer_ao_banco_quem_e(con, usuario)
        depois = _ler_em(con, pid)
        anotar("central le o mesmo historico e as mesmas compras depois das tentativas", True,
               depois is not None and (depois["historico"], depois["ligadas"]) == retrato)
    finally:
        con.execute("ROLLBACK")

    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        sobrou = v.execute("SELECT count(*) AS n FROM processo WHERE referencia = %s", (referencia,)).fetchone()["n"]
    anotar("depois do ROLLBACK, processos da prova que ficaram no banco", 0, sobrou)
    return {"ok": all(p["certo"] for p in passos), "desfeita": True, "referencia": referencia,
            "compra_usada": None if compra is None else compra["chave_origem"], "passos": passos}
