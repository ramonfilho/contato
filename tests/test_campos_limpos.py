"""Todo campo de todo formulário das telas chega limpo às regras, e a senha chega como foi escrita (24/12/2026).

Para que serve: o caractere que não aparece na tela, colado junto do texto, não faz a página recusar o que a pessoa vê certo. A limpeza mora num lugar só
(tela_do_piloto._campos), e campo novo já nasce coberto: este teste não tem lista de campos.
Entrada: as telas sobre o banco de teste, nos dois perfis. O teste anda por elas como quem clica: segue os links e envia os formulários que encontra.
O que acontece: cada formulário é enviado duas vezes, com os valores limpos e com a marca no começo, no meio e no fim de cada campo.
Saída: as mesmas chamadas ao banco nas duas vezes, e nenhum campo escrito no código das telas que o teste não tenha encontrado numa página."""
from __future__ import annotations

import datetime as dt
import html
import re
import threading
import unicodedata
from pathlib import Path
from urllib.parse import urlencode, urlsplit

import pytest

from contato import acesso_do_piloto as acesso
from contato import chamadas_de_ia, db, falta_no_pedido, fornecedores_na_tela, nuvem, processo_da_compra, tela_das_intencoes, tela_de_quem_pede
from contato import tela_compras_parecidas as parecidas
from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from contato.caracteres_dos_campos import SOMEM, VIRAM_ESPACO
from contato.lambdas import compras_banco
from tests.test_compras_para_escolher import DE_FORA, _compra
from tests.test_consertos_do_qa import CONFIRMA
from tests.test_fornecedores_do_piloto import ALFA, SAUDE, _contrato, _de_fora
from tests.test_pedido_pelo_catalogo import BASE, SEGREDO, semear_catalogo
from tests.test_troca_do_dado import FICHA

CHAVE = "chave-de-teste-0001"
PASTA = Path(tela.__file__).parent
FONTES = [*sorted(PASTA.glob("tela_*.py")), PASTA / "fornecedores_na_tela.py"]
DAS_LINHAS = ("papel sulfite", "papel toalha", "caneta esferográfica", "limpeza predial")      # um item do catálogo de teste para cada linha do pedido, que não aceita item repetido


def SUJO(valor):  # noqa: N802 - o valor com marca no começo, no meio e no fim
    return f"\ufeff\u200b{valor[:1]}\u200e{valor[1:]}\u202a\u00a0\x1f\ufeff"


@pytest.fixture
def con(novo_banco_url, monkeypatch):
    conexao = db.conectar("compras", novo_banco_url(), pasta_migracoes=compras_banco.PASTA)
    acesso.semear_cadastro(conexao, acesso.carregar_cadastro())
    for email, papel, secretaria, custo in (("central@teste.invalid", "central", None, {"ve_custo": True}), ("saude@teste.invalid", "secretaria", "saude", {})):
        acesso.criar_usuario(conexao, prefeitura="contagem", email=email, nome="Teste", papel=papel, secretaria=secretaria, senha_clara=CHAVE, **custo)
    semear_catalogo(conexao)
    with db.escrever(conexao):
        _contrato(conexao, "CT-1", SAUDE, "Farmácia Alfa Ltda", ALFA, 100.0)
    for n in (1, 2, 3):
        _compra(conexao, n, f"Aquisição de papel sulfite {n}")
    chamadas_de_ia.gravar(conexao, dict(tarefa="ler_plano", modelo="modelo-x", uso={"entrada": 1, "saida": 1, "cache_lidos": 0, "cache_escritos": 0}, custo=0.01,
                                        lote=False, itens=1, inicio=db.agora_iso(), passo="ler_plano", documento="plano", tipo="leitura"))
    quem = conexao.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    processo_da_compra.abrir(conexao, quem, sistema="edital-com-ia", secretaria="saude", referencia="2026/1", titulo="papel sulfite")
    monkeypatch.setitem(visual.SISTEMAS_NA_NAVEGACAO, "plano-anual", "Plano anual")          # fora do menu, e com formulário no código
    monkeypatch.setenv(fornecedores_na_tela.VARIAVEL_FUNCAO_DE_FORA, "funcao-de-fora")
    monkeypatch.setenv(parecidas.VARIAVEL_FUNCAO_DE_FORA, "funcao-de-fora")
    monkeypatch.setattr(tela, "vetor_do_pedido", lambda objeto: (None, {}))
    monkeypatch.setattr(tela, "julgar_candidatas", lambda objeto, candidatas: {"escolha": None, "custo_usd": 0.0})
    monkeypatch.setattr(nuvem, "disparar", lambda *a: None)
    yield conexao
    conexao.close()


