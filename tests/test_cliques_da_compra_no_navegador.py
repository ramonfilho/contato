"""Quantos cliques e quantas telas cada pessoa gasta numa compra, do pedido ao edital pronto para publicar, medidos no navegador (31/12/2026).

Para que serve: o clique que volta sem ninguém ver reprova aqui. A meta é de três a cinco cliques por pessoa em cada tarefa.
Entrada: o site de teste (tests/site_da_compra_apoio.py). O que acontece: uma pessoa por perfil leva a compra pelos botões da página, sempre pelo caminho mais curto que a tela oferece, e cada
clique e cada tela aberta entra na conta de quem clicou. Digitar não conta como clique, e a conta dos campos escritos sai à parte.
Saída: a conta por pessoa. CONTATO_CONTA_DOS_CLIQUES guarda o JSON no arquivo que ela disser, e CONTATO_FOTOS, uma foto de cada tela.
O dado que falta no edital de exemplo é preenchido por fora, porque ele não faz parte da conta."""
from __future__ import annotations

import json
import os
import re
import time
from collections import Counter
from pathlib import Path

import pytest

from contato import acesso_do_piloto as acesso
from contato import db, estudo_dispensado, orcamento_da_prefeitura, pesquisa_de_precos, redator_de_exemplo
from contato import etapas_da_compra as etapas
from contato.tela_da_compra import CONTINUAR
from tests.site_da_compra_apoio import CHAVE
from tests.test_compra_no_navegador import CORTES, sem_estudo_na_base, site  # noqa: F401 - a fixture do site
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do navegador

playwright = pytest.importorskip("playwright.sync_api")

SEGUE_SEM_ESTUDO = "Confirmar e seguir sem o estudo técnico"          # o botão da página da compra quando a forma não pede estudo
DE_QUEM = {"secretaria": "saude", "compras": "central", "aprovador": "ana", "orcamento": "ccoaf", "juridico": "juridico", "ressalvas": "central", "ordenador": "central", "autoridade": "autoridade"}


class Quem:
    def __init__(self, navegador, site, nome, largura, defeitos):  # noqa: F811
        self.nome, self.site, self.cliques, self.telas, self.escritos, self.passos, self.defeitos = nome, site, 0, 0, 0, [], defeitos
        self.pg = navegador.new_context(viewport={"width": largura, "height": 844}, locale="pt-BR").new_page()
        self.pg.set_default_timeout(20_000)
        self.pg.goto(site.raiz + "/entrar")
        self.pg.fill("#email", f"{nome}@teste.invalid")
        self.pg.fill("#senha", CHAVE)
        self.pg.click("form button[type=submit]")
        self.pg.wait_for_url(re.compile(r"/compras/?$"))
        self.pg.on("framenavigated", lambda f: self._abriu(f) if f == self.pg.main_frame else None)
        self.pg.on("pageerror", lambda e: defeitos.append(f"{nome}: erro de script: {e}") if not any(m in str(e) for m in ("Transition was skipped", "due to access control checks")) else None)
        self.antes = self.pg.url

    def _abriu(self, quadro):
        """A mesma tela com outro aviso no endereço, ou o pulo para um lugar dela, não é outra tela."""
        limpo = re.sub(r"[?&](feito|de|devolver)=[^&#]*|#.*", "", quadro.url)
        if limpo != self.antes:
            self.telas += 1
        self.antes = limpo

    def clica(self, nome, dentro="#conteudo", espera=None):
        alvo = self.pg.locator(dentro).get_by_role("link", name=nome, exact=True).or_(self.pg.locator(dentro).get_by_role("button", name=nome, exact=True)).locator("visible=true").first
        alvo.wait_for()
        for _ in range(40):
            if alvo.is_enabled():
                break
            time.sleep(0.1)
        with self.pg.expect_navigation():          # a página de antes pode ter o mesmo endereço da que vem
            alvo.click()
        self.cliques += 1
        self.passos.append(nome)
        if espera:
            self.pg.wait_for_url(re.compile(espera))
        self.pg.wait_for_load_state()
        return self.foto(nome)

    def seleciona(self, seletor, nome):
        self.pg.check(seletor)
        self.cliques += 1
        self.passos.append(nome)

    def escreve(self, seletor, texto):
        if self.pg.input_value(seletor) != texto:
            self.pg.fill(seletor, texto)
            self.escritos += 1

    def foto(self, onde):
        self.defeitos.extend(f"{self.nome}, {onde}: {c}" for c in self.pg.evaluate(CORTES))
        if pasta := os.environ.get("CONTATO_FOTOS"):
            Path(pasta).mkdir(parents=True, exist_ok=True)
            self.pg.wait_for_timeout(500)
            n = len(list(Path(pasta).glob("*.png"))) + 1
            self.pg.screenshot(path=f"{pasta}/{n:03d}_{self.nome}_{re.sub(r'[^a-z0-9]+', '-', onde.lower())}.png", full_page=True)
        return self


