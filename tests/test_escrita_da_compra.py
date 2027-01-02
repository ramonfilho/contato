"""O formato único do termo e do estudo, e o conversor das duas versões do programa que escreve (contato/escrita_da_compra.py, 31/12/2026).

A compra daqui é inventada. As 28 compras de teste das duas versões não entram no repositório: a prova com elas roda no Mac.
"""
import json

import pytest

from contato import anexo_do_termo, escrita_da_compra as escrita, ficha_guardada, leitura_do_termo, modelo_de_documento
from contato.documento_em_pdf import blocos
from contato.escrita_da_compra import ESTUDO, TERMO, EscritaInvalida
from tests.test_compra_em_andamento import abrir, banco, certo, com_precos, escolher, piloto, quem  # noqa: F401

SEM_IA = """TERMO DE REFERÊNCIA

Objeto: Compra de vaso de barro.
Órgão: Secretaria Municipal de Exemplo.

1. OBJETO

1.1. Este termo trata da compra de vaso de barro.

1.2. As quantidades estão na tabela.

Item | Descrição | Unidade | Quantidade
1 | Vaso pequeno | unidade | 40
2 | Vaso grande | unidade | 10

1.3. O fornecimento é parcelado.

2. EXECUÇÃO DO OBJETO

2.1. O prazo de entrega é de [PREENCHER, pergunta 2: prazo], contado da ordem. Conferir na pergunta 2.

2.2 RECEBIMENTO

2.2.1. A empresa troca o vaso quebrado em até 5 (cinco) dias úteis, contados do aviso (sugestão: é o prazo mais comum em compras de Contagem, em 4 de 8 compras lidas).

2.2.2. A empresa tem estas obrigações:

   a) Entregar no lugar certo.
   b) Trocar o que quebrar.

3. GESTOR E FISCAL DA CONTRATAÇÃO

3.1. Gestor: [PREENCHER: nome, cargo e matrícula]. Fiscal: [PREENCHER: nome, cargo e matrícula].

4. ESTIMATIVA DO VALOR DA CONTRATAÇÃO

4.1. O valor estimado é [ESCOLHER, pergunta 1: R$ 900,00 ou R$ 950,00].

Item | Descrição | Unidade | Quantidade | Valor de um | Valor total
1 | Vaso pequeno | unidade | 40 | R$ 10,00 | R$ 400,00
2 | Vaso grande | unidade | 10 | [R$ 50,00 ou R$ 55,00] | [R$ 500,00 ou R$ 550,00]
TOTAL | R$ 900,00

4.2. A conta é a quantidade vezes o valor de um.
"""
LISTA_SEM_IA = """1. Qual valor vale? ( ) R$ 900,00, edital e portal ( ) R$ 950,00, estudo (Onde: termo, parte 4.)
2. Qual é o prazo de entrega? (Onde: termo, parte 2.)
3. A lista dos preços está no processo? ( ) Sim ( ) Não
"""
COM_IA_ESTUDO = """PREFEITURA MUNICIPAL DE CONTAGEM

ESTUDO TÉCNICO PRELIMINAR

Compra de vaso de barro

1. DESCRIÇÃO DA NECESSIDADE
1.1. A praça ficou sem vasos.
1.2. Uso de verba da União: [ABERTO 2: há verba da União].

2. ESTIMATIVA DAS QUANTIDADES

2.1. Memória de cálculo:

Item | Origem | Quantidade
1 | Praça | [ABERTO 1: quantidade de vasos]
Total | | [ABERTO 1: quantidade de vasos]

2.2. A quantidade final é [ABERTO 1: quantidade de vasos].
"""
COM_IA_TERMO = """TERMO DE REFERÊNCIA

1. CONDIÇÕES GERAIS DA CONTRATAÇÃO

1.1. Objeto. Compra de [ABERTO 1: quantidade de vasos] de barro.

1.2. A vigência é de [ABERTO 3: prazo de vigência]. A ata vale por 1 ano, prorrogável por mais 1 ano (sugestão: Lei nº 14.133/2021 (art. 84)).

2. ESTIMATIVAS DO VALOR DA CONTRATAÇÃO

Item | Preço unitário | Total
1 | [ABERTO 4: preço unitário] | [ABERTO 4: total do item]
2 | [ABERTO 4: preço unitário] | [ABERTO 4: total do item]

2.1. Fonte dos preços: [ABERTO: fonte dos preços].

3. RESPONSÁVEL PELA ELABORAÇÃO

Nome: [ABERTO: nome]
Matrícula: [ABERTO: matrícula]
"""
LISTA_COM_IA = """1. [quantidade] O pedido diz 50, e a conta dá 48. Qual vale: (a) 50, informando o motivo (b) 48 {quantidade de vasos = 48 vasos} (c) outro número? Se mudar, o total será recalculado.
2. Há verba da União nesta compra? (sim ou não)
3. [prazo] Por quanto tempo vale o contrato? (a) 12 meses, o mais comum em Contagem (b) 24 meses, com entrega em 12 (c) outro prazo
4. [preço] Qual preço vale? (a) o do estudo, ou (b) outro
"""


