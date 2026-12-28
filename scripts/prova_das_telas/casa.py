"""O sistema inteiro num endereço deste computador, sobre um banco inventado que nasce e morre com a prova.

Entrada: a URL do Postgres de teste, em CONTATO_TESTE_BANCO_URL. O que acontece: monta um banco com pessoas, catálogo, compras, contratos e pedidos inventados, e atende cada pedido do
navegador pela própria tela (contato/tela_do_piloto.py). A nuvem não é chamada: a busca em outros órgãos e o modelo respondem o que está em RESPOSTAS_DA_NUVEM.
Saída: `Casa`, que o __main__.py usa. Todo clique que grava alguma coisa é desfeito antes do clique seguinte, porque o banco volta ao molde."""
from __future__ import annotations

import base64
import json
import os
import re
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import psycopg

from contato import acesso_do_piloto as acesso
from contato import (
    chamadas_de_ia,
    db,
    fornecedores_na_tela,
    nuvem,
    orcamento_da_prefeitura,
    passado_das_compras,
    redator_de_exemplo,
    registro_de_acesso,
    respostas_guardadas,
)
from contato import tela_compras_parecidas as parecidas
from contato import tela_do_documento as documento
from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from contato.lambdas import compras_banco
from contato.preparo_dos_precos import frase_sem_comparacao
from tests import medidas_de_mentira, migracoes_reservadas
from tests import test_compra_em_andamento as andamento
from tests.test_compras_para_escolher import _compra
from tests.test_fornecedores_do_piloto import ALFA, SAUDE, _contrato, _de_fora

BASE, SEGREDO, SENHA = tela.BASE_PADRAO, "prova-das-telas-" + "x" * 24, "senha-inventada-da-prova"
PESSOAS = {"central": ("Marina Duarte de Albuquerque", "central", None), "saude": ("Paulo Neves", "secretaria", "saude"), "educacao": ("Rosa Lima", "secretaria", "educacao"),
           "colega": ("Vera Colares", "central", None)}
CATALOGO = ("PAPEL A4, MATERIAL: PAPEL SULFITE, GRAMATURA: 75 G/M2, COR: BRANCA", "OXIGÊNIO MEDICINAL, APLICAÇÃO: USO HOSPITALAR, ACONDICIONAMENTO: CILINDRO", "ARROZ, TIPO: 1, CLASSE: LONGO FINO",
            "CADEIRA GIRATÓRIA, MATERIAL: AÇO, TIPO ENCOSTO: REGULÁVEL, CARACTERÍSTICAS ADICIONAIS: COM BRAÇO, REVESTIMENTO: COURVIN", "CANETA ESFEROGRÁFICA, COR TINTA: AZUL")
ACESSOS = ({"o_que": "entrou", "pagina": "entrada", "resposta": 303}, {"o_que": "abriu", "pagina": "compras"}, {"o_que": "mudou", "pagina": "usuarios", "detalhe": "senha-3", "resposta": 303},
           {"o_que": "nao-entrou", "pagina": "entrada", "detalhe": "senha-errada-cinco-vezes", "resposta": 429}, {"o_que": "mudou", "pagina": "minha-senha", "resposta": 303},
           {"o_que": "mudou", "pagina": "documento", "detalhe": "parte-de-novo-termo-de-referencia", "resposta": 303}, {"o_que": "baixou", "pagina": "plano-anual"},
           {"o_que": "recusado", "pagina": "compra", "detalhe": "termo-de-referencia", "resposta": 303})
OBJETOS = ("Aquisição de papel sulfite A4 para as unidades da Secretaria Municipal de Saúde", "Registro de preços para futura e eventual aquisição de papel A4 e outros materiais de expediente, conforme "
           "as especificações do termo de referência e os quantitativos de cada secretaria participante", "Aquisição de oxigênio medicinal em cilindros para a atenção básica", "Contratação de empresa para manutenção "
           "preventiva e corretiva de cadeiras giratórias", "Aquisição de arroz tipo 1 para a alimentação escolar", "Aquisição de canetas e materiais de escritório")
