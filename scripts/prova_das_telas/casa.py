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
from contato import chamadas_de_ia, db, fornecedores_na_tela, nuvem, registro_de_acesso
from contato import tela_compras_parecidas as parecidas
from contato import tela_do_piloto as tela
from contato import tela_visual as visual
from contato.lambdas import compras_banco
from contato.preparo_dos_precos import frase_sem_comparacao
from tests import migracoes_reservadas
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
    for n in range(60):         # duas páginas do registro de acesso, de todos os jeitos que ele fala
        registro_de_acesso.gravar(con, {"pedido": str(uuid.UUID(int=n)), "quando": time.time() - 60 * n, "usuario_id": n % 3 + 1, "resposta": 200, "endereco": "2804:14c:65a1:4f00:9d2e:7bff:fe31:88aa",
                                        **ACESSOS[n % len(ACESSOS)]})
    fonte, central, numeros = tela.fonte_direta(con), con.execute("SELECT id FROM usuario WHERE email = 'central@prova.invalid'").fetchone()["id"], []
    for n, (texto, secretaria) in enumerate((("papel sulfite a4", "educacao"), ("oxigênio medicinal", "saude"), ("arroz tipo 1", "educacao"), ("cadeira giratória com braço", "saude")) * 7):
        achado = fonte.encaixar([texto])[0]
        item = achado["item"] or achado["alternativas"][0]
        numeros.append(fonte.abrir_pedido(central, secretaria, [{"tipo": item["tipo"], "codigo": item["codigo"], "quantidade": str(n + 2), "texto": texto, "unidade": "unidade"}], f"prova{n}")["id"])
    with db.escrever(con):       # gente o bastante para a lista ter páginas
        for n in range(40):
            con.execute("INSERT INTO usuario (prefeitura_id, secretaria_id, email, nome, papel, senha_hash, acesso_bloqueado_em) SELECT prefeitura_id, secretaria_id, %s, %s, papel, senha_hash, %s "
                        "FROM usuario WHERE email = 'saude@prova.invalid'", (f"servidor{n:02d}@prova.invalid", f"Servidor Inventado {n:02d}", "2026-12-20T10:00:00-03:00" if n % 10 == 0 else None))
    return {"nos_precos": _na_etapa_dos_precos(con, fonte), **_com_os_papeis(con, fonte), "processo": numeros[0], "outro_processo": numeros[1], "da_saude": con.execute("SELECT id FROM usuario WHERE email = 'saude@prova.invalid'").fetchone()["id"]}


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
        self.servidor = os.environ["CONTATO_TESTE_BANCO_URL"]
        self.banco = f"prova_das_telas_{os.getpid()}"
        self.vez, self.gravou, self.pedidos = threading.RLock(), False, []
        os.environ[parecidas.VARIAVEL_FUNCAO_DE_FORA] = os.environ[fornecedores_na_tela.VARIAVEL_FUNCAO_DE_FORA] = "inventada"
        nuvem.invocar, nuvem.disparar = _invocar, lambda *a, **k: None
        tela.julgar_candidatas = lambda objeto, candidatas: {"escolha": candidatas[0]["chave_compra"], "votos": {}, "custo_usd": 0.0}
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
                r = tela._resposta(503, visual.pagina_que_volta(BASE, *tela._para_onde_volta(evento, BASE)))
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
