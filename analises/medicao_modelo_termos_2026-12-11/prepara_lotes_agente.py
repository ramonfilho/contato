"""Prepara a passada grande da classificação por agente: os contratos que a busca por termo não resolve sozinha,
fatiados em lotes de uns 300, sem chamar modelo de linguagem nenhum.

Entrada: as tabelas das partes 1 e 2 do estudo dos termos (dados/estudo_termos_2026-12-11.md, na pasta de trabalho),
o catálogo em uso (instancias/produtos.toml) e o arquivo dos termos novos do estudo (novos.toml).
O que acontece, em cinco comandos:
  termos   aplica a regra "9 de 10" da oitava rodada da medição (um termo resolve sozinho quando 9 ou mais das 10
           amostras lidas caem do mesmo lado: produto, módulo ou fora) e lista os termos mistos ou sem amostra lida,
           com o número de contratos que o estudo contou para cada um. A leitura das células segue a da oitava
           rodada, e a conta fecha nos números dela: 58 termos e 8.935 contratos, somados com repetição.
  baixa    lê do banco (operação consulta.ler da função contato-venda-banco, perfil agentes, só SELECT) os contratos do
           PNCP de 12 meses que casam com os termos mistos, em fatias de 4 dias, e guarda cada fatia num arquivo. A
           fatia que estoura o limite de 500 linhas ou de 10 segundos é refeita em fatias de 1 dia, e o dia que ainda
           passa de 500 linhas é lido em páginas de 400. --chaves limita a leitura a alguns termos (produto|termo).
           Nenhum dado de fornecedor sai do banco: as colunas são chave de origem, órgão, uf, município, data e objeto.
  lotes    junta as fatias de uma ou mais pastas de estado, fica só com os termos mistos de hoje, uma linha por
           (produto, termo, contrato), e grava lotes_agente/lote_NN.jsonl com uns 300 contratos cada, mais
           lotes_agente/INDICE.json com a conta por lote e por termo. A linha leva só id, produto, termo, órgão e
           objeto, para três lotes caberem no contexto de um agente. O objeto sai sem CPF e sem e-mail, e a palavra
           que nomeia quem fabrica um produto (e as palavras que a contêm) vira sinônimo, porque o pedido de
           12/12/2026 tirou essa palavra de todos os arquivos da passada.
  confere  diz, para cada lote pedido, quantas respostas válidas o agente já gravou e quais id faltam.
  conta    soma as respostas dos lotes pelas frases do Ramon (classifica.pelo_criterio), sem modelo.
Saída: os lotes em analises/medicao_modelo_termos_2026-12-11/lotes_agente/, lidos pelo agente classificador segundo o
ROTEIRO.md da mesma pasta. A resposta do agente (respostas_agente_lote_NN.jsonl) é lida por classifica.le_respostas,
porque o id de cada linha é produto|termo|posicao, como em classifica.chave().

Uso:
  python3 prepara_lotes_agente.py termos
  python3 prepara_lotes_agente.py baixa <pasta de estado> [--paralelo 4] [--teste] [--chaves produto|termo ...]
  python3 prepara_lotes_agente.py lotes <pasta de estado> [<outra pasta> ...] [--tamanho 300]
  python3 prepara_lotes_agente.py confere lote_01 [lote_02 ...]
  python3 prepara_lotes_agente.py conta
"""
import argparse
import json
import math
import re
import subprocess
import sys
import tomllib
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parent.parent
TRABALHO = Path("/Users/ramonmoreira/Desktop/empregabilidade/estrategia/escritorio_2026-10/dados")
ESTUDO = TRABALHO / "estudo_termos_2026-12-11.md"
CATALOGO = RAIZ / "instancias" / "produtos.toml"
NOVOS = TRABALHO / "medicao_modelo_termos_2026-12-11" / "estudo_original" / "novos.toml"
LOTES = AQUI / "lotes_agente"
INICIO, FIM = date(2025, 12, 10), date(2026, 12, 10)
ACENTOS = ("áàâãäéèêëíìîïóòôõöúùûüç", "aaaaaeeeeiiiiooooouuuuc")
LIMIAR = 0.9  # a regra "9 de 10"
PAGINA = 400  # linhas por página no dia que passa das 500 linhas da consulta de leitura