def _atributos(marca):
    return {k: html.unescape(v) for k, v in re.findall(r'([\w-]+)="([^"]*)"', marca)}


def _formularios(corpo):
    """Cada formulário da página, com um envio por botão: (método, endereço, {campo: valor}, os campos de senha)."""
    for abre, dentro in re.findall(r"<form\b([^>]*)>(.*?)</form>", corpo, re.S):
        campos, senhas = {}, set()
        for marca in re.findall(r"<input\b[^>]*>", dentro):
            a = _atributos(marca)
            if "name" not in a or (a.get("type") == "radio" and a["name"] in campos):
                continue
            if a.get("type") == "password":
                senhas.add(a["name"])
            exemplo = "novo@teste.invalid" if a["name"] == "email" else {"password": CHAVE, "date": "2026-12-24", "hidden": "", "radio": ""}.get(
                a.get("type"), "16" if "inputmode" in a else "papel sulfite")
            # a troca digitada e não procurada faz a página voltar para a pessoa conferir. O campo dela vai vazio, para o pedido abrir, e tem o teste dele em
            # tests/test_pedido_pelo_catalogo.py
            campos[a["name"]] = a.get("value") or ("" if "data-procurado" in a else exemplo)
        for nome, texto in re.findall(r'<textarea\b[^>]*\bname="([^"]+)"[^>]*>(.*?)</textarea>', dentro, re.S):
            linha = re.fullmatch(r"t_(\d+)", nome)
            campos[nome] = html.unescape(texto) or ([*DAS_LINHAS, *(f"peça {n}" for n in range(5, 51))][int(linha[1]) - 1] if linha else "papel sulfite")
        for marca, opcoes in re.findall(r"<select\b([^>]*)>(.*?)</select>", dentro, re.S):
            valores = [html.unescape(v) for v in re.findall(r'<option value="([^"]*)"', opcoes)]
            if "name" not in _atributos(marca):          # a fonte do dinheiro só preenche o campo da verba, e o navegador não a envia
                continue
            campos[_atributos(marca)["name"]] = next((v for v in valores if v), "")
        a = _atributos(abre)
        botoes = [_atributos(b) for b in re.findall(r"<button\b([^>]*)>", dentro)]
        for nome, valor in sorted({(b.get("name", ""), b.get("value", "")) for b in botoes} or {("", "")}):
            yield a.get("method", "get").upper(), a.get("action", ""), {**campos, **({nome: valor} if nome else {})}, senhas