def _gente(site):  # noqa: F811
    """Quem aprova o estudo e o termo é nomeado na secretaria. A CCOAF, o jurídico e a autoridade entram quando o sistema tem o perfil deles."""
    con = site.con()
    acesso.criar_usuario(con, prefeitura="contagem", email="ana@teste.invalid", nome="Ana Lima", papel="secretaria", senha_clara=CHAVE, secretaria="saude")
    ids = {l["email"].split("@")[0]: l["id"] for l in con.execute("SELECT id, email FROM usuario").fetchall()}
    acesso.nomear_aprovador(con, ids["central"], ids["ana"], tipos=["estudo_tecnico", "termo_de_referencia"])
    nomes = ["saude", "central", "ana"]
    for papel, email in (("orcamento", "ccoaf"), ("juridico", "juridico"), ("autoridade", "autoridade")):
        if papel in acesso.PAPEIS:
            ids[email] = acesso.criar_usuario(con, prefeitura="contagem", email=f"{email}@teste.invalid", nome=f"Pessoa {email}", papel=papel, senha_clara=CHAVE)
            nomes.append(email)
    con.commit()
    return ids, nomes


def _completa_o_edital(site, central, compra):  # noqa: F811
    for tipo in ("edital", "minuta_do_contrato"):
        for p in site.chamar("documento.ler", {"usuario_id": central, "processo_id": compra, "tipo": tipo})["partes"]:
            if p["chave"] != "capa" and "[FALTA:" in (p["texto"] or ""):
                site.chamar("documento.corrigir_parte", {"usuario_id": central, "processo_id": compra, "tipo": tipo, "ordem": p["ordem"], "sobre": p["id"], "texto": re.sub(r"\[FALTA:[^\]]+\]", "15/01/2027", p["texto"])})


def _a_forma_sugerida(p):
    """A forma da compra já vem com a sugestão do sistema, assim que os preços chegam (ponto 73.7)."""
    p.pg.wait_for_function("() => { const f = document.querySelector('#forma_da_compra'); return !!f && !!f.value; }")