# O nome do produto na tabela do estudo e o identificador dele no catálogo.
PRODUTO_DO_ESTUDO = {
    "atendimento ao cidadão": "atendimento", "atendimento": "atendimento", "ouvidoria e e-sic": "ouvidoria",
    "ouvidoria": "ouvidoria", "módulo do contribuinte": "contribuinte", "lembrete de consulta": "lembrete_consulta",
    "atendimento do saae": "saae", "atendimento da câmara": "camara",
    "atendimento do instituto de previdência": "rpps", "instituto de previdência": "rpps",
    "transitolândia (fora do catálogo)": "transitolandia", "central de voz": "central_voz",
    "ata da sessão": "ata_legislativa", "protocolo e processo digital": "protocolo", "protocolo": "protocolo",
    "plataforma do contribuinte e cobrança": "plataforma_contribuinte", "assistente do servidor": "assistente_servidor",
    "redação legislativa": "redacao_legislativa", "processo legislativo": "processo_legislativo",
    "papel zero": "papel_zero", "treinamento de ia": "treino_ia", "transparência das emendas": "emendas",
    "emendas": "emendas", "leitura das redes sociais": "redes", "site da câmara": "site", "hospedagem": "hospedagem",
    "e-mail da câmara": "email", "participação do cidadão": "participacao", "gestão de gabinete": "gabinete",
    "ia para tarefas do gabinete": "automacao",
}

