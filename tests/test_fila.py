"""A fila de envio com nova tentativa (engenharia 3.4, roadmap 3.8 e 4.2, escopo de 13/11/2026 e decisões de 16/11/2026).

O aceite do cronograma: este arquivo prova a espera crescente, o limite, a porta falhou, o erro de conta e o aviso de
mensagem travada. A segunda passada (decisão 5a e respostas a, b, c e d de 16/11/2026) prova a pausa só do canal
bloqueado com a conferência que solta, o 131049 com 24 horas, o e-mail como canal seguinte ao WhatsApp barrado, o ciclo
inteiro da travada solta e o aviso pelo tópico do SNS. Cada teste de falha roda nos dois canais, o WhatsApp primeiro e
o e-mail depois. Nenhuma mensagem sai: o remetente é o próprio teste, o aviso é uma lista em memória ou um SNS falso, e
a conferência da conta é uma função do teste."""
import datetime as dt
import json

import pytest

from contato import config, db, papeis
from contato.fontes import tse

T0 = "2026-11-30T09:10:00-03:00"
CNPJ = "11111111000111"
ENDERECO = {"whatsapp": "31988887777", "email": "atendimento@exemplo.mg.gov.br"}
CONTA = {"email": 1, "whatsapp": 2}
OUTRO = {"whatsapp": "email", "email": "whatsapp"}
CANAIS = ("whatsapp", "email")


def _mais(hora: str, minutos: int) -> str:
    return (dt.datetime.fromisoformat(hora) + dt.timedelta(minutes=minutos)).isoformat(timespec="seconds")


def _ids(linhas) -> list[int]:
    return [int(linha["id"]) for linha in linhas]


# 1. As esperas e o limite vêm do TOML


# 2. A espera crescente, a leitura da fila pela hora e o limite


# 3. A falha permanente fecha a porta, e a porta seguinte abre


# 4. A conta bloqueada pausa só o canal dela, e a conferência solta (decisão 5a)


# 5. O 131049 da Meta: o e-mail sai na hora, e o WhatsApp tenta de novo depois de 24 horas


# 6. O canal seguinte ao WhatsApp barrado é sempre o e-mail


# 7. O resultado incerto, o pedido de sair, os dois remetentes, as recusas e a travada


# 8. O aviso pelo tópico do SNS do alerta das cargas (resposta d de 16/11/2026)


class _SnsFalso:
    def __init__(self, erro: Exception | None = None):
        self.publicados, self.erro = [], erro

    def publish(self, **kw):
        if self.erro is not None:
            raise self.erro
        self.publicados.append(kw)


class _StsFalso:
    def get_caller_identity(self):
        return {"Account": "000000000000"}


# 9. A trava da venda (16/11/2026): uma lista de cargos só, e por enquanto em toda mensagem da venda


def test_a_lista_da_trava_tem_os_oito_papeis_da_eleicao_geral_que_a_venda_guarda():
    assert set(papeis.PAPEIS_FORA_DA_VENDA) == {
        "governador", "vice_governador", "senador", "deputado_federal", "deputado_estadual", "deputado_distrital",
        "presidente", "vice_presidente",
    }
    assert len(papeis.PAPEIS_FORA_DA_VENDA) == len(set(papeis.PAPEIS_FORA_DA_VENDA))
    # todo eleito de 2022 que a venda guarda fica fora do envio, e nenhum eleito de 2024 entra na trava
    assert set(papeis.PAPEIS_FORA_DA_VENDA) == tse.PAPEIS_DA_VENDA - {"prefeito", "vice", "vereador"}


# A grafia do papel é a do banco (minúscula, sem acento, com sublinhado), a mesma dos outros sete cargos da trava. A
# migração 0002 recusa as outras grafias em pessoa.papel_publico, então nenhuma delas chega ao envio por fora da trava.
GRAFIAS_FORA_DO_BANCO = {
    "vice_governador": ("Vice-Governador", "VICE-GOVERNADOR", "vice-governador", "vice governador", "VICE_GOVERNADOR",
                        "vicegovernador", "vice_governadora", "vice_governadór", " vice_governador"),
    "vice_presidente": ("Vice-Presidente", "VICE-PRESIDENTE", "vice-presidente", "vice presidente", "VICE_PRESIDENTE",
                        "vicepresidente", "vice_presidenta", "vice_presidênte", " vice_presidente"),
}


