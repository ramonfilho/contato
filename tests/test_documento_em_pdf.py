"""O PDF dos documentos da compra: o texto é o mesmo da tela, as tabelas saem inteiras, o rascunho é marcado e o arquivo com todos leva só o que já foi enviado.
Quem lê o PDF aqui é o pdfium, o leitor do Chrome, e não o programa que escreveu o arquivo."""
from __future__ import annotations

import base64
import datetime as dt
import io
import re
import time
import zipfile
from html.parser import HTMLParser
from unittest.mock import Mock

import pytest

from contato import baixar_documentos, complemento_do_pedido, documento_em_pdf, tela_do_documento
from contato import escrita_em_pdf as escrita
from contato import tela_da_compra as tc
from contato import tela_do_piloto as tela

pdfium = pytest.importorskip("pypdfium2")
DIA = dt.datetime(2027, 1, 4, 9, 0, tzinfo=documento_em_pdf.FUSO)
SEI = "1.13.007153/2027-1"
CABECA = ["Item", "Descrição", "Quantidade", "Preço de cada um", "Total"]


def compra(etapa: str = "estudo-tecnico", secretaria: str = "Secretaria Municipal de Educação", andamentos: tuple = (), **documentos: str) -> dict:
    return {"processo": {"id": 5, "referencia": "Pedido 2027/0005", "titulo": "Café para as escolas", "secretaria": secretaria, "etapa": etapa, "criado_em": "2027-01-04T08:00:00-03:00", "aberto_por": 7},
            "modelo": {"origem": "sem_modelo", "escolhida_em": "2027-01-04T08:10:00-03:00", "usuario_id": 7}, "movimentos": [], "ultimo_movimento": 0, "precos": None, "itens": [
                {"id": 1, "texto": "Café torrado", "quantidade": "4000", "unidade": "Pacote", "codigo": "463774", "descricao": "Café torrado e moído"}],
            "andamentos": [{"etapa": e, "acao": a, "por": p, "usuario_id": 7, "feito_em": "2027-01-04T08:30:00-03:00", "motivo": None, "depois_do_movimento": 0} for e, a, p in andamentos],
            "documentos": {t: {"id": n, "estado": e, "faltas": 0, "partes": 1, "prontas": 1, "corrigidas": 0, "versao": 1, "terminou_em": "2027-01-04T08:20:00-03:00"} for n, (t, e) in enumerate(documentos.items(), 1)},
            "campos": {"estudo-tecnico": {"responsavel": "Ana Beatriz Moura", "processo_no_sei": SEI}}, "campos_gravados": [], "aprovadores": {},
            "pessoas": {"7": {"nome": "Ana Beatriz Moura", "papel": "secretaria", "matricula": "137.890-9", "cargo": "Assessora"}}}


def parte(ordem: int, titulo: str, texto: str, *quadros: dict) -> dict:
    return {"ordem": ordem, "titulo": titulo, "texto": texto, "quadros": list(quadros), "id": ordem, "estado": "pronta", "por": "sistema", "quem": "", "gravada_em": "2027-01-04T08:20:00-03:00",
            "avisos": [], "exigencias": []}


def partes() -> list[dict]:
    longo = "A contratada entrega os itens em até 10 dias úteis, contados da ordem de fornecimento, conforme a Lei nº 14.133, de 2021, o art. 75 e o § 2º do decreto municipal 846/2023. " * 5
    linhas = [[n, f"Café torrado e moído número {n}, pacote de 500 g, embalado a vácuo, com validade mínima de 12 meses", "4.000", "R$ 29,33", "R$ 117.320,00"] for n in range(1, 61)]
    return [parte(1, "Objeto da compra", f"{longo}\n\nO valor é de R$ 1.760.416,80 ([FALTA: a dotação orçamentária]), com umidade ≤ 5 %.\nSegunda linha do mesmo parágrafo: “aspas”, 25 °C, µg/m³ e ½."),
            parte(2, "Condições", f"- {longo}\n- O prazo é [FALTA: o prazo de entrega].\n- Item curto", {"titulo": "Itens da compra", "cabeca": CABECA, "linhas": linhas}),
            parte(3, "Prazos", "", {"titulo": "Cronograma", "cabeca": ["Etapa", "Dia"], "linhas": [["Entrega", "[FALTA: o dia da entrega]"], ["Pagamento", None]]}), parte(4, "Fim", longo)]


