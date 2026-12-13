"""O ensaio da leitura pelo modelo (carga_mapa/leitura_do_modelo.py, ensaio, e a operação classificacoes.com_resposta da
função do banco), de 13/12/2026.

Os testes rodam sem a nuvem e sem modelo nenhum. Eles conferem que o ensaio relê até 100 pares que já têm resposta, pela
rota do evento, que ele nunca pede gravação à função do banco nem toca no estado da rotina, que a comparação conta os
iguais e os diferentes por categoria, que o teto em dólares que já existe vale para ele e que a rotina normal não muda.
"""
import json

import pytest

from carga_mapa import leitura_do_modelo as leitura
from carga_mapa import lote_modelo
from contato import classificacao_do_contrato as classificacao
from contato import criterio_da_classificacao as criterio
from contato import db, publicacao
from contato.lambdas import EventoInvalido, banco
from contato.publicacao import PedidoInvalido
from tests.test_leitura_direta import ANTHROPIC, ModeloFalso, RelogioFalso
from tests.test_leitura_do_modelo import AGORA, LoteFalso, S3Falso, cfg, par

ENSAIO = {"op": "ensaio", "rota": "anthropic", "modo": "direto"}
MODULO = '{"categoria": "modulo", "duvida": true, "motivo": "parte de um sistema maior"}'
REGUA = {categoria: criterio.classificacao_da_categoria("ouvidoria", categoria) for categoria in criterio.CATEGORIAS}


class BancoDoEnsaio:
    """A função do banco: serve a amostra dos pares que já têm resposta e guarda todo pedido que recebe."""

    def __init__(self, pares: int = 100, no_banco: str = "produto_nosso"):
        self.amostra = [{**par(i), "no_banco": {"classificacao": no_banco, "em_duvida": False,
                                                "origem": "passada_grande", "classificada_por": "agente"}}
                        for i in range(pares)]
        self.pedidos: list[dict] = []

    def __call__(self, pedido: dict) -> dict:
        self.pedidos.append(pedido)
        assert pedido["op"] == "classificacoes.com_resposta", "o ensaio só pode pedir a amostra à função do banco"
        return {"versao_do_criterio": criterio.VERSAO, "criterio": criterio.TEXTO, "com_resposta": 14593,
                "pares": self.amostra[:pedido["limite"]], "regua_por_produto": {"ouvidoria": REGUA}}


def ensaia(ev: dict, pares: int = 100, modelo: ModeloFalso | None = None, s3: S3Falso | None = None,
           config: leitura.Config | None = None, agora=AGORA):
    s3, relogio = s3 or S3Falso(), RelogioFalso()
    modelo, do_banco, lote = modelo or ModeloFalso(relogio), BancoDoEnsaio(pares), LoteFalso()
    resposta = leitura.roda(ev, config or cfg(ligada=False), s3, do_banco, lote, agora, modelo, relogio.ritmo())
    return resposta, s3, do_banco, lote, modelo


def test_o_ensaio_rele_100_pares_pela_rota_do_evento_compara_com_o_banco_e_nao_grava_nada():
    modelo = ModeloFalso()
    modelo.textos = {2: MODULO, 3: "não sei dizer"}
    resposta, s3, do_banco, lote, modelo = ensaia(ENSAIO, modelo=modelo)
    # A função do banco recebeu um pedido só, o de leitura da amostra. Nenhuma gravação, nenhum lote.
    assert do_banco.pedidos == [{"op": "classificacoes.com_resposta", "limite": 100}] and not lote.pedidos
    assert resposta["ok"] and resposta["leitura"] == "ensaio" and resposta["gravou_na_tabela"] is False
    assert (resposta["rota"], resposta["modelo"], resposta["modo"]) == ("anthropic", ANTHROPIC.modelo, "direto")
    assert len(modelo.pedidos) == 100 and all(rota.nome == "anthropic" for rota, _ in modelo.pedidos)
    assert leitura.AVISO_DE_DADO in json.dumps(modelo.pedidos[0][1], ensure_ascii=False)
    assert (resposta["pares_comparados"], resposta["iguais"], resposta["diferentes"]) == (100, 98, 2)
    assert resposta["por_categoria_dita_agora"] == {"licenca": {"iguais": 98, "diferentes": 0},
                                                    "modulo": {"iguais": 0, "diferentes": 1},
                                                    "sem_decisao": {"iguais": 0, "diferentes": 1}}
    assert resposta["trocas"] == {"no banco produto_nosso, agora modulo": 1,
                                  "no banco produto_nosso, agora sem_decisao": 1}
    assert resposta["em_duvida"] == {"no_banco": 0, "agora": 2, "nas_duas": 0}
    diferenca = resposta["diferencas"][0]
    assert diferenca["no_banco"]["classificacao"] == "produto_nosso" and diferenca["agora"]["categoria"] == "modulo"
    assert "objeto" not in diferenca and diferenca["chave_origem"] == par(1)["chave_origem"]
    # Os tokens e o custo saem da mesma conta da leitura direta, com o preço da rota.
    assert (resposta["tokens_de_entrada"], resposta["tokens_de_saida"], resposta["chamadas"]) == (150_000, 4_000, 100)
    assert resposta["custo_medido_em_dolares"] == leitura.rota_do_modelo.custo_medido(ANTHROPIC, 150_000, 4_000)
    assert resposta["teto_em_dolares"] == lote_modelo.TETO_EM_DOLARES and resposta["pares_com_resposta_no_banco"] == 14593
    # O estado da rotina não nasceu: o ensaio guarda só o arquivo dele, com o último resultado.
    assert list(s3.arquivos) == [leitura.CHAVE_DO_ENSAIO]
    guardado = json.loads(s3.arquivos[leitura.CHAVE_DO_ENSAIO])["ultimo_ensaio"]
    assert guardado["iguais"] == 98 and guardado["rodou_em"] == AGORA.isoformat(timespec="seconds")