class Visita:
    """Uma pessoa andando pelas telas. `chamadas` guarda o que cada pedido mandou ao banco e às outras funções."""

    def __init__(self, con, monkeypatch, email=None):
        self.chamadas, self.vistos, self.lidas = [], {}, set()
        vez = threading.Lock()              # a página que lê duas coisas juntas tem uma ligação para cada uma na nuvem, e aqui as duas dividem a mesma

        def chamar(op, argumentos, leitura_s=None):
            self.chamadas.append((op, argumentos))
            if op == "acesso.mudar_usuario":
                return {"mudou": True}      # bloquear ou trocar a senha de verdade poria para fora a próxima pessoa do percurso
            if op == "compra.cancelar":
                return {"feito": True}       # cancelar de verdade fecharia a compra para o resto do percurso
            with vez:
                return compras_banco.executar(con, op, argumentos)

        def invocar(funcao, evento, **k):
            self.chamadas.append((funcao, evento))
            return DE_FORA if evento["op"] == parecidas.OP_DE_FORA else {"ok": True, "resultado": _de_fora()}
        monkeypatch.setattr(nuvem, "invocar", invocar)
        self.fonte, self.cookies = tela.Fonte(chamar), []
        if email:
            r = self.pedir("POST", f"{BASE}/entrar", {"email": email, "senha": CHAVE})
            self.cookies = [next(c for c in r["cookies"] if c.startswith(tela.COOKIE + "=")).split(";")[0]]

    def pedir(self, metodo, endereco, campos=None):
        partes, corpo = urlsplit(endereco), urlencode(campos or {})
        self.chamadas.clear()
        return tela.tratar({"rawPath": partes.path, "rawQueryString": corpo if metodo == "GET" and campos is not None else partes.query,
                            "body": corpo if metodo == "POST" else "", "requestContext": {"http": {"method": metodo}, "timeEpoch": 1_798_000_000_000}, "cookies": self.cookies},
                           self.fonte, SEGREDO, BASE)

    def _formularios_novos(self, corpo):
        for metodo, acao, valores, senhas in _formularios(corpo):
            quem = (metodo, urlsplit(acao).path, frozenset(valores), valores.get("acao"))
            if quem not in self.vistos:
                self.vistos[quem] = (metodo, acao, valores, senhas)
                yield metodo, acao, valores

    def olhar(self, endereco):
        """Os formulários de uma página só, sem seguir os links dela, que outra caminhada já segue. Quem os envia é o teste."""
        r = self.pedir("GET", endereco)
        assert r["statusCode"] == 200, (endereco, r["statusCode"])
        return list(self._formularios_novos(r["body"]))

    def andar(self, inicio):
        """De link em link, uma página de cada tipo. O endereço que esta pessoa já abriu em outra caminhada não se abre de novo pelo link, e a compra seguinte do mesmo tipo entra no lugar dele."""
        fila, abertos = [("GET", inicio, None)], set()
        while fila:
            r = self.pedir(*fila.pop(0))
            if r["statusCode"] == 303:
                if self._novo(abertos, r["headers"]["location"]):
                    fila.append(("GET", r["headers"]["location"], None))
                continue
            if not r["headers"]["content-type"].startswith("text/html"):
                continue
            for destino in map(html.unescape, re.findall(r'(?:href|data-outros)="([^"]+)"', r["body"])):
                if destino.startswith(BASE) and "/static/" not in destino and destino not in self.lidas and self._novo(abertos, destino):
                    self.lidas.add(destino)
                    fila.append(("GET", destino, None))
            fila += [(metodo, acao, valores) for metodo, acao, valores in self._formularios_novos(r["body"]) if not acao.endswith("/sair")]

    @staticmethod
    def _novo(abertos, endereco):
        partes = urlsplit(endereco)
        molde = (re.sub(r"\d+", "9", partes.path), tuple(sorted(p.split("=")[0] for p in partes.query.split("&"))))
        if molde in abertos:
            return False
        abertos.add(molde)
        return True


def _com_um_estudo_escrito(con):
    from contato import redator_de_exemplo
    chamar = lambda op, argumentos: compras_banco.executar(con, op, argumentos)  # noqa: E731
    dela = con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    compra = chamar("pedido.abrir", {"usuario_id": dela, "secretaria": "saude", "itens": [{"tipo": None, "codigo": None, "quantidade": "2", "texto": "cadeira de rodas", "unidade": "unidade"}]})["id"]
    chamar("compras_para_escolher.escolher", {"usuario_id": dela, "processo_id": compra, "tipo": "estudo_tecnico", "origem": "sem_modelo", "mostradas": [], "texto_buscado": "cadeira de rodas"})
    do_estudo = {"usuario_id": dela, "processo_id": compra, "tipo": "estudo_tecnico"}
    documento = chamar("documento.comecar", do_estudo)
    chamar("documento.guardar_ficha", {"usuario_id": dela, "documento_id": documento["documento_id"], "ficha": FICHA})
    redator_de_exemplo.escrever({"usuario_id": dela, "processo_id": compra, **documento}, chamar)
    # a caixa das frases só existe quando um dado foi corrigido numa parte e outra parte ainda diz o valor de antes
    for ordem, dias in ((1, 15), (2, 15), (1, 20)):
        sobre = next(p["id"] for p in chamar("documento.ler", do_estudo)["partes"] if p["ordem"] == ordem)
        r = chamar("documento.corrigir_parte", {**do_estudo, "ordem": ordem, "texto": f"A entrega será feita em até {dias} dias.", "sobre": sobre})
    assert r["trocou"] is True, r
    return compra


