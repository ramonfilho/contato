"""Calibra o sinal e roda a prova da base de leitura do redator (item 0.1.4) com o material real de Contagem que está no Mac (19/12/2026).

Entrada (tudo local, nada vai para a nuvem e nenhum modelo é chamado):
- a pasta da cópia local da leitura (~/Desktop/bring_data/leitura_do_piloto_2026-12-18): compras.json (as 270 compras),
  carga_documentos_para_a_nuvem.jsonl (os 352 arquivos das 264 compras com documento) e os textos dos arquivos que não são PDF ou que
  chegaram completos depois (textos_para_a_nuvem_2026-12-19_resto.jsonl e os dois _completos_);
- o lote de partes que scripts/separa_partes_dos_pdfs.py --lote grava (as partes de cada PDF, com o texto de cada uma);
- os 11 arquivos de compras antigas de Contagem que só estão no Mac (nove editais, um estudo técnico e um contrato, na pasta do
  portfólio de prefeituras), com os dados de cada compra tirados do arquivo de conferência do banco contra o portal;
- o Postgres de teste (scripts/postgres_teste.sh iniciar).
O que acontece:
1- Carrega tudo num esquema novo do banco de teste pelo mesmo caminho do sistema: compra em compra_publicada_do_orgao, documento por
   documentos_da_compra.gravar (que agora grava a esfera), partes por partes_no_banco.gravar, e o texto inteiro de cada documento (as
   partes juntas, na ordem) por documentos_da_compra.gravar_texto. Texto que não veio no lote é separado em partes por
   contato/partes_do_documento_da_compra.py. O texto lido por imagem do arquivo inteiro chega sem quebra de página, e aqui a
   página é cortada no carimbo "Página N de M" que o próprio documento traz (o texto sem carimbo fica como uma página só).
2- Conta o texto repetido entre todos os documentos carregados (igual ou quase igual, pela mesma conta de contato/base_de_leitura.py).
3- --etapa calibrar: para as 33 compras da calibração (scripts/gabarito_da_base_de_leitura.py), calcula a semelhança da compra de
   Contagem mais parecida por duas medidas, A (só o objeto da compra) e B (o maior entre o objeto e a melhor página das partes seguras),
   e acha, para cada uma, o limiar que acerta mais rótulos. Imprime as duas e a recomendada.
4- --etapa provar: roda base_de_leitura.buscar, com o limiar congelado no módulo, para os 13 objetos da prova, nos três tipos de
   documento, e compara com o gabarito escrito antes.
5- --etapa provar_radical (20/12/2026): a base sem a TransCon e a FUNEC e a regra do radical, com os rótulos e a regra de entrada
   escritos antes no fim de scripts/gabarito_do_sinal_da_base_de_leitura.py. Refaz o limiar nas 64 formas da calibração para cada
   fração do radical sozinho (1, 0,5 e 0), roda base_de_leitura.buscar nos 52 pedidos, nas 46 formas do gabarito novo e na armadilha
   "construção de usina nuclear", e diz qual versão a regra de entrada deixa entrar.
6- --etapa provar_assunto (22/12/2026): a regra do assunto (contato/base_de_leitura.py, passo 4). Refaz o limiar nas mesmas 64 formas,
   roda base_de_leitura.buscar com e sem a regra nos 52 pedidos, nas 46 formas, na armadilha da usina e nas cinco armadilhas que o
   login do redator achou no ar (ARMADILHAS_DO_LOGIN), e mede o tempo da busca nas duas.
Saída: o relatório no terminal. O esquema é apagado no fim (use --manter, e --esquema para reaproveitar um esquema já carregado). O
usuário que a busca exige é um usuário fictício do esquema de teste, como no scripts/medir_busca_no_texto.py, e some com o esquema.

Uso: ~/.venvs/contato/bin/python scripts/prova_da_base_de_leitura.py --lote LOTE.jsonl --etapa calibrar|provar|provar_radical|provar_assunto [--cache-ocr DIR]
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import math
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import gabarito_da_base_de_leitura as gabarito  # noqa: E402
import gabarito_do_sinal_da_base_de_leitura as sinal  # noqa: E402
import separa_partes_dos_pdfs as separa  # noqa: E402

from contato import acesso_do_piloto as acesso  # noqa: E402
from contato import base_de_leitura, db, documentos_da_compra, partes_no_banco  # noqa: E402
from contato import partes_do_documento_da_compra as partes  # noqa: E402
from contato.lambdas import compras_banco  # noqa: E402

PASTA_PADRAO = Path.home() / "Desktop/bring_data/leitura_do_piloto_2026-12-18"
PORTFOLIO = Path.home() / "Desktop/empregabilidade/estrategia/escritorio_2026-10/portfolio/prefeituras_2026-12-03"
URL_TESTE = "postgresql://127.0.0.1:5499/contato_teste"
TEXTOS_FORA_DO_LOTE = ("textos_para_a_nuvem_2026-12-19_resto.jsonl", "textos_para_a_nuvem_2026-12-19_completos_pdftotext.jsonl",
                       "textos_para_a_nuvem_2026-12-19_completos_ocr.jsonl")
# Os 11 arquivos que só estão no Mac: o arquivo, a compra no portal e o tipo do documento no portal (o que o arquivo é).
EXTRAS = [
    ("editais_medida_custo/edital_pe_016_2024_material_esportivo.pdf", "18715508000131-1-000047/2024", "Edital"),
    ("editais_medida_custo/edital_pe_027_2024_acucar.pdf", "18715508000131-1-000143/2024", "Edital"),
    ("editais_medida_custo/edital_pe_012_2024_servico_gestao_atuarial.pdf", "18715508000131-1-000109/2024", "Edital"),
    ("editais_medida_custo/edital_ce_003_2024_obra_quadra.pdf", "18715508000131-1-000056/2024", "Edital"),
    ("editais_medida_custo/edital_pe_019_2025_livros.pdf", "18715508000131-1-000067/2025", "Edital"),
    ("editais_medida_custo/edital_pe_017_2025_brinquedoteca.pdf", "18715508000131-1-000099/2025", "Edital"),
    ("editais_medida_custo/edital_pe_048_2025_locacao_veiculos.pdf", "18715508000131-1-000086/2025", "Edital"),
    ("editais_medida_custo/edital_pe_003_2025_saude_papel.pdf", "18715508000131-1-000059/2025", "Edital"),
    ("editais_medida_custo/edital_ce_020_2025_obra_ubs.pdf", "18715508000131-1-000043/2025", "Edital"),
    ("estudos_tecnicos_contagem/etp_contagem_2025_142.pdf", "18715508000131-1-000142/2025", "Estudo Técnico Preliminar"),
    ("modelos_contagem/contagem/contrato_114_2024_govplan_pncp.pdf", "18715508000131-1-000023/2024", "Contrato"),
]
CARIMBO_DE_PAGINA = re.compile(r"P[áa]gina\s+(\d+)\s+de\s+(\d+)")


def _paginas_pelo_carimbo(texto: str) -> str:
    """Põe \\f antes de cada carimbo "Página N de M" em sequência (N = 2, 3, ...). Sem carimbo, o texto volta igual."""
    if "\f" in texto:
        return texto
    cortes, esperado = [], 2
    for achado in CARIMBO_DE_PAGINA.finditer(texto):
        if int(achado.group(1)) == esperado:
            inicio = texto.rfind("\n", 0, achado.start()) + 1
            cortes.append(inicio)
            esperado += 1
    if not cortes:
        return texto
    pedacos, anterior = [], 0
    for corte in cortes:
        pedacos.append(texto[anterior:corte])
        anterior = corte
    pedacos.append(texto[anterior:])
    return "\f".join(pedacos)


def _gravar_partes(con: db.Conexao, chave: str, documentos: list[dict]) -> int:
    total = 0
    for i in range(0, len(documentos), partes_no_banco.MAXIMO_DE_DOCUMENTOS_POR_LOTE):
        total += partes_no_banco.gravar(con, chave_compra=chave, documentos=documentos[i:i + partes_no_banco.MAXIMO_DE_DOCUMENTOS_POR_LOTE])["partes"]
    return total


def _documento_com_partes(sequencial: int, texto: str) -> dict:
    achadas = partes.separar_em_partes(texto)
    return {"sequencial_documento": sequencial, "versao_da_regra": partes.VERSAO_DA_REGRA,
            "partes": [{**p.como_dicionario(), "texto": partes.texto_da_parte(texto, p)} for p in achadas]}


def carregar(con: db.Conexao, pasta: Path, lote: Path, cache_ocr: Path | None) -> dict:
    agora = db.agora_iso()
    compras = json.loads((pasta / "compras.json").read_text())
    colunas = [r["column_name"] for r in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'compra_publicada_do_orgao'").fetchall()]
    conferencia = {r["numero_de_controle"]: r for r in csv.DictReader(open(PORTFOLIO / "conferencia_banco_contra_portal_2026-12-18.csv", encoding="utf-8"))
                   if r["tipo"] == "compra"}
    no_mac = {c["chave_origem"] for c in compras}
    for _, chave, _ in EXTRAS:
        if chave in no_mac:
            raise SystemExit(f"{chave} já está nas compras lidas: o extra não pode repetir compra")
        r = conferencia[chave]
        numero, ano = re.search(r"-(\d{6})/(\d{4})$", chave).groups()
        compras.append({"chave_origem": chave, "cnpj_orgao": r["cnpj"], "orgao": r["orgao"], "ano_da_compra": int(ano),
                        "numero_da_compra": str(int(numero)), "objeto": re.sub(r"\s+", " ", r["objeto"]).strip(),
                        "valor_estimado": float(r["valor"]) if r["valor"] else None, "publicada_em": r["publicado_em"] or None,
                        "link_do_portal": r["endereco"] or None, "lido_em": agora, "atualizado_em": agora})
    with db.escrever(con):
        for c in compras:
            usadas = [k for k in c if k in colunas]
            con.execute(f"INSERT INTO compra_publicada_do_orgao ({', '.join(usadas)}) VALUES ({', '.join(['%s'] * len(usadas))})", [c[k] for k in usadas])
    carga = [json.loads(linha) for linha in (pasta / "carga_documentos_para_a_nuvem.jsonl").open()]
    for linha in carga:
        documentos_da_compra.gravar(con, **linha)
    for arquivo, chave, tipo_nome in EXTRAS:
        documentos_da_compra.gravar(con, chave_compra=chave, atualizada_no_portal_em=None, arquivos_na_lista=1, completa=True, arquivos=[
            {"sequencial_documento": 1, "tipo_nome": tipo_nome, "titulo": Path(arquivo).name, "situacao": "nao_citou",
             "motivo": "arquivo que só estava no Mac (prova da base de leitura)"}])

    por_compra: dict[str, list[dict]] = {}
    origem: dict[tuple[str, int], str] = {}
    for linha in lote.open():
        d = json.loads(linha)
        por_compra.setdefault(d["chave_compra"], []).append(
            {"sequencial_documento": d["sequencial_documento"], "versao_da_regra": d["versao_da_regra"], "partes": d["partes"]})
        origem[(d["chave_compra"], d["sequencial_documento"])] = "lote de partes dos PDFs"
    # o lote da regra 3 (lote8.jsonl, 376 documentos) já traz os textos que chegaram fora do primeiro lote, separados pela mesma regra:
    # aí o lote vale, e o arquivo de textos só completa documento que o lote não tem. O lote da regra 1 (321 documentos) não trazia.
    lote_tem_os_completos = all(d["versao_da_regra"] != "1" for ds in por_compra.values() for d in ds)
    sem_quebra = []
    for nome in TEXTOS_FORA_DO_LOTE:
        for linha in (pasta / nome).open():
            t = json.loads(linha)
            chave, seq = t["chave_compra"], t["sequencial_documento"]
            if origem.get((chave, seq)) == "lote de partes dos PDFs" and lote_tem_os_completos:
                continue
            texto = _paginas_pelo_carimbo(t["texto"])
            if "\f" not in texto:
                sem_quebra.append(f"{chave} doc {seq} ({t['metodo']}, {len(texto)} caracteres)")
            lista = [d for d in por_compra.get(chave, []) if d["sequencial_documento"] != seq]
            por_compra[chave] = lista + [_documento_com_partes(seq, texto)]
            origem[(chave, seq)] = nome
    textos_extras = {}
    for arquivo, chave, _ in EXTRAS:
        texto = separa.texto_do_arquivo(PORTFOLIO / arquivo, ocr=cache_ocr is not None, cache=cache_ocr) or ""
        textos_extras[chave] = texto
        por_compra.setdefault(chave, []).append(_documento_com_partes(1, texto))
        origem[(chave, 1)] = "arquivo só do Mac"
    # documento com texto que a carga não listou (a compra 184/2026 tem arquivo e texto, mas não tem linha na carga): entra com o tipo do
    # portal que o arquivo de textos guarda, para as partes terem onde se pendurar
    com_linha = {(r["chave_compra"], r["sequencial_documento"]) for r in con.execute(
        "SELECT chave_compra, sequencial_documento FROM documento_da_compra").fetchall()}
    tipo_no_portal = {}
    for nome in ("textos_para_a_nuvem_2026-12-19.jsonl", *TEXTOS_FORA_DO_LOTE):
        for linha in (pasta / nome).open():
            t = json.loads(linha)
            tipo_no_portal[(t["chave_compra"], t["sequencial_documento"])] = t.get("tipo_nome")
    sem_linha = sorted({(chave, d["sequencial_documento"]) for chave, ds in por_compra.items() for d in ds
                        if d["partes"] and (chave, d["sequencial_documento"]) not in com_linha})
    for chave, seq in sem_linha:
        documentos_da_compra.gravar(con, chave_compra=chave, atualizada_no_portal_em=None, arquivos_na_lista=1, completa=False, arquivos=[
            {"sequencial_documento": seq, "tipo_nome": tipo_no_portal.get((chave, seq)), "situacao": "nao_citou",
             "motivo": "documento com texto que a carga nao listou (prova da base de leitura)"}])
    total = 0
    for chave, documentos in por_compra.items():
        documentos = [d for d in documentos if d["partes"]]
        if documentos:
            total += _gravar_partes(con, chave, documentos)
    # o texto inteiro de cada documento, como a busca da tela guarda no ar (texto_do_documento_da_compra, migração 0013): a soma das
    # partes na ordem, porque as partes cobrem o documento de ponta a ponta
    inteiros = con.execute("SELECT chave_compra, sequencial_documento, string_agg(texto, E'\\f' ORDER BY ordem) AS texto "
                           "FROM parte_do_documento_da_compra WHERE vigente GROUP BY 1, 2").fetchall()
    for d in inteiros:
        if d["texto"] and d["texto"].strip():
            documentos_da_compra.gravar_texto(con, chave_compra=d["chave_compra"], sequencial_documento=d["sequencial_documento"],
                                              texto=d["texto"])
    con.execute("ANALYZE")
    return {"compras": len(compras), "documentos_com_parte": sum(1 for ds in por_compra.values() for d in ds if d["partes"]),
            "partes": total, "sem_quebra_de_pagina": sem_quebra, "documentos_fora_da_carga": [f"{c} doc {q}" for c, q in sem_linha],
            "extras_sem_texto": [c for c, t in textos_extras.items() if not t.strip()]}


def repetidos_na_base(con: db.Conexao) -> dict:
    """Os documentos com texto igual ou quase igual a outro, pela conta de base_de_leitura (a parte inteira de cada documento junta)."""
    linhas = con.execute(
        "SELECT p.chave_compra, p.sequencial_documento, string_agg(p.texto, E'\\f' ORDER BY p.ordem) AS texto "
        "FROM parte_do_documento_da_compra p WHERE p.vigente GROUP BY p.chave_compra, p.sequencial_documento").fetchall()
    impressoes = [((l["chave_compra"], l["sequencial_documento"]), base_de_leitura.impressao_do_texto(l["texto"])) for l in linhas]
    grupos: list[list[tuple[str, int]]] = []
    donos: list[tuple[int, object]] = []
    for chave, imp in sorted(impressoes, key=lambda x: -x[1][0]):
        for i, (_, outra) in enumerate(donos):
            if base_de_leitura.mesmo_texto(outra, imp):
                grupos[i].append(chave)
                break
        else:
            donos.append((len(grupos), imp))
            grupos.append([chave])
    repetidos = [g for g in grupos if len(g) > 1]
    entre_compras = [g for g in repetidos if len({c for c, _ in g}) > 1]
    return {"documentos": len(impressoes), "grupos": len(repetidos), "documentos_a_mais": sum(len(g) - 1 for g in repetidos),
            "grupos_entre_compras": len(entre_compras), "grupos_na_mesma_compra": len(repetidos) - len(entre_compras), "lista": repetidos}


def _melhor_limiar(t: list[float], n: list[float]) -> tuple[float, int]:
    """O limiar que acerta mais rótulos (semelhança >= limiar diz "tem parecida"). Empate: o meio do maior intervalo sem nota."""
    notas = sorted(set(t + n))
    candidatos = [0.0] + [(a + b) / 2 for a, b in zip(notas, notas[1:], strict=False)] + [notas[-1] + 1e-6]
    def acertos(limiar: float) -> int:
        return sum(x >= limiar for x in t) + sum(x < limiar for x in n)
    melhor = max(acertos(c) for c in candidatos)
    empatados = [c for c in candidatos if acertos(c) == melhor]
    def folga(c: float) -> float:
        return min(abs(c - x) for x in notas)
    return max(empatados, key=folga), melhor


def calibrar(con: db.Conexao) -> None:
    compras = [c for c in base_de_leitura.compras_da_base(con) if c["de_contagem"]]
    peso = base_de_leitura.pesos(c["palavras"] for c in compras)
    paginas = con.execute(
        "SELECT p.chave_compra, x.pagina FROM parte_do_documento_da_compra p, regexp_split_to_table(p.texto, E'\\f') AS x(pagina) "
        "WHERE p.vigente AND p.separacao = 'segura' AND p.tipo = ANY(%s) AND btrim(x.pagina) <> ''",
        (list(base_de_leitura.TIPOS_DA_REDACAO),)).fetchall()
    de_contagem = {c["chave_compra"] for c in compras}
    paginas = [p for p in paginas if p["chave_compra"] in de_contagem]
    print(f"calibração: {len(compras)} compras de Contagem na base, {len(paginas)} páginas de estudo técnico, termo de referência e edital", flush=True)
    t0 = time.time()
    conjuntos = []
    for i in range(0, len(paginas), 500):
        conjuntos += base_de_leitura.palavras(con, [p["pagina"] for p in paginas[i:i + 500]])
    print(f"palavras das páginas em {time.time() - t0:.0f} s", flush=True)
    paginas_por_compra: dict[str, list[frozenset[str]]] = {}
    for p, conjunto in zip(paginas, conjuntos, strict=True):
        paginas_por_compra.setdefault(p["chave_compra"], []).append(conjunto)
    rotulos = [(k, o, True) for k, o in gabarito.CALIBRACAO_TEM_PARECIDA] + [(k, o, False) for k, o in gabarito.CALIBRACAO_SEM_PARECIDA]
    notas = {"A": {True: [], False: []}, "B": {True: [], False: []}}
    linhas = []
    for chave, objeto, tem in rotulos:
        (pedido,) = base_de_leitura.palavras(con, [objeto])
        a = max(compras, key=lambda c: base_de_leitura.cobertura(pedido, c["palavras"], peso))
        nota_a = base_de_leitura.cobertura(pedido, a["palavras"], peso)
        nota_b, compra_b = 0.0, None
        for c in compras:
            nota = max([base_de_leitura.cobertura(pedido, c["palavras"], peso)]
                       + [base_de_leitura.cobertura(pedido, s, peso) for s in paginas_por_compra.get(c["chave_compra"], [])])
            if nota > nota_b:
                nota_b, compra_b = nota, c
        notas["A"][tem].append(nota_a)
        notas["B"][tem].append(nota_b)
        linhas.append((tem, chave, nota_a, a["chave_compra"], nota_b, compra_b["chave_compra"] if compra_b else None, objeto))
    print(f"\n{'rótulo':8} {'compra da calibração':30} {'A':>6} {'mais parecida por A':30} {'B':>6} {'mais parecida por B':30} objeto")
    for tem, chave, na, ca, nb, cb, objeto in sorted(linhas, key=lambda x: (not x[0], -x[2])):
        print(f"{'tem' if tem else 'não tem':8} {chave:30} {na:6.3f} {ca:30} {nb:6.3f} {cb or '-':30} {objeto[:70]}")
    resultado = {}
    for medida in ("A", "B"):
        limiar, acertos = _melhor_limiar(notas[medida][True], notas[medida][False])
        resultado[medida] = (limiar, acertos)
        erros_t = sum(x < limiar for x in notas[medida][True])
        erros_n = sum(x >= limiar for x in notas[medida][False])
        print(f"\nmedida {medida}: limiar {limiar:.4f} acerta {acertos} de {len(rotulos)} "
              f"(diz 'não tem' para {erros_t} de {len(notas[medida][True])} que têm, e 'tem' para {erros_n} de {len(notas[medida][False])} que não têm)")
    escolhida = "A" if resultado["A"][1] >= resultado["B"][1] else "B"
    print(f"\nrecomendada: medida {escolhida} (empate fica com a A, que é mais simples e não lê página), limiar {resultado[escolhida][0]:.4f}")


def cosseno(pedido: frozenset[str], outro: frozenset[str], peso) -> float:
    """A medida D do gabarito do sinal: a soma dos pesos ao quadrado das palavras em comum, dividida pela raiz da soma dos quadrados
    do pedido vezes a raiz da soma dos quadrados do outro texto."""
    num = sum(peso(p) ** 2 for p in pedido.intersection(outro))
    den = math.sqrt(sum(peso(p) ** 2 for p in pedido)) * math.sqrt(sum(peso(p) ** 2 for p in outro))
    return num / den if den > 0 else 0.0


def calibrar_sinal(con: db.Conexao) -> None:
    """A calibração do gabarito do sinal: as 33 compras da calibração nas duas formas (portal e paráfrase), pelas medidas A, C e D."""
    compras = [c for c in base_de_leitura.compras_da_base(con) if c["de_contagem"]]
    chaves = [c["chave_compra"] for c in compras]
    peso_a = base_de_leitura.pesos(c["palavras"] for c in compras)
    rotulos = [(k, o, True) for k, o in gabarito.CALIBRACAO_TEM_PARECIDA] + [(k, o, False) for k, o in gabarito.CALIBRACAO_SEM_PARECIDA]
    formas = [(k, f, texto, tem) for k, o, tem in rotulos for f, texto in (("portal", o), ("parafrase", sinal.PARAFRASES_DA_CALIBRACAO[k]))]
    pedidos = base_de_leitura.palavras(con, [f[2] for f in formas])
    todas = set().union(*pedidos, *(c["palavras"] for c in compras))
    t0 = time.time()
    peso_doc = base_de_leitura.pesos_pelos_documentos(con, todas, chaves)
    n_doc = con.execute("SELECT count(*) AS n FROM texto_do_documento_da_compra WHERE chave_compra = ANY(%s)", (chaves,)).fetchone()["n"]
    print(f"calibração do sinal: {len(compras)} compras de Contagem, {n_doc} documentos de Contagem com texto, df de {len(todas)} "
          f"palavras em {time.time() - t0:.1f} s", flush=True)
    medidas = {"A": lambda p, o: base_de_leitura.cobertura(p, o, peso_a), "C": lambda p, o: base_de_leitura.cobertura(p, o, peso_doc),
               "D": lambda p, o: cosseno(p, o, peso_doc)}
    notas = {m: {True: [], False: []} for m in medidas}
    linhas = []
    for (chave, forma, texto, tem), pedido in zip(formas, pedidos, strict=True):
        linha = [tem, chave, forma]
        for m, f in medidas.items():
            melhor = max(compras, key=lambda c: (f(pedido, c["palavras"]), c["chave_compra"]))
            nota = f(pedido, melhor["palavras"])
            notas[m][tem].append(nota)
            linha += [nota, melhor["chave_compra"][-11:]]
        linhas.append(linha + [texto])
    print(f"\n{'rótulo':8} {'compra':30} {'forma':9} {'A':>6} {'topo A':12} {'C':>6} {'topo C':12} {'D':>6} {'topo D':12} pedido")
    for tem, chave, forma, na, ca, nc, cc, nd, cd, texto in sorted(linhas, key=lambda x: (not x[0], x[1], x[2])):
        curto = re.sub(r"\s+", " ", texto)[:60]
        print(f"{'tem' if tem else 'não tem':8} {chave:30} {forma:9} {na:6.3f} {ca:12} {nc:6.3f} {cc:12} {nd:6.3f} {cd:12} {curto}")
    n = len(formas)
    t_a, n_a = notas["A"][True], notas["A"][False]
    print(f"\nmedida A com o limiar do PR 193 (0,30): acerta {sum(x >= 0.30 for x in t_a) + sum(x < 0.30 for x in n_a)} de {n} "
          f"('não tem' para {sum(x < 0.30 for x in t_a)} de {len(t_a)} que têm, 'tem' para {sum(x >= 0.30 for x in n_a)} de {len(n_a)} que não têm)")
    resultado = {}
    for m in ("A", "C", "D"):
        limiar, acertos = _melhor_limiar(notas[m][True], notas[m][False])
        resultado[m] = (limiar, acertos)
        print(f"medida {m}, melhor limiar {limiar:.4f}: acerta {acertos} de {n} ('não tem' para {sum(x < limiar for x in notas[m][True])}, "
              f"'tem' para {sum(x >= limiar for x in notas[m][False])})")
    escolhida = "D" if resultado["D"][1] >= resultado["C"][1] + 2 else "C"
    print(f"\npela regra do gabarito do sinal: medida {escolhida}, limiar {resultado[escolhida][0]:.4f}")


def provar(con: db.Conexao, usuario: int) -> None:
    print(f"\nprova com o limiar congelado em {base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA}")
    acertos_compra = acertos_sinal = casos_trecho = acertos_trecho = 0
    for caso in gabarito.PROVA:
        resultados = {tipo: base_de_leitura.buscar(con, usuario, tipo=tipo, objeto=caso["objeto"], limite=12)
                      for tipo in base_de_leitura.TIPOS_DA_REDACAO}
        r = resultados[base_de_leitura.TERMO_DE_REFERENCIA]
        sinal = r["sinal"]["contagem_tem_compra_parecida"]
        acertou_sinal = sinal == caso["tem_parecida"]
        acertos_sinal += acertou_sinal
        primeira = r["compras_parecidas"][0]["chave_compra"] if r["compras_parecidas"] else None
        juntadas = [m["chave_compra"] for m in r["compras_parecidas"][0]["mesmo_texto_em"]] if r["compras_parecidas"] else []
        if caso["tem_parecida"]:
            # a compra aceita conta também quando o texto dela saiu juntado na primeira (mesmo texto, origem guardada)
            acertou_compra = primeira in caso["aceitas"] or any(j in caso["aceitas"] for j in juntadas)
        else:
            acertou_compra = primeira is None
        acertos_compra += acertou_compra
        mais = r["sinal"]["compra_mais_parecida"]
        print(f"\n[{'ok' if acertou_compra and acertou_sinal else 'ERRO'}] {caso['nome']} (de {caso['de']})")
        print(f"   sinal: tem parecida = {sinal} (esperado {caso['tem_parecida']}), semelhança da mais parecida "
              f"{r['sinal']['semelhanca_da_mais_parecida']} ({mais['chave_compra'] if mais else '-'})")
        print(f"   primeira compra parecida: {primeira} ({'aceita' if primeira in caso['aceitas'] else 'fora do gabarito'})")
        for c in r["compras_parecidas"][:3]:
            extra = f", mesmo texto em {[m['chave_compra'] for m in c['mesmo_texto_em']]}" if c["mesmo_texto_em"] else ""
            print(f"      {c['chave_compra']} {c['semelhanca']:.3f} tipos {c['tipos_seguros']} fora por dúvida {c['partes_fora_por_duvida']}{extra}")
        for tipo, rr in resultados.items():
            aceita_com_tipo = [c for c in rr["compras_parecidas"] if c["chave_compra"] in caso["aceitas"] and c["tem_documento_do_tipo"]]
            primeiro = rr["trechos"][0] if rr["trechos"] else None
            if aceita_com_tipo:
                casos_trecho += 1
                certo = primeiro is not None and primeiro["chave_compra"] in caso["aceitas"]
                acertos_trecho += certo
                marca = "ok" if certo else "ERRO"
            else:
                marca = "sem compra aceita com este tipo"
            if primeiro:
                print(f"   {tipo:20} [{marca}] 1º trecho: {primeiro['chave_compra']} doc {primeiro['sequencial_documento']} parte "
                      f"{primeiro['ordem_da_parte']} ({primeiro['titulo_da_parte'] or '-'}) pág. {primeiro['pagina']}, "
                      f"página {primeiro['semelhanca_da_pagina']:.3f}, {len(rr['trechos'])} trechos, repetidos juntados {rr['repetidos']}")
            else:
                print(f"   {tipo:20} [{marca}] nenhum trecho (tem documento do tipo: {rr['sinal']['tem_documento_do_tipo']})")
    n = len(gabarito.PROVA)
    print(f"\nRESULTADO: compra certa no topo em {acertos_compra} de {n}, sinal certo em {acertos_sinal} de {n}, "
          f"primeiro trecho de compra aceita em {acertos_trecho} de {casos_trecho} pedidos em que uma compra aceita tem o tipo")


def _buscar_como_no_pr_193(con: db.Conexao, usuario: int, objeto: str) -> dict:
    """O "antes" do gabarito do sinal: a mesma operação, com o peso pelos objetos (sem documento com texto a operação volta a ele), o
    limiar 0,30 e as palavras do pedido do PR 193 (a palavra com algarismo e o endereço ficavam). Devolve o módulo como estava, mesmo
    com erro."""
    guardado = base_de_leitura.pesos_pelos_documentos
    base_de_leitura.pesos_pelos_documentos = lambda *_a, **_k: None
    try:
        with _Regra("antes", 0.30):
            return base_de_leitura.buscar(con, usuario, tipo=base_de_leitura.TERMO_DE_REFERENCIA, objeto=objeto)
    finally:
        base_de_leitura.pesos_pelos_documentos = guardado


def _nota_do_sinal(r: dict, tem: bool, aceitas: set[str]) -> tuple[bool, bool | None, bool | None]:
    """Acerto do sinal, acerto da compra no topo (a primeira compra parecida, ou uma aceita juntada nela como texto repetido) e, só
    para leitura, se a compra mais parecida sem olhar o limiar está entre as aceitas. Os dois últimos só contam quando Contagem comprou."""
    acertou_sinal = r["sinal"]["contagem_tem_compra_parecida"] == tem
    if not tem:
        return acertou_sinal, None, None
    lista = r["compras_parecidas"]
    primeira = lista[0]["chave_compra"] if lista else None
    juntadas = [m["chave_compra"] for m in lista[0]["mesmo_texto_em"]] if lista else []
    mais = r["sinal"]["compra_mais_parecida"]
    return acertou_sinal, primeira in aceitas or any(j in aceitas for j in juntadas), bool(mais) and mais["chave_compra"] in aceitas


def provar_sinal(con: db.Conexao, usuario: int) -> None:
    """A prova do gabarito do sinal: as 52 formas de PROVA_COMPROU e PROVA_NUNCA_COMPROU, antes (peso pelos objetos e limiar 0,30, como
    no PR 193) e depois (a medida e o limiar do módulo), e os três pedidos do PR 197 com as palavras que pesaram."""
    print(f"\nprova do sinal: depois = {base_de_leitura.MEDIDA_PELOS_DOCUMENTOS[:60]}..., limiar {base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA}")
    casos = [(c, True) for c in sinal.PROVA_COMPROU] + [(c, False) for c in sinal.PROVA_NUNCA_COMPROU]
    total = {m: {"sinal_tem": 0, "sinal_nao_tem": 0, "topo": 0, "mais_parecida": 0,
                 "por_forma": {"portal": 0, "parafrase": 0}} for m in ("antes", "depois")}
    print(f"\n{'rótulo':8} {'compra':30} {'forma':9} {'antes':>6} {'sinal':5} {'topo':5} {'depois':>6} {'sinal':5} {'topo':5} 1ª depois")
    for caso, tem in casos:
        aceitas = caso.get("aceitas", set())
        for forma in ("portal", "parafrase"):
            linha = []
            for momento, r in (("antes", _buscar_como_no_pr_193(con, usuario, caso[forma])),
                               ("depois", base_de_leitura.buscar(con, usuario, tipo=base_de_leitura.TERMO_DE_REFERENCIA, objeto=caso[forma]))):
                ok_sinal, ok_topo, ok_mais = _nota_do_sinal(r, tem, aceitas)
                t = total[momento]
                t["sinal_tem" if tem else "sinal_nao_tem"] += ok_sinal
                t["por_forma"][forma] += ok_sinal
                t["topo"] += bool(ok_topo)
                t["mais_parecida"] += bool(ok_mais)
                mais = r["sinal"]["compra_mais_parecida"]
                linha.append((r["sinal"]["semelhanca_da_mais_parecida"], ok_sinal, ok_topo, mais["chave_compra"][-11:] if mais else "-"))
            (na, sa, ta, _), (nd, sd, td, md) = linha
            marca = lambda x: "-" if x is None else ("ok" if x else "ERRO")
            print(f"{'tem' if tem else 'não tem':8} {caso['de']:30} {forma:9} {na:6.3f} {marca(sa):5} {marca(ta):5} "
                  f"{nd:6.3f} {marca(sd):5} {marca(td):5} {md}  {caso['nome']}")
    n_tem, n_nao = 2 * len(sinal.PROVA_COMPROU), 2 * len(sinal.PROVA_NUNCA_COMPROU)
    for momento in ("antes", "depois"):
        t = total[momento]
        print(f"\n{momento.upper()}: sinal certo em {t['sinal_tem'] + t['sinal_nao_tem']} de {n_tem + n_nao} "
              f"('tem' em {t['sinal_tem']} de {n_tem} que Contagem comprou, 'não tem' em {t['sinal_nao_tem']} de {n_nao} que nunca comprou), "
              f"por forma: portal {t['por_forma']['portal']} de {(n_tem + n_nao) // 2}, paráfrase {t['por_forma']['parafrase']} de "
              f"{(n_tem + n_nao) // 2}. Compra certa no topo em {t['topo']} de {n_tem} (a mais parecida, sem olhar o limiar, é aceita em "
              f"{t['mais_parecida']} de {n_tem})")
    print("\nos três pedidos do PR 197 (nenhum foi comprado por Contagem):")
    compras = [c for c in base_de_leitura.compras_da_base(con) if c["de_contagem"]]
    por_chave = {c["chave_compra"]: c for c in compras}
    peso_a = base_de_leitura.pesos(c["palavras"] for c in compras)
    for nome, texto in sinal.CASOS_DO_PR_197:
        (pedido,) = base_de_leitura.palavras(con, [texto])
        peso_c = base_de_leitura.pesos_pelos_documentos(con, pedido, list(por_chave))
        for momento, r, peso in (("antes", _buscar_como_no_pr_193(con, usuario, texto), peso_a),
                                 ("depois", base_de_leitura.buscar(con, usuario, tipo=base_de_leitura.TERMO_DE_REFERENCIA, objeto=texto),
                                  peso_c)):
            mais = r["sinal"]["compra_mais_parecida"]
            comuns = sorted(pedido.intersection(por_chave[mais["chave_compra"]]["palavras"])) if mais else []
            print(f"   {nome:20} {momento:6} semelhança {r['sinal']['semelhanca_da_mais_parecida']:.4f} com {mais['chave_compra'] if mais else '-'}, "
                  f"tem parecida = {r['sinal']['contagem_tem_compra_parecida']}, palavras em comum: "
                  f"{', '.join(f'{p} {peso(p):.2f}' for p in comuns)}, soma de todas {sum(peso(p) for p in pedido):.2f}")



# --------------------------------------------------------------------------------------------- regra do algarismo e do endereço

REGRAS_DO_PEDIDO = ("antes", "R1", "R2")


def _palavras_como_antes(con: db.Conexao, textos: list[str]) -> list[frozenset[str]]:
    """base_de_leitura.palavras como era até o commit e6178b6: só o número solto saía, e a palavra com barra ou ponto ficava."""
    if not textos:
        return []
    linhas = con.execute(
        "SELECT x.n, coalesce(tsvector_to_array(to_tsvector('portuguese', normaliza_busca(x.t))), '{}') AS l "
        "FROM unnest(%s::text[]) WITH ORDINALITY AS x(t, n) ORDER BY x.n", ([t or "" for t in textos],)).fetchall()
    return [frozenset(p for p in linha["l"] if len(p) >= base_de_leitura.TAMANHO_MINIMO_DA_PALAVRA and not p.isdigit())
            for linha in linhas]


class _Regra:
    """Põe a regra no módulo enquanto dura o bloco e devolve o módulo como estava, mesmo com erro. "R2" é o módulo como está (sem
    palavra com algarismo e sem o endereço do pedido), "R1" é o módulo sem tirar o endereço, e "antes" é o módulo do commit e6178b6
    (só o número solto saía)."""

    def __init__(self, nome: str, limiar: float) -> None:
        self.nome, self.limiar = nome, limiar

    def __enter__(self):
        self.guardado = (base_de_leitura.palavras, base_de_leitura.palavras_do_pedido, base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA)
        if self.nome == "antes":
            base_de_leitura.palavras = _palavras_como_antes
        if self.nome in ("antes", "R1"):
            base_de_leitura.palavras_do_pedido = lambda con, objeto: base_de_leitura.palavras(con, [objeto])[0]
        base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA = self.limiar
        return self

    def __exit__(self, *_erro) -> None:
        base_de_leitura.palavras, base_de_leitura.palavras_do_pedido, base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA = self.guardado


def _limiar_da_regra(con: db.Conexao) -> tuple[float, int, int, int]:
    """O limiar da regra nas 66 formas da calibração, pela regra de sempre, e os erros dos dois lados."""
    compras = [c for c in base_de_leitura.compras_da_base(con) if c["de_contagem"]]
    rotulos = [(k, o, True) for k, o in gabarito.CALIBRACAO_TEM_PARECIDA] + [(k, o, False) for k, o in gabarito.CALIBRACAO_SEM_PARECIDA]
    formas = [(t, tem) for k, o, tem in rotulos for t in (o, sinal.PARAFRASES_DA_CALIBRACAO[k])]
    pedidos = [base_de_leitura.palavras_do_pedido(con, t) for t, _ in formas]
    peso = base_de_leitura.pesos_pelos_documentos(con, set().union(*pedidos), [c["chave_compra"] for c in compras])
    notas = {True: [], False: []}
    for (_, tem), pedido in zip(formas, pedidos, strict=True):
        notas[tem].append(max(base_de_leitura.cobertura(pedido, c["palavras"], peso) for c in compras))
    limiar, acertos = _melhor_limiar(notas[True], notas[False])
    return limiar, acertos, sum(x < limiar for x in notas[True]), sum(x >= limiar for x in notas[False])


def _tres_mais_pesadas(con: db.Conexao, texto: str, peso) -> list[tuple[str, str, float]]:
    """As três palavras do pedido de maior peso, como a busca fora (PR 197) escolhe as palavras que manda ao portal."""
    superficie = list(dict.fromkeys(m.lower() for m in re.findall(r"[^\W\d_]{4,}", texto)))
    ranque = sorted((-max(peso(r) for r in radicais), ordem, p, min(radicais))
                    for ordem, (p, radicais) in enumerate(zip(superficie, base_de_leitura.palavras(con, superficie), strict=True)) if radicais)
    return [(p, r, -n) for n, _, p, r in ranque[:3]]


def provar_algarismo(con: db.Conexao, usuario: int) -> None:
    """A prova do gabarito novo (regras no fim de scripts/gabarito_do_sinal_da_base_de_leitura.py): o módulo de antes, R1 e R2, cada
    um com o limiar refeito nas 66 formas da calibração (o de antes fica no 0,331), nos 52 pedidos da prova do sinal, nas 46 formas
    do gabarito novo e nos dois casos do assunto da busca fora. Rodada pela primeira vez em 19/12/2026 às 17:34, com o módulo do
    commit e6178b6, antes de a R2 entrar nele."""
    limiares = {}
    for nome in REGRAS_DO_PEDIDO:
        with _Regra(nome, base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA):
            limiar, acertos, erros_t, erros_n = _limiar_da_regra(con)
        limiares[nome] = 0.331 if nome == "antes" else round(limiar, 3)
        print(f"calibração, regra {nome}: melhor limiar {limiar:.4f}, acerta {acertos} de 66 ('não tem' para {erros_t} que têm, 'tem' "
              f"para {erros_n} que não têm). Limiar usado: {limiares[nome]}", flush=True)
    listas = {"prova de 52": [(c, True) for c in sinal.PROVA_COMPROU] + [(c, False) for c in sinal.PROVA_NUNCA_COMPROU],
              "gabarito novo": [(c, True) for c in sinal.GABARITO_NOVO_COMPROU] + [(c, False) for c in sinal.GABARITO_NOVO_NUNCA_COMPROU],
              "assunto do PR 197": [(c, True) for c in sinal.CASOS_DO_ASSUNTO_DO_PR_197]}
    total = {(lista, nome): {"tem": 0, "nao_tem": 0, "topo": 0, "n_tem": 0, "n_nao": 0} for lista in listas for nome in REGRAS_DO_PEDIDO}
    marca = lambda x: "-" if x is None else ("ok" if x else "ERRO")
    for lista, casos in listas.items():
        print(f"\n{lista}:\n{'rótulo':8} {'compra':30} {'forma':9} " + " ".join(f"{n:>6} {'sinal':5} {'topo':5}" for n in REGRAS_DO_PEDIDO)
              + " topo da última regra")
        for caso, tem in casos:
            for forma in ("portal", "parafrase"):
                partes_da_linha = []
                for nome in REGRAS_DO_PEDIDO:
                    with _Regra(nome, limiares[nome]):
                        r = base_de_leitura.buscar(con, usuario, tipo=base_de_leitura.TERMO_DE_REFERENCIA, objeto=caso[forma])
                    ok_sinal, ok_topo, _ = _nota_do_sinal(r, tem, caso.get("aceitas", set()))
                    t = total[(lista, nome)]
                    t["n_tem" if tem else "n_nao"] += 1
                    t["tem" if tem else "nao_tem"] += ok_sinal
                    t["topo"] += bool(ok_topo)
                    mais = r["sinal"]["compra_mais_parecida"]
                    partes_da_linha.append(f"{r['sinal']['semelhanca_da_mais_parecida']:6.3f} {marca(ok_sinal):5} {marca(ok_topo):5}")
                print(f"{'tem' if tem else 'não tem':8} {caso['de']:30} {forma:9} " + " ".join(partes_da_linha)
                      + f" {mais['chave_compra'][-11:] if mais else '-'}  {caso['nome']}", flush=True)
    print(f"\n{'lista':20} {'regra':6} {'limiar':>6} {'sinal certo':>12} {'tem/comprou':>12} {'não tem/nunca':>14} {'topo':>8}")
    for lista in listas:
        for nome in REGRAS_DO_PEDIDO:
            t = total[(lista, nome)]
            print(f"{lista:20} {nome:6} {limiares[nome]:6.3f} {t['tem'] + t['nao_tem']:>5} de {t['n_tem'] + t['n_nao']:<4} "
                  f"{t['tem']:>5} de {t['n_tem']:<4} {t['nao_tem']:>6} de {t['n_nao']:<5} {t['topo']:>3} de {t['n_tem']}")
    print("\nas três palavras de maior peso nos casos do assunto (a busca fora manda essas ao portal):")
    compras = [c for c in base_de_leitura.compras_da_base(con) if c["de_contagem"]]
    peso_objetos = base_de_leitura.pesos(c["palavras"] for c in compras)
    for caso in sinal.CASOS_DO_ASSUNTO_DO_PR_197:
        (radical_do_assunto,) = base_de_leitura.palavras(con, [caso["assunto"]])
        for forma in ("portal", "parafrase"):
            (pedido,) = base_de_leitura.palavras(con, [caso[forma]])
            peso_documentos = base_de_leitura.pesos_pelos_documentos(con, pedido.union(radical_do_assunto), [c["chave_compra"] for c in compras])
            for medida, peso in (("objetos", peso_objetos), ("documentos", peso_documentos)):
                tres = _tres_mais_pesadas(con, caso[forma], peso)
                dentro = bool(radical_do_assunto.intersection(r for _, r, _ in tres))
                assunto = max(peso(r) for r in radical_do_assunto)
                print(f"   {caso['assunto']:8} {forma:9} peso pelos {medida:10}: {', '.join(f'{p} {n:.2f}' for p, _, n in tres)}, "
                      f"'{caso['assunto']}' pesa {assunto:.2f} e {'fica' if dentro else 'fica fora'}")


# --------------------------------------------------------------------------------------- base sem TransCon e FUNEC e regra do radical

VERSOES_DO_RADICAL = (("hoje", 1.0, 0.331), ("antes", 1.0, None), ("RR5", 0.5, None), ("RR0", 0.0, None))


class _Fracao:
    """Põe a fração do radical sozinho e o limiar no módulo enquanto dura o bloco e devolve o módulo como estava, mesmo com erro."""

    def __init__(self, fracao: float, limiar: float) -> None:
        self.fracao, self.limiar = fracao, limiar

    def __enter__(self):
        self.guardado = (base_de_leitura.FRACAO_DO_SO_RADICAL, base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA)
        base_de_leitura.FRACAO_DO_SO_RADICAL, base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA = self.fracao, self.limiar
        return self

    def __exit__(self, *_erro) -> None:
        base_de_leitura.FRACAO_DO_SO_RADICAL, base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA = self.guardado


def _limiar_do_radical(con: db.Conexao, fracao: float) -> tuple[float, int, int, int]:
    """O limiar da fração nas 64 formas da calibração da base sem TransCon e FUNEC, pela regra de sempre, e os erros dos dois lados."""
    tem, sem = sinal.calibracao_sem_transcon_e_funec(gabarito.CALIBRACAO_TEM_PARECIDA, gabarito.CALIBRACAO_SEM_PARECIDA)
    compras = [c for c in base_de_leitura.compras_da_base(con) if c["de_contagem"]]
    formas = [(t, rotulo) for lista, rotulo in ((tem, True), (sem, False)) for k, o in lista for t in (o, sinal.PARAFRASES_DA_CALIBRACAO[k])]
    pedidos = [(base_de_leitura.palavras_do_pedido(con, t), base_de_leitura.formas_do_pedido(con, t)) for t, _ in formas]
    peso = base_de_leitura.pesos_pelos_documentos(con, set().union(*(p for p, _ in pedidos)), [c["chave_compra"] for c in compras])
    notas = {True: [], False: []}
    with _Fracao(fracao, base_de_leitura.LIMIAR_DE_COMPRA_PARECIDA):
        for (_, rotulo), (pedido, formas_do_pedido) in zip(formas, pedidos, strict=True):
            notas[rotulo].append(max(base_de_leitura.cobertura(pedido, c["palavras"], peso, formas_do_pedido=formas_do_pedido,
                                                               formas_do_outro=c["formas"]) for c in compras))
    limiar, acertos = _melhor_limiar(notas[True], notas[False])
    return limiar, acertos, notas


def provar_radical(con: db.Conexao, usuario: int) -> None:
    """A prova da base sem TransCon e FUNEC e da regra do radical (escritas antes, no fim de scripts/gabarito_do_sinal_da_base_de_leitura.py):
    o módulo de hoje (limiar 0,331), o "antes" (o módulo de hoje com o limiar refeito nas 64 formas), RR5 e RR0, nos 52 pedidos, nas 46
    formas do gabarito novo e na armadilha da usina, com os rótulos novos e, para comparar, os de antes."""
    tem_cal, sem_cal = sinal.calibracao_sem_transcon_e_funec(gabarito.CALIBRACAO_TEM_PARECIDA, gabarito.CALIBRACAO_SEM_PARECIDA)
    print(f"calibração sem TransCon e FUNEC: {len(tem_cal)} compras com parecida e {len(sem_cal)} sem ({2 * (len(tem_cal) + len(sem_cal))} formas)")
    limiares = {}
    for nome, fracao, fixo in VERSOES_DO_RADICAL:
        limiar, acertos, notas = _limiar_do_radical(con, fracao)
        usado = limiares[nome] = fixo if fixo is not None else round(limiar, 3)
        erros_t, erros_n = sum(x < usado for x in notas[True]), sum(x >= usado for x in notas[False])
        perto = sorted((round(x, 4), "tem" if rotulo else "sem") for rotulo in (True, False) for x in notas[rotulo] if 0.25 <= x <= 0.36)
        print(f"calibração, {nome} (fração {fracao}): melhor limiar {limiar:.4f} (acerta {acertos} de {2 * (len(tem_cal) + len(sem_cal))}). "
              f"Limiar usado {usado}: acerta {2 * (len(tem_cal) + len(sem_cal)) - erros_t - erros_n} ('não tem' para {erros_t} que têm, "
              f"'tem' para {erros_n} que não têm). Notas de 0,25 a 0,36: {perto}", flush=True)
    guardada = base_de_leitura.compras_da_base
    base = guardada(con)
    base_de_leitura.compras_da_base = lambda _con: [dict(c) for c in base]
    resultados: dict[tuple[float, float, str], dict] = {}
    def busca(fracao: float, limiar: float, texto: str) -> dict:
        if (fracao, limiar, texto) not in resultados:
            with _Fracao(fracao, limiar):
                resultados[(fracao, limiar, texto)] = base_de_leitura.buscar(con, usuario, tipo=base_de_leitura.TERMO_DE_REFERENCIA, objeto=texto)
        return resultados[(fracao, limiar, texto)]
    listas = {
        "52 novos": [(c, True) for c in sinal.PROVA_COMPROU_SEM_TRANSCON_E_FUNEC] + [(c, False) for c in sinal.PROVA_NUNCA_COMPROU_SEM_TRANSCON_E_FUNEC],
        "46 novos": [(c, True) for c in sinal.GABARITO_NOVO_COMPROU_SEM_TRANSCON_E_FUNEC] + [(c, False) for c in sinal.GABARITO_NOVO_NUNCA_COMPROU_SEM_TRANSCON_E_FUNEC],
        "52 de antes": [(c, True) for c in sinal.PROVA_COMPROU] + [(c, False) for c in sinal.PROVA_NUNCA_COMPROU],
        "46 de antes": [(c, True) for c in sinal.GABARITO_NOVO_COMPROU] + [(c, False) for c in sinal.GABARITO_NOVO_NUNCA_COMPROU]}
    for lista, casos in listas.items():
        print(f"{lista}: {sum(t for _, t in casos)} com parecida e {sum(not t for _, t in casos)} sem, "
              f"com aceita vazia: {[c['nome'] for c, t in casos if t and not c.get('aceitas')]}")
    total = {(lista, nome): {"tem": 0, "nao_tem": 0, "topo": 0, "n_tem": 0, "n_nao": 0, "falso_tem": [], "falso_nao_tem": []}
             for lista in listas for nome, _, _ in VERSOES_DO_RADICAL}
    marca = lambda x: "-" if x is None else ("ok" if x else "ERRO")
    try:
        for lista, casos in listas.items():
            mostra = lista.endswith("novos")
            if mostra:
                print(f"\n{lista}:\n{'rótulo':8} {'compra':30} {'forma':9} " + " ".join(f"{n:>6} {'sinal':5} {'topo':5}" for n, _, _ in VERSOES_DO_RADICAL)
                      + " 1ª da última")
            for caso, tem in casos:
                for forma in ("portal", "parafrase"):
                    partes_da_linha = []
                    for nome, fracao, _ in VERSOES_DO_RADICAL:
                        r = busca(fracao, limiares[nome], caso[forma])
                        ok_sinal, ok_topo, _ = _nota_do_sinal(r, tem, caso.get("aceitas", set()))
                        t = total[(lista, nome)]
                        t["n_tem" if tem else "n_nao"] += 1
                        t["tem" if tem else "nao_tem"] += ok_sinal
                        t["topo"] += bool(ok_topo)
                        mais = r["sinal"]["compra_mais_parecida"]
                        nota = r["sinal"]["semelhanca_da_mais_parecida"]
                        if not ok_sinal:
                            t["falso_nao_tem" if tem else "falso_tem"].append(
                                f"{caso['nome']} ({forma}, {nota:.3f}{', com ' + mais['chave_compra'] if not tem and mais else ''})")
                        partes_da_linha.append(f"{nota:6.3f} {marca(ok_sinal):5} {marca(ok_topo):5}")
                    if mostra:
                        print(f"{'tem' if tem else 'não tem':8} {caso['de']:30} {forma:9} " + " ".join(partes_da_linha)
                              + f" {mais['chave_compra'][-11:] if mais else '-'}  {caso['nome']}", flush=True)
        print(f"\narmadilha do radical: '{sinal.ARMADILHA_DO_RADICAL}'")
        armadilha = {}
        for nome, fracao, _ in VERSOES_DO_RADICAL:
            r = busca(fracao, limiares[nome], sinal.ARMADILHA_DO_RADICAL)
            mais = r["sinal"]["compra_mais_parecida"]
            armadilha[nome] = not r["sinal"]["contagem_tem_compra_parecida"]
            print(f"   {nome:5} limiar {limiares[nome]:.3f}: semelhança {r['sinal']['semelhanca_da_mais_parecida']:.4f} com "
                  f"{mais['chave_compra'] if mais else '-'}, tem parecida = {r['sinal']['contagem_tem_compra_parecida']} "
                  f"({'ok' if armadilha[nome] else 'ERRO'}), compras na resposta {len(r['compras_parecidas'])}")
    finally:
        base_de_leitura.compras_da_base = guardada
    print(f"\n{'lista':12} {'versão':6} {'limiar':>6} {'sinal certo':>12} {'tem/comprou':>12} {'não tem/nunca':>14} {'topo':>8}")
    for lista in listas:
        for nome, _, _ in VERSOES_DO_RADICAL:
            t = total[(lista, nome)]
            print(f"{lista:12} {nome:6} {limiares[nome]:6.3f} {t['tem'] + t['nao_tem']:>5} de {t['n_tem'] + t['n_nao']:<4} "
                  f"{t['tem']:>5} de {t['n_tem']:<4} {t['nao_tem']:>6} de {t['n_nao']:<5} {t['topo']:>3} de {t['n_tem']}")
    for lista in ("52 novos", "46 novos"):
        for nome, _, _ in VERSOES_DO_RADICAL:
            t = total[(lista, nome)]
            print(f"\n{lista}, {nome}: 'tem' sem ter comprado: {t['falso_tem'] or 'nenhum'}\n   'não tem' tendo comprado: {t['falso_nao_tem'] or 'nenhum'}")
    certo = lambda lista, nome: total[(lista, nome)]["tem"] + total[(lista, nome)]["nao_tem"]
    passam = [nome for nome in ("RR5", "RR0") if certo("52 novos", nome) >= certo("52 novos", "antes")
              and certo("46 novos", nome) >= certo("46 novos", "antes") and armadilha[nome]]
    escolhida = max(passam, key=lambda n: (certo("52 novos", n) + certo("46 novos", n), n == "RR5")) if passam else None
    print(f"\nregra de entrada (escrita antes): passam {passam or 'nenhuma'}, entra {escolhida or 'nada'}")


# ------------------------------------------------------------------------------------------------- regra do assunto (22/12/2026)

# As cinco armadilhas que o login do redator achou no ar em 22/12/2026 (pedido de coisa que Contagem nunca comprou e que voltava com
# compra parecida). Os nomes são os dos gabaritos: a primeira está nos 52 pedidos e as outras quatro no gabarito novo.
ARMADILHAS_DO_LOGIN = ("instrumentos musicais", "estabilizadores de tensão", "avaliação de imóvel", "bebedouros", "seguro de vida de estagiários")


class _Assunto:
    """Liga ou desliga a regra do assunto e põe o limiar no módulo enquanto dura o bloco, e devolve o módulo como estava, mesmo com erro.
    Desligada, a parte a não pede palavra em comum e a janela da parte b não tem fim: a semelhança é a cobertura de antes."""

    def __init__(self, ligada: bool, limiar: float) -> None:
        self.ligada, self.limiar = ligada, limiar

    def __enter__(self):
        b = base_de_leitura
        self.guardado = (b.PALAVRAS_DE_ASSUNTO_EM_COMUM, b.JANELA_DO_ASSUNTO_DO_OBJETO, b.LIMIAR_DE_COMPRA_PARECIDA)
        if not self.ligada:
            b.PALAVRAS_DE_ASSUNTO_EM_COMUM, b.JANELA_DO_ASSUNTO_DO_OBJETO = 0, 10 ** 9
        b.LIMIAR_DE_COMPRA_PARECIDA = self.limiar
        return self

    def __exit__(self, *_erro) -> None:
        b = base_de_leitura
        b.PALAVRAS_DE_ASSUNTO_EM_COMUM, b.JANELA_DO_ASSUNTO_DO_OBJETO, b.LIMIAR_DE_COMPRA_PARECIDA = self.guardado


def provar_assunto(con: db.Conexao, usuario: int) -> None:
    """A prova da regra do assunto (contato/base_de_leitura.py, passo 4): "antes" é a busca sem a regra e com o limiar 0,300, e "assunto"
    é a busca com a regra e com o limiar refeito nas 64 formas da calibração pela regra de sempre (_melhor_limiar). As duas rodam pela
    base_de_leitura.buscar nos 52 pedidos, nas 46 formas do gabarito novo, na armadilha da usina e nas cinco armadilhas do login."""
    tem_cal, sem_cal = sinal.calibracao_sem_transcon_e_funec(gabarito.CALIBRACAO_TEM_PARECIDA, gabarito.CALIBRACAO_SEM_PARECIDA)
    formas_cal = [(t, rotulo) for lista, rotulo in ((tem_cal, True), (sem_cal, False)) for k, o in lista
                  for t in (o, sinal.PARAFRASES_DA_CALIBRACAO[k])]
    guardada = base_de_leitura.compras_da_base
    base = guardada(con)
    base_de_leitura.compras_da_base = lambda _con: [dict(c) for c in base]
    resultados: dict[tuple[str, str], dict] = {}
    limiares = {"antes": 0.300, "assunto": None}

    def busca(nome: str, texto: str) -> dict:
        if (nome, texto) not in resultados:
            with _Assunto(nome == "assunto", limiares[nome] if limiares[nome] is not None else 0.0):
                resultados[(nome, texto)] = base_de_leitura.buscar(con, usuario, tipo=base_de_leitura.TERMO_DE_REFERENCIA, objeto=texto)
        return resultados[(nome, texto)]

    try:
        for nome in ("antes", "assunto"):
            notas = {True: [], False: []}
            for texto, rotulo in formas_cal:
                notas[rotulo].append(busca(nome, texto)["sinal"]["semelhanca_da_mais_parecida"] or 0.0)
            limiar, acertos = _melhor_limiar(notas[True], notas[False])
            if limiares[nome] is None:
                limiares[nome] = round(limiar, 3)
                resultados = {k: v for k, v in resultados.items() if k[0] != nome}   # o sinal da calibração saiu com limiar 0
            usado = limiares[nome]
            certos = sum(x >= usado for x in notas[True]) + sum(x < usado for x in notas[False])
            perto = sorted((round(x, 4), "tem" if r else "sem") for r in (True, False) for x in notas[r] if abs(x - usado) <= 0.06)
            print(f"calibração, {nome}: melhor limiar {limiar:.4f} (acerta {acertos} de {len(formas_cal)}), limiar usado {usado:.3f} "
                  f"(acerta {certos}). Notas perto do limiar: {perto}", flush=True)
        listas = {
            "52 pedidos": [(c, True) for c in sinal.PROVA_COMPROU_SEM_TRANSCON_E_FUNEC] + [(c, False) for c in sinal.PROVA_NUNCA_COMPROU_SEM_TRANSCON_E_FUNEC],
            "46 formas": [(c, True) for c in sinal.GABARITO_NOVO_COMPROU_SEM_TRANSCON_E_FUNEC] + [(c, False) for c in sinal.GABARITO_NOVO_NUNCA_COMPROU_SEM_TRANSCON_E_FUNEC]}
        total = {(lista, nome): {"certo": 0, "n": 0, "topo": 0, "n_tem": 0, "erros": []} for lista in listas for nome in limiares}
        def marca(x):
            return "-" if x is None else ("ok" if x else "ERRO")

        for lista, casos in listas.items():
            print(f"\n{lista}:\n{'rótulo':8} {'forma':9} " + " ".join(f"{n:>7} {'sinal':5} {'topo':5}" for n in limiares) + "  pedido")
            for caso, tem in casos:
                for forma in ("portal", "parafrase"):
                    partes_da_linha = []
                    for nome in limiares:
                        r = busca(nome, caso[forma])
                        ok_sinal, ok_topo, _ = _nota_do_sinal(r, tem, caso.get("aceitas", set()))
                        t = total[(lista, nome)]
                        t["n"] += 1
                        t["certo"] += ok_sinal
                        t["n_tem"] += tem
                        t["topo"] += bool(ok_topo)
                        nota = r["sinal"]["semelhanca_da_mais_parecida"] or 0.0
                        if not ok_sinal:
                            t["erros"].append(f"{caso['nome']} ({forma}, {nota:.3f}, {'não achou' if tem else 'disse que tem'})")
                        partes_da_linha.append(f"{nota:7.3f} {marca(ok_sinal):5} {marca(ok_topo):5}")
                    print(f"{'tem' if tem else 'não tem':8} {forma:9} " + " ".join(partes_da_linha) + f"  {caso['nome']}", flush=True)
        print(f"\narmadilha do radical: '{sinal.ARMADILHA_DO_RADICAL}'")
        for nome, limiar_da_versao in limiares.items():
            r = busca(nome, sinal.ARMADILHA_DO_RADICAL)
            print(f"   {nome:7} limiar {limiar_da_versao:.3f}: semelhança {r['sinal']['semelhanca_da_mais_parecida']:.4f}, "
                  f"tem parecida = {r['sinal']['contagem_tem_compra_parecida']} ({'ERRO' if r['sinal']['contagem_tem_compra_parecida'] else 'ok'})")
        print("\nas cinco armadilhas do login, nas duas formas (pedido de coisa que Contagem nunca comprou):")
        nunca = {c["nome"]: c for c in sinal.PROVA_NUNCA_COMPROU_SEM_TRANSCON_E_FUNEC + sinal.GABARITO_NOVO_NUNCA_COMPROU_SEM_TRANSCON_E_FUNEC}
        certas = {nome: 0 for nome in limiares}
        for armadilha in ARMADILHAS_DO_LOGIN:
            for forma in ("portal", "parafrase"):
                for nome in limiares:
                    r = busca(nome, nunca[armadilha][forma])
                    mais = r["sinal"]["compra_mais_parecida"]
                    tem = r["sinal"]["contagem_tem_compra_parecida"]
                    certas[nome] += not tem
                    objeto = next((c["objeto"] for c in base if mais and c["chave_compra"] == mais["chave_compra"]), "") or ""
                    print(f"   {armadilha:30} {forma:9} {nome:7} {r['sinal']['semelhanca_da_mais_parecida']:.4f} "
                          f"{'ERRO (diz que tem)' if tem else 'ok':18} compras parecidas {len(r['compras_parecidas'])}, mais parecida "
                          f"{mais['numero_da_compra'] if mais else '-'}: {' '.join(objeto.split())[:70]}")
        print("   certas: " + ", ".join(f"{nome} {certas[nome]} de {2 * len(ARMADILHAS_DO_LOGIN)}" for nome in limiares))
        tempos = sorted(v["tempos_ms"]["total"] for (nome, _), v in resultados.items() if nome == "assunto")
        tempos_antes = sorted(v["tempos_ms"]["total"] for (nome, _), v in resultados.items() if nome == "antes")
        print(f"\ntempo dentro da função (ms): antes mediana {tempos_antes[len(tempos_antes) // 2]}, pior {tempos_antes[-1]} | "
              f"assunto mediana {tempos[len(tempos) // 2]}, pior {tempos[-1]} ({len(tempos)} buscas)")
    finally:
        base_de_leitura.compras_da_base = guardada
    print(f"\n{'lista':12} {'versão':8} {'limiar':>6} {'sinal certo':>12} {'topo':>9}")
    for lista in listas:
        for nome, limiar_da_versao in limiares.items():
            t = total[(lista, nome)]
            print(f"{lista:12} {nome:8} {limiar_da_versao:6.3f} {t['certo']:>5} de {t['n']:<4} {t['topo']:>3} de {t['n_tem']}")
    for lista in listas:
        for nome in limiares:
            print(f"\n{lista}, {nome}, erros: {total[(lista, nome)]['erros'] or 'nenhum'}")


def main() -> None:
    uso = argparse.ArgumentParser()
    uso.add_argument("--pasta", type=Path, default=PASTA_PADRAO)
    uso.add_argument("--lote", type=Path, required=True)
    uso.add_argument("--cache-ocr", type=Path, default=None)
    uso.add_argument("--etapa", choices=("calibrar", "calibrar_sinal", "provar", "provar_sinal", "provar_algarismo", "provar_radical", "provar_assunto", "carregar"), required=True)
    uso.add_argument("--esquema", default=None, help="reaproveita um esquema já carregado (não carrega de novo)")
    uso.add_argument("--manter", action="store_true")
    a = uso.parse_args()
    import psycopg
    esquema = a.esquema or f"base_leitura_{int(time.time())}"
    if a.esquema is None:
        with psycopg.connect(URL_TESTE, autocommit=True) as c:
            c.execute(f"CREATE SCHEMA {esquema}")
    con = db.conectar("compras", f"{URL_TESTE}?options=-c%20search_path%3D{esquema}", pasta_migracoes=compras_banco.PASTA)
    try:
        if a.esquema is None:
            acesso.semear_cadastro(con, acesso.carregar_cadastro())
            acesso.criar_usuario(con, prefeitura="contagem", email="central@prova.invalid", nome="Central", papel="central",
                                 senha_clara="x" * 40)
            t0 = time.time()
            print("carregado:", json.dumps(carregar(con, a.pasta, a.lote, a.cache_ocr), ensure_ascii=False, indent=1), flush=True)
            print(f"carga em {time.time() - t0:.0f} s", flush=True)
        usuario = con.execute("SELECT id FROM usuario WHERE email = 'central@prova.invalid'").fetchone()["id"]
        esferas = con.execute("SELECT coalesce(esfera, 'nula') AS esfera, count(*) AS n FROM documento_da_compra GROUP BY 1 ORDER BY 1").fetchall()
        print("documentos por esfera:", {e["esfera"]: e["n"] for e in esferas})
        tipos = con.execute("SELECT tipo, separacao, count(*) AS n FROM parte_do_documento_da_compra WHERE vigente GROUP BY 1, 2 ORDER BY 1, 2").fetchall()
        print("partes vigentes:", {f"{t['tipo']} {t['separacao']}": t["n"] for t in tipos})
        rep = repetidos_na_base(con)
        print(f"texto repetido: {rep['grupos']} grupos, {rep['documentos_a_mais']} documentos a mais em {rep['documentos']} "
              f"({rep['grupos_entre_compras']} grupos entre compras diferentes, {rep['grupos_na_mesma_compra']} dentro da mesma compra)")
        for g in rep["lista"]:
            print("   ", " = ".join(f"{c} doc {s}" for c, s in g))
        if a.etapa == "calibrar":
            calibrar(con)
        elif a.etapa == "calibrar_sinal":
            calibrar_sinal(con)
        elif a.etapa == "provar":
            provar(con, usuario)
        elif a.etapa == "provar_sinal":
            provar_sinal(con, usuario)
        elif a.etapa == "provar_algarismo":
            provar_algarismo(con, usuario)
        elif a.etapa == "provar_radical":
            provar_radical(con, usuario)
        elif a.etapa == "provar_assunto":
            provar_assunto(con, usuario)
    finally:
        con.close()
        if not a.manter:
            with psycopg.connect(URL_TESTE, autocommit=True) as c:
                c.execute(f"DROP SCHEMA {esquema} CASCADE")
        else:
            print(f"esquema mantido: {esquema}")


if __name__ == "__main__":
    print(f"início {dt.datetime.now():%H:%M:%S}", flush=True)
    main()
    print(f"fim {dt.datetime.now():%H:%M:%S}", flush=True)
