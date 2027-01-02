"""A página de usuários (26/12/2026; antes ela morava em contato/tela_visual.py).

Para que serve: o setor central cria os acessos e diz quem, em cada secretaria, também pode criar. Quem recebeu esse poder cuida dos usuários comuns da secretaria dele.
O que consome: acesso.usuarios, acesso.criar_usuario e acesso.mudar_usuario da função do banco (contato/acesso_do_piloto.py), que decidem quem pode o quê.
Quem usa: a rota /usuarios de contato/tela_do_piloto.py. Como se prova: tests/test_quem_cria_acessos.py e tests/test_usuarios_do_piloto.py.

A página só mostra o botão que o banco aceitaria (`muda`, em cada usuário). Esconder o botão não protege nada: a recusa é do banco.
"""
from __future__ import annotations

from contato.tela_visual import (CONFERE_EMAIL, CORRIJA_A_SENHA, EMAIL_REPETIDO, FALTA_A_SECRETARIA, FICA_NA_PAGINA, USUARIOS, _campo_select, _e, aviso_certo, faixa_de_erro, icone,
                                 numero_br, pagina_com_casca, estado_vazio)

COM_O_PODER = "responsavel"      # no formulário. No banco ele é o papel secretaria com cria_acessos
PERFIS = {"central": "Central de compras", "secretaria": "Secretaria", COM_O_PODER: "Secretaria, e cria os acessos dela"}
MUDANCAS = {"dar": {"cria_acessos": True}, "tirar": {"cria_acessos": False}, "bloquear": {"bloqueado": True}, "desbloquear": {"bloqueado": False}, "senha": {}, "aprova": {}, "identifica": {}}
# o que a pessoa aprova: (o nome do campo no formulário, o documento no banco, como se fala). Decretos municipais 832/2023, art. 5º, e 973/2023, art. 12
APROVA = (("aprova_estudo", "estudo_tecnico", "Estudo técnico"), ("aprova_termo", "termo_de_referencia", "Termo de referência"))
FALTA_A_SECRETARIA_DE_QUEM_APROVA = "Escolha a secretaria dos documentos que esta pessoa aprova."
FEITO = {"criado": "{} foi cadastrado e já pode entrar com a senha inicial que você digitou.",
         "dar": "{} já pode criar os acessos da secretaria.", "tirar": "{} não cria mais acessos.",
         "identifica": "Gravados o cargo, a matrícula e a portaria de {}. Eles saem nos próximos documentos.",
         "aprova": "Gravado o que {} aprova. Já vale para as compras em andamento.",
         "bloquear": "O acesso de {} foi bloqueado. Para voltar a entrar, é preciso desbloquear.", "desbloquear": "O acesso de {} foi desbloqueado.",
         "senha": "A senha de {} foi trocada. A antiga não vale mais, e quem estava com ela aberta vai ter de entrar de novo."}
# A conta apagada não volta e sai da lista, e por isso o aviso não diz o nome nem tem Desfazer. As duas chaves são o que a tela põe no endereço da volta
APAGADA = {"apagou": "A conta foi apagada. No lugar do nome ficam o cargo e a secretaria, e as compras continuam com o histórico inteiro.",
           "apagou-menos-textos": "A conta foi apagada. O nome continua escrito em algum documento, porque ele tem uma palavra só ou aparece no nome de outra conta. O setor de compras confere os trechos em Nomes que ficaram."}
PALAVRA_DE_APAGAR, FALTA_A_PALAVRA = "APAGAR", "A conta não foi apagada. Escreva APAGAR no campo para confirmar."
DESFAZ = {"dar": "tirar", "tirar": "dar", "bloquear": "desbloquear", "desbloquear": "bloquear"}      # o botão Desfazer do aviso: a mudança contrária
MINIMO_DA_SENHA = 10             # o mesmo do banco (acesso_do_piloto.TAMANHO_MINIMO_DA_SENHA), que a tela não importa para não carregar o banco na partida
SENHA_CURTA = f"A senha precisa de pelo menos {MINIMO_DA_SENHA} caracteres."
QUEM_DIGITA = "Chame a pessoa: é ela quem digita a senha nova, nos dois campos."
NADA_MUDOU = "Nada foi mudado. Escolha o que você quer mudar no usuário."
FORA_DO_ALCANCE = "Você não pode mudar este usuário. Nada foi mudado."


def _dia(texto: str) -> str:
    return f"{texto[8:10]}/{texto[5:7]}/{texto[:4]}"


