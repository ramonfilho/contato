"""O botão de baixar e os avisos de prazo no sistema inteiro, com o banco de teste: a pessoa entra, baixa os documentos e lê os avisos (27/12/2026)."""
from __future__ import annotations

import base64
import html
import io
import re
import threading
import zipfile
from datetime import date, timedelta

import pytest

from contato import avisos_da_compra as avisos
from contato import baixar_documentos, documento_em_pdf, tela_do_documento
from contato.etapas_da_compra import O_QUE_FALTA_DE_FORA
from contato.lambdas import compras_banco
from tests.test_compra_em_andamento import SENHA, abrir, acesso, andar, ate, banco, certo, com_precos, escolher, escrever, nomear, papel, piloto, quem  # noqa: F401
from tests.test_documento_em_pdf import DaTela, NO_PAPEL_OS_PRECOS, do_documento, paginas, sem_os_precos
from tests.test_registro_das_acoes_da_compra import _frases
from tests.test_pedido_pelo_catalogo import BASE
from tests.test_tela_da_compra import com_o_exemplo, site  # noqa: F401
from tests.test_papel_so_sai_completo import cadastro, responde  # noqa: F401

COM_PRAZO = "A vigência do contrato é de 12 meses."          # sem o prazo do contrato, a previsão de recursos tem um campo por preencher, e a requisição não sai em PDF


@pytest.fixture(autouse=True)
def uma_conexao(monkeypatch):
    """Na nuvem cada leitura abre a sua conexão. Aqui há uma só, e as leituras do botão fazem fila nela."""
    fila, direta = threading.RLock(), compras_banco.executar

    def executar(*args, **mais):
        with fila:
            return direta(*args, **mais)
    monkeypatch.setattr(compras_banco, "executar", executar)


def painel(site, pessoa: str, compra: int, nome: str) -> str:  # noqa: F811
    """A lista com o painel daquela compra aberto: as etapas, o histórico ou os documentos. Desde 02/01/2027 eles ficam na lista, e não na página da compra."""
    return site.pagina(pessoa, "/compras", f"processo={compra}&painel={nome}")


def das_partes(partes: list[dict]) -> tuple[list[str], list[list[str]]]:
    """As palavras do documento do pedido e a cabeça das tabelas dele, pelas partes que o sistema monta. Ele não tem mais página de leitura: a pessoa preenche em /completar e lê no papel."""
    leitor = DaTela()
    leitor.feed("".join(tela_do_documento._parte(p, {"base": "", "cascata": {}, "compra": None, "tipo": "pedido", "de": "", "pode": False}) for p in partes))
    return "".join(leitor.texto).split(), [q["cabeca"] for p in partes for q in p["quadros"]]


def texto_da_pagina(site, compra: int, tipo: str) -> tuple[list[str], list[list[str]]]:  # noqa: F811
    """As palavras da página e a cabeça de cada tabela dela."""
    leitor = DaTela()
    if tipo == documento_em_pdf.MAPA:
        html = site.abre("saude", "/precos", f"processo={compra}&tabela=1")["body"]
        html = re.search(r'<section class="tabela-do-processo".*?</h2>(.*?)</section>', html, re.DOTALL)[1].replace("h3>", "h2>")
    else:
        html = site.abre("saude", "/documento", f"processo={compra}&tipo={tipo}")["body"]
        html = re.search(r'<article class="texto">(.*?)</article>', html, re.DOTALL)[1]
    leitor.feed(html)
    return "".join(leitor.texto).split(), [re.findall(r"<th[^>]*>(.*?)</th>", t) for t in re.findall(r"<thead>(.*?)</thead>", html, re.DOTALL)]