class DaTela(HTMLParser):
    """O texto que a pessoa lê na página: os títulos, os parágrafos e os quadros."""
    def __init__(self) -> None:
        super().__init__()
        self.texto: list[str] = []

    def handle_data(self, dado: str) -> None:
        self.texto.append(dado)

    def handle_endtag(self, nome: str) -> None:
        self.texto.append(" " if nome in ("p", "li", "td", "th", "h2", "caption") else "")

    def handle_starttag(self, nome: str, _: object) -> None:
        self.texto.append(" " if nome in ("br", "caption") else "")


def na_tela(ps: list[dict]) -> str:
    leitor = DaTela()
    leitor.feed("".join(tela_do_documento._parte(p, {"base": "", "cascata": {}, "compra": compra(), "tipo": "estudo_tecnico", "de": "", "ligado": True, "pode": False}) for p in ps))
    return " ".join("".join(leitor.texto).split())


def paginas(dados: bytes, inteira: bool = False) -> list[str]:
    """O texto de cada página, na ordem em que está escrito. Sem `inteira`, fica fora o alto e o pé, que se repetem."""
    saida = []
    for p in pdfium.PdfDocument(dados):
        larga, alta = p.get_size()
        t = p.get_textpage()
        saida.append(" ".join((t.get_text_range() if inteira else t.get_text_bounded(left=0, right=larga, bottom=escrita.PE - 8, top=alta - escrita.ALTO + 4)).split()))
    return saida


def do_documento(dados: bytes, cabecas: list[list[str]]) -> str:
    """O texto do documento, sem a faixa do nome, sem a cabeça da tabela que volta em cada página e sem os campos de assinatura."""
    lidas = paginas(dados)
    for cabeca in map(" ".join, cabecas):
        lidas = [lidas[0]] + [p.removeprefix(cabeca).strip() for p in lidas[1:]]
    inteiro = " ".join(lidas)
    return inteiro[inteiro.index("1. "):inteiro.rindex("Contagem, ____")].strip()


def test_o_texto_do_pdf_e_o_mesmo_da_tela():
    ps = partes()
    dados = documento_em_pdf.pdf({"compra": compra(estudo_tecnico="pronto"), "partes": ps}, "estudo_tecnico", agora=DIA)
    tela_, papel = na_tela(ps), do_documento(dados, [CABECA])
    assert "Falta a dotação orçamentária" in papel and "Falta o dia da entrega" in papel and "FALTA:" not in papel
    assert papel.split() == tela_.split()              # palavra por palavra, na mesma ordem


def test_o_endereco_comprido_e_a_letra_que_a_fonte_nao_tem_se_copiam_iguais():
    texto = "Veja " + "https://www.contagem.mg.gov.br/" + "editais-de-2027/" * 12 + " e marque ☐ no pré‑requisito."
    dados = documento_em_pdf.pdf({"compra": compra(estudo_tecnico="pronto"), "partes": [parte(1, "Onde", texto)]}, "estudo_tecnico", agora=DIA)
    assert re.sub(r"\s", "", do_documento(dados, [])) == re.sub(r"\s", "", f"1. Onde{texto}")


def test_a_linha_da_tabela_nao_se_parte_e_a_cabeca_volta_em_cada_pagina():
    dados = documento_em_pdf.pdf({"compra": compra(estudo_tecnico="pronto"), "partes": partes()}, "estudo_tecnico", agora=DIA)
    vistas = 0
    for p in paginas(dados):
        for n in re.findall(r"moído número (\d+),", p):
            vistas += 1
            assert f"{n} Café torrado e moído número {n}, pacote de 500 g, embalado a vácuo, com validade mínima de 12 meses 4.000 R$ 29,33 R$ 117.320,00" in p and " ".join(CABECA) in p
    assert vistas == 60


def test_a_linha_mais_alta_que_a_pagina_continua_na_seguinte_sem_perder_texto():
    linhas = [["1", " ".join(f"palavra{n}" for n in range(2600))]]
    dados = documento_em_pdf.pdf({"compra": compra(estudo_tecnico="pronto"), "partes": [parte(1, "Itens", "", {"titulo": "Q", "cabeca": ["Item", "Descrição"], "linhas": linhas})]}, "estudo_tecnico", agora=DIA)
    assert [int(n) for n in re.findall(r"palavra(\d+)", " ".join(paginas(dados)))] == list(range(2600)) and len(paginas(dados)) > 2


