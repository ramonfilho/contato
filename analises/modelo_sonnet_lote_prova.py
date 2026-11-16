"""A primeira chamada real do Sonnet e do lote pelo gateway (contato/modelo.py), com a linha de runs lida de volta.

    ~/.venvs/contato/bin/python analises/modelo_sonnet_lote_prova.py <pasta de estado fora do repositório>

Entrada: a instância venda, um texto de teste neutro (sem pessoa, sem órgão real, sem preço) e a pasta de estado.
O que acontece, em dois passos, cada um feito uma vez só (o estado fica em <pasta>/estado.json):
1- sonnet: modelo.chamar("venda", "escrever_resposta", texto), a chamada normal ao Sonnet, sem nova tentativa
   automática. A linha de runs é lida de volta e conferida: tokens, modelo, lote 0 e o custo refeito à mão pela
   tabela de precos_modelo.json. Custo acima de US$ 0,10 para a prova antes do lote.
2- lote: modelo.chamar("venda", "escrever_abordagem", {"t1": texto}) submete o lote, e modelo.coletar_lote pergunta a
   cada 20 segundos se ele terminou. A espera total é de no máximo 30 minutos, contados da submissão. Cada execução
   espera no máximo 8 minutos e grava o lote_id, então rodar de novo continua a mesma espera sem submeter outro lote.
   O coletar_lote grava o custo uma vez só, quando o lote termina, e a linha é conferida como a do Sonnet, com o
   desconto do lote.
Saída: uma linha de JSON por passo, com o texto devolvido, os tokens, o custo e a linha de runs. A chave da Anthropic e a
URL do banco ficam dentro do Python (config.segredo e db.conectar) e nunca são impressas.
Códigos de saída: 0 tudo conferido, 1 conferência falhou ou custo acima do limite, 2 lote ainda rodando (rodar de novo),
3 lote passou de 30 minutos sem terminar (o lote_id fica no estado e no relatório, e nada é cancelado).
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))
from contato import config, db, modelo  # noqa: E402
from contato import registro as registro_runs  # noqa: E402

INSTANCIA = "venda"
LIMITE_POR_CHAMADA_USD = 0.10
ESPERA_TOTAL_S = 30 * 60
ESPERA_POR_EXECUCAO_S = 8 * 60
INTERVALO_S = 20

TEXTO_SONNET = (
    "Mensagem de teste do gateway, sem destinatário real. Um servidor de uma prefeitura fictícia escreveu: "
    "\"Recebi a apresentação. Vocês têm um material curto explicando como funciona a implantação?\" "
    "Escreva a resposta da Bring Data em português, com no máximo três frases, sem prometer prazo nem preço."
)
TEXTO_LOTE = (
    "Mensagem de teste do gateway, sem destinatário real. Escreva, em português e com no máximo três frases, uma "
    "primeira mensagem curta para a secretaria de administração de um município fictício, apresentando um "
    "atendimento automático ao cidadão. Não use nome de pessoa, preço nem prazo."
)


def _ler_estado(pasta: Path) -> dict:
    caminho = pasta / "estado.json"
    return json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else {}


def _gravar_estado(pasta: Path, estado: dict) -> None:
    (pasta / "estado.json").write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")


def custo_a_mao(nome_modelo: str, uso: modelo.Uso, *, lote: bool) -> float:
    """O custo refeito pela tabela de preços, sem passar por modelo.custo_usd, para a conferência ser independente."""
    tabela = modelo.carregar_precos()
    faixa = tabela["modelos"][nome_modelo]["faixas"][0]
    fator = tabela["multiplicador_lote"] if lote else 1.0
    soma = (
        uso.entrada * faixa["entrada"]
        + uso.saida * faixa["saida"]
        + uso.cache_lidos * faixa["cache_leitura"]
        + uso.cache_escritos_5m * faixa["cache_escrita_5m"]
        + uso.cache_escritos_1h * faixa["cache_escrita_1h"]
    )
    return round(soma * fator / modelo.MILHAO, 10)


def conferir(linha: dict | None, *, nome_modelo: str, uso: modelo.Uso, custo: float, lote: bool) -> list[str]:
    """As diferenças entre a linha de runs e o que a resposta devolveu. Lista vazia é conferência boa."""
    if linha is None:
        return ["a linha nao existe em runs"]
    esperado = {
        "estado": "ok",
        "modelo": nome_modelo,
        "lote": int(lote),
        "tokens_entrada": uso.entrada,
        "tokens_saida": uso.saida,
        "tokens_cache_lidos": uso.cache_lidos,
        "tokens_cache_escritos": uso.cache_escritos,
    }
    erros = [f"{campo}: runs tem {linha.get(campo)!r}, esperado {valor!r}" for campo, valor in esperado.items()
             if linha.get(campo) != valor]
    if abs(float(linha.get("custo_usd") or 0) - custo) > 1e-9:
        erros.append(f"custo_usd: runs tem {linha.get('custo_usd')!r}, o gateway devolveu {custo!r}")
    refeito = custo_a_mao(nome_modelo, uso, lote=lote)
    if abs(refeito - custo) > 1e-9:
        erros.append(f"custo refeito pela tabela deu {refeito!r}, o gateway devolveu {custo!r}")
    return erros


def _relatorio(passo: str, *, texto: str, nome_modelo: str, uso: modelo.Uso, custo: float, run_id: str,
               linha: dict | None, erros: list[str], extra: dict | None = None) -> dict:
    return {
        "passo": passo,
        "modelo": nome_modelo,
        "texto": texto,
        "tokens": {"entrada": uso.entrada, "saida": uso.saida, "cache_lidos": uso.cache_lidos,
                   "cache_escritos": uso.cache_escritos},
        "custo_usd": custo,
        "abaixo_do_limite": custo <= LIMITE_POR_CHAMADA_USD,
        "run_id": run_id,
        "linha_em_runs": linha,
        "conferencia": "ok" if not erros else erros,
        **(extra or {}),
    }


def passo_sonnet(cfg: config.Config, cliente) -> dict:
    con = db.conectar(cfg)
    try:
        reg = registro_runs.RegistroDireto(con)
        r = modelo.chamar(cfg, "escrever_resposta", TEXTO_SONNET, cliente=cliente, registro=reg)
        linha = reg.ler(r.run_id)
    finally:
        con.close()
    erros = conferir(linha, nome_modelo=r.modelo, uso=r.uso, custo=r.custo_usd, lote=False)
    return _relatorio("sonnet", texto=r.texto, nome_modelo=r.modelo, uso=r.uso, custo=r.custo_usd, run_id=r.run_id,
                      linha=linha, erros=erros, extra={"parada": r.parada})


def submeter_lote(cfg: config.Config, cliente) -> dict:
    con = db.conectar(cfg)
    try:
        lote = modelo.chamar(cfg, "escrever_abordagem", {"t1": TEXTO_LOTE}, cliente=cliente,
                             registro=registro_runs.RegistroDireto(con))
    finally:
        con.close()
    return {"lote_id": lote.lote_id, "pedidos": lote.pedidos, "submetido_em": time.time()}


def esperar_lote(cfg: config.Config, cliente, lote_id: str, submetido_em: float) -> modelo.ResultadoLote | None:
    """Pergunta a cada INTERVALO_S. Para no fim do lote, nos 30 minutos desde a submissão ou nos 8 desta execução."""
    comeco = time.time()
    while True:
        resultado = modelo.coletar_lote(cfg, "escrever_abordagem", lote_id, cliente=cliente)
        if resultado is not None:
            return resultado
        agora = time.time()
        if agora - submetido_em >= ESPERA_TOTAL_S or agora - comeco >= ESPERA_POR_EXECUCAO_S:
            return None
        time.sleep(INTERVALO_S)


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 1
    pasta = Path(argv[0]).expanduser()
    pasta.mkdir(parents=True, exist_ok=True)
    estado = _ler_estado(pasta)
    cfg = config.carregar(INSTANCIA)
    cliente = modelo._cliente(cfg, max_retries=0)  # sem nova tentativa: uma chamada real, cobrada uma vez

    if "sonnet" not in estado:
        estado["sonnet"] = passo_sonnet(cfg, cliente)
        _gravar_estado(pasta, estado)
        print(json.dumps(estado["sonnet"], ensure_ascii=False))
    s = estado["sonnet"]
    if s["conferencia"] != "ok" or not s["abaixo_do_limite"]:
        print("[prova] PARADA: o passo do Sonnet nao passou na conferencia ou no limite de custo", file=sys.stderr)
        return 1

    if "lote" not in estado:
        estado["lote"] = submeter_lote(cfg, cliente)
        _gravar_estado(pasta, estado)
        print(json.dumps({"passo": "lote_submetido", **estado["lote"]}, ensure_ascii=False))
    lote = estado["lote"]
    if "resultado" in lote:
        print(json.dumps(lote["resultado"], ensure_ascii=False))
        return 0 if lote["resultado"]["conferencia"] == "ok" and lote["resultado"]["abaixo_do_limite"] else 1

    r = esperar_lote(cfg, cliente, lote["lote_id"], lote["submetido_em"])
    decorrido = round(time.time() - lote["submetido_em"])
    if r is None:
        situacao = "passou de 30 minutos" if decorrido >= ESPERA_TOTAL_S else "ainda rodando"
        print(json.dumps({"passo": "lote_espera", "lote_id": lote["lote_id"], "decorrido_s": decorrido,
                          "situacao": situacao}, ensure_ascii=False))
        return 3 if decorrido >= ESPERA_TOTAL_S else 2

    con = db.conectar(cfg)
    try:
        linha = registro_runs.RegistroDireto(con).ler(r.run_id)
    finally:
        con.close()
    erros = conferir(linha, nome_modelo=r.modelo, uso=r.uso, custo=r.custo_usd, lote=True)
    if r.falhas:
        erros.append(f"falhas no lote: {r.falhas}")
    lote["resultado"] = _relatorio(
        "lote", texto=r.textos.get("t1", ""), nome_modelo=r.modelo, uso=r.uso, custo=r.custo_usd, run_id=r.run_id,
        linha=linha, erros=erros, extra={"lote_id": r.lote_id, "decorrido_s": decorrido},
    )
    _gravar_estado(pasta, estado)
    print(json.dumps(lote["resultado"], ensure_ascii=False))
    return 0 if not erros and lote["resultado"]["abaixo_do_limite"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
