"""O registro de acesso do sistema de compras: quem entrou, quando, de que endereço, e o que abriu, mudou, baixou e aprovou (migração 0060, 27/12/2026).

Entra: cada pedido que chega à tela (contato/tela_do_piloto.py, função tratar), já com a resposta dada. Processa: do_pedido() resume o pedido numa linha de nomes fixos,
e gravar() completa a prefeitura e a secretaria de quem pediu. Sai: a página Registro de acesso (contato/tela_dos_acessos.py), para quem administra os acessos.

Senha, texto digitado e e-mail nunca entram na linha. O que vem do endereço da página só é gravado quando é um nome do próprio sistema ou um número, e a tabela recusa
qualquer outra coisa. A linha sai sozinha depois de 6 meses."""
from __future__ import annotations

import datetime as dt
import ipaddress
import re
import uuid
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from contato import aviso_de_lentidao, etapas_da_compra

if TYPE_CHECKING:
    from contato import db      # a tela usa só do_pedido, e não paga a carga do banco na partida a frio

O_QUE = {"entrou": "Entrou", "nao-entrou": "Tentou entrar e não conseguiu", "saiu": "Saiu", "abriu": "Abriu", "baixou": "Baixou", "mudou": "Mudou",
         "enviou": "Enviou", "aprovou": "Aprovou", "devolveu": "Devolveu", "recusado": "Pediu e o sistema recusou", "falhou": "Pediu e o sistema não respondeu"}
PASSOS_DA_COMPRA = ("enviou", "aprovou", "devolveu")
ENTRADA, SAIDA, OUTRA = "entrada", "saida", "outra"
# o nome de cada página no registro, e como ele aparece para quem lê. A página nova que não está aqui entra com o próprio endereço, que é nome do sistema
PAGINAS = {"compras": "Lista de compras", "compra": "Página da compra", "documento": "Documento da compra", "precos": "Pesquisa de preços", "novo-pedido": "Novo pedido", "completar": "Complete o pedido",
           "liberacoes": "As três liberações", "publicar": "Pronto para publicar",
           "compras-parecidas": "Compras parecidas", "busca": "Busca", "fornecedores": "Fornecedores", "plano-anual": "Plano anual", "usuarios": "Usuários",
           "acessos": "Registro de acesso", "dados-do-teste": "Dados do teste", "custo-de-ia": "Custo de IA", "minha-senha": "Minha senha", "privacidade": "Aviso de privacidade", "esqueci-a-senha": "Esqueci a senha", ENTRADA: "Entrada", SAIDA: "Botão Sair",
           OUTRA: "Endereço que não existe"}
ENDERECOS = {"/": "compras", "/processos": "compras", "/pedido": "novo-pedido", "/custo-ia": "custo-de-ia", "/documento/baixar": "documento", "/entrar": ENTRADA, "/sair": SAIDA}
# o que pode vir do pedido como detalhe: o documento e a etapa da compra, sempre com o nome fixo do sistema
DETALHES = {**{e.replace("_", "-"): n for e, n in etapas_da_compra.NOMES.items()},
            **{d.replace("_", "-"): n[0] for d, n in etapas_da_compra.NOMES_DOS_DOCUMENTOS.items()},
            "pedido": etapas_da_compra.NOMES["pedido"],
            "mapa-de-precos": "Mapa de preços", "folha-da-obra": "Folha dos papéis da engenharia", "todos": "Todos os documentos prontos"}      # os três só existem em /documento/baixar
# quem respondeu fora do setor de compras, na etapa das aprovações
DE_FORA_DO_SETOR = {"orcamento": "resposta do Orçamento", "juridico": "parecer do Jurídico", "ressalvas": "conferência das correções", "ordenador": "atestado do ordenador de despesas", "autoridade": "autorização da autoridade"}
# o que a pessoa fez nas páginas da compra, pelo nome fixo do botão. O que não está aqui aparece só como mudança da página
ACOES = {"compra": {"anotar": "Anotou o responsável, o prazo ou o número do SEI", "mudar-o-tipo": "Mudou o tipo da compra", "obra": "Anotou os papéis da engenharia"}, "precos": {"anotar": "Anotou na pesquisa de preços"},
         "documento": {"escrever": "Mandou escrever o documento", "de-novo": "Mandou escrever o documento de novo", "corrigir": "Corrigiu uma parte do documento",
                       "parte-de-novo": "Mandou escrever de novo uma parte do documento"},
         "compras-parecidas": {"escolher": "Escolheu a compra que serve de modelo", "sem-modelo": "Escolheu escrever sem modelo"}}