def _com_a_justificativa_por_escrever(con):
    """Com o Complete o pedido confirmado e o modelo escolhido, a compra de valor pequeno pergunta na página dela por que não precisa de estudo."""
    chamar = lambda op, argumentos: compras_banco.executar(con, op, argumentos)  # noqa: E731
    dela = con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    compra = chamar("pedido.abrir", {"usuario_id": dela, "secretaria": "saude", "itens": [{"tipo": None, "codigo": None, "quantidade": "2", "texto": "cadeira de rodas", "unidade": "unidade"}]})["id"]
    chamar("compras_para_escolher.escolher", {"usuario_id": dela, "processo_id": compra, "tipo": "estudo_tecnico", "origem": "sem_modelo", "mostradas": [], "texto_buscado": "cadeira de rodas"})
    chamar("complemento.confirmar", {"usuario_id": dela, "processo_id": compra, **CONFIRMA})
    chamar("compra.mudar_a_forma", {"usuario_id": dela, "processo_id": compra, "forma": "dispensa_por_valor"})
    return compra


def _com_a_divisao_por_confirmar(con):
    """O pedido de um item que se divide em tamanhos: a página dele pede a quantidade de cada um e a confirmação."""
    dela = con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    compra = compras_banco.executar(con, "pedido.abrir", {"usuario_id": dela, "secretaria": "saude", "itens": [{"tipo": None, "codigo": None, "quantidade": "40", "texto": "camiseta de malha", "unidade": "unidade"}]})["id"]
    assert [v["nome"] for v in compras_banco.executar(con, "complemento.ler", {"usuario_id": dela, "processo_id": compra})["pedido"]["variacoes"]] == ["tamanho"]
    return compra


def _com_outro_orgao_comprando(con):
    """Outro órgão abre registro de preços do mesmo item: a página da compra pergunta, antes do estudo técnico, se a secretaria entra junto."""
    chamar = lambda op, argumentos: compras_banco.executar(con, op, argumentos)  # noqa: E731
    dela = con.execute("SELECT id FROM usuario WHERE email = 'saude@teste.invalid'").fetchone()["id"]
    chamar("intencoes.conferir", {"lista": [{"unidade": "070014", "ano": 2026, "sequencial": 22, "orgao": "Um órgão de teste", "titulo": "Canetas", "aberta_em": None, "fim_em": (dt.date.today() + dt.timedelta(days=30)).isoformat(), "valor": 100}]})
    chamar("intencoes.gravar", {"unidade": "070014", "ano": 2026, "sequencial": 22, "itens": [
        {"codigo": "material 1003", "nome": "Caneta", "quantidade": 100, "unidade": "Unidade", "valor": 1, "sigilo": False, "lugares": [{"municipio": "Contagem", "uf": "MG", "quantidade": 100}]}]})
    compra = chamar("pedido.abrir", {"usuario_id": dela, "secretaria": "saude", "itens": [
        {"tipo": "material", "codigo": 1003, "quantidade": "2", "texto": "caneta", "unidade": "unidade", "escolha": {"por": "pessoa", "para": "caneta"}}]})["id"]
    chamar("compras_para_escolher.escolher", {"usuario_id": dela, "processo_id": compra, "tipo": "estudo_tecnico", "origem": "sem_modelo", "mostradas": [], "texto_buscado": "caneta"})
    chamar("complemento.confirmar", {"usuario_id": dela, "processo_id": compra, **CONFIRMA})
    return compra


