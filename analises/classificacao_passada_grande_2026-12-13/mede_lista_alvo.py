"""Mede, só lendo o banco da nuvem, como fica a lista alvo com a leitura grande gravada e os termos largos no catálogo
(13/12/2026).

Entrada: o banco da nuvem, lido pela operação consulta.ler da função contato-venda-banco com o perfil agentes (só
leitura, 10 segundos por pedido), o arquivo da carga (contato/dados/classificacao_da_passada_grande_2026-12-12.jsonl)
e o catálogo instancias/produtos.toml desta sala. Nada é gravado no banco.

O que acontece: a consulta.ler aceita até 20 mil caracteres e 500 linhas por pedido, então as respostas do arquivo não
cabem numa consulta. O programa baixa, em páginas, cada contrato e compra achados por termo (o CNPJ do órgão, o
produto, o termo, a chave e a ordem do documento, calculada no banco pelas expressões de contato/situacao.py) e, em
lotes de 300 chaves, o órgão e os produtos já achados de cada contrato do arquivo. A regra do contrato ainda não lido
(13/12/2026) é refeita aqui, linha por linha, igual à consulta da situação, em dois cenários.
1- "so_a_regra_do_nao_lido": a tabela da classificação como está hoje na nuvem (vazia), sem termo novo.
2- "com_termos_largos_e_carga": as respostas do arquivo entram como se já estivessem na tabela, pelas linhas cujo termo
   acha contrato no catálogo desta sala (o termo nao_entra fica de fora, porque a situação do órgão não lê a resposta
   dele). O contrato do arquivo que ainda não tem produto achado no banco entra como se o recálculo dos termos já
   tivesse rodado, com um termo por contrato e produto.
O que a medida não vê: o contrato fora do período da leitura grande (10/12/2025 a 09/12/2026) que os termos novos vão
achar depois do recálculo. Ele é suspeito sem resposta e fica para a leitura diária, então o número de pares sem
resposta é um piso.

O primeiro cenário tem de dar os mesmos números da consulta da situação com a tabela vazia, e serve de conferência.

Saída: na tela, em JSON, por cenário: linhas de órgão e produto e órgãos em cada situação, com contrato em dúvida lida,
com contrato ainda não lido, e os pares de contrato e produto com e sem resposta. Nenhum nome de órgão sai do banco.

    ~/.venvs/contato/bin/python analises/classificacao_passada_grande_2026-12-13/mede_lista_alvo.py
"""
from __future__ import annotations

import datetime as dt
import json
import subprocess
import sys
import tempfile
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from contato import classificacao_do_contrato as tabela  # noqa: E402
from contato import marca, situacao  # noqa: E402

FUNCAO, PERFIL, REGIAO = "contato-venda-banco", "agentes", "us-east-1"
PAGINA, LOTE_DE_CHAVES = 500, 300
TERMOS_NOVOS_NA_COMPRA = r"\m(whatsapp|multicanal|transcri[cç][aã]o|ouvidoria digital|agentes de ia)\M"


