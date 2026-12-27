"""O percurso inteiro de uma compra só: do pedido aos quatro documentos (estudo técnico, termo de referência, edital e minuta), pelas páginas do sistema (27/12/2026).

De verdade: as páginas (contato/tela_do_piloto.py), a função do banco com o usuário restrito, e a função do redator inteira, pela entrada que a nuvem chama (handler).
De mentira: o modelo, que fala como o de verdade e não cobra, e a nuvem (a classe Nuvem): a chamada sem espera vira uma linha de execução, e o cofre, a métrica e o e-mail
são listas. A pessoa aperta o botão que a página mostra: o teste acha o formulário dele no HTML e manda os campos escondidos que estão lá.
O que acontece no caminho, tudo na mesma compra:
1- estudo técnico: dois cliques ao mesmo tempo dão um documento só. O modelo falha três vezes, e a função morre no meio sem avisar ninguém. A página percebe sozinha e chama
   de novo, e o que já estava escrito não é escrito nem pago outra vez;
2- termo de referência: o crédito da conta acaba no meio. Sai um e-mail só, nada se perde, e com a chave nova no cofre ele termina da parte em que parou;
3- edital e minuta: dois cliques ao mesmo tempo, os dois escritos juntos, com o modelo fora do ar na primeira resposta de cada um.
Em nenhuma página, em nenhum momento, aparece um pedido para a pessoa tentar de novo."""
from __future__ import annotations

import html
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from contato import documentos_do_processo, modelo, nuvem
from contato import gasto_da_chave as gasto
from contato import tela_do_documento as documento
from contato import tela_do_piloto as tela
from contato.lambdas import compras_banco
from contato.lambdas import redator as na_nuvem
from tests.test_busca_e_custo_do_piloto import BASE, SEGREDO
from tests.test_compra_em_andamento import andar, banco, certo, com_precos, escrever, piloto, quem  # noqa: F401
from tests.test_redator_na_nuvem import CHAVE, CopiasDaFuncaoDoBanco, ModeloDeMentira, _juntos

CHAVE_NOVA, REDATOR, BANCO, COFRE = "a-chave-da-outra-conta", "a-do-redator", "a-do-banco", "/o/nome/dela"
QUATRO = {"estudo_tecnico": "saude", "termo_de_referencia": "saude", "edital": "central", "minuta_do_contrato": "central"}
PEDE_PARA_A_PESSOA = re.compile(r"tente (novamente|de novo|outra vez)|tentar (novamente|de novo)|recarregue|fila|deu erro|ocorreu um erro", re.I)


class Nuvem:
    """O pedaço da AWS que as duas funções usam. Uma rodada é uma execução da função do redator."""

    def __init__(self):
        self.chave, self.versao, self.emails, self.nomes, self.rodadas, self.erros, self.acabou = CHAVE, 1, [], set(), [], [], threading.Event()
        self.aqui = threading.local()

    def invocar(self, funcao, corpo, ambiente=None, leitura_s=0, tipo="RequestResponse"):
        if funcao == REDATOR:
            assert tipo == "Event"                      # quem chama não espera
            rodada = SimpleNamespace(pedido=json.loads(corpo), morta=False, saida=None)
            rodada.fio = threading.Thread(target=self._rodar, args=(rodada,), daemon=True)
            self.rodadas.append(rodada)
            rodada.fio.start()
            return b"", False
        assert funcao == BANCO and tipo == "RequestResponse"
        return json.dumps(compras_banco.handler(json.loads(corpo)), default=float).encode(), False

    def _rodar(self, rodada):
        self.aqui.rodada = rodada
        try:
            rodada.saida = na_nuvem.handler(rodada.pedido, SimpleNamespace(get_remaining_time_in_millis=lambda: 900_000))
        except na_nuvem.DocumentoParou as erro:         # é o que o alarme conta
            self.erros.append(str(erro))

    def banco_da_rodada(self, funcao, **pronto):
        """A função que a nuvem matou não grava mais nada e não solta a vez de escrever: o que ela pedir ao banco não chega, e ela não acorda mais."""
        if pronto:                                      # a segunda entrada da mesma rodada, para renovar a vez
            return BancoDaFuncao(funcao, **pronto)
        rodada = self.aqui.rodada

        def pela_rede(alvo, pedido):
            if rodada.morta:
                self.acabou.wait()
                raise na_nuvem.redator.Parar("a nuvem matou esta rodada")
            return nuvem.invocar(alvo, pedido)
        return BancoDaFuncao(funcao, invocar=pela_rede)

    def cliente(self, servico, **_):
        return self

    def get_parameter(self, Name, WithDecryption):
        if Name == COFRE + gasto.SUFIXO:
            return {"Parameter": {"Value": json.dumps({"versao_da_chave": self.versao, "desde": "2026-12-27T00:00:00-03:00"})}}
        assert Name == COFRE
        return {"Parameter": {"Value": self.chave if WithDecryption else "cifrado", "Version": self.versao, "LastModifiedDate": datetime.now(timezone.utc)}}

    def get_metric_data(self, **_):
        return {"MetricDataResults": []}

    def create_log_stream(self, logGroupName, logStreamName):
        if logStreamName in self.nomes:
            raise RuntimeError("ResourceAlreadyExistsException")
        self.nomes.add(logStreamName)

    def publish(self, TopicArn, Subject, Message):
        self.emails.append(Subject)


