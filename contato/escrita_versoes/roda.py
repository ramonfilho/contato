"""Roda uma das versões do programa que escreve, num processo só dela (01/01/2027).

Por que um processo à parte: os arquivos das versões têm nomes curtos (origem, termo, textos), iguais nas duas, e guardam na memória o que leram de cada compra. Num processo que acaba com o documento,
nada de uma compra chega à seguinte, e a versão não vê nenhuma chave do sistema.
Entrada, uma linha de JSON: {versao, nome, tipo, pacote, tabelas, antes, ja_respondido}. O pacote é o de contato/entrada_da_escrita.py. `antes` são os arquivos que o estudo desta compra deixou, para o termo.
O que acontece: o que a versão lia na pasta dos casos ela lê do pacote, a lei sai de contato/dados/base_dos_decretos, e os dados tirados de compras publicadas vêm de `tabelas`. Nenhum arquivo da
versão é mudado: só as funções que liam o Mac são trocadas aqui, na memória.
Quando a versão pergunta à IA, sai {"pergunta": {sistema, mensagem}}, e a linha seguinte da entrada é {texto, medida}. Uma versão nova pode perguntar mais de uma vez.
Saída, a última linha: {"arquivos": {nome: texto}, "avisos": [...]}, ou {"falhou": o motivo}. Os nomes são os das versões: estudo.txt, termo.txt, o_que_conferir.txt e conferir_do_estudo.txt.
Quem usa: contato/escrita_pelas_versoes.py. Como se prova: tests/test_escrita_das_versoes.py.
"""
import collections
import copy
import datetime as dt
import json
import os
import re
import sys
import tempfile
import types

AQUI = os.path.dirname(os.path.abspath(__file__))
CONTATO = os.path.dirname(AQUI)
CASO = "compra"
# o nome que cada versão procura para escolher o formato da secretaria. O sistema tem outro jeito de escrever, e a escolha é pelo código dela
NOME_DO_FORMATO = {"transcon": "TransCon", "obras": "Secretaria Municipal de Obras e Serviços Urbanos"}


def le(caminho):
    with open(caminho, encoding="utf-8") as f:
        return f.read()


def git(*pedido):
    """As duas leituras que confere/leis.py fazia no repositório: a lista dos arquivos da base das normas e o texto de um deles."""
    if pedido[0] == "ls-tree":
        pasta = os.path.join(os.path.dirname(CONTATO), pedido[-1])
        return "\n".join(sorted(os.path.relpath(os.path.join(onde, nome), os.path.dirname(CONTATO)) for onde, _, nomes in os.walk(pasta) for nome in nomes))
    return le(os.path.join(os.path.dirname(CONTATO), pedido[1].partition(":")[2]))


def no_papel(numeros):
    return f"O item {numeros[0]} indica" if len(numeros) == 1 else "Os itens " + ", ".join(map(str, numeros[:-1])) + f" e {numeros[-1]} indicam"


def com_o_fabricante_de_cada_item(pacote):
    """A versão trata o fabricante como se fosse de todos os itens, e diz que não há nenhum quando a entrada não traz a norma dele. O sistema sabe item por item (contato/fabricante_no_pedido.py):
    o motivo só se pede dos que o indicam, e o nome que só é citado aparece como citado."""
    import blocos
    import compra
    itens = pacote["entrada"]["pedido"]["itens"]
    indicam, citados = [i["numero"] for i in itens if i.get("fabricante_ou_modelo")], list(dict.fromkeys(i["cita_o_fabricante"] for i in itens if i.get("cita_o_fabricante")))
    por_item, sem_nenhum = compra.Compra._fabricante_por_item, blocos.fabricante

    def dos_que_indicam(c):
        todos, c.e.itens = c.e.itens, [i for i in c.e.itens if i.numero in indicam]
        try:
            return por_item(c).replace("Todos os itens indicam", no_papel(indicam))
        finally:
            c.e.itens = todos

    def so_citado(c):
        if getattr(c, "motivo_fabricante", ""):
            return sem_nenhum(c)
        return [f"A especificação cita {' e '.join(citados)} como exemplo, ou para dizer com o que o produto precisa funcionar. Vale o produto de qualquer fabricante que cumpra o que está escrito."]
    if indicam and len(indicam) < len(itens):
        compra.Compra._fabricante_por_item = dos_que_indicam
    if citados:
        blocos.fabricante = so_citado


