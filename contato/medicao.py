"""Duas medições da base de contratos, só de leitura (10/12/2026).

As duas leem a tabela publicacao, que tem perto de 1,6 milhão de linhas, e uma passada inteira leva uns 11 s, contra o
limite de 15 s da função do banco. Por isso cada uma lê uma fatia por pedido, e quem chama soma as fatias
(scripts/mede_base.py). Nenhuma das duas chama db.escrever: elas não pegam a trava de escrita e não seguram ninguém. O
statement_timeout de 12 s corta a leitura que passar do tempo, e o pedido volta com erro em vez de morrer no limite.

1- atraso_de_publicacao: nos contratos, quantos dias passam entre a assinatura (assinada_em) e a publicação na fonte
   (publicada_em). A fatia é um intervalo de publicada_em, que o índice idx_publicacao_fonte_dia atende. A saída é o
   histograma de dias (que soma entre fatias), os contratos sem data de assinatura, e exemplos de atraso grande.
2- orgaos_municipais_por_tipo: os órgãos da esfera municipal, agrupados por poder e tipo. A fatia é um intervalo de
   CNPJ, que o índice idx_publicacao_orgao atende, e cada órgão cai numa fatia só. A tabela publicacao não tem campo
   de natureza do órgão: tem esfera, poder, o nome do órgão e a unidade. O tipo vem do mapa de órgãos (tabela orgao,
   coluna tipo) quando o CNPJ está lá com tipo diferente de outro, e do nome do órgão nos demais (classificar).
3- termos_nos_contratos (11/12/2026): para cada termo de busca do catálogo, quantos contratos o termo acha pela regra
   do texto da marca de produto (marca.casa_no_texto), quantos deles são de prefeitura e de Câmara, e 10 exemplos
   sorteados com semente fixa. O termo com veredito nao_entra também é contado, porque a conta serve para o Ramon
   julgar o termo. A fatia é um intervalo de chave_origem, lido em páginas pela chave primária, e cada pedido para
   quando o tempo dele acaba e devolve a chave para continuar. Nenhum modelo lê nem classifica nada.
"""
from __future__ import annotations

import hashlib
import math
import time
import unicodedata
from collections.abc import Callable
from typing import Any

from contato import config, db, marca
from contato.publicacao import PedidoInvalido

TETO_DA_LEITURA_MS = 12_000
EXEMPLOS = 5
EXEMPLO_DE_DIAS = 91    # o exemplo de atraso grande tem mais de 90 dias
EXEMPLO_ATE_DIAS = 1825  # e no máximo 5 anos, para a data digitada errada não virar exemplo
NOMES_SEM_TIPO = 3
CAMPOS_DO_ORGAO_NA_PUBLICACAO = ("cnpj_orgao", "orgao", "unidade", "esfera", "poder")

_DIAS = "(substr(publicada_em, 1, 10)::date - substr(assinada_em, 1, 10)::date)"

# A ordem importa: o primeiro que casa com o nome sem acento vale. Consórcio e fundação vêm antes de fundo e de
# município, porque o nome deles costuma citar os dois ("consorcio intermunicipal de saude").
TIPOS_PELO_NOME = (
    ("consorcio", ("consorcio",)),
    ("associacao_de_municipios", ("associacao dos municipios", "associacao de municipios", "associacao das prefeituras",
                                  "associacao de prefeituras", "associacao mineira de municipios")),
    ("fundacao", ("fundacao",)),
    ("camara", ("camara municipal", "camara de vereadores", "poder legislativo")),
    ("rpps", ("previdencia", "aposentadoria", "pensoes")),
    ("fundo_saude", ("fundo municipal de saude", "fundo de saude")),
    ("fundo_assistencia", ("fundo municipal de assistencia", "fundo de assistencia")),
    ("fundo_outro", ("fundo ",)),
    ("saae", ("agua e esgoto", "aguas e esgotos", "saae", "samae", "saneamento")),
    ("empresa_publica", ("empresa ", "companhia ", " s.a", " s/a", " ltda")),
    ("autarquia", ("autarquia", "departamento", "agencia ", "superintendencia", "instituto", "servico autonomo")),
    ("prefeitura", ("municipio", "prefeitura")),
)
METODO = ("tipo do mapa de orgaos (tabela orgao) quando o CNPJ esta la com tipo diferente de outro, e palavra do nome "
          "do orgao nos demais. A tabela publicacao nao tem campo de natureza do orgao: tem "
          + ", ".join(CAMPOS_DO_ORGAO_NA_PUBLICACAO))


