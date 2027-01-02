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
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from contato import complemento_do_pedido, db, documentos_do_processo, modelo, nuvem, regras_do_edital
from contato import gasto_da_chave as gasto
from contato import tela_do_documento as documento
from contato import tela_do_piloto as tela
from contato.tela_da_compra import agora
from contato.lambdas import compras_banco
from contato.lambdas import redator as na_nuvem
from tests.test_busca_e_custo_do_piloto import BASE, SEGREDO
from tests.test_complemento_pela_tela import _campos
from tests.test_compra_em_andamento import andar, banco, certo, com_precos, escrever, papel, piloto, quem  # noqa: F401
from tests.test_redator_na_nuvem import CHAVE, PARTE, CopiasDaFuncaoDoBanco, ModeloDeMentira, _juntos, resposta

CHAVE_NOVA, REDATOR, BANCO, COFRE = "a-chave-da-outra-conta", "a-do-redator", "a-do-banco", "/o/nome/dela"
QUATRO = {"estudo_tecnico": "saude", "termo_de_referencia": "saude", "edital": "central", "minuta_do_contrato": "central"}
PEDE_PARA_A_PESSOA = re.compile(r"tente (novamente|de novo|outra vez)|tentar (novamente|de novo)|recarregue|fila|deu erro|ocorreu um erro", re.I)


# o que o navegador manda e a pessoa não vê. O campo de texto escondido também: é o que o pacote de interface guarda e devolve junto do texto dela
ESCONDIDO = r'<input type="(?:hidden"|hidden" hidden|text" hidden) name="([^"]+)" value="([^"]*)"'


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
        assert funcao == BANCO
        if tipo == "Event":                             # o registro de acesso é gravado sem ninguém esperar
            assert json.loads(corpo)["op"] == "registro_de_acesso.gravar"
            return b"", False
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

    def aperta(self, rota, consulta, botao, no_formulario="", **escrito):
        """Acha o botão aceso com esse nome, manda o formulário dele e volta o endereço para onde a página foi. `no_formulario` escolhe um entre os iguais."""
        for cabeca, miolo in re.findall(r"<form([^>]*)>(.*?)</form>", self.ve(rota, consulta), re.S):
            for atributos, dito in re.findall(r"<button([^>]*)>(.*?)</button>", miolo, re.S):
                nome = re.search(r"""aria-label=["']([^"']+)""", atributos)          # o nome do botão é o rótulo dele, quando há um
                if (nome[1] if nome else re.sub(r"<svg.*?</svg>|<[^>]+>", "", dito, flags=re.S).strip()) != botao or " disabled" in atributos or 'method="post"' not in cabeca or no_formulario not in cabeca:
                    continue
                marcadas = re.findall(r'<input id="[^"]+" name="([^"]+)" type="checkbox" value="([^"]*)" checked>', miolo)          # as frases que já vêm escolhidas
                campos = dict(re.findall(ESCONDIDO, miolo) + marcadas + re.findall(r'name="([^"]+)" value="([^"]*)"', atributos))
                r = self._pede("POST", re.search(r'action="([^"]+)"', cabeca)[1].removeprefix(BASE).split("?")[0], campos={**campos, **escrito})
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
    copias.fechar()


def lido(casa, compra, tipo):
    return certo("documento.ler", usuario_id=casa.ids[QUATRO[tipo]], processo_id=compra, tipo=tipo)


def envia_e_aprova(casa, compra, tipo):
    rota, onde, sim = ("/documento", f"processo={compra}&tipo={tipo}", "Aprovar") if tipo else ("/precos", f"processo={compra}", "Fechar o valor")
    casa.saude.aperta(rota, onde, "Enviar ao setor de compras")
    casa.central.aperta(rota, onde, sim)


def _prontas(casa, compra, tipo):
    return {p["ordem"]: p["id"] for p in lido(casa, compra, tipo)["partes"] if p["estado"] == "pronta"}