def le(sql: str) -> dict:
    with tempfile.TemporaryDirectory() as pasta:
        pedido, resposta = Path(pasta) / "pedido.json", Path(pasta) / "resposta.json"
        pedido.write_text(json.dumps({"op": "consulta.ler", "sql": sql}), encoding="utf-8")
        r = subprocess.run(["aws", "lambda", "invoke", "--profile", PERFIL, "--region", REGIAO, "--function-name", FUNCAO,
                            "--cli-binary-format", "raw-in-base64-out", "--cli-read-timeout", "40",
                            "--payload", f"file://{pedido}", str(resposta)],
                           check=False, capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            return {"ok": False, "erro": (r.stderr or r.stdout)[-300:]}
        corpo = json.loads(resposta.read_text(encoding="utf-8"))
    if not corpo.get("ok"):
        return {"ok": False, "erro": json.dumps(corpo, ensure_ascii=False)[:500]}
    resultado = corpo["resultado"]
    return {"ok": True, "linhas": [dict(zip(resultado["colunas"], valores)) for valores in resultado["linhas"]]}


def _texto(valor: str) -> str:
    return "'" + valor.replace("'", "''") + "'"


def _valores(agora: dt.datetime) -> dict:
    hoje, pares = agora.date(), situacao.pares_vendidos()
    return {"hoje": f"'{hoje.isoformat()}'", "agora": f"'{agora.isoformat(timespec='seconds')}'",
            "vence_ate": f"'{(hoje + dt.timedelta(days=situacao.DIAS_PARA_VENCER)).isoformat()}'",
            "produtos": "ARRAY[" + ", ".join(_texto(produto) for produto, _ in pares) + "]",
            "tipos": "ARRAY[" + ", ".join(_texto(tipo) for _, tipo in pares) + "]"}


_COLUNAS = (f"{{dono}}.cnpj AS o, m.produto AS pr, m.termo AS t, p.fonte AS f, p.chave_origem AS k, p.etapa AS e, "
            f"{situacao._ORDEM_DO_DOCUMENTO} AS doc, "
            f"(m.evidencia IN ({situacao._entre_aspas(situacao.EVIDENCIAS_DE_PRIORIDADE_BAIXA)})) AS bx")
_ACHADOS = f"""WITH {situacao._PAR}
SELECT {_COLUNAS.format(dono="a")} {situacao._MARCADA}
  JOIN par ON par.produto = m.produto AND par.tipo_de_orgao = a.tipo WHERE p.etapa IN ('contrato', 'compra')
UNION ALL
SELECT {_COLUNAS.format(dono="prefeitura")} {situacao._MARCADA}
  JOIN orgao prefeitura ON prefeitura.ibge = a.ibge AND prefeitura.tipo = 'prefeitura' AND prefeitura.cnpj <> a.cnpj
  JOIN par ON par.produto = m.produto AND par.tipo_de_orgao = 'prefeitura'
  WHERE p.etapa IN ('contrato', 'compra') AND {situacao._CONTA_PARA_A_PREFEITURA}
ORDER BY 1, 2, 5, 3, 4 LIMIT {PAGINA} OFFSET %(desde)s"""
_DO_ARQUIVO = f"""SELECT p.chave_origem AS k, a.cnpj AS o, a.tipo AS tp, p.etapa AS e, {situacao._ORDEM_DO_DOCUMENTO} AS doc,
  prefeitura.cnpj AS po,
  (SELECT string_agg(m.produto || '=' || m.termo, '|') FROM contrato_potencial m
    WHERE m.fonte = p.fonte AND m.chave_origem = p.chave_origem) AS ja
FROM publicacao p JOIN orgao a ON a.cnpj = p.cnpj_orgao
LEFT JOIN orgao prefeitura ON prefeitura.ibge = a.ibge AND prefeitura.tipo = 'prefeitura' AND prefeitura.cnpj <> a.cnpj
  AND {situacao._CONTA_PARA_A_PREFEITURA}
WHERE p.fonte = 'pncp' AND p.chave_origem = ANY(string_to_array(%(chaves)s, ','))"""
_TODOS_OS_PARES = ("SELECT COUNT(*) AS pares FROM contrato_potencial m JOIN publicacao p ON p.fonte = m.fonte "
                   "AND p.chave_origem = m.chave_origem WHERE p.etapa = 'contrato'")
ORDENS_DA_DUVIDA = {ordem for ordem, nome in situacao._COM_EVIDENCIA.items()
                    if nome in situacao.SITUACOES_QUE_O_CONTRATO_EM_DUVIDA_DEFINE}


def baixa(agora: dt.datetime, chaves: list[str]) -> tuple[list[dict], list[dict], int]:
    valores, achados, desde = _valores(agora), [], 0
    while True:
        resposta = le(_ACHADOS % {**valores, "desde": desde})
        if not resposta["ok"]:
            raise SystemExit(f"a leitura dos achados falhou na linha {desde}: {resposta['erro']}")
        achados += resposta["linhas"]
        if len(resposta["linhas"]) < PAGINA:
            break
        desde += PAGINA
    do_arquivo = []
    for inicio in range(0, len(chaves), LOTE_DE_CHAVES):
        resposta = le(_DO_ARQUIVO % {**valores, "chaves": _texto(",".join(chaves[inicio:inicio + LOTE_DE_CHAVES]))})
        if not resposta["ok"] or len(resposta["linhas"]) >= PAGINA:
            raise SystemExit(f"a leitura dos contratos do arquivo falhou no lote {inicio}: {resposta.get('erro', 'lote cheio')}")
        do_arquivo += resposta["linhas"]
    pares = le(_TODOS_OS_PARES)
    if not pares["ok"]:
        raise SystemExit(f"a contagem dos pares falhou: {pares['erro']}")
    return achados, do_arquivo, int(pares["linhas"][0]["pares"])


def acrescentados(do_arquivo: list[dict], lidas: dict) -> list[dict]:
    """Os contratos do arquivo que ainda não têm o produto achado no banco, como o recálculo dos termos os acharia: um
    termo por contrato e produto, para o órgão que assinou e para a prefeitura quando quem assina é fundo ou secretaria."""
    vendidos, novos, vistos = set(situacao.pares_vendidos()), [], set()
    por_chave: dict[str, list[tuple[str, str]]] = {}
    for (chave, produto, termo) in sorted(lidas):
        por_chave.setdefault(chave, []).append((produto, termo))
    for linha in do_arquivo:
        ja = {par.split("=", 1)[0] for par in (linha["ja"] or "").split("|") if par}
        escolhido: dict[str, str] = {}
        for produto, termo in por_chave.get(linha["k"], []):
            if produto not in ja:
                escolhido.setdefault(produto, termo)
        for produto, termo in escolhido.items():
            for dono, tipo in ((linha["o"], linha["tp"]), (linha["po"], "prefeitura")):
                if dono and (produto, tipo) in vendidos and (dono, produto, linha["k"]) not in vistos:
                    vistos.add((dono, produto, linha["k"]))
                    novos.append({"o": dono, "pr": produto, "t": termo, "f": "pncp", "k": linha["k"], "e": linha["e"],
                                  "doc": linha["doc"], "bx": False})
    return novos


def calcula(achados: list[dict], lidas: dict) -> dict:
    """A regra de contato/situacao.py refeita linha por linha: o contrato sem resposta ou com resposta em dúvida é
    dúvida e só conta pelos filtros de data, o lido como fora sai, e o lido como módulo ou serviço é prioridade baixa."""
    linhas: dict[tuple[str, str], dict] = {}
    for achado in achados:
        contrato, doc = achado["e"] == "contrato", achado["doc"]
        lida = lidas.get((achado["k"], achado["pr"], achado["t"])) if achado["f"] == "pncp" else None
        duvida_lida = contrato and lida is not None and lida["em_duvida"] == 1
        nao_lido = contrato and lida is None
        lido = contrato and lida is not None and lida["em_duvida"] == 0
        em_duvida = duvida_lida or nao_lido
        fora = lido and lida["classificacao"] in situacao.CLASSIFICACOES_QUE_NAO_CONTAM
        de_baixa = not em_duvida and ((lido and lida["classificacao"] in situacao.CLASSIFICACOES_DE_PRIORIDADE_BAIXA)
                                      or (contrato and achado["bx"]))
        if fora or (de_baixa and doc == 4):
            continue
        linha = linhas.setdefault((achado["o"], achado["pr"]), {"ordem": None, "duvida_lida": 0, "nao_lido": 0})
        if doc is not None and ((not em_duvida and not de_baixa) or (em_duvida and doc in ORDENS_DA_DUVIDA)):
            linha["ordem"] = doc if linha["ordem"] is None else min(linha["ordem"], doc)
        linha["duvida_lida"] += duvida_lida
        linha["nao_lido"] += nao_lido

    def conta(filtro) -> dict:
        escolhidas = [par for par, linha in linhas.items() if filtro(linha)]
        return {"linhas_de_orgao_e_produto": len(escolhidas), "orgaos": len({orgao for orgao, _ in escolhidas})}

    nome = {**situacao._COM_EVIDENCIA, None: "sem_situacao_pela_evidencia"}
    saida = {f"situacao_{nome[ordem]}": conta(lambda linha, ordem=ordem: linha["ordem"] == ordem)
             for ordem in sorted({linha["ordem"] for linha in linhas.values()}, key=lambda o: (o is None, o))}
    saida["com_contrato_em_duvida_lida"] = conta(lambda linha: linha["duvida_lida"] > 0)
    saida["com_contrato_ainda_nao_lido"] = conta(lambda linha: linha["nao_lido"] > 0)
    saida["so_duvida_lida_sem_situacao"] = conta(lambda linha: linha["ordem"] is None and linha["duvida_lida"] > 0)
    saida["so_nao_lido_sem_situacao"] = conta(lambda linha: linha["ordem"] is None and linha["nao_lido"] > 0)
    saida["orgaos_com_alguma_linha"] = len({orgao for orgao, _ in linhas})
    return saida


def main() -> None:
    agora = dt.datetime.now(ZoneInfo("America/Sao_Paulo"))
    nao_entra = {(termo.produto, termo.termo) for termo in marca.termos() if termo.veredito == "nao_entra"}
    todas = tabela.linhas_da_passada_grande()
    lidas = {(linha["chave_origem"], linha["produto"], linha["termo"]): linha for linha in todas
             if (linha["produto"], linha["termo"]) not in nao_entra}
    achados, do_arquivo, pares_hoje = baixa(agora, sorted({chave for chave, _, _ in lidas}))
    novos = acrescentados(do_arquivo, lidas)
    com_resposta_hoje = sum(1 for linha in do_arquivo for par in (linha["ja"] or "").split("|") if par
                            and (linha["k"], *par.split("=", 1)) in lidas)
    contratos_no_banco = {linha["k"] for linha in do_arquivo}
    pares_novos = {(novo["k"], novo["pr"]) for novo in novos}
    compras = le("SELECT COUNT(*) AS compras_abertas_com_termo_largo_novo, COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM "
                 "contrato_potencial m WHERE m.fonte = p.fonte AND m.chave_origem = p.chave_origem)) AS ja_achadas_hoje "
                 f"FROM publicacao p WHERE p.etapa = 'compra' AND p.encerra_em > '{agora.isoformat(timespec='seconds')}' "
                 f"AND p.objeto ~* '{TERMOS_NOVOS_NA_COMPRA}'")
    print(json.dumps({
        "agora": agora.isoformat(timespec="seconds"), "respostas_do_arquivo": len(todas),
        "respostas_de_termo_que_acha_contrato": len(lidas), "respostas_de_termo_nao_entra": len(todas) - len(lidas),
        "em_duvida_entre_as_de_termo_que_acha_contrato": sum(linha["em_duvida"] for linha in lidas.values()),
        "contratos_do_arquivo_com_orgao_no_banco": len(contratos_no_banco),
        "achados_baixados": len(achados),
        "so_a_regra_do_nao_lido": calcula(achados, {}),
        "com_termos_largos_e_carga": calcula(achados + novos, lidas),
        "pares_de_contrato_e_produto": {
            "achados_hoje_no_banco": pares_hoje, "com_resposta_pelo_mesmo_termo": com_resposta_hoje,
            "que_os_termos_largos_acrescentam_com_resposta": len(pares_novos),
            "sem_resposta_para_a_leitura_diaria": pares_hoje - com_resposta_hoje},
        "compras_abertas": compras["linhas"] if compras["ok"] else compras}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
