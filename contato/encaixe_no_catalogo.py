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
from collections.abc import Callable
from typing import Any

from contato import catalogo_federal, db, palavra_inteira
from contato.leitura_com_prazo import hora_de_fechar, se_der

LIMITE_DE_PALAVRAS = 8
ALTERNATIVAS = 4
VARIACOES_COM_CONFIANCA_ALTA = 2
LINHAS_POR_BUSCA = 20
LINHAS_ATE_A_PALAVRA_INTEIRA = 300      # a raiz do Postgres junta poste, posto e posta: a busca lê mais linhas antes de desistir da palavra inteira
LINHAS_POR_NOME = 3
PESO_PRINCIPAL = 3.0
PESO_PALAVRA = 1.0
PESO_FRACO = 0.5
PESO_NO_NOME = 0.5
PESO_NO_COMECO_DO_NOME = 1.5
PESO_DE_SERVICO = 2.0
ACENTOS = str.maketrans(catalogo_federal.ACENTOS, catalogo_federal.SEM_ACENTOS)
PALAVRAS_SEM_ITEM = frozenset(
    ["a", "o", "as", "os", "um", "uma", "uns", "umas", "de", "da", "do", "das", "dos", "em", "no", "na", "nos", "nas", "para", "por", "com", "sem", "e", "ou", "que", "ao", "aos", "pelo", "pela", "pelos", "pelas", "preciso", "precisamos", "precisa", "quero", "queremos", "necessito", "necessitamos", "solicito", "solicitamos", "pedir", "pedido", "comprar", "compra", "adquirir", "aquisicao", "favor", "ter", "ser", "seja", "sao", "mais", "menos", "cerca", "unidade", "unidades", "unid", "und", "un", "pecas", "peca", "fornecimento", "fornecer", "material", "materiais", "produto", "produtos", "item", "itens", "uso", "tipo", "modelo", "nome", "aplicacao", "cor", "qualidade", "novo", "nova", "novos", "novas"])
SINAL_DE_SERVICO = frozenset(["servico", "servicos", "contratacao", "contratar", "empresa", "especializada", "especializado", "prestacao"])
EMBALAGENS = frozenset(["resma", "resmas", "pacote", "pacotes", "frasco", "frascos", "fardo", "fardos", "galao", "galoes", "embalagem", "embalagens", "cartela", "cartelas", "duzia", "duzias"])
EMBALAGENS_DEPOIS_DE_NUMERO = frozenset(["caixa", "caixas", "cx", "rolo", "rolos", "lata", "latas", "kit", "kits", "jogo", "jogos"])
UNIDADES = frozenset(["litro", "litros", "metro", "metros", "quilo", "quilos", "grama", "gramas", "mililitro", "mililitros", "polegada", "polegadas", "volts", "watts"])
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


def _buscar(con: db.Conexao, filtro: list[str], termos: list[tuple[str, str, float]], principal: int, servico: bool, resumo: bool = True,
            por_nome: int | None = None, por_busca: int | None = None) -> list[dict]:
    return _buscar_contando(con, filtro, termos, principal, servico, [-1], resumo, por_nome, por_busca)[0]