def test_a_tabela_larga_ganha_folha_deitada_e_o_texto_volta_para_a_folha_em_pe():
    larga = {"titulo": "Preços", "cabeca": [f"Coluna {n}" for n in range(11)], "linhas": [[f"valor {n}" for n in range(11)]] * 3}
    dados = documento_em_pdf.pdf({"compra": compra(estudo_tecnico="pronto"), "partes": [parte(1, "A", "Um texto."), parte(2, "B", "", larga), parte(3, "C", "Outro texto.")]}, "estudo_tecnico", agora=DIA)
    assert [p.get_size()[0] > p.get_size()[1] for p in pdfium.PdfDocument(dados)] == [False, True, False] and "2. B Preços Coluna 0" in paginas(dados)[1]


@pytest.mark.parametrize("etapa,andamentos,rascunho", [("estudo-tecnico", (), True), ("estudo-tecnico", (("estudo-tecnico", "enviou", "secretaria"),), False),
                                                      ("estudo-tecnico", (("estudo-tecnico", "enviou", "secretaria"), ("estudo-tecnico", "devolveu", "compras")), True), ("requisicao", (), False)])
def test_so_o_que_nao_foi_enviado_leva_a_palavra_rascunho(etapa, andamentos, rascunho):
    dados = documento_em_pdf.pdf({"compra": compra(etapa, andamentos=andamentos, estudo_tecnico="pronto"), "partes": partes()}, "estudo_tecnico", agora=DIA)
    for n, p in enumerate(lidas := paginas(dados, inteira=True), 1):
        assert ("Rascunho" in p) is rascunho and "RASCUNHO" not in p          # a palavra grande do fundo é desenho, e não entra no que a pessoa copia
        assert "PREFEITURA MUNICIPAL DE CONTAGEM SECRETARIA MUNICIPAL DE EDUCAÇÃO" in p and f"Página {n} de {len(lidas)}" in p


def test_quem_assina_cada_documento_e_o_alto_do_edital():
    fim = lambda tipo, **c: paginas(documento_em_pdf.pdf({"compra": compra("publicacao-e-disputa", **c, **{tipo: "pronto"}), "partes": partes()[:1]}, tipo, agora=DIA), inteira=True)
    estudo = fim("estudo_tecnico")
    assert "Responsável pela elaboração Nome: Ana Beatriz Moura Matrícula: 137.890-9 Assessora Secretário(a) Municipal de Educação Nome: Matrícula:" in estudo[-1]
    assert f"ESTUDO TÉCNICO PRELIMINAR Pedido 2027/0005 Processo no SEI: {SEI}" in estudo[0]
    assert "SECRETARIA MUNICIPAL DE LICITAÇÃO E CONTRATOS Subsecretaria de Licitação e Contratos" in fim("edital")[0] and "Secretário(a) Municipal de Licitação e Contratos" in fim("edital")[-1]
    assert "SECRETARIA MUNICIPAL DE SAÚDE" in fim("edital", secretaria="Secretaria Municipal de Saúde")[0]
    assert re.search("Contratante.*Contratada.*Testemunha.*Testemunha", fim("minuta_do_contrato")[-1])


def test_sessenta_paginas_saem_em_menos_de_tres_segundos():
    muitas = [parte(n, f"Parte {n}", p["texto"] * 3, *p["quadros"]) for n, p in enumerate(partes() * 12, 1)]
    comeco = time.perf_counter()
    dados = documento_em_pdf.pdf({"compra": compra(estudo_tecnico="pronto"), "partes": muitas}, "estudo_tecnico", agora=DIA)
    assert time.perf_counter() - comeco < 3 and len(pdfium.PdfDocument(dados)) >= 60 and len(dados) < 1_000_000