def _um_passo(p, s, compra, site, ids, ressalva, chegou):  # noqa: F811
    """O que a página pede agora, pelo caminho mais curto dela."""
    etapa, momento = s["etapa"], s["momento"]
    if chegou:                                            # a vez veio de outra pessoa: ela abre a lista e entra na compra
        p.pg.goto(p.site.raiz + "/compras")
        p.pg.wait_for_load_state()
        p.pg.locator(f'#conteudo .linha-compra a[href*="processo={compra}&"]').first.click()
        p.pg.wait_for_url(re.compile(r"/(compra|liberacoes|documento|precos|publicar)\?processo="))
        p.pg.wait_for_load_state()
        p.cliques += 1
        p.passos.append("Abrir pela lista")          # Continuar para quem está com a vez, que já abre a etapa
        p.foto("abrir pela lista")
    abre = lambda botao, onde: p if onde in p.pg.url else p.clica(botao, espera=onde)  # noqa: E731
    if etapa == "modelo":
        p.pg.locator("[name=modelo_da_compra]:checked").wait_for(state="attached")
        p.clica("Continuar", dentro="#responder")
    elif etapa == "estudo-tecnico" and momento == "escrever":          # quem concorda com a forma e o tipo confirma os dois num clique, e o mesmo clique manda escrever o estudo
        _a_forma_sugerida(p)
        p.clica(p.pg.locator("#responder button[type=submit]").inner_text().strip(), dentro="#responder", espera=r"/(documento|compra)\?processo=")
        if "/documento" in p.pg.url:
            p.pg.locator("text=/Escrito em/").first.wait_for(timeout=60_000)
            p.clica(p.pg.locator("#fim form button.primary").first.inner_text().strip(), dentro="#fim", espera=r"/compra\?processo=")
    elif momento == "escrever":
        abre(CONTINUAR, "/documento")
        p.clica(s["botao"], espera="/documento")
        p.pg.locator("text=/Escrito em/").first.wait_for(timeout=60_000)
        if etapa == "edital":
            _espera_os_dois(site, ids["central"], compra)
            _completa_o_edital(site, ids["central"], compra)
            p.pg.reload()
        p.clica(p.pg.locator("#fim form button.primary").first.inner_text().strip(), dentro="#fim", espera=r"/compra\?processo=")
    elif etapa == "pesquisa-de-precos":
        abre(s["botao"] if momento == "aprovar" else CONTINUAR, "/precos")
        p.clica("Enviar ao setor de compras" if momento != "aprovar" else "Fechar o valor", espera=r"/compra\?processo=")
    elif momento in ("conferir", "corrigir"):
        if etapa == "edital":                             # a compra sem disputa: os dois já nasceram, e o texto do modelo da prefeitura é colado por fora
            _completa_o_edital(site, ids["central"], compra)
        abre(CONTINUAR, "/documento")
        p.clica(p.pg.locator("#fim form button.primary").first.inner_text().strip(), dentro="#fim", espera=r"/compra\?processo=")
    elif momento == "aprovar":
        oque = etapas.O_QUE_SE_ESCREVE[etapa]
        p.clica(f"Ler {oque}", espera="/documento")
        p.clica("Aprovar", dentro="#fim", espera=r"/compra\?processo=")
    elif momento == "justificativa" and estudo_dispensado.chave(site.chamar("compra.ler", {"usuario_id": ids["central"], "processo_id": compra})):
        p.clica("Confirmar que serve e aprovar", dentro="#responder", espera=r"/compra\?processo=")
    elif momento == "justificativa":
        p.clica("Aprovar", dentro="#responder", espera=r"/compra\?processo=")
    elif momento == "justificar":
        p.escreve("#porque", "É o mesmo papel que as unidades já usam, e só a quantidade muda.")
        p.clica("Mandar para aprovação", dentro="#responder", espera=r"/compra\?processo=")
    elif momento in ("orcamento", "juridico", "ressalvas", "ordenador", "autoridade"):
        abre(CONTINUAR, "/liberacoes")
        if momento == "orcamento":
            p.escreve("#numero-da-liberacao", "77/2026")
            p.clica("Registrar que há dinheiro")
        elif momento == "juridico" and ressalva and not any(a["resposta"] == "com_correcoes" for a in site.chamar("compra.ler", {"usuario_id": ids["central"], "processo_id": compra})["andamentos"]):
            p.seleciona("input[value=com_correcoes]", "Com correções")
            p.escreve("#numero-da-liberacao", "12/2026")
            p.escreve("#texto-da-liberacao", "Falta dizer o índice que corrige o preço.")
            p.clica("Registrar e voltar ao edital")
        elif momento == "juridico":
            p.escreve("#texto-da-liberacao", "O edital segue a lei.")
            p.clica("Registrar o parecer favorável")
        elif momento == "ressalvas":
            p.clica("Registrar que atendem")
        elif momento == "ordenador":
            p.escreve("#texto-da-liberacao", "Secretária da pasta")
            p.clica("Registrar o atestado")
        else:
            p.clica("Registrar a autorização")
    elif momento == "numeros":
        abre(CONTINUAR, "/publicar")
        for campo, valor in (("numero_do_edital", "15/2027"), ("numero_do_processo", "201/2027"), ("numero_do_pregao", "9/2027"), ("processo_no_sei", "26.0.000001234-5"), ("pregoeiro", "Pregoeira de Teste")):
            if p.pg.locator(f"#p-{campo}").count():       # a compra sem disputa só pede o número do processo e o do SEI
                p.escreve(f"#p-{campo}", valor)
        p.clica("Gravar e deixar pronto para publicar")
    else:
        raise AssertionError((etapa, momento))


def _espera_os_dois(site, central, compra):  # noqa: F811
    for _ in range(300):
        d = site.chamar("compra.ler", {"usuario_id": central, "processo_id": compra})["documentos"]
        if all(d.get(t, {}).get("estado") == "pronto" for t in ("edital", "minuta_do_contrato")):
            return
        time.sleep(0.1)
    raise AssertionError("o edital e a minuta não terminaram")