FORA = [{"chave": f"{18715409000150 + n:014d}-1-{n + 1:06d}/2026", "objeto": f"Aquisição de papel sulfite A4 para {c}, compra {n + 1}", "orgao": f"Prefeitura de {c}", "municipio": c, "uf": "MG",
         "forma": "pregao_eletronico", "relacao": "igual" if n % 2 == 0 else "parecida", "tem_o_documento": None, "escolhida_pelo_juiz": n == 0}
        for n, c in enumerate(("Betim", "Juiz de Fora", "Uberaba", "Divinópolis", "Ipatinga", "Ibirité"))]


# até onde anda cada compra da página da compra. A primeira etapa, o pedido, já nasce feita, e quem a mostra é a página do documento do pedido
PARADAS = {"na_etapa_2": None, "na_etapa_3": "estudo-tecnico", "na_etapa_4": "pesquisa-de-precos", "na_etapa_5": "termo-de-referencia", "na_etapa_6": "requisicao", "na_etapa_7": "edital",
           "na_etapa_8": "aprovacoes", "na_etapa_9": "fim"}


def _nas_etapas(fonte, da_saude: int, central: int) -> dict[str, int]:
    """Uma compra parada em cada etapa, levada até ali pelas mesmas chamadas da tela (tests/test_compra_em_andamento.py)."""
    guardado, andamento.certo = andamento.certo, lambda op, **argumentos: fonte._chamar(op, argumentos)
    numeros = {}
    try:
        for chave, parada in PARADAS.items():
            numeros[chave] = andamento.abrir(da_saude)
            if parada:
                andamento.ate(da_saude, central, numeros[chave], parada)
    finally:
        andamento.certo = guardado       # sem isto, o arquivo de teste que vem depois no mesmo trabalhador usa a conexão que o teste da semente já fechou
    return numeros


def _conferidas(pedido: dict) -> dict:
    tem = {c: True for c in pedido["chaves"]}
    return {"tem": tem, "falharam": [], "escolha": {"decidida": True, "chave": next(iter(tem), None)}}


# o que cada operação da nuvem responde na prova. Tela nova que chama outra operação põe a resposta dela aqui
RESPOSTAS_DA_NUVEM = {
    parecidas.OP_DE_FORA: lambda pedido: {"situacao": "encontradas", "compras": FORA[:3], "reserva": FORA[3:]},
    parecidas.OP_CONFERIDAS: _conferidas,
    fornecedores_na_tela.OP_DE_FORA: lambda pedido: _de_fora(2),
}


def _invocar(_funcao: str, pedido: dict, **_k):
    if pedido.get("op") not in RESPOSTAS_DA_NUVEM:
        raise nuvem.NuvemErro(f"a prova das telas não tem resposta para {pedido.get('op')}")
    return {"ok": True, "resultado": RESPOSTAS_DA_NUVEM[pedido["op"]](pedido)}


PONTOS = ("compra_requisicao", "compra_ccoaf", "compra_parecer", "compra_voltou", "compra_numeros", "compra_pronta")       # os nomes que o telas.txt usa entre chaves