# A palavra que nomeia quem fabrica um produto, e as palavras que a contêm, viram sinônimo no objeto, porque o pedido
# de 12/12/2026 tirou essa palavra de todos os arquivos da passada. A letra entre colchetes deixa a palavra fora deste
# arquivo também. Cada troca é (expressão, singular, plural).
TROCAS = [
    (re.compile(r"\blogom[a]rca(s?)\b", re.IGNORECASE), "logotipo", "logotipos"),
    (re.compile(r"\bcom[a]rca(s?)\b", re.IGNORECASE), "circunscrição", "circunscrições"),
    (re.compile(r"\bdem[a]rca[cç](ão|ao|ões|oes)\b", re.IGNORECASE), "delimitação", "delimitações"),
    (re.compile(r"\brem[a]rca[cç](ão|ao|ões|oes)\b", re.IGNORECASE), "reagendamento", "reagendamentos"),
    (re.compile(r"\bm[a]rca[cç](ão|ao|ões|oes)\b", re.IGNORECASE), "agendamento", "agendamentos"),
    (re.compile(r"\bm[a]rca(s?)\b", re.IGNORECASE), "fabricante", "fabricantes"),
]
RESTO = re.compile(r"m[a]rca", re.IGNORECASE)
CPF = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def normaliza(texto):
    """Minúsculas, sem acento e só letra ou número, como a busca por termo da captação normaliza o objeto."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", sem_acento).split())


def linhas_da_tabela(texto, titulo):
    """As linhas de dados da tabela markdown que vem logo depois do título dado, como listas de células."""
    trecho = texto.split(titulo, 1)[1]
    linhas = []
    for linha in trecho.splitlines():
        if linha.startswith("|"):
            celulas = [c.strip() for c in linha.strip().strip("|").split("|")]
            if celulas and not all(set(c) <= {"-", " "} for c in celulas):
                linhas.append(celulas)
        elif linhas:
            break
    return linhas[1:]  # sem o cabeçalho


def lado_e_razao(celula):
    """O lado em que a amostra lida cai (produto, modulo, fora) e a razão do lado dominante. None quando não há leitura.
    A leitura é a da oitava rodada: célula sem a forma "x de n" (como "0 específico, 6 pacote") conta como sem amostra
    lida (4 dos 8 termos sem leitura dela, 73 contratos), e em "6 de 8 são pacote" o pacote é 6 de 8, abaixo de 9 de 10."""
    c = celula.lower()
    if "não li" in c or "não deu para decidir" in c:
        return None, None
    pares = re.findall(r"(\d+)(?: ou (\d+))? de (\d+)", c)
    if not pares:
        return None, None
    p = pares[0]
    x = max(int(p[0]), int(p[1] or 0))
    n = int(p[2])
    razao = round(x / n, 3) if n else 0
    pacote = re.search(r"(?:(\d+) de \d+|\be (\d+)) são pacote", c)
    if pacote and int(pacote.group(1) or pacote.group(2)) >= LIMIAR * n:
        return "modulo", int(pacote.group(1) or pacote.group(2)) / n
    if razao >= LIMIAR:
        return "produto", razao
    if razao <= round(1 - LIMIAR, 3):
        return "fora", 1 - razao
    return "misto", razao


def primeiro_numero(celula):
    m = re.search(r"(\d[\d.]*)", celula)
    return int(m.group(1).replace(".", "")) if m else 0


def termos_do_estudo():
    """Cada linha das duas tabelas vira (produto, termo escrito, contratos, lado, razão, parte).
    A linha da Transitolândia traz três termos ("2, 5 e 5" e "2 de 2, 5 de 5 e 4 de 5"). A oitava rodada a contou como
    um termo só, com 2 contratos e 2 de 2 do lado do produto, e esta conta faz o mesmo."""
    texto = ESTUDO.read_text(encoding="utf-8")
    saida = []
    for parte, titulo in ((1, "## Parte 1."), (2, "## Parte 2.")):
        produto = None
        for celulas in linhas_da_tabela(texto, titulo):
            if celulas[0]:
                produto = PRODUTO_DO_ESTUDO[celulas[0].lower()]
            termo, achou, lidos = celulas[1], celulas[2 if parte == 1 else 3], celulas[3 if parte == 1 else 4]
            if "os mesmos" in achou:  # a linha do atendimento da Câmara repete termos de outro produto
                continue
            lado, razao = lado_e_razao(lidos)
            saida.append((produto, termo, primeiro_numero(achou), lado, razao, parte))
    return saida


def entradas_do_catalogo():
    """Os termos do catálogo em uso e dos termos novos, por (produto, termo normalizado)."""
    entradas = {}
    for origem, caminho in (("catalogo", CATALOGO), ("novos", NOVOS)):
        with open(caminho, "rb") as arquivo:
            dados = tomllib.load(arquivo)["produtos"]
        for slug, bloco in dados.items():
            for t in bloco.get("termos", []):
                if t["termo"].startswith("~"):
                    continue
                entradas.setdefault((origem, slug, normaliza(t["termo"])), {**t, "produto": slug, "origem": origem})
    return entradas


def casa_entrada(produto, termo_escrito, entradas, parte):
    """A entrada que a linha da tabela descreve: a parte 1 vem do catálogo em uso, e a parte 2 vem primeiro dos
    termos novos (que trazem a condição nova) e, se não houver, do catálogo."""
    cabeca = re.split(r",| com | sem | \(| e | ou ", termo_escrito)[0]
    ordem = ("catalogo", "novos") if parte == 1 else ("novos", "catalogo")
    for origem in ordem:
        e = entradas.get((origem, produto, normaliza(cabeca)))
        if e:
            return e
    return None


def termos_mistos():
    entradas = entradas_do_catalogo()
    vistos, mistos, resolvem, sem_entrada = set(), [], [], []
    for produto, termo, achou, lado, razao, parte in termos_do_estudo():
        if achou == 0:
            continue
        chave_vista = (normaliza(termo), achou)
        if chave_vista in vistos:  # o mesmo termo e a mesma contagem em dois produtos contam uma vez, como na oitava rodada
            continue
        vistos.add(chave_vista)
        item = {"produto": produto, "termo_escrito": termo, "contratos": achou, "lado": lado, "razao": razao,
                "parte": parte}
        if lado in ("produto", "modulo", "fora"):
            resolvem.append(item)
            continue
        e = casa_entrada(produto, termo, entradas, parte)
        if e is None:
            sem_entrada.append(item)
        else:
            item.update({"termo": e["termo"], "variantes": e.get("variantes", []),
                         "acompanhantes": e.get("acompanhantes", []), "excluem": e.get("excluem", []),
                         "origem": e["origem"]})
        mistos.append(item)
    return mistos, resolvem, sem_entrada


def comando_termos(_args):
    mistos, resolvem, sem_entrada = termos_mistos()
    print(f"Resolvem sozinhos: {len(resolvem)} termos, {sum(i['contratos'] for i in resolvem)} contratos "
          f"(produto {sum(i['contratos'] for i in resolvem if i['lado'] == 'produto')}, "
          f"módulo {sum(i['contratos'] for i in resolvem if i['lado'] == 'modulo')}, "
          f"fora {sum(i['contratos'] for i in resolvem if i['lado'] == 'fora')}).")
    print(f"Mistos ou sem leitura: {len(mistos)} termos, {sum(i['contratos'] for i in mistos)} contratos "
          f"({sum(i['contratos'] for i in mistos if i['lado'] is None)} em "
          f"{sum(1 for i in mistos if i['lado'] is None)} termos sem amostra lida).")
    for i in sorted(mistos, key=lambda i: -i["contratos"]):
        cond = ""
        if i.get("acompanhantes"):
            cond += f" com {i['acompanhantes']}"
        if i.get("excluem"):
            cond += f" sem {i['excluem']}"
        print(f"- {i['produto']} | {i['termo_escrito']} | {i['contratos']} | {i['lado']} | {i.get('origem', 'SEM ENTRADA')}{cond}")
    if sem_entrada:
        print("\nSem entrada no catálogo nem nos termos novos (ficam fora da baixa):")
        for i in sem_entrada:
            print(f"- {i['produto']} | {i['termo_escrito']} | {i['contratos']}")


def regex_palavras(palavras, inteira=True):
    alternativas = "|".join(re.escape(normaliza(p)) for p in palavras)
    return rf"\m({alternativas})" + (r"\M" if inteira else "")


def condicao_sql(item):
    cond = f"o ~ '{regex_palavras([item['termo']] + list(item['variantes']))}'"
    if item["acompanhantes"]:
        cond += f" AND o ~ '{regex_palavras(item['acompanhantes'], inteira=False)}'"
    if item["excluem"]:
        cond += f" AND NOT o ~ '{regex_palavras(item['excluem'], inteira=False)}'"
    return cond


def sql_fatia(itens, de, ate):
    partes = [f"SELECT '{i['produto']}|{i['termo']}' AS chave, chave_origem, orgao, uf, municipio, publicada_em::date, "
              f"left(objeto, 400) AS objeto FROM t WHERE {condicao_sql(i)}" for i in itens]
    return (f"WITH t AS MATERIALIZED (SELECT chave_origem, orgao, uf, municipio, publicada_em, "
            f"regexp_replace(objeto, '\\s+', ' ', 'g') AS objeto, "
            f"regexp_replace(translate(lower(objeto), '{ACENTOS[0]}', '{ACENTOS[1]}'), '[^a-z0-9]+', ' ', 'g') AS o "
            f"FROM publicacao WHERE fonte='pncp' AND etapa='contrato' AND publicada_em >= '{de}' AND publicada_em < '{ate}') "
            + " UNION ALL ".join(partes))


def consulta(sql, destino):
    r = subprocess.run(["aws", "lambda", "invoke", "--profile", "agentes", "--region", "us-east-1", "--function-name",
                        "contato-venda-banco", "--cli-binary-format", "raw-in-base64-out", "--payload",
                        json.dumps({"op": "consulta.ler", "sql": sql}), str(destino)],
                       capture_output=True, text=True, timeout=90, check=False)
    if r.returncode != 0:
        return {"ok": False, "erro": (r.stderr or r.stdout)[:300]}
    with open(destino, encoding="utf-8") as arquivo:
        return json.load(arquivo)


def comando_baixa(args):
    estado = Path(args.estado)
    estado.mkdir(parents=True, exist_ok=True)
    itens = [i for i in termos_mistos()[0] if "termo" in i]
    if args.chaves:
        itens = [i for i in itens if f"{i['produto']}|{i['termo']}" in set(args.chaves)]
        if not itens:
            raise SystemExit("nenhum termo misto com essas chaves")
    fatias = []
    d = INICIO
    while d < FIM:
        fatias.append((d, min(d + timedelta(days=4), FIM)))
        d += timedelta(days=4)
    if args.teste:
        fatias = fatias[:2]
    resumo = Counter()

    def grava(nome, linhas):
        nome.write_text(json.dumps(linhas, ensure_ascii=False), encoding="utf-8")
        resumo["fatias"] += 1
        resumo["linhas"] += len(linhas)

    def por_paginas(de, ate):
        """O dia que passa das 500 linhas, lido em páginas de PAGINA linhas na ordem (chave, chave_origem)."""
        linhas = []
        for pagina in range(50):
            bruto = estado / f"bruto_{de}_{ate}_p{pagina}.json"
            sql = sql_fatia(itens, de, ate) + f" ORDER BY 1, 2 LIMIT {PAGINA} OFFSET {pagina * PAGINA}"
            resposta = consulta(sql, bruto)
            res = resposta.get("resultado", {})
            if not resposta.get("ok") or res.get("cortada"):
                return None
            bruto.unlink(missing_ok=True)
            linhas += [dict(zip(res["colunas"], linha)) for linha in res["linhas"]]
            if len(res["linhas"]) < PAGINA:
                resumo["paginas"] += pagina + 1
                return linhas
        return None

    def baixa(de, ate, nivel=0):
        nome = estado / f"fatia_{de}_{ate}.json"
        dias = [(de + timedelta(days=k), de + timedelta(days=k + 1)) for k in range((ate - de).days)]
        if nome.exists() or (len(dias) > 1 and all((estado / f"fatia_{a}_{b}.json").exists() for a, b in dias)):
            resumo["ja_tinha"] += 1
            return
        bruto = estado / f"bruto_{de}_{ate}.json"
        resposta = consulta(sql_fatia(itens, de, ate), bruto)
        res = resposta.get("resultado", {})
        if not resposta.get("ok") or res.get("cortada"):
            if nivel == 0 and len(dias) > 1:  # refaz em fatias de 1 dia
                for a, b in dias:
                    baixa(a, b, 1)
                return
            linhas = por_paginas(de, ate) if res.get("cortada") else None
            if linhas is None:
                resumo["falhou"] += 1
                (estado / f"falha_{de}_{ate}.json").write_text(json.dumps(resposta, ensure_ascii=False)[:2000],
                                                               encoding="utf-8")
                return
            bruto.unlink(missing_ok=True)
            (estado / f"falha_{de}_{ate}.json").unlink(missing_ok=True)
            grava(nome, linhas)
            return
        bruto.unlink(missing_ok=True)
        grava(nome, [dict(zip(res["colunas"], linha)) for linha in res["linhas"]])

    with ThreadPoolExecutor(max_workers=args.paralelo) as fila:
        list(fila.map(lambda f: baixa(*f), fatias))
    print(json.dumps(resumo))


def no_mesmo_caso(achado, troca):
    if achado.isupper():
        return troca.upper()
    if achado[:1].isupper():
        return troca[:1].upper() + troca[1:]
    return troca


def limpa(texto, conta):
    """O texto sem CPF, sem e-mail e sem a palavra tirada dos arquivos. conta soma as trocas de cada tipo."""
    texto, n = CPF.subn("[CPF retirado]", texto or "")
    conta["cpf"] += n
    texto, n = EMAIL.subn("[e-mail retirado]", texto)
    conta["email"] += n
    for expressao, singular, plural in TROCAS:
        def troca(m, singular=singular, plural=plural):
            sufixo = (m.group(1) or "").lower()
            return no_mesmo_caso(m.group(0), plural if sufixo in ("s", "ões", "oes") else singular)
        texto, n = expressao.subn(troca, texto)
        conta["palavra_trocada"] += n
    return texto


def comando_lotes(args):
    if list(LOTES.glob("respostas_agente_lote_*.jsonl")):
        raise SystemExit("já existe resposta de agente em lotes_agente/: refazer os lotes trocaria os contratos de "
                         "cada lote e a resposta deixaria de casar com ele")
    itens = [i for i in termos_mistos()[0] if "termo" in i]
    chaves_hoje = defaultdict(list)
    for i in itens:
        chaves_hoje[f"{i['produto']}|{i['termo']}"].append(i["contratos"])
    vistos, linhas, conta, fora_da_lista = set(), [], Counter(), Counter()
    for pasta in args.estado:
        for arquivo in sorted(Path(pasta).glob("fatia_*.json")):
            for l in json.loads(arquivo.read_text(encoding="utf-8")):
                if l["chave"] not in chaves_hoje:  # termo que saiu da lista de mistos, como a minicidade
                    fora_da_lista[l["chave"]] += 1
                    continue
                produto, termo = l["chave"].split("|", 1)
                chave_vista = (produto, termo, l["chave_origem"])
                if chave_vista in vistos:
                    continue
                vistos.add(chave_vista)
                linhas.append({"id": f"{produto}|{termo}|{l['chave_origem']}", "produto": produto, "termo": termo,
                               "orgao": limpa(l["orgao"], conta), "objeto": limpa(l["objeto"], conta)})
    linhas.sort(key=lambda l: l["id"])
    sobra = [l["id"] for l in linhas if RESTO.search(normaliza(json.dumps(l, ensure_ascii=False)))]
    if sobra:
        raise SystemExit(f"{len(sobra)} linhas ainda trazem a palavra tirada dos arquivos. A primeira: {sobra[0]}")
    LOTES.mkdir(exist_ok=True)
    for velho in LOTES.glob("lote_*.jsonl"):
        velho.unlink()
    n_lotes = max(1, math.ceil(len(linhas) / args.tamanho))
    tamanho = math.ceil(len(linhas) / n_lotes) if linhas else 0
    indice = {"contratos": len(linhas), "lotes": n_lotes, "tamanho_alvo": args.tamanho, "termos_mistos": len(itens),
              "contratos_no_estudo": sum(i["contratos"] for i in itens), "limpeza": dict(conta),
              "linhas_de_termo_fora_da_lista": dict(fora_da_lista), "por_lote": {}, "por_termo": {}}
    for n in range(n_lotes):
        pedaco = linhas[n * tamanho:(n + 1) * tamanho]
        nome = f"lote_{n + 1:02d}.jsonl"
        texto = "".join(json.dumps(l, ensure_ascii=False) + "\n" for l in pedaco)
        (LOTES / nome).write_text(texto, encoding="utf-8")
        indice["por_lote"][nome] = {"contratos": len(pedaco), "caracteres": len(texto),
                                    "tokens_estimados": len(texto) // 4}
    no_banco = Counter(f"{l['produto']}|{l['termo']}" for l in linhas)
    indice["por_termo"] = {k: {"no_banco": no_banco[k], "no_estudo": v}
                           for k, v in sorted(chaves_hoje.items(), key=lambda kv: -no_banco[kv[0]])}
    (LOTES / "INDICE.json").write_text(json.dumps(indice, ensure_ascii=False, indent=1), encoding="utf-8")
    tokens = [v["tokens_estimados"] for v in indice["por_lote"].values()]
    print(json.dumps({k: indice[k] for k in ("contratos", "lotes", "termos_mistos", "contratos_no_estudo", "limpeza",
                                             "linhas_de_termo_fora_da_lista")}, ensure_ascii=False))
    print(f"tokens por lote (caracteres / 4): média {sum(tokens) // len(tokens)}, menor {min(tokens)}, maior {max(tokens)}")
    print(f"termos sem nenhuma linha no banco: {[k for k in chaves_hoje if not no_banco[k]]}")


def comando_confere(args):
    """Para cada lote pedido, compara o arquivo de resposta com o lote. Sai com 0 quando todos estão completos."""
    sys.path.insert(0, str(AQUI))
    from classifica import CATEGORIAS
    incompleto = False
    for pedido in args.lotes:
        nn = int(re.sub(r"\D", "", pedido))
        lote = LOTES / f"lote_{nn:02d}.jsonl"
        resposta = LOTES / f"respostas_agente_lote_{nn:02d}.jsonl"
        ids = [json.loads(l)["id"] for l in lote.read_text(encoding="utf-8").splitlines() if l.strip()]
        do_lote, validas, ruins = set(ids), set(), []
        if resposta.exists():
            for n, l in enumerate(resposta.read_text(encoding="utf-8").splitlines(), 1):
                if not l.strip():
                    continue
                try:
                    r = json.loads(l)
                except json.JSONDecodeError:
                    ruins.append(f"linha {n}: não é JSON")
                    continue
                if r.get("id") not in do_lote:
                    ruins.append(f"linha {n}: id fora do lote")
                elif r.get("categoria") not in CATEGORIAS:
                    ruins.append(f"linha {n}: categoria {r.get('categoria')!r} fora das seis")
                elif not str(r.get("modelo", "")).startswith("agente") or "entrada" not in r or "saida" not in r:
                    ruins.append(f"linha {n}: falta modelo, entrada ou saida")
                elif "duvida" in r and r["duvida"] is not True:
                    ruins.append(f"linha {n}: duvida só aparece com o valor true")
                else:
                    validas.add(r["id"])
        faltam = [i for i in ids if i not in validas]
        print(f"{lote.name}: {len(ids)} contratos, {len(validas)} respostas válidas, faltam {len(faltam)}, "
              f"linhas fora do formato {len(ruins)}" + ("" if resposta.exists() else " (ainda sem arquivo de resposta)"))
        for i in faltam[:5]:
            print("  falta:", i)
        for r in ruins[:5]:
            print("  ", r)
        incompleto = incompleto or bool(faltam or ruins)
    raise SystemExit(1 if incompleto else 0)


def comando_conta(_args):
    """Soma as respostas dos lotes pelas frases do Ramon (classifica.pelo_criterio), sem rótulo à mão e sem modelo."""
    sys.path.insert(0, str(AQUI))
    import classifica
    lotes = {l["id"]: l for arquivo in sorted(LOTES.glob("lote_*.jsonl"))
             for l in map(json.loads, filter(str.strip, arquivo.read_text(encoding="utf-8").splitlines()))}
    respostas = {}
    for arquivo in sorted(LOTES.glob("respostas_agente_lote_*.jsonl")):
        respostas.update(classifica.le_respostas(arquivo))
    linhas = ["produto nosso", "não tem, prioridade baixa", "alvo, prioridade baixa (serviço de pessoas)", "fora"]
    print(f"Contratos nos lotes: {len(lotes)}. Com resposta: {sum(1 for i in lotes if i in respostas)}. "
          f"Em dúvida: {sum(1 for i in lotes if respostas.get(i, {}).get('duvida'))}. "
          f"Resposta sem contrato no lote: {sum(1 for i in respostas if i not in lotes)}.\n")
    print("| Produto | " + " | ".join(linhas) + " | sem resposta |")
    print("|---|" + "---|" * (len(linhas) + 1))
    produtos = sorted({l["produto"] for l in lotes.values()})
    for produto in produtos + ["TODOS"]:
        grupo = [l for l in lotes.values() if produto in (l["produto"], "TODOS")]
        conta = Counter(classifica.pelo_criterio(l["produto"], respostas[l["id"]]["categoria"])
                        for l in grupo if l["id"] in respostas)
        sem = sum(1 for l in grupo if l["id"] not in respostas)
        print(f"| {produto} | " + " | ".join(str(conta[linha]) for linha in linhas) + f" | {sem} |")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="comando", required=True)
    sub.add_parser("termos")
    sub.add_parser("conta")
    b = sub.add_parser("baixa")
    b.add_argument("estado")
    b.add_argument("--paralelo", type=int, default=4)
    b.add_argument("--teste", action="store_true")
    b.add_argument("--chaves", nargs="*", help="só estes termos, no formato produto|termo")
    lo = sub.add_parser("lotes")
    lo.add_argument("estado", nargs="+")
    lo.add_argument("--tamanho", type=int, default=300)
    co = sub.add_parser("confere")
    co.add_argument("lotes", nargs="+", help="lote_07, 07 ou 7")
    args = p.parse_args()
    {"termos": comando_termos, "baixa": comando_baixa, "lotes": comando_lotes, "confere": comando_confere,
     "conta": comando_conta}[args.comando](args)


if __name__ == "__main__":
    main()