def duas_senhas(prefixo: str, rotulo: str, erro: str = "", erro_na_primeira: str = "") -> str:
    return (f'<div class="br-input"><label for="{prefixo}-senha">{rotulo} (mínimo {MINIMO_DA_SENHA} caracteres)</label>'
            f'<input id="{prefixo}-senha" name="senha" type="password" autocomplete="new-password" minlength="{MINIMO_DA_SENHA}" data-errado="{SENHA_CURTA}"{erro_na_primeira} required></div>'
            f'<div class="br-input"><label for="{prefixo}-senha2">Repita a senha</label>'
            f'<input id="{prefixo}-senha2" name="senha2" type="password" autocomplete="new-password" minlength="{MINIMO_DA_SENHA}" data-errado="{SENHA_CURTA}" '
            f'data-igual-a="senha" data-erro="{_e(CORRIJA_A_SENHA)}"{erro} required></div>')


def _caixas_de_quem_aprova(prefixo: str, marcadas: list[str]) -> str:
    caixas = "".join(f'<div class="br-checkbox"><input id="{prefixo}-{campo}" name="{campo}" type="checkbox" value="1"{" checked" if tipo in marcadas else ""}><label for="{prefixo}-{campo}">{nome}</label></div>'
                     for campo, tipo, nome in APROVA)
    return f'<fieldset class="o-que-aprova"><legend>O que esta pessoa aprova</legend>{caixas}</fieldset>'


def _quem_e(u: dict) -> str:
    """O cargo e a matrícula embaixo do nome. Sem eles, o aviso de que o documento vai sair com a lacuna."""
    ditos = [d for d in (u.get("cargo"), f'matrícula {u["matricula"]}' if u.get("matricula") else "", u.get("portaria")) if d]
    return f'<p class="ajuda">{_e(", ".join(ditos)) if ditos else "Sem cargo e matrícula"}</p>'


def _o_que_aprova(u: dict) -> str:
    nomes = [nome for _, tipo, nome in APROVA if tipo in (u.get("aprova") or [])]
    return (" e ".join([nomes[0], *(n.lower() for n in nomes[1:])]) if nomes else "") + (f', da {u["aprova_em"]}' if nomes and u["papel"] == "central" else "")


def _cargo_e_matricula(prefixo: str, u: dict) -> str:
    return "".join(f'<div class="br-input"><label for="{prefixo}-{campo}">{rotulo}</label><input id="{prefixo}-{campo}" name="{campo}" type="text" maxlength="{maximo}" '
                   f'value="{_e(u.get(campo) or "")}"></div>' for campo, rotulo, maximo in (("cargo", "Cargo", 120), ("matricula", "Matrícula", 30), ("portaria", "Portaria de nomeação, se houver", 120)))