def sem_ia():
    return escrita.converter({TERMO: SEM_IA}, LISTA_SEM_IA)[TERMO]


def com_ia():
    return escrita.converter({ESTUDO: COM_IA_ESTUDO, TERMO: COM_IA_TERMO}, LISTA_COM_IA)


def test_a_versao_sem_ia_vira_partes_com_a_chave_que_o_edital_le():
    e = sem_ia()
    assert [(p["ordem"], p["chave"], p["titulo"]) for p in e["partes"]] == [
        (1, "objeto", "OBJETO"), (2, "execucao", "EXECUÇÃO DO OBJETO"), (3, "gestao_e_fiscalizacao", "GESTOR E FISCAL DA CONTRATAÇÃO"), (4, "valor_estimado", "ESTIMATIVA DO VALOR DA CONTRATAÇÃO")]
    # o nome do documento já sai no cabeçalho do papel, e o resto da abertura fica no alto da primeira parte
    assert e["partes"][0]["texto"].startswith("Objeto: Compra de vaso de barro.\nÓrgão: Secretaria Municipal de Exemplo.\n\n1.1. Este termo")
    # cada alínea é um parágrafo, e a frase que mandava conferir a lista saiu
    assert "\n\na) Entregar no lugar certo.\n\nb) Trocar" in e["partes"][1]["texto"]
    assert "pergunta" not in json.dumps(e["partes"], ensure_ascii=False)
    assert leitura_do_termo.pelo_programa(e["partes"], {"titulo": "", "itens": []}).blocos["execucao"]


def test_a_linha_do_total_fecha_com_as_colunas_e_nenhum_quadro_sai_do_lugar():
    parte = sem_ia()["partes"][3]
    (quadro,) = parte["quadros"]
    assert quadro["titulo"] == "Quadro do item 4.1"
    assert quadro["linhas"][-1] == ["TOTAL", "", "", "", "", "R$ 900,00"]
    antes, no_meio, depois = escrita.em_ordem(parte["texto"], parte["quadros"])
    assert antes.startswith("4.1.") and no_meio is quadro and depois.startswith("4.2.")


def test_a_linha_com_celula_a_mais_nao_perde_nada():
    (quadro,) = escrita.converter({TERMO: "1. OBJETO\n\n1.1. Itens:\n\n| A | B |\n|---|---|\n| 1 | 2 | 3 |\n"}, "")[TERMO]["partes"][0]["quadros"]
    assert quadro == {"titulo": "Quadro do item 1.1", "cabeca": ["A", "B", ""], "linhas": [["1", "2", "3"]]}


def test_o_documento_de_hoje_continua_com_os_quadros_no_fim():
    q = {"titulo": "Itens da contratação", "cabeca": ["A"], "linhas": [["1"]]}
    assert escrita.em_ordem("Um.\n\nDois.", [q]) == ["Um.\n\nDois.", q]
    assert escrita.em_ordem("Um.", []) == ["Um."] and escrita.em_ordem("", [q]) == [q]
    # a pessoa apagou o item: o quadro dele não some
    assert escrita.em_ordem("1.1. Um.", [{**q, "titulo": "Quadro do item 1.2"}])[-1]["linhas"] == [["1"]]