def _com_um_nome_para_conferir(con):
    """O teste acabou há 31 dias, o aviso saiu há 8, e o nome de uma palavra só de uma conta está num texto: é quando a página Dados do teste mostra a lista de nomes."""
    con.execute("UPDATE usuario SET nome = 'Rosa' WHERE email = 'saude@teste.invalid'")
    con.execute("INSERT INTO fim_do_teste (prefeitura_id, terminou_em, avisado_em, aviso_mensagem) SELECT prefeitura_id, current_date - 31, now() - INTERVAL '8 days', 'mensagem-1' FROM usuario WHERE email = 'saude@teste.invalid' ON CONFLICT DO NOTHING")
    con.execute("INSERT INTO campo_da_compra (processo_id, etapa, campo, valor, usuario_id, gravado_em) SELECT 1, 'edital', 'responsavel', 'Falar com Rosa', id, '2026-12-27T12:00:00-03:00' FROM usuario "
                "WHERE email = 'saude@teste.invalid' ON CONFLICT DO NOTHING")


def _nas_ultimas_etapas(con, monkeypatch, quem):
    """Duas compras do setor de compras: uma à espera do parecer e outra à espera dos números, para as páginas mostrarem os formulários do fim. Ninguém foi nomeado para aprovar nesta secretaria."""
    import importlib.util

    from contato import pesquisa_de_precos, redator_de_exemplo
    espec = importlib.util.spec_from_file_location("casa_da_prova", Path(tela.__file__).resolve().parents[1] / "scripts" / "prova_das_telas" / "casa.py")
    casa = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(casa)
    monkeypatch.setattr(pesquisa_de_precos, "pesquisar", redator_de_exemplo.precos_de_exemplo)
    capa, *resto = redator_de_exemplo.PARTES["edital"]                                 # um dado além dos números, para a página dos números pedir também o que não tem nome certo
    monkeypatch.setitem(redator_de_exemplo.PARTES, "edital", [(capa[0], capa[1] + "\nLOCAL: [FALTA: o local da sessão]"), *resto])
    fonte = tela.Fonte.__new__(tela.Fonte)
    fonte._chamar = fonte.chamar = lambda op, argumentos: compras_banco.executar(con, op, argumentos)
    for parada in ("parecer", "numeros"):
        compra = fonte.chamar("pedido.abrir", {"usuario_id": quem, "secretaria": "educacao", "itens": [{"tipo": None, "codigo": None, "quantidade": "2", "texto": "cadeira de rodas", "unidade": "unidade"}]})["id"]
        yield parada, casa._levar(fonte, quem, compra, parada)


ANDADAS = []          # os formulários que a caminhada inteira achou, de uma visita em cada linha


def _achados(con, monkeypatch):
    """Os formulários de todas as páginas. A caminhada leva minutos, e quem só olha o que ela achou usa a do primeiro teste. Rodado sozinho, o teste anda."""
    if not ANDADAS:
        _todos(con, monkeypatch)
    return [achado for vistos in ANDADAS for achado in vistos]


def _todos(con, monkeypatch):
    visitas = [Visita(con, monkeypatch)]
    visitas[0].andar(f"{BASE}/entrar?volta={BASE}/pedido")                              # quem perdeu a sessão entra e volta para a página em que estava
    for email in ("central@teste.invalid", "saude@teste.invalid"):
        visitas.append(Visita(con, monkeypatch, email))
        if email.startswith("saude"):
            # a caixa de corrigir só existe no documento pronto de quem o escreve
            compra = _com_um_estudo_escrito(con)
            visitas[-1].andar(f"{BASE}/documento?processo={compra}&tipo=estudo_tecnico&de=compra")
            visitas[-1].andar(f"{BASE}/compra?processo={_com_a_justificativa_por_escrever(con)}")
            assert visitas[-1].olhar(f"{BASE}/completar?processo={_com_a_divisao_por_confirmar(con)}")
            assert visitas[-1].olhar(f"{BASE}/compra?processo={_com_outro_orgao_comprando(con)}")
            visitas[-1].andar(f"{BASE}/completar?processo={compra}&so=verba")          # a página do campo único, que só aparece num link quando a compra já passou dos preços
        else:
            _com_um_nome_para_conferir(con)
            for parada, compra in _nas_ultimas_etapas(con, monkeypatch, con.execute("SELECT id FROM usuario WHERE email = %s", (email,)).fetchone()["id"]):
                visitas[-1].andar(f"{BASE}/{'liberacoes' if parada == 'parecer' else 'publicar'}?processo={compra}")
        visitas[-1].andar(f"{BASE}/")
        for tipo in parecidas.TIPOS:                                                   # a etapa de cada documento, que o processo de teste ainda não alcançou
            visitas[-1].andar(f"{BASE}/compras-parecidas?processo=1&tipo={tipo}&trocar=1")
    ANDADAS[:] = [list(v.vistos.values()) for v in visitas]
    return visitas