def baixa(c: dict | None, tipo: str) -> dict:
    fonte = Mock()
    fonte.compra.return_value = c
    fonte.documento.side_effect = lambda _, __, t: {"compra": c, "documento": c["documentos"].get(t), "partes": [parte(1, "O pedido", "Quem pede: Meio Ambiente.")] if t == "requisicao" else partes()}
    return baixar_documentos.atender(tela, "GET", {"processo": "5", "tipo": tipo}, {}, fonte, 7, lambda: {"prefeitura": {"nome": "Contagem"}, "usuario": {"papel": "secretaria", "nome": "Ana"}}, "", "")


def test_baixar_um_e_baixar_todos_os_prontos():
    c = compra("requisicao", estudo_tecnico="pronto", termo_de_referencia="pronto", requisicao="pronto")
    um = baixa(c, "requisicao")
    assert um["headers"]["content-type"] == "application/pdf" and "%28rascunho%29.pdf" in um["headers"]["content-disposition"] and base64.b64decode(um["body"]).startswith(b"%PDF-1.7")
    nomes = lambda r: zipfile.ZipFile(io.BytesIO(base64.b64decode(r["body"]))).namelist()  # noqa: E731
    # o pedido com campo vazio não sai em PDF, e o pé da lista diz isso e leva até ele. Os outros saem
    assert nomes(baixa(c, "todos")) == ["1 Estudo Técnico Preliminar.pdf", "2 Termo de Referência.pdf"]
    pe = baixar_documentos.bloco_de_baixar("", c)
    assert "Ainda não sai em PDF, porque falta preencher:" in pe and "/completar?processo=5#primeiro-vazio" in pe and "para pôr no SEI: Estudo técnico e Termo de referência." in pe
    comum = {"origem": "Escrito por quem fez o pedido.", "confirmado": True, "usuario_id": 7, "gravado_em": "2027-01-04T08:05:00-03:00", "item_id": None}
    c["pedido"] = complemento_do_pedido.no_formato([{**comum, "assunto": a, "valor": v} for a, v in (
        ("motivo", {"motivo": "A unidade nova precisa.", "data": "2027-03-15"}), ("plano", {"no_plano": True}), ("dotacao", {"codigo": "1131.10.301.0016.2110.33903000"}),
        ("entrega", {"endereco": "Rua A, 10", "partes": 1, "cada_dias": None, "prazo_dias": 15, "prazo_uteis": True}))], c["itens"])
    todos = baixa(c, "todos")
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(todos["body"]))) as z:
        assert z.namelist() == ["1 Documento de Formalização da Demanda.pdf", "2 Estudo Técnico Preliminar.pdf", "3 Termo de Referência.pdf"]      # a requisição ainda é rascunho
        assert all(pdfium.PdfDocument(z.read(n)) for n in z.namelist())
    pe = baixar_documentos.bloco_de_baixar("", c)
    assert "Vão em PDF, para pôr no SEI: Documento do pedido, Estudo técnico e Termo de referência." in pe and "Ainda não sai em PDF" not in pe
    assert baixa(c, "edital")["headers"]["location"].endswith(f"{tc.DOCUMENTO}?processo=5&tipo=edital")


def test_o_mapa_de_precos_sai_com_o_texto_da_tabela_dos_precos():
    tabela = pytest.importorskip("contato.tabela_dos_precos")
    preco = {"usa": True, "dia": "2026-11-03", "preco": "29.33", "vale": "29.33", "motivo": "", "fonte": "Portal nacional de compras", "orgao": "Prefeitura de Betim", "cidade": "Betim", "uf": "MG",
             "compra": "pregão 41/2026", "empresa": "Boa Vista Ltda", "cnpj": "12345678000190", "descricao": "Café torrado, 500 g", "conta": None}
    itens = [{"texto": f"Café {n}", "descricao": "Pacote", "quantidade": "4000", "unidade": "Pacote", "valem": 3, "unitario": "29.33", "total": "117320.00", "precos": [preco] * 9, "cotacoes": [],
              "consultadas": [], "quem_vendeu": [], "justificativa": "", "justificativa_do_sistema": "", "pesquisado_em": "2026-11-03"} for n in range(1, 9)]
    doc = tabela.documento(compra(), {"itens": itens, "total": "938560.00"}, "Ana Beatriz Moura", "Prefeitura de Contagem")
    dados = documento_em_pdf.mapa({**compra("termo-de-referencia"), "precos": {"total": "938560.00"}}, doc, agora=DIA)
    leitor = DaTela()
    leitor.feed(tabela.em_html(doc).split("</h2>", 1)[1].replace("h3>", "h2>"))
    no_papel, na_tela = do_documento(dados, [NO_PAPEL_OS_PRECOS if "Motivo" in q[2] else q[2] for q in doc["quadros"] if q[2]]), " ".join("".join(leitor.texto).split())
    assert sem_os_precos(no_papel) == sem_os_precos(na_tela)
    # os preços vão agrupados: o nome do item uma vez só, e cada preço com tudo o que a tela mostra dele
    precos = " ".join(no_papel.split()).split("4. Preços coletados", 1)[1].split("5. Como o valor foi calculado")[0]
    for n in range(1, 9):
        assert len(re.findall(rf"Item {n}\. Café {n}(?! \(continua\))", precos)) == 1
    for pedaco in ("Café torrado, 500 g", "Prefeitura de Betim, Betim, MG, pregão 41/2026 Portal nacional de compras", "Boa Vista Ltda 12.345.678/0001-90", "03/11/2026", "R$ 29,33", "Sim"):
        assert precos.count(pedaco) == 72, pedaco