NADA_GRAVADO = re.compile(r"[?&]feito=andou(&|#|$)")      # a página da compra volta assim quando outra pessoa já tinha feito a compra andar
CABECALHO_DO_VISITANTE = "x-visitante-bring"      # quem põe é o site, com o endereço que a rede dele viu. O que vem de fora com este nome, o site apaga
NOME_FIXO = re.compile(r"[a-z][a-z0-9-]{0,59}\Z")
DETALHE = re.compile(r"[a-z0-9][a-z0-9-]{0,59}\Z")
NUMERO_DA_COMPRA = re.compile(r"[1-9][0-9]{0,8}\Z")
POR_PAGINA = 50
MAXIMO_DE_LINHAS = 20_000          # onde a conta da lista para
LINHAS_POR_ARQUIVO = 10_000        # a planilha sai por mês, e o mês maior que isto, em partes. Com nome e secretaria compridos, 10 mil linhas dão uns 4 MB, e a resposta de uma função da nuvem vai até 6 MB
CAMPOS = {"pedido", "quando", "o_que", "pagina", "resposta"}
OPCIONAIS = {"usuario_id", "endereco", "processo_id", "detalhe"}


class RegistroInvalido(ValueError):
    """A linha não tem o formato do registro. Nada é gravado."""


def endereco_valido(texto: Any) -> str | None:
    """O endereço de rede como o banco guarda, ou None quando o site não o disse ou disse outra coisa."""
    try:
        return str(ipaddress.ip_address(str(texto).strip()))
    except ValueError:
        return None


def _numero_da_compra(*lugares: Any) -> int | None:
    return next((int(str(n)) for n in lugares if n and NUMERO_DA_COMPRA.match(str(n))), None)


def _o_que(metodo: str, rota: str, resposta: Mapping[str, Any], acao: str) -> str:
    codigo = resposta["statusCode"]
    if rota == "/entrar":
        return "entrou" if codigo == 303 else "nao-entrou"
    if codigo >= 500:
        return "falhou"
    if codigo >= 400:
        return "recusado"
    if rota == "/sair":
        return "saiu"
    if "attachment" in str(resposta.get("headers", {}).get("content-disposition", "")):
        return "baixou"
    if metodo == "POST" and codigo == 303:
        if NADA_GRAVADO.search(str(resposta.get("headers", {}).get("location", ""))):
            return "recusado"
        return acao if acao in PASSOS_DA_COMPRA else "mudou"
    return "abriu"


def _detalhe(pagina: str, metodo: str, codigo: int, campos: Mapping[str, str], do_endereco: str | None) -> str | None:
    """O documento ou a etapa, e na frente o que a pessoa fez com ele, tudo em nome fixo. A resposta de fora do setor de compras vale mais que a etapa em que ela chega."""
    if metodo != "POST" or codigo != 303:
        return do_endereco
    if campos.get("acao") in PASSOS_DA_COMPRA:
        return campos.get("por") if campos.get("por") in DE_FORA_DO_SETOR else do_endereco
    acao = campos.get("acao", "").replace("_", "-")
    return "-".join(x for x in (acao, do_endereco) if x) if acao in ACOES.get(pagina, {}) else do_endereco