def sem_ia(pedido, pergunta):
    sys.path.insert(0, os.path.join(AQUI, "sem_ia"))
    import corrige_lei
    import horario
    import lista_por_objeto
    corrige_lei.LISTA = os.path.join(AQUI, "sem_ia", "lista_da_lei.txt")
    dela = pedido["tabelas"].get("sem_ia") or {}
    horario.TABELA = [horario.Linha(*x) for x in dela.get("horario") or []]
    horario.VIZINHO = [(rua, dt.date.fromisoformat(dia), frase) for rua, dia, frase in dela.get("vizinho") or []]
    horario.ENDERECO_DE_OBRAS = dela.get("endereco_de_obras") or ""
    # a sugestão só entra quando a origem é mais antiga que a compra. A que não tem origem fica no futuro, e não entra
    lista_por_objeto.FONTES = collections.defaultdict(lambda: ("", (9999, 12, 31), ""), {**lista_por_objeto.FONTES, **(dela.get("fontes") or {})})
    import escreve
    pacote = copy.deepcopy(pedido["pacote"])
    if pacote["entrada"]["pedido"].get("codigo_da_secretaria") == "transcon":
        pacote["entrada"]["pedido"]["secretaria"] = pacote["entrada"]["pedido"]["secretaria"].replace("Transcon", "TransCon")
    com_o_fabricante_de_cada_item(pacote)
    r = escreve.escreve(pacote)
    return {"arquivos": {nome: r[chave] for nome, chave in (("estudo.txt", "estudo"), ("termo.txt", "termo"), ("o_que_conferir.txt", "perguntas")) if r.get(chave)}, "avisos": [x[2:] for x in r["avisos"].splitlines()]}


def chao(texto):
    return " ".join(texto.split()).strip(" .?:").lower()


def sem_numero_repetido(resposta, feitas, lugares):
    """A pergunta nova que levou o número de uma já respondida ganha outro número, com os lugares dela. Sem isto a resposta antiga entraria no lugar da pergunta nova, e um número errado iria para o papel.
    A que só repete a já respondida sai da lista. `lugares` é {número: os nomes dos lugares da já respondida}."""
    usadas = {int(n): chao(texto.partition(" (a) ")[0]) for n, texto in re.findall(r"(?m)^\s*(\d+)\.\s+(?:\[[^\]]+\]\s*)?(.+)$", feitas)}
    partes = re.fullmatch(r"(.*<conferir>)(.*?)(</conferir>.*|)", resposta, re.DOTALL)
    if not partes:
        return resposta
    dela = {n: {chao(x) for x in nomes} for n, nomes in lugares.items()}
    no_texto = collections.defaultdict(set)
    for n, nome in re.findall(r"\[ABERTO (\d+): ?([^\]\n]*)\]", partes[1]):
        no_texto[int(n)].add(chao(nome))
    linhas, novo = [], {}
    proximo = max([*usadas, *(int(n) for n in re.findall(r"(?m)^\s*(\d+)\.", partes[2]))], default=0)
    for linha in partes[2].split("\n"):
        m = re.match(r"\s*(\d+)\.\s+((?:\[[^\]]+\]\s*)?)(.+)", linha)
        if m and (n := int(m[1])) in usadas:
            if chao(m[3].partition(" (a) ")[0]) == usadas[n] or (no_texto[n] and no_texto[n] <= dela.get(n, set())):
                continue
            proximo += 1
            novo[n], linha = proximo, f"{proximo}. {m[2]}{m[3]}"
        linhas.append(linha)

    def troca(m):
        n = int(m[1])
        return m[0] if n not in novo or chao(m[2]) in dela.get(n, set()) else f"[ABERTO {novo[n]}: {m[2]}]"
    return re.sub(r"\[ABERTO (\d+): ?([^\]\n]*)\]", troca, partes[1]) + "\n".join(linhas) + partes[3]