def _buscar_contando(con: db.Conexao, filtro: list[str], termos: list[tuple[str, str, float]], principal: int, servico: bool, contam: list[int], resumo: bool = True,
                     por_nome: int | None = None, por_busca: int | None = None, com_descricao: bool = True) -> list[list[dict]]:
    """Os itens ativos que têm alguma das raízes do filtro, com os pontos do encaixe, até LINHAS_POR_NOME por nome e LINHAS_POR_BUSCA no total.

    termos: (palavra, raiz, peso) de cada palavra do texto, e principal é a posição da palavra principal nessa lista. O começo do nome
    compara a primeira palavra do nome com a principal (igual, ou a raiz com até duas letras a mais que a palavra) e, no serviço, também
    a primeira palavra depois de " - " ou de " / " ("DESINSETIZACAO / DESRATIZACAO / DEDETIZACAO"). O desempate é a parte do nome do item
    que as palavras cobrem (CLIPE vence CLIPE BATERIA em "clipes") e depois a descrição mais curta, que é o item mais geral.
    contam: uma lista de resultados para cada número, em que cada bit ligado é um termo que vale ponto (-1 são todos). O mesmo nome com o resto do pedido e sozinho lê os mesmos itens, e uma
    ida ao banco responde às duas perguntas. O nome é comparado uma vez por nome, e não uma vez por item: em "papel" são 2,4 mil nomes para 11,6 mil itens (27/12/2026).
    Os pontos de cada item dependem só do próprio item, e por isso a ordem não muda com o resto do catálogo (o recorte do teste do gabarito
    depende disso)."""
    palavra, raiz, _ = termos[principal]
    # cada palavra pergunta ao índice quais itens do filtro a têm: a linha da tabela não guarda as palavras, só o código, o nome e o tamanho
    tem = " UNION ALL ".join(f"SELECT servico, codigo, nome, tamanho, {1 << i} FROM item_ativo_do_catalogo "
                             f"WHERE palavras_do_item_do_catalogo(servico, codigo) @@ (%(filtro)s::tsquery && %(r{i})s::tsquery)" for i in range(len(termos)))
    no_nome = " + ".join(f"{1 << i} * (n.busca @@ %(r{i})s::tsquery)::int" for i in range(len(termos)))
    cobertura = " + ".join(f"{peso}::float8 * (((cobertas & contam) >> {i}) %% 2)" for i, (_, _, peso) in enumerate(termos))
    nomes_cobertos = " + ".join(f"(((no_nome & contam) >> {i}) %% 2)" for i in range(len(termos)))
    achados = f"""WITH tem (servico, codigo, nome, tamanho, palavra) AS ({tem}), itens AS (
            SELECT * FROM (SELECT *, row_number() OVER (PARTITION BY nome, cobertas ORDER BY tamanho, codigo) AS no_empate
                           FROM (SELECT servico, codigo, nome, tamanho, sum(palavra)::int AS cobertas FROM tem GROUP BY servico, codigo, nome, tamanho) AS com_palavras) AS com_empate
            WHERE servico OR no_empate <= {por_nome or LINHAS_POR_NOME}
        ), nomes AS MATERIALIZED (
            SELECT n.id, n.nome, {no_nome} AS no_nome, length(n.busca) AS palavras_do_nome,
                   p.primeira IN (%(palavra)s, %(raiz)s) OR (p.primeira LIKE %(prefixo)s AND length(p.primeira) <= {len(palavra) + 2}) AS no_comeco
            FROM (SELECT DISTINCT nome FROM itens) AS d JOIN nome_do_item_no_catalogo n ON n.id = d.nome
            CROSS JOIN LATERAL (SELECT translate(split_part(btrim(lower(n.nome), '" '), ' ', 1), {_SEM_ACENTO_SQL}) AS primeira) AS p
        ), achados AS MATERIALIZED (
            SELECT CASE WHEN servico THEN 'servico' ELSE 'material' END AS tipo, codigo, n.nome, cobertas, n.no_nome, n.palavras_do_nome, tamanho,
                   CASE WHEN NOT servico THEN n.no_comeco
                        WHEN tamanho <= length(n.nome) THEN translate(lower(n.nome), {_SEM_ACENTO_SQL}) ~ %(no_servico)s
                        ELSE (SELECT translate(lower(d.descricao), {_SEM_ACENTO_SQL}) ~ %(no_servico)s
                              FROM item_do_catalogo_federal d WHERE d.tipo = 'servico' AND d.codigo = itens.codigo) END AS no_comeco
            FROM itens JOIN nomes n ON n.id = itens.nome
        )""" if resumo else _achados_no_catalogo_inteiro(termos, palavra, raiz)
    sql = f"""
        {achados}, pontuados AS (
            SELECT vez, tipo, codigo, nome, cobertas & contam AS cobertas, no_comeco, tamanho,
                   {cobertura} + {PESO_NO_NOME}::float8 * (tipo = 'servico' OR (no_nome >> {principal}) %% 2 = 1)::int
                   + {PESO_NO_COMECO_DO_NOME}::float8 * no_comeco::int + {PESO_DE_SERVICO if servico else 0}::float8 * (tipo = 'servico')::int AS pontos,
                   CASE WHEN tipo = 'servico' THEN 1.0 ELSE ({nomes_cobertos})::float8 / greatest(palavras_do_nome, 1) END AS nome_coberto
            FROM achados CROSS JOIN unnest(%(contam)s::int[]) WITH ORDINALITY AS c(contam, vez)
        ), por_nome AS (
            SELECT *, row_number() OVER (PARTITION BY vez, nome COLLATE "C" ORDER BY pontos DESC, nome_coberto DESC, tamanho, tipo COLLATE "C", codigo) AS no_mesmo_nome
            FROM pontuados
        ), escolhidos AS (
            SELECT * FROM (SELECT *, row_number() OVER (PARTITION BY vez ORDER BY pontos DESC, nome_coberto DESC, tamanho, tipo COLLATE "C", codigo) AS lugar
                           FROM por_nome WHERE no_mesmo_nome <= {por_nome or LINHAS_POR_NOME}) AS com_lugar
            WHERE lugar <= {por_busca or LINHAS_POR_BUSCA} ORDER BY vez, lugar LIMIT {len(contam) * (por_busca or LINHAS_POR_BUSCA)}      -- o LIMIT diz ao Postgres que são poucos, e ele acha cada item pelo índice
        )
        SELECT e.vez, e.tipo, e.codigo, {'i.descricao, i.classe_nome' if com_descricao else 'NULL AS descricao, NULL'} AS classe, e.nome, e.pontos, e.cobertas, e.no_comeco, e.nome_coberto, e.tamanho
        FROM escolhidos e {'JOIN item_do_catalogo_federal i USING (tipo, codigo)' if com_descricao else ''}
        ORDER BY e.vez, e.lugar"""
    sobra = max(0, len(palavra) + 2 - len(raiz))
    parametros = {f"r{i}": r if r.startswith("(") else f"'{r}'" for i, (_, r, _) in enumerate(termos)} | {
        "palavra": palavra, "raiz": raiz, "prefixo": raiz + "%", "contam": contam,
        # No serviço, a cabeça é o começo da descrição, o começo de cada parte depois de " - " e, só na primeira parte, a palavra depois de
        # uma barra: "DESINSETIZACAO / DESRATIZACAO / DEDETIZACAO" lista o mesmo serviço, e "MANUTENCAO GERADOR - VAPOR / GASOLINA" não é
        # um serviço de gasolina.
        "no_servico": f"(^([^-]*/ *)?|- *)(servicos? (de )?|prestacao de servicos? (de )?)?({palavra}|{raiz}[a-z]{{0,{sobra}}})\\M",
        "filtro": " | ".join(f"'{r}'" for r in filtro)}
    saida: list[list[dict]] = [[] for _ in contam]
    for l in con.execute(sql, parametros).fetchall():
        saida[l["vez"] - 1].append({"tipo": l["tipo"], "codigo": l["codigo"], "descricao": l["descricao"], "nome": l["nome"], "classe": l["classe"], "pontos": float(l["pontos"]),
                                    "cobertas": int(l["cobertas"]), "no_comeco": bool(l["no_comeco"]), "nome_coberto": float(l["nome_coberto"]), "tamanho": int(l["tamanho"])})
    return saida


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