def test_o_lugar_aberto_diz_sozinho_o_que_falta():
    assert list(escrita.lugares(sem_ia()["partes"])) == [
        "prazo (Execução do objeto)", "nome, cargo e matrícula (Gestor)", "nome, cargo e matrícula (Fiscal)",
        "a escolha: R$ 900,00 ou R$ 950,00", "a escolha: R$ 50,00 ou R$ 55,00", "a escolha: R$ 500,00 ou R$ 550,00"]
    termo = list(escrita.lugares(com_ia()[TERMO]["partes"]))
    # o preço de cada item é um dado. A quantidade que se repete no texto é um dado só
    assert "preço unitário, item 1" in termo and "preço unitário, item 2" in termo
    assert "nome (Responsável pela elaboração)" in termo
    assert escrita.lugares(com_ia()[ESTUDO]["partes"])["quantidade de vasos"] == [2]


def test_a_sugestao_sai_do_texto_e_guarda_a_frase_o_valor_e_a_origem():
    (s,) = sem_ia()["sugestoes"]
    assert s["valor"] == "5 (cinco) dias úteis" and s["origem"].startswith("é o prazo mais comum") and "sugestão" not in s["trecho"]
    (duas,) = com_ia()[TERMO]["sugestoes"]
    assert duas["origem"] == "Lei nº 14.133/2021 (art. 84)"
    assert duas["valor"] == duas["trecho"]                       # "1 ano" aparece duas vezes na frase, e trocar um deles seria chute


def test_a_pergunta_diz_onde_a_resposta_entra_e_o_que_cada_opcao_poe():
    valor, prazo, lista = sem_ia()["perguntas"]
    assert valor["opcoes"][0] == {"rotulo": "R$ 900,00, edital e portal", "entra": {valor["lugares"][0]: "R$ 900,00"}, "pede": []}
    assert prazo["opcoes"] == [] and prazo["partes"] == [2]
    assert lista["lugares"] == [] and [o["rotulo"] for o in lista["opcoes"]] == ["Sim", "Não"]          # sem lugar no texto, é só um aviso
    quantidade, verba = com_ia()[ESTUDO]["perguntas"]
    assert quantidade["assunto"] == "quantidade" and quantidade["texto"].endswith("Qual vale? Se mudar, o total será recalculado.")
    assert [(o["rotulo"], o["entra"], len(o["pede"])) for o in quantidade["opcoes"]] == [
        ("50, informando o motivo", {}, 1), ("48", {"quantidade de vasos": "48 vasos"}, 0), ("outro número", {}, 1)]
    assert [o["entra"] for o in verba["opcoes"]] == [{"há verba da União": "Sim"}, {"há verba da União": "Não"}]


def test_na_duvida_a_opcao_pede_em_vez_de_escrever():
    _, prazo, preco = com_ia()[TERMO]["perguntas"]
    assert [bool(o["entra"]) for o in prazo["opcoes"]] == [True, False, False]                          # "24 meses, com entrega em 12" não é um valor só
    assert all(not o["entra"] and len(o["pede"]) == 4 for o in preco["opcoes"])


def test_a_pergunta_do_estudo_nao_conta_de_novo_no_termo():
    juntas = com_ia()
    assert [(p["numero"], p["ja_feita"]) for p in juntas[TERMO]["perguntas"]] == [(1, True), (3, False), (4, False)]
    # o termo escrito dias depois, sozinho, dá o mesmo
    sozinho = escrita.converter({TERMO: COM_IA_TERMO}, LISTA_COM_IA, ja_feitas=juntas[ESTUDO]["perguntas"])[TERMO]
    assert sozinho == juntas[TERMO]


def test_o_limite_vem_da_configuracao_e_o_lugar_continua_aberto(monkeypatch):
    termo = com_ia()[TERMO]
    assert escrita.limites() == (5, 5) and escrita.no_limite(termo) == termo
    monkeypatch.setenv(escrita.VARIAVEL_POR_DOCUMENTO, "1")
    cortada = escrita.no_limite(termo)
    assert [p["numero"] for p in cortada["perguntas"]] == [1, 3] and cortada["partes"] == termo["partes"]
    assert [p["numero"] for p in escrita.no_limite(termo, ja_na_compra=2, teto=(3, 3))["perguntas"]] == [1, 3]
    monkeypatch.setenv(escrita.VARIAVEL_POR_DOCUMENTO, "muitas")
    assert escrita.limites() == (5, 5)