def copia_a_ficha(pedido, sistema):
    """O modelo de mentira deste percurso: a parte dos requisitos, ou a do pagamento, diz o pagamento e a vigência com os valores que recebeu na ficha, como o de verdade faz."""
    valor = lambda padrao: re.search(padrao, sistema)[1]          # noqa: E731
    if "Escreva só as partes abaixo" not in pedido:
        return resposta(pedido)
    frase = (f"\n\nO pagamento será feito em até {valor(r'Pagamento: em até ([^,]+),')}, contados da apresentação da nota fiscal.\n\n"
             f"A vigência do contrato será de {valor(r'Vigência do contrato: ([^,]+),')}, contados da assinatura.")
    return "\n".join(PARTE.format(n) + (frase if re.search("REQUISITOS|PAGAMENTO", titulo) else "") for n, titulo in re.findall(r"PARTE (\d+): ([^\n]*)", pedido))


def corrige(pessoa, casa, compra, tipo, de, para):
    """A pessoa abre a caixa da parte que diz `de`, troca por `para` e salva. Volta a página como ela fica depois."""
    p = next(p for p in lido(casa, compra, tipo)["partes"] if de in (p["texto"] or ""))
    destino = pessoa.aperta("/documento", f"processo={compra}&tipo={tipo}", "Salvar", f'id="corrigir-{p["ordem"]}"', texto_da_parte=p["texto"].replace(de, para))
    return pessoa.ve(*destino.partition("#")[0].split("?"))


def textos(casa, compra, tipo):
    return "\n".join((p["texto"] or "") + str(p["quadros"]) for p in lido(casa, compra, tipo)["partes"])


def do_corpo(casa, compra, tipo):
    """O texto do documento sem o Anexo I, que é o termo aprovado."""
    return "\n".join(p["texto"] or "" for p in lido(casa, compra, tipo)["partes"] if not p["chave"].startswith("anexo_i_"))


def _anexo_i(partes):
    return [(p["titulo"].partition(": ")[2].lower(), p["texto"] or "", p["quadros"]) for p in partes if p["chave"].startswith("anexo_i_")]


def _do_termo(casa, compra):
    return [(p["titulo"].strip(" .:").lower(), p["texto"] or "", p["quadros"]) for p in lido(casa, compra, "termo_de_referencia")["partes"] if p["texto"] or p["quadros"]]


def _nada_escrito_duas_vezes(casa, compra, tipo, antes, partida):
    """O que estava pronto quando a escrita parou não foi pedido ao modelo outra vez e continua como estava. Só a parte 1 é gravada de novo: ela ganha o pé da lei no fim."""
    pedidas = {int(n) for p in casa.mentira.pedidos[partida:] if p.startswith("Escreva só as partes abaixo") for n in re.findall(r"(?m)^PARTE (\d+): ", p)}
    agora = _prontas(casa, compra, tipo)
    return bool(antes) and bool(pedidas) and pedidas.isdisjoint(antes) and {ordem for ordem, gravada in antes.items() if agora[ordem] != gravada} <= {1}