def _o_modelo_confere(site):  # noqa: F811
    """Na nuvem, o modelo confere os preços assim que o pedido vira compra. Aqui a pesquisa de exemplo já sai conferida, e o resto do caminho é o de verdade."""
    def preparar(usuario_id, compra_id):
        site.chamar("precos.ler", {"usuario_id": usuario_id, "processo_id": compra_id})
        with acesso.acao_do_usuario(site.con(), usuario_id) as a:
            for item in pesquisa_de_precos._itens(a, compra_id):
                vale = pesquisa_de_precos._historia(a, compra_id, [item])[item["id"]]["vale"]
                if vale and not vale["conferido"]:
                    a.execute("INSERT INTO precos_achados_do_item (processo_id, item_id, item_como_estava, precos, conferido, pesquisados_em, usuario_id) SELECT processo_id, item_id, item_como_estava, precos, true, %s, usuario_id "
                              "FROM precos_achados_do_item WHERE id = %s", (db.agora_iso(), vale["id"]))
        return {"prontos": 1, "faltam": 0, **({"andou": True} if site.chamar("compra.seguir_a_sugestao", {"usuario_id": usuario_id, "processo_id": compra_id})["andou"] else {})}
    site.fonte.preparar_precos = preparar


def percorre(navegador, site, largura, *, quantidade="1.000", ressalva=False, repetida=False, sem_estudo=False, segunda=False, emergencia=""):  # noqa: F811
    """{quem: {cliques, telas, escritos, passos}} de uma compra inteira, e os defeitos vistos no caminho. `segunda` leva antes outra compra igual até o fim, sem contar. `repetida` é a compra que já tem o
    estudo na base, e `sem_estudo` a que segue com a justificativa aprovada no lugar dele. `emergencia` é o motivo de quem muda a forma na página da compra. Desde 02/01/2027 nada anda sozinho: a pessoa confirma a forma e o tipo antes do estudo."""
    defeitos: list[str] = []
    _o_modelo_confere(site)
    if not repetida:
        sem_estudo_na_base(site)
    orcamento_da_prefeitura.carregar(site.con())          # a lei do orçamento de verdade, de onde sai a verba sugerida
    site.con().commit()
    redator_de_exemplo.LIGACAO["pausa_s"] = 0.0
    ids, nomes = _gente(site)
    gente = {n: Quem(navegador, site, n, largura, defeitos) for n in nomes}
    for vez in range(2 if segunda else 1):
        for p in gente.values():
            p.cliques = p.telas = p.escritos = 0
            p.passos = []
        dela = gente["saude"]
        dela.pg.goto(site.raiz + "/compras")
        dela.antes = dela.pg.url
        dela.pg.get_by_role("link", name="Novo pedido").first.click()
        dela.pg.fill("#t_1", "papel sulfite a4" if repetida else "papel sulfite a4 branco")          # o estudo anterior só é apontado para o mesmo item
        dela.pg.fill("#n_1", quantidade)
        dela.pg.press("#n_1", "Tab")
        dela.pg.locator("[name=i_1]").first.wait_for(state="attached")
        dela.pg.get_by_role("button", name="Abrir pedido").click()
        dela.pg.wait_for_url(re.compile(r"/completar\?processo="))
        if not dela.pg.input_value("#endereco"):
            dela.pg.fill("#endereco", "Rua Dois, 225, Centro")
        assert dela.pg.locator("[name=dotacao][value^='1131.']:checked").count() == 1, "a verba sugerida já vem marcada, e quem concorda não clica nela"
        dela.pg.locator("label[for=aconteceu-1]").click()
        for campo, valor in (("cargo", "Assistente"), ("matricula", "123")):          # só na primeira vez, de quem ainda não tem os dois no cadastro
            if dela.pg.locator(f"#quem_pede_{campo}").is_visible():
                dela.escreve(f"#quem_pede_{campo}", valor)
        dela.pg.locator("[name=plano][value=sim]").check()
        dela.pg.locator("[name=modelo_da_compra]:checked").wait_for(state="attached")          # a melhor já vem escolhida, e o clique de baixo a confirma
        dela.pg.get_by_role("button", name="Avançar para a próxima etapa").click()
        try:
            dela.pg.wait_for_url(re.compile(r"/(compra|compras-parecidas)\?processo="))
        except playwright.TimeoutError:
            raise AssertionError(dela.pg.inner_text("#conteudo")[:1500]) from None
        dela.cliques, dela.passos = 5, ["Novo pedido", "Abrir pedido", "O estoque acabou", "A compra está no plano", "Avançar para a próxima etapa"]
        dela.pg.wait_for_load_state()
        dela.foto("confirmou")
        compra = max(l["id"] for l in site.con().execute("SELECT id FROM processo").fetchall())
        if emergencia:
            _a_forma_sugerida(dela)
            dela.pg.select_option("#forma_da_compra", "emergencia")
            dela.cliques += 2
            dela.passos += ["Forma da compra", "Emergência"]
            dela.escreve("#motivo-da-forma", emergencia)
            dela.clica(SEGUE_SEM_ESTUDO, dentro="#responder", espera=r"/compra\?processo=")
        ate, antes = time.monotonic() + 400, "saude"
        while time.monotonic() < ate:
            lida = site.chamar("compra.ler", {"usuario_id": ids["central"], "processo_id": compra})
            s = etapas.situar(lida)
            if s["momento"] == "pronto":
                break
            agora = DE_QUEM[s["vez"]]
            _um_passo(gente[agora], s, compra, site, ids, ressalva, agora != antes)
            antes = agora
        else:
            raise AssertionError((s["etapa"], s["momento"]))
        assert (SEGUE_SEM_ESTUDO in dela.passos) is bool(sem_estudo or emergencia), dela.passos
    return {n: {"cliques": p.cliques, "telas": p.telas, "escritos": p.escritos, "passos": p.passos} for n, p in gente.items()}, defeitos