def test_o_ensaio_respeita_o_teto_em_dolares_e_o_numero_de_pares_do_evento():
    por_par = leitura.rota_do_modelo.custo_maximo(ANTHROPIC, leitura.corpo_direto(ANTHROPIC, par(0), criterio.TEXTO))
    apertado, _, _, _, modelo = ensaia({**ENSAIO, leitura.CAMPO_DO_TETO: round(por_par * 10.5, 6)})
    assert apertado["parou"] == "parou_no_teto" and apertado["pares_comparados"] == 10 == len(modelo.pedidos)
    assert apertado["origem_do_teto"] == "chamada_a_mao" and apertado["custo_maximo_das_chamadas_em_dolares"] <= por_par * 10.5
    poucos, _, do_banco, _, modelo = ensaia({**ENSAIO, "pares": 7, "rota": "amazon"})
    assert do_banco.pedidos[0]["limite"] == 7 and poucos["pares_comparados"] == 7 and poucos["rota"] == "amazon"
    acima, _, do_banco, _, _ = ensaia({**ENSAIO, leitura.CAMPO_DO_TETO: lote_modelo.LIMITE_DURO_EM_DOLARES + 1})
    assert acima["leitura"] == "teto_recusado" and not do_banco.pedidos


@pytest.mark.parametrize("troca", [{"modo": "lote"}, {"rota": "outra"}, {"pares": 101}, {"pares": 0}, {"pares": True},
                                   {"teste": True}, {"gravar": True}])
def test_o_ensaio_recusa_o_lote_a_rota_que_nao_existe_mais_de_100_pares_e_campo_a_mais(troca):
    resposta, s3, do_banco, _, modelo = ensaia({**ENSAIO, **troca})
    assert (resposta["ok"], resposta["leitura"]) == (False, "ensaio_recusado")
    assert not do_banco.pedidos and not modelo.pedidos and not s3.arquivos


def test_o_ensaio_repetido_enquanto_o_primeiro_roda_nao_paga_um_segundo():
    s3 = S3Falso()
    s3.arquivos[leitura.CHAVE_DO_ENSAIO] = json.dumps(
        {"ensaiando_desde": AGORA.replace(minute=0).isoformat(timespec="seconds")}).encode("utf-8")
    repetido, _, do_banco, _, modelo = ensaia(ENSAIO, s3=s3, agora=AGORA.replace(minute=3))
    assert repetido["leitura"] == "outro_ensaio_em_curso" and not do_banco.pedidos and not modelo.pedidos
    depois, _, _, _, modelo = ensaia(ENSAIO, s3=s3, agora=AGORA.replace(minute=6))
    assert depois["leitura"] == "ensaio" and len(modelo.pedidos) == 100


def test_a_chave_recusada_para_o_ensaio_com_o_erro_na_resposta_e_sem_ligar_o_alarme():
    modelo = ModeloFalso()
    modelo.falhas = {3: leitura.rota_do_modelo.ErroDaRota("a chave foi recusada (401)", definitivo=True)}
    resposta, s3, do_banco, _, _ = ensaia(ENSAIO, modelo=modelo)
    assert resposta["ok"] is False and resposta["leitura"] == "ensaio" and "401" in resposta["erro"]
    assert resposta["parou"] == "parou_no_erro_do_modelo" and resposta["pares_comparados"] == 2
    assert [pedido["op"] for pedido in do_banco.pedidos] == ["classificacoes.com_resposta"]
    assert "ensaiando_desde" not in json.loads(s3.arquivos[leitura.CHAVE_DO_ENSAIO])