def _ler(con: db.Conexao, sql: str, parametros: dict) -> list:
    """Uma leitura com teto de tempo. O teto volta ao padrão da sessão mesmo quando a leitura é cortada."""
    con.execute(f"SET statement_timeout = {TETO_DA_LEITURA_MS}")
    try:
        return con.execute(sql, parametros).fetchall()
    finally:
        con.execute("RESET statement_timeout")


def _limite_da_fatia(nome: str, valor: Any) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str) or not valor or len(valor) > 32:
        raise PedidoInvalido(f"{nome} tem de ser um texto de ate 32 letras")
    return valor


def _sem_acento(texto: str) -> str:
    return "".join(letra for letra in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(letra) != "Mn")


def classificar(tipo_no_mapa: str | None, nome: str | None) -> tuple[str, str]:
    """O tipo do órgão e o método que o deu: mapa (a tabela orgao) ou nome (palavra do nome do órgão)."""
    if tipo_no_mapa and tipo_no_mapa != "outro":
        return tipo_no_mapa, "mapa"
    limpo = _sem_acento(nome or "") + " "
    for tipo, palavras in TIPOS_PELO_NOME:
        if any(palavra in limpo for palavra in palavras):
            return tipo, "nome"
    return "outro", "nome"


def resumir_atraso(histograma: dict) -> dict:
    """Do histograma {dias: contratos}, a conta do atraso. O atraso negativo (publicado antes de assinar) fica fora da
    conta e é contado à parte. O percentil é o menor número de dias que cobre aquela fração dos contratos."""
    pares = sorted((int(dias), int(quantos)) for dias, quantos in histograma.items())
    validos = [(dias, quantos) for dias, quantos in pares if dias >= 0]
    total = sum(quantos for _, quantos in validos)
    resumo: dict = {"contratos_na_conta": total,
                    "com_atraso_negativo": sum(quantos for dias, quantos in pares if dias < 0)}
    if not total:
        return resumo

    def percentil(fracao: float) -> int:
        alvo, acumulado = math.ceil(fracao * total), 0
        for dias, quantos in validos:
            acumulado += quantos
            if acumulado >= alvo:
                return dias
        return validos[-1][0]

    resumo.update({"mediana": percentil(0.50), "p75": percentil(0.75), "p90": percentil(0.90),
                   "p95": percentil(0.95), "p99": percentil(0.99), "maior_atraso": validos[-1][0]})
    for corte in (60, 90):
        acima = sum(quantos for dias, quantos in validos if dias > corte)
        resumo[f"acima_de_{corte}_dias"] = acima
        resumo[f"fracao_acima_de_{corte}_dias"] = round(acima / total, 4)
    return resumo


def atraso_de_publicacao(con: db.Conexao, fonte: Any = "pncp", publicada_de: Any = None,
                         publicada_ate: Any = None) -> dict:
    """Os dias entre a assinatura e a publicação dos contratos de uma fatia de publicada_em. Só lê."""
    if not isinstance(fonte, str) or not fonte:
        raise PedidoInvalido("fonte tem de ser um texto")
    de, ate = _limite_da_fatia("publicada_de", publicada_de), _limite_da_fatia("publicada_ate", publicada_ate)
    condicoes = ["fonte = %(fonte)s", "etapa = 'contrato'", "publicada_em IS NOT NULL"]
    if de is not None:
        condicoes.append("publicada_em >= %(de)s")
    if ate is not None:
        condicoes.append("publicada_em < %(ate)s")
    onde = " AND ".join(condicoes)
    parametros = {"fonte": fonte, "de": de, "ate": ate, "dias_de": EXEMPLO_DE_DIAS, "dias_ate": EXEMPLO_ATE_DIAS}
    linhas = _ler(con, f"SELECT {_DIAS} AS dias, COUNT(*) AS quantos FROM publicacao WHERE {onde} GROUP BY 1", parametros)
    histograma = {str(linha[0]): linha[1] for linha in linhas if linha[0] is not None}
    exemplos = _ler(con, f"""
        SELECT orgao, municipio, uf, assinada_em, substr(publicada_em, 1, 10), {_DIAS}, md5(chave_origem)
          FROM publicacao
         WHERE {onde} AND assinada_em IS NOT NULL AND {_DIAS} BETWEEN %(dias_de)s AND %(dias_ate)s
         ORDER BY md5(chave_origem) LIMIT {EXEMPLOS}""", parametros)
    sem_publicacao = _ler(con, "SELECT COUNT(*) FROM publicacao WHERE fonte = %(fonte)s AND etapa = 'contrato' "
                               "AND publicada_em IS NULL", parametros)[0][0]
    return {
        "fatia": {"fonte": fonte, "publicada_de": de, "publicada_ate": ate},
        "histograma": histograma,
        "sem_data_de_assinatura": sum(linha[1] for linha in linhas if linha[0] is None),
        "sem_data_de_publicacao_na_base_inteira": sem_publicacao,
        # sorteio é o md5 da chave: quem junta as fatias fica com os menores, e o exemplo sai ao acaso entre os
        # contratos com atraso de EXEMPLO_DE_DIAS a EXEMPLO_ATE_DIAS dias, em vez de sair sempre o maior
        "exemplos": [{"orgao": linha[0], "municipio": linha[1], "uf": linha[2], "assinada_em": linha[3],
                      "publicada_em": linha[4], "dias": linha[5], "sorteio": linha[6]} for linha in exemplos],
        "faixa_dos_exemplos_em_dias": [EXEMPLO_DE_DIAS, EXEMPLO_ATE_DIAS],
        "resumo": resumir_atraso(histograma),
    }