BancoDaFuncao = na_nuvem.Banco


class Pessoa:
    """Alguém com a sessão aberta, que só faz o que a página deixa."""

    def __init__(self, quem_e, usuario_id, lidas):
        self.nome, self.lidas, self.sessao = quem_e, lidas, tela.abrir_sessao(SEGREDO, usuario_id)

    def _pede(self, metodo, rota, consulta="", campos=None):
        corpo = "&".join(tela.urlencode({k: v}) for k, v in (campos or {}).items())
        r = tela.tratar({"rawPath": BASE + rota, "rawQueryString": consulta, "cookies": [f"{tela.COOKIE}={self.sessao}"], "body": corpo, "requestContext": {"http": {"method": metodo}}},
                        tela.fonte_pela_lambda(BANCO, guardar_cascata_segundos=0), SEGREDO, BASE)
        self.lidas.append((self.nome, rota, consulta, html.unescape(r["body"])))
        return r

    def ve(self, rota, consulta):
        r = self._pede("GET", rota, consulta)
        assert r["statusCode"] == 200, (rota, consulta, r["statusCode"])
        return html.unescape(r["body"])

    def aperta(self, rota, consulta, botao, **escrito):
        """Acha o botão aceso com esse nome, manda o formulário dele e volta o endereço para onde a página foi."""
        for cabeca, miolo in re.findall(r"<form([^>]*)>(.*?)</form>", self.ve(rota, consulta), re.S):
            for atributos, dito in re.findall(r"<button([^>]*)>(.*?)</button>", miolo, re.S):
                if re.sub(r"<svg.*?</svg>|<[^>]+>", "", dito, flags=re.S).strip() != botao or " disabled" in atributos or 'method="post"' not in cabeca:
                    continue
                campos = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)"', miolo) + re.findall(r'name="([^"]+)" value="([^"]*)"', atributos))
                r = self._pede("POST", re.search(r'action="([^"]+)"', cabeca)[1].removeprefix(BASE), campos={**campos, **escrito})
                assert r["statusCode"] == 303, (botao, r["statusCode"], re.sub(r"<[^>]+>", " ", r["body"])[:600])
                return r["headers"]["location"].removeprefix(BASE)
        raise AssertionError(f"a página {rota}?{consulta} não tem o botão aceso {botao} para {self.nome}")

    def acompanha(self, compra, tipo, ate_s=60, a_cada_s=0.3):
        """A página aberta: pergunta o que mudou, como o compra.js faz de 2 em 2 segundos, até o documento ficar pronto."""
        fim, prontas = time.monotonic() + ate_s, 0
        while time.monotonic() < fim:
            r = json.loads(self.ve("/documento", f"processo={compra}&tipo={tipo}&pedaco=1&depois_de=0"))
            assert r["prontas"] >= prontas, "uma parte que já estava pronta sumiu"
            prontas = r["prontas"]
            if r["terminou"]:
                return r
            time.sleep(a_cada_s)
        raise AssertionError(f"{tipo} não terminou em {ate_s} segundos, com {prontas} partes prontas")