def _so_a_palavra_inteira(escrita: str, linhas: list[dict], ler_mais: Callable[[int], list[dict]]) -> list[dict]:
    """Os itens que têm a palavra inteira, com plural e acento contando como a mesma. A regra é a da busca do alto da página (contato/palavra_inteira.py).
    O caso é do Ramon, em 27/12/2026: "poste" trazia posto de serviço, e "bota" trazia bote. Quando nenhum item tem a palavra inteira, a lista fica como veio."""
    def tem(linha: dict) -> bool:
        return any(palavra_inteira.mesma(escrita, p) for p in palavra_inteira.palavras(linha["descricao"]))

    if all(map(tem, linhas)):
        return linhas
    inteiras = [l for l in ler_mais(LINHAS_ATE_A_PALAVRA_INTEIRA) if tem(l)]
    return palavra_inteira.em_ordem(escrita, inteiras, lambda l: l["descricao"])[:LINHAS_POR_BUSCA] or linhas


def produto_antes(texto: str, itens: list[dict]) -> list[dict]:
    """Quem escreve só o nome de uma coisa ("poste", "cadeira") quer a coisa: os materiais que se chamam assim vêm primeiro, depois os outros materiais, e o serviço feito com ela no fim.
    Com medida, com ação ou com mais de duas palavras, a ordem fica como veio."""
    ditas, servico = _palavras_com_peso(texto)
    if servico or not 1 <= len(ditas) <= 2 or any(p[0].isdigit() for p, _ in ditas):
        return itens
    coisa = ditas[0][0].rstrip("s")

    def lugar(item: dict) -> int:
        if item["tipo"] == "servico":
            return 2
        nome = _PALAVRA.findall(item["descricao"].partition(",")[0].lower().translate(ACENTOS))
        return 0 if nome and nome[0].rstrip("s") == coisa else 1
    return sorted(itens, key=lugar) if any(lugar(i) == 0 for i in itens) else itens


