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


# Os dez termos que deixaram de ser nao_entra no catálogo em 13/12/2026. A medida sai duas vezes: sem a resposta deles
# (a lista alvo antes da troca) e com a resposta deles (depois da troca).
DEZ_TERMOS = {("assistente_servidor", "inteligência artificial"), ("treino_ia", "inteligência artificial"),
              ("protocolo", "protocolo digital"), ("rpps", "gestão previdenciária"),
              ("participacao", "participação popular"), ("ouvidoria", "pesquisa de satisfação"),
              ("contribuinte", "atendimento ao contribuinte"), ("ata_legislativa", "taquigrafia"),
              ("automacao", "automação de tarefas"), ("redes", "monitoramento de mídias sociais")}


def _escolhe(produto: str, candidatos: set[str], catalogo: dict) -> str | None:
    """O termo que a busca guardaria para o contrato e o produto, pela regra de contato.marca.casar: o primeiro na
    ordem do catálogo, e um termo de evidência específica troca o que não é."""
    escolhido = None
    for (do_termo, termo), dados in catalogo.items():
        if do_termo != produto or termo not in candidatos or dados.veredito == "nao_entra":
            continue
        if escolhido is None or (catalogo[(produto, escolhido)].evidencia != marca.ESPECIFICO
                                 and dados.evidencia == marca.ESPECIFICO):
            escolhido = termo
    return escolhido


def _baixa(produto: str, termo: str, catalogo: dict) -> bool:
    return catalogo[(produto, termo)].evidencia in situacao.EVIDENCIAS_DE_PRIORIDADE_BAIXA


def _termos_lidos(lidas: dict) -> dict[tuple[str, str], set[str]]:
    por_par: dict[tuple[str, str], set[str]] = {}
    for (chave, produto, termo) in lidas:
        por_par.setdefault((chave, produto), set()).add(termo)
    return por_par


def com_o_termo_de_agora(achados: list[dict], lidas: dict, catalogo: dict) -> list[dict]:
    """Os achados do banco com o termo que a busca refeita guardaria: o termo de hoje ou um termo lido do arquivo que
    passa na frente dele pela regra do catálogo."""
    do_contrato, saida = _termos_lidos(lidas), []
    for achado in achados:
        outros = do_contrato.get((achado["k"], achado["pr"]), set()) if achado["f"] == "pncp" else set()
        escolhido = _escolhe(achado["pr"], {achado["t"]} | outros, catalogo) if outros else None
        if escolhido is None or escolhido == achado["t"]:
            saida.append(achado)
        else:
            saida.append({**achado, "t": escolhido, "bx": _baixa(achado["pr"], escolhido, catalogo)})
    return saida


def pares_com_resposta(do_arquivo: list[dict], lidas: dict, catalogo: dict) -> int:
    """Quantos pares de contrato e produto achados hoje no banco têm resposta pelo termo que a busca refeita guardaria."""
    do_contrato, total = _termos_lidos(lidas), 0
    for linha in do_arquivo:
        for par in (linha["ja"] or "").split("|"):
            if par:
                produto, termo = par.split("=", 1)
                outros = do_contrato.get((linha["k"], produto), set())
                escolhido = (_escolhe(produto, {termo} | outros, catalogo) if outros else None) or termo
                total += (linha["k"], produto, escolhido) in lidas
    return total


