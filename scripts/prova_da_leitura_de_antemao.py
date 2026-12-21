"""Prova da leitura de antemão das compras de outros órgãos (Decisão 66, a metade da noite, 21/12/2026), com compras de verdade e o
portal federal de verdade: quanto tempo o robô da noite leva por compra e quantas noites a fila toma.

O que é medido e o que é montado:
- MEDIDO: o tempo de cada compra lida no portal (a lista de arquivos, os arquivos de edital e termo de referência, a retirada do texto e a
  gravação), os pedidos ao portal, os bytes, as páginas de imagem dos PDF escaneados e o tempo de cada busca de compra parecida. O robô é
  o do ar (contato/leitura_de_antemao.py), com o mesmo User-Agent, um pedido por vez, 3 s entre pedidos e parada na primeira recusa.
- DE VERDADE: os objetos (compras de Contagem e linhas do plano lidas no banco do piloto do ar, só leitura), as compras de outros órgãos
  (publicações lidas no banco da captação do ar, só leitura) e os arquivos (baixados do portal federal, até --pedidos pedidos).
- MONTADO: os dois bancos. Nada é gravado no ar. O banco da captação e o do piloto são dois esquemas novos no Postgres local de teste
  (scripts/postgres_teste.sh iniciar), que somem no fim. O da captação recebe só as publicações que têm as palavras dos objetos escolhidos
  (até 400 por objeto), e a busca de compra parecida roda nele (contato/compra_parecida_na_captacao.py, a mesma função do ar). Com menos
  linhas que o ar, a lista de cada objeto pode sair diferente da que o ar daria: a prova mede a leitura, e a busca já tem a prova dela
  (scripts/prova_da_busca_na_captacao.py).
- AS DUAS OPERAÇÕES DO TEXTO DE FORA (texto_de_fora.quais_tem e texto_de_fora.gravar_da_noite) nascem com o PR 234. Enquanto a função do
  banco não as tiver, a prova guarda o texto em memória, com as faixas da tabela texto_da_compra_de_fora do contrato.
- PROJETADO: as noites. A conta é compras na fila vezes os segundos medidos por compra, dividido pelo tempo da etapa numa noite. O tamanho
  da fila no ar só se conhece depois da primeira noite (o log da etapa traz `a_ler_no_inicio`). Aqui entra o teto: cada texto de objeto
  distinto vezes 3 e vezes 15, sem descontar a compra que aparece em duas listas, a de órgão de Contagem nem a que não tem arquivo.

Uso: ~/.venvs/contato/bin/python scripts/prova_da_leitura_de_antemao.py [--origens origens.json] [--amostra amostra.json]
     [--compras 6] [--linhas 2] [--pedidos 25] [--banco postgresql://127.0.0.1:5499/contato_teste] [--guardar pasta]
Com --pedidos 0 a prova faz só a busca e não vai ao portal.
Sem --origens e sem --amostra, lê no ar pelo perfil agentes (só leitura): leitura.pagina e orgaos_do_cliente.listar na função
carga-mapa-compras-banco, e consulta.ler na contato-venda-banco. Com --guardar, grava os dois arquivos na pasta, para a próxima rodada
não ir ao ar.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
import unicodedata
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import psycopg  # noqa: E402

from contato import compra_parecida_na_captacao as busca  # noqa: E402
from contato import db  # noqa: E402
from contato import documentos_da_compra_leitor as leitor  # noqa: E402
from contato import fila_da_leitura_de_antemao as fila  # noqa: E402
from contato import leitura_de_antemao as antemao  # noqa: E402
from contato.compras_leitor import LeitorFalhou, Prazo  # noqa: E402
from contato.lambdas import compras_banco, falha, operacao  # noqa: E402

URL_TESTE = "postgresql://127.0.0.1:5499/contato_teste"
PERFIL, REGIAO = "agentes", "us-east-1"
FUNCAO_DO_PILOTO, FUNCAO_DA_CAPTACAO = "carga-mapa-compras-banco", "contato-venda-banco"
SO_LEITURA = ("leitura.pagina", "orgaos_do_cliente.listar", "consulta.ler")
COLUNAS = ("fonte", "chave_origem", "etapa", "cnpj_orgao", "orgao", "esfera", "uf", "municipio", "objeto", "valor_estimado", "valor_final",
           "cancelada", "publicada_em", "assinada_em", "chave_compra", "situacao")
PUBLICACOES_POR_OBJETO = 400
# Palavras que quase todo objeto de compra tem: ficam de fora das duas palavras que escolhem as publicações de cada objeto.
COMUNS = frozenset("aquisicao aquisicoes contratacao empresa especializada servico servicos prestacao fornecimento registro preco precos "
                   "material materiais municipio municipal secretaria atender atendimento necessidade necessidades eventual futura "
                   "conforme contagem prefeitura objeto presente termo referencia demanda demandas unidades diversos diversas".split())
HORA = "2026-12-21T10:00:00-03:00"
TEMPO_DA_NOITE_S = (8700, 14400)   # a etapa começa às 02:15 no pior caso (2 h 25 até as 04:40) e tem 4 horas de teto


def chamar(funcao: str, op: str, **argumentos):
    """Uma chamada de leitura a uma função do banco do ar, pelo aws da linha de comando e o perfil agentes."""
    assert op in SO_LEITURA, f"a prova so le no ar: {op}"
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as saida:
        caminho = saida.name
    try:
        r = subprocess.run(["aws", "lambda", "invoke", "--profile", PERFIL, "--region", REGIAO, "--function-name", funcao,
                            "--cli-binary-format", "raw-in-base64-out", "--cli-read-timeout", "60",
                            "--payload", json.dumps({"op": op, **argumentos}), caminho], capture_output=True, text=True, timeout=90, check=False)
        if r.returncode != 0:
            raise SystemExit(f"a leitura no ar falhou ({op}): {r.stderr.strip()[:200]}")
        resposta = json.loads(Path(caminho).read_text(encoding="utf-8") or "null")
    finally:
        os.unlink(caminho)
    if not isinstance(resposta, dict) or resposta.get("ok") is not True:
        raise SystemExit(f"a leitura no ar falhou ({op}): {str(resposta)[:200]}")
    return resposta["resultado"]


def origens_do_ar() -> dict:
    def tudo(conjunto: str) -> list[dict]:
        linhas, depois = [], None
        while True:
            pagina = chamar(FUNCAO_DO_PILOTO, "leitura.pagina", conjunto=conjunto, limite=500, **({} if depois is None else {"depois_de": depois}))
            linhas += pagina["linhas"]
            depois = pagina["proxima"]
            if depois is None:
                return linhas
    return {"compras": tudo("compras"), "itens": tudo("itens_do_plano"), "cnpjs": chamar(FUNCAO_DO_PILOTO, "orgaos_do_cliente.listar")["cnpjs"]}


def escolher(origens: dict, compras: int, linhas: int) -> list[dict]:
    """As compras de Contagem mais novas (uma por texto de objeto) e as primeiras linhas do plano com descrição de 20 caracteres ou mais."""
    incluidos = set(origens["cnpjs"])
    vistos: set[str] = set()
    escolhidos: list[dict] = []

    def entra(texto: str | None, origem: str, quantos: int) -> None:
        texto = fila.texto_da_busca(texto or "")
        if len(texto) >= 20 and fila.chave_do_objeto(texto) not in vistos and sum(o["origem"] == origem for o in escolhidos) < quantos:
            vistos.add(fila.chave_do_objeto(texto))
            escolhidos.append({"objeto": texto, "origem": origem})

    for c in sorted(origens["compras"], key=lambda c: str(c.get("publicada_em") or ""), reverse=True):
        if c.get("cnpj_orgao") in incluidos and (c.get("origem") or "contagem") == "contagem":
            entra(c.get("objeto"), "compra", compras)
    for i in sorted(origens["itens"], key=lambda i: (str(i.get("id_pca")), i.get("numero_item") or 0)):
        if i.get("cnpj_orgao") in incluidos and not i.get("retirado_em"):
            entra(i.get("descricao"), "linha_do_plano", linhas)
    return escolhidos


def objetos_distintos(origens: dict) -> int:
    incluidos = set(origens["cnpjs"])
    textos = [c.get("objeto") for c in origens["compras"] if c.get("cnpj_orgao") in incluidos and (c.get("origem") or "contagem") == "contagem"]
    textos += [i.get("descricao") for i in origens["itens"] if i.get("cnpj_orgao") in incluidos and not i.get("retirado_em")]
    return len({fila.chave_do_objeto(t) for t in textos if t and len(fila.texto_da_busca(t)) >= fila.TAMANHO_MINIMO})


def duas_palavras(objeto: str) -> list[str]:
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", objeto.lower()) if unicodedata.category(c) != "Mn")
    palavras = [p for p in re.findall(r"[a-z]{5,}", sem_acento) if p not in COMUNS]
    return list(dict.fromkeys(palavras))[:2]


def amostra_do_ar(objetos: list[dict]) -> list[list]:
    """Para cada objeto, até 400 publicações do ar que têm as duas primeiras palavras dele, achadas pelo índice de palavras (migração 0028)."""
    linhas: dict[tuple, list] = {}
    for o in objetos:
        palavras = duas_palavras(o["objeto"])
        if not palavras:
            continue
        sql = (f"SELECT {', '.join(COLUNAS)} FROM publicacao WHERE {busca.EXPRESSAO} @@ plainto_tsquery('portuguese', "
               f"normaliza_busca('{' '.join(palavras)}')) LIMIT {PUBLICACOES_POR_OBJETO}")
        for linha in chamar(FUNCAO_DA_CAPTACAO, "consulta.ler", sql=sql)["linhas"]:
            linhas[(linha[0], linha[1])] = linha
    return list(linhas.values())


class TextoEmMemoria:
    """As duas operações do contrato do texto de fora, enquanto a função do banco não as tem: guarda em memória, com as faixas da tabela."""

    def __init__(self) -> None:
        self.linhas: dict[tuple[str, int], dict] = {}

    def executar(self, op: str, a: dict) -> dict:
        if op == antemao.OP_QUAIS_TEM:
            tem: dict[str, dict] = {}
            for (chave, numero) in sorted(self.linhas):
                if chave in a["chaves"]:
                    tem.setdefault(chave, {"origem": "noite", "sequenciais": []})["sequenciais"].append(numero)
            return {"tem": tem}
        if not (re.fullmatch(r"[0-9]{14}-[12]-[0-9]{6}/[0-9]{4}", a["chave_compra"]) and 1 <= a["sequencial_documento"] <= 9999
                and 200 <= len(a["texto"]) <= 2_000_000 and 1 <= a["paginas"] <= 5000 and 1 <= a["bytes_do_arquivo"] <= 104857600):
            raise ValueError("fora das faixas da tabela texto_da_compra_de_fora")
        self.linhas[(a["chave_compra"], a["sequencial_documento"])] = a
        return {"gravou": True, "motivo": None}


def funcao_do_banco(con: db.Conexao, textos: TextoEmMemoria):
    """A função do banco do piloto sobre o esquema local, com a mesma recusa que a Lambda dá."""
    no_banco = antemao.OP_QUAIS_TEM in compras_banco.OPERACOES

    def pedir(op: str, argumentos: dict):
        argumentos = json.loads(json.dumps(argumentos))
        if op.startswith("texto_de_fora.") and not no_banco:
            return textos.executar(op, argumentos)
        try:
            nome, resto = operacao({"op": op, **argumentos}, compras_banco.OPERACOES)
            return json.loads(json.dumps(compras_banco.executar(con, nome, resto)))
        except Exception as erro:  # noqa: BLE001 - como o handler da função
            raise LeitorFalhou(f"a funcao do banco do piloto recusou {op}: {falha(op, erro)['erro'][:300]}") from None
    return pedir, no_banco


class PrazoComTeto(Prazo):
    """O prazo da prova: além do tempo, para quando o portal já recebeu o teto de pedidos."""

    def __init__(self, segundos: float, portal: "Portal") -> None:
        super().__init__(segundos)
        self._portal = portal

    def cabe(self, margem_s: float) -> bool:
        return self._portal.pedidos < self._portal.teto and super().cabe(margem_s)


class Portal:
    """O portal de verdade, pela mesma função do robô, contando os pedidos."""

    def __init__(self, teto: int) -> None:
        self.teto, self.pedidos, self.codigos = teto, 0, []

    def __call__(self, url: str, maximo: int):
        if self.pedidos >= self.teto:
            raise RuntimeError("o teto de pedidos da prova acabou")
        self.pedidos += 1
        codigo, corpo, grande = leitor.buscar_do_portal(url, maximo)
        self.codigos.append(codigo)
        return codigo, corpo, grande


def montar_a_captacao(con: db.Conexao, amostra: list[list]) -> int:
    with db.escrever(con):
        for linha in amostra:
            l = dict(zip(COLUNAS, linha))
            con.execute(f"INSERT INTO publicacao ({', '.join(COLUNAS)}, lido_em, atualizado_em) VALUES ({', '.join(['%s'] * len(COLUNAS))}, %s, %s) "
                        "ON CONFLICT DO NOTHING", (*[l[c] for c in COLUNAS], HORA, HORA))
    return int(con.execute("SELECT count(*) AS n FROM publicacao").fetchone()["n"])


def montar_o_piloto(con: db.Conexao, origens: dict, escolhidos: list[dict]) -> None:
    """Os órgãos da lista do cliente e só os objetos escolhidos: uma compra por objeto de compra e uma linha do plano por descrição."""
    cnpj = sorted(origens["cnpjs"])[0]
    plano = f"{cnpj}-0-000001/2026"
    with db.escrever(con):
        for incluido in origens["cnpjs"]:
            con.execute("INSERT INTO orgao_do_cliente (cnpj, nome, situacao, motivo, origem, decidido_em) VALUES (%s, 'orgao da prova', 'incluido', "
                        "'prova da leitura de antemao', 'pessoa', '2026-12-21') ON CONFLICT (cnpj) DO UPDATE SET situacao = 'incluido'", (incluido,))
        con.execute("INSERT INTO plano_anual_de_contratacoes (id_pca, cnpj_orgao, ano, total_de_itens, valor_total, lido_em, conferido_em) "
                    "VALUES (%s, %s, 2026, 0, 0, %s, %s) ON CONFLICT DO NOTHING", (plano, cnpj, HORA, HORA))
        for n, o in enumerate(escolhidos, 1):
            if o["origem"] == "compra":
                con.execute("INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, ano_da_compra, numero_da_compra, objeto, lido_em, "
                            "atualizado_em) VALUES (%s, %s, 2026, %s, %s, %s, %s)", (f"{cnpj}-1-{900000 + n:06d}/2026", cnpj, f"prova {n}", o["objeto"], HORA, HORA))
            else:
                con.execute("INSERT INTO item_do_plano_anual (id_pca, numero_item, cnpj_orgao, ano, descricao, lido_em) VALUES (%s, %s, %s, 2026, %s, %s)",
                            (plano, n, cnpj, o["objeto"], HORA))


def noites(compras: int, segundos_por_compra: float) -> list[int]:
    return [math.ceil(compras * segundos_por_compra / tempo) for tempo in TEMPO_DA_NOITE_S]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--origens")
    p.add_argument("--amostra")
    p.add_argument("--guardar")
    p.add_argument("--compras", type=int, default=6)
    p.add_argument("--linhas", type=int, default=2)
    p.add_argument("--pedidos", type=int, default=25)
    p.add_argument("--banco", default=os.environ.get("CONTATO_TESTE_BANCO_URL") or URL_TESTE)
    a = p.parse_args(argv)
    if not 0 <= a.pedidos <= 25:
        raise SystemExit("--pedidos vai de 0 (so a busca, sem ir ao portal) a 25: a prova nao passa de 25 pedidos ao portal")
    origens = json.loads(Path(a.origens).read_text(encoding="utf-8")) if a.origens else origens_do_ar()
    if isinstance(origens.get("orgaos"), dict):   # o arquivo com a resposta inteira da função
        origens["cnpjs"] = origens["orgaos"].get("resultado", origens["orgaos"])["cnpjs"]
    escolhidos = escolher(origens, a.compras, a.linhas)
    amostra = json.loads(Path(a.amostra).read_text(encoding="utf-8")) if a.amostra else amostra_do_ar(escolhidos)
    if a.guardar:
        pasta = Path(a.guardar)
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / "origens.json").write_text(json.dumps({k: origens[k] for k in ("compras", "itens", "cnpjs")}, ensure_ascii=False), encoding="utf-8")
        (pasta / "amostra.json").write_text(json.dumps(amostra, ensure_ascii=False), encoding="utf-8")

    admin = psycopg.connect(a.banco, autocommit=True)
    esquemas = [f"prova_antemao_{nome}_{uuid.uuid4().hex[:8]}" for nome in ("captacao", "piloto")]
    relatorio: dict = {"objetos": len(escolhidos), "objetos_distintos_no_piloto": objetos_distintos(origens)}
    try:
        for esquema in esquemas:
            admin.execute(f"CREATE SCHEMA {esquema}")
        separador = "&" if "?" in a.banco else "?"
        captacao = db.conectar("venda", f"{a.banco}{separador}options=-c%20search_path%3D{esquemas[0]}")
        piloto = db.conectar("compras", f"{a.banco}{separador}options=-c%20search_path%3D{esquemas[1]}", pasta_migracoes=compras_banco.PASTA)
        relatorio["publicacoes_na_captacao_local"] = montar_a_captacao(captacao, amostra)
        montar_o_piloto(piloto, origens, escolhidos)
        textos = TextoEmMemoria()
        pedir, no_banco = funcao_do_banco(piloto, textos)
        relatorio["texto_de_fora"] = "no banco" if no_banco else "em memoria (o PR 234 ainda nao entrou)"
        tempos_da_busca: list[float] = []

        def parecidas(objeto: str, por_grupo: int) -> list:
            inicio = time.perf_counter()
            try:
                return busca.buscar(captacao, objeto=objeto, limite=por_grupo)["compras"]
            except (busca.EntradaInvalida, busca.BuscaMuitoLonga) as erro:
                raise antemao.ObjetoRecusado(str(erro)) from None
            finally:
                tempos_da_busca.append(time.perf_counter() - inicio)

        cfg = antemao.configuracao(None)
        relatorio["busca"] = antemao.buscar_as_parecidas(pedir, parecidas, Prazo(cfg["tempo_da_busca_s"]), cfg)
        relatorio["busca"]["segundos_por_objeto"] = round(sum(tempos_da_busca) / max(1, len(tempos_da_busca)), 3)
        portal = Portal(a.pedidos)
        inicio = time.monotonic()
        relatorio["leitura"] = antemao.ler(pedir, PrazoComTeto(3600, portal), cfg, buscar=portal)
        relatorio["leitura"]["segundos_da_etapa"] = round(time.monotonic() - inicio, 1)
        relatorio["codigos_do_portal"] = {str(c): portal.codigos.count(c) for c in sorted(set(portal.codigos))}
        relatorio["compras"] = [
            {k: (round(l[k], 1) if k == "segundos" and l[k] is not None else l[k]) for k in (
                "chave_compra", "melhor_posicao", "situacao", "pedidos_ao_portal", "arquivos_na_lista", "arquivos_escolhidos",
                "arquivos_com_texto", "arquivos_de_imagem", "paginas_de_imagem", "bytes_baixados", "segundos", "motivo")}
            for l in piloto.execute("SELECT * FROM compra_de_fora_a_ler WHERE tentativas > 0 ORDER BY tentada_em, chave_compra").fetchall()]
        relatorio["textos"] = [{"chave_compra": chave, "arquivo": numero, "caracteres": len(l["texto"]), "paginas": l["paginas"], "bytes": l["bytes_do_arquivo"]}
                               for (chave, numero), l in sorted(textos.linhas.items())]
        relatorio["contagem"] = pedir("leitura_de_antemao.contar", {})
        tentadas = [c for c in relatorio["compras"] if c["segundos"] is not None]
        if tentadas:
            total = sum(c["segundos"] for c in tentadas)
            por_compra = total / len(tentadas)
            com_texto = relatorio["leitura"]["textos_gravados"] + relatorio["leitura"]["textos_iguais"]
            teto_3, teto_15 = relatorio["objetos_distintos_no_piloto"] * cfg["primeiras"], relatorio["objetos_distintos_no_piloto"] * cfg["total"]
            relatorio["medida"] = {
                "compras_tentadas": len(tentadas), "segundos_por_compra": round(por_compra, 1),
                "segundos_da_mais_rapida_e_da_mais_lenta": [min(c["segundos"] for c in tentadas), max(c["segundos"] for c in tentadas)],
                "pedidos_ao_portal": portal.pedidos, "segundos_por_pedido_ao_portal": round(total / max(1, portal.pedidos), 1),
                "arquivos_com_texto": com_texto, "segundos_por_arquivo_com_texto": round(total / com_texto, 1) if com_texto else None,
                "caracteres_gravados": sum(t["caracteres"] for t in relatorio["textos"]), "paginas_gravadas": sum(t["paginas"] for t in relatorio["textos"]),
                "teto_da_fila_das_3": teto_3, "teto_da_fila_das_15": teto_15,
                "noites_para_as_3_pior_e_melhor_caso": noites(teto_3, por_compra), "noites_para_as_15_pior_e_melhor_caso": noites(teto_15, por_compra)}
        captacao.close()
        piloto.close()
    finally:
        for esquema in esquemas:
            admin.execute(f"DROP SCHEMA IF EXISTS {esquema} CASCADE")
        admin.close()
    print(json.dumps(relatorio, ensure_ascii=False, indent=1, default=str))
    return 1 if (relatorio.get("leitura") or {}).get("parou_por") == "recusa" else 0


if __name__ == "__main__":
    sys.exit(main())
