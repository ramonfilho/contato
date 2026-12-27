"""As dúvidas da classificação: a saída para a pessoa e a volta das respostas dela (passo 5 do desenho, 13/12/2026).

O passo 5 do desenho aprovado em 13/12/2026 (decisão 987 do registro do Escritório), nas palavras do Ramon: "Passo 5: o
que o modelo não decidir fica como dúvida, o órgão continua na lista (sinalizado como dúvoda), e uma pessoa resolve com
o modelo forte dela." e "isso, e aí uma pessoa vem, pega as dúvidas e joga num modelo forte, dela."

A saída (abertas). Entrada: o limite da página (até 500) e, se houver, o ponto onde a página anterior parou.
O que acontece: a leitura pega as linhas de classificacao_do_contrato_potencial com em_duvida = 1, na ordem da chave,
e junta o órgão e o objeto da publicação. O objeto sai sem CPF e sem e-mail, cortado em OBJETO_MAXIMO caracteres.
Nenhum dado de fornecedor sai. A linha tem o formato do lote que a pessoa já usou na leitura grande de 12/12/2026
(id produto|termo|chave, produto, termo, orgao e objeto), mais a fonte, a versão do critério que vale hoje e a resposta
que o modelo deu. Só entra aqui o par que o modelo já leu e deixou em dúvida. O par que ainda não tem linha na tabela
espera a leitura do modelo, e não a pessoa. A dúvida que a pessoa já devolveu como dúvida (em_duvida = 1 com a origem
pessoa_com_modelo_forte) fica de fora desde 13/12/2026: antes ela voltava no arquivo todo dia. A linha continua com
em_duvida = 1, então o órgão continua na lista alvo sinalizado como dúvida, e ela é contada em
devolvidas_como_duvida. Para fechá-la, a pessoa grava outra resposta com o mesmo id.
Saída: {"duvidas": [...], "total": n, "devolvidas_como_duvida": n, "proxima": [fonte, chave_origem, produto, termo] ou
None, "versao_do_criterio": texto, "texto_do_criterio": texto}.

A volta (resolver). Entrada: até 500 respostas no formato que a pessoa já usou (id, modelo, categoria e motivo, com
entrada e saida aceitos e ignorados), mais versao_do_criterio, copiada da linha do lote, e duvida, quando a pessoa
também não decidiu.
O que acontece:
1- a lista inteira é conferida antes da primeira gravação, e uma resposta fora da regra recusa o pedido inteiro.
2- a categoria vira a classificação da tabela pela régua de contato/criterio_da_classificacao.py.
3- só a resposta de um par que já está na tabela é gravada. A resposta de um par que não está é contada em
   fora_da_tabela e fica de fora, porque a pessoa responde dúvida que o sistema entregou.
4- a gravação é a mesma da operação classificacoes.gravar (contato/classificacao_do_contrato.py, gravar), com a origem
   pessoa_com_modelo_forte e a versão do critério da resposta. Rodar de novo com as mesmas respostas regrava as
   mesmas linhas com os mesmos valores.
A tabela tem uma linha por publicação, produto e termo, então a resposta da pessoa troca a do modelo na linha. Para o
rastro não se perder, a volta devolve em anteriores a linha como estava antes da troca, e quem chama guarda isso (a
rodada da nuvem grava no recibo do arquivo, carga_mapa/duvidas.py).
Saída: {"recebidas": n, "gravadas": n, "fora_da_tabela": n, "sem_publicacao": n, "anteriores": [...]}.
"""
from __future__ import annotations

import re
from typing import Any

from contato import classificacao_do_contrato, criterio_da_classificacao, db
from contato.publicacao import PedidoInvalido