def agente_redator(pedido, pergunta):
    base = os.path.join(AQUI, "agente_redator")
    fora = types.ModuleType("separa_entrada")
    fora.lista, fora.entrada = lambda: [CASO], lambda caso: copy.deepcopy({"texto_do_anexo": "", "texto_da_parecida": "", **pedido["pacote"]})
    sys.modules["separa_entrada"] = fora
    sys.path[:0] = [os.path.join(base, "versoes", pedido["nome"]), os.path.join(base, "versoes"), os.path.join(base, "versoes", "agente_redator"), os.path.join(base, "confere")]
    import leis
    leis.git = git
    import redige
    import ultima_compra
    import usos
    contados = json.loads(le(os.path.join(base, "prazos_mais_comuns.json")))
    usos.conta = lambda: ({b: contados[n]["quantas"] for n, b in (("produto", True), ("servico", False))},
                          {b: {k: collections.Counter(c) for k, c in contados[n]["prazos"].items()} for n, b in (("produto", True), ("servico", False))})
    ultimas = tuple((pedido["tabelas"].get("agente_redator") or {}).get("ultimas_compras") or ())
    ultima_compra.tabela = lambda: ultimas
    qual = redige.qual_formato

    def pelo_codigo(entrada):
        codigo = entrada["pedido"].get("codigo_da_secretaria")
        return qual({**entrada, "pedido": {**entrada["pedido"], "secretaria": NOME_DO_FORMATO.get(codigo, entrada["pedido"]["secretaria"])}})
    redige.qual_formato = pelo_codigo
    import escreve
    escreve.chama = pergunta
    if ja := pedido.get("ja_respondido"):          # o documento escrito de novo (contato/escrita_pelas_versoes.py, para_quem_escreve)
        pede, acaba = escreve.pedido, escreve.acaba

        def com_o_bloco(*a, **k):
            fixo, da_compra, *resto = pede(*a, **k)
            return (fixo, da_compra + "\n\n" + ja["bloco"], *resto)

        def com_as_feitas(raiz, caso, doc, resposta, fixos, estudo, feitas, *resto, **k):
            feitas, lugares = feitas or ja["lista"], {int(n): nomes for n, nomes in ja["lugares"].items()}
            for n, nome in re.findall(r"\[ABERTO (\d+): ?([^\]\n]*)\]", estudo or ""):
                lugares.setdefault(int(n), []).append(nome)
            return acaba(raiz, caso, doc, sem_numero_repetido(resposta, feitas, lugares), fixos, estudo, feitas, *resto, **k)
        escreve.pedido, escreve.acaba = com_o_bloco, com_as_feitas
    with tempfile.TemporaryDirectory() as raiz:
        pasta = os.path.join(raiz, "saidas", CASO)
        os.makedirs(pasta)
        for nome, texto in (pedido.get("antes") or {}).items():
            redige.grava(pasta, os.path.basename(nome), texto)
        linha = escreve.escreve(CASO, raiz)
        arquivos = {nome: le(os.path.join(pasta, nome)) for nome in sorted(os.listdir(pasta))}
    if {"estudo": "estudo.txt", "termo": "termo.txt"}[pedido["tipo"]] not in arquivos:
        return {"falhou": linha.rpartition("FALHOU ")[2][:200]}
    return {"arquivos": arquivos, "avisos": arquivos.get("avisos.txt", "").splitlines()}


def main():
    # o que a versão escreve na tela vai para o registro, e não se mistura com a resposta
    saida, sys.stdout = os.fdopen(os.dup(1), "w", encoding="utf-8"), sys.stderr
    entrada = open(0, encoding="utf-8", closefd=False)  # noqa: SIM115

    def diz(x):
        saida.write(json.dumps(x, ensure_ascii=False) + "\n")
        saida.flush()

    def pergunta(sistema, mensagem, *_):
        diz({"pergunta": {"sistema": sistema, "mensagem": mensagem}})
        r = json.loads(entrada.readline())
        return r["texto"], r["medida"]
    pedido = json.loads(entrada.readline())
    diz({"sem_ia": sem_ia, "agente_redator": agente_redator}[pedido["versao"]](pedido, pergunta))


if __name__ == "__main__":
    main()