def _levar(fonte: tela.Fonte, quem: int, compra: int, parada: str) -> int:
    """Leva uma compra até a parada, pelas operações do sistema, com o texto do redator de exemplo. Quem abriu é do setor de compras, e por isso faz as duas partes."""
    def anda(etapa: str, acao: str, por: str, motivo: str | None = None, **liberacao: str) -> None:
        r = fonte.andar(quem, compra, etapa, acao, por, motivo, {"dia": db.agora_iso()[:10], **liberacao} if liberacao else None)
        assert r.get("feito") is True, (etapa, acao, por, r)

    def escreve(tipo: str) -> None:
        d = fonte.comecar_documento(quem, compra, tipo)
        redator_de_exemplo.escrever({"usuario_id": quem, "processo_id": compra, "documento_id": d["documento_id"], "tipo": tipo}, fonte.chamar)
        for p in fonte.documento(quem, compra, tipo)["partes"]:
            if p["chave"] != "capa" and "[FALTA:" in p["texto"]:
                fonte.corrigir_parte(quem, compra, tipo, p["ordem"], re.sub(r"\[FALTA:[^\]]+\]", "15/01/2027", p["texto"]), p["id"])
    fonte.chamar("compras_para_escolher.escolher", {"usuario_id": quem, "processo_id": compra, "tipo": "estudo_tecnico", "origem": "sem_modelo", "mostradas": [], "texto_buscado": "papel"})
    for etapa, tipo in (("estudo-tecnico", "estudo_tecnico"), ("pesquisa-de-precos", ""), ("termo-de-referencia", "termo_de_referencia")):
        if tipo:
            escreve(tipo)
        else:
            fonte.precos(quem, compra)      # abrir a página dos preços é o que pesquisa cada item
        anda(etapa, "enviou", "secretaria")
        anda(etapa, "aprovou", "compras")
    if parada == "requisicao":
        return compra
    anda("requisicao", "enviou", "secretaria")
    anda("requisicao", "aprovou", "compras")
    if parada == "ccoaf":
        return compra
    anda("requisicao", "aprovou", "orcamento", resposta="ha_dinheiro", numero="77/2026")
    for tipo in ("edital", "minuta_do_contrato"):
        escreve(tipo)
    anda("edital", "enviou", "compras")
    if parada == "voltou":
        anda("aprovacoes", "devolveu", "juridico", "Falta dizer o índice que corrige o preço depois de 12 meses.", resposta="com_correcoes", numero="12/2026")
    if parada in ("parecer", "voltou"):
        return compra
    anda("aprovacoes", "aprovou", "juridico", resposta="favoravel", numero="14/2026", texto="O edital e a minuta seguem a Lei 14.133/2021. Opino pela legalidade da disputa.")
    anda("aprovacoes", "aprovou", "autoridade", resposta="autorizada", numero="31/2026")
    if parada == "pronta":
        r = fonte.deixar_pronta(quem, compra, {"numero_do_edital": "15/2027", "numero_do_processo": "201/2027", "numero_do_pregao": "9/2027", "processo_no_sei": "26.0.000001234-5", "pregoeiro": "Célia Prado"}, {})
        assert r.get("feito") is True, r
    return compra


def _do_complemento(con: db.Conexao) -> None:
    """O que a página Complete o pedido lê: o plano anual, o orçamento e as compras antigas que dizem onde entregar, em quanto tempo e com que dotação."""
    for tipo, codigo, descricao, classe in (("material", 901, "CAMISETA, MATERIAL: MALHA FRIA, TIPO MANGA: CURTA, COR: BRANCA", "VESTUÁRIO E UNIFORMES"),
                                            ("servico", 902, "MANUTENÇÃO E INSTALAÇÃO DE AR CONDICIONADO", "MANUTENÇÃO DE EQUIPAMENTOS")):
        con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, classe_codigo, classe_nome, situacao, incluido_em) "
                    "VALUES (%s, %s, %s, 2, %s, 2, %s, 'ativo', '2026-12-20')", (tipo, codigo, descricao, classe, classe))
    orcamento_da_prefeitura.carregar(con)
    with db.escrever(con):
        ano, agora = int(db.agora_iso()[:4]), db.agora_iso()
        for do_ano in (ano, ano + 1):
            con.execute("INSERT INTO plano_anual_de_contratacoes (id_pca, cnpj_orgao, ano, total_de_itens, valor_total, lido_em, conferido_em) VALUES (%s, %s, %s, 4, 460000, %s, %s)",
                        (f"plano-{do_ano}", ALFA, do_ano, agora, agora))
            for n, (classe, valor) in enumerate((("VESTUÁRIO E UNIFORMES", 120000), ("MANUTENÇÃO DE EQUIPAMENTOS", 240000), ("MATERIAL DE ESCRITÓRIO", 60000), ("GÊNEROS ALIMENTÍCIOS", 40000)), 101):
                con.execute("INSERT INTO item_do_plano_anual (id_pca, numero_item, cnpj_orgao, ano, unidade_requisitante, descricao, classe_nome, valor_total, lido_em) "
                            "VALUES (%s, %s, %s, %s, 'SECRETARIA MUNICIPAL DE SAÚDE', %s, %s, %s, %s)", (f"plano-{do_ano}", n, ALFA, do_ano, classe, classe, valor, agora))
                con.execute("INSERT INTO secretaria_do_item_do_plano (id_pca, numero_item, secretaria_id, nome_lido, origem, como, calculada_em) "
                            "VALUES (%s, %s, (SELECT id FROM secretaria WHERE slug = 'saude'), 'SECRETARIA MUNICIPAL DE SAÚDE', 'portal', 'portal', %s)", (f"plano-{do_ano}", n, agora))
        for l in con.execute("SELECT chave_origem FROM compra_publicada_do_orgao ORDER BY chave_origem").fetchall():
            con.execute("INSERT INTO passado_da_compra (chave_compra, enderecos, prazo, forma, dotacoes, versao, lida_em) VALUES (%s, %s, %s, %s, %s, %s, %s)", (
                l["chave_origem"], json.dumps([{"via": "Rua Dois", "numero": "225", "bairro": "Jardim Riacho das Pedras", "cep": "32250010", "vezes": 2}]), json.dumps({"dias": 10, "uteis": True}),
                json.dumps({"partes": True, "cada_dias": 30}), json.dumps(["1113.10.301.0004.2062.339030"]), passado_das_compras.VERSAO, agora))