@pytest.fixture
def casa(quem, monkeypatch):  # noqa: F811
    copias, mentira, aws = CopiasDaFuncaoDoBanco(), ModeloDeMentira(), Nuvem()
    for alvo, nome, valor in ((compras_banco, "_abrir", copias.abrir), (compras_banco, "_soltar", copias.soltar), (nuvem, "_invocar_leve", aws.invocar), (nuvem, "cliente", aws.cliente),
                              (nuvem, "ler_parametro", lambda nome, decifrar=False: aws.chave if (nome, decifrar) == (COFRE, True) else None), (na_nuvem, "Banco", aws.banco_da_rodada),
                              (modelo, "URL_API", f"http://127.0.0.1:{mentira.servidor.server_port}"),
                              # os tempos da nuvem, encurtados: a vez de quem morreu vence em 90 s, e a página chama de novo depois de 120 s sem notícia
                              (na_nuvem, "VALIDADE_DA_VEZ_S", 3), (na_nuvem, "RENOVA_A_CADA_S", 0.5), (na_nuvem, "ESPIA_A_CADA_S", 1.1), (documentos_do_processo, "PARADO_DEPOIS_DE_S", 4)):
        monkeypatch.setattr(alvo, nome, valor)
    monkeypatch.setattr(na_nuvem.redator.time, "sleep", time.sleep)
    for nome, valor in {documento.VARIAVEL_DO_REDATOR: REDATOR, na_nuvem.LIGADO: "1", na_nuvem.FUNCAO_BANCO: BANCO, na_nuvem.PARAMETRO_DA_CHAVE: COFRE, na_nuvem.TOPICO_DO_ALERTA: "topico",
                        gasto.VARIAVEL_DO_GRUPO: "/aws/lambda/redator", "AWS_LAMBDA_FUNCTION_NAME": REDATOR}.items():
        monkeypatch.setenv(nome, valor)
    monkeypatch.delenv(documento.VARIAVEL_DO_EXEMPLO, raising=False)
    lidas = []
    yield SimpleNamespace(mentira=mentira, aws=aws, lidas=lidas, **{n: Pessoa(n, quem[n], lidas) for n in ("saude", "central")}, ids=quem)
    aws.acabou.set()
    for rodada in aws.rodadas:
        rodada.fio.join(10)
    mentira.servidor.shutdown()
    for copia in copias.todas:
        copia.fechar()


def lido(casa, compra, tipo):
    return certo("documento.ler", usuario_id=casa.ids[QUATRO[tipo]], processo_id=compra, tipo=tipo)


def envia_e_aprova(casa, compra, tipo):
    rota, onde, sim = ("/documento", f"processo={compra}&tipo={tipo}", "Aprovar") if tipo else ("/precos", f"processo={compra}", "Fechar o valor")
    casa.saude.aperta(rota, onde, "Enviar ao setor de compras")
    casa.central.aperta(rota, onde, sim)


def _prontas(casa, compra, tipo):
    return {p["ordem"]: p["id"] for p in lido(casa, compra, tipo)["partes"] if p["estado"] == "pronta"}


def _nada_escrito_duas_vezes(casa, compra, tipo, antes, partida):
    """O que estava pronto quando a escrita parou não foi pedido ao modelo outra vez e continua como estava. Só a parte 1 é gravada de novo: ela ganha o pé da lei no fim."""
    pedidas = {int(n) for p in casa.mentira.pedidos[partida:] if p.startswith("DECISÕES") for n in re.findall(r"(?m)^PARTE (\d+): ", p)}
    agora = _prontas(casa, compra, tipo)
    return bool(antes) and bool(pedidas) and pedidas.isdisjoint(antes) and {ordem for ordem, gravada in antes.items() if agora[ordem] != gravada} <= {1}