def test_do_pedido_aos_quatro_documentos_numa_compra_so(casa, capsys):
    mentira, aws, saude, central = casa.mentira, casa.aws, casa.saude, casa.central
    lidas_pelo_modelo = lambda desde: sum(p.startswith("AS FRASES") for p in mentira.pedidos[desde:])          # noqa: E731 - uma por parte escrita

    mentira.responde = copia_a_ficha

    # o pedido e a escolha do modelo
    destino = saude.aperta("/pedido", "", "Abrir pedido", t_1="cadeira de rodas", n_1="2", u_1="", a_1="cadeira de rodas", i_1="nenhum", c_1="pessoa:cadeira de rodas")
    compra = int(re.search(r"processo=(\d+)", destino)[1])
    saude.aperta("/compra", f"processo={compra}", "Salvar", 'id="campos-forma"', forma="licitacao")          # o valor é pequeno, e o percurso é o do edital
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
    assert mentira.decisoes() == 1                       # a rodada que retomou usa a ficha guardada, e não decide outra vez

    # a pessoa corrige o prazo do contrato no estudo: a página diz que os próximos já saem com ele
    assert "A vigência do contrato será de 12 meses" in textos(casa, compra, "estudo_tecnico")
    pagina = corrige(saude, casa, compra, "estudo_tecnico", "será de 12 meses", "será de 18 meses")
    assert "Os próximos documentos já saem com o que você mudou (vigência do contrato)." in pagina and "ficou diferente" not in pagina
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
    termo = textos(casa, compra, "termo_de_referencia")
    assert mentira.decisoes() == 1 and "A vigência do contrato será de 18 meses" in termo and "12 meses" not in termo
    envia_e_aprova(casa, compra, "termo_de_referencia")

    # a requisição e a resposta do orçamento têm página própria em outra frente: aqui elas só precisam existir para a compra andar
    if certo("compra.ler", usuario_id=casa.ids["saude"], processo_id=compra)["documentos"].get("requisicao") is None:
        escrever(casa.ids["saude"], compra, "requisicao")
    for quem_faz, acao, por in (("saude", "enviou", "secretaria"), ("central", "aprovou", "compras"), ("central", "aprovou", "orcamento")):
        assert andar(casa.ids[quem_faz], compra, "requisicao", acao, por, **({"liberacao": papel("ha_dinheiro")} if por == "orcamento" else {}))["feito"] is True

    # 3- o edital e a minuta: dois cliques ao mesmo tempo, os dois escritos juntos, com o modelo fora do ar na primeira resposta de cada um
    partida, chamadas = len(aws.rodadas), len(mentira.pedidos)
    mentira.falhas, mentira.sempre = {chamadas + 1: "529", chamadas + 2: "demora"}, lambda: None
    _juntos(*[lambda: central.aperta("/documento", f"processo={compra}&tipo=edital", "Escrever o edital e a minuta")] * 2)
    assert sorted(r.pedido["tipo"] for r in aws.rodadas[partida:]) == ["edital", "minuta_do_contrato"]
    for tipo in ("edital", "minuta_do_contrato"):
        central.acompanha(compra, tipo)

    # o prazo corrigido no estudo está nos dois, e o dado corrigido aqui muda a ficha, sem mexer no que já foi aprovado: a página dele diz o que ficou diferente
    aprovado = textos(casa, compra, "termo_de_referencia")
    for tipo in ("edital", "minuta_do_contrato"):
        assert re.search(r"vigência[^.]{0,60} 18 meses", textos(casa, compra, tipo)) and not re.search(r"vigência[^.]{0,60} 12 meses", textos(casa, compra, tipo)), tipo
    assert "ficou diferente" not in saude.ve("/documento", f"processo={compra}&tipo=termo_de_referencia")
    pagina = corrige(central, casa, compra, "edital", "30 dias corridos", "20 dias corridos")
    assert "(prazo do pagamento)" in pagina
    assert textos(casa, compra, "termo_de_referencia") == aprovado and "em até 30 dias corridos, contados da apresentação" in aprovado
    for tipo in ("estudo_tecnico", "termo_de_referencia"):
        pagina = saude.ve("/documento", f"processo={compra}&tipo={tipo}")
        assert "Um dado ficou diferente neste documento." in pagina and "aqui está “30 dias corridos”" in pagina and "Agora vale “20 dias corridos”" in pagina and "O documento aprovado não muda." in pagina

    # o texto do edital e o da minuta, que vai no mesmo envio, esperam o clique. O Anexo I continua sendo o termo aprovado, letra por letra
    paga, pede = r"30 dias corridos, contados da apresentação", f"processo={compra}&tipo=edital"
    pagina = central.ve("/documento", pede)
    assert re.search(paga, do_corpo(casa, compra, "minuta_do_contrato")) and "Um dado da compra mudou." in pagina and "Minuta do contrato, parte " in pagina
    central.aperta("/documento", pede, "Trocar as escolhidas")
    do_edital = lido(casa, compra, "edital")["partes"]
    assert _anexo_i(do_edital) == _do_termo(casa, compra) and any(re.search(paga, texto) for _, texto, _ in _anexo_i(do_edital))
    for tipo in ("edital", "minuta_do_contrato"):
        assert "20 dias corridos" in do_corpo(casa, compra, tipo) and not re.search(paga, do_corpo(casa, compra, tipo)), tipo
    da_minuta = f"processo={compra}&tipo=minuta_do_contrato"
    pagina = central.ve("/documento", da_minuta)
    assert "O dado foi trocado neste documento" in pagina and "“30 dias corridos” virou “20 dias corridos”" in pagina and "Trocar as escolhidas" not in pagina
    central.aperta("/documento", da_minuta, "Desfazer")          # um clique, e a minuta volta ao que era, com a pergunta
    assert re.search(paga, do_corpo(casa, compra, "minuta_do_contrato"))
    central.aperta("/documento", da_minuta, "Está certo assim")
    pagina = central.ve("/documento", da_minuta)
    assert re.search(paga, do_corpo(casa, compra, "minuta_do_contrato")) and "disse que está certo assim" in pagina and "Trocar as escolhidas" not in pagina
    central.aperta("/documento", da_minuta, "Desfazer")
    central.aperta("/documento", da_minuta, "Trocar as escolhidas")
    assert not re.search(paga, do_corpo(casa, compra, "minuta_do_contrato"))

    # o termo aprovado diz outra coisa: a página conta a quem está com a vez, o edital não segue assim, e um clique devolve o termo com o motivo pronto
    pagina = central.ve("/documento", f"processo={compra}&tipo=edital")
    assert "O termo de referência aprovado diz outra coisa." in pagina and "o termo diz “30 dias corridos”, e agora vale “20 dias corridos”" in pagina
    assert "Devolver o termo de referência" not in saude.ve("/documento", f"processo={compra}&tipo=edital")
    assert "o termo aprovado ainda diz de outro jeito: prazo do pagamento" in str(certo("compra.andar", usuario_id=casa.ids["central"], processo_id=compra, etapa="edital", acao="enviou", por="compras")) or \
        lido(casa, compra, "edital")["documento"]["faltas"] > lido(casa, compra, "edital")["documento"]["faltas_da_capa"]
    # quem está com a vez diz que o termo está certo, e o aviso sai com o nome dessa pessoa. Desfeito, ele volta, e o termo é devolvido
    antes = textos(casa, compra, "termo_de_referencia")
    central.aperta("/documento", pede, "Está certo assim, no termo de referência")
    pagina = central.ve("/documento", pede)
    assert "diz outra coisa" not in pagina and "O termo de referência aprovado fica como está" in pagina and textos(casa, compra, "termo_de_referencia") == antes
    assert "o termo aprovado ainda diz de outro jeito" not in str(certo("documento.ler", usuario_id=casa.ids["central"], processo_id=compra, tipo="edital")["documento"]["o_termo_diz"])
    central.aperta("/documento", pede, "Desfazer, no termo de referência")
    central.aperta("/documento", pede, "Devolver o termo de referência")
    pagina = saude.ve("/documento", f"processo={compra}&tipo=termo_de_referencia")
    assert "Este documento foi devolvido para corrigir." in pagina and "Prazo do pagamento: o termo diz “30 dias corridos”, e agora vale “20 dias corridos”." in pagina
    assert "Um dado da compra mudou." in pagina and textos(casa, compra, "termo_de_referencia") == antes
    saude.aperta("/documento", f"processo={compra}&tipo=termo_de_referencia", "Trocar as escolhidas")
    assert not re.search(paga, textos(casa, compra, "termo_de_referencia")) and "20 dias corridos" in textos(casa, compra, "termo_de_referencia")
    corrige(saude, casa, compra, "termo_de_referencia", "18 meses", "24 meses")                      # e ela aproveita e muda a vigência
    if "Trocar as escolhidas" in saude.ve("/documento", f"processo={compra}&tipo=termo_de_referencia"):
        saude.aperta("/documento", f"processo={compra}&tipo=termo_de_referencia", "Trocar as escolhidas")
    envia_e_aprova(casa, compra, "termo_de_referencia")

    # aprovado de novo, a compra volta direto ao edital. O Anexo I é o termo de agora, e o corpo e a minuta ganharam o que a secretaria mudou
    assert certo("compra.ler", usuario_id=casa.ids["central"], processo_id=compra)["processo"]["etapa"] == "edital"
    assert _anexo_i(lido(casa, compra, "edital")["partes"]) == _do_termo(casa, compra)
    pagina = central.ve("/documento", pede)
    assert "Trocar as escolhidas" in pagina and "agora vale “24 meses”" in pagina, "o edital já escrito também espera o clique"
    central.aperta("/documento", pede, "Trocar as escolhidas")
    assert "Trocar as escolhidas" not in central.ve("/documento", pede)
    for tipo in ("edital", "minuta_do_contrato"):
        assert re.search(r"vigência[^.]{0,60} 24 meses", textos(casa, compra, tipo)) and not re.search(r"vigência[^.]{0,60} 18 meses", textos(casa, compra, tipo)), tipo
        d = lido(casa, compra, tipo)["documento"]
        assert d["o_termo_diz"] == [] and d["diferente"] == [], tipo
    assert "diz outra coisa" not in central.ve("/documento", f"processo={compra}&tipo=edital")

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
    achou = [(quem_leu, rota, consulta, m[0]) for quem_leu, rota, consulta, corpo in casa.lidas if (m := PEDE_PARA_A_PESSOA.search(re.sub(r"<(script|style|template data-molde-sem-ia).*?</(script|style|template)>|<[^>]+>", " ", corpo, flags=re.S)))]
    assert achou == [] and CHAVE not in "".join(capsys.readouterr()) and CHAVE_NOVA not in "".join(corpo for *_, corpo in casa.lidas)