def _semear(con: db.Conexao) -> dict[str, int]:
    """As pessoas e os dados inventados. Devolve os números que o telas.txt usa entre chaves."""
    acesso.semear_cadastro(con, acesso.carregar_cadastro())
    for apelido, (nome, papel, secretaria) in PESSOAS.items():
        acesso.criar_usuario(con, prefeitura="contagem", email=f"{apelido}@prova.invalid", nome=nome, papel=papel, secretaria=secretaria, senha_clara=SENHA, **({"ve_custo": True} if apelido == "central" else {}))
    con.execute("UPDATE usuario SET cria_acessos = true WHERE email = 'saude@prova.invalid'")
    for codigo, descricao in enumerate(CATALOGO, 1):
        con.execute("INSERT INTO item_do_catalogo_federal (tipo, codigo, descricao, grupo_codigo, grupo_nome, situacao, incluido_em) VALUES ('material', %s, %s, 1, 'GRUPO', 'ativo', '2026-12-20')", (codigo, descricao))
    for n in range(1, 31):
        _compra(con, n, OBJETOS[n % len(OBJETOS)] + f", item {n}")
    with db.escrever(con):
        for n in range(1, 41):
            _contrato(con, f"CT-{n}", SAUDE, f"{'Associação Comunitária dos Trabalhadores em Materiais Recicláveis do Município ' if n % 7 == 0 else 'Empresa '}{n} Ltda", str(int(ALFA) + n), 1000.0 * n * n, objeto=OBJETOS[n % len(OBJETOS)])
    for n in range(40):
        chamadas_de_ia.gravar(con, dict(tarefa="ler_plano", modelo="claude-haiku-5-5", uso={"entrada": 100, "saida": 10, "cache_lidos": 0, "cache_escritos": 0}, custo=0.0125, lote=False, itens=1,
                                        inicio=db.agora_iso(), passo="ler_plano", documento=f"termo de referência {n}", tipo="leitura"))
    for assunto, quantas in (("compra_parecida", 1234), ("relacao", 312), ("compra_de_fora", 18), ("decisao_do_tribunal", 45)):
        respostas_guardadas.contar(con, assunto, quantas)
    for n in range(60):         # duas páginas do registro de acesso, de todos os jeitos que ele fala
        registro_de_acesso.gravar(con, {"pedido": str(uuid.UUID(int=n)), "quando": time.time() - 60 * n, "usuario_id": n % 3 + 1, "resposta": 200, "endereco": "2804:14c:65a1:4f00:9d2e:7bff:fe31:88aa",
                                        **ACESSOS[n % len(ACESSOS)]})
    from tests.test_pesquisa_de_precos import carregar, preco
    carregar(con, *(preco(1000 + 10 * n + k, round(valor * vezes, 2), descricao=CATALOGO[n]) for n, valor in enumerate((23.9, 1480.0, 5.35, 689.0)) for k, vezes in enumerate((0.95, 1.0, 1.04, 1.1))))
    _do_complemento(con)
    fonte, central, numeros = tela.fonte_direta(con), con.execute("SELECT id FROM usuario WHERE email = 'central@prova.invalid'").fetchone()["id"], []
    for n, (texto, secretaria) in enumerate((("papel sulfite a4", "educacao"), ("oxigênio medicinal", "saude"), ("arroz tipo 1", "educacao"), ("cadeira giratória com braço", "saude")) * 7):
        achado = fonte.encaixar(central, [texto])[0]
        item = achado["item"] or achado["alternativas"][0]
        numeros.append(fonte.abrir_pedido(central, secretaria, [{"tipo": item["tipo"], "codigo": item["codigo"], "quantidade": str(n + 2), "texto": texto, "unidade": "unidade"}], f"prova{n}")["id"])
    quem_da_saude = con.execute("SELECT id FROM usuario WHERE email = 'saude@prova.invalid'").fetchone()["id"]
    nas_etapas = _nas_etapas(fonte, quem_da_saude, central)      # antes dos preços inventados, que são só da compra dos 16 itens
    # para a página Complete o pedido: um material que tem tamanho e um serviço, os dois da saúde
    itens = {"uniforme": {"tipo": "material", "codigo": 901, "quantidade": "40", "texto": "camiseta de malha para uniforme", "unidade": "unidade"},
             "servico": {"tipo": "servico", "codigo": 902, "quantidade": "12", "texto": "manutenção de ar condicionado", "unidade": "mês"}}
    da_saude = {nome: fonte.abrir_pedido(central, "saude", [item], f"prova-{nome}")["id"] for nome, item in itens.items()}
    for nome, pesquisa in (("servico", medidas_de_mentira.PESQUISA), ("uniforme", medidas_de_mentira.SIMPLES)):      # o serviço mostra as três perguntas do preço, e a compra simples nenhuma
        con.execute("INSERT INTO complemento_do_pedido (processo_id, assunto, valor, opcoes, origem, pelo_modelo, confirmado, usuario_id, gravado_em) VALUES (%s, 'objeto', %s, '[]', %s, true, false, %s, %s)",
                    (da_saude[nome], json.dumps(pesquisa), pesquisa["origem"], quem_da_saude, db.agora_iso()))
    with db.escrever(con):       # gente o bastante para a lista ter páginas
        for n in range(40):
            con.execute("INSERT INTO usuario (prefeitura_id, secretaria_id, email, nome, papel, senha_hash, acesso_bloqueado_em) SELECT prefeitura_id, secretaria_id, %s, %s, papel, senha_hash, %s "
                        "FROM usuario WHERE email = 'saude@prova.invalid'", (f"servidor{n:02d}@prova.invalid", f"Servidor Inventado {n:02d}", "2026-12-20T10:00:00-03:00" if n % 10 == 0 else None))
    paradas = {p: _levar(fonte, central, numero, p.removeprefix("compra_")) for p, numero in zip(PONTOS, (numeros[3], numeros[5], numeros[7], numeros[9], numeros[11], numeros[10]), strict=True)}
    return {**paradas, **da_saude, "nos_precos": _na_etapa_dos_precos(con, fonte), "processo": numeros[0], "outro_processo": numeros[1], "da_saude": quem_da_saude, **nas_etapas, **_com_os_papeis(con, fonte)}


