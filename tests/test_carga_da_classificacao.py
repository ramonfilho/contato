"""A carga da leitura grande na tabela da classificação (carregar_passada_grande, 13/12/2026). O banco é o Postgres de
teste, e o arquivo é o que vai no pacote publicado."""
from __future__ import annotations

import collections
import json

import pytest

from contato import classificacao_do_contrato as classificacao
from contato import criterio_da_classificacao as criterio
from contato import db, marca, situacao
from contato.lambdas import migracao
from contato.publicacao import PedidoInvalido

HORA = "2026-12-13T11:30:00-03:00"
# Os dez termos da leitura grande que o catálogo guardava como nao_entra. Em 13/12/2026 a anotação saiu deles por
# decisão do Ramon ("Nada a ver. Pode manter."): eles acham o contrato na busca diária e a situação do órgão lê a
# resposta deles. A palavra não decide sozinha, porque o contrato achado sem resposta vale como dúvida ainda não lida.
# Para desfazer: o veredito desses dez blocos volta a nao_entra em instancias/produtos.toml e este conjunto volta a
# ser o que o teste espera como nao_entra.
VOLTARAM_A_VALER = {
    ("assistente_servidor", "inteligência artificial"), ("treino_ia", "inteligência artificial"),
    ("protocolo", "protocolo digital"), ("rpps", "gestão previdenciária"), ("participacao", "participação popular"),
    ("ouvidoria", "pesquisa de satisfação"), ("contribuinte", "atendimento ao contribuinte"),
    ("ata_legislativa", "taquigrafia"), ("automacao", "automação de tarefas"),
    ("redes", "monitoramento de mídias sociais"),
}


@pytest.fixture(scope="module")
def linhas() -> list[dict]:
    return classificacao.linhas_da_passada_grande()


def _publicacao(con, chave: str) -> None:
    with db.escrever(con):
        con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, lido_em, atualizado_em) "
                    "VALUES ('pncp', %s, 'contrato', %s, %s)", (chave, HORA, HORA))


def _gravadas(con) -> list[dict]:
    return [dict(linha) for linha in con.execute(
        "SELECT chave_origem, produto, termo, classificacao, em_duvida, classificada_por, versao_do_criterio, origem "
        "FROM classificacao_do_contrato_potencial ORDER BY chave_origem, produto, termo")]


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("venda", novo_banco_url())
    yield conexao
    conexao.close()


def test_o_arquivo_tem_as_7609_respostas_com_72_em_duvida(linhas):
    assert len(linhas) == 7609
    assert len({linha["chave_origem"] for linha in linhas}) == 5445
    assert sum(linha["em_duvida"] for linha in linhas) == 72
    assert collections.Counter(linha["origem"] for linha in linhas) == {
        "passada_grande": 6247, "passada_grande_com_a_decisao_982": 430, "releitura_das_duvidas": 932}
    assert {linha["versao_do_criterio"] for linha in linhas} == {classificacao.VERSAO_DA_PASSADA_GRANDE}
    assert classificacao.VERSAO_DA_PASSADA_GRANDE in criterio.TEXTOS


def test_os_rotulos_do_arquivo_sao_os_que_a_situacao_le(linhas):
    rotulos = collections.Counter(linha["classificacao"] for linha in linhas)
    assert rotulos == {"fora": 3741, "produto_nosso": 3050, "modulo": 542, "servico_de_pessoas": 276}
    lidos = set(situacao.CLASSIFICACOES_DE_PRIORIDADE_BAIXA) | set(situacao.CLASSIFICACOES_QUE_NAO_CONTAM)
    assert set(rotulos) == lidos | {"produto_nosso"} == set(classificacao.CLASSIFICACOES)


def test_a_duvida_do_curso_sobre_tarefa_feita_com_ia_saiu_pela_decisao_982(linhas):
    resolvidas = [linha for linha in linhas if linha["origem"] == classificacao.ORIGEM_DA_DECISAO_982]
    assert {(linha["produto"], linha["classificacao"], linha["em_duvida"]) for linha in resolvidas} == {
        ("treino_ia", "produto_nosso", 0)}


def test_todo_termo_do_arquivo_esta_no_catalogo_largo_e_nenhum_e_nao_entra(linhas):
    """A busca diária acha os mesmos suspeitos da leitura grande: o termo está no catálogo escrito igual, sem palavra
    acompanhante nem palavra que exclui, e nenhum deles está anotado como nao_entra."""
    catalogo = {(termo.produto, termo.termo): termo for termo in marca.termos()}
    do_arquivo = {(linha["produto"], linha["termo"]) for linha in linhas}
    assert len(do_arquivo) == 51
    assert do_arquivo <= set(catalogo)
    nao_entra = {par for par in do_arquivo if catalogo[par].veredito == "nao_entra"}
    assert nao_entra == set()
    assert VOLTARAM_A_VALER <= do_arquivo
    for par in VOLTARAM_A_VALER:
        assert catalogo[par].veredito == "entra" and marca._casa(catalogo[par], marca.normalizar(par[1])), par
    for par in do_arquivo - nao_entra:
        assert not catalogo[par].acompanhantes and not catalogo[par].excluem, par


