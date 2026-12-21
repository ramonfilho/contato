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
    # A operação lê também a leva grande quando o arquivo dela está no pacote, e o mesmo contrato pode ter par nos dois.
    leva = classificacao.ARQUIVO_DA_LEVA_GRANDE
    da_leva = classificacao.linhas_da_passada_grande(leva) if leva.exists() else []
    pares = {(linha["chave_origem"], linha["produto"], linha["termo"]) for linha in [*linhas, *da_leva]
             if linha["chave_origem"] == linhas[-1]["chave_origem"]}
    assert resultado["gravadas"] == len(pares) and resultado["versao"] >= 27  # as migrações novas (a 0028 em diante) não são o assunto deste teste
    assert resultado["arquivos"][0]["arquivo"] == classificacao.ARQUIVO_DA_PASSADA_GRANDE.name
    assert resultado["arquivos_ausentes"] == ([] if leva.exists() else [leva.name])


# ---------- a leva grande de 13/12/2026: o segundo arquivo, opcional, com a origem da leitura grande ----------

CHAVE = "11111111000111-2-000321/2026"


def _linha(**troca) -> dict:
    return {"chave_origem": CHAVE, "produto": "automacao", "termo": "automação de processos", "categoria": "licenca",
            "classificacao": "produto_nosso", "em_duvida": 0, "motivo": "licença do sistema",
            "classificada_por": "agente-haiku", "origem": classificacao.ORIGEM_DA_PASSADA_GRANDE, **troca}


def _arquivo(pasta, nome: str, *linhas: dict):
    arquivo = pasta / nome
    arquivo.write_text("".join(json.dumps(linha, ensure_ascii=False) + "\n" for linha in linhas), encoding="utf-8")
    return arquivo


def test_a_carga_le_a_leva_grande_como_arquivo_opcional_do_pacote():
    assert classificacao.ARQUIVO_DA_LEVA_GRANDE.name == "classificacao_da_leva_grande_2026-12-13.jsonl"
    assert classificacao.ARQUIVO_DA_LEVA_GRANDE.parent == classificacao.ARQUIVO_DA_PASSADA_GRANDE.parent
    assert classificacao.ARQUIVOS_OPCIONAIS_DA_CARGA == (classificacao.ARQUIVO_DA_LEVA_GRANDE,)


def test_sem_o_arquivo_da_leva_a_carga_grava_a_leitura_grande_e_diz_o_que_faltou(con, tmp_path):
    grande = _arquivo(tmp_path, "grande.jsonl", _linha())
    _publicacao(con, CHAVE)
    resultado = classificacao.carregar_respostas_dos_agentes(
        con, caminho=grande, opcionais=(tmp_path / "leva_que_nao_existe.jsonl",), agora=HORA)
    contagem = {"linhas_do_arquivo": 1, "gravadas": 1, "ja_estavam": 0, "sem_publicacao": 0,
                "em_duvida_no_arquivo": 0, "lotes": 1}
    assert resultado == {**contagem, "versao_do_criterio": "2026-12-13",
                         "arquivos": [{"arquivo": "grande.jsonl", **contagem}],
                         "arquivos_ausentes": ["leva_que_nao_existe.jsonl"]}


def test_a_leva_entra_com_a_origem_e_a_versao_da_leitura_grande_e_rodar_de_novo_nao_muda_nada(con, tmp_path):
    grande = _arquivo(tmp_path, "grande.jsonl", _linha())
    leva = _arquivo(tmp_path, "leva.jsonl", _linha(termo="automação de tarefas", em_duvida=1),
                    _linha(chave_origem="22222222000122-2-000007/2026", produto="treino_ia",
                           termo="inteligência artificial", categoria="curso"),
                    _linha(chave_origem="33333333000133-1-000009/2026"))
    _publicacao(con, CHAVE)
    _publicacao(con, "22222222000122-2-000007/2026")
    primeira = classificacao.carregar_respostas_dos_agentes(con, caminho=grande, opcionais=(leva,), agora=HORA)
    assert primeira["arquivos_ausentes"] == []
    assert primeira["arquivos"] == [
        {"arquivo": "grande.jsonl", "linhas_do_arquivo": 1, "gravadas": 1, "ja_estavam": 0, "sem_publicacao": 0,
         "em_duvida_no_arquivo": 0, "lotes": 1},
        {"arquivo": "leva.jsonl", "linhas_do_arquivo": 3, "gravadas": 2, "ja_estavam": 0, "sem_publicacao": 1,
         "em_duvida_no_arquivo": 1, "lotes": 1}]
    assert (primeira["linhas_do_arquivo"], primeira["gravadas"], primeira["sem_publicacao"], primeira["lotes"]) == (
        4, 3, 1, 2)
    antes = _gravadas(con)
    assert {(g["origem"], g["versao_do_criterio"], g["classificada_por"]) for g in antes} == {
        ("passada_grande", "2026-12-13", "agente-haiku")}
    assert [(g["termo"], g["em_duvida"]) for g in antes] == [
        ("automação de processos", 0), ("automação de tarefas", 1), ("inteligência artificial", 0)]
    segunda = classificacao.carregar_respostas_dos_agentes(con, caminho=grande, opcionais=(leva,))
    assert (segunda["gravadas"], segunda["ja_estavam"], segunda["sem_publicacao"]) == (0, 3, 1)
    assert _gravadas(con) == antes