def test_do_pedido_completo_ao_pronto_para_publicar_com_o_redator_da_nuvem(casa, banco):  # noqa: F811
    """As etapas uma entregando para a outra, pelas páginas (28/12/2026): o que a pessoa confirma no Complete o pedido chega à requisição e ao edital, as três respostas de fora entram pela página
    delas, e os números do fim caem na capa que o redator escreveu, sem mexer no corpo aprovado."""
    casa.mentira.responde, saude, central = copia_a_ficha, casa.saude, casa.central
    banco.execute("UPDATE usuario SET cargo = 'Assistente administrativo', matricula = '1234-5'")
    destino = saude.aperta("/pedido", "", "Abrir pedido", t_1="cadeira de rodas", n_1="2", u_1="", a_1="cadeira de rodas", i_1="nenhum", c_1="pessoa:cadeira de rodas")
    compra = int(re.search(r"/completar\?processo=(\d+)", destino)[1])
    onde = f"processo={compra}"
    saude.aperta("/completar", onde, "Avançar para a próxima etapa", **{**_campos(saude.ve("/completar", onde)), "aconteceu": "contrato", "endereco": "Rua Dois, 225, Centro", "plano": "sim", "dotacao": "outra",
                                                              "dotacao_outra": "1131.10.301.0016.2110.33903000"})
    saude.aperta("/compra", onde, "Salvar", 'id="campos-forma"', forma="licitacao")
    saude.aperta("/compras-parecidas", onde, "Escrever sem modelo")

    def escreve(pessoa, tipo, botao, *tipos):
        pessoa.aperta("/documento", f"{onde}&tipo={tipo}", botao)
        for t in tipos or (tipo,):
            pessoa.acompanha(compra, t)

    def responde(por, resposta, **mais):
        r = central._pede("POST", "/liberacoes", campos={"token": tela.token_do_formulario(SEGREDO, central.sessao), "processo": str(compra), "por": por, "resposta": resposta,
                                                         "dia": f"{agora().date():%d/%m/%Y}", **mais})
        assert r["statusCode"] == 303, re.sub(r"<[^>]+>", " ", r["body"])[:600]

    def preenche(pessoa, *tipos):
        """Cada dado que ficou marcado como falta, fora os da capa, a pessoa escreve na caixa da parte."""
        for tipo in tipos:
            while p := next((p for p in lido(casa, compra, tipo)["partes"] if "[FALTA" in (p["texto"] or "") and p["chave"] != "capa"), None):
                corrige(pessoa, casa, compra, tipo, re.search(r"\[FALTA:[^\]]+\]", p["texto"])[0], "o que a pessoa escreveu")

    escreve(saude, "estudo_tecnico", "Escrever o estudo técnico")
    envia_e_aprova(casa, compra, "estudo_tecnico")
    com_precos(casa.ids["saude"], compra)
    envia_e_aprova(casa, compra, None)
    escreve(saude, "termo_de_referencia", "Escrever o termo de referência")
    preenche(saude, "termo_de_referencia")
    envia_e_aprova(casa, compra, "termo_de_referencia")

    # a requisição já nasceu com o que a pessoa confirmou no pedido e com o valor da pesquisa de preços
    requisicao = {p["chave"]: p["texto"] for p in certo("documento.ler", usuario_id=casa.ids["saude"], processo_id=compra, tipo="requisicao")["partes"]}
    assert complemento_do_pedido.NO_PLANO in requisicao["pedido"] and "Rua Dois, 225, Centro" in requisicao["responsavel"] and "1131.10.301.0016.2110.33903000" in requisicao["dinheiro"]
    assert "R$ 220,00" in requisicao["itens"] and "Dotação orçamentária: 1131.10.301.0016.2110.33903000." in requisicao["previsao"]
    envia_e_aprova(casa, compra, "requisicao")
    responde("orcamento", "ha_dinheiro", numero="77/2026")

    # o edital e a minuta que o redator escreveu. Os números da capa não seguram a ida ao parecer
    escreve(central, "edital", "Escrever o edital e a minuta", "edital", "minuta_do_contrato")
    preenche(central, "edital", "minuta_do_contrato")
    central.aperta("/documento", f"{onde}&tipo=edital", "Mandar para o parecer")
    responde("juridico", "favoravel", numero="14/2026", texto_da_liberacao="Opino pela legalidade da disputa.")
    aprovado = {(tipo, p["ordem"]): p["texto"] for tipo in ("edital", "minuta_do_contrato") for p in lido(casa, compra, tipo)["partes"]}
    responde("autoridade", "autorizada", numero="31/2026")

    # só agora os números são obrigatórios. Eles entram na capa e nos lugares marcados, e o dia da disputa é contado de hoje
    pagina = central.ve("/publicar", onde)
    assert "Faltam os números" in pagina
    numeros = {"numero_do_edital": "15/2027", "numero_do_processo": "201/2027", "numero_do_pregao": "9/2027", "processo_no_sei": "26.0.000001234-5", "pregoeiro": "Célia Prado"}
    r = central._pede("POST", "/publicar", campos={"token": tela.token_do_formulario(SEGREDO, central.sessao), "processo": str(compra), "sugerido": re.search(r'name="sugerido" value="([^"]+)"', pagina)[1], **numeros})
    assert r["statusCode"] == 303, re.sub(r"<[^>]+>", " ", r["body"])[:600]
    capa = lido(casa, compra, "edital")["partes"][0]
    disputa = regras_do_edital.calendario(agora().date(), regras_do_edital.BENS).disputa
    for dito in ("EDITAL DE LICITAÇÃO Nº 15/2027", "PROCESSO LICITATÓRIO Nº 201/2027", "PREGÃO ELETRÔNICO Nº 9/2027", "Pregoeiro(a): Célia Prado", f"no dia {regras_do_edital.por_extenso(disputa)}, às"):
        assert dito in capa["texto"], dito
    for tipo in ("edital", "minuta_do_contrato"):
        for p in lido(casa, compra, tipo)["partes"]:
            assert "[FALTA" not in (p["texto"] or "") + str(p["quadros"]), (tipo, p["ordem"])
            if "[FALTA" not in (aprovado[tipo, p["ordem"]] or "") and p["chave"] != "capa":
                assert p["texto"] == aprovado[tipo, p["ordem"]], (tipo, p["ordem"], "o documento aprovado não muda")
    assert "O edital está pronto para publicar." in central.ve("/publicar", onde) and "Pronto para publicar" in saude.ve("/compra", onde)


