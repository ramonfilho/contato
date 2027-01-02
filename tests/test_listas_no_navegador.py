"""As listas do piloto num navegador de verdade e sem janela (27/12/2026): páginas numeradas, filtros, ordem pela coluna, a volta com o filtro ligado e a lista vazia.

Entrada: 30 compras e 40 usuários inventados, sobre o banco de teste.
O que acontece: o teste filtra, ordena, troca de página, abre um item e volta, como uma pessoa.
Saída: o número ao lado da opção é o que a lista mostra, e a volta encontra a lista como estava.
Sem o Playwright ou sem o navegador instalado (é o caso da CI), o arquivo é pulado. Com CONTATO_TESTE_NAVEGADOR=webkit, roda no motor do Safari."""
from __future__ import annotations

import re

import pytest

from contato import db
from tests.test_espera_no_navegador import navegador  # noqa: F401 - a fixture do navegador
from tests.test_pacote_no_navegador import LARGO, Pessoa, casa, expect  # noqa: F401 - o site no computador e a pessoa que usa
from tests.test_telas_sem_corte_no_navegador import con  # noqa: F401 - o banco com as pessoas, o catálogo e as compras


@pytest.fixture
def cheia(casa, con, navegador):  # noqa: F811
    central, saude = (con.execute("SELECT id FROM usuario WHERE email = %s", (f"{q}@teste.invalid",)).fetchone()["id"] for q in ("central", "saude"))
    for n in range(30):
        item = {"tipo": "material", "codigo": 1, "quantidade": "2", "texto": "oxigênio medicinal" if n % 3 == 0 else "papel sulfite", "unidade": "unidade"}
        item["escolha"] = {"por": "pessoa", "para": item["texto"]}
        assert casa.fonte.abrir_pedido(saude if n % 3 == 0 else central, "saude" if n % 3 == 0 else "educacao", [item], f"lista{n}")["aberto"]
    with db.escrever(con):                                                       # a senha é a mesma do usuário que já existe: criar 40 senhas de verdade levaria meio minuto
        for n in range(40):
            con.execute("INSERT INTO usuario (prefeitura_id, secretaria_id, email, nome, papel, senha_hash, acesso_bloqueado_em) SELECT prefeitura_id, secretaria_id, %s, %s, papel, senha_hash, %s "
                        "FROM usuario WHERE id = %s", (f"pessoa{n:02d}@teste.invalid", f"{'Ágata' if n % 2 else 'Bruno'} número {n:02d}", "2026-12-20T10:00:00-03:00" if n % 10 == 0 else None, saude))
    return casa


@pytest.mark.parametrize("largura", [390, 1280])
def test_as_compras_filtram_e_a_volta_encontra_o_filtro(cheia, navegador, largura):  # noqa: F811
    p = Pessoa(cheia, navegador, viewport={"width": largura, "height": 800})
    pg, linhas = p.pg, p.pg.locator("li.linha-compra")
    p.abrir("/compras")
    expect(linhas).to_have_count(25)
    expect(pg.locator(".ui-contador")).to_have_text("1 a 25 de 30")
    pg.locator(".ui-paginas a", has_text=re.compile("^2$")).click()
    expect(linhas).to_have_count(5)
    p.abrir("/compras")
    opcao = pg.locator("#f-secretaria option[value=saude]")
    expect(opcao).to_have_text(re.compile(r"\(10\)$"))                          # a conta está ao lado da opção, e é o que a lista mostra
    pg.select_option("#f-secretaria", "saude")
    pg.fill("#f-busca", "SAUDE")
    pg.click("form.da-lista button[type=submit]")
    expect(linhas).to_have_count(10)
    expect(pg.locator(".ui-etiquetas .ui-ficha")).to_have_count(2)
    assert pg.evaluate(LARGO) == []
    filtrado = pg.url
    for volta in ("botão", "navegador"):                                         # abre uma compra e volta, pelo botão da página e pelo do navegador
        linhas.nth(3).get_by_role("link", name="Ver a compra", exact=True).click()      # a compra está com a secretaria, e a Continuar a compra é só de quem tem a vez
        pg.wait_for_url("**/compra?*")
        if volta == "botão":
            pg.locator("a[data-ui-voltar]", has_text="Compras").first.click()
        else:
            pg.go_back()
        pg.wait_for_url("**/compras?*")
        assert "secretaria=saude" in pg.url and "busca=SAUDE" in pg.url, (volta, pg.url, filtrado)
        expect(linhas).to_have_count(10)
        expect(pg.locator("#f-secretaria")).to_have_value("saude")
    pg.locator(".ui-ficha a").first.click()                                      # o X tira um filtro só
    expect(pg.locator(".ui-etiquetas .ui-ficha")).to_have_count(1)
    pg.fill("#f-busca", "nada disso")
    pg.click("form.da-lista button[type=submit]")
    expect(pg.locator(".vazio h2")).to_have_text("Nenhuma compra com estes filtros.")
    pg.locator(".vazio a", has_text="Limpar filtros").click()
    expect(linhas).to_have_count(25)
    pg.locator(".ui-por-pagina select").select_option("50")
    expect(linhas).to_have_count(30)
    p.abrir("/compras")                                                          # a escolha de quantos por página fica
    expect(linhas).to_have_count(30)
    assert p.erros == []