def test_a_carga_grava_so_o_que_tem_publicacao_e_rodar_de_novo_nao_muda_nada(con, linhas):
    chave = linhas[0]["chave_origem"]
    do_contrato = [linha for linha in linhas if linha["chave_origem"] == chave]
    _publicacao(con, chave)
    primeira = classificacao.carregar_passada_grande(con, agora=HORA)
    assert primeira == {"linhas_do_arquivo": 7609, "gravadas": len(do_contrato), "ja_estavam": 0,
                        "sem_publicacao": 7609 - len(do_contrato), "em_duvida_no_arquivo": 72, "lotes": 16,
                        "versao_do_criterio": "2026-12-13"}
    antes = _gravadas(con)
    assert [(linha["produto"], linha["termo"], linha["versao_do_criterio"]) for linha in antes] == [
        (linha["produto"], linha["termo"], "2026-12-13") for linha in do_contrato]
    segunda = classificacao.carregar_passada_grande(con)
    assert (segunda["gravadas"], segunda["ja_estavam"]) == (0, len(do_contrato))
    assert _gravadas(con) == antes


def test_a_carga_nao_desfaz_a_classificacao_final_gravada_depois(con, tmp_path):
    arquivo = tmp_path / "carga.jsonl"
    linha = {"chave_origem": "11111111000111-2-000321/2026", "produto": "automacao", "termo": "automação de processos",
             "categoria": "licenca", "classificacao": "produto_nosso", "em_duvida": 1, "motivo": "licença ou serviço",
             "classificada_por": "agente-opus", "origem": "releitura_das_duvidas"}
    arquivo.write_text(json.dumps(linha, ensure_ascii=False) + "\n", encoding="utf-8")
    _publicacao(con, linha["chave_origem"])
    assert classificacao.carregar_passada_grande(con, caminho=arquivo)["gravadas"] == 1
    final = {"fonte": "pncp", "chave_origem": linha["chave_origem"], "produto": "automacao",
             "termo": "automação de processos", "classificacao": "fora", "em_duvida": False, "motivo": None,
             "classificada_por": "pessoa", "versao_do_criterio": criterio.VERSAO, "origem": "pessoa_resolve_a_duvida"}
    classificacao.gravar(con, [final])
    resultado = classificacao.carregar_passada_grande(con, caminho=arquivo)
    assert (resultado["gravadas"], resultado["ja_estavam"], resultado["sem_publicacao"]) == (0, 1, 0)
    assert [(g["classificacao"], g["em_duvida"], g["origem"]) for g in _gravadas(con)] == [
        ("fora", 0, "pessoa_resolve_a_duvida")]


@pytest.mark.parametrize("troca", [
    {"origem": "leitura_diaria"}, {"classificacao": "fora"}, {"categoria": "talvez"}, {"em_duvida": 2},
    {"classificada_por": "Agente Opus"}, {"termo": ""},
])
def test_o_arquivo_com_linha_fora_da_regra_e_recusado_antes_de_gravar(con, tmp_path, troca):
    boa = {"chave_origem": "11111111000111-2-000321/2026", "produto": "automacao", "termo": "automação de processos",
           "categoria": "licenca", "classificacao": "produto_nosso", "em_duvida": 0, "motivo": None,
           "classificada_por": "agente-haiku", "origem": "passada_grande"}
    arquivo = tmp_path / "carga.jsonl"
    arquivo.write_text("\n".join(json.dumps(linha, ensure_ascii=False)
                                 for linha in (dict(boa, termo="outro termo"), {**boa, **troca})) + "\n", encoding="utf-8")
    _publicacao(con, boa["chave_origem"])
    with pytest.raises((PedidoInvalido, ValueError)):
        classificacao.carregar_passada_grande(con, caminho=arquivo)
    assert _gravadas(con) == []


def test_a_funcao_da_migracao_tem_a_operacao_e_carrega_com_a_url_do_dono(novo_banco_url, monkeypatch, linhas):
    assert "carregar_classificacao" in migracao.OPERACOES
    url = novo_banco_url()
    conexao = db.conectar("venda", url)
    _publicacao(conexao, linhas[-1]["chave_origem"])
    conexao.close()
    monkeypatch.setattr(migracao, "_url_do_dono", lambda instancia: url)
    resultado = migracao.carregar_classificacao("venda")
    esperadas = sum(1 for linha in linhas if linha["chave_origem"] == linhas[-1]["chave_origem"])
    assert (resultado["gravadas"], resultado["versao"]) == (esperadas, 22)