def orgaos_municipais_por_tipo(con: db.Conexao, cnpj_de: Any = None, cnpj_ate: Any = None) -> dict:
    """Os órgãos municipais de uma fatia de CNPJ, por poder e tipo: órgãos, contratos e contratos com marca. Só lê."""
    de, ate = _limite_da_fatia("cnpj_de", cnpj_de), _limite_da_fatia("cnpj_ate", cnpj_ate)
    condicoes = ["p.esfera = 'M'", "p.cnpj_orgao IS NOT NULL"]
    if de is not None:
        condicoes.append("p.cnpj_orgao >= %(de)s")
    if ate is not None:
        condicoes.append("p.cnpj_orgao < %(ate)s")
    onde = " AND ".join(condicoes)
    parametros = {"de": de, "ate": ate}
    orgaos = _ler(con, f"""
        SELECT p.cnpj_orgao, MAX(p.orgao), MAX(p.poder), MAX(o.tipo),
               COUNT(*) FILTER (WHERE p.etapa = 'contrato'), COUNT(*)
          FROM publicacao p LEFT JOIN orgao o ON o.cnpj = p.cnpj_orgao
         WHERE {onde}
         GROUP BY p.cnpj_orgao""", parametros)
    marcas = _ler(con, f"""
        SELECT p.cnpj_orgao, m.produto, COUNT(*)
          FROM contrato_potencial m JOIN publicacao p ON p.fonte = m.fonte AND p.chave_origem = m.chave_origem
         WHERE {onde} AND p.etapa = 'contrato'
         GROUP BY p.cnpj_orgao, m.produto""", parametros)
    marcados: dict[str, dict[str, int]] = {}
    for cnpj, produto, quantos in marcas:
        marcados.setdefault(cnpj, {})[produto] = quantos
    grupos: dict[tuple, dict] = {}
    sem_tipo: list[str] = []
    for cnpj, nome, poder, tipo_no_mapa, contratos, publicacoes in orgaos:
        tipo, metodo = classificar(tipo_no_mapa, nome)
        if tipo == "outro" and len(sem_tipo) < NOMES_SEM_TIPO and nome:
            sem_tipo.append(nome)
        grupo = grupos.setdefault((poder or "", tipo, metodo), {
            "poder": poder, "tipo": tipo, "metodo": metodo, "orgaos": 0, "orgaos_com_contrato": 0,
            "orgaos_com_contrato_marcado": 0, "contratos": 0, "publicacoes": 0, "contratos_marcados_por_produto": {}})
        grupo["orgaos"] += 1
        grupo["orgaos_com_contrato"] += 1 if contratos else 0
        grupo["orgaos_com_contrato_marcado"] += 1 if cnpj in marcados else 0
        grupo["contratos"] += contratos
        grupo["publicacoes"] += publicacoes
        for produto, quantos in marcados.get(cnpj, {}).items():
            por_produto = grupo["contratos_marcados_por_produto"]
            por_produto[produto] = por_produto.get(produto, 0) + quantos
    return {"fatia": {"cnpj_de": de, "cnpj_ate": ate}, "grupos": [grupos[chave] for chave in sorted(grupos)],
            "nomes_sem_tipo": sem_tipo, "metodo": METODO, "campos_do_orgao_na_publicacao": list(CAMPOS_DO_ORGAO_NA_PUBLICACAO)}