def test_todos_os_documentos_da_compra_baixam_com_o_texto_da_pagina_de_cada_um(site, banco, quem, cadastro):  # noqa: F811
    compra = abrir(quem["saude"])
    responde(banco, quem["saude"], compra)
    ate(quem["saude"], quem["central"], compra, "aprovacoes", termo=COM_PRAZO)
    pagina = painel(site, "saude", compra, "documentos")
    assert "Baixar todos os prontos" in pagina and "Documento do pedido, Estudo técnico, Mapa de preços, Termo de referência, Requisição, Edital e Minuta do contrato" in pagina
    r = site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=todos")
    assert r["statusCode"] == 200 and r["headers"]["content-type"] == "application/zip"
    tipos = documento_em_pdf.NA_ORDEM
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(r["body"]))) as z:
        assert [n.split(" ", 1)[1][:-4] for n in z.namelist()] == [documento_em_pdf.NO_PAPEL[t] for t in tipos]
        for tipo, nome in zip(tipos, z.namelist(), strict=True):
            # a compra já saiu da mão da secretaria, e por isso a página dela não tem os botões de cada parte
            if tipo == "pedido":
                assert site.abre("saude", "/documento", f"processo={compra}&tipo=pedido")["headers"]["location"].startswith(f"{BASE}/completar?processo={compra}")
                na_tela, cabecas = das_partes(tela_do_documento._do_pedido(certo("compra.ler", usuario_id=quem["saude"], processo_id=compra)))
                na_tela = na_tela[:na_tela.index("Modelo") - 1]            # o modelo dos documentos é assunto do sistema, e não vai para o processo
            else:
                na_tela, cabecas = texto_da_pagina(site, compra, tipo)
            if tipo == documento_em_pdf.MAPA:
                no_papel = do_documento(z.read(nome), [NO_PAPEL_OS_PRECOS if "Motivo" in c else [x for x in c if x != "Descrição"] for c in cabecas])
                assert sem_os_precos(no_papel).replace("sem preço", "") .split() == sem_os_precos(" ".join(na_tela).replace(" Descrição ", " ")).split(), tipo
            else:
                # no termo de referência, a aprovação do secretário vem com outra data, depois da assinatura de quem fez
                inteiro = " ".join(do_documento(z.read(nome), cabecas).split())
                no_papel = inteiro.split(" Contagem, ____ de ")[0]
                if tipo == "requisicao":    # a previsão de recursos vem numa folha só dela, depois das assinaturas, e a frase que fala dela muda junto
                    antes, da_previsao = " ".join(na_tela).split(" 7. Previsão de recursos, para assinar ")
                    assert da_previsao.split(" Declaro")[0] in inteiro.split(" PREVISÃO DE RECURSOS ORÇAMENTÁRIOS ")[1]
                    na_tela = antes.replace("que está pronta na parte 7, para assinar", "que vem depois desta, para assinar").split()
                assert no_papel.split() == na_tela and "None" not in na_tela, tipo
            assert "Rascunho" not in " ".join(paginas(z.read(nome), inteira=True))


def test_quem_e_de_outra_secretaria_nao_baixa_e_o_rascunho_sai_so_na_pagina_dele(site, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "termo-de-referencia")
    assert site.abre("obras", "/documento/baixar", f"processo={compra}&tipo=todos")["statusCode"] == 404
    assert site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=edital")["statusCode"] == 303
    pagina = site.pagina("saude", "/documento", f"processo={compra}&tipo=estudo_tecnico")
    assert pagina.count("Baixar em PDF") == 2 and f"/documento/baixar?processo={compra}&tipo=estudo_tecnico" in pagina