def do_pedido(*, metodo: str, rota: str, consulta: Mapping[str, str], campos: Mapping[str, str], resposta: Mapping[str, Any], dito: Mapping[str, Any] | None,
              usuario_id: int | None, endereco: str, quando: float) -> dict[str, Any] | None:
    """A linha de um pedido, ou None quando ele não entra no registro: o de quem não está dentro do sistema (fora a tentativa de entrar) e o pedaço que a página aberta
    busca sozinha. `dito` é o que o módulo da página quis dizer melhor (o_que e detalhe) e, na tentativa de entrar que não deu certo, de que conta ela é (conta).
    A linha passa pela fila da nuvem, e por isso o e-mail que a pessoa digitou não vai nela."""
    dito, codigo, cabecalhos = dito or {}, resposta["statusCode"], resposta.get("headers", {})
    tentou_entrar = (rota == "/entrar" or rota.startswith("/esqueci-a-senha")) and metodo == "POST"
    if not tentou_entrar and (usuario_id is None or rota == "/entrar" or rota.startswith("/esqueci-a-senha")):
        return None
    sozinha = campos.get("acao") in aviso_de_lentidao.SOZINHA.get(rota, ())
    if codigo < 400 and not dito and (sozinha or "1" in (consulta.get("pedaco"), campos.get("pedaco")) or str(cabecalhos.get("content-type", "")).startswith("application/json")):
        return None
    if tentou_entrar and usuario_id is None:
        usuario_id = dito.get("conta")
    primeiro = rota.strip("/").split("/")[0]
    nome = ENDERECOS.get("/" + primeiro, primeiro)
    if not NOME_FIXO.match(nome) or (nome not in PAGINAS and not 200 <= codigo < 300):
        nome = OUTRA                                       # endereço que não existe é texto de quem digitou, e só a página que abriu prova que existe
    do_endereco = [str(campos.get(c) or consulta.get(c) or "").replace("_", "-") for c in ("tipo", "etapa")]
    destino = re.search(r"[?&]processo=([0-9]{1,9})", str(cabecalhos.get("location", "")))      # a compra que acabou de nascer só aparece no caminho da volta
    linha = {"pedido": str(uuid.uuid4()), "quando": round(quando, 3), "o_que": dito.get("o_que") or _o_que(metodo, rota, resposta, campos.get("acao", "")),
             "pagina": nome, "resposta": codigo, "usuario_id": usuario_id, "endereco": endereco_valido(endereco),
             "detalhe": dito.get("detalhe") or _detalhe(nome, metodo, codigo, campos, next((d for d in do_endereco if d in DETALHES), None)),
             "processo_id": _numero_da_compra(campos.get("processo"), consulta.get("processo"), destino.group(1) if destino else None)}
    return {k: v for k, v in linha.items() if v is not None}


def gravar(con: db.Conexao, linha: Mapping[str, Any]) -> dict[str, bool]:
    """Grava uma linha. A mesma linha mandada duas vezes entra uma vez só. A prefeitura e a secretaria são as da conta, naquela hora."""
    if not CAMPOS <= set(linha) <= CAMPOS | OPCIONAIS:
        raise RegistroInvalido(f"o registro de acesso recebe {sorted(CAMPOS)} e, se quiser, {sorted(OPCIONAIS)}")
    if linha["o_que"] not in O_QUE or not NOME_FIXO.match(str(linha["pagina"])) or not DETALHE.match(str(linha.get("detalhe") or "x")):
        raise RegistroInvalido("o que houve, a pagina e o detalhe sao nomes fixos do sistema")
    try:
        quando = dt.datetime.fromtimestamp(float(linha["quando"]), dt.timezone.utc)
        pedido = uuid.UUID(str(linha["pedido"]))
    except (ValueError, TypeError, OverflowError, OSError):
        raise RegistroInvalido("a hora ou o numero do pedido estao fora do formato") from None
    if not dt.timedelta(days=-7) < quando - dt.datetime.now(dt.timezone.utc) < dt.timedelta(minutes=10):
        raise RegistroInvalido("a hora do pedido esta longe da hora do banco")
    conta = None
    if linha.get("usuario_id") is not None:
        conta = con.execute("SELECT id, prefeitura_id, secretaria_id FROM usuario WHERE id = %s", (linha["usuario_id"],)).fetchone()
    if conta is None:       # a tentativa com e-mail fora do cadastro é da prefeitura, quando só há uma: quem administra precisa ver que alguém está tentando
        from contato import acesso_do_piloto  # só aqui: quem grava é a função do banco

        with acesso_do_piloto.leitura_do_sistema(con, "carga") as v:
            uma = v.execute("SELECT min(id) AS id FROM prefeitura HAVING count(*) = 1").fetchone()
        conta = {"id": linha.get("usuario_id"), "prefeitura_id": uma["id"] if uma else None, "secretaria_id": None}
    entrou = con.execute(
        "INSERT INTO registro_de_acesso (pedido, quando, prefeitura_id, secretaria_id, usuario_id, endereco, o_que, pagina, processo_id, detalhe, resposta) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (pedido) DO NOTHING",
        (pedido, quando, conta["prefeitura_id"], conta["secretaria_id"], conta["id"], endereco_valido(linha.get("endereco")), linha["o_que"], linha["pagina"],
         linha.get("processo_id"), linha.get("detalhe"), linha["resposta"])).rowcount
    return {"gravou": entrou == 1}