def test_do_pedido_aos_quatro_documentos_numa_compra_so(casa, capsys):
    mentira, aws, saude, central = casa.mentira, casa.aws, casa.saude, casa.central
    lidas_pelo_modelo = lambda desde: sum(p.startswith("AS FRASES") for p in mentira.pedidos[desde:])          # noqa: E731 - uma por parte escrita

    # o pedido e a escolha do modelo
    destino = saude.aperta("/pedido", "", "Abrir pedido", t_1="cadeira de rodas", n_1="2", u_1="", a_1="cadeira de rodas", i_1="nenhum")
    compra = int(re.search(r"processo=(\d+)", destino)[1])
    saude.aperta("/compras-parecidas", f"processo={compra}", "Escrever sem modelo")

    # 1- o estudo técnico: dois cliques ao mesmo tempo, o modelo falha três vezes, e a função morre no meio sem avisar. Ninguém aperta mais nada
    def morre_no_meio():
        if lidas_pelo_modelo(0) > 3 and len(aws.rodadas) == 1:
            aws.rodadas[0].morta = True
    mentira.falhas, mentira.sempre = {2: "429", 4: "corta", 6: "erro_no_meio"}, morre_no_meio
    assert len(set(_juntos(*[lambda: saude.aperta("/documento", f"processo={compra}&tipo=estudo_tecnico", "Escrever o estudo técnico")] * 2))) == 1
    assert len(aws.rodadas) == 1
    while not aws.rodadas[0].morta:
        time.sleep(0.05)
    time.sleep(0.5)                                      # o que já estava a caminho do banco chega
    antes, partida = _prontas(casa, compra, "estudo_tecnico"), len(mentira.pedidos)
    saude.acompanha(compra, "estudo_tecnico")
    assert aws.rodadas[0].saida is None and len(aws.rodadas) > 1 and _nada_escrito_duas_vezes(casa, compra, "estudo_tecnico", antes, partida)
    envia_e_aprova(casa, compra, "estudo_tecnico")
    com_precos(casa.ids["saude"], compra)
    envia_e_aprova(casa, compra, None)

    # 2- o termo de referência: o crédito da conta acaba no meio, e a chave da outra conta entra no cofre
    partida = len(mentira.pedidos)
    mentira.sempre = lambda: mentira.sem_credito.add(CHAVE) if lidas_pelo_modelo(partida) > 2 else None
    saude.aperta("/documento", f"processo={compra}&tipo=termo_de_referencia", "Escrever o termo de referência")
    aws.rodadas[-1].fio.join(30)
    assert aws.rodadas[-1].saida["situacao"] == "sem_credito" and aws.rodadas[-1].saida["avisou"] is True
    antes, partida = _prontas(casa, compra, "termo_de_referencia"), len(mentira.pedidos)
    assert "O sistema está escrevendo." in saude.ve("/documento", f"processo={compra}&tipo=termo_de_referencia")
    aws.chave, aws.versao, mentira.chave = CHAVE_NOVA, 2, CHAVE_NOVA                             # é o que o comando da troca faz: grava no cofre, confere e manda continuar
    assert _na_funcao(aws, {"op": "redator.pronto", "chamar": False})["versao_da_chave"] == 2
    assert _na_funcao(aws, {"op": "redator.continuar"})["documentos"] == 1
    saude.acompanha(compra, "termo_de_referencia")
    assert _nada_escrito_duas_vezes(casa, compra, "termo_de_referencia", antes, partida)
    envia_e_aprova(casa, compra, "termo_de_referencia")

    # a requisição e a resposta do orçamento têm página própria em outra frente: aqui elas só precisam existir para a compra andar
    if certo("compra.ler", usuario_id=casa.ids["saude"], processo_id=compra)["documentos"].get("requisicao") is None:
        escrever(casa.ids["saude"], compra, "requisicao")
    for quem_faz, acao, por in (("saude", "enviou", "secretaria"), ("central", "aprovou", "compras"), ("central", "aprovou", "orcamento")):
        assert andar(casa.ids[quem_faz], compra, "requisicao", acao, por)["feito"] is True

    # 3- o edital e a minuta: dois cliques ao mesmo tempo, os dois escritos juntos, com o modelo fora do ar na primeira resposta de cada um
    partida, chamadas = len(aws.rodadas), len(mentira.pedidos)
    mentira.falhas, mentira.sempre = {chamadas + 1: "529", chamadas + 2: "demora"}, lambda: None
    _juntos(*[lambda: central.aperta("/documento", f"processo={compra}&tipo=edital", "Escrever o edital e a minuta")] * 2)
    assert sorted(r.pedido["tipo"] for r in aws.rodadas[partida:]) == ["edital", "minuta_do_contrato"]
    for tipo in ("edital", "minuta_do_contrato"):
        central.acompanha(compra, tipo)

    # os quatro prontos, inteiros, um de cada, com o custo de cada um gravado
    for rodada in aws.rodadas:
        if not rodada.morta:
            rodada.fio.join(30)
    for tipo, de_quem in QUATRO.items():
        d = lido(casa, compra, tipo)
        assert d["documento"]["estado"] == "pronto" and d["documento"]["versao"] == 1 and len(d["partes"]) > 5, tipo
        assert all(p["estado"] == "pronta" and (p["texto"] or p["quadros"]) for p in d["partes"]), tipo
        assert ("Escrito em " if tipo in ("edital", "minuta_do_contrato") else "Aprovado por ") in getattr(casa, de_quem).ve("/documento", f"processo={compra}&tipo={tipo}"), tipo
    custos = {l["documento"]: float(l["custo_usd"]) for l in certo("chamadas_de_ia.relatorio")["por_linha"]}
    assert len(custos) == 4 and all(custo > 0 for custo in custos.values()), custos
    assert certo("documento.parados") == [] and not aws.erros and [a for a in aws.emails if "parou de pagar" not in a] == [] and len(aws.emails) == 1
    achou = [(quem_leu, rota, consulta, m[0]) for quem_leu, rota, consulta, corpo in casa.lidas if (m := PEDE_PARA_A_PESSOA.search(re.sub(r"<(script|style).*?</\1>|<[^>]+>", " ", corpo, flags=re.S)))]
    assert achou == [] and CHAVE not in "".join(capsys.readouterr()) and CHAVE_NOVA not in "".join(corpo for *_, corpo in casa.lidas)


def _na_funcao(aws, pedido):
    """Uma chamada direta à função do redator, como a do comando da troca da chave."""
    with ThreadPoolExecutor(1) as fio:
        rodada = SimpleNamespace(pedido=pedido, morta=False, saida=None)
        fio.submit(aws._rodar, rodada).result(60)
        return rodada.saida