# 10. A trava da venda por produto (17/11/2026): a mensagem guarda o produto (migração 0005), e a trava recusa os
# oito cargos só nos produtos da lista [trava_da_venda] do catálogo. A mensagem sem produto continua recusada.

CATALOGO_CURTO = """
[produtos.camara]
nome = "Atendimento da Câmara Municipal"
quem_compra = ["camara"]

[produtos.saae]
nome = "Atendimento do SAAE (água e esgoto)"
quem_compra = ["saae"]

[produtos.central_voz]
nome = "Central de voz com IA (telefone)"
quem_compra = ["prefeitura", "camara", "saae"]
"""


@pytest.fixture
def catalogo_curto(tmp_path, monkeypatch):
    """catalogo_curto(lista) troca o catálogo por um de três produtos, com a trava valendo só nos da lista."""
    arquivo = tmp_path / "produtos.toml"
    monkeypatch.setattr(config, "CATALOGO_PRODUTOS", arquivo)

    def trocar(com_trava: list[str]) -> None:
        arquivo.write_text(f"[trava_da_venda]\nprodutos = {json.dumps(com_trava)}\n{CATALOGO_CURTO}", encoding="utf-8")

    return trocar


def _eleito(con, papel: str = "governador", pessoa_id: int = 9, porta_id: int = 20) -> None:
    """Uma pessoa da eleição geral de 2022 (sem órgão, só a UF), com uma porta de e-mail."""
    with db.escrever(con):
        con.execute("INSERT INTO pessoa (id, uf, nome, papel_publico, fonte) VALUES (%s, 'MG', 'Exemplo', %s, 'tse_2022')",
                    (pessoa_id, papel))
        con.execute("INSERT INTO forma_de_contato (id, pessoa_id, canal, endereco, origem) VALUES (%s, %s, 'email', %s, 'tse_2022')",
                    (porta_id, pessoa_id, f"exemplo{porta_id}@exemplo.com.br"))


def test_a_lista_da_trava_tem_todo_o_catalogo_ate_a_confirmacao_da_lista():
    """Enquanto a lista dos sistemas de Câmara e de prefeitura não é confirmada, a trava vale em todo produto. Quando
    a lista confirmada entrar em instancias/produtos.toml, este teste passa a conferir essa lista."""
    assert set(config.produtos_com_trava()) == set(config.produtos())
    assert len(config.produtos_com_trava()) == 12  # 13 no arquivo, e a transitolandia está com ativo = false (07/12/2026)


@pytest.mark.parametrize("trava", [
    "",                                                      # sem a lista, a trava não sabe onde vale
    '[trava_da_venda]\nprodutos = ["camara", "sae"]\n',       # produto que não está no catálogo
    '[trava_da_venda]\nprodutos = ["camara", "camara"]\n',    # produto repetido
    '[trava_da_venda]\nprodutos = "camara"\n',                # texto no lugar da lista
    '[trava_da_venda]\nprodutos = ["camara", 7]\n',           # item que não é texto
    "[trava_da_venda]\n",                                    # a seção sem a chave produtos
])
def test_a_lista_da_trava_com_erro_e_recusada_na_leitura(tmp_path, trava):
    arquivo = tmp_path / "produtos.toml"
    arquivo.write_text(trava + CATALOGO_CURTO, encoding="utf-8")
    with pytest.raises(config.ConfigError):
        config.produtos_com_trava(arquivo)


def test_a_lista_da_trava_e_lida_na_ordem_do_arquivo(tmp_path):
    arquivo = tmp_path / "produtos.toml"
    arquivo.write_text('[trava_da_venda]\nprodutos = ["saae", "camara"]\n' + CATALOGO_CURTO, encoding="utf-8")
    assert config.produtos_com_trava(arquivo) == ("saae", "camara")