# o campo que o código escreve por um nome guardado, e o nome que chega à página. O número do item some dos dois lados
ESCRITOS_POR_NOME = {"{CAMPO}": {tela_das_intencoes.CAMPO}, "{QUEM_PEDE}": {falta_no_pedido.QUEM_PEDE}, "{QUEM_PEDE}_{c}": {f"{falta_no_pedido.QUEM_PEDE}_{c}" for c, _, _ in tela_de_quem_pede.CAMPOS},
                     "v{n}ok": {"vnok"}, "v{n}pede": {"vnpede"}}


def _sem_numero(campo):
    if item := re.fullmatch(r"v\d+(ok|pede)", campo):
        return f"vn{item[1]}"
    return re.sub(r"\d+$", "n", campo) if "_" in campo else campo


def _sem_o_documento_novo(chamadas, valores):
    """Escrever de novo cria um documento a cada envio, e o número dele é do banco. Quando o número vem de um campo do formulário, ele fica na comparação."""
    return repr(chamadas) if "documento_id" in valores else re.sub(r"('documento_id': )\d+", r"\1o novo", repr(chamadas))


def test_a_marca_invisivel_em_qualquer_campo_de_qualquer_formulario_nao_muda_o_que_vai_ao_banco(con, monkeypatch):
    percorridos, com_chamada, operacoes = set(), set(), set()
    for v in _todos(con, monkeypatch):
        for metodo, acao, valores, _senhas in list(v.vistos.values()):
            percorridos |= {(urlsplit(acao).path, valores.get("acao", ""), _sem_numero(campo)) for campo in valores}
            if acao.endswith("/sair"):
                continue
            for _ in range(2):      # o primeiro envio pode mudar o que a página lê (a escolha gravada), e a comparação é entre dois envios no mesmo estado
                v.pedir(metodo, acao, valores)
            limpas = _sem_o_documento_novo(v.chamadas, valores)
            v.pedir(metodo, acao, {k: x if k in tela.CAMPOS_CRUS or not x else SUJO(x) for k, x in valores.items()})
            assert _sem_o_documento_novo(v.chamadas, valores) == limpas, (metodo, acao, valores.get("acao"))
            operacoes |= {op for op, _ in v.chamadas}
            if v.chamadas:
                com_chamada.add(urlsplit(acao).path)
    print(f"\ncampos percorridos: {len(percorridos)}, nomes diferentes: {len({c for _, _, c in percorridos})}, formulários: {len({(p, a) for p, a, _ in percorridos})}")
    assert com_chamada >= {f"{BASE}/{r}" for r in ("entrar", "pedido", "usuarios", "busca", "fornecedores", "custo-ia", "compras-parecidas")}
    assert operacoes >= {"pedido.encaixar", "pedido.abrir", "acesso.criar_usuario", "compras_para_escolher.escolher"}


def test_nenhum_campo_escrito_no_codigo_das_telas_ficou_fora_do_percurso(con, monkeypatch):
    achados = {_sem_numero(campo) for _, _, valores, _ in _achados(con, monkeypatch) for campo in valores}
    no_codigo = set()
    for arquivo in FONTES:
        texto = arquivo.read_text(encoding="utf-8")
        no_codigo |= {re.sub(r"\{n\}$", "n", nome) for nome in re.findall(r'<(?:input|textarea|select|button)\b[^>]*?\bname="([^"]+)"', texto)}
        no_codigo |= set(re.findall(r'_campo_select\("[^"]+", "([^"]+)"', texto))
    assert ESCRITOS_POR_NOME.keys() <= no_codigo
    no_codigo = {certo for nome in no_codigo for certo in ESCRITOS_POR_NOME.get(nome, {nome})}
    assert no_codigo - achados - {"{nome}", "{k}", "{_e(k)}", "{c}", "{id_}", "v{v["} - {"volta", "v_n"} == set()    # os seis são moldes, e os nomes que eles recebem estão no percurso
    # v_n são as opções à vista da linha do pedido: elas só movem a lista do item no navegador, e o servidor não as lê
    # volta é a página em que a pessoa estava quando a sessão acabou. Ninguém a escreve, e quem a confere é tests/test_pacote_de_interface.py