LIMITE_MAXIMO = 500
OBJETO_MAXIMO = 4000   # o objeto do contrato sai inteiro até aqui, porque a pessoa relê a dúvida com o texto todo
FONTE_PADRAO = "pncp"  # os lotes da leitura grande não traziam a fonte, e todos eram do Portal Nacional
# A origem mora num lugar só, em contato/classificacao_do_contrato.py, e a leitura do modelo da nuvem usa o mesmo valor
# para nunca reler nem regravar o par que a pessoa resolveu (tests/test_duvidas_da_classificacao.py amarra os dois).
ORIGEM_DA_PESSOA = classificacao_do_contrato.ORIGEM_DA_PESSOA_COM_MODELO_FORTE
OBRIGATORIOS = frozenset({"id", "modelo", "categoria", "versao_do_criterio"})
CAMPOS = OBRIGATORIOS | {"motivo", "duvida", "fonte", "entrada", "saida"}
_CPF = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_FORA_DO_NOME = re.compile(r"[^a-z0-9_-]+")

# A dúvida só chega à pessoa depois da segunda leitura (13/12/2026): aberta é a que o modelo forte leu e também devolveu
# como dúvida. A que ainda espera o modelo forte é contada à parte, para a fila parada aparecer no índice do dia.
ORIGEM_DO_MODELO_FORTE = classificacao_do_contrato.ORIGEM_DO_MODELO_FORTE
_ABERTAS = (
    "SELECT c.fonte, c.chave_origem, c.produto, c.termo, c.classificacao, c.motivo, c.classificada_por, "
    "c.classificada_em, c.versao_do_criterio, c.origem, p.orgao, p.objeto "
    "FROM classificacao_do_contrato_potencial c "
    "JOIN publicacao p ON p.fonte = c.fonte AND p.chave_origem = c.chave_origem "
    f"WHERE c.em_duvida = 1 AND c.origem = '{ORIGEM_DO_MODELO_FORTE}' AND (%(do_inicio)s::boolean OR (c.fonte, c.chave_origem, c.produto, c.termo) > "
    "(%(fonte)s::text, %(chave_origem)s::text, %(produto)s::text, %(termo)s::text)) "
    "ORDER BY c.fonte, c.chave_origem, c.produto, c.termo LIMIT %(limite)s::integer"
)
# A conta das dúvidas abertas para a pessoa e, ao lado, a das que ela já devolveu como dúvida e não saem mais.
# Desde 14/12/2026 a dúvida do contrato antigo (o que o leitor lento traz) não espera o modelo forte, e é contada à
# parte em antigas, para a fila do modelo forte não parecer parada por causa dela.
_SEM_SEGUNDA_LEITURA = (f"c.origem IS DISTINCT FROM '{ORIGEM_DO_MODELO_FORTE}' "
                        "AND c.origem IS DISTINCT FROM %(pessoa)s::text")
_TOTAL = (f"SELECT COUNT(*) FILTER (WHERE c.origem = '{ORIGEM_DO_MODELO_FORTE}') AS abertas, "
          "COUNT(*) FILTER (WHERE c.origem = %(pessoa)s::text) AS devolvidas, "
          f"COUNT(*) FILTER (WHERE {_SEM_SEGUNDA_LEITURA} AND {classificacao_do_contrato.O_MODELO_FORTE_LE}) AS esperam, "
          f"COUNT(*) FILTER (WHERE {_SEM_SEGUNDA_LEITURA} AND NOT {classificacao_do_contrato.O_MODELO_FORTE_LE}) "
          "AS antigas FROM classificacao_do_contrato_potencial c "
          "LEFT JOIN publicacao p ON p.fonte = c.fonte AND p.chave_origem = c.chave_origem WHERE c.em_duvida = 1")
_ANTERIORES = (
    "SELECT c.fonte, c.chave_origem, c.produto, c.termo, c.classificacao, c.em_duvida, c.motivo, c.classificada_por, "
    "c.classificada_em, c.versao_do_criterio, c.origem "
    "FROM unnest(%(fontes)s::text[], %(chaves)s::text[], %(produtos)s::text[], %(termos)s::text[]) "
    "AS v (fonte, chave_origem, produto, termo) "
    "JOIN classificacao_do_contrato_potencial c ON c.fonte = v.fonte AND c.chave_origem = v.chave_origem "
    "AND c.produto = v.produto AND c.termo = v.termo "
    "ORDER BY c.fonte, c.chave_origem, c.produto, c.termo"
)


