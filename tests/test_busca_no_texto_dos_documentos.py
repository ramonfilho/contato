"""A busca no texto dos documentos das compras, com singular e plural, erro de digitação e permissão por secretaria (18/12/2026,
migração 0013). Palavras do Ramon: "esse mesmo leitor pode fornecer texto também para busca, para as pessoas poderem buscar não só
título, mas também conteúdo do documento?" e "Vamos fazer a unificação do leitor e da busca. Superando esses limites de busca."

Duas partes. A primeira usa documentos inventados e prova cada regra (o que acha, em que ordem, e o que cada secretaria vê). A segunda
usa a cópia local da leitura real de Contagem (compras.json, contratos.json e os arquivos baixados do portal) e é pulada na máquina
que não tem essa pasta. Nenhum teste abre a internet, chama modelo ou toca a nuvem."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from contato import acesso_do_piloto as acesso
from contato import busca_do_piloto, db, documentos_da_compra
from contato import referencia_ao_plano as regra
from contato.lambdas import EventoInvalido, compras_banco

ORGAO = "00000000000191"
SAUDE, EDUCACAO = "Secretaria Municipal de Saúde", "Secretaria Municipal de Educação"
AGORA = "2026-12-18T10:00:00-03:00"
PASTA_REAL = Path.home() / "Desktop/bring_data/leitura_do_piloto_2026-12-18"
COPIA_REAL = pytest.mark.skipif(not (PASTA_REAL / "compras.json").exists(), reason="a cópia local da leitura de Contagem não está nesta máquina")


def _compra(con, chave, objeto, numero, unidade, ano=2026, processo=None):
    con.execute(
        "INSERT INTO compra_publicada_do_orgao (chave_origem, cnpj_orgao, orgao, unidade, ano_da_compra, numero_da_compra, processo, "
        "modalidade_nome, objeto, valor_estimado, situacao, publicada_em, link_do_portal, lido_em, atualizado_em) "
        "VALUES (%s, %s, 'Prefeitura de teste', %s, %s, %s, %s, 'Pregão', %s, 1000, 'Publicada', '2026-06-01', %s, %s, %s)",
        (chave, ORGAO, unidade, ano, numero, processo or f"PROC-{numero}", objeto, f"https://portal.invalid/{chave}", AGORA, AGORA))


def _documento(con, chave, sequencial, titulo, texto, situacao="nao_citou"):
    documentos_da_compra.gravar(con, chave_compra=chave, atualizada_no_portal_em=None, arquivos_na_lista=1, completa=True, arquivos=[
        {"sequencial_documento": sequencial, "tipo_id": 2, "tipo_nome": "Edital", "titulo": titulo, "situacao": situacao}])
    if texto is not None:
        documentos_da_compra.gravar_texto(con, chave_compra=chave, sequencial_documento=sequencial, texto=texto)


def _id(con, email):
    return con.execute("SELECT id FROM usuario WHERE email = %s", (email,)).fetchone()["id"]


@pytest.fixture
def con(novo_banco_url):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    acesso.criar_usuario(conexao, prefeitura="contagem", email="central@teste.invalid", nome="Central", papel="central", senha_clara="c" * 40)
    acesso.criar_usuario(conexao, prefeitura="contagem", email="saude@teste.invalid", nome="Saude", papel="secretaria", secretaria="saude",
                         senha_clara="s" * 40)
    acesso.criar_usuario(conexao, prefeitura="contagem", email="educ@teste.invalid", nome="Educacao", papel="secretaria", secretaria="educacao",
                         senha_clara="e" * 40)
    with db.escrever(conexao):
        conexao.execute("INSERT INTO plano_anual_de_contratacoes (id_pca, cnpj_orgao, ano, total_de_itens, valor_total, lido_em, conferido_em) "
                        "VALUES ('PCA-TESTE/2026', %s, 2026, 1, 0, %s, %s)", (ORGAO, AGORA, AGORA))
        conexao.execute("INSERT INTO item_do_plano_anual (id_pca, numero_item, cnpj_orgao, ano, descricao, categoria, valor_total, data_desejada, lido_em) "
                        "VALUES ('PCA-TESTE/2026', 1, %s, 2026, 'Material de limpeza', 'Material', 10, '2026-05-10', %s)", (ORGAO, AGORA))
        sec = conexao.execute("SELECT id FROM secretaria WHERE slug = 'saude'").fetchone()
        conexao.execute("INSERT INTO secretaria_do_item_do_plano (id_pca, numero_item, secretaria_id, nome_lido, origem, como, calculada_em) "
                        "VALUES ('PCA-TESTE/2026', 1, %s, %s, 'pdf', 'pdf_unico', %s)", (sec["id"], SAUDE, AGORA))
        _compra(conexao, "C-SAUDE", "Registro de preços de insumos hospitalares", "100", SAUDE)
        _compra(conexao, "C-EDU", "Registro de preços de merenda", "101", EDUCACAO)
        _compra(conexao, "C-LIGADA", "Compra de unidade que o cadastro não reconhece", "102", "Unidade sem cadastro")
        conexao.execute(
            "INSERT INTO ligacao_do_plano_anual (id_pca, numero_item, tipo_alvo, chave_alvo, fonte_do_alvo, situacao, como, pontos, motivo, calculada_em) "
            "VALUES ('PCA-TESTE/2026', 1, 'compra', 'C-LIGADA', 'pncp', 'certa', 'identificador', 4, '{}', %s)", (AGORA,))
        _documento(conexao, "C-SAUDE", 1, "Edital Pregão 100.pdf",
                   "OBJETO. Aquisição de remédios e de materiais para os hospitais da rede. As aquisições seguem a Lei 14.133. "
                   "O fornecedor deve entregar o medicamento com validade mínima de doze meses. Cláusula do tonalizador fotopolimerizável.")
        _documento(conexao, "C-EDU", 1, "Termo de Referência 101.pdf",
                   "OBJETO. Gêneros alimentícios para a merenda escolar. A licitante vencedora fornecerá o cardápio aprovado pela nutricionista. "
                   "Palavra reservada: xilofone-educacao. Os pneus do veículo de entrega serão conferidos.")
        _documento(conexao, "C-LIGADA", 1, "Projeto Básico 102.pdf",
                   "OBJETO. Fornecimento de seringas e agulhas. Termo sigiloso: crisântemo-ligado ao plano da Saúde.")
    yield conexao
    conexao.close()


def _docs(con, email, termo):
    r = busca_do_piloto.buscar(con, _id(con, email), termo)
    grupo = next(g for g in r["grupos"] if g["tipo"] == "documento")
    return grupo["total"], grupo["itens"]


# ---------------------------------------------------------------------------------------------------------
# 1- Procurar dentro do texto do documento

def test_palavra_que_so_existe_dentro_do_edital_acha_a_compra_o_documento_e_o_trecho(con):
    total, itens = _docs(con, "central@teste.invalid", "fotopolimerizável")
    assert total == 1 and len(itens) == 1
    i = itens[0]
    assert i["titulo"] == "Edital Pregão 100.pdf" and i["compra"] == "Registro de preços de insumos hospitalares"
    assert i["numero"] == "100/2026" and i["secretaria"] == SAUDE and i["acerto"] == "exato"
    assert "tonalizador" in i["trecho"] and i["link"] == "https://portal.invalid/C-SAUDE"
    a, b = i["destaque"]
    assert i["trecho"][a:b].lower() == "fotopolimerizável"        # o trecho vem com o acento do original, e o destaque cai na palavra
    # e nenhum dos outros três lugares (plano, compras, contratos) tem essa palavra: só o texto do documento a tem
    r = busca_do_piloto.buscar(con, _id(con, "central@teste.invalid"), "fotopolimerizável")
    assert [g["total"] for g in r["grupos"]] == [0, 0, 0, 1]


def test_acento_e_maiuscula_nao_mudam_o_resultado(con):
    esperado = _docs(con, "central@teste.invalid", "fotopolimerizável")[1][0]["trecho"]
    for digitado in ("fotopolimerizavel", "FOTOPOLIMERIZÁVEL", "Fotopolimerizavel"):
        total, itens = _docs(con, "central@teste.invalid", digitado)
        assert total == 1 and itens[0]["trecho"] == esperado and itens[0]["acerto"] == "exato", digitado
    assert _docs(con, "central@teste.invalid", "CRISANTEMO")[0] == 1   # o texto tem "crisântemo"


def test_busca_sem_resultado_volta_vazia_em_todos_os_grupos(con):
    r = busca_do_piloto.buscar(con, _id(con, "central@teste.invalid"), "zzqxwv")
    assert [g["total"] for g in r["grupos"]] == [0, 0, 0, 0] and all(g["itens"] == [] for g in r["grupos"])
    assert busca_do_piloto.buscar(con, _id(con, "central@teste.invalid"), "de a")["grupos"][3]["total"] == 0   # só palavra vazia de sentido


# ---------------------------------------------------------------------------------------------------------
# 2- Singular e plural, nos dois sentidos

@pytest.mark.parametrize("digitado, achado_no_texto", [
    ("remédio", "remédios"), ("remédios", "remédios"),               # o texto só tem o plural
    ("hospital", "hospitais"), ("hospitais", "hospitais"),
    ("aquisição", "aquisição"), ("aquisições", "aquisições"),       # -ção e -ções, onde o dicionário do Postgres sozinho falha
    ("medicamentos", "medicamento"), ("medicamento", "medicamento"),   # o texto só tem o singular
    ("pneu", "pneus"), ("licitantes", "licitante"),
])
def test_singular_acha_plural_e_plural_acha_singular(con, digitado, achado_no_texto):
    total, itens = _docs(con, "central@teste.invalid", digitado)
    assert total >= 1, digitado
    i = itens[0]
    a, b = i["destaque"]
    assert i["trecho"][a:b].lower() == achado_no_texto
    assert i["acerto"] in ("exato", "forma")


def test_a_forma_igual_vem_antes_da_outra_forma_e_o_acerto_diz_qual_foi(con):
    with db.escrever(con):
        _documento(con, "C-EDU", 2, "Anexo.pdf", "Lista dos remédios que a escola guarda para a enfermaria.")
        _documento(con, "C-SAUDE", 2, "Anexo II.pdf", "A farmácia mantém o remédio de uso contínuo.")
    total, itens = _docs(con, "central@teste.invalid", "remédio")
    assert total == 3
    assert [i["acerto"] for i in itens] == ["exato", "forma", "forma"]
    assert itens[0]["titulo"] == "Anexo II.pdf"


def test_plural_e_singular_tambem_valem_nos_titulos_do_plano_das_compras_e_dos_contratos(con):
    r = busca_do_piloto.buscar(con, _id(con, "central@teste.invalid"), "insumo hospitalar")
    compras = next(g for g in r["grupos"] if g["tipo"] == "compra")
    assert [i["numero"] for i in compras["itens"]] == ["100/2026"] and compras["itens"][0]["acerto"] == "forma"
    assert busca_do_piloto.buscar(con, _id(con, "central@teste.invalid"), "materiais de limpezas")["grupos"][0]["total"] == 1


# ---------------------------------------------------------------------------------------------------------
# 3- Erro de digitação pequeno

def test_no_texto_dos_documentos_poste_nao_traz_posto_nem_marca_posterior(con):
    """O radical do Postgres é o mesmo em "poste" e em "posto": quem procurava poste via o edital do posto de saúde e o do posto de combustível."""
    _compra(con, "18715508000131-1-000901/2026", "Iluminação da praça", "901", "Secretaria de Obras")
    _documento(con, "18715508000131-1-000901/2026", 1, "Edital da praça", "Em data posterior, no posto da obra, a empresa entrega 12 postes de concreto armado. " + "O posto fecha às 18 horas. " * 9)
    _compra(con, "18715508000131-1-000902/2026", "Abastecimento da frota", "902", "Secretaria de Obras")
    _documento(con, "18715508000131-1-000902/2026", 1, "Edital do combustível", "O posto de combustível fica a até 5 km. " * 20)
    for digitado in ("poste", "postes", "POSTE de concreto"):
        total, itens = _docs(con, "central@teste.invalid", digitado)
        assert [i["titulo"] for i in itens] == ["Edital da praça"] and total == 1, digitado
        (a, b), trecho = itens[0]["destaque"], itens[0]["trecho"]
        assert trecho[a:b] in ("postes", "concreto"), trecho
    assert {i["titulo"] for i in _docs(con, "central@teste.invalid", "posto")[1]} >= {"Edital da praça", "Edital do combustível"}


@pytest.mark.parametrize("errado, certo", [("fotopolimerizvel", "fotopolimerizável"), ("medicamnto", "medicamento"), ("nutricionisa", "nutricionista"),
                                           ("cardapio", "cardápio"), ("licitnte", "licitante")])
def test_erro_de_digitacao_pequeno_acha_o_documento_e_marca_como_aproximado(con, errado, certo):
    total, itens = _docs(con, "central@teste.invalid", errado)
    assert total >= 1, errado
    a, b = itens[0]["destaque"]
    assert itens[0]["trecho"][a:b].lower().startswith(certo[:6])
    if errado != "cardapio":    # sem acento é o mesmo texto, não erro
        assert itens[0]["acerto"] == "aproximado", errado


def test_palavra_que_algum_documento_tem_nunca_e_tratada_como_erro_de_outra(con):
    with db.escrever(con):
        _documento(con, "C-EDU", 2, "Anexo.pdf", "Fornecimento de medicamnto com erro de grafia no documento original.")
    total, itens = _docs(con, "central@teste.invalid", "medicamento")        # escrita certa: só quem a tem, sem puxar a grafia errada
    assert total == 1 and itens[0]["titulo"] == "Edital Pregão 100.pdf" and itens[0]["acerto"] == "exato"
    total, itens = _docs(con, "central@teste.invalid", "medicamnto")         # a grafia errada existe num anexo: ela é a palavra
    assert total == 1 and itens[0]["titulo"] == "Anexo.pdf" and itens[0]["acerto"] == "exato"
    total, itens = _docs(con, "central@teste.invalid", "medicamenta")        # nenhum documento tem esta: vira erro, e acha a palavra mais parecida
    assert total == 1 and itens[0]["titulo"] == "Edital Pregão 100.pdf" and itens[0]["acerto"] == "aproximado"


def test_nos_titulos_a_palavra_parecida_nao_aparece_quando_ha_a_inteira(con):
    with db.escrever(con):
        _compra(con, "C-TIPO", "Aquisição de merenca para as creches", "103", EDUCACAO)
        _compra(con, "C-CERTA", "Aquisição de merenda para as creches", "104", EDUCACAO)
    r = busca_do_piloto.buscar(con, _id(con, "central@teste.invalid"), "merenda")
    compras = next(g for g in r["grupos"] if g["tipo"] == "compra")
    assert [i["acerto"] for i in compras["itens"]] == ["exato", "exato"]
    assert {i["numero"] for i in compras["itens"]} == {"101/2026", "104/2026"}, "merenca é erro de digitação de quem publicou, e fica de fora"


def test_palavra_curta_ou_inexistente_nao_vira_erro_de_digitacao(con):
    assert _docs(con, "central@teste.invalid", "pneo")[0] == 0              # 4 letras: tolerância desligada, casaria com tudo
    assert _docs(con, "central@teste.invalid", "zzqxwvk")[0] == 0           # nada nos documentos se parece com isto
    assert _docs(con, "central@teste.invalid", "licitnte nutricionisa")[0] == 1   # duas palavras com erro, no mesmo documento


# ---------------------------------------------------------------------------------------------------------
# 4- Permissão por secretaria

def test_secretaria_nao_ve_documento_de_compra_de_outra_secretaria(con):
    # a palavra existe só no documento da Educação
    assert _docs(con, "central@teste.invalid", "xilofone-educacao")[0] == 1
    assert _docs(con, "educ@teste.invalid", "xilofone-educacao")[0] == 1
    assert _docs(con, "saude@teste.invalid", "xilofone-educacao") == (0, [])
    assert _docs(con, "saude@teste.invalid", "xilofone") == (0, [])
    # e a Educação não vê as palavras do documento da Saúde, nem por plural nem por erro de digitação
    for termo in ("fotopolimerizável", "remédio", "fotopolimerizvel", "hospitais"):
        assert _docs(con, "educ@teste.invalid", termo) == (0, []), termo
        assert _docs(con, "saude@teste.invalid", termo)[0] >= 1, termo


def test_a_secretaria_ve_o_documento_da_compra_que_a_ligacao_certa_prende_ao_plano_dela(con):
    assert _docs(con, "saude@teste.invalid", "crisântemo")[0] == 1       # unidade sem cadastro, mas ligada ao item da Saúde
    assert _docs(con, "educ@teste.invalid", "crisântemo") == (0, [])
    with db.escrever(con):
        con.execute("UPDATE ligacao_do_plano_anual SET situacao = 'duvida'")
    assert _docs(con, "saude@teste.invalid", "crisântemo") == (0, [])     # ligação em dúvida não dá permissão
    assert _docs(con, "central@teste.invalid", "crisântemo")[0] == 1


def test_o_total_de_cada_secretaria_conta_so_o_que_ela_pode_ver(con):
    assert _docs(con, "central@teste.invalid", "objeto")[0] == 3
    assert _docs(con, "saude@teste.invalid", "objeto")[0] == 2           # a compra da Saúde e a ligada, nunca a da Educação
    assert _docs(con, "educ@teste.invalid", "objeto")[0] == 1


def test_a_operacao_da_funcao_do_banco_devolve_o_grupo_dos_documentos(con):
    r = compras_banco.executar(con, "busca.buscar", {"usuario_id": _id(con, "saude@teste.invalid"), "q": "remédios"})
    assert [g["tipo"] for g in r["grupos"]] == ["plano", "compra", "contrato", "documento"]
    assert r["grupos"][3]["rotulo"] == "Documentos das compras" and r["grupos"][3]["total"] == 1


# ---------------------------------------------------------------------------------------------------------
# 5- A gravação do texto (o lado do leitor)

def test_gravar_texto_exige_o_documento_ja_gravado_e_repetir_atualiza_a_mesma_linha(con):
    with pytest.raises(documentos_da_compra.EntradaInvalida):
        documentos_da_compra.gravar_texto(con, chave_compra="C-SAUDE", sequencial_documento=99, texto="texto")
    with pytest.raises(documentos_da_compra.EntradaInvalida):
        documentos_da_compra.gravar_texto(con, chave_compra="C-SAUDE", sequencial_documento=1, texto="   \x00  ")
    # desde a guarda do texto (migração 0023) o texto novo só entra se não for pior que o guardado: aqui ele é maior e tão legível
    novo = "Texto novo com a palavra marmelada para a compra de material de limpeza da rede. " * 10 + "\x00"
    assert documentos_da_compra.gravar_texto(con, chave_compra="C-SAUDE", sequencial_documento=1, texto=novo)["gravado"] is True
    assert con.execute("SELECT count(*) AS n FROM texto_do_documento_da_compra WHERE chave_compra = 'C-SAUDE'").fetchone()["n"] == 1
    assert _docs(con, "central@teste.invalid", "marmelada")[0] == 1
    assert _docs(con, "central@teste.invalid", "fotopolimerizável")[0] == 0   # o texto antigo saiu da busca


def test_texto_acima_do_teto_e_cortado_e_diz_que_foi(con, monkeypatch):
    monkeypatch.setattr(documentos_da_compra, "MAXIMO_DO_TEXTO", 50)
    _documento(con, "C-EDU", 9, "Anexo sem texto ainda.pdf", None)   # arquivo sem texto: a guarda não compara com um texto maior
    r = documentos_da_compra.gravar_texto(con, chave_compra="C-EDU", sequencial_documento=9, texto="abacate " * 20 + "caramujo")
    assert r["truncado"] is True and r["caracteres"] == 50
    assert _docs(con, "central@teste.invalid", "abacate")[0] == 1 and _docs(con, "central@teste.invalid", "caramujo")[0] == 0


def test_a_operacao_gravar_texto_recusa_campo_a_mais_e_a_lista_fechada_a_conhece(con):
    assert "documentos_da_compra.gravar_texto" in compras_banco.OPERACOES
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "documentos_da_compra.gravar_texto", {"chave_compra": "C-SAUDE", "sequencial_documento": 1, "texto": "x", "extra": 1})
    with pytest.raises(EventoInvalido):
        compras_banco.executar(con, "documentos_da_compra.gravar_texto", {"chave_compra": "C-NAO-EXISTE", "sequencial_documento": 1, "texto": "x"})


def test_arquivo_lido_antes_da_migracao_sem_texto_volta_para_leitura_e_o_com_texto_nao(con):
    # A fila só traz compra de órgão incluído na lista do cliente (19/12/2026): o órgão fictício entra como decisão de pessoa.
    con.execute("INSERT INTO orgao_do_cliente (cnpj, nome, situacao, motivo, origem, decidido_em) VALUES (%s, 'ORGAO DE TESTE', 'incluido', "
                "'órgão fictício do teste da busca', 'pessoa', '2026-12-19')", (ORGAO,))
    # C-SAUDE, C-EDU e C-LIGADA já têm arquivo com situação final e texto: nenhuma volta
    pendentes = documentos_da_compra.pendentes(con, 50)
    assert pendentes["total_pendentes"] == 0 or all(c["chave_compra"] not in ("C-SAUDE", "C-EDU", "C-LIGADA") for c in pendentes["compras"])
    _documento(con, "C-EDU", 3, "Anexo sem texto.pdf", None)
    pendentes = documentos_da_compra.pendentes(con, 50)
    edu = [c for c in pendentes["compras"] if c["chave_compra"] == "C-EDU"]
    assert len(edu) == 1 and [a["sequencial_documento"] for a in edu[0]["arquivos_lidos"]] == [1]   # só o 3 será lido de novo


# ---------------------------------------------------------------------------------------------------------
# 6- Número exato primeiro (caso real da tela, 18/12/2026: "42/2026" trazia 9 resultados e a 42/2026 não vinha no topo)

CHAVE_PNCP = "18715508000131-1-{:06d}/2026"


def _compras_do_caso_do_numero(con):
    with db.escrever(con):
        for chave, numero, processo, objeto in [
                (CHAVE_PNCP.format(1), "042", "246/2025", "Compra de zeros à esquerda"),
                (CHAVE_PNCP.format(175), "0042", "0174/2026", "Contratação de solução educacional"),
                (CHAVE_PNCP.format(195), "42", "176", "Aquisição de suplemento alimentar"),
                (CHAVE_PNCP.format(202), "019", "42/2026", "Obras do BRT"),
                (CHAVE_PNCP.format(142), "5", "9", "Compra cuja chave contém 142"),
                (CHAVE_PNCP.format(303), "142", "10", "Compra cujo número contém 42")]:
            _compra(con, chave, objeto, numero, SAUDE, processo=processo)


def test_numero_exato_vem_no_topo_com_ou_sem_zeros_e_o_resto_vem_depois_dizendo_o_campo(con):
    _compras_do_caso_do_numero(con)
    r = busca_do_piloto.buscar(con, _id(con, "central@teste.invalid"), "42/2026")
    compras = next(g for g in r["grupos"] if g["tipo"] == "compra")
    exatas = [i for i in compras["itens"] if i["acerto"] == "exato"]
    assert {i["titulo"] for i in exatas} == {"Aquisição de suplemento alimentar", "Contratação de solução educacional",
                                              "Compra de zeros à esquerda"}      # 42, 0042 e 042, ano 2026
    assert [i["acerto"] for i in compras["itens"]][:3] == ["exato"] * 3          # as três vêm antes de qualquer parcial
    parciais = {i["titulo"]: i["campo"] for i in compras["itens"] if i["acerto"] == "parcial"}
    assert parciais["Obras do BRT"] == "processo" and parciais["Compra cuja chave contém 142"] == "chave da compra"
    assert parciais["Compra cujo número contém 42"] == "número da compra"
    assert all(i["campo"] is None for i in exatas)


def test_numero_sem_ano_tambem_poe_o_exato_primeiro(con):
    _compras_do_caso_do_numero(con)
    compras = next(g for g in busca_do_piloto.buscar(con, _id(con, "central@teste.invalid"), "42")["grupos"] if g["tipo"] == "compra")
    assert [i["acerto"] for i in compras["itens"]][:3] == ["exato"] * 3


def test_contrato_com_a_chave_exata_vem_antes_do_que_so_contem_o_numero(con):
    with db.escrever(con):
        for sequencial in (142, 42, 242):
            chave = f"18715508000131-2-{sequencial:06d}/2026"
            con.execute("INSERT INTO contrato_do_cliente (fonte, chave_origem, cnpj_orgao, secretaria, objeto, valor, fornecedor, copiado_em, atualizado_em) "
                        "VALUES ('pncp', %s, %s, %s, 'Contrato de teste', 10, 'Fornecedor SA', %s, %s)", (chave, ORGAO, SAUDE, AGORA, AGORA))
            con.execute("INSERT INTO copia_do_contrato_do_cliente (fonte, chave_origem, contrato_fonte, contrato_chave, link, copiado_em, atualizado_em) "
                        "VALUES ('pncp', %s, 'pncp', %s, %s, %s, %s)", (chave, chave, f"https://x.invalid/{sequencial}", AGORA, AGORA))
    contratos = next(g for g in busca_do_piloto.buscar(con, _id(con, "central@teste.invalid"), "42/2026")["grupos"] if g["tipo"] == "contrato")
    assert [(i["numero"], i["acerto"], i["campo"]) for i in contratos["itens"]] == [
        ("18715508000131-2-000042/2026", "exato", None),
        ("18715508000131-2-000142/2026", "parcial", "chave do contrato"),
        ("18715508000131-2-000242/2026", "parcial", "chave do contrato")]


# ---------------------------------------------------------------------------------------------------------
# Parte com dados reais de Contagem (cópia local da leitura de 18/12/2026)

NOME_DO_ARQUIVO = re.compile(r"orgaos_(\d{14})_compras_(\d{4})_(\d+)_arquivos_(\d+)\.bin$")


ARQUIVOS_REAIS = [f"https:__pncp.gov.br_api_pncp_v1_orgaos_18715508000131_compras_2026_{n}.bin" for n in (
    "115_arquivos_1", "126_arquivos_1", "164_arquivos_2", "164_arquivos_3", "2_arquivos_9", "46_arquivos_1", "55_arquivos_1", "58_arquivos_1",
    "65_arquivos_1",                                      # os que têm "fotopolimerizável", "cremalheira", "extintor" e "bombas"
    "111_arquivos_1", "2_arquivos_10", "86_arquivos_1")]   # três editais da Secretaria de Saúde


@pytest.fixture(scope="module")
def textos_reais():
    """Os 12 arquivos reais acima, lidos pela mesma função que o leitor usa: {nome: (chave da compra, sequencial, texto)}."""
    achados: dict[str, tuple[str, int, str]] = {}
    for nome in ARQUIVOS_REAIS:
        caminho = PASTA_REAL / "arquivos_baixados" / nome
        achou = NOME_DO_ARQUIVO.search(nome)
        if caminho.exists() and achou:
            lido = regra.texto_do_arquivo(caminho.read_bytes())
            if lido.situacao is None:
                achados[nome] = (f"{achou.group(1)}-1-{int(achou.group(3)):06d}/{achou.group(2)}", int(achou.group(4)), lido.texto)
    return achados


@pytest.fixture
def con_real(con, textos_reais):
    compras = {c["chave_origem"]: c for c in json.loads((PASTA_REAL / "compras.json").read_text())}
    colunas = [r["column_name"] for r in con.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = 'compra_publicada_do_orgao'").fetchall()]
    with db.escrever(con):
        for c in compras.values():
            usadas = [k for k in c if k in colunas]
            con.execute(f"INSERT INTO compra_publicada_do_orgao ({', '.join(usadas)}) VALUES ({', '.join(['%s'] * len(usadas))})", [c[k] for k in usadas])
        for chave, sequencial, texto in textos_reais.values():
            if chave in compras:
                _documento(con, chave, sequencial, f"Edital {chave}-{sequencial}.pdf", texto)
    return con


@COPIA_REAL
def test_real_palavra_que_so_existe_dentro_do_edital(con_real):
    # "fotopolimerizável" (resina de uso odontológico) está no texto de um edital de Contagem e em nenhum título de compra, de plano ou de contrato
    r = busca_do_piloto.buscar(con_real, _id(con_real, "central@teste.invalid"), "fotopolimerizável")
    assert [g["total"] for g in r["grupos"]][:3] == [0, 0, 0]
    docs = r["grupos"][3]
    assert docs["total"] >= 1
    i = docs["itens"][0]
    assert i["compra"] and i["titulo"].startswith("Edital ") and i["acerto"] == "exato"
    a, b = i["destaque"]
    assert i["trecho"][a:b].lower() == "fotopolimerizável"


@COPIA_REAL
def test_real_singular_e_plural_nos_dois_sentidos(con_real, textos_reais):
    todos = [busca_do_piloto._dobrar(t) for _, _, t in textos_reais.values()]
    com_plural = [t for t in todos if re.search(r"\bbombas\b", t)]
    assert len(com_plural) == 3          # "bombas" está em três editais da cópia
    singular = busca_do_piloto.buscar(con_real, _id(con_real, "central@teste.invalid"), "bomba")["grupos"][3]
    plural = busca_do_piloto.buscar(con_real, _id(con_real, "central@teste.invalid"), "bombas")["grupos"][3]
    assert singular["total"] >= len(com_plural) and plural["total"] >= len(com_plural)     # um acha o outro
    achadas = {i["trecho"][i["destaque"][0]:i["destaque"][1]].lower() for i in singular["itens"] + plural["itens"] if i["destaque"]}
    assert "bombas" in achadas and achadas <= {"bomba", "bombas"}       # o singular digitado acha também o edital que só tem o plural
    # texto só com o singular: "extintor" no edital, procurado no plural
    ext = busca_do_piloto.buscar(con_real, _id(con_real, "central@teste.invalid"), "extintores")["grupos"][3]
    assert ext["total"] >= 1 and ext["itens"][0]["acerto"] in ("exato", "forma")


@COPIA_REAL
def test_real_erro_de_digitacao(con_real):
    # "cremaleira" é o erro comum de "cremalheira" (trava de pinça cirúrgica no edital)
    docs = busca_do_piloto.buscar(con_real, _id(con_real, "central@teste.invalid"), "cremaleira")["grupos"][3]
    assert docs["total"] >= 1 and docs["itens"][0]["acerto"] == "aproximado"
    i = docs["itens"][0]
    assert i["trecho"][i["destaque"][0]:i["destaque"][1]].lower() == "cremalheira"
    certo = busca_do_piloto.buscar(con_real, _id(con_real, "central@teste.invalid"), "cremalheira")["grupos"][3]
    assert certo["total"] == docs["total"] and certo["itens"][0]["acerto"] == "exato"


@COPIA_REAL
def test_real_sem_resultado_e_secretaria_so_com_o_que_e_dela(con_real):
    assert busca_do_piloto.buscar(con_real, _id(con_real, "central@teste.invalid"), "xyzzyqwerty")["grupos"][3] == {
        "tipo": "documento", "rotulo": "Documentos das compras", "total": 0, "itens": []}
    central = busca_do_piloto.buscar(con_real, _id(con_real, "central@teste.invalid"), "contratação")["grupos"][3]["total"]
    saude = busca_do_piloto.buscar(con_real, _id(con_real, "saude@teste.invalid"), "contratação")
    educ = busca_do_piloto.buscar(con_real, _id(con_real, "educ@teste.invalid"), "contratação")
    assert 0 < saude["grupos"][3]["total"] < central and educ["grupos"][3]["total"] < central
    assert {i["secretaria"] for i in saude["grupos"][3]["itens"]} <= {SAUDE}
    assert {i["secretaria"] for i in educ["grupos"][3]["itens"]} <= {EDUCACAO}


@COPIA_REAL
def test_real_numero_42_de_2026_traz_as_exatas_no_topo(con_real):
    r = busca_do_piloto.buscar(con_real, _id(con_real, "central@teste.invalid"), "42/2026")
    compras = next(g for g in r["grupos"] if g["tipo"] == "compra")
    assert compras["total"] == 6                                            # os mesmos 6 da tela de 18/12, agora em outra ordem
    ordem = [i["acerto"] for i in compras["itens"]]
    assert ordem == sorted(ordem, key=lambda a: a != "exato") and ordem.count("exato") == 3
    assert {i["numero"] for i in compras["itens"][:3]} == {"42/2026", "0042/2026", "042/2026"}
    assert all(i["campo"] for i in compras["itens"][3:])                    # cada parcial diz em que campo casou


# ---------------------------------------------------------------------------------------------------------
# A tela mostra a compra, o documento e o trecho com a palavra em destaque

def test_a_tela_mostra_o_documento_a_compra_o_trecho_marcado_e_o_campo_do_resultado_parcial():
    from contato import busca_na_tela
    doc = {"tipo": "documento", "titulo": "Edital 7.pdf", "compra": "Compra de <b>luvas</b>", "secretaria": SAUDE, "valor": None, "numero": "7/2026",
           "trecho": "… entrega das luvas cirúrgicas em até 10 dias …", "destaque": [14, 19], "acerto": "exato", "link": "https://portal.invalid/x"}
    html = busca_na_tela._linha_do_resultado(doc)
    assert "<mark>luvas</mark>" in html and "Edital 7.pdf" in html and "Compra 7/2026" in html and "Compra: Compra de &lt;b&gt;luvas&lt;/b&gt;" in html
    parcial = {"tipo": "compra", "titulo": "Obras", "secretaria": SAUDE, "valor": None, "numero": "019/2026", "acerto": "parcial", "campo": "processo"}
    assert "achou em: processo" in busca_na_tela._linha_do_resultado(parcial)
    assert "parecido com o que você digitou" in busca_na_tela._linha_do_resultado({**parcial, "acerto": "aproximado", "campo": None})
