"""O encaixe do texto livre do pedido num item do Catálogo Federal (item 2.1 do fluxo, 20/12/2026, refeito no mesmo dia).

Entrada: o texto que a secretaria escreveu, do jeito dela ("preciso de 20 resmas de papel sulfite a4 para a impressora").
Processamento:
1- Separa as palavras que dizem o item. Saem as palavras vazias ("preciso", "de", "para"), os rótulos de campo do catálogo que aparecem
   em quase toda descrição ("material", "uso", "tipo"), a embalagem ("resma", "pacote", e "caixa" ou "rolo" logo depois de um número) e
   as palavras que só dizem que o pedido é serviço ("serviço", "contratação", "empresa"), que viram um sinal de serviço. "500mg" vira
   "500" e "mg".
2- A palavra principal é a primeira que sobrou, sem número e com três letras ou mais: em português o pedido começa pela coisa ("papel"
   sulfite, "manutenção" de ar condicionado). A busca só olha os itens ativos que têm a palavra principal, e cada item ganha pontos:
   3 pela principal, 1 por outra palavra, 0,5 por número ou palavra curta ("a4", "500", "mg"), 0,5 quando a principal está no nome do
   item, 1,5 quando o nome do item começa por ela (o item GASOLINA vence o LAMPIÃO A GASOLINA) e 2 para serviço quando o texto diz que é
   serviço. O desempate é a parte do nome do item que as palavras cobrem (o CLIPE PAPEL vence o CLIPE BATERIA) e, depois, a
   descrição mais curta. Quando a principal não acha nada, a palavra seguinte assume.
3- O Catálogo tem palavras que só o acento separa: a MACA do hospital, a MAÇA da ginástica e a MAÇÃ. Entre elas vale a que a pessoa escreveu, e
   as outras perdem os pontos de começo do nome (27/12/2026: "maçã" era encaixada na MAÇA de PVC). O nome sem acento nenhum ("CAMINHAO") é
   a mesma palavra escrita sem ele. Quem escreve sem o acento pode querer a outra, e o resto do pedido decide: "maca fuji" é a maçã, porque nenhuma
   maca é fuji, e "maca de resgate" continua a maca (28/12/2026).
4- Quando o primeiro item não cobre todas as palavras, a confiança é baixa, e uma segunda busca traz os itens que têm as palavras que
   faltaram, para as alternativas mostrarem coisas de tipos diferentes.
Saída: o item encaixado (código, tipo, descrição), até quatro alternativas e as palavras usadas. Com confiança alta, as alternativas são
duas variações do mesmo item (outra cor, outro tamanho) e dois itens de nome diferente. Com confiança baixa, são quatro itens de nomes
diferentes. Texto só de dígitos é o código do item. Texto sem item possível devolve item vazio. Item inativo nunca é encaixado.
Tempo: uma consulta para as raízes das palavras e de uma a três buscas por texto, no resumo do catálogo (migração 0049): 27 MB no lugar dos
262 MB da tabela e do índice dela, porque no ar o tempo é o do disco. O nome do item é o PDM do material (ou o texto antes da primeira
vírgula, quando não há PDM) e, no serviço, as duas primeiras partes da descrição ("AR CONDICIONADO - MANUTENCAO DE SISTEMAS / LIMPEZA"),
porque o serviço não tem PDM e a classe dele é larga demais. Quem o monta é a migração. A tela pede uma linha por vez (contato/tela_do_piloto.py). O gabarito de 57 textos está em tests/encaixe_gabarito_apoio.py, e analises/gabarito_do_encaixe_no_catalogo.py mede o
encaixe nele com o catálogo inteiro e regrava o recorte que tests/test_encaixe_gabarito.py usa.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any

from contato import catalogo_federal, db

LIMITE_DE_PALAVRAS = 8
ALTERNATIVAS = 4
VARIACOES_COM_CONFIANCA_ALTA = 2
LINHAS_POR_BUSCA = 20
LINHAS_POR_NOME = 3
PESO_PRINCIPAL = 3.0
PESO_PALAVRA = 1.0
PESO_FRACO = 0.5
PESO_NO_NOME = 0.5
PESO_NO_COMECO_DO_NOME = 1.5
PESO_DE_SERVICO = 2.0
ACENTOS = str.maketrans(catalogo_federal.ACENTOS, catalogo_federal.SEM_ACENTOS)
PALAVRAS_SEM_ITEM = frozenset(
    "a o as os um uma uns umas de da do das dos em no na nos nas para por com sem e ou que ao aos pelo pela pelos pelas "
    "preciso precisamos precisa quero queremos necessito necessitamos solicito solicitamos pedir pedido comprar compra adquirir "
    "aquisicao favor ter ser seja sao mais menos cerca unidade unidades unid und un pecas peca fornecimento fornecer "
    "material materiais produto produtos item itens uso tipo modelo nome aplicacao cor qualidade novo nova novos novas".split())
SINAL_DE_SERVICO = frozenset("servico servicos contratacao contratar empresa especializada especializado prestacao".split())
EMBALAGENS = frozenset("resma resmas pacote pacotes frasco frascos fardo fardos galao galoes embalagem embalagens cartela cartelas "
                       "duzia duzias".split())
EMBALAGENS_DEPOIS_DE_NUMERO = frozenset("caixa caixas cx rolo rolos lata latas kit kits jogo jogos".split())
UNIDADES = frozenset("litro litros metro metros quilo quilos grama gramas mililitro mililitros polegada polegadas volts watts".split())
_PALAVRA = re.compile(r"[a-z0-9]+")
_NUMERO_E_UNIDADE = re.compile(r"(\d+)([a-z]+)")
_SEM_ACENTO_SQL = f"'{catalogo_federal.ACENTOS}', '{catalogo_federal.SEM_ACENTOS}'"
# O nome do item: o PDM do material (ou o texto antes da primeira vírgula, quando não há PDM) e, no serviço, as duas primeiras partes da
# descrição ("AR CONDICIONADO - MANUTENCAO DE SISTEMAS / LIMPEZA"), porque o serviço não tem PDM e a classe dele é larga demais.
_NOME = ("CASE WHEN tipo = 'material' THEN coalesce(pdm_nome, split_part(descricao, ',', 1)) "
         "ELSE split_part(descricao, ' - ', 1) || ' - ' || split_part(descricao, ' - ', 2) END")


def _palavras_com_peso(texto: str) -> tuple[list[tuple[str, float]], bool]:
    """As palavras do texto que dizem o item, cada uma com o peso (1 a palavra, 0,5 o número e a palavra curta), e o sinal de serviço."""
    pecas: list[str] = []
    for palavra in _PALAVRA.findall(unicodedata.normalize("NFC", texto).lower().translate(ACENTOS)):
        casou = _NUMERO_E_UNIDADE.fullmatch(palavra)
        pecas.extend(casou.groups() if casou else [palavra])
    escolhidas: list[tuple[str, float]] = []
    servico = False
    anterior_numero = False
    for palavra in pecas:
        depois_de_numero, anterior_numero = anterior_numero, palavra.isdigit()
        if palavra in SINAL_DE_SERVICO:
            servico = True
            continue
        if (palavra in PALAVRAS_SEM_ITEM or palavra in EMBALAGENS or (depois_de_numero and palavra in EMBALAGENS_DEPOIS_DE_NUMERO)
                or (len(palavra) == 1 and not palavra.isdigit()) or any(p == palavra for p, _ in escolhidas)):
            continue
        fraca = any(c.isdigit() for c in palavra) or len(palavra) <= 2 or palavra in UNIDADES
        escolhidas.append((palavra, PESO_FRACO if fraca else PESO_PALAVRA))
    return escolhidas[:LIMITE_DE_PALAVRAS], servico


def palavras_do_item(texto: str) -> list[str]:
    """As palavras do texto que dizem o item, na ordem do texto: sem acento, sem palavra vazia, embalagem ou sinal de serviço, sem repetir."""
    return [palavra for palavra, _ in _palavras_com_peso(texto)[0]]


def _raizes(con: db.Conexao, palavras: list[str]) -> list[str | None]:
    """A raiz de cada palavra no dicionário português do Postgres, a mesma da coluna busca. Palavra vazia para o Postgres volta None."""
    linhas = con.execute(
        "SELECT tsvector_to_array(to_tsvector('portuguese', u.p)) AS raizes FROM unnest(%s::text[]) WITH ORDINALITY AS u(p, i) ORDER BY u.i",
        (palavras,),
    ).fetchall()
    return [(linha["raizes"] or [None])[0] for linha in linhas]


def tem_o_resumo(con: db.Conexao) -> bool:
    """A publicação troca o código antes de a migração 0049 rodar. Sem o resumo, ou com ele vazio, a busca lê o catálogo inteiro, como antes."""
    return (con.execute("SELECT to_regclass('item_ativo_do_catalogo') IS NOT NULL AS tem").fetchone()["tem"]
            and con.execute("SELECT EXISTS (SELECT 1 FROM item_ativo_do_catalogo) AS tem").fetchone()["tem"])


def _buscar(con: db.Conexao, filtro: list[str], termos: list[tuple[str, str, float]], principal: int, servico: bool, resumo: bool = True) -> list[dict]:
    """Os itens ativos que têm alguma das raízes do filtro, com os pontos do encaixe, até LINHAS_POR_NOME por nome e LINHAS_POR_BUSCA no total.

    termos: (palavra, raiz, peso) de cada palavra do texto, e principal é a posição da palavra principal nessa lista. O começo do nome
    compara a primeira palavra do nome com a principal (igual, ou a raiz com até duas letras a mais que a palavra) e, no serviço, também
    a primeira palavra depois de " - " ou de " / " ("DESINSETIZACAO / DESRATIZACAO / DEDETIZACAO"). O desempate é a parte do nome do item
    que as palavras cobrem (CLIPE vence CLIPE BATERIA em "clipes") e depois a descrição mais curta, que é o item mais geral.
    Os pontos de cada item dependem só do próprio item, e por isso a ordem não muda com o resto do catálogo (o recorte do teste do gabarito
    depende disso)."""
    palavra, raiz, _ = termos[principal]
    # cada palavra pergunta ao índice quais itens do filtro a têm: a linha da tabela não guarda as palavras, só o código, o nome e o tamanho
    tem = " UNION ALL ".join(f"SELECT servico, codigo, nome, tamanho, {1 << i} FROM item_ativo_do_catalogo "
                             f"WHERE palavras_do_item_do_catalogo(servico, codigo) @@ (%(filtro)s::tsquery && %(r{i})s::tsquery)" for i in range(len(termos)))
    no_nome = " + ".join(f"{1 << i} * (n.busca @@ %(r{i})s::tsquery)::int" for i in range(len(termos)))
    cobertura = " + ".join(f"{peso} * ((cobertas >> {i}) %% 2)" for i, (_, _, peso) in enumerate(termos))
    nomes_cobertos = " + ".join(f"((no_nome >> {i}) %% 2)" for i in range(len(termos)))
    achados = f"""WITH tem (servico, codigo, nome, tamanho, palavra) AS ({tem}), itens AS (
            SELECT servico, codigo, nome, tamanho, sum(palavra)::int AS cobertas FROM tem GROUP BY servico, codigo, nome, tamanho
        ), achados AS MATERIALIZED (
            SELECT CASE WHEN servico THEN 'servico' ELSE 'material' END AS tipo, codigo, n.nome, cobertas, {no_nome} AS no_nome,
                   length(n.busca) AS palavras_do_nome, tamanho,
                   CASE WHEN servico THEN (SELECT translate(lower(d.descricao), {_SEM_ACENTO_SQL}) ~ %(no_servico)s
                                           FROM item_do_catalogo_federal d WHERE d.tipo = 'servico' AND d.codigo = itens.codigo)
                        ELSE p.primeira IN (%(palavra)s, %(raiz)s) OR (p.primeira LIKE %(prefixo)s AND length(p.primeira) <= {len(palavra) + 2})
                   END AS no_comeco
            FROM itens JOIN nome_do_item_no_catalogo n ON n.id = itens.nome
            CROSS JOIN LATERAL (SELECT translate(split_part(btrim(lower(n.nome), '" '), ' ', 1), {_SEM_ACENTO_SQL}) AS primeira) AS p
        )""" if resumo else _achados_no_catalogo_inteiro(termos, palavra, raiz)
    sql = f"""
        {achados}, pontuados AS (
            SELECT tipo, codigo, nome, cobertas, no_comeco, tamanho,
                   {cobertura} + {PESO_NO_NOME} * (tipo = 'servico' OR (no_nome >> {principal}) %% 2 = 1)::int
                   + {PESO_NO_COMECO_DO_NOME} * no_comeco::int + {PESO_DE_SERVICO if servico else 0} * (tipo = 'servico')::int AS pontos,
                   CASE WHEN tipo = 'servico' THEN 1.0 ELSE ({nomes_cobertos})::numeric / greatest(palavras_do_nome, 1) END AS nome_coberto
            FROM achados
        ), por_nome AS (
            SELECT *, row_number() OVER (PARTITION BY nome ORDER BY pontos DESC, nome_coberto DESC, tamanho, tipo, codigo) AS no_mesmo_nome
            FROM pontuados
        ), escolhidos AS (
            SELECT * FROM por_nome WHERE no_mesmo_nome <= {LINHAS_POR_NOME}
            ORDER BY pontos DESC, nome_coberto DESC, tamanho, tipo, codigo LIMIT {LINHAS_POR_BUSCA}
        )
        SELECT e.tipo, e.codigo, i.descricao, e.nome, e.pontos, e.cobertas, e.no_comeco, e.nome_coberto, e.tamanho
        FROM escolhidos e JOIN item_do_catalogo_federal i USING (tipo, codigo)
        ORDER BY e.pontos DESC, e.nome_coberto DESC, e.tamanho, e.tipo, e.codigo"""
    sobra = max(0, len(palavra) + 2 - len(raiz))
    parametros = {f"r{i}": f"'{r}'" for i, (_, r, _) in enumerate(termos)} | {
        "palavra": palavra, "raiz": raiz, "prefixo": raiz + "%",
        # No serviço, a cabeça é o começo da descrição, o começo de cada parte depois de " - " e, só na primeira parte, a palavra depois de
        # uma barra: "DESINSETIZACAO / DESRATIZACAO / DEDETIZACAO" lista o mesmo serviço, e "MANUTENCAO GERADOR - VAPOR / GASOLINA" não é
        # um serviço de gasolina.
        "no_servico": f"(^([^-]*/ *)?|- *)(servicos? (de )?|prestacao de servicos? (de )?)?({palavra}|{raiz}[a-z]{{0,{sobra}}})\\M",
        "filtro": " | ".join(f"'{r}'" for r in filtro)}
    return [{"tipo": l["tipo"], "codigo": l["codigo"], "descricao": l["descricao"], "nome": l["nome"], "pontos": float(l["pontos"]),
             "cobertas": int(l["cobertas"]), "no_comeco": bool(l["no_comeco"]), "nome_coberto": float(l["nome_coberto"]),
             "tamanho": int(l["tamanho"])}
            for l in con.execute(sql, parametros).fetchall()]


def _achados_no_catalogo_inteiro(termos: list[tuple[str, str, float]], palavra: str, raiz: str) -> str:
    """O mesmo `achados`, lido da tabela do catálogo. Só vale enquanto o resumo não existe (tem_o_resumo)."""
    cobertas = " + ".join(f"{1 << i} * (busca @@ %(r{i})s::tsquery)::int" for i in range(len(termos)))
    no_nome = " + ".join(f"{1 << i} * (busca_do_nome @@ %(r{i})s::tsquery)::int" for i in range(len(termos)))
    return f"""WITH achados AS (
            SELECT tipo, codigo, {_NOME} AS nome, {cobertas} AS cobertas, {no_nome} AS no_nome, length(busca_do_nome) AS palavras_do_nome,
                   CASE WHEN tipo = 'servico' THEN translate(lower(descricao), {_SEM_ACENTO_SQL}) ~ %(no_servico)s
                        ELSE p.primeira IN (%(palavra)s, %(raiz)s) OR (p.primeira LIKE %(prefixo)s AND length(p.primeira) <= {len(palavra) + 2})
                   END AS no_comeco,
                   length(descricao) AS tamanho
            FROM item_do_catalogo_federal
            CROSS JOIN LATERAL (SELECT translate(split_part(btrim(lower(coalesce(pdm_nome, split_part(descricao, ',', 1))), '" '), ' ', 1),
                                                 {_SEM_ACENTO_SQL}) AS primeira) AS p
            WHERE busca @@ CAST(%(filtro)s AS tsquery) AND situacao = 'ativo' AND fora_do_arquivo_em IS NULL
        )"""


def _como_escrita(texto: str, palavra: str) -> str:
    """A palavra do jeito que a pessoa a escreveu, com o acento dela. `palavra` vem sem acento."""
    escrito = unicodedata.normalize("NFC", texto).lower()
    achou = re.search(rf"\b{palavra}\b", escrito.translate(ACENTOS))
    return escrito[achou.start():achou.end()] if achou else palavra


def _muda_o_acento(uma: str, outra: str) -> bool:
    """O acento muda em alguma das letras que as duas têm em comum desde o começo: maçã e maca, mas não peça e peças."""
    for a, b in zip(uma, outra):
        if a.translate(ACENTOS) != b.translate(ACENTOS):
            return False
        if a != b:
            return True
    return False


def _so_falta_acento(escrita: str, comeco: str) -> bool:
    """O começo do nome é a palavra escrita com mais algum acento: maca e maçã, mas nunca maçã e maca."""
    return all(a in (b, b.translate(ACENTOS)) for a, b in zip(escrita, comeco))


def _comeco_do_nome(linha: dict) -> str | None:
    """A primeira palavra do nome do material, com o acento do Catálogo, quando ela é a palavra principal do pedido."""
    return linha["nome"].lower().strip('" ').split(" ")[0] if linha["tipo"] == "material" and linha["no_comeco"] else None


def _outras_palavras(linhas: list[dict], escrita: str) -> set[str]:
    """Os começos de nome que são outra palavra, separada da digitada só pelo acento. Sem duas palavras acentuadas de jeitos diferentes, ou sem a digitada entre elas, nenhuma é."""
    comecos = {c for c in map(_comeco_do_nome, linhas) if c}
    com_acento = [c for c in comecos if c != c.translate(ACENTOS)]
    outras = {c for c in comecos if _muda_o_acento(escrita, c)}
    return outras if outras != comecos and any(_muda_o_acento(a, b) for a in com_acento for b in com_acento) else set()


def _na_ordem(linhas: list[dict], outras: set[str]) -> list[dict]:
    """As linhas na ordem dos pontos, sem os de começo do nome nas que começam por outra palavra."""
    for l in linhas:
        if _comeco_do_nome(l) in outras:
            l["no_comeco"], l["pontos"] = False, l["pontos"] - PESO_NO_COMECO_DO_NOME
    return sorted(linhas, key=lambda l: (-l["pontos"], -l["nome_coberto"], l["tamanho"], l["tipo"], l["codigo"]))


def _alternativas(ordem: list[dict], confianca_alta: bool) -> list[dict]:
    """Até ALTERNATIVAS itens depois do primeiro: com confiança alta, duas variações do mesmo nome e depois nomes diferentes. Com
    confiança baixa, nomes diferentes primeiro. Quando faltam nomes diferentes, completa com as variações."""
    topo, resto = ordem[0], ordem[1:]
    escolhidas = [l for l in resto if l["nome"] == topo["nome"]][:VARIACOES_COM_CONFIANCA_ALTA] if confianca_alta else []
    nomes = {topo["nome"], *(l["nome"] for l in escolhidas)}
    for linha in resto:
        if len(escolhidas) < ALTERNATIVAS and linha["nome"] not in nomes:
            escolhidas.append(linha)
            nomes.add(linha["nome"])
    for linha in resto:
        if len(escolhidas) < ALTERNATIVAS and linha not in escolhidas:
            escolhidas.append(linha)
    return escolhidas


def _por_codigo(con: db.Conexao, texto: str, codigo: str) -> dict[str, Any]:
    itens = [i for i in catalogo_federal.buscar(con, codigo, None, ALTERNATIVAS + 1)
             if i["situacao"] == "ativo" and i.get("fora_do_arquivo_em") is None]
    return {"texto": texto, "item": _enxuto(itens[0]) if itens else None, "alternativas": [_enxuto(i) for i in itens[1:]],
            "palavras": [codigo]}


def encaixar(con: db.Conexao, texto: str) -> dict[str, Any]:
    """O item do catálogo em que o texto livre se encaixa, com as alternativas. Veja a descrição do módulo."""
    if texto.strip().isdigit() and int(texto.strip()) < 2**31:
        return _por_codigo(con, texto, texto.strip())
    palavras, servico = _palavras_com_peso(texto)
    vazio = {"texto": texto, "item": None, "alternativas": [], "palavras": [p for p, _ in palavras]}
    if not palavras:
        return vazio
    termos = [(p, raiz, peso) for (p, peso), raiz in zip(palavras, _raizes(con, [p for p, _ in palavras])) if raiz]
    fortes = [i for i, (_, _, peso) in enumerate(termos) if peso == PESO_PALAVRA]
    resumo = tem_o_resumo(con)
    for indice in fortes or range(len(termos)):
        pesados = [(p, r, PESO_PRINCIPAL if i == indice else peso) for i, (p, r, peso) in enumerate(termos)]
        linhas = _buscar(con, [termos[indice][1]], pesados, indice, servico, resumo)
        if linhas:
            break
    else:
        return vazio
    escrita = _como_escrita(texto, termos[indice][0])
    outras = _outras_palavras(linhas, escrita)
    # a escrita sem o acento pode ser a outra, e o resto do pedido diz qual: "maca fuji" é a maçã, porque nenhuma maca é fuji
    cobre = lambda quais: max((sum((l["cobertas"] >> i) % 2 for i in fortes) for l in linhas if quais(_comeco_do_nome(l))), default=0)  # noqa: E731
    pode_ser = {o for o in outras if _so_falta_acento(escrita, o)}
    if cobre(lambda c: c in pode_ser) > cobre(lambda c: c is not None and c not in outras):
        outras = set()
    linhas = _na_ordem(linhas, outras)
    faltam = [termos[i][1] for i in fortes if (linhas[0]["cobertas"] >> i) % 2 == 0]
    confianca_alta = not faltam and linhas[0]["no_comeco"]
    if faltam:
        vistas = {(l["tipo"], l["codigo"]) for l in linhas}
        linhas += [l for l in _buscar(con, faltam, pesados, indice, servico, resumo) if (l["tipo"], l["codigo"]) not in vistas]
    ordem = _na_ordem(linhas, outras)
    return {"texto": texto, "item": _enxuto(ordem[0]), "alternativas": [_enxuto(l) for l in _alternativas(ordem, confianca_alta)],
            "palavras": vazio["palavras"], "confianca": "alta" if confianca_alta else "baixa"}


def _enxuto(item: dict) -> dict:
    return {"tipo": item["tipo"], "codigo": item["codigo"], "descricao": item["descricao"]}