def test_o_item_de_lista_sem_o_traco_continua_na_lista_na_tela_e_no_papel():
    texto = "As sanções são:\n- advertência;\n- multa;\nimpedimento de licitar;\n- declaração de inidoneidade.\n\nO recurso cabe em 15 dias."
    assert documento_em_pdf.blocos(texto) == [(False, ["As sanções são:"]), (True, ["advertência;", "multa;", "impedimento de licitar;", "declaração de inidoneidade."]), (False, ["O recurso cabe em 15 dias."])]
    assert tela_do_documento.em_paragrafos(texto).count("<li>") == 4
    assert documento_em_pdf.blocos("") == [] and documento_em_pdf.blocos("uma\nduas") == [(False, ["uma", "duas"])]


def test_a_assinatura_nao_fica_sozinha_na_pagina_e_o_cargo_comprido_sai_inteiro():
    """O tamanho do texto varia de linha em linha, e em nenhum deles a última página tem só a assinatura."""
    da_casa = "Secretaria Municipal de Meio Ambiente e Desenvolvimento Sustentável"
    sozinhas, vistas = [], set()
    for linhas in range(20, 60):
        ps = [parte(1, "Objeto da compra", "\n\n".join(f"Parágrafo {n} do texto." for n in range(linhas))), parte(2, "Fim", "O último parágrafo do documento, com o fecho.")]
        lidas = paginas(documento_em_pdf.pdf({"compra": compra(secretaria=da_casa, estudo_tecnico="pronto"), "partes": ps}, "estudo_tecnico", agora=DIA))
        vistas.add(len(lidas))
        if not lidas[-1].split("Contagem, ____")[0].strip():
            sozinhas.append(linhas)
        inteiro = " ".join(lidas)
        assert "Secretário(a) Municipal de Meio Ambiente e Desenvolvimento Sustentável" in inteiro
        # o trecho que mudou de página sai uma vez só, com o título dele
        assert inteiro.count("O último parágrafo do documento, com o fecho.") == 1 and inteiro.count("2. Fim O último") == 1
    assert sozinhas == [] and len(vistas) > 1


def test_o_documento_do_pedido_diz_o_dia_e_nao_hoje():
    texto = tela_do_documento._do_pedido(compra())[0]["texto"]
    assert "aberto em 04/01/2027, às 08:00, por Ana Beatriz Moura." in texto


def test_a_minuta_e_o_edital_tem_um_campo_de_assinatura_por_pessoa_e_nenhum_repetido():
    fecho = "As partes assinam este contrato.\n\nContagem, ____ de ________________ de ________.\n\nCONTRATANTE: ________________\n\nCONTRATADA: ________________"
    minuta = " ".join(paginas(documento_em_pdf.pdf({"compra": compra(minuta_do_contrato="pronto"), "partes": [parte(1, "FORO", fecho)]}, "minuta_do_contrato", agora=DIA)))
    assert minuta.count("Contagem, ____") == 1 and minuta.count("Contratante") == 1 and minuta.count("Testemunha") == 2 and "CONTRATADA:" not in minuta
    partes_ = [parte(1, "DATA E ASSINATURAS", "Contagem, na data da assinatura eletrônica.\n\nAutoridade competente, pelo art. 6º da Lei: ________________"),
               parte(2, "ANEXO II: PROPOSTA", "Razão social: ______. CNPJ: ______.")]
    edital = " ".join(paginas(documento_em_pdf.pdf({"compra": compra(edital="pronto"), "partes": partes_}, "edital", agora=DIA)))
    assert edital.index("Autoridade competente") < edital.index("ANEXO II") and edital.count("Matrícula:") == 1 and "Contagem, ____" not in edital and "CNPJ: ______" in edital