def test_a_resposta_entra_no_texto_e_na_celula_e_a_pergunta_nao_volta():
    juntas = com_ia()
    quantidade = juntas[ESTUDO]["perguntas"][0]
    respostas = {quantidade["id"]: {"opcao": 1, "valores": {}}}
    estudo, termo = (escrita.com_respostas(juntas[t], respostas) for t in (ESTUDO, TERMO))
    assert estudo["partes"][1]["quadros"][0]["linhas"] == [["1", "Praça", "48 vasos"], ["Total", "", "48 vasos"]]
    assert estudo["partes"][1]["texto"].endswith("A quantidade final é 48 vasos.")
    assert "Compra de 48 vasos de barro." in termo["partes"][0]["texto"]
    assert [p["numero"] for p in estudo["perguntas"]] == [2] and [p["numero"] for p in termo["perguntas"]] == [3, 4]
    escrita.conferir(estudo)
    escrita.conferir(termo)
    assert "[FALTA: quantidade de vasos]" in juntas[TERMO]["partes"][0]["texto"]                         # a escrita de antes não muda


def test_a_resposta_pela_metade_deixa_a_pergunta_com_o_que_falta():
    termo = com_ia()[TERMO]
    preco = termo["perguntas"][-1]
    depois = escrita.com_respostas(termo, {preco["id"]: {"opcao": 1, "valores": {"preço unitário, item 1": "R$ 10,00"}}})
    assert depois["perguntas"][-1]["lugares"] == ["total do item, item 1", "preço unitário, item 2", "total do item, item 2"]
    escrita.conferir(depois)


@pytest.mark.parametrize("estraga, diz", [
    (lambda e: e["partes"][0].update(ordem=2), "ordem das partes"), (lambda e: e["partes"][0].update(texto="[ABERTO 1: x]"), "marca de quem escreveu"),
    (lambda e: e["partes"][3]["quadros"][0]["linhas"].append(["1"]), "nao fecha"), (lambda e: e["sugestoes"][0].update(valor="9 dias"), "nao esta no texto"),
    (lambda e: e["perguntas"][0].update(lugares=["outro"]), "lugar que nao existe"), (lambda e: e["perguntas"][0]["opcoes"][0].update(entra={}), "esquece um lugar")])
def test_a_escrita_que_nao_fecha_e_recusada(estraga, diz):
    e = sem_ia()
    estraga(e)
    with pytest.raises(EscritaInvalida, match=diz):
        escrita.conferir(e)


def test_o_que_nao_e_documento_e_recusado_e_a_falha_pequena_nao_derruba():
    for documentos in ({}, {TERMO: "Não consegui escrever."}, {"edital": SEM_IA}):
        with pytest.raises(EscritaInvalida):
            escrita.converter(documentos, "")
    e = escrita.converter({TERMO: "1. OBJETO (Lei nº 14.133/2021)\n\n2. REQUISITOS DA CONTRATAÇÃO\n\n1. item de lista\n\nPrazo: [ABERTO]."}, "sem número")[TERMO]
    assert [p["texto"] for p in e["partes"]] == ["[FALTA: o texto desta parte]", "1. item de lista\n\nPrazo: [FALTA: dado (Prazo)]."]


def test_as_chaves_sao_as_do_modelo_de_contagem():
    usados = {"termo_saude", "termo_obras_e_engenharia", "termo_formato_da_lei", "estudo_saude", "estudo_obras_e_engenharia"}
    diferentes = {(m["id"], s["chave"]) for m in modelo_de_documento.carregar()["modelos"] if m["id"] in usados for s in m["secoes"]
                  if escrita.chave_do_titulo(s["titulo"], ESTUDO if m["id"].startswith("estudo") else TERMO) != s["chave"]}
    assert diferentes == {("termo_formato_da_lei", "obrigacoes_do_contratante")}                       # o edital reparte a seção das obrigações pelo lado de cada uma


