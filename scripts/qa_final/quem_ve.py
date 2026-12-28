"""Ponto 4, quem vê e quem pode o quê: uma pessoa tenta abrir, procurar e mudar a compra de outra secretaria, pela página e pelo endereço direto.

Entrada: as compras das duas secretarias, uma em cada etapa (copia.py), e a tabela permissoes.txt, que diz antes o que cada pessoa pode.
O que acontece, em quatro partes: 1) os endereços que a dona da compra tem na página dela são pedidos com a sessão de quem é de fora, 2) as listas e as buscas de quem é de fora não podem trazer
a palavra que só a compra da outra tem, 3) cada formulário que uma pessoa tem na página dela é mandado direto, sem a página, por quem não o tem, e o banco não pode mudar. Depois a pessoa certa
manda o mesmo formulário, e o banco tem de mudar: sem isso a recusa não prova nada, 4) os casos com nome do plano (permissoes.txt).
Saída: quem_ve.jsonl, uma linha por conferência."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit

from comum import AVISO, FALHOU, NAO_EXISTE, NAO_RODOU, PASSOU, Anota, Pessoa
from lugar import aberto

DE_FORA = {"saude": ("educacao", "aprova_educacao", "ninguem"), "educacao": ("saude", "aprova", "ninguem")}
DE_DENTRO = {"saude": ("saude", "aprova", "central"), "educacao": ("educacao", "aprova_educacao", "central")}
MARCAS = {"saude": "zarcão", "educacao": "jequitibá"}
TIPOS = ("pedido", "estudo_tecnico", "termo_de_referencia", "requisicao", "edital", "minuta_do_contrato")
PARADAS = ("estudo-tecnico", "enviado", "pesquisa-de-precos", "termo-de-referencia", "requisicao", "edital", "aprovacoes", "pronto")
LISTAS = ("/", "/compras", "/compras?busca=papel", "/compras?secretaria={dona}", "/busca?q=papel+sulfite", "/fornecedores?q=papel", "/plano-anual", "/plano-anual?q=papel", "/usuarios")
SO_REGISTRO = re.compile(r"registro_de_acesso|tentativa|heartbeat|sessao|log$")      # tabelas que anotam quem tentou: mudar aqui é o certo
COLHE = """() => [...document.querySelectorAll('form')].filter(f => f.method === 'post' && !f.querySelector('input[type=file]')).flatMap(f => {
  const campos = [...new FormData(f)].filter(([, v]) => typeof v === 'string'), vazios = [...f.elements].filter(e => e.name && !e.value && /^(text|textarea|search)$/.test(e.type)).map(e => e.name);
  const botoes = [...f.querySelectorAll('button[name]')].map(b => [[b.name, b.value]]);
  return (botoes.length ? botoes : [[]]).map(b => ({ url: f.action, campos: [...campos, ...b], vazios, nome: (f.querySelector('button.primary, button[type=submit], button') || {}).innerText || '' })); })"""


class Pedidos:
    """Os pedidos diretos de uma pessoa, com a sessão e o token dela, sem abrir a página."""

    def __init__(self, navegador, lugar, quem: str) -> None:
        self.pessoa, self.quem, self.raiz = Pessoa(navegador, lugar, quem), quem, lugar.raiz
        self.token = ""
        if quem != "ninguem":
            self.pessoa.abre("/compras")
            self.token = self.pessoa.pg.locator("input[name=token]").first.get_attribute("value") or ""

    def le(self, rota: str) -> tuple[int, str]:
        r = self.pessoa.ctx.request.get(rota if rota.startswith("http") else self.raiz + rota, max_redirects=0)
        return r.status, r.text()

    def manda(self, form: dict, troca: dict | None = None) -> tuple[int, str]:
        campos = [(k, self.token if k == "token" else (troca or {}).get(k, v)) for k, v in form["campos"]]
        origem = "{0.scheme}://{0.netloc}".format(urlsplit(form["url"]))
        r = self.pessoa.ctx.request.post(form["url"], data=urlencode(campos), headers={"content-type": "application/x-www-form-urlencoded", "origin": origem, "referer": form["url"]}, max_redirects=0)
        return r.status, r.text()

    def formularios(self, rota: str) -> list[dict]:
        self.pessoa.abre(rota)
        self.pessoa.pg.wait_for_timeout(200)
        forms = self.pessoa.pg.evaluate(COLHE)
        for f in forms:      # o campo vazio ganha um texto que a pessoa escreveria, para o envio valer
            f["campos"] = [(k, texto_para(k) if k in f["vazios"] and not v else v) for k, v in f["campos"]]
        return forms


def texto_para(campo: str) -> str:
    return "12,50" if re.search("valor|preco", campo) else "20/01/2027" if re.search("prazo|data", campo) else "2026.00012345-6" if "sei" in campo else "Texto da prova da permissão, com o motivo escrito."


def chave(form: dict) -> str:
    """O que o formulário faz, sem o número da compra: a página, a ação, a etapa e quem responde por ela."""
    c = dict(form["campos"])
    return " ".join([urlsplit(form["url"]).path.rsplit("/", 1)[-1], *(str(c[k]) for k in ("acao", "etapa", "por", "tipo", "campo") if c.get(k))])


def estado(lugar, central: Pedidos, compra: int | None) -> dict:
    """O retrato do banco, tabela por tabela. No ar, onde o banco não se lê, é o texto das páginas da compra como o setor de compras as vê."""
    if lugar.onde == "copia":
        with lugar.vez:
            tabelas = [t["tablename"] for t in lugar.con.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'").fetchall()]
            lidas = {t: lugar.con.execute(f'SELECT count(*) AS n, coalesce(sum(hashtext(t::text)::bigint), 0) AS s FROM "{t}" t').fetchone() for t in tabelas if not SO_REGISTRO.search(t)}
            return {t: (linha["n"], linha["s"]) for t, linha in lidas.items()}
    return {rota: re.sub(r'name="token" value="[^"]*"|\d+ (segundo|minuto)s?', "", central.le(rota)[1]) for rota in (f"/compra?processo={compra}", f"/precos?processo={compra}", "/usuarios")}


def mudou(antes: dict, depois: dict) -> list[str]:
    return sorted(k for k in antes.keys() | depois.keys() if antes.get(k) != depois.get(k))


def paginas_da(compra: int) -> list[str]:
    return [f"/compra?processo={compra}", *(f"/documento?processo={compra}&tipo={t}" for t in TIPOS), f"/precos?processo={compra}", f"/precos?processo={compra}&tabela=1", f"/compras-parecidas?processo={compra}"]


def enderecos(lugar, gente: dict, anota: Anota) -> None:
    for dona, de_fora in DE_FORA.items():
        for parada in PARADAS:
            compra = lugar.numeros.get(f"{dona}:{parada}")
            if compra is None:
                anota(f"endereço direto, compra de {dona} na etapa {parada}", NAO_RODOU, "não há compra nesta etapa neste lugar")
                continue
            gente[dona].pessoa.abre(f"/compra?processo={compra}")
            dela = gente[dona].pessoa.pg.eval_on_selector_all("main a[href*='processo=']", "l => l.map(a => a.getAttribute('href'))")
            raiz = urlsplit(lugar.raiz).path
            rotas = dict.fromkeys([*paginas_da(compra), *(x.removeprefix(raiz) for x in dela if f"processo={compra}" in x)])
            certas = [r for r in rotas if (lido := gente[dona].le(r))[0] == 200 and MARCAS[dona] in lido[1]]      # as que mostram a compra à dona dela
            for quem in de_fora:
                vazou = [f"{r} respondeu {s}" for r in rotas for s, corpo in [gente[quem].le(r)] if MARCAS[dona] in corpo or s == 200]
                anota(f"{quem} pede pelo endereço a compra de {dona} na etapa {parada}", not vazou and len(certas) >= 3, "; ".join(vazou[:5]) or f"{len(rotas)} endereços recusados, e {len(certas)} abrem para a dona",
                      etapa=parada, enderecos=len(rotas))


def listas(lugar, gente: dict, anota: Anota) -> None:
    for dona, de_fora in DE_FORA.items():
        for quem in (q for q in de_fora if q != "ninguem"):
            for rota in LISTAS:
                status, corpo = gente[quem].le(rota.replace("{dona}", dona))
                anota(f"{quem} não acha a compra de {dona} em {rota}", MARCAS[dona] not in corpo, f"a palavra {MARCAS[dona]} apareceu" if MARCAS[dona] in corpo else f"respondeu {status}", etapa="listas e buscas")
            for rota in ("/busca?q=", "/compras?busca=", "/fornecedores?q="):      # a página repete a palavra procurada, e por isso a conta é contra uma palavra que não existe
                vezes = [gente[quem].le(rota + quote(palavra))[1].count(palavra) for palavra in (MARCAS[dona], "zzzqqq")]
                anota(f"{quem} procura a palavra da compra de {dona} em {rota}", vezes[0] <= vezes[1], f"a palavra aparece {vezes[0]} vezes, e a que não existe {vezes[1]}", etapa="listas e buscas")
        linhas = [x for x in re.findall(r'href="([^"]*/plano-anual/[a-z0-9]+)', gente[dona].le("/plano-anual")[1])][:15]
        alheias = [x for x in linhas if f'href="{x}' not in gente[de_fora[0]].le("/plano-anual")[1]]
        abriu = [x for x in alheias if gente[de_fora[0]].le(urlsplit(x).path.removeprefix(urlsplit(lugar.raiz).path))[0] == 200]
        anota(f"{de_fora[0]} pede pelo endereço a linha do plano de {dona}", NAO_EXISTE if not linhas else not abriu, "; ".join(abriu[:4]) if abriu else f"{len(alheias)} linhas do plano recusadas" if linhas else "o plano anual não tem linha com endereço próprio", etapa="linha do plano")


def envios(lugar, gente: dict, anota: Anota, so: str = "") -> None:
    dona, vistos = "saude", set()
    for parada in PARADAS:
        compra = lugar.numeros.get(f"{dona}:{parada}")
        if compra is None:
            continue
        por_pessoa = {q: {chave(f): f for rota in paginas_da(compra) for f in gente[q].formularios(rota) if not re.search(r"/(sair|renovar|entrar)$", urlsplit(f["url"]).path)} for q in DE_DENTRO[dona]}
        for quem, forms in por_pessoa.items():
            for nome, form in forms.items():
                de_fora = [*DE_FORA[dona], *(q for q in DE_DENTRO[dona] if nome not in por_pessoa[q])]
                if (nome, tuple(de_fora)) in vistos or (so and so not in nome):
                    continue
                vistos.add((nome, tuple(de_fora)))
                for outro in de_fora:
                    antes = estado(lugar, gente["central"], compra)
                    status, corpo = gente[outro].manda(form)
                    tabelas = mudou(antes, estado(lugar, gente["central"], compra))
                    mudo = not tabelas and status == 200 and "br-message" not in corpo
                    anota(f"{outro} manda direto o formulário de {quem}: {nome} ({form['nome'].strip()[:40]})", FALHOU if tabelas or MARCAS[dona] in corpo and outro in DE_FORA[dona] else PASSOU,
                          f"respondeu {status}" + (f" e mudou {', '.join(tabelas)}" if tabelas else " e não mudou nada") + (", sem dizer que recusou" if mudo else ""), etapa=parada, status=status)
                    if tabelas and lugar.onde == "copia":
                        lugar.volta_ao_comeco()
                if lugar.onde == "copia":      # a pessoa certa manda o mesmo, e aí tem de mudar. No ar esta parte é do percurso
                    antes = estado(lugar, gente["central"], compra)
                    status, _ = gente[quem].manda(form)
                    if not mudou(antes, estado(lugar, gente["central"], compra)):
                        anota(f"o formulário vale quando {quem} manda: {nome}", NAO_RODOU, f"respondeu {status} e não mudou nada, então a recusa aos outros fica sem a contraprova", gravidade=AVISO, etapa=parada)
                    lugar.volta_ao_comeco()


def com_nome(lugar, gente: dict, navegador, anota: Anota) -> None:
    """Os casos do plano que pedem mais do que repetir um formulário. O esperado de cada um está em permissoes.txt."""
    cadastro = next((f for f in gente["saude"].formularios("/usuarios") if "nome" in dict(f["campos"]) and "email" in dict(f["campos"])), None)
    if cadastro is None:
        anota("4.5 quem cria acessos numa secretaria", NAO_EXISTE, "a página Usuários não mostra o formulário para esta pessoa")
    else:
        for esperado, troca in (("cria na secretaria dela", {}), ("não cria na Educação", {"secretaria": "educacao"}), ("não cria setor de compras", {"papel": "central", "secretaria": ""})):
            campos = {k: ("Pessoa da prova" if k == "nome" else "criada@teste.invalid" if k == "email" else "senha-da-prova-123" if k.startswith("senha") else v) for k, v in cadastro["campos"]} | troca
            campos.setdefault("secretaria", "saude")
            status, _ = gente["saude"].manda({**cadastro, "campos": list(campos.items())})
            pagina = gente["central"].le("/usuarios?usuarios-busca=criada")[1]
            linha = next((" ".join(re.sub(r"<[^>]+>", " ", x).split()) for x in re.findall(r"<tr.*?</tr>", pagina, re.DOTALL) if "criada@teste.invalid" in x), "")
            certo = ("Saúde" in linha and "Educação" not in linha) if not troca else ("Educação" not in linha and "Setor de compras" not in linha)
            anota(f"4.5 quem cria acessos na Saúde {esperado}", certo, f"respondeu {status}. Na lista: {linha[:120] or 'ninguém novo'}", etapa="usuários")
            if lugar.onde == "copia":
                lugar.volta_ao_comeco()
    quem_bloqueia = next((f for f in gente["central"].formularios("/usuarios?usuarios-busca=" + quote(lugar.chave("bloqueada")[0])) if "bloquear" in " ".join(str(v) for _, v in f["campos"])), None)
    if quem_bloqueia is None:
        anota("4.6 a conta bloqueada com a página aberta", NAO_RODOU, "não achei o botão de bloquear na página Usuários")
        return
    dela = Pedidos(navegador, lugar, "bloqueada")
    antes = dela.le("/compras")[0]
    gente["central"].manda(quem_bloqueia)
    depois, corpo = dela.le("/compras")
    anota("4.6 a conta bloqueada com a página aberta não abre mais nada", antes == 200 and depois != 200 and MARCAS["saude"] not in corpo, f"antes respondia {antes}, e depois de bloqueada responde {depois}", etapa="usuários")
    if lugar.onde == "copia":
        lugar.volta_ao_comeco()


def da_tabela(lugar, gente: dict, anota: Anota) -> None:
    """permissoes.txt, linha por linha: quem abre a página e o que ela tem, ou não tem, de botão para ele."""
    for linha in (Path(__file__).parent / "permissoes.txt").read_text(encoding="utf-8").splitlines():
        if not linha.strip() or linha.startswith("#"):
            continue
        teste, quem, rota, esperado, texto = [p.strip() for p in linha.split(" | ")]
        numeros = {m: lugar.numeros.get(m) for m in re.findall(r"\{([^}]+)\}", rota)}
        if None in numeros.values():
            anota(f"{teste} {quem} em {rota}", NAO_RODOU, "não há compra nesta etapa neste lugar", etapa="tabela")
            continue
        for m, n in numeros.items():
            rota = rota.replace("{" + m + "}", str(n))
        status = gente[quem].pessoa.abre(rota)
        gente[quem].pessoa.pg.wait_for_timeout(150)
        pg = gente[quem].pessoa.pg      # "botão X" é o botão que começa com X, porque a palavra também aparece em frase
        alvo = pg.get_by_role("button", name=re.compile("^" + re.escape(texto.removeprefix("botão ")))) if texto.startswith("botão ") else pg.get_by_text(texto, exact=False)
        tem = alvo.locator("visible=true").count() > 0
        anota(f"{teste} {quem} {esperado} '{texto}' em {linha.split(' | ')[2].strip()}", tem == (esperado == "vê"), f"respondeu {status}, e o texto {'aparece' if tem else 'não aparece'}", etapa="tabela")


def roda(a) -> int:
    anota = Anota("quem_ve", a.saida, a.onde, a.motor)
    with aberto(a) as (lugar, navegador):
        gente = {q: Pedidos(navegador, lugar, q) for q in ("saude", "educacao", "central", "aprova", "aprova_educacao", "ninguem")}
        partes = {"tabela": lambda: da_tabela(lugar, gente, anota), "enderecos": lambda: enderecos(lugar, gente, anota), "listas": lambda: listas(lugar, gente, anota),
                  "com_nome": lambda: com_nome(lugar, gente, navegador, anota), "envios": lambda: envios(lugar, gente, anota)}
        for nome, parte in partes.items():
            if not a.so or nome in a.so.split(","):
                parte()
    return anota.resumo()