def _mudar(u: dict, base: str, token: str, central: bool, secretarias: list, eu: int) -> str:
    """O que quem abriu a página pode mudar neste usuário. O que a pessoa aprova muda em todos os da lista. O resto, só em quem o banco deixa: `troca_senha` para a senha, que
    vale também para outra pessoa do setor de compras, e `muda` para o acesso e a conta. A própria senha (`eu`) se troca em outra página, dizendo a atual."""
    escondidos = f'<input type="hidden" name="token" value="{_e(token)}"><input type="hidden" name="acao" value="mudar"><input type="hidden" name="alvo" value="{int(u["id"])}">'
    n = int(u["id"])
    de_qual = (_campo_select(f"m{n}-secretaria", "secretaria", "De qual secretaria", [("", "Escolha a secretaria")] + [(s["slug"], s["nome"]) for s in secretarias],
                             next((s["slug"] for s in secretarias if s["nome"] == u.get("aprova_em")), "")) if u["papel"] == "central" else "")
    aprova = (f'<form method="post" action="{_e(base)}/{USUARIOS}" aria-label="O que {_e(u["nome"])} aprova">{escondidos}<input type="hidden" name="muda" value="aprova">'
              f'{_caixas_de_quem_aprova(f"m{n}", u.get("aprova") or [])}{de_qual}<button class="br-button secondary small" type="submit">Salvar o que aprova</button></form>')
    # ui-coluna-escolha tira o texto destes formulários da busca da lista (interface.js): sem isso, quem procurasse "compras" ou "senha" acharia todo mundo
    identifica = (f'<form method="post" action="{_e(base)}/{USUARIOS}" aria-label="Cargo e matrícula de {_e(u["nome"])}">{escondidos}<input type="hidden" name="muda" value="identifica">'
                  f'{_cargo_e_matricula(f"m{n}", u)}<button class="br-button secondary small" type="submit">Salvar cargo, matrícula e portaria</button></form>')
    abre = f'<details class="muda-usuario"><summary>Mudar<span class="sr-only"> {_e(u["nome"])}</span></summary><div class="ui-coluna-escolha fora-da-busca">{identifica}{aprova}'
    senha = "" if not u.get("troca_senha") else (
        f'<form method="post" action="{_e(base)}/{USUARIOS}" autocomplete="off" aria-label="Trocar a senha de {_e(u["nome"])}" {FICA_NA_PAGINA}>{escondidos}'
        f'<input type="hidden" name="muda" value="senha"><p class="ajuda">{QUEM_DIGITA}</p>{duas_senhas(f"m{n}", "Senha nova")}'
        '<button class="br-button secondary small" type="submit">Trocar a senha</button></form>')
    if n == eu:
        senha = f'<p><a href="{_e(base)}/minha-senha">Trocar a minha senha</a></p>'
    if not u.get("muda"):
        return f"{abre}{senha}</div></details>"
    botoes = [("desbloquear", "Desbloquear") if u.get("bloqueado_em") else ("bloquear", "Bloquear o acesso")]
    if central:
        botoes.insert(0, ("tirar", "Tirar o poder de criar acessos") if u.get("cria_acessos") else ("dar", "Deixar criar os acessos da secretaria"))
    return (f'{abre}'
            f'<form method="post" action="{_e(base)}/{USUARIOS}">{escondidos}<div class="acoes">'
            + "".join(f'<button class="br-button secondary small" type="submit" name="muda" value="{valor}">{texto}</button>' for valor, texto in botoes)
            + f'</div></form>{senha}<form method="post" action="{_e(base)}/{USUARIOS}" autocomplete="off" aria-label="Apagar a conta de {_e(u["nome"])}">{escondidos}<input type="hidden" name="muda" value="apagar">'
              f'<div class="br-input"><label for="m{n}-palavra">Para apagar a conta, escreva {PALAVRA_DE_APAGAR}</label><input id="m{n}-palavra" name="palavra" type="text" maxlength="10" autocapitalize="characters" required>'
              '<p class="ajuda">A conta não volta. O nome, o e-mail e a senha saem do sistema, e as compras ficam com o cargo e a secretaria no lugar do nome.</p></div>'
              '<button class="br-button secondary small" type="submit">Apagar a conta</button></form></div></details>')


def _perfil(u: dict) -> str:
    return PERFIS[COM_O_PODER] if u.get("cria_acessos") else PERFIS.get(u["papel"], u["papel"])


def _o_que_foi_feito(feito: str, quem: int, usuarios: list, base: str, token: str) -> str:
    """O aviso da mudança que acabou de ser gravada, com o nome da pessoa e o botão que desfaz. O nome sai da lista que esta pessoa pode ver, e nunca do endereço."""
    if feito in APAGADA:
        return aviso_certo(APAGADA[feito], "", "feito quem")
    u = next((u for u in usuarios if quem and int(u["id"]) == quem), None)
    if feito not in FEITO or not u:
        return ""
    desfaz = "" if feito not in DESFAZ or not u.get("muda") else (
        f'<form method="post" action="{_e(base)}/{USUARIOS}"><input type="hidden" name="token" value="{_e(token)}"><input type="hidden" name="acao" value="mudar">'
        f'<input type="hidden" name="alvo" value="{quem}"><button class="ui-botao ui-pequeno" type="submit" name="muda" value="{DESFAZ[feito]}">Desfazer</button></form>')
    return aviso_certo(FEITO[feito].format(u["nome"]), desfaz, "feito quem")