def _na_funcao(aws, pedido):
    """Uma chamada direta à função do redator, como a do comando da troca da chave."""
    with ThreadPoolExecutor(1) as fio:
        rodada = SimpleNamespace(pedido=pedido, morta=False, saida=None)
        fio.submit(aws._rodar, rodada).result(60)
        return rodada.saida


def campos_do_botao(pagina, botao, no_formulario=""):
    """Os campos escondidos do formulário que tem este botão aceso, na página que a pessoa já tinha aberta."""
    for cabeca, miolo in re.findall(r"<form([^>]*)>(.*?)</form>", pagina, re.S):
        for atributos, dito in re.findall(r"<button([^>]*)>(.*?)</button>", miolo, re.S):
            nome = re.search(r"""aria-label=["']([^"']+)""", atributos)
            if (nome[1] if nome else re.sub(r"<[^>]+>", "", dito).strip()) == botao and " disabled" not in atributos and no_formulario in cabeca:
                return dict(re.findall(ESCONDIDO, miolo))
    return None


def ate_o_teto(casa, compra):  # noqa: F811
    """O modelo volta vazio sempre na mesma parte, e o documento perde as 6 chamadas do dia com outras partes prontas."""
    alvo = {}

    def responde(pedido, sistema):
        if pedido.startswith("Escreva só as partes abaixo") and alvo.setdefault("pedido", pedido) == pedido:
            return ""
        return resposta(pedido)
    casa.mentira.responde = responde
    casa.saude.aperta("/documento", f"processo={compra}&tipo=estudo_tecnico", "Escrever o estudo técnico")
    fim = time.monotonic() + 60
    while time.monotonic() < fim:
        if lido(casa, compra, "estudo_tecnico")["documento"]["falhas_que_restam"] == 0 and all(not r.fio.is_alive() for r in casa.aws.rodadas):
            return
        casa.saude.ve("/documento", f"processo={compra}&tipo=estudo_tecnico&pedaco=1&depois_de=0")
        time.sleep(0.3)
    raise AssertionError("não chegou ao teto")