SEMENTE_DO_SORTEIO = "analise-dos-termos-2026-12-11"
EXEMPLOS_POR_TERMO = 10
LOTE_DOS_TERMOS = 2000       # contratos por leitura, como o lote do recálculo da marca
TETO_DA_CONTAGEM_S = 7.0     # o pedido para de abrir lote depois disso, bem antes do limite de 15 s da função
CORTE_DO_OBJETO = 400        # o exemplo leva só o começo do objeto, para a resposta ficar pequena
MAXIMO_POR_PEDIDO = 200_000
TIPOS_CONTADOS = ("prefeitura", "camara")


def sorteio_do_exemplo(semente: str, produto: str, termo: str, chave_origem: str) -> str:
    """O número do sorteio de um contrato para um termo: o md5 da semente, do produto, do termo e da chave.

    Os exemplos de cada termo são os contratos com os menores números. Com a mesma semente e a mesma base, o
    resultado é sempre o mesmo, em qualquer divisão de fatias."""
    return hashlib.md5("|".join((semente, produto, termo, chave_origem)).encode("utf-8")).hexdigest()


def _texto_do_pedido(nome: str, valor: Any, tamanho: int = 200) -> str | None:
    if valor is None:
        return None
    if not isinstance(valor, str) or not valor or len(valor) > tamanho:
        raise PedidoInvalido(f"{nome} tem de ser um texto de ate {tamanho} letras")
    return valor


def _lista_de_termos(catalogo: Any) -> tuple[marca.Termo, ...]:
    """Os termos do catálogo em uso, ou os do catálogo que veio no pedido (para medir termo ainda não adotado)."""
    if catalogo is None:
        lista = marca.termos()
    else:
        if not isinstance(catalogo, dict) or not all(isinstance(bloco, dict) for bloco in catalogo.values()):
            raise PedidoInvalido("catalogo tem de ser um objeto com um bloco por produto, cada um com a lista termos")
        try:
            lista = marca.ler_termos(catalogo)
        except config.ConfigError as erro:
            raise PedidoInvalido(f"catalogo: {erro}") from erro
    if not lista:
        raise PedidoInvalido("nao ha termo para contar: o catalogo esta vazio ou nao veio no pacote")
    return lista


