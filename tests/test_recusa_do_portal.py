"""A regra do item que o Portal recusa (carga_mapa/recusa_do_portal.py), 25/12/2026.

As filas que usam a regra passam todas por tests/test_toda_fila_segue_na_recusa.py, com o primeiro item recusado em três rodadas.
O último teste daqui barra a próxima fila que esquecer: todo arquivo que trata a recusa de um portal diz o que faz com ela em QUEM_TRATA_A_RECUSA.
"""
from __future__ import annotations

import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from carga_mapa import recusa_do_portal as regra  # noqa: E402
from contato import db  # noqa: E402

DIA_1 = "2026-12-25T08:45:10-03:00"
MOTIVO = "HTTP 403 ao pedir a compra"


def depois(agora: str = DIA_1, **quanto) -> str:
    return (datetime.fromisoformat(agora) + timedelta(**quanto)).isoformat(timespec="seconds")


def rodada(marcas: dict[str, str], itens: list[str], ruins: dict[str, bool], agora: str) -> tuple[list[str], regra.Recusas]:
    """Uma rodada de uma fila: pede os itens na ordem da regra. ruins diz os que o Portal recusa e se a recusa fala do robô."""
    recusas, pedidos = regra.Recusas(regra.em_dicionario(marcas, agora)), []
    voltam = [item for item in marcas if not regra.descansa(marcas[item], agora)]
    for item in regra.com_os_que_voltam([item for item in itens if item not in marcas], voltam, 100):
        pedidos.append(item)
        if item not in ruins:
            recusas.leu()
            marcas.pop(item, None)
        elif not recusas.recusou(item, MOTIVO, ruins[item]):
            break
    return pedidos, recusas


# ---------- a marca ----------

def test_a_marca_conta_a_recusa_de_outro_dia_e_guarda_a_hora_e_o_motivo():
    primeira = regra.marcar(None, MOTIVO, DIA_1)
    assert primeira == "o portal recusou 1 vez, a última em 2026-12-25T08:45:10-03:00: HTTP 403 ao pedir a compra"
    segunda = regra.marcar(primeira, "HTTP 500 ao pedir a compra", depois(days=1))
    assert segunda == "o portal recusou 2 vezes, a última em 2026-12-26T08:45:10-03:00: HTTP 500 ao pedir a compra"
    assert [regra.quantas(marca) for marca in (None, "", "HTTP 404", primeira, segunda)] == [0, 0, 0, 1, 2]
    assert [regra.na_lista(marca) for marca in (None, primeira, segunda)] == [False, False, True]
    assert len(regra.marcar(None, "x" * 900, DIA_1)) < 300
    assert [regra.quando(marca) for marca in (None, "HTTP 404", primeira, segunda)] == ["", "", DIA_1, depois(days=1)]


@pytest.mark.parametrize("horas, vezes", [(0, 1), (17, 1), (19.9, 1), (20, 2), (24, 2)])
def test_a_recusa_da_mesma_queda_e_a_gravacao_repetida_nao_contam_de_novo(horas, vezes):
    """A maior queda medida do Portal durou 17 horas, de 19/12/2026, 12:44, a 20/12/2026, 05:46."""
    assert regra.quantas(regra.marcar(regra.marcar(None, MOTIVO, DIA_1), MOTIVO, depois(hours=horas))) == vezes


def test_a_recusa_logo_depois_de_outra_marca_o_item_e_nao_sobe_a_conta():
    nova = regra.marcar(None, MOTIVO, DIA_1, seguida=True)
    outra = regra.marcar(nova, MOTIVO, depois(days=1), seguida=True)
    assert (regra.quantas(nova), regra.quantas(outra)) == (1, 1) and "2026-12-26" in outra