def test_o_que_ainda_nao_existe_nao_sai_por_endereco_nenhum(site, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    com_precos(quem["saude"], compra)          # os preços são procurados adiantado, e o mapa ainda não existe
    for tipo, frase in (("mapa_de_precos", baixar_documentos.SEM_MAPA), ("todos", baixar_documentos.SEM_NENHUM)):
        r = site.abre("saude", "/documento/baixar", f"processo={compra}&tipo={tipo}")
        assert r["statusCode"] == 404 and frase in r["body"]
    assert "Baixar todos os prontos" not in painel(site, "saude", compra, "documentos")


def test_os_avisos_da_lista_seguem_a_compra(site, quem, monkeypatch):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    assert "/documento/baixar" not in site.pagina("saude", "/precos", f"processo={compra}")          # sem preço ainda não há mapa para baixar
    com_precos(quem["saude"], compra)
    for endereco in (f"processo={compra}&procura=1", f"processo={compra}&tabela=1"):
        assert f"/documento/baixar?processo={compra}&tipo=mapa_de_precos" in site.pagina("saude", "/precos", endereco).replace("&amp;", "&")
    rascunho = site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=mapa_de_precos")
    assert rascunho["headers"]["content-disposition"].count("rascunho") == 2 and "Rascunho" in " ".join(paginas(base64.b64decode(rascunho["body"]), inteira=True))
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    andar(quem["central"], compra, "pesquisa-de-precos", "devolveu", "compras", motivo="Falta o preço do item 2")
    site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "anotar", "etapa": "pesquisa-de-precos", "responsavel": "Ana", "prazo": (avisos.hoje() + timedelta(days=1)).strftime("%d/%m/%Y")})
    assert "Passou do prazo" not in site.pagina("central", "/compras")
    hoje = avisos.hoje()
    monkeypatch.setattr(avisos, "hoje", lambda: hoje + timedelta(days=15))        # duas semanas depois já houve um dia útil, seja qual for o dia em que o teste roda
    da_secretaria, do_setor = site.pagina("saude", "/compras"), site.pagina("central", "/compras")
    assert "Devolvido" in da_secretaria and "Está com você há 15 dias. Motivo: Falta o preço do item 2. O prazo da etapa Preços era" in da_secretaria and "e passou há 14 dias." in da_secretaria
    assert "Passou do prazo" not in do_setor and "Está com a secretaria há 15 dias." in do_setor and "Motivo:" not in do_setor
    andar(quem["saude"], compra, "pesquisa-de-precos", "enviou", "secretaria")
    assert "Devolvido" not in site.pagina("saude", "/compras")            # a compra andou, e o aviso some sozinho


def test_tres_compras_com_prazos_diferentes_avisam_uma_vez_cada_no_primeiro_dia_util_depois(site, quem, monkeypatch):  # noqa: F811
    """O prazo da terça avisa na quarta, o da sexta avisa na segunda, e o do sábado vale até a segunda e avisa na terça. A lista é aberta em cada um dos 14 dias, pela secretaria,
    que está com a vez, e pelo setor de compras, que só acompanha e não recebe aviso nenhum."""
    dia, compras, avisadas = [date(2027, 1, 11)], {}, {"saude": {}, "central": {}}
    monkeypatch.setattr(avisos, "hoje", lambda: dia[0])
    for prazo in ("12/01/2027", "15/01/2027", "16/01/2027"):
        compras[prazo] = compra = abrir(quem["saude"])
        ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
        assert site.abre("saude", "/compra", campos={"processo": str(compra), "acao": "anotar", "etapa": "pesquisa-de-precos", "responsavel": "Ana", "prazo": prazo})["statusCode"] == 303
    com_precos(quem["saude"], compras["12/01/2027"])
    for n in range(14):
        dia[0] = date(2027, 1, 11) + timedelta(days=n)
        if n == 9:                                              # na quarta, 20/01, a etapa da primeira acaba, e o aviso dela some e não volta
            andar(quem["saude"], compras["12/01/2027"], "pesquisa-de-precos", "enviou", "secretaria")
            andar(quem["central"], compras["12/01/2027"], "pesquisa-de-precos", "aprovou", "compras")
        for pessoa, vistas in avisadas.items():
            bloco = re.search(r'<section class="bloco avisos-de-prazo".*?</section>', site.pagina(pessoa, "/compras"), re.DOTALL)
            abre = re.findall(r'<li id="aviso-(\d+)">.*?href="[^"]*\?processo=\1[&"]', bloco[0], re.DOTALL)          # o botão de cada aviso abre a compra dele, na etapa em que ela parou
            assert len(abre) == bloco[0].count('<li id="aviso-')
            assert len(abre) == len(set(abre)), (pessoa, dia[0])
            for prazo, compra in compras.items():
                if str(compra) in abre:
                    vistas.setdefault(prazo, []).append(dia[0].day)
                # a página da compra e o painel das etapas dizem o mesmo que o aviso
                assert ("(passou)" in painel(site, pessoa, compra, "etapas")) == (str(compra) in abre), (pessoa, prazo, dia[0])
                assert ("e passou há " in site.pagina(pessoa, "/compra", f"processo={compra}")) == (str(compra) in abre), (pessoa, prazo, dia[0])
    assert avisadas == {"saude": {"12/01/2027": [13, 14, 15, 16, 17, 18, 19], "15/01/2027": list(range(18, 25)), "16/01/2027": list(range(19, 25))}, "central": {}}