def encaixar(con: db.Conexao, texto: str) -> dict[str, Any]:
    """O item do catálogo em que o texto livre se encaixa, com as alternativas. Veja a descrição do módulo."""
    if texto.strip().isdigit() and int(texto.strip()) < 2**31:
        return _por_codigo(con, texto, texto.strip())
    return _com_as_alternativas(texto, *_em_ordem(con, texto))


def _com_as_alternativas(texto: str, ordem: list[dict], confianca_alta: bool, palavras: list[str]) -> dict[str, Any]:
    if not ordem:
        return {"texto": texto, "item": None, "alternativas": [], "palavras": palavras}
    ordem = produto_antes(texto, ordem)
    return {"texto": texto, "item": _enxuto(ordem[0]), "alternativas": [_enxuto(l) for l in _alternativas(ordem, confianca_alta)],
            "palavras": palavras, "confianca": "alta" if confianca_alta else "baixa"}


def _em_ordem(con: db.Conexao, texto: str, resumo: bool | None = None) -> tuple[list[dict], bool, list[str]]:
    """(os itens que a busca achou, do melhor para o pior, se a confiança é alta, as palavras do texto)."""
    palavras, servico = _palavras_com_peso(texto)
    ditas = [p for p, _ in palavras]
    if not palavras:
        return [], False, ditas
    termos = [(p, raiz, peso) for (p, peso), raiz in zip(palavras, _raizes(con, [p for p, _ in palavras])) if raiz]
    fortes = [i for i, (_, _, peso) in enumerate(termos) if peso == PESO_PALAVRA]
    resumo = tem_o_resumo(con) if resumo is None else resumo
    for indice in fortes or range(len(termos)):
        pesados = [(p, r, PESO_PRINCIPAL if i == indice else peso) for i, (p, r, peso) in enumerate(termos)]
        linhas = _buscar(con, [termos[indice][1]], pesados, indice, servico, resumo)
        if linhas:
            break
    else:
        return [], False, ditas
    escrita = _como_escrita(texto, termos[indice][0])
    linhas = _so_a_palavra_inteira(escrita, linhas, lambda quantas: _buscar(con, [termos[indice][1]], pesados, indice, servico, resumo, por_busca=quantas))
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
    return _na_ordem(linhas, outras), confianca_alta, ditas


def _enxuto(item: dict) -> dict:
    return {"tipo": item["tipo"], "codigo": item["codigo"], "descricao": item["descricao"]}


# ------------------------------------------------------------------------------------------------- os candidatos que o modelo lê
# A busca acima compara palavra com palavra e parte da primeira palavra forte do pedido. O modelo (contato/escolha_do_item.py) diz com que nomes o
# Catálogo chama a coisa, e a busca abaixo procura cada nome junto com o resto do pedido: o nome acha a família, e as medidas, as cores e as outras
# palavras do pedido escolhem que variações dela o modelo lê (27/12/2026: em 3 dos 10 pedidos perdidos no ensaio de 22/12 a família certa estava entre
# os 50 itens, e a medida ou a cor pedida tinha ficado de fora).
NOMES_POR_PEDIDO = 8
VARIACOES_POR_NOME = 8
LINHAS_POR_NOME_DO_MODELO = 24
CANDIDATOS_DO_MODELO = 100
SERVICOS_DO_MODELO = 120         # o nome do serviço é largo e curto, e a palavra que o pedido usa quase nunca está nele: o modelo lê todos os da mesma ação
PALAVRAS_COM_O_MODELO = 14
PESO_DO_NOME_DITO = 1.5
_PNEU = re.compile(r"(\d{2,3})/(\d{2,3})\s*(?:aro|r|x|-)?\s*(\d{2})(?!\d)")
_NUMERO_ESCRITO = re.compile(r"(?<![\d.,/])(\d+(?:[.,/]\d+)*)\s*([a-z]{1,3}\b)?")
_EM_MILESIMOS = {"cm": 10, "l": 1000, "lt": 1000, "kg": 1000}      # o Catálogo escreve em mm, ml e g boa parte do que o pedido traz em cm, l e kg