def identificador(produto: str, termo: str, chave_origem: str) -> str:
    """O id da linha do lote, como na leitura grande: produto|termo|chave do contrato na fonte."""
    return f"{produto}|{termo}|{chave_origem}"


def partes_do_identificador(valor: Any) -> tuple[str, str, str]:
    """(produto, termo, chave_origem) do id. O produto é o que vem antes da primeira barra em pé e a chave o que vem
    depois da última, então o termo pode ter barra em pé no meio."""
    if not isinstance(valor, str) or valor.count("|") < 2:
        raise PedidoInvalido("id tem de ser produto|termo|chave do contrato, copiado da linha do lote")
    produto, resto = valor.split("|", 1)
    termo, chave_origem = resto.rsplit("|", 1)
    if not produto.strip() or not termo.strip() or not chave_origem.strip():
        raise PedidoInvalido("id tem de ser produto|termo|chave do contrato, copiado da linha do lote")
    return produto, termo, chave_origem


def objeto_limpo(objeto: str | None) -> str:
    """O objeto sem CPF e sem e-mail, cortado no tamanho máximo, como os lotes da leitura grande saíram."""
    texto = _EMAIL.sub("[e-mail]", _CPF.sub("[cpf]", objeto or ""))
    return texto[:OBJETO_MAXIMO]


def _inteiro(valor: Any, padrao: int) -> int:
    if valor is None:
        return padrao
    if isinstance(valor, bool) or not isinstance(valor, int) or not 1 <= valor <= LIMITE_MAXIMO:
        raise PedidoInvalido(f"limite tem de ser um inteiro de 1 a {LIMITE_MAXIMO}")
    return valor


def _cursor(depois_de: Any) -> dict:
    if depois_de is None:
        return {"do_inicio": True, "fonte": "", "chave_origem": "", "produto": "", "termo": ""}
    if (not isinstance(depois_de, list) or len(depois_de) != 4
            or not all(isinstance(parte, str) and parte for parte in depois_de)):
        raise PedidoInvalido("depois_de tem de ser a lista [fonte, chave_origem, produto, termo] que a pagina anterior devolveu")
    return {"do_inicio": False, "fonte": depois_de[0], "chave_origem": depois_de[1], "produto": depois_de[2],
            "termo": depois_de[3]}


def abertas(con: db.Conexao, limite: Any = None, depois_de: Any = None) -> dict:
    """Uma página das dúvidas abertas, no formato do lote, com a versão e o texto do critério que valem hoje."""
    limite = _inteiro(limite, LIMITE_MAXIMO)
    linhas = [dict(linha) for linha in con.execute(_ABERTAS, {**_cursor(depois_de), "limite": limite})]
    duvidas = [{
        "id": identificador(linha["produto"], linha["termo"], linha["chave_origem"]),
        "fonte": linha["fonte"], "produto": linha["produto"], "termo": linha["termo"],
        "orgao": linha["orgao"] or "", "objeto": objeto_limpo(linha["objeto"]),
        "versao_do_criterio": criterio_da_classificacao.VERSAO,
        "resposta_do_modelo": {campo: linha[campo] for campo in (
            "classificacao", "motivo", "classificada_por", "classificada_em", "versao_do_criterio", "origem")},
    } for linha in linhas]
    ultima = linhas[-1] if len(linhas) == limite else None
    conta = con.execute(_TOTAL, {"pessoa": ORIGEM_DA_PESSOA}).fetchone()
    return {"duvidas": duvidas, "total": int(conta["abertas"]), "devolvidas_como_duvida": int(conta["devolvidas"]),
            "esperam_o_modelo_forte": int(conta["esperam"]),
            "antigas_fora_do_modelo_forte": int(conta["antigas"]),
            "proxima": [ultima[campo] for campo in ("fonte", "chave_origem", "produto", "termo")] if ultima else None,
            "versao_do_criterio": criterio_da_classificacao.VERSAO,
            "texto_do_criterio": criterio_da_classificacao.TEXTO}