CASOS = {"pequena": {"quantidade": "1.000", "sem_estudo": True}, "grande": {"quantidade": "20.000"}, "repetida": {"quantidade": "20.000", "repetida": True}, "ressalva": {"quantidade": "20.000", "ressalva": True},
         "emergencia": {"quantidade": "20.000", "emergencia": "A chuva derrubou o telhado da unidade."}}


@pytest.mark.parametrize("largura", [390, 1280])
@pytest.mark.parametrize("caso", CASOS)
def test_a_conta_dos_cliques(navegador, site, monkeypatch, caso, largura):  # noqa: F811
    conta, defeitos = percorre(navegador, site, largura, **CASOS[caso])
    if arquivo := os.environ.get("CONTATO_CONTA_DOS_CLIQUES"):
        with open(arquivo, "a", encoding="utf-8") as f:
            f.write(json.dumps({"caso": caso, "largura": largura, **conta}, ensure_ascii=False) + "\n")
    assert not defeitos, "\n".join(dict.fromkeys(defeitos))
    assert not Counter(r[2] for r in site.recusados), site.recusados


@pytest.mark.parametrize("largura", [390, 1280])
def test_mudar_a_forma_sao_tres_cliques_na_mesma_tela_para_quem_pede_quem_aprova_e_o_setor_de_compras(navegador, site, largura):  # noqa: F811
    defeitos: list[str] = []
    _o_modelo_confere(site)
    ids, _ = _gente(site)
    compra = site.chamar("pedido.abrir", {"usuario_id": ids["saude"], "secretaria": "saude", "itens": [{"tipo": None, "codigo": None, "quantidade": "1000", "texto": "papel sulfite a4", "unidade": "resma"}]})["id"]
    site.fonte.preparar_precos(ids["saude"], compra)
    for pessoa, forma, motivo in (("saude", "fornecedor_unico", "Só o fabricante vende a peça original."), ("ana", "licitacao", ""), ("central", "compra_por_ata", "Ata 12/2026, da Administração")):
        p = Quem(navegador, site, pessoa, largura, defeitos)
        p.pg.goto(f"{site.raiz}/compra?processo={compra}")
        p.pg.wait_for_load_state()
        aberta = p.pg.locator("#campos-forma")
        assert not aberta.is_visible()
        p.pg.get_by_role("link", name="Mudar a forma da compra").or_(p.pg.get_by_role("button", name="Mudar a forma da compra")).first.click()
        aberta.wait_for()
        p.foto("a forma aberta")
        p.pg.locator(f"label[for=forma-{forma}]").click()
        assert p.pg.locator("#motivo-da-forma").is_visible() is bool(motivo)
        if motivo:
            p.pg.fill("#motivo-da-forma", motivo)
        p.foto("a forma escolhida")
        aberta.get_by_role("button", name="Salvar").click()
        p.pg.wait_for_url(re.compile("feito=forma"))
        p.pg.wait_for_load_state()
        p.foto("a forma gravada")
        lida = site.chamar("compra.ler", {"usuario_id": ids[pessoa], "processo_id": compra})["forma"]
        assert (lida["escolha"]["valor"], lida["escolha"]["usuario_id"], lida.get("motivo") or "") == (forma, ids[pessoa], motivo)
    assert not defeitos, "\n".join(dict.fromkeys(defeitos))