def test_a_senha_nunca_e_limpa_e_os_outros_campos_sempre(con, monkeypatch):
    for _metodo, _acao, valores, senhas in _achados(con, monkeypatch):
        sujos = {k: SUJO(x or "x") for k, x in valores.items()}
        lidos = tela._formulario({"body": urlencode(sujos)}, 10**6)
        assert {k for k in lidos if lidos[k] == sujos[k]} == senhas == set(valores).intersection(tela.CAMPOS_CRUS)
        # o texto de uma parte de documento é o único que guarda a quebra de linha, e cada linha dele sai limpa
        como = lambda k: tela.limpo_com_linhas if k in tela.CAMPOS_COM_LINHAS else tela.limpo  # noqa: E731
        assert all(lidos[k] == como(k)(x or "x") for k, x in valores.items() if k not in senhas)
    chave = "chave\ufeffde teste\u200b "                                              # quem criou a senha assim entra com ela, e só com ela
    acesso.criar_usuario(con, prefeitura="contagem", email="marca@teste.invalid", nome="M", papel="central", senha_clara=chave)
    v = Visita(con, monkeypatch)
    assert v.pedir("POST", f"{BASE}/entrar", {"email": "marca@teste.invalid\ufeff", "senha": chave})["statusCode"] == 303
    assert v.pedir("POST", f"{BASE}/entrar", {"email": "marca@teste.invalid", "senha": "chavede teste"})["statusCode"] != 303


def test_as_telas_so_leem_campo_pela_entrada_e_nenhuma_limpa_por_conta_propria():
    """parse_qs só existe dentro de _campos. A outra leitura é a do endereço de volta, em _depois_de_entrar, que só tira dele o número da compra. E nenhum campo lido de `campos`, `consulta` ou `escrito` é limpo depois."""
    fontes = {a.name: a.read_text(encoding="utf-8") for a in FONTES}
    assert sum(len(re.findall(r"\bparse_qsl?\(", t)) for t in fontes.values()) == 2 and fontes["tela_do_piloto.py"].count("parse_qs(bruto") == 1
    do_endereco = 'numero = dict(parse_qsl(dela.query)).get("processo", "")\n    if not re.fullmatch(r"[1-9][0-9]{0,8}", numero):'          # só o número passa
    assert fontes["tela_do_piloto.py"].count(do_endereco) == 1
    propria = re.compile(r"\b(?:campos|consulta|entrada|escrito)(?:\.get)?[(\[][^()]*[)\]]\)*\.(?:strip|split|replace)\(")
    assert [(nome, achado[0]) for nome, t in fontes.items() for achado in propria.finditer(t)] == []


def test_a_limpeza_nao_pergunta_a_tabela_de_caracteres_de_ninguem():
    """O Python 3.13 da nuvem e o 3.11 do Mac trazem tabelas diferentes, e o navegador traz a dele. A conta é fixa, igual em toda versão."""
    achados = [{i for i in range(0x110000) if e.match(chr(i))} for e in (tela.INVISIVEIS, tela.ESPACOS)]
    escritos = [{i for f in lista.split() for i in range(int(f.split("-")[0], 16), int(f.split("-")[-1], 16) + 1)} for lista in (SOMEM, VIRAM_ESPACO)]
    assert achados == escritos and [len(a) for a in achados] == [4221, 85] and not achados[0].intersection(achados[1])
    da_versao = re.compile(r"\\[sSwW]|\.trim\(|\.strip\(\)|\\p\{|unicodedata|isspace")
    servidor, pagina = (PASTA / "tela_do_piloto.py").read_text(encoding="utf-8"), (PASTA / "tela_estatica" / "tela.js").read_text(encoding="utf-8")
    for trecho in (re.search(r"def limpo\(.*?\n\n", servidor, re.S)[0], re.search(r"  var expressao = .*?var limpo = [^\n]+", pagina, re.S)[0],
                   (PASTA / "caracteres_dos_campos.py").read_text(encoding="utf-8")):
        assert da_versao.findall(trecho) == []