def test_o_recusado_volta_no_dia_seguinte_e_o_da_lista_volta_sozinho_em_7_dias():
    uma = regra.marcar(None, MOTIVO, DIA_1)
    duas = regra.marcar(uma, MOTIVO, depois(days=1))
    assert not regra.descansa(None, DIA_1) and not regra.descansa("HTTP 404", DIA_1)
    assert [regra.descansa(uma, depois(hours=horas)) for horas in (1, 19, 20)] == [True, True, False]
    assert [regra.descansa(duas, depois(days=1 + dias)) for dias in (1, 6, 7)] == [True, True, False]


# ---------- seguir ou parar ----------

def test_o_primeiro_da_fila_recusado_em_tres_rodadas_nao_segura_os_outros_e_alguem_e_avisado():
    marcas, itens, ruins = {}, ["a", "b", "c"], {"a": False}
    primeira, recusas = rodada(marcas, itens, ruins, DIA_1)
    assert primeira == ["a"] and recusas.entraram_na_lista == {}  # a primeira recusa para a rodada
    segunda, recusas = rodada(marcas, itens, ruins, depois(days=1))
    assert segunda == ["b", "c", "a"] and list(recusas.entraram_na_lista) == ["a"]
    assert "a (o portal recusou 2 vezes, a última em 2026-12-26" in regra.aviso(recusas.entraram_na_lista)
    terceira, recusas = rodada(marcas, itens, ruins, depois(days=2))
    assert terceira == ["b", "c"] and not recusas.entraram_na_lista  # na lista ele descansa, e ninguém é avisado de novo
    volta, _ = rodada(marcas, itens, {}, depois(days=8))
    assert volta == ["b", "c", "a"] and marcas == {}  # voltou sozinho, foi lido e perdeu a marca


def test_o_marcado_recusado_de_novo_na_mesma_queda_nao_para_a_fila_nem_conta():
    """Os leitores de 15 em 15 minutos e de hora em hora pedem o item recusado várias vezes no mesmo dia."""
    marcas = {"a": regra.marcar(None, MOTIVO, DIA_1)}
    recusas = regra.Recusas(regra.em_dicionario(marcas, depois(minutes=15)))
    assert recusas.recusou("a", MOTIVO) is True and recusas.entraram_na_lista == {} and regra.quantas(marcas["a"]) == 1
    assert recusas.recusou("b", MOTIVO) is False  # logo depois de outra, o problema é do Portal


def test_dois_recusados_seguidos_param_a_rodada_e_o_segundo_so_vai_para_a_lista_quando_o_portal_entrega_o_de_antes():
    marcas, itens, ruins = {}, ["a", "b", "c", "d"], {"a": False, "b": False}
    pedidos = [rodada(marcas, itens, ruins, depois(days=dia))[0] for dia in range(5)]
    assert pedidos == [["a"], ["b"], ["c", "d", "a", "b"], ["c", "d", "b"], ["c", "d"]]
    assert {item: regra.quantas(marca) for item, marca in marcas.items()} == {"a": 2, "b": 2}


def test_a_recusa_que_fala_do_robo_para_a_rodada_sempre_e_nao_segura_os_outros():
    marcas, itens, ruins = {}, ["a", "b", "c"], {"a": True}
    pedidos = [rodada(marcas, itens, ruins, depois(days=dia))[0] for dia in range(3)]
    assert pedidos == [["a"], ["b", "c", "a"], ["b", "c"]]
    recusas = regra.Recusas(regra.em_dicionario({"a": regra.marcar(None, MOTIVO, DIA_1)}, depois(days=1)))
    assert recusas.recusou("a", "HTTP 429", do_robo=True) is False and list(recusas.entraram_na_lista) == ["a"]


def test_a_queda_de_17_horas_nao_poe_nenhum_item_na_lista_e_todos_sao_lidos():
    """Uma rodada por hora, como o leitor dos contratos antigos. Cada rodada da queda para num item diferente."""
    marcas, itens = {}, [f"dia {n:02d}" for n in range(30)]
    tudo = {item: False for item in itens}
    for hora in range(17):
        pedidos, recusas = rodada(marcas, itens, tudo, depois(hours=hora))
        assert len(pedidos) == 1 and not recusas.entraram_na_lista
    assert len(marcas) == 17
    lidos = [item for hora in (17, 37) for item in rodada(marcas, itens, {}, depois(hours=hora))[0]]
    assert set(lidos) == set(itens) and marcas == {}


