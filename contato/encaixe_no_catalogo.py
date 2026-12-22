"""O encaixe do texto livre do pedido num item do Catálogo Federal (item 2.1 do fluxo, 20/12/2026, refeito no mesmo dia).

Entrada: o texto que a secretaria escreveu, do jeito dela ("preciso de 20 resmas de papel sulfite a4 para a impressora").
Processamento:
1- Separa as palavras que dizem o item. Saem as palavras vazias ("preciso", "de", "para"), os rótulos de campo do catálogo que aparecem
   em quase toda descrição ("material", "uso", "tipo"), a embalagem ("resma", "pacote", e "caixa" ou "rolo" logo depois de um número) e
   as palavras que só dizem que o pedido é serviço ("serviço", "contratação", "empresa"), que viram um sinal de serviço. "500mg" vira
   "500" e "mg", "12.000" vira "12000" e "btus" vira "btu": o catálogo passa pela mesma regra na coluna busca (função
   normaliza_numero_do_catalogo da migração 0036), e "500MG" do catálogo também vira "500" e "mg".
2- A palavra principal é a primeira que sobrou, sem número e com três letras ou mais: em português o pedido começa pela coisa ("papel"
   sulfite, "manutenção" de ar condicionado). A busca só olha os itens ativos que têm a palavra principal, e cada item ganha pontos:
   3 pela principal, 1 por outra palavra, 0,5 por número ou palavra curta ("a4", "500", "mg"), 0,5 quando a principal está no nome do
   item, 1,5 quando o nome do item começa por ela (o item GASOLINA vence o LAMPIÃO A GASOLINA) e 2 para serviço quando o texto diz que é
   serviço. O desempate é a parte do nome do item que as palavras cobrem (o CLIPE PAPEL vence o CLIPE BATERIA) e, depois, a
   descrição mais curta. Quando a principal não acha nada, a palavra seguinte assume.
3- Quando o primeiro item não cobre todas as palavras, a confiança é baixa, e uma segunda busca traz os itens que têm as palavras que
   faltaram, para as alternativas mostrarem coisas de tipos diferentes.
4- Sinônimo (21/12/2026): com a confiança baixa, o encaixe procura na tabela sinonimo_do_catalogo um jeito de escrever que esteja inteiro
   no pedido ("soro fisiológico"), troca essas palavras pelo nome do catálogo ("CLORETO DE SÓDIO") e busca de novo. A reescrita vence
   quando a busca nova fica com confiança alta, e os itens da busca original vêm depois dela. Tabela vazia não muda nada.
5- Escolha pelo modelo (21/12/2026, DESLIGADA): com ENCAIXE_ESCOLHA_PELO_MODELO=1 no ambiente, os 10 primeiros candidatos de cada linha
   vão ao Haiku pelo gateway (contato/modelo.py, tarefa escolher_no_catalogo), as linhas em paralelo, e o número que ele devolve vira o
   item. Passou de LIMITE_DO_MODELO_S (1,5 s), deu erro ou veio número fora da lista, fica a ordem da busca. Os testes nunca chamam o
   modelo: passam uma escolha simulada.
Saída: o item pré-selecionado (código, tipo, descrição), até nove alternativas e as palavras usadas. O item e as alternativas são os
mesmos 10 candidatos que o modelo recebe, e a tela mostra todos, com o modelo ligado ou não. Com confiança alta, as alternativas começam
por duas variações do mesmo item (outra cor, outro tamanho) e seguem com itens de nome diferente. Com confiança baixa, os nomes
diferentes vêm primeiro. Texto só de dígitos é o código do item. Texto sem item possível devolve item vazio. Item inativo nunca é encaixado.
Tempo: uma consulta para as raízes das palavras e de uma a três buscas no índice do catálogo por texto (medido na PR com os 350.539 itens:
mediana entre 8 e 14 ms por texto conforme a carga da máquina, máximo de 64 ms, e a página do pedido com cinco linhas em uns
90 ms). O gabarito de 57 textos está em tests/encaixe_gabarito_apoio.py, e analises/gabarito_do_encaixe_no_catalogo.py mede o
encaixe nele com o catálogo inteiro e regrava o recorte que tests/test_encaixe_gabarito.py usa.
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import re
import sys
import threading
from typing import Any, Callable

from contato import catalogo_federal, db

LIMITE_DE_PALAVRAS = 8
VARIACOES_COM_CONFIANCA_ALTA = 2
LINHAS_POR_BUSCA = 20
LINHAS_POR_NOME = 3
PESO_PRINCIPAL = 3.0
PESO_PALAVRA = 1.0
PESO_FRACO = 0.5
PESO_NO_NOME = 0.5
PESO_NO_COMECO_DO_NOME = 1.5
PESO_DE_SERVICO = 2.0
CANDIDATOS_PARA_O_MODELO = 10
# A tela mostra os mesmos 10 candidatos que o modelo recebe (o pré-selecionado e 9 alternativas), com o modelo ligado ou não: a escolha
# dele só pré-seleciona, e o servidor troca com um clique (decisão do dono, 21/12/2026).
ALTERNATIVAS = CANDIDATOS_PARA_O_MODELO - 1
LIMITE_DO_MODELO_S = 1.5
SINONIMOS_POR_PEDIDO = 3
CHAVE_DO_MODELO = "ENCAIXE_ESCOLHA_PELO_MODELO"  # "1" liga. Desligada até o sim do dono, porque a chamada é paga
INSTANCIA_DO_MODELO = "ENCAIXE_INSTANCIA"  # a instância cuja chave da Anthropic e cujo teto diário a escolha usa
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
# "btus" fica "btus" no dicionário do Postgres, e o catálogo escreve "BTU". A unidade no plural vira a do catálogo.
UNIDADE_NO_SINGULAR = {"btus": "btu"}
_PALAVRA = re.compile(r"[a-z0-9]+")
_NUMERO_E_UNIDADE = re.compile(r"(\d+)([a-z]+)")
_PONTO_DE_MILHAR = re.compile(r"(\d)\.(\d{3})(?!\d)")  # a mesma regra de normaliza_numero_do_catalogo, na migração 0036
_SEM_ACENTO_SQL = f"'{catalogo_federal.ACENTOS}', '{catalogo_federal.SEM_ACENTOS}'"
# O nome do item: o PDM do material (ou o texto antes da primeira vírgula, quando não há PDM) e, no serviço, as duas primeiras partes da
# descrição ("AR CONDICIONADO - MANUTENCAO DE SISTEMAS / LIMPEZA"), porque o serviço não tem PDM e a classe dele é larga demais.
_NOME = ("CASE WHEN tipo = 'material' THEN coalesce(pdm_nome, split_part(descricao, ',', 1)) "
         "ELSE split_part(descricao, ' - ', 1) || ' - ' || split_part(descricao, ' - ', 2) END")


def _palavras_com_peso(texto: str) -> tuple[list[tuple[str, float]], bool]:
    """As palavras do texto que dizem o item, cada uma com o peso (1 a palavra, 0,5 o número e a palavra curta), e o sinal de serviço."""
    pecas: list[str] = []
    for palavra in _PALAVRA.findall(_PONTO_DE_MILHAR.sub(r"\1\2", texto.lower().translate(ACENTOS))):
        casou = _NUMERO_E_UNIDADE.fullmatch(palavra)
        pecas.extend(UNIDADE_NO_SINGULAR.get(peca, peca) for peca in (casou.groups() if casou else [palavra]))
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


def _buscar(con: db.Conexao, filtro: list[str], termos: list[tuple[str, str, float]], principal: int, servico: bool) -> list[dict]:
    """Os itens ativos que têm alguma das raízes do filtro, com os pontos do encaixe, até LINHAS_POR_NOME por nome e LINHAS_POR_BUSCA no total.

    termos: (palavra, raiz, peso) de cada palavra do texto, e principal é a posição da palavra principal nessa lista. O começo do nome
    compara a primeira palavra do nome com a principal (igual, ou a raiz com até duas letras a mais que a palavra) e, no serviço, também
    a primeira palavra depois de " - " ou de " / " ("DESINSETIZACAO / DESRATIZACAO / DEDETIZACAO"). O desempate é a parte do nome do item
    que as palavras cobrem (CLIPE vence CLIPE BATERIA em "clipes") e depois a descrição mais curta, que é o item mais geral.
    Os pontos de cada item dependem só do próprio item, e por isso a ordem não muda com o resto do catálogo (o recorte do teste do gabarito
    depende disso)."""
    palavra, raiz, _ = termos[principal]
    cobertas = " + ".join(f"{1 << i} * (busca @@ %(r{i})s::tsquery)::int" for i in range(len(termos)))
    no_nome = " + ".join(f"{1 << i} * (busca_do_nome @@ %(r{i})s::tsquery)::int" for i in range(len(termos)))
    cobertura = " + ".join(f"{peso} * ((cobertas >> {i}) %% 2)" for i, (_, _, peso) in enumerate(termos))
    nomes_cobertos = " + ".join(f"((no_nome >> {i}) %% 2)" for i in range(len(termos)))
    sql = f"""
        WITH achados AS (
            SELECT tipo, codigo, {_NOME} AS nome, {cobertas} AS cobertas, {no_nome} AS no_nome, length(busca_do_nome) AS palavras_do_nome,
                   CASE WHEN tipo = 'servico' THEN translate(lower(descricao), {_SEM_ACENTO_SQL}) ~ %(no_servico)s
                        ELSE p.primeira IN (%(palavra)s, %(raiz)s) OR (p.primeira LIKE %(prefixo)s AND length(p.primeira) <= {len(palavra) + 2})
                   END AS no_comeco,
                   length(descricao) AS tamanho
            FROM item_do_catalogo_federal
            CROSS JOIN LATERAL (SELECT translate(split_part(btrim(lower(coalesce(pdm_nome, split_part(descricao, ',', 1))), '" '), ' ', 1),
                                                 {_SEM_ACENTO_SQL}) AS primeira) AS p
            WHERE busca @@ CAST(%(filtro)s AS tsquery) AND situacao = 'ativo' AND fora_do_arquivo_em IS NULL
        ), pontuados AS (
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
        FROM escolhidos e JOIN item_do_catalogo_federal i USING (tipo, codigo)"""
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


def _ordenar(con: db.Conexao, texto: str) -> tuple[list[dict], bool, list[str], list[tuple[str, str, float]]]:
    """As linhas achadas para o texto, na ordem do encaixe, a confiança alta, as palavras e os termos (palavra, raiz, peso)."""
    palavras, servico = _palavras_com_peso(texto)
    nomes = [p for p, _ in palavras]
    if not palavras:
        return [], False, nomes, []
    termos = [(p, raiz, peso) for (p, peso), raiz in zip(palavras, _raizes(con, nomes)) if raiz]
    fortes = [i for i, (_, _, peso) in enumerate(termos) if peso == PESO_PALAVRA]
    for indice in fortes or range(len(termos)):
        pesados = [(p, r, PESO_PRINCIPAL if i == indice else peso) for i, (p, r, peso) in enumerate(termos)]
        linhas = _buscar(con, [termos[indice][1]], pesados, indice, servico)
        if linhas:
            break
    else:
        return [], False, nomes, termos
    faltam = [termos[i][1] for i in fortes if (linhas[0]["cobertas"] >> i) % 2 == 0]
    confianca_alta = not faltam and linhas[0]["no_comeco"]
    if faltam:
        vistas = {(l["tipo"], l["codigo"]) for l in linhas}
        linhas += [l for l in _buscar(con, faltam, pesados, indice, servico) if (l["tipo"], l["codigo"]) not in vistas]
    ordem = sorted(linhas, key=lambda l: (-l["pontos"], -l["nome_coberto"], l["tamanho"], l["tipo"], l["codigo"]))
    return ordem, confianca_alta, nomes, termos


def _reescritas_por_sinonimo(con: db.Conexao, termos: list[tuple[str, str, float]]) -> list[str]:
    """Os textos reescritos com o nome do catálogo no lugar do sinônimo que está inteiro no pedido, do sinônimo mais longo para o mais
    curto, até SINONIMOS_POR_PEDIDO. O sinônimo precisa ter ao menos uma palavra forte do pedido (número ou palavra curta sozinha não
    reescreve nada). Uma consulta no índice GIN de sinonimo_do_catalogo."""
    raizes = sorted({r for _, r, _ in termos})
    fortes = {r for _, r, peso in termos if peso == PESO_PALAVRA}
    if not fortes:
        return []
    linhas = con.execute(
        "SELECT nome, raizes FROM sinonimo_do_catalogo WHERE raizes <@ %s::text[] AND cardinality(raizes) > 0 "
        "ORDER BY cardinality(raizes) DESC, nome LIMIT %s",
        (raizes, SINONIMOS_POR_PEDIDO * 3),
    ).fetchall()
    textos: list[str] = []
    for linha in linhas:
        do_sinonimo = set(linha["raizes"])
        if fortes.isdisjoint(do_sinonimo):
            continue
        resto = [p for p, r, _ in termos if r not in do_sinonimo]
        texto = " ".join([linha["nome"].lower(), *resto])
        if texto not in textos:
            textos.append(texto)
        if len(textos) == SINONIMOS_POR_PEDIDO:
            break
    return textos


def _candidatos(con: db.Conexao, texto: str) -> tuple[list[dict], bool, list[str]]:
    """A ordem do encaixe para o texto, com a reescrita por sinônimo quando a busca do texto ficou com confiança baixa."""
    ordem, confianca_alta, palavras, termos = _ordenar(con, texto)
    if confianca_alta or not termos or not catalogo_federal.tem_a_estrutura_do_encaixe(con):
        return ordem, confianca_alta, palavras
    for reescrito in _reescritas_por_sinonimo(con, termos):
        nova, alta, _, _ = _ordenar(con, reescrito)
        if nova and alta:
            vistas = {(l["tipo"], l["codigo"]) for l in nova}
            return nova + [l for l in ordem if (l["tipo"], l["codigo"]) not in vistas], True, palavras
    return ordem, confianca_alta, palavras


def _lista_da_tela(ordem: list[dict], confianca_alta: bool) -> list[dict]:
    """Os candidatos da linha, na ordem da tela: o primeiro da busca e as alternativas. É a lista que o modelo recebe e a que a tela mostra."""
    return [ordem[0], *_alternativas(ordem, confianca_alta)] if ordem else []


def candidatos(con: db.Conexao, texto: str) -> list[dict]:
    """Os candidatos do texto na ordem da tela (os mesmos que a escolha pelo modelo recebe), cada um com tipo, código e descrição."""
    ordem, confianca_alta, _ = _candidatos(con, texto)
    return [_enxuto(l) for l in _lista_da_tela(ordem, confianca_alta)]


Escolha = Callable[[str, list[dict]], "int | None"]


def encaixar(con: db.Conexao, texto: str, escolher: Escolha | None = None) -> dict[str, Any]:
    """O item do catálogo em que o texto livre se encaixa, com as alternativas. Veja a descrição do módulo."""
    return encaixar_varios(con, [texto], escolher)[0]


def encaixar_varios(con: db.Conexao, textos: list[str], escolher: Escolha | None = None) -> list[dict[str, Any]]:
    """O encaixe de cada texto, na ordem. As buscas rodam uma depois da outra na conexão, e a escolha pelo modelo (quando ligada, ou
    quando o teste passa uma escolha) roda para todas as linhas ao mesmo tempo, com LIMITE_DO_MODELO_S para o conjunto."""
    escolher = escolher if escolher is not None else escolha_ligada()
    preparados: list[Any] = []
    for texto in textos:
        if texto.strip().isdigit() and int(texto.strip()) < 2**31:
            preparados.append(_por_codigo(con, texto, texto.strip()))
            continue
        ordem, confianca_alta, palavras = _candidatos(con, texto)
        preparados.append((texto, [_enxuto(l) for l in _lista_da_tela(ordem, confianca_alta)], confianca_alta, palavras))
    pendentes = {i: (p[0], p[1]) for i, p in enumerate(preparados) if isinstance(p, tuple) and len(p[1]) > 1}
    escolhas = _com_o_modelo(con, escolher, pendentes) if escolher is not None and pendentes else {}
    saida: list[dict[str, Any]] = []
    for i, preparado in enumerate(preparados):
        if isinstance(preparado, dict):
            saida.append(preparado)
            continue
        texto, lista, confianca_alta, palavras = preparado
        if not lista:
            saida.append({"texto": texto, "item": None, "alternativas": [], "palavras": palavras})
            continue
        # O escolhido só vem pré-selecionado: os outros candidatos continuam na tela, na mesma ordem, com ou sem o modelo.
        k = escolhas.get(i, 0)
        saida.append({"texto": texto, "item": lista[k], "alternativas": lista[:k] + lista[k + 1:], "palavras": palavras,
                      "confianca": "alta" if confianca_alta else "baixa", "escolha": "modelo" if i in escolhas else "busca"})
    return saida


def _com_o_modelo(con: db.Conexao, escolher: Escolha, pendentes: dict[int, tuple[str, list[dict]]]) -> dict[int, int]:
    """As escolhas, com o antes e o depois da escolha de verdade (EscolhaPeloModelo): o gasto do dia lido antes de as linhas saírem e
    o custo de cada chamada gravado depois, na conexão do pedido. A escolha simulada dos testes é só a função."""
    antes, depois = getattr(escolher, "antes", None), getattr(escolher, "depois", None)
    try:
        if antes is not None:
            antes(con)
    except Exception:  # sem o gasto do dia não há teto conferido, e a chamada não sai
        return {}
    try:
        return _escolhas(escolher, pendentes)
    finally:
        if depois is not None:
            depois(con)


def _escolhas(escolher: Escolha, pendentes: dict[int, tuple[str, list[dict]]]) -> dict[int, int]:
    """A posição que a escolha devolveu para cada linha, só das que voltaram dentro de LIMITE_DO_MODELO_S com uma posição da lista.
    Linha que passou do tempo, deu erro ou veio fora da lista fica de fora, e o encaixe dela segue a ordem da busca."""
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=len(pendentes))
    try:
        futuros = {executor.submit(escolher, texto, lista): (i, len(lista)) for i, (texto, lista) in pendentes.items()}
        prontos, _ = concurrent.futures.wait(futuros, timeout=LIMITE_DO_MODELO_S)
        escolhas: dict[int, int] = {}
        for futuro in prontos:
            i, tamanho = futuros[futuro]
            try:
                posicao = futuro.result()
            except Exception:  # a escolha é um acréscimo: erro do modelo nunca derruba o pedido
                continue
            if isinstance(posicao, int) and not isinstance(posicao, bool) and 0 <= posicao < tamanho:
                escolhas[i] = posicao
        return escolhas
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


INSTRUCAO_DA_ESCOLHA = """Você escolhe o item do Catálogo Federal de compras que é o mesmo item do pedido de uma secretaria municipal.
O pedido vem em texto livre, do jeito que o servidor escreve: nome popular, nome de mercado, abreviação, número sem ponto ou com a
unidade colada. Os candidatos vêm numerados, cada um com a descrição oficial do catálogo.
Escolha o número do candidato que é o mesmo item do pedido, com as características que o pedido diz (concentração, tamanho, potência,
forma, uso). Quando o pedido não diz uma característica, prefira a variante comum na compra de uma prefeitura (o diesel de veículo,
o remédio sem associação com outro). Responda só no formato pedido."""


def _entrada_da_escolha(texto: str, lista: list[dict]) -> str:
    linhas = "\n".join(f"{n}. {item['descricao'][:400]}" for n, item in enumerate(lista, start=1))
    return f"Pedido: {texto}\nCandidatos:\n{linhas}"


PASSO_DA_ESCOLHA = "encaixe_do_pedido"   # o passo das linhas de custo em chamada_de_ia
TAREFA_DA_ESCOLHA = "escolher_no_catalogo"


class _RegistroEmEspera:
    """O registro que o gateway recebe em cada chamada da escolha. As linhas do pedido chamam o modelo em paralelo, e a conexão do psycopg
    não aceita duas transações ao mesmo tempo, então a linha de custo fica na memória e a thread principal a grava depois, em
    chamada_de_ia, na conexão do pedido. O teto diário usa o gasto lido antes de as linhas saírem."""

    def __init__(self) -> None:
        self.gasto = 0.0
        self._linhas: list[dict] = []
        self._trava = threading.Lock()

    def ping(self) -> None:
        return None

    def gasto_hoje(self) -> float:
        return self.gasto

    def gravar(self, **campos: Any) -> str:
        with self._trava:
            self._linhas.append(campos)
        return "na-espera"

    def tirar(self) -> list[dict]:
        with self._trava:
            linhas, self._linhas = self._linhas, []
        return linhas


class EscolhaPeloModelo:
    """A escolha de verdade: o Haiku pelo gateway (contato/modelo.py, tarefa escolher_no_catalogo), com o modelo trocável na
    configuração da instância, o teto diário dela e o custo de cada chamada em chamada_de_ia (contato/chamadas_de_ia.py, passo
    PASSO_DA_ESCOLHA). O cliente para em LIMITE_DO_MODELO_S e não repete a chamada. Chamada com o texto e a lista, devolve a posição
    (0 é o primeiro candidato). A chamada que termina depois do limite grava o custo na rodada seguinte."""

    def __init__(self, instancia: str, cliente: Any = None) -> None:
        from contato import config, modelo  # só quando a chave liga: o teste e a busca sem modelo não carregam o cliente

        self._modelo = modelo
        self.cfg = config.carregar(instancia)
        self.cliente = (cliente if cliente is not None else modelo._cliente(self.cfg)).with_options(
            timeout=LIMITE_DO_MODELO_S, max_retries=0)
        self.tipos = modelo.tipos_das_tarefas(self.cfg)
        self.registro = _RegistroEmEspera()

    def antes(self, con: db.Conexao) -> None:
        from contato import chamadas_de_ia

        self.registro.gasto = chamadas_de_ia.gasto_hoje(con)

    def __call__(self, texto: str, lista: list[dict]) -> int | None:
        resultado = self._modelo.chamar(self.cfg, TAREFA_DA_ESCOLHA, _entrada_da_escolha(texto, lista), bloco_fixo=INSTRUCAO_DA_ESCOLHA,
                                        cliente=self.cliente, registro=self.registro)
        numero = json.loads(resultado.texto).get("numero")
        return numero - 1 if isinstance(numero, int) and not isinstance(numero, bool) else None

    def depois(self, con: db.Conexao) -> None:
        from contato import chamadas_de_ia

        registro = chamadas_de_ia.RegistroDoPiloto(con, passo=PASSO_DA_ESCOLHA, documento=None, tipos=self.tipos)
        for campos in self.registro.tirar():
            try:
                registro.gravar(**campos)
            except Exception as erro:  # o custo nunca derruba o pedido: a linha sai no stderr, como no gateway
                pendente = {**campos, "falha": f"{type(erro).__name__}: {erro}"[:300]}
                print("REGISTRO_PENDENTE " + json.dumps(pendente, ensure_ascii=False, default=str), file=sys.stderr, flush=True)


def escolha_pelo_modelo(instancia: str) -> EscolhaPeloModelo:
    return EscolhaPeloModelo(instancia)


_ESCOLHA_LIGADA: dict[str, Escolha] = {}


def escolha_ligada() -> Escolha | None:
    """A escolha pelo modelo quando a chave ENCAIXE_ESCOLHA_PELO_MODELO=1 e a instância ENCAIXE_INSTANCIA estão no ambiente, e None
    (a busca sozinha) no resto."""
    if os.environ.get(CHAVE_DO_MODELO) != "1":
        return None
    instancia = os.environ.get(INSTANCIA_DO_MODELO, "")
    if not instancia:
        return None
    if instancia not in _ESCOLHA_LIGADA:
        _ESCOLHA_LIGADA[instancia] = escolha_pelo_modelo(instancia)
    return _ESCOLHA_LIGADA[instancia]


def _enxuto(item: dict) -> dict:
    return {"tipo": item["tipo"], "codigo": item["codigo"], "descricao": item["descricao"]}