def ler(con: db.Conexao, usuario_id: int, *, pessoa: int | None = None, o_que: str | None = None, de: str | None = None, ate: str | None = None,
        compra: str | None = None, pagina: int = 1, tudo: bool = False, meses: bool = False) -> dict[str, Any]:
    """As linhas que quem administra os acessos pode ver, da mais nova para a mais velha: 50 por página, ou LINHAS_POR_ARQUIVO para o arquivo (tudo). Com `meses`
    vem só quantas linhas cada mês tem, para a página de baixar. O usuário comum
    leva AcessoNegado, e o banco também não devolveria linha a ele. `total` para em MAXIMO_DE_LINHAS + 1, que quer dizer "mais do que isso"."""
    from contato import acesso_do_piloto  # só aqui: quem lê é a função do banco

    acesso_do_piloto.quem_cuida(con, usuario_id)
    if o_que is not None and o_que not in O_QUE:
        raise RegistroInvalido("o filtro do que foi feito nao existe")
    onde, valores = ["TRUE"], []
    for condicao, valor in (("r.usuario_id = %s", pessoa), ("r.o_que = %s", o_que), ("r.quando >= (%s::date)::timestamp AT TIME ZONE 'America/Sao_Paulo'", de),
                            ("r.quando < (%s::date + 1)::timestamp AT TIME ZONE 'America/Sao_Paulo'", ate),
                            ("strpos(lower(p.referencia), lower(%s)) > 0", compra)):
        if valor not in (None, ""):
            onde.append(condicao)
            valores.append(valor)
    # a compra só entra na conta quando o filtro é por ela: sem isso, contar meses de registro abriria cada compra uma vez
    das_linhas = "FROM registro_de_acesso r" + (" JOIN processo p ON p.id = r.processo_id" if compra else "") + " WHERE " + " AND ".join(onde)
    quantas = LINHAS_POR_ARQUIVO if tudo else POR_PAGINA
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        if meses:
            return {"meses": [dict(l) for l in v.execute(f"SELECT to_char(r.quando AT TIME ZONE 'America/Sao_Paulo', 'YYYY-MM') AS mes, count(*) AS linhas {das_linhas} GROUP BY 1 ORDER BY 1 DESC", valores).fetchall()]}
        total = v.execute(f"SELECT count(*) AS n FROM (SELECT 1 {das_linhas} LIMIT %s) x", (*valores, MAXIMO_DE_LINHAS + 1)).fetchone()["n"]
        paginas = max(1, -(-min(total, MAXIMO_DE_LINHAS) // POR_PAGINA))
        pagina = max(1, pagina) if tudo else min(max(1, pagina), paginas)
        linhas = [dict(l) for l in v.execute(
            f"SELECT to_char(x.quando AT TIME ZONE 'America/Sao_Paulo', 'DD/MM/YYYY HH24:MI:SS') AS quando, host(x.endereco) AS endereco, x.o_que, x.pagina, x.detalhe, "
            "x.resposta, x.processo_id, x.usuario_id, u.nome, s.nome AS secretaria, c.referencia AS compra "
            f"FROM (SELECT r.* {das_linhas} ORDER BY r.quando DESC, r.id DESC LIMIT %s OFFSET %s) x "
            "LEFT JOIN usuario u ON u.id = x.usuario_id LEFT JOIN secretaria s ON s.id = x.secretaria_id LEFT JOIN processo c ON c.id = x.processo_id "
            "ORDER BY x.quando DESC, x.id DESC", (*valores, quantas, (pagina - 1) * quantas)).fetchall()]
        pessoas = [dict(l) for l in v.execute(
            "SELECT u.id, u.nome, s.nome AS secretaria FROM usuario u LEFT JOIN secretaria s ON s.id = u.secretaria_id ORDER BY lower(u.nome), u.id").fetchall()]
    return {"linhas": linhas, "total": total, "pagina": pagina, "paginas": paginas, "pessoas": pessoas}


def limpar(con: db.Conexao) -> int:
    """Tira o que passou de 6 meses. Quem apaga é a função do dono, porque o usuário da função do banco não tem permissão de apagar em tabela nenhuma."""
    return con.execute("SELECT limpar_registro_de_acesso() AS n").fetchone()["n"]