def test_a_etapa_seguinte_sabe_que_a_de_antes_acabou_numa_recusa():
    marcas = {"a": regra.marcar(None, MOTIVO, DIA_1)}
    recusas = regra.Recusas(regra.em_dicionario(marcas, depois(days=1)), recusou_o_anterior=True)
    assert recusas.recusou("a", MOTIVO) is False and not recusas.entraram_na_lista


# ---------- o lugar na fila ----------

@pytest.mark.parametrize("novos, voltam, limite, fila", [
    (3, 2, 60, ["n0", "n1", "n2", "v0", "v1"]),
    (0, 3, 2, ["v0", "v1"]),
    (9, 0, 3, ["n0", "n1", "n2"]),
    (9, 5, 3, ["n0", "n1", "v0"]),
    (9, 5, 1, ["v0"]),
])
def test_o_recusado_fica_no_fim_e_tem_lugar_ate_na_fila_cheia(novos, voltam, limite, fila):
    assert regra.com_os_que_voltam([f"n{n}" for n in range(novos)], [f"v{n}" for n in range(voltam)], limite) == fila


def test_a_fila_cheia_de_60_guarda_10_lugares_para_os_que_voltam():
    fila = regra.com_os_que_voltam(["novo"] * 100, ["volta"] * 40, 60)
    assert (len(fila), fila.count("volta"), fila[-10:]) == (60, 10, ["volta"] * 10)


# ---------- a mesma conta no banco ----------

def test_a_consulta_do_banco_faz_a_mesma_conta_de_descansa(banco_url):
    uma = regra.marcar(None, MOTIVO, DIA_1)
    duas = regra.marcar(uma, "HTTP 500: o portal recusou 1 vez, a última em 2020-01-01T00:00:00-03:00: antes", depois(days=1))
    marcas = [None, "", "HTTP 404", uma, duas, regra.marcar(duas, MOTIVO, depois(days=9))]
    horas = [depois(hours=h) for h in (0, 1, 19, 20, 24, 25, 24 * 7, 24 * 8, 24 * 9 + 1, 24 * 16)]
    con = db.conectar("venda", banco_url)
    try:
        for agora in horas:
            condicao, hora = regra.descansa_no_banco("m.marca", agora), regra.quando_no_banco("m.marca")
            linhas = con.execute(f"SELECT {condicao}, {hora} FROM unnest(%s::text[]) WITH ORDINALITY AS m(marca, ordem) ORDER BY ordem", (marcas,)).fetchall()
            assert [linha[0] for linha in linhas] == [regra.descansa(marca, agora) for marca in marcas], agora
            assert [linha[1] for linha in linhas] == [None, None, None, DIA_1, depois(days=1), depois(days=9)]
    finally:
        con.close()


# ---------- quem trata a recusa de um portal ----------

RAIZ = Path(__file__).resolve().parent.parent
# O que denuncia o arquivo: os códigos 403 e 429 juntos, a classe da recusa ou o except dela.
SINAL = re.compile(r"\b403\b.{0,20}\b429\b|\b429\b.{0,20}\b403\b|^class (?:Bloqueio|Bloqueado|Recusa|FonteRecusou|FonteFora)\b"
                   r"|except \(?[^\n]*(?:FonteFora|FonteRecusou|Bloqueio|Bloqueado|Recusa)\b", re.MULTILINE)