def test_com_o_teto_do_dia_o_descartar_nao_esvazia_o_documento(casa, banco):  # noqa: F811
    compra = certo("pedido.abrir", usuario_id=casa.ids["saude"], secretaria="saude", itens=[{"tipo": None, "codigo": None, "quantidade": "2", "texto": "cadeira de rodas", "unidade": "unidade"}])["id"]
    certo("compras_para_escolher.escolher", usuario_id=casa.ids["saude"], processo_id=compra, tipo="estudo_tecnico", origem="sem_modelo", mostradas=[], texto_buscado="cadeira de rodas")
    assert certo("compra.mudar_a_forma", usuario_id=casa.ids["saude"], processo_id=compra, forma="licitacao")["mudou"] is True          # a página do estudo só abre com a forma confirmada
    ate_o_teto(casa, compra)
    onde = f"processo={compra}&tipo=estudo_tecnico"
    # chegar ao teto leva minutos de verdade (duas etapas), e aqui levou um segundo: o clique de 10 segundos (SEGUNDO_CLIQUE_S) não pode contar como o segundo da mesma ordem
    banco.execute("UPDATE documento_do_processo SET comecou_em = %s", ((datetime.fromisoformat(db.agora_iso()) - timedelta(minutes=9)).isoformat(),))
    antes = lido(casa, compra, "estudo_tecnico")
    prontas = [p["ordem"] for p in antes["partes"] if p["estado"] == "pronta"]
    pagina = casa.saude.ve("/documento", onde)
    casa.mentira.responde, pedidos = (lambda pedido, sistema: resposta(pedido)), len(casa.mentira.pedidos)
    # o que o navegador manda quando a pessoa aperta o botão na página que ela tinha aberta
    r = casa.saude._pede("POST", "/documento", campos=campos_do_botao(pagina, "Descartar e escrever de novo"))
    for rodada in casa.aws.rodadas:
        rodada.fio.join(20)
    depois = lido(casa, compra, "estudo_tecnico")
    assert depois["documento"]["versao"] == 1 and depois["documento"]["prontas"] == len(prontas), "as partes prontas saíram da tela"
    assert "data-sem-teto hidden" in pagina and r["statusCode"] == 400 and documento.DE_NOVO_SO_AMANHA in r["body"]
    # a mesma regra vale para a parte: presa na espera, ela seguraria o documento inteiro até amanhã
    da_parte = min(depois["partes"], key=lambda p: (p["estado"] != "pronta", p["ordem"]))
    r = casa.saude._pede("POST", "/documento", campos={**{k: v for k, v in campos_do_botao(pagina, "Descartar e escrever de novo").items() if k not in ("acao", "sobre")},
                                                       "acao": "parte_de_novo", "ordem": str(da_parte["ordem"]), "sobre": str(da_parte["id"])})
    assert r["statusCode"] == 400 and documento.DE_NOVO_SO_AMANHA in r["body"] and lido(casa, compra, "estudo_tecnico")["documento"]["prontas"] == len(prontas)