def test_a_leva_nao_regrava_a_resposta_da_pessoa_com_modelo_forte(con, tmp_path):
    grande = _arquivo(tmp_path, "grande.jsonl", _linha(termo="automação de tarefas"))
    leva = _arquivo(tmp_path, "leva.jsonl", _linha())
    _publicacao(con, CHAVE)
    da_pessoa = {"fonte": "pncp", "chave_origem": CHAVE, "produto": "automacao", "termo": "automação de processos",
                 "classificacao": "fora", "em_duvida": False, "motivo": "locação de impressora",
                 "classificada_por": "pessoa", "versao_do_criterio": criterio.VERSAO,
                 "origem": classificacao.ORIGEM_DA_PESSOA_COM_MODELO_FORTE}
    classificacao.gravar(con, [da_pessoa], agora=HORA)
    resultado = classificacao.carregar_respostas_dos_agentes(con, caminho=grande, opcionais=(leva,))
    assert resultado["arquivos"][1] == {"arquivo": "leva.jsonl", "linhas_do_arquivo": 1, "gravadas": 0,
                                        "ja_estavam": 1, "sem_publicacao": 0, "em_duvida_no_arquivo": 0, "lotes": 1}
    assert [(g["termo"], g["classificacao"], g["classificada_por"], g["origem"]) for g in _gravadas(con)] == [
        ("automação de processos", "fora", "pessoa", "pessoa_com_modelo_forte"),
        ("automação de tarefas", "produto_nosso", "agente-haiku", "passada_grande")]


def test_o_par_que_esta_nos_dois_arquivos_fica_com_a_resposta_da_leitura_grande(con, tmp_path):
    grande = _arquivo(tmp_path, "grande.jsonl", _linha(classificada_por="agente-opus", origem="releitura_das_duvidas"))
    leva = _arquivo(tmp_path, "leva.jsonl", _linha(categoria="outro", classificacao="fora"))
    _publicacao(con, CHAVE)
    resultado = classificacao.carregar_respostas_dos_agentes(con, caminho=grande, opcionais=(leva,))
    assert (resultado["gravadas"], resultado["ja_estavam"]) == (1, 1)
    assert [(g["classificacao"], g["origem"]) for g in _gravadas(con)] == [("produto_nosso", "releitura_das_duvidas")]


@pytest.mark.parametrize("troca", [{"origem": "pessoa_com_modelo_forte"}, {"origem": "modelo_da_nuvem"},
                                   {"classificacao": "fora"}, {"classificada_por": "Agente Haiku"}])
def test_a_leva_fora_da_regra_recusa_a_carga_inteira_antes_de_gravar(con, tmp_path, troca):
    grande = _arquivo(tmp_path, "grande.jsonl", _linha(termo="automação de tarefas"))
    leva = _arquivo(tmp_path, "leva.jsonl", _linha(**troca))
    _publicacao(con, CHAVE)
    with pytest.raises(PedidoInvalido, match="leva.jsonl: linha 1"):
        classificacao.carregar_respostas_dos_agentes(con, caminho=grande, opcionais=(leva,))
    assert _gravadas(con) == []


def test_o_arquivo_da_leva_que_esta_no_pacote_passa_na_regra_da_carga_e_nao_repete_a_leitura_grande(linhas):
    """Vale a partir do commit que traz o arquivo da leva. Antes dele a carga roda sem a leva (teste acima)."""
    leva = classificacao.ARQUIVO_DA_LEVA_GRANDE
    if not leva.exists():
        pytest.skip("o arquivo da leva grande de 13/12/2026 ainda não está no pacote")
    da_leva = classificacao.linhas_da_passada_grande(leva)

    def pares(lidas):
        return {(linha["chave_origem"], linha["produto"], linha["termo"]) for linha in lidas}

    assert pares(da_leva).isdisjoint(pares(linhas))
    assert {linha["origem"] for linha in da_leva} <= {classificacao.ORIGEM_DA_PASSADA_GRANDE,
                                                      classificacao.ORIGEM_DA_DECISAO_982}
    catalogo = {(termo.produto, termo.termo) for termo in marca.termos()}
    assert {(linha["produto"], linha["termo"]) for linha in da_leva} <= catalogo