REGRA = "a fila dele segue a regra comum: o recusado vai para o fim, entra na lista na segunda vez e volta sozinho"
QUEM_TRATA_A_RECUSA = {
    "carga_mapa/laco.py": REGRA,
    "carga_mapa/leitor_lento.py": REGRA,
    "carga_mapa/prorrogacao.py": REGRA,
    "contato/fontes/pncp_assinatura.py": REGRA,
    **dict.fromkeys(("contato/compras_leitor.py", "contato/decisoes_atualizacao.py", "contato/decisoes_doc_tce_mg.py", "contato/documentos_da_compra_leitor.py",
                     "contato/leitura_de_imagem.py", "contato/normas_atualizacao.py", "contato/pagamentos_do_municipio.py"), REGRA),
    "contato/atualizacao_da_noite.py": "só chama os leitores das normas e do diário, e as filas estão neles",
    "contato/leitor_da_noite.py": "só chama os leitores das compras e da imagem, e diz a um a recusa que o outro acabou de receber",
    "contato/repasse_do_diario.py": "o caminho do pedido por São Paulo, sem fila: ele devolve a resposta a quem chamou",
    "contato/leis_fontes.py": "o cliente dos portais da lei, sem fila: ele devolve a recusa a contato/leis_conferencia.py, que tem a fila",
    "contato/valores_da_lei.py": "uma página só por noite, sem fila",
    "scripts/aws/dispara_leitor_da_noite.py": "a recusa aqui é a do disparo à mão, e não a de um portal",
    "scripts/texto_do_portal.py": "chamado à mão no Mac, um arquivo por vez, sem fila",
    "carga_mapa/pncp.py": "o cliente do Portal, sem fila: ele devolve o erro a quem chamou",
    "carga_mapa/compra.py": "a recusa aqui é a da função do banco, e não a de um portal",
    "contato/fontes/portal_prefeitura.py": "cada prefeitura é um site, e a recusa de um passa para o seguinte",
    "contato/jobs/carga_pncp_assinatura.py": "só o texto do programa: a fila está em contato/fontes/pncp_assinatura.py",
    "contato/jobs/tce_download.py": "a recusa para o programa de vez, e ele só volta com a liberação de uma pessoa",
    "contato/precos/praticados.py": "chamado à mão, sem fila de uma rodada para a outra",
    "contato/busca_fora_de_contagem.py": "um pedido de quem está na tela, sem fila",
    "contato/copia_das_intencoes.py": "a recusa para a cópia na hora, e a ordem das que faltam é sorteada a cada rodada, para a recusada não travar as de trás",
    "contato/entrega_do_edital_de_fora.py": "um pedido de quem está na tela, sem fila",
}


def test_todo_arquivo_que_trata_a_recusa_de_um_portal_diz_o_que_faz_com_ela():
    codigo = {arquivo.relative_to(RAIZ).as_posix(): arquivo.read_text(encoding="utf-8")
              for pasta in ("carga_mapa", "contato", "scripts") for arquivo in sorted((RAIZ / pasta).rglob("*.py"))}
    achados = {nome for nome, texto in codigo.items() if SINAL.search(texto)} - {"carga_mapa/recusa_do_portal.py"}
    novos, sumiram = sorted(achados - set(QUEM_TRATA_A_RECUSA)), sorted(set(QUEM_TRATA_A_RECUSA) - achados)
    assert novos == [], (f"{novos} trata a recusa de um portal e não está em QUEM_TRATA_A_RECUSA. Se ele lê uma fila que continua na rodada seguinte, use "
                         "carga_mapa/recusa_do_portal.py (Recusas.recusou): sem ela, o primeiro item recusado trava os de trás toda vez")
    assert sumiram == [], f"{sumiram} não trata mais a recusa de um portal: tire de QUEM_TRATA_A_RECUSA"
    sem_a_regra = [nome for nome, o_que in QUEM_TRATA_A_RECUSA.items() if o_que == REGRA and "recusas.recusou(" not in codigo[nome]]
    assert sem_a_regra == [], f"{sem_a_regra} diz que segue a regra comum e não chama Recusas.recusou"