@pytest.mark.parametrize("data", ["", "amanhã", "2027-01-04"], ids=["vazia", "texto", "sem a hora"])
def test_a_compra_com_a_data_errada_no_banco_abre_em_todas_as_paginas_dela(site, quem, banco, cadastro, data):  # noqa: F811
    """A coluna da data aceita qualquer texto. A compra que ficar assim aparece sem o tempo, e não derruba a lista de quem a vê (28/12/2026)."""
    compra, outra = abrir(quem["saude"]), abrir(quem["saude"])
    responde(banco, quem["saude"], compra)
    banco.execute("UPDATE processo SET criado_em = %s WHERE id = %s", (data, compra))
    lista, sem_data = site.pagina("saude", "/compras"), data != "2027-01-04"
    assert lista.count("Está com você. ") == sem_data and lista.count("Está com você desde hoje. ") >= 1 and f"processo={outra}" in lista
    assert ("Aberta em data não registrada por " in site.pagina("saude", "/compra", f"processo={compra}")) == sem_data
    for nome in ("etapas", "historico", "documentos"):
        assert f'id="painel-{nome}-{compra}"' in painel(site, "saude", compra, nome)
    assert site.abre("saude", "/completar", f"processo={compra}")["statusCode"] == 200
    # sem a data, o papel não sai, e o clique no botão de baixar diz o que falta
    clique = site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=pedido&na_tela=1")
    assert ("Falta preencher: a data em que o pedido foi aberto." in clique["body"], clique["statusCode"]) == ((True, 409) if sem_data else (False, 200))
    assert site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=pedido")["statusCode"] == (303 if sem_data else 200)


@pytest.mark.parametrize(("de_quem_e_a_vez", "etapa", "chamada", "esta_com", "falta"), [
    ("secretaria", "pesquisa-de-precos", "saude", "a secretaria", "Falta conferir os preços e enviar."),
    ("setor de compras", "pesquisa-de-precos", "central", "o setor de compras", "Falta conferir os preços e fechar o valor da compra."),
    ("quem dá o parecer", "aprovacoes", "central", "o setor de compras", O_QUE_FALTA_DE_FORA["juridico"][0]),
    ("quem autoriza a despesa", "aprovacoes", "central", "o setor de compras", O_QUE_FALTA_DE_FORA["autoridade"][0]),
    ("quem foi nomeado para aprovar", "estudo-tecnico", "chefe", "Célia Chefe", "Falta conferir o estudo técnico e aprovar."),
])
def test_o_prazo_que_passou_chama_so_quem_esta_com_a_vez(site, quem, banco, monkeypatch, de_quem_e_a_vez, etapa, chamada, esta_com, falta):  # noqa: F811
    """O parecer e a autorização vêm de fora, e quem registra os dois é o setor de compras: é ele que o aviso chama. Os outros leem na página da compra com quem ela está e desde quando, sem alarme."""
    if chamada == "chefe":
        quem["chefe"] = acesso.criar_usuario(banco, prefeitura="contagem", email="chefe@x.example", nome="Célia Chefe", papel="secretaria", secretaria="saude", senha_clara=SENHA)
        nomear(quem["central"], quem["chefe"], "estudo_tecnico")
    compra = abrir(quem["saude"])
    if etapa == "estudo-tecnico":
        escolher(quem["saude"], compra)
        escrever(quem["saude"], compra, "estudo_tecnico")
        andar(quem["saude"], compra, etapa, "enviou", "secretaria")
    else:
        ate(quem["saude"], quem["central"], compra, etapa)
    if de_quem_e_a_vez == "setor de compras":
        com_precos(quem["saude"], compra)
        andar(quem["saude"], compra, etapa, "enviou", "secretaria")
    elif de_quem_e_a_vez == "quem autoriza a despesa":
        andar(quem["central"], compra, etapa, "aprovou", "juridico", liberacao=papel("favoravel"))
    hoje = avisos.hoje()
    prazo = {"processo": str(compra), "acao": "anotar", "etapa": etapa, "prazo": (hoje + timedelta(days=1)).strftime("%d/%m/%Y")}
    assert site.abre(chamada, "/compra", campos=prazo)["statusCode"] == 303
    monkeypatch.setattr(avisos, "hoje", lambda: hoje + timedelta(days=15))
    for pessoa in ("saude", "central", *(["chefe"] if chamada == "chefe" else [])):
        lista, pagina, etapas = site.pagina(pessoa, "/compras"), site.pagina(pessoa, "/compra", f"processo={compra}"), painel(site, pessoa, compra, "etapas")
        if pessoa == chamada:
            assert f'<li id="aviso-{compra}">' in lista and lista.count("Passou do prazo") == 2         # no aviso do alto e na linha dela
            assert f"Está com você há 15 dias. {falta}" in pagina and "e passou há 14 dias." in pagina and "(passou)" in etapas
        else:
            assert 'id="aviso-' not in lista and "<p>Nenhum aviso agora.</p>" in lista and "assou" not in re.sub(r"<script.*?</script>", "", lista + pagina + etapas, flags=re.DOTALL), pessoa
            assert f"Está com {esta_com} há 15 dias. {falta}" in pagina and f"Está com {esta_com} há 15 dias. {falta}" in lista, pessoa