@pytest.mark.parametrize("largura", [390, 1280])
def test_os_usuarios_filtram_ordenam_e_a_lista_volta_como_estava(cheia, navegador, largura):  # noqa: F811
    p = Pessoa(cheia, navegador, viewport={"width": largura, "height": 800})
    pg, linhas = p.pg, p.pg.locator("#usuarios tbody tr")
    p.abrir("/usuarios")
    expect(linhas).to_have_count(25)
    assert pg.evaluate(LARGO) == []
    for janela in {largura, 1024}:                                               # com o Mudar de todos aberto, a tabela não rola para o lado
        pg.set_viewport_size({"width": janela, "height": 800})
        pg.evaluate("document.querySelectorAll('details.muda-usuario').forEach(d => { d.open = true; })")
        # o botão Mostrar da senha volta para dentro do campo no quadro seguinte à troca de tamanho, e quem não esperava por ele via a tabela 235 pontos mais larga
        pg.wait_for_function("() => { const r = document.querySelector('.ui-rola'); return r.scrollWidth - r.clientWidth <= 1; }", timeout=3000)
    pg.set_viewport_size({"width": largura, "height": 800})
    pg.fill("#u-email", "pessoa39@teste.invalid")                                # o e-mail repetido que está noutra página da lista também para antes do envio
    pg.locator("#u-email").blur()
    expect(pg.locator("form[aria-label='Novo usuário'] .ui-erro").first).to_contain_text("Já existe")
    p.abrir("/usuarios")
    acesso = pg.locator(".ui-ferramentas select").nth(2)
    bloqueados = acesso.locator("option", has_text="Bloqueado")
    expect(bloqueados).to_have_text("Bloqueado (4)")
    acesso.select_option("Bloqueado")
    expect(linhas).to_have_count(4)
    pg.locator(".ui-ferramentas input[type=search]").fill("AGATA")
    expect(linhas).to_have_count(1)                                              # nenhuma Ágata está bloqueada: a linha que sobra é a da frase
    expect(linhas).to_contain_text("Limpar")
    linhas.locator("button", has_text="Limpar").click()
    expect(linhas).to_have_count(25)
    if largura > 640:                                                            # no celular cada linha é um bloco, sem o título da coluna
        for esperado in ("Ágata número 01", "Usuário"):
            pg.locator("#usuarios th button", has_text="Nome").click()
            if esperado.startswith("Ágata"):
                expect(linhas.first).to_contain_text(esperado)
        expect(pg.locator("#usuarios th").first).to_have_attribute("aria-sort", "descending")
    pg.locator(".ui-ferramentas input[type=search]").fill("bruno numero 14")
    expect(linhas).to_have_count(1)
    alvo = linhas.filter(has_text="número 14")
    alvo.locator("summary").click()
    alvo.locator("button", has_text="Bloquear o acesso").click()
    expect(pg.locator(".ui-aviso")).to_contain_text("número 14")
    expect(linhas).to_have_count(1)                                              # a busca continua ligada depois do envio
    assert "usuarios-busca=bruno" in pg.url and p.erros == []
