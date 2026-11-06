"""O aceite da tarefa 3: a conta de tokens e preço bate com precos_modelo.json e com a tabela oficial de 06/11/2026."""
import re
from types import SimpleNamespace

import pytest

from contato import modelo
from contato.modelo import HAIKU, SONNET, Uso

MIL_MENSAGENS = 1000


def test_a_tabela_traz_a_data_e_a_fonte_ao_lado():
    tabela = modelo.carregar_precos()
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", tabela["conferido_em"])
    assert tabela["fontes"]["precos"] == "https://platform.claude.com/docs/en/about-claude/pricing"
    assert tabela["moeda"] == "USD"


def test_toda_tarefa_tem_modelo_com_preco():
    tabela = modelo.carregar_precos()
    assert {t.modelo for t in modelo.TAREFAS.values()} <= set(tabela["modelos"])


@pytest.mark.parametrize(
    "nome, indice, esperado",
    [
        (SONNET, 0, (2.0, 2.5, 4.0, 0.1, 10.0, 1.0, 5.0)),
        (HAIKU, 0, (0.1, 0.125, 0.2, 0.01, 0.5, 0.05, 0.25)),
        (HAIKU, 1, (0.5, 0.625, 1.0, 0.05, 2.5, 0.25, 1.25)),
    ],
)
def test_os_precos_batem_com_a_tabela_oficial(nome, indice, esperado):
    f = modelo.carregar_precos()["modelos"][nome]["faixas"][indice]
    campos = ("entrada", "cache_escrita_5m", "cache_escrita_1h", "cache_leitura", "saida", "lote_entrada", "lote_saida")
    assert tuple(f[c] for c in campos) == esperado


def test_o_preco_de_lote_da_tabela_e_o_multiplicador_aplicado():
    tabela = modelo.carregar_precos()
    fator = tabela["multiplicador_lote"]
    for dados in tabela["modelos"].values():
        for f in dados["faixas"]:
            assert f["lote_entrada"] == pytest.approx(f["entrada"] * fator)
            assert f["lote_saida"] == pytest.approx(f["saida"] * fator)


# As contas por mil mensagens da seção 3 do escopo da tarefa 3, refeitas com a tabela de hoje.
SONNET_ESCREVE = Uso(entrada=600, saida=250, cache_lidos=3500)
HAIKU_CLASSIFICA = Uso(entrada=700, saida=50, cache_lidos=800)


@pytest.mark.parametrize(
    "nome, uso, lote, por_mil",
    [
        (SONNET, SONNET_ESCREVE, True, 2.025),
        (SONNET, SONNET_ESCREVE, False, 4.05),
        (HAIKU, HAIKU_CLASSIFICA, False, 0.103),
        (HAIKU, HAIKU_CLASSIFICA, True, 0.0515),
        (SONNET, HAIKU_CLASSIFICA, False, 1.98),
        (HAIKU, SONNET_ESCREVE, False, 0.22),
    ],
)
def test_as_contas_por_mil_mensagens_do_escopo(nome, uso, lote, por_mil):
    assert modelo.custo_usd(nome, uso, lote=lote) * MIL_MENSAGENS == pytest.approx(por_mil)


def test_cada_categoria_de_token_usa_o_seu_preco():
    uso = Uso(entrada=1_000_000, saida=1_000_000, cache_lidos=1_000_000, cache_escritos_5m=1_000_000, cache_escritos_1h=1_000_000)
    assert modelo.parcelas(SONNET, uso) == pytest.approx(
        {"entrada": 2.0, "saida": 10.0, "cache_lidos": 0.1, "cache_escritos_5m": 2.5, "cache_escritos_1h": 4.0}
    )
    # O prompt de 3 milhões passa dos 100 mil tokens, então o Haiku cobra a faixa alta.
    assert modelo.custo_usd(HAIKU, uso) == pytest.approx(0.5 + 2.5 + 0.05 + 0.625 + 1.0)


def test_o_lote_desconta_tambem_o_cache():
    uso = Uso(cache_lidos=1_000_000, cache_escritos_1h=1_000_000)
    assert modelo.custo_usd(SONNET, uso, lote=True) == pytest.approx((0.1 + 4.0) * 0.5)


def test_a_faixa_do_haiku_conta_o_prompt_inteiro_com_o_cache():
    no_limite = Uso(entrada=50_000, cache_lidos=30_000, cache_escritos_5m=20_000)
    acima = Uso(entrada=50_001, cache_lidos=30_000, cache_escritos_5m=20_000)
    assert no_limite.prompt == 100_000
    assert modelo.custo_usd(HAIKU, no_limite) == pytest.approx((50_000 * 0.1 + 30_000 * 0.01 + 20_000 * 0.125) / 1e6)
    assert modelo.custo_usd(HAIKU, acima) == pytest.approx((50_001 * 0.5 + 30_000 * 0.05 + 20_000 * 0.625) / 1e6)


def test_o_sonnet_nao_tem_faixa_por_tamanho_de_prompt():
    assert modelo.custo_usd(SONNET, Uso(entrada=900_000)) == pytest.approx(1.8)


def test_modelo_sem_preco_e_recusado():
    with pytest.raises(modelo.ModeloSemPreco):
        modelo.custo_usd("claude-sem-tabela", Uso(entrada=1))


def test_o_uso_le_o_detalhe_do_cache_da_resposta():
    usage = SimpleNamespace(
        input_tokens=10,
        output_tokens=5,
        cache_read_input_tokens=7,
        cache_creation_input_tokens=30,
        cache_creation=SimpleNamespace(ephemeral_5m_input_tokens=10, ephemeral_1h_input_tokens=20),
    )
    assert modelo.uso_da_resposta(usage) == Uso(10, 5, 7, 10, 20)


def test_sem_o_detalhe_o_cache_escrito_conta_como_5_minutos_e_nulo_vira_zero():
    usage = SimpleNamespace(
        input_tokens=10, output_tokens=5, cache_read_input_tokens=None, cache_creation_input_tokens=30, cache_creation=None
    )
    assert modelo.uso_da_resposta(usage) == Uso(10, 5, 0, 30, 0)