def pagina(*, base: str, cascata: dict, usuarios: list, ficaram: int = 0, valores: dict | None = None, erro: str = "", campo_errado: str = "", feito: str = "", quem: int = 0, token: str = "",
           da_compra: dict | None = None) -> str:
    """Os usuários e o formulário de cadastro. A senha nunca volta para o formulário nem para a lista. `da_compra` é a compra de onde a pessoa veio, pelo campo Quem pede: a página tem o caminho de volta, e a secretaria dela já vem escolhida. `campo_errado` é o campo que o servidor recusou, e a frase sai embaixo dele."""
    v, central = valores or {}, cascata["usuario"]["papel"] == "central"
    dela = cascata["secretarias"][0]["nome"] if cascata["secretarias"] else ""
    aviso = faixa_de_erro(erro, bool(campo_errado)) if erro else _o_que_foi_feito(feito, quem, usuarios, base, token)
    no_campo = lambda nome: f' data-ui-erro="{_e(erro)}"' if erro and campo_errado == nome else ""  # noqa: E731
    if central:
        onde = (_campo_select("u-papel", "papel", "Perfil", list(PERFIS.items()), v.get("papel", "secretaria"), atributos=no_campo("papel"))
                + _campo_select("u-secretaria", "secretaria", "Secretaria (só para os perfis de secretaria)", [("", "Escolha a secretaria")]
                                + [(s["slug"], s["nome"]) for s in cascata["secretarias"]], v.get("secretaria", da_compra["secretaria_slug"] if da_compra else ""),
                                atributos=f' data-exigida-por="secretaria {COM_O_PODER}" data-erro="{_e(FALTA_A_SECRETARIA)}"{no_campo("secretaria")}'))
        explica = ("O usuário de secretaria vê só a secretaria dele, e o de perfil Central de compras vê todas. Quem tem o perfil Secretaria, e cria os acessos dela, "
                   "cadastra, bloqueia e troca a senha dos usuários comuns da própria secretaria. Só a Central de compras dá e tira esse perfil, e só ela troca a senha de quem é da Central.")
    else:
        onde = (f'<div class="br-input"><label for="u-secretaria">Secretaria</label><input id="u-secretaria" type="text" value="{_e(dela)}" disabled>'
                f'<p class="ajuda">{icone("lock", "ic mini")} Fixo pelo seu acesso.</p></div>')
        explica = "Você cadastra, bloqueia e troca a senha dos usuários comuns da sua secretaria."
    marcadas = [tipo for campo, tipo, _ in APROVA if v.get(campo)]
    da_volta = f'<input type="hidden" name="compra" value="{int(da_compra["id"])}">' if da_compra else ""
    volta = f'<p><a href="{_e(base)}/completar?processo={int(da_compra["id"])}">Voltar ao pedido {_e(da_compra["referencia"])}</a></p>\n' if da_compra else ""
    aprova = (_caixas_de_quem_aprova("u", marcadas) + '<p class="ajuda o-que-aprova">Sem ninguém marcado, quem aprova é o setor de compras.'
              + (" No perfil Central de compras, escolha também a secretaria dos documentos." if central else "") + "</p>")
    form = (f'<form class="filtros" method="post" action="{_e(base)}/{USUARIOS}" aria-label="Novo usuário" autocomplete="off" data-ui-protege {FICA_NA_PAGINA}>'
            f'<input type="hidden" name="token" value="{_e(token)}">{da_volta}'
            f'<div class="br-input"><label for="u-nome">Nome</label><input id="u-nome" name="nome" type="text" maxlength="120" '
            f'value="{_e(v.get("nome", ""))}" required></div>'
            f'<div class="br-input"><label for="u-email">E-mail</label><input id="u-email" name="email" type="text" inputmode="email" autocapitalize="none" autocorrect="off" spellcheck="false" maxlength="200" '
            f'value="{_e(v.get("email", ""))}" {CONFERE_EMAIL} data-email-repetido="{_e(EMAIL_REPETIDO)}"{no_campo("email")} required></div>'
            f'{_cargo_e_matricula("u", v)}'
            f'{onde}{duas_senhas("u", "Senha inicial", no_campo("senha2"))}{aprova}<div class="acoes"><button class="br-button primary" type="submit">Cadastrar usuário</button></div></form>')
    linhas = "".join(
        f'<tr><td>{_e(u["nome"])}{_quem_e(u)}</td><td data-email-cadastrado>{_e(u["email"])}</td><td data-valor="{_e(_perfil(u))}">{_e(_perfil(u))}'
        + (f'<p class="ajuda">Aprova: {_e(_o_que_aprova(u))}</p>' if u.get("aprova") else "") + "</td>"
        f'<td>{_e(u["secretaria"] or "Todas")}</td><td data-valor="{"Bloqueado" if u.get("bloqueado_em") else "Ativo"}">{"Bloqueado em " + _dia(u["bloqueado_em"]) if u.get("bloqueado_em") else "Ativo"}</td>'
        f'<td>{_mudar(u, base, token, central, cascata["secretarias"], cascata["usuario"].get("id") or 0)}</td></tr>' for u in usuarios)
    # a lista inteira vem na página, e o interface.js faz a busca, os filtros com a conta de cada opção, a ordem pelo título da coluna e as páginas
    tabela = ('<table id="usuarios" data-ui-tabela data-busca="Procurar pelo nome, pelo e-mail ou pela secretaria"><caption class="sr-only">Usuários cadastrados</caption><thead><tr>'
              '<th scope="col">Nome</th><th scope="col">E-mail</th><th scope="col" data-ui-filtro>Perfil</th><th scope="col" data-ui-filtro>Secretaria</th>'
              '<th scope="col" data-ui-filtro>Acesso</th><th scope="col" data-ui-fixa>Mudar</th></tr></thead>'
              f'<tbody>{linhas}</tbody></table>')
    quem = cascata["prefeitura"]["nome"] if central else dela
    corpo = (f'<div class="titulo-pagina"><h1>Usuários</h1></div>\n<p class="sub">Quem entra neste sistema pela {_e(quem)}. {_e(explica)}</p>\n{volta}'
             f'{aviso}{chamada_dos_nomes(ficaram, base)}\n<section aria-labelledby="h-novo"><h2 id="h-novo" class="h-mini">Novo usuário</h2>{form}</section>\n'
             f'<section class="area-tabela" aria-labelledby="h-lista"><div class="barra-tabela"><h2 id="h-lista">Cadastrados ({numero_br(len(usuarios))})</h2></div>{tabela}</section>')
    return pagina_com_casca("Usuários", corpo, base=base, cascata=cascata, ativo=USUARIOS,
                            migalhas=[(cascata["prefeitura"]["nome"], f"{base}/"), ("Usuários", None)])