def nome_do_modelo(valor: Any) -> str:
    """O nome do modelo da pessoa no formato da coluna classificada_por: minúsculas, números, - e _, até 40."""
    if not isinstance(valor, str) or not valor.strip():
        raise PedidoInvalido("modelo tem de ser o nome do modelo que a pessoa usou")
    nome = _FORA_DO_NOME.sub("-", valor.strip().lower()).strip("-")[:40]
    if not nome or not nome[0].isalpha():
        raise PedidoInvalido("modelo tem de comecar por letra, como claude-opus")
    return nome


def _resposta(item: Any) -> dict:
    """A resposta da pessoa no formato da gravação, ou PedidoInvalido com o motivo."""
    if not isinstance(item, dict):
        raise PedidoInvalido("cada resposta tem de ser um objeto com id, modelo, categoria e versao_do_criterio")
    faltam, sobram = OBRIGATORIOS - set(item), set(item) - CAMPOS
    if faltam or sobram:
        raise PedidoInvalido(f"campos que faltam: {sorted(faltam)}, campos que sobram: {sorted(sobram)}")
    produto, termo, chave_origem = partes_do_identificador(item["id"])
    if item["categoria"] not in criterio_da_classificacao.CATEGORIAS:
        raise PedidoInvalido(f"categoria tem de ser uma de {list(criterio_da_classificacao.CATEGORIAS)}")
    duvida = item.get("duvida", False)
    if not isinstance(duvida, bool):
        raise PedidoInvalido("duvida tem de ser true ou false")
    fonte = item.get("fonte", FONTE_PADRAO)
    if not isinstance(fonte, str) or not fonte:
        raise PedidoInvalido("fonte tem de ser um texto, como pncp")
    return {"fonte": fonte, "chave_origem": chave_origem, "produto": produto, "termo": termo,
            "classificacao": criterio_da_classificacao.classificacao_da_categoria(produto, item["categoria"]),
            "em_duvida": duvida, "motivo": item.get("motivo") or None, "classificada_por": nome_do_modelo(item["modelo"]),
            "versao_do_criterio": item["versao_do_criterio"], "origem": ORIGEM_DA_PESSOA}


def resolver(con: db.Conexao, respostas: Any, *, agora: str | None = None) -> dict:
    """Grava as respostas da pessoa nos pares que já estão na tabela e devolve as linhas como estavam antes."""
    if not isinstance(respostas, list) or not 1 <= len(respostas) <= LIMITE_MAXIMO:
        raise PedidoInvalido(f"respostas tem de ser uma lista de 1 a {LIMITE_MAXIMO} itens")
    itens = [_resposta(item) for item in respostas]
    chaves = [(item["fonte"], item["chave_origem"], item["produto"], item["termo"]) for item in itens]
    if len(set(chaves)) != len(chaves):
        raise PedidoInvalido("o mesmo contrato, produto e termo aparece duas vezes nas respostas")
    # A conferência da gravação roda aqui em todas as respostas, antes de olhar a tabela, para a resposta fora da regra
    # recusar o pedido mesmo quando o par dela não está na tabela.
    for item in itens:
        classificacao_do_contrato._conferida(item)  # noqa: SLF001 - a mesma regra da operação classificacoes.gravar
    anteriores = [dict(linha) for linha in con.execute(_ANTERIORES, {
        "fontes": [chave[0] for chave in chaves], "chaves": [chave[1] for chave in chaves],
        "produtos": [chave[2] for chave in chaves], "termos": [chave[3] for chave in chaves]})]
    na_tabela = {(linha["fonte"], linha["chave_origem"], linha["produto"], linha["termo"]) for linha in anteriores}
    a_gravar = [item for item, chave in zip(itens, chaves) if chave in na_tabela]
    gravado = (classificacao_do_contrato.gravar(con, a_gravar, agora=agora) if a_gravar
               else {"gravadas": 0, "sem_publicacao": 0})
    return {"recebidas": len(itens), "gravadas": gravado["gravadas"], "fora_da_tabela": len(itens) - len(a_gravar),
            "sem_publicacao": gravado["sem_publicacao"], "anteriores": anteriores}