def acrescentados(do_arquivo: list[dict], lidas: dict, catalogo: dict) -> list[dict]:
    """Os contratos do arquivo que ainda não têm o produto achado no banco, como a busca refeita os acharia: um termo
    por contrato e produto, para o órgão que assinou e para a prefeitura quando quem assina é fundo ou secretaria."""
    vendidos, novos, vistos = set(situacao.pares_vendidos()), [], set()
    do_contrato = _termos_lidos(lidas)
    for linha in do_arquivo:
        ja = {par.split("=", 1)[0] for par in (linha["ja"] or "").split("|") if par}
        for (chave, produto), candidatos in ((par, do_contrato[par]) for par in do_contrato if par[0] == linha["k"]):
            termo = None if produto in ja else _escolhe(produto, candidatos, catalogo)
            if termo is None:
                continue
            for dono, tipo in ((linha["o"], linha["tp"]), (linha["po"], "prefeitura")):
                if dono and (produto, tipo) in vendidos and (dono, produto, chave) not in vistos:
                    vistos.add((dono, produto, chave))
                    novos.append({"o": dono, "pr": produto, "t": termo, "f": "pncp", "k": chave, "e": linha["e"],
                                  "doc": linha["doc"], "bx": _baixa(produto, termo, catalogo)})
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
    catalogo = {(termo.produto, termo.termo): termo for termo in marca.termos()}
    nao_entra = {par for par, termo in catalogo.items() if termo.veredito == "nao_entra"}
    todas = tabela.linhas_da_passada_grande()

    def lidas_sem(fora: set) -> dict:
        return {(linha["chave_origem"], linha["produto"], linha["termo"]): linha for linha in todas
                if (linha["produto"], linha["termo"]) not in fora}

    lidas, lidas_sem_os_dez = lidas_sem(nao_entra), lidas_sem(nao_entra | DEZ_TERMOS)
    achados, do_arquivo, pares_hoje = baixa(agora, sorted({chave for chave, _, _ in lidas}))

    def cenario(respostas: dict) -> dict:
        novos = acrescentados(do_arquivo, respostas, catalogo)
        com_resposta = pares_com_resposta(do_arquivo, respostas, catalogo)
        return {"respostas_de_termo_que_acha_contrato": len(respostas),
                "em_duvida_entre_elas": sum(linha["em_duvida"] for linha in respostas.values()),
                "lista_alvo": calcula(com_o_termo_de_agora(achados, respostas, catalogo) + novos, respostas),
                "pares_de_contrato_e_produto": {
                    "achados_hoje_no_banco": pares_hoje, "com_resposta_pelo_termo_que_a_busca_guarda": com_resposta,
                    "que_os_termos_acrescentam_com_resposta": len({(novo["k"], novo["pr"]) for novo in novos}),
                    "sem_resposta_para_a_leitura_diaria": pares_hoje - com_resposta}}

    dez: dict[str, dict] = {}
    for linha in todas:
        if (linha["produto"], linha["termo"]) in DEZ_TERMOS:
            conta = dez.setdefault(f"{linha['produto']} | {linha['termo']}", {
                "respostas": 0, "produto_nosso": 0, "modulo": 0, "servico_de_pessoas": 0, "fora": 0, "em_duvida": 0})
            conta["respostas"] += 1
            conta[linha["classificacao"]] += 1
            conta["em_duvida"] += linha["em_duvida"]
    compras = le("SELECT COUNT(*) AS compras_abertas_com_termo_largo_novo, COUNT(*) FILTER (WHERE EXISTS (SELECT 1 FROM "
                 "contrato_potencial m WHERE m.fonte = p.fonte AND m.chave_origem = p.chave_origem)) AS ja_achadas_hoje "
                 f"FROM publicacao p WHERE p.etapa = 'compra' AND p.encerra_em > '{agora.isoformat(timespec='seconds')}' "
                 f"AND p.objeto ~* '{TERMOS_NOVOS_NA_COMPRA}'")
    print(json.dumps({
        "agora": agora.isoformat(timespec="seconds"), "respostas_do_arquivo": len(todas),
        "termos_nao_entra_no_catalogo_de_agora": len(nao_entra),
        "contratos_do_arquivo_com_orgao_no_banco": len({linha["k"] for linha in do_arquivo}),
        "achados_baixados": len(achados),
        "so_a_regra_do_nao_lido": calcula(achados, {}),
        "sem_os_dez_termos": cenario(lidas_sem_os_dez),
        "com_o_catalogo_de_agora": cenario(lidas),
        "os_dez_termos": dict(sorted(dez.items())),
        "compras_abertas": compras["linhas"] if compras["ok"] else compras}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