def test_a_escrita_nova_nasce_desligada(monkeypatch):
    monkeypatch.delenv(escrita.VARIAVEL_DA_VERSAO, raising=False)
    assert escrita.versao() == ""
    for dita, vale in (("desligada", ""), ("SEM_IA", ""), ("sem_ia", "sem_ia"), ("agente_redator", "agente_redator")):
        monkeypatch.setenv(escrita.VARIAVEL_DA_VERSAO, dita)
        assert escrita.versao() == vale


def test_a_ficha_guarda_as_perguntas_sem_perder_o_que_tinha():
    juntas = com_ia()
    ficha = escrita.na_ficha({"regras": {}, "decide": {"amostra": {"texto": "x"}}, "respostas": {"p-1": {"opcao": 0, "valores": {}}}}, ESTUDO, juntas[ESTUDO])
    ficha = escrita.na_ficha(ficha, TERMO, juntas[TERMO])
    assert escrita.da_ficha(ficha, ESTUDO)["perguntas"] == juntas[ESTUDO]["perguntas"] and escrita.da_ficha(ficha, TERMO)["sugestoes"] == juntas[TERMO]["sugestoes"]
    assert ficha["respostas"] and ficha["decide"]["amostra"]
    assert escrita.da_ficha({}, TERMO) == escrita.da_ficha(None, TERMO) == {"perguntas": [], "sugestoes": []}
    assert ficha_guardada.comparar(ficha, ficha) == []


def test_o_documento_entra_no_banco_pelas_operacoes_de_hoje(quem):  # noqa: F811
    """O caminho de QUEM GRAVA, como o módulo o descreve, com a função do banco e o usuário restrito."""
    compra = abrir(quem["saude"])
    escolher(quem["saude"], compra)
    com_precos(quem["saude"], compra)
    comum = {"usuario_id": quem["saude"], "documento_id": certo("documento.comecar", usuario_id=quem["saude"], processo_id=compra, tipo=ESTUDO)["documento_id"]}
    e = com_ia()[ESTUDO]
    certo("documento.partes", **comum, redator="Versão de teste", partes=escrita.lista_das_partes(e))
    for p in escrita.partes_prontas(e):
        certo("documento.gravar_parte", **comum, ordem=p["ordem"], estado="escrevendo")
        assert certo("documento.gravar_parte", **comum, **p) == {"gravada": True, "parar": False}
    certo("documento.guardar_ficha", **comum, ficha=escrita.na_ficha({}, ESTUDO, e))
    assert certo("documento.terminar", **comum)["terminou"] is True
    lido = certo("documento.ler", usuario_id=quem["saude"], processo_id=compra, tipo=ESTUDO)["partes"]
    assert [(p["titulo"], p["texto"], p["quadros"]) for p in lido] == [(p["titulo"], p["texto"], p["quadros"]) for p in e["partes"]]
    ficha = certo("documento.ler_ficha", usuario_id=quem["saude"], processo_id=compra)["ficha"]
    assert escrita.da_ficha(ficha, ESTUDO) == {"perguntas": e["perguntas"], "sugestoes": e["sugestoes"]}


def test_a_tela_o_papel_e_o_anexo_do_edital_leem_as_partes():
    for p in sem_ia()["partes"]:
        assert blocos(p["texto"])
    assert [t for _, t, _, _ in anexo_do_termo.partes(sem_ia()["partes"])][0] == "Anexo I, item 1: Objeto"


def test_a_opcao_so_preenche_o_lugar_que_ela_nomeia_sem_duvida():
    lista = LISTA_COM_IA.replace("(a) o do estudo, ou", "(a) o do estudo {preço unitário, item 1 = R$ 10,00} {total do item = R$ 400,00}, ou")
    opcao = escrita.converter({TERMO: COM_IA_TERMO}, lista)[TERMO]["perguntas"][-1]["opcoes"][0]
    assert opcao["rotulo"] == "o do estudo" and opcao["entra"] == {"preço unitário, item 1": "R$ 10,00"}          # há dois totais, e ela não diz qual