NOME_TIRADO, NOME_DEIXADO = "O nome saiu dos documentos.", "O nome ficou nos documentos, e não aparece mais nesta lista."
TRECHOS_MUDARAM = "Os trechos mudaram desde que você abriu a página, e nada foi gravado. Confira de novo."


def chamada_dos_nomes(quantos: int, base: str) -> str:
    """O aviso na tela Usuários de que há nome de conta apagada esperando alguém conferir."""
    if not quantos:
        return ""
    quem = "O nome de 1 conta apagada continua" if quantos == 1 else f"Os nomes de {quantos} contas apagadas continuam"
    return f'<p class="ajuda">{quem} em documentos. <a href="{_e(base)}/{USUARIOS}?conferir=1">Conferir os nomes que ficaram</a></p>'


def pagina_dos_nomes(*, base: str, cascata: dict, nomes: list, token: str, erro: str = "", feito: str = "") -> str:
    """Cada nome que ficou, com todos os trechos, e as duas saídas. Nada sai dos documentos sem alguém ver os trechos aqui."""
    recado = faixa_de_erro(erro) if erro else aviso_certo(NOME_TIRADO if feito == "tirou" else NOME_DEIXADO, "", "feito") if feito in ("tirou", "deixou") else ""
    blocos = "".join(
        f'<section class="bloco" aria-label="{_e(n["nome"])}"><h2>{_e(n["nome"])}</h2><ul>' + "".join(f'<li>Compra {_e(t["compra"])}: {_e(t["trecho"])}</li>' for t in n["trechos"])
        + f'</ul><form method="post" action="{_e(base)}/{USUARIOS}" aria-label="Decidir sobre o nome {_e(n["nome"])}"><input type="hidden" name="token" value="{_e(token)}">'
          f'<input type="hidden" name="acao" value="nome"><input type="hidden" name="alvo" value="{n["conta"]}"><input type="hidden" name="quantos" value="{len(n["trechos"])}"><div class="acoes">'
          '<button class="br-button primary" type="submit" name="decisao" value="tirar">Tirar destes trechos</button>'
          '<button class="br-button secondary" type="submit" name="decisao" value="deixar">Deixar como está</button></div></form></section>' for n in nomes)
    corpo = ('<div class="cabeca"><div><h1>Nomes que ficaram</h1><p class="sub">São nomes de contas apagadas que continuam em documentos, porque têm uma palavra só ou aparecem no nome de outra conta. '
             'Leia os trechos. Se eles falam da pessoa que saiu, tire o nome. Se falam de outra pessoa ou de outra coisa, deixe.</p></div></div>'
             + recado + (blocos or estado_vazio("Nenhum nome para conferir.", "Quando uma conta for apagada e o nome dela ficar em algum documento, ele aparece aqui.",
                                                      f'<a class="br-button secondary" href="{_e(base)}/{USUARIOS}">Voltar para Usuários</a>')))
    return pagina_com_casca("Nomes que ficaram", corpo, base=base, cascata=cascata, ativo="usuarios", migalhas=[("Início", f"{base}/"), ("Usuários", f"{base}/{USUARIOS}"), ("Nomes que ficaram", None)])