def test_a_ultima_linha_da_tabela_nao_fica_sozinha_na_outra_pagina():
    for quantas in range(25, 45):
        quadro = {"titulo": "Itens", "cabeca": ["Item", "Nome"], "linhas": [[n, f"linha{n}x"] for n in range(quantas)]}
        lidas = paginas(documento_em_pdf.pdf({"compra": compra(estudo_tecnico="pronto"), "partes": [parte(1, "Objeto", "", quadro)]}, "estudo_tecnico", agora=DIA))
        com = next(p for p in lidas if f"linha{quantas - 1}x" in p)
        assert f"linha{quantas - 2}x" in com, quantas


NO_PAPEL_OS_PRECOS = ["Produto como foi vendido", "Compra de origem e fonte", "Empresa e CNPJ", "Data", "Preço", "Vale para a conta"]


def sem_os_precos(texto: str) -> str:
    """O texto do mapa sem a parte 4, que no papel é agrupada por item."""
    antes, depois = " ".join(texto.split()).split("4. Preços coletados", 1)
    return antes + depois[depois.index("5. Como o valor foi calculado"):]


def uma_parte(ordem: int, titulo: str, texto: str = "", *quadros: dict, chave: str = "") -> dict:
    return {"ordem": ordem, "titulo": titulo, "texto": texto, "quadros": list(quadros), "chave": chave or f"p{ordem}"}


def pronta(**documentos: str) -> dict:
    andou = tuple((e, a, q) for e in ("estudo-tecnico", "pesquisa-de-precos", "termo-de-referencia", "requisicao", "edital") for a, q in (("enviou", "secretaria"), ("aprovou", "compras")))
    c = compra("pronto", andamentos=andou, **{**dict.fromkeys(("estudo_tecnico", "termo_de_referencia", "requisicao", "edital", "minuta_do_contrato"), "pronto"), **documentos})
    c["processo"]["secretaria"] = "Meio Ambiente"
    return c


def test_numero_nao_se_parte_na_tabela_com_palavra_comprida():
    comprida = "MATERIAL:ALGODÃO/POLIÉSTER/ELASTANO,COR:BRANCA,TAMANHO:EXTRAGRANDE,ACABAMENTO:REFORÇADO"
    linhas = [[comprida, "Órgão " + comprida, "Empresa\n12.345.678/0001-90", "03/11/2026", "R$ 51.401.463,94", comprida] for _ in range(60)]
    q = {"titulo": "", "cabeca": NO_PAPEL_OS_PRECOS, "linhas": linhas}
    dados = documento_em_pdf.pdf({"compra": pronta(), "partes": [uma_parte(1, "Preços", "", q)]}, "estudo_tecnico", agora=DIA)
    escritas = [l.strip() for p in pdfium.PdfDocument(dados) for l in p.get_textpage().get_text_range().splitlines()]
    for numero in ("12.345.678/0001-90", "03/11/2026", "R$ 51.401.463,94"):
        assert sum(numero in l for l in escritas) == 60, numero


def test_toda_pagina_diz_de_que_processo_ela_e():
    c = pronta()
    c["campos"] = {"pedido": {"processo_no_sei": "1.13.007153/2027-1"}}
    dados = documento_em_pdf.pdf({"compra": c, "partes": [uma_parte(1, "Texto", "\n\n".join(["Uma frase que se repete para encher a folha. " * 8] * 40))]}, "estudo_tecnico", agora=DIA)
    folhas = paginas(dados, inteira=True)
    assert len(folhas) > 2
    for n, folha in enumerate(folhas, 1):
        assert "Estudo Técnico Preliminar. Processo no SEI: 1.13.007153/2027-1" in folha and f"Página {n} de {len(folhas)}" in folha