def test_o_invisivel_some_e_o_que_vale_por_espaco_vira_um_espaco_so():
    por_categoria = {}
    for i in range(0x110000):
        por_categoria.setdefault(unicodedata.category(chr(i)), []).append(i)
    assert [hex(i) for i in por_categoria["Cf"] if i != 0xFEFF and not tela.INVISIVEIS.fullmatch(chr(i))] == []
    assert [hex(i) for c in ("Cc", "Zs", "Zl", "Zp") for i in por_categoria[c] if not tela.ESPACOS.fullmatch(chr(i))] == [] and tela.ESPACOS.fullmatch("\ufeff")
    # as quatro letras em branco do coreano, o espaço do braile, o que sobra da figura copiada e os dois hieróglifos em branco. Quem acha os que faltam é o desenho de cada caractere, em
    # tests/test_pedido_no_navegador.py
    em_branco = {0x115F, 0x1160, 0x3164, 0xFFA0, 0x2800, 0xFFFC, 0x13441, 0x13442}
    ficam = [i for c, codigos in por_categoria.items() if c[0] in "LNPS" for i in codigos if i not in em_branco]
    assert [hex(i) for i in em_branco if tela.limpo(chr(i))] == []
    assert [hex(i) for i in ficam if tela.limpo(chr(i)) != chr(i)] == []                # letra, número, pontuação e símbolo não mudam
    assert tela.limpo(" a \u200b b\ufeffc\r\n1\u00a0000 ") == "a b c 1 000" and tela.limpo("ação - 15\u00a0% (R$ 2,50)") == "ação - 15 % (R$ 2,50)"


def test_o_navegador_nao_confere_o_email_e_o_de_quem_ja_tem_usuario_nao_muda(con, monkeypatch):
    """Com type="email" o navegador recusa a marca invisível antes de enviar. Quem confere é o banco, e o e-mail que ele aceita passa igual pela limpeza."""
    assert [a.name for a in FONTES if re.search(r'type="(?:email|url|number|tel)"', a.read_text(encoding="utf-8"))] == []
    telas = {"entrar": Visita(con, monkeypatch), "usuarios": Visita(con, monkeypatch, "central@teste.invalid")}
    for rota, v in telas.items():                                                      # sem o type="email", o corretor do teclado poderia trocar o e-mail digitado
        [campo] = re.findall(r'<input\b[^>]*\bname="email"[^>]*>', v.pedir("GET", f"{BASE}/{rota}")["body"])
        assert 'type="text" inputmode="email" autocapitalize="none" autocorrect="off" spellcheck="false"' in campo, rota
        assert _atributos(campo)["data-email"] == acesso.PADRAO_EMAIL.pattern and "@" in _atributos(campo)["data-erro"]  # a página confere pela regra do servidor
    v = Visita(con, monkeypatch)
    for email in ("central@teste.invalid", "Maria.Silva_2+compras-01@contagem.mg.gov.br"):
        assert acesso.PADRAO_EMAIL.match(email.lower()) and tela.limpo(email) == email
        if not email.startswith("central"):
            acesso.criar_usuario(con, prefeitura="contagem", email=email, nome="M", papel="central", senha_clara=CHAVE)
        for digitado in (email, f" {email} ", SUJO(email)):
            assert v.pedir("POST", f"{BASE}/entrar", {"email": digitado, "senha": CHAVE})["statusCode"] == 303, digitado
    aceitos = [chr(i) for i in range(0x3000) if acesso.PADRAO_EMAIL.match(f"a{chr(i)}b@teste.invalid")]
    assert len(aceitos) > 36 and all(tela.limpo(f"a{c}b") == f"a{c}b" for c in aceitos)