def _com_os_papeis(con: db.Conexao, fonte: tela.Fonte) -> dict[str, int]:
    """Uma compra com todos os documentos para baixar, que está com o setor de compras, e outra que voltou para a secretaria corrigir. As duas há 4 dias e com o prazo vencido."""
    from tests import test_compra_em_andamento as caminho
    saude, central = (con.execute("SELECT id FROM usuario WHERE email = %s", (f"{n}@prova.invalid",)).fetchone()["id"] for n in ("saude", "central"))
    guardado, caminho.certo = caminho.certo, lambda op, **campos: fonte._chamar(op, campos)
    try:
        inteira, devolvida = caminho.abrir(saude), caminho.abrir(saude)
        caminho.ate(saude, central, inteira, "aprovacoes")
        caminho.ate(saude, central, devolvida, "termo-de-referencia")
        caminho.escrever(saude, devolvida, "termo_de_referencia")
        caminho.andar(saude, devolvida, "termo-de-referencia", "enviou", "secretaria")
        caminho.andar(central, devolvida, "termo-de-referencia", "devolveu", "compras", motivo="Falta dizer o prazo da garantia das cadeiras")
    finally:
        caminho.certo = guardado
    agora = datetime.now(UTC)
    for quem, compra, etapa in ((saude, devolvida, "termo-de-referencia"), (central, inteira, "aprovacoes")):
        fonte._chamar("compra.anotar", {"usuario_id": quem, "processo_id": compra, "etapa": etapa, "campos": {"prazo": (agora - timedelta(days=14)).date().isoformat()}})
        for tabela, chave, hora in (("andamento_da_compra", "processo_id", "feito_em"), ("movimento_do_processo", "processo_id", "feito_em"), ("processo", "id", "criado_em")):
            for linha in con.execute(f"SELECT id, {hora} AS hora FROM {tabela} WHERE {chave} = %s", (compra,)).fetchall():
                antes = datetime.fromisoformat(str(linha["hora"])) - timedelta(days=4)
                con.execute(f"UPDATE {tabela} SET {hora} = %s WHERE id = %s", (antes.isoformat(), linha["id"]))
    return {"compra_com_papeis": inteira, "compra_devolvida": devolvida}