def test_a_requisicao_aprovada_nao_troca_o_nome_de_quem_assina_nem_por_envio_feito_a_mao(site, banco, quem):  # noqa: F811
    compra = abrir(quem["saude"])
    responde(banco, quem["saude"], compra)

    def envia(pessoa, **campos):
        sobre = re.search(r'name="sobre" value="(\d+)"', painel(site, pessoa, compra, "etapas"))[1]          # a página dela está em dia
        r = site.abre(pessoa, "/compra", campos={"processo": str(compra), "acao": "anotar", "etapa": "requisicao", "sobre": sobre, **campos})
        return r["statusCode"], html.unescape(r["body"])

    def nomes():
        baixado = base64.b64decode(site.abre("saude", "/documento/baixar", f"processo={compra}&tipo=requisicao")["body"])
        return re.findall(r"Nome: (.*?) Matrícula", " ".join(" ".join(paginas(baixado, inteira=True)).split()))
    ate(quem["saude"], quem["central"], compra, "requisicao", termo=COM_PRAZO)
    escrever(quem["saude"], compra, "requisicao")
    assert envia("saude", responsavel="Ana da Saúde")[0] == 303
    andar(quem["saude"], compra, "requisicao", "enviou", "secretaria")
    andar(quem["central"], compra, "requisicao", "aprovou", "compras")
    assinam = nomes()
    assert "Ana da Saúde" in assinam
    # aprovada, e ainda à espera do orçamento: a página só pergunta o prazo, e o nome mandado à mão é recusado
    pagina, desta = painel(site, "central", compra, "etapas"), f"{compra}-requisicao"
    assert f'id="resp-{desta}"' not in pagina and f'id="prazo-{desta}"' in pagina and "Mudar o prazo de" not in pagina and "Preencher o prazo de Requisição" in pagina
    for pessoa in ("saude", "central"):
        codigo, corpo = envia(pessoa, responsavel="Outro Nome")
        assert codigo == 400 and "Nada foi gravado: a requisição já foi aprovada, e o nome de quem assina não muda mais." in corpo
    assert envia("central", prazo="30/12/2027")[0] == 303 and nomes() == assinam
    # a etapa acabou, e nem o prazo muda mais
    andar(quem["central"], compra, "requisicao", "aprovou", "orcamento", liberacao=papel("ha_dinheiro"))
    for pessoa, campos in (("saude", {"responsavel": "Outro Nome"}), ("central", {"responsavel": ""}), ("central", {"prazo": "31/12/2027"})):
        codigo, corpo = envia(pessoa, **campos)
        assert codigo == 400 and "já acabou, e o responsável e o prazo dela não mudam mais." in corpo
    assert nomes() == assinam