def _medidas(texto: str) -> list[tuple[str, str]]:
    """Cada número do pedido com a pergunta que o acha no Catálogo, que escreve a mesma medida de vários jeitos: 90/90X18 para 90/90 R18, 4,7 para 4.7,
    1.000 para 1000, 100G colado e 500 MM para 50 cm. O Postgres guarda "4,7" em dois pedaços e "90/90x18" num só."""
    escrito = unicodedata.normalize("NFC", texto).lower().translate(ACENTOS)
    achadas: dict[str, list[str]] = {}
    for a, b, aro in _PNEU.findall(escrito):
        achadas[f"{a}/{b}-{aro}"] = [f"'{a}/{b}x{aro}'", f"'{a}/{b}r{aro}'", f"'{a}/{b}-{aro}'", f"('{a}/{b}' & ('{aro}' | 'r{aro}' | 'x{aro}'))"]
    for numero, unidade in _NUMERO_ESCRITO.findall(re.sub(r"(?<=\d)x(?=\d)", " x ", escrito)):
        ponto = numero.replace(",", ".")
        formas = [f"'{ponto}'"]
        if "," in numero or ("." in numero and not re.fullmatch(r"\d{1,3}(\.\d{3})+", numero)):
            formas.append("(" + " & ".join(f"'{p}'" for p in re.split(r"[.,/]", numero)) + ")")
        elif numero.isdigit():
            formas += [f"'x{numero}'", f"'r{numero}'"] + ([f"'{int(numero):,}'".replace(",", ".")] if int(numero) >= 1000 else [])
            if unidade in _EM_MILESIMOS and int(numero) < 10000:
                mil = int(numero) * _EM_MILESIMOS[unidade]
                formas += [f"'{mil}'"] + ([f"'{mil:,}'".replace(",", ".")] if mil >= 1000 else [])
        elif re.fullmatch(r"\d{1,3}(\.\d{3})+", numero):
            formas.append(f"'{numero.replace('.', '')}'")
        achadas.setdefault(numero, formas + ([f"'{ponto}{unidade}'"] if unidade else []))
    return [(numero, "(" + " | ".join(dict.fromkeys(formas)) + ")") for numero, formas in achadas.items()]


def _do_nome(con: db.Conexao, nome: str, texto: str, resumo: bool, raiz_de: dict[str, str | None]) -> tuple[list[dict], list[dict]]:
    """Os itens das famílias que têm a palavra principal do nome que o modelo disse, com as variações na ordem do que o pedido traz, e os mesmos itens na ordem do nome sozinho."""
    do_nome, servico = _palavras_com_peso(nome)
    palavras = [p for p, _ in do_nome if not p[0].isdigit()]
    termos: list[tuple[str, str, float]] = []
    for i, palavra in enumerate(palavras + [p for p, _ in _palavras_com_peso(texto)[0] if not p[0].isdigit() and p not in {x for x, _ in do_nome}]):
        raiz = raiz_de.get(palavra)
        if raiz and raiz not in {r for _, r, _ in termos}:
            termos.append((palavra, raiz, PESO_DO_NOME_DITO if i < len(palavras) else PESO_PALAVRA if len(palavra) > 2 else PESO_FRACO))
    fortes = [i for i, (palavra, _, peso) in enumerate(termos) if peso == PESO_DO_NOME_DITO and len(palavra) > 2]
    medidas = [(numero, pergunta, PESO_PALAVRA) for numero, pergunta in _medidas(f"{nome} {texto}")]
    termos = (termos[:PALAVRAS_COM_O_MODELO - min(len(medidas), 6)] + medidas)[:PALAVRAS_COM_O_MODELO]
    so_dele = {numero for numero, _ in _medidas(nome)}
    sozinho = sum(1 << i for i, (palavra, _, peso) in enumerate(termos) if peso == PESO_DO_NOME_DITO or palavra in so_dele)
    for indice in (i for i in fortes if i < len(termos)):
        pesados = [(p, r, PESO_PRINCIPAL if i == indice else peso) for i, (p, r, peso) in enumerate(termos)]
        com_o_pedido, do_nome_so = _buscar_contando(con, [termos[indice][1]], pesados, indice, servico, [-1, sozinho], resumo, VARIACOES_POR_NOME,
                                                    SERVICOS_DO_MODELO if servico else LINHAS_POR_NOME_DO_MODELO, com_descricao=False)
        if com_o_pedido:
            return com_o_pedido, do_nome_so
    return [], []