def _na_etapa_dos_precos(con: db.Conexao, fonte: tela.Fonte) -> int:
    """A compra dos 16 itens do material esportivo com os preços inventados, mais um serviço feito para um contrato só, que vai ao pedido às empresas."""
    from tests import test_compra_em_andamento as caminho
    from tests.test_pesquisa_de_precos import carregar
    from tests.test_precos_no_navegador import ITENS, precos_de_exemplo
    carregar(con, *precos_de_exemplo())
    quem = {n: con.execute("SELECT id FROM usuario WHERE email = %s", (f"{n}@prova.invalid",)).fetchone()["id"] for n in ("saude", "central")}
    servico = "Manutenção preventiva dos elevadores do hospital, com as peças"
    itens = [{"tipo": None, "codigo": None, "quantidade": str(q), "texto": t, "unidade": "unidade"} for t, q in (*((nome, n) for nome, n, _ in ITENS), (servico, 12))]
    compra = fonte.abrir_pedido(quem["saude"], "saude", itens, "provaprecos")["id"]
    guardado, caminho.certo = caminho.certo, lambda op, **campos: fonte._chamar(op, campos)
    try:
        caminho.ate(quem["saude"], quem["central"], compra, "pesquisa-de-precos")
    finally:
        caminho.certo = guardado
    do_servico = next(i["item_id"] for i in fonte.precos(quem["saude"], compra)["itens"] if i["texto"] == servico)
    fonte._chamar("precos.guardar", {"usuario_id": quem["saude"], "processo_id": compra, "item_id": do_servico, "sem_comparacao": frase_sem_comparacao("O número de elevadores e de peças")})
    return compra


def _uma_por_vez(chamar):
    """Na nuvem cada leitura abre a sua ligação com o banco. Aqui há uma só, e as três leituras que o botão de baixar faz ao mesmo tempo entram em fila nela."""
    fila = threading.RLock()

    def chama(*args, **mais):
        with fila:
            return chamar(*args, **mais)
    return chama