def test_o_nome_que_saiu_no_documento_aprovado_nao_muda_quando_o_cadastro_muda(site, quem, banco):  # noqa: F811
    """Ninguém escreveu o responsável em etapa nenhuma, e por isso o documento sai com o nome de quem enviou."""
    acesso.criar_usuario(banco, prefeitura="contagem", email="ana@x.example", nome="Ana Lima", papel="secretaria", secretaria="saude", senha_clara=SENHA)
    ana = certo("acesso.entrar", email="ana@x.example", chave=SENHA)["usuario"]["id"]
    compra = abrir(quem["saude"])
    responde(banco, quem["saude"], compra)

    def assina(tipo):
        baixado = base64.b64decode(site.abre("saude", "/documento/baixar", f"processo={compra}&tipo={tipo}")["body"])
        return re.findall(r"Nome: (.*?) ?Matrícula", " ".join(" ".join(paginas(baixado, inteira=True)).split()))[0]

    def muda_o_cadastro(pessoa, nome):
        banco.execute("UPDATE usuario SET nome = %s WHERE id = %s", (nome, pessoa))
    ate(quem["saude"], quem["central"], compra, "requisicao", termo=COM_PRAZO)
    escrever(quem["saude"], compra, "requisicao")
    andar(quem["saude"], compra, "requisicao", "enviou", "secretaria")
    muda_o_cadastro(quem["saude"], "Sara Souza")          # enviada, e ainda não aprovada: o nome é o do cadastro de hoje
    aprovados = ("estudo_tecnico", documento_em_pdf.MAPA, "termo_de_referencia")
    assert assina("requisicao") == "Sara Souza" and [assina(t) for t in aprovados] == ["Sara Saúde"] * 3
    andar(quem["central"], compra, "requisicao", "aprovou", "compras")
    muda_o_cadastro(quem["saude"], "Sara Dias")
    assert assina("requisicao") == "Sara Souza" and [assina(t) for t in aprovados] == ["Sara Saúde"] * 3
    # o orçamento devolve, e a requisição deixa de estar aprovada: o nome é outra vez o de quem enviou por último, que agora é a colega
    andar(quem["central"], compra, "requisicao", "devolveu", "orcamento", motivo="Não há dinheiro neste ano.", liberacao=papel("nao_ha_dinheiro"))
    assert assina("requisicao") == "Sara Dias"
    andar(ana, compra, "requisicao", "enviou", "secretaria")
    assert assina("requisicao") == "Ana Lima"
    andar(quem["central"], compra, "requisicao", "aprovou", "compras")
    andar(quem["central"], compra, "requisicao", "aprovou", "orcamento", liberacao=papel("ha_dinheiro"))
    muda_o_cadastro(ana, "Outro Nome")
    muda_o_cadastro(quem["saude"], "Mais Um Nome")
    assert assina("requisicao") == "Ana Lima" and [assina(t) for t in aprovados] == ["Sara Saúde"] * 3
    # a página diz na etapa o mesmo nome do papel, e o histórico não diz que alguém o escreveu
    das_etapas = re.search(rf'id="painel-etapas-{compra}".*?</ol>', painel(site, "central", compra, "etapas"), re.DOTALL)[0]
    assert (das_etapas.count("Sara Saúde"), das_etapas.count("Ana Lima")) == (3, 1)
    assert 'id="h-hist"' in (pagina := site.pagina("central", "/compra", f"processo={compra}")) and "Responsável da etapa" not in pagina


def test_o_registro_de_acesso_diz_qual_documento_a_pessoa_baixou(site, quem, banco):  # noqa: F811
    compra = abrir(quem["saude"])
    ate(quem["saude"], quem["central"], compra, "termo-de-referencia")
    for tipo in ("estudo_tecnico", documento_em_pdf.MAPA, "todos"):
        assert site.abre("saude", "/documento/baixar", f"processo={compra}&tipo={tipo}")["statusCode"] == 200
    assert [f for _, f in _frases(banco)] == [f"Baixou: Documento da compra ({qual})" for qual in ("Estudo técnico", "Mapa de preços", "Todos os documentos prontos")]