def termos_nos_contratos(con: db.Conexao, fonte: Any = "pncp", chave_de: Any = None, chave_ate: Any = None,
                         depois_de: Any = None, semente: Any = SEMENTE_DO_SORTEIO, catalogo: Any = None,
                         maximo: Any = None, relogio: Callable[[], float] = time.monotonic) -> dict:
    """Quantos contratos de uma fatia de chave_origem cada termo de busca acha, com exemplos sorteados. Só lê.

    Entrada: a fatia (chave_de incluída, chave_ate excluída), a chave em que o pedido anterior parou (depois_de), a
    semente do sorteio e, se vier, um catálogo de termos no formato de instancias/produtos.toml. Sem catálogo no
    pedido valem os termos do catálogo em uso, que são os que a marca de produto usa.
    O que acontece: os contratos são lidos em páginas pela chave. O objeto de cada um é normalizado como na marca
    (marca.normalizar) e comparado com cada termo pela regra do texto (marca.casa_no_texto), sem olhar o veredito.
    O contrato que casa entra na conta do termo, e o órgão dele é classificado como em orgaos_municipais_por_tipo.
    Saída: quantos contratos foram lidos, se a fatia chegou ao fim, a chave para continuar e, por termo que apareceu,
    so_o_termo (o termo escrito no objeto, sem as condições), achou (com as condições), prefeitura, camara e até 10
    exemplos, que são os contratos de menor número de sorteio."""
    fonte = _texto_do_pedido("fonte", fonte)
    semente = _texto_do_pedido("semente", semente)
    if fonte is None or semente is None:
        raise PedidoInvalido("fonte e semente tem de ser texto")
    de, ate = _texto_do_pedido("chave_de", chave_de), _texto_do_pedido("chave_ate", chave_ate)
    ultima = _texto_do_pedido("depois_de", depois_de)
    if maximo is not None and (isinstance(maximo, bool) or not isinstance(maximo, int)
                               or not 1 <= maximo <= MAXIMO_POR_PEDIDO):
        raise PedidoInvalido(f"maximo tem de ser um inteiro de 1 a {MAXIMO_POR_PEDIDO}")
    lista = _lista_de_termos(catalogo)
    condicoes = ["fonte = %(fonte)s", "etapa = 'contrato'"]
    if de is not None:
        condicoes.append("chave_origem >= %(de)s")
    if ate is not None:
        condicoes.append("chave_origem < %(ate)s")
    ler_lote = ("SELECT chave_origem, objeto, cnpj_orgao, orgao, municipio, uf, esfera, "
                "COALESCE(assinada_em, publicada_em) FROM publicacao WHERE " + " AND ".join(condicoes)
                + "{depois} ORDER BY fonte, chave_origem LIMIT %(limite)s")
    contagem: dict[tuple[str, str], dict] = {}
    comeco, lidos, fim = relogio(), 0, False
    while maximo is None or lidos < maximo:
        tamanho = LOTE_DOS_TERMOS if maximo is None else min(LOTE_DOS_TERMOS, maximo - lidos)
        linhas = _ler(con, ler_lote.format(depois="" if ultima is None else " AND chave_origem > %(depois)s"),
                      {"fonte": fonte, "de": de, "ate": ate, "depois": ultima, "limite": tamanho})
        casados: list[tuple[dict, str | None, str | None, str | None]] = []
        for chave, objeto, cnpj, orgao, municipio, uf, esfera, data in linhas:
            texto = marca.normalizar(objeto)
            if not texto.strip():
                continue
            for termo in lista:
                if not any(forma in texto for forma in termo.formas):
                    continue
                item = contagem.setdefault((termo.produto, termo.termo), {
                    "produto": termo.produto, "termo": termo.termo, "veredito": termo.veredito, "so_o_termo": 0,
                    "achou": 0, "prefeitura": 0, "camara": 0, "exemplos": []})
                item["so_o_termo"] += 1
                if not marca.casa_no_texto(termo, texto):
                    continue
                item["achou"] += 1
                casados.append((item, cnpj, orgao, esfera))
                item["exemplos"].append({
                    "sorteio": sorteio_do_exemplo(semente, termo.produto, termo.termo, chave),
                    "objeto": (objeto or "")[:CORTE_DO_OBJETO], "orgao": orgao, "municipio": municipio, "uf": uf,
                    "ano": data[:4] if isinstance(data, str) and data else None})
                if len(item["exemplos"]) > EXEMPLOS_POR_TERMO:
                    item["exemplos"] = sorted(item["exemplos"], key=lambda e: e["sorteio"])[:EXEMPLOS_POR_TERMO]
        municipais = sorted({cnpj for _, cnpj, _, esfera in casados if esfera == "M" and cnpj})
        tipos = dict(_ler(con, "SELECT cnpj, MAX(tipo) FROM orgao WHERE cnpj = ANY(%(cnpjs)s::text[]) GROUP BY cnpj",
                          {"cnpjs": municipais})) if municipais else {}
        for item, cnpj, orgao, esfera in casados:
            if esfera != "M":
                continue
            tipo, _ = classificar(tipos.get(cnpj), orgao)
            if tipo in TIPOS_CONTADOS:
                item[tipo] += 1
        lidos += len(linhas)
        if linhas:
            ultima = linhas[-1][0]
        if len(linhas) < tamanho:
            fim = True
            break
        if relogio() - comeco > TETO_DA_CONTAGEM_S:
            break
    ordem = {(termo.produto, termo.termo): posicao for posicao, termo in enumerate(lista)}
    for item in contagem.values():
        item["exemplos"] = sorted(item["exemplos"], key=lambda e: e["sorteio"])[:EXEMPLOS_POR_TERMO]
    return {
        "fatia": {"fonte": fonte, "chave_de": de, "chave_ate": ate, "depois_de": depois_de},
        "lidos": lidos, "fim": fim, "proxima": None if fim else ultima, "semente": semente,
        "termos_no_catalogo": len(lista), "exemplos_por_termo": EXEMPLOS_POR_TERMO, "metodo_do_tipo": METODO,
        "termos": [contagem[chave] for chave in sorted(contagem, key=ordem.__getitem__)],
    }