def para_o_modelo(con: db.Conexao, texto: str, nomes: list[str]) -> list[dict[str, Any]]:
    """Os itens que o modelo lê para escolher: os que a tela já mostra e, um de cada vez, os da busca pelo texto do pedido e os de cada nome que ele
    disse, uma vez com o resto do pedido, que acha a variação pela medida, e outra sozinho, que acha a família quando as palavras do pedido atrapalham."""
    ditos = nomes[:NOMES_POR_PEDIDO]
    achado, dos_nomes = ([], False, []), []

    def procurar() -> None:
        nonlocal achado
        resumo = tem_o_resumo(con)
        achado = _em_ordem(con, texto, resumo)
        todas = list(dict.fromkeys(p for t in [texto, *ditos] for p, _ in _palavras_com_peso(t)[0] if not p[0].isdigit()))
        raiz_de = dict(zip(todas, _raizes(con, todas), strict=True))      # uma ida ao banco para as palavras de todos os nomes
        for nome in [*ditos, texto]:
            dos_nomes.append(_do_nome(con, nome, texto, resumo, raiz_de))

    se_der(procurar, None)
    hora_de_fechar(con)
    primeiro = se_der(lambda: encaixar(con, texto), _com_as_alternativas(texto, *achado)) if texto.strip().isdigit() else _com_as_alternativas(texto, *achado)
    do_texto = dos_nomes.pop()[0] if len(dos_nomes) > len(ditos) else []
    filas = [achado[0], *(com_o_pedido for com_o_pedido, _ in dos_nomes), do_texto, *(sozinho for _, sozinho in dos_nomes)]
    saida: dict[tuple[str, int], dict] = {}
    for posicao in range(max((len(f) for f in filas), default=0)):
        for fila in filas:
            if posicao < len(fila) and len(saida) < CANDIDATOS_DO_MODELO + (SERVICOS_DO_MODELO if fila[posicao]["tipo"] == "servico" else 0):
                saida.setdefault((fila[posicao]["tipo"], fila[posicao]["codigo"]), fila[posicao])
    da_busca = [(i["tipo"], i["codigo"]) for i in ([primeiro["item"]] if primeiro["item"] else []) + primeiro["alternativas"]]      # os que a tela já mostra
    # a descrição vem uma vez só, e só dos que ficaram: as buscas dos nomes acham o mesmo item várias vezes, e cada descrição é uma página do disco
    chaves = [*saida, *(chave for chave in da_busca if chave not in saida)]
    faltam = [chave for chave in chaves if saida.get(chave, {}).get("descricao") is None]
    lidos = {(l["tipo"], l["codigo"]): l for l in se_der(lambda: con.execute(
        "SELECT tipo, codigo, descricao, classe_nome AS classe FROM item_do_catalogo_federal WHERE (tipo, codigo) IN (SELECT * FROM unnest(%s::text[], %s::int[]))",
        ([t for t, _ in faltam], [c for _, c in faltam])).fetchall(), [])} if faltam else {}
    return [{**_enxuto(l), "classe": l["classe"] or "", "da_busca": chave in da_busca} for chave in chaves
            if (l := lidos.get(chave) or saida.get(chave)) and l["descricao"]]