class Casa:
    def __init__(self) -> None:
        migracoes_reservadas.completar_nos_testes()      # o ramo que espera o número de outro ramo também sobe a casa, como nos testes
        self.servidor = os.environ["CONTATO_TESTE_BANCO_URL"]
        self.banco = f"prova_das_telas_{os.getpid()}"
        self.vez, self.gravou, self.pedidos = threading.RLock(), False, []
        os.environ[parecidas.VARIAVEL_FUNCAO_DE_FORA] = os.environ[fornecedores_na_tela.VARIAVEL_FUNCAO_DE_FORA] = "inventada"
        nuvem.invocar, nuvem.disparar = _invocar, lambda *a, **k: None
        # o modelo leva um segundo para responder, como na nuvem, e a página não fica parada esperando
        # os assuntos do plano inventado, em ordem: 1 alimentos, 2 manutenção, 3 escritório, 4 vestuário
        def modelo(perguntas):
            time.sleep(1)
            servico = any("manutenção" in p["texto"].lower().split("o pedido")[-1] for p in perguntas.values())
            tudo = {"plano": "ASSUNTOS: 2, 4" if servico else "ASSUNTOS: 4, 2", "dotacao": "DOTACOES: 1, 2, 3",
                    "motivo": "A secretaria precisa de manutenção para os aparelhos das unidades de saúde. Sem ela, as salas de atendimento ficam sem climatização." if servico else
                              "A secretaria precisa de camisetas para identificar quem atende nas unidades. Sem elas, a pessoa atendida não sabe quem é da equipe."}
            return {k: tudo[k] for k in perguntas}
        tela.perguntar_ao_modelo = modelo
        tela.julgar_candidatas = lambda objeto, candidatas: {"escolha": candidatas[0]["chave_compra"], "votos": {}, "custo_usd": 0.0}
        # o texto de exemplo sai na mesma hora do clique. A pesquisa de preços é a de verdade, numa base com preços inventados
        os.environ[documento.VARIAVEL_DO_EXEMPLO] = "1"
        redator_de_exemplo.escrever_sem_esperar = lambda evento: redator_de_exemplo.escrever(evento, self.fonte.chamar)
        migracoes_reservadas.completar_nos_testes()      # o número guardado para um pacote que ainda não chegou vira uma migração vazia, como nos testes
        self._administra(f"CREATE DATABASE {self.banco}_molde")
        molde = db.conectar("compras", self._url("_molde"), pasta_migracoes=compras_banco.PASTA)
        self.numeros = _semear(molde)
        molde.close()
        self.con = None
        self.volta_ao_comeco(sempre=True)
        casa = self

        class Porta(BaseHTTPRequestHandler):
            def _atende(self) -> None:
                casa._atende(self)
            do_GET = do_POST = do_HEAD = _atende

            def log_message(self, *_a) -> None:
                pass
        self.porta = ThreadingHTTPServer(("127.0.0.1", 0), Porta)
        self.porta.daemon_threads = True
        threading.Thread(target=self.porta.serve_forever, daemon=True).start()
        self.raiz = f"http://127.0.0.1:{self.porta.server_port}{BASE}"

    def _url(self, fim: str = "") -> str:
        return re.sub(r"/[^/?]*(\?.*)?$", f"/{self.banco}{fim}", self.servidor)

    def _administra(self, comando: str) -> None:
        with psycopg.connect(self.servidor, autocommit=True) as con:
            con.execute(comando)

    def volta_ao_comeco(self, sempre: bool = False) -> None:
        """O banco volta ao molde, se algum pedido pode ter gravado alguma coisa."""
        with self.vez:
            if not (self.gravou or sempre):
                return
            if self.con:
                self.con.close()
            self._administra(f"DROP DATABASE IF EXISTS {self.banco} WITH (FORCE)")
            self._administra(f"CREATE DATABASE {self.banco} TEMPLATE {self.banco}_molde")
            self.con, self.gravou = db.abrir(self._url()), False
            self.fonte = tela.fonte_direta(self.con)
            self.fonte._chamar = _uma_por_vez(self.fonte._chamar)

    def fecha(self) -> None:
        self.porta.shutdown()
        self.con.close()
        for fim in ("", "_molde"):
            self._administra(f"DROP DATABASE IF EXISTS {self.banco}{fim} WITH (FORCE)")

    def _atende(self, h: BaseHTTPRequestHandler) -> None:
        partes, corpo = urlsplit(h.path), h.rfile.read(int(h.headers.get("content-length") or 0)).decode()
        campos = {k: v[0] for k, v in parse_qs(corpo).items()}
        evento = {"rawPath": partes.path, "rawQueryString": partes.query, "body": corpo, "requestContext": {"http": {"method": h.command}}, "headers": dict(h.headers.items()),
                  "cookies": [c.strip() for c in (h.headers.get("cookie") or "").split(";") if c.strip()]}
        with self.vez:
            self.gravou = self.gravou or (h.command == "POST" and campos.get("acao") != "linha" and not partes.path.endswith(("/entrar", "/renovar")))
            try:
                r = tela.tratar(evento, self.fonte, SEGREDO, BASE)
            except tela.FonteIndisponivel as erro:
                self.pedidos.append(f"{h.command} {partes.path} ficou sem resposta: {str(erro)[:160]}")
                r = tela.resposta_da_queda(evento, BASE)
            except Exception as erro:  # noqa: BLE001 - o erro do servidor é um dos defeitos que a prova lista
                self.pedidos.append(f"{h.command} {partes.path} quebrou no servidor: {type(erro).__name__}: {str(erro)[:160]}")
                r = {"statusCode": 500, "headers": {"content-type": "text/plain; charset=utf-8"}, "body": json.dumps(str(type(erro)))}
        dados = base64.b64decode(r["body"]) if r.get("isBase64Encoded") else r["body"].encode()
        try:
            h.send_response(r["statusCode"])
            for k, v in [*r["headers"].items(), *(("set-cookie", c.replace("; Secure", "")) for c in r.get("cookies", [])), ("content-length", str(len(dados)))]:
                h.send_header(k, v)
            h.end_headers()
            h.wfile.write(dados)
        except (BrokenPipeError, ConnectionResetError):
            pass