def test_o_edital_tem_os_numeros_na_faixa_o_carimbo_e_cada_anexo_numa_pagina():
    partes = [uma_parte(1, "CAPA E RESUMO DA LICITAÇÃO", "EDITAL DE LICITAÇÃO Nº 063/2026\n\nPROCESSO LICITATÓRIO Nº 150/2026\n\nPREGÃO ELETRÔNICO Nº [FALTA: o número do pregão]\n\nObjeto: ração."),
              uma_parte(2, "ANEXO I, ITEM 1: CONDIÇÕES GERAIS", "Condições."), uma_parte(3, "ANEXO I, ITEM 2: NECESSIDADE", "Necessidade."), uma_parte(4, "ANEXO II: MODELO DE PROPOSTA COMERCIAL", "Proposta.")]
    folhas = paginas(dados := documento_em_pdf.pdf({"compra": pronta(), "partes": partes}, "edital", agora=DIA))
    assert folhas[0].startswith("EDITAL DE LICITAÇÃO NÚMERO 063/2026 PROCESSO LICITATÓRIO NÚMERO 150/2026 PREGÃO ELETRÔNICO NÚMERO Falta o número do pregão Objeto: ração.")
    assert folhas[1].startswith("ANEXO I: TERMO DE REFERÊNCIA 1. CONDIÇÕES GERAIS Condições. 2. NECESSIDADE Necessidade.")
    assert folhas[2].startswith("ANEXO II: MODELO DE PROPOSTA COMERCIAL Proposta.")
    # o carimbo é da licitação. O rascunho e os papéis da secretaria não têm
    assert b"/C " in dados and b"/C " not in documento_em_pdf.pdf({"compra": pronta(), "partes": partes[:1]}, "estudo_tecnico", agora=DIA)


def test_o_termo_de_referencia_tem_a_aprovacao_depois_de_quem_fez():
    texto = " ".join(paginas(documento_em_pdf.pdf({"compra": pronta(), "partes": [uma_parte(1, "Objeto", "Ração.")]}, "termo_de_referencia", agora=DIA)))
    assert texto.index("Responsável pela consolidação do termo") < texto.index("Aprovação do termo de referência " + documento_em_pdf.APROVO) < texto.index("Secretário(a) Municipal de Meio Ambiente")
    assert texto.count("Contagem, ____ de") == 2


def test_a_requisicao_leva_a_previsao_de_recursos_como_outro_papel():
    """As partes são as que a requisição por regra monta (rascunho 443, contato/requisicao_da_compra.py)."""
    previsao = ("Formulário do anexo III do decreto 361/2021.\n\nDotação orçamentária: 1211.18.542.0031.1022.33903000.\n\nResponsável pela elaboração: Ana. Data, matrícula e assinatura no SEI.\n\n"
                "De acordo do ordenador de despesa: assinatura no SEI.")
    itens = {"titulo": "Itens da requisição", "cabeca": ["Número", "Item", "Código", "Quantidade", "Unidade", "Valor unitário", "Valor total"],
             "linhas": [["1", "ração", "Sem código", "2.400", "quilograma", "R$ 11,00", "R$ 26.400,00"]]}
    partes = [uma_parte(1, "O pedido", "Quem pede: Meio Ambiente."), uma_parte(2, "Itens, quantidades e valores", "Valor total estimado: R$ 26.400,00.", itens),
              uma_parte(3, "O que vai junto", "- a previsão de recursos, que está pronta na parte 7, para assinar"), uma_parte(4, "Previsão de recursos, para assinar", previsao, chave="previsao")]
    folhas = paginas(documento_em_pdf.pdf({"compra": pronta(), "partes": partes}, "requisicao", agora=DIA), inteira=True)
    assert len(folhas) == 2 and all("Página 1 de 1" in f for f in folhas)
    assert "REQUISIÇÃO DE COMPRA" in folhas[0] and "que vem depois desta, para assinar" in folhas[0] and "Requisitante" in folhas[0] and "Secretário(a) Municipal de Meio Ambiente" in folhas[0]
    assert "PREVISÃO DE RECURSOS ORÇAMENTÁRIOS" in folhas[1] and "De acordo, ordenador(a) de despesa" in folhas[1] and "assinatura no SEI" not in folhas[1]