def test_o_ensaio_nao_muda_a_rotina_normal():
    # Com o estado de um trabalho em curso no S3, o ensaio roda e o estado fica byte a byte como estava.
    s3 = S3Falso()
    s3.arquivos[leitura.CHAVE_DO_ESTADO] = b'{"trabalho": "arn:x", "pedido_no_dia": "2026-12-14"}'
    resposta, _, _, lote, _ = ensaia(ENSAIO, s3=s3, pares=5)
    assert resposta["pares_comparados"] == 5 and not lote.pedidos
    assert s3.arquivos[leitura.CHAVE_DO_ESTADO] == b'{"trabalho": "arn:x", "pedido_no_dia": "2026-12-14"}'
    # O evento do relógio continua sendo {"op": "roda"}, e desligada a rodada sai sem tocar em nada.
    desligada, s3, do_banco, _, modelo = ensaia({"op": "roda"})
    assert desligada["leitura"] == "desligada" and not s3.arquivos and not do_banco.pedidos and not modelo.pedidos


# ---------- a amostra, na função do banco (Postgres de teste) ----------

@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("venda", novo_banco_url())
    yield conexao
    conexao.close()


def _tabela(con) -> list[dict]:
    return [dict(linha) for linha in con.execute(
        "SELECT * FROM classificacao_do_contrato_potencial ORDER BY chave_origem, produto, termo").fetchall()]


def test_a_amostra_traz_so_o_par_que_ja_tem_resposta_com_a_resposta_do_banco_e_a_regua_e_nao_grava(con):
    hora = "2026-12-13T12:00:00-03:00"
    chaves = [f"11111111000111-2-{numero:06d}/2026" for numero in (1, 2, 3)]
    publicacao.gravar(con, [{"fonte": "pncp", "chave_origem": chave, "etapa": "contrato", "cnpj_orgao": "11111111000111",
                             "objeto": "Licença de software de ouvidoria " + "x" * 500,
                             "orgao": "PREFEITURA DE EXEMPLOPOLIS"} for chave in chaves])
    fila = {p["chave_origem"]: p for p in classificacao.sem_resposta(con, agora=hora)["pares"]}
    assert set(fila) == set(chaves)
    respostas = [{"fonte": "pncp", "chave_origem": chave, "produto": fila[chave]["produto"], "termo": fila[chave]["termo"],
                  "categoria": categoria, "duvida": duvida, "motivo": "m"}
                 for chave, categoria, duvida in ((chaves[0], "licenca", False), (chaves[1], "outro", True))]
    classificacao.gravar_do_modelo(con, criterio.VERSAO, respostas, agora=hora)
    antes = _tabela(con)

    assert "classificacoes.com_resposta" in banco.OPERACOES
    amostra = banco.executar(con, "classificacoes.com_resposta", {})
    assert amostra == banco.executar(con, "classificacoes.com_resposta", {"limite": 100})  # sempre a mesma amostra
    assert amostra["com_resposta"] == 2 and {p["chave_origem"] for p in amostra["pares"]} == set(chaves[:2])
    assert (amostra["versao_do_criterio"], amostra["criterio"]) == (criterio.VERSAO, criterio.TEXTO)
    por_chave = {p["chave_origem"]: p for p in amostra["pares"]}
    primeiro = por_chave[chaves[0]]
    # O par vem no formato da fila, com o mesmo corte do objeto, mais a resposta que está no banco.
    assert {campo: primeiro[campo] for campo in fila[chaves[0]]} == fila[chaves[0]]
    assert len(primeiro["objeto"]) == classificacao.OBJETO_PARA_O_MODELO
    assert primeiro["no_banco"] == {"classificacao": "produto_nosso", "em_duvida": False, "origem": "modelo_da_nuvem",
                                    "classificada_por": classificacao.QUEM_E_O_MODELO_DA_NUVEM}
    assert por_chave[chaves[1]]["no_banco"]["em_duvida"] is True
    assert amostra["regua_por_produto"][primeiro["produto"]]["modulo"] == "modulo"
    assert set(amostra["regua_por_produto"][primeiro["produto"]]) == set(criterio.CATEGORIAS)
    assert len(banco.executar(con, "classificacoes.com_resposta", {"limite": 1})["pares"]) == 1
    # Só lê: a tabela fica como estava. O limite acima de 100 e o campo a mais são recusados.
    assert _tabela(con) == antes
    with pytest.raises(PedidoInvalido):
        classificacao.com_resposta(con, limite=101)
    with pytest.raises(EventoInvalido):
        banco.executar(con, "classificacoes.com_resposta", {"limite": 5, "gravar": True})

    # Ponta a ponta com a função do banco de verdade: o ensaio compara e a tabela continua igual.
    def pedir(pedido: dict) -> dict:
        argumentos = {campo: valor for campo, valor in pedido.items() if campo != "op"}
        return json.loads(json.dumps(banco.executar(con, pedido["op"], argumentos)))
    relogio = RelogioFalso()
    resposta = leitura.roda({"op": "ensaio", "rota": "anthropic"}, cfg(ligada=False), S3Falso(), pedir, LoteFalso(),
                            AGORA, ModeloFalso(relogio), relogio.ritmo())
    assert (resposta["pares_comparados"], resposta["iguais"], resposta["diferentes"]) == (2, 1, 1)
    assert resposta["trocas"] == {"no banco fora, agora produto_nosso": 1} and resposta["em_duvida"]["no_banco"] == 1
    assert _tabela(con) == antes
