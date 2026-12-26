"""A cópia noturna dos contratos do cliente para o banco do piloto de compras (passo 8, 18/12/2026).

Palavras do Ramon, 12/12/2026: "Se é contrato, tem que ficar na mesma tabela dos outros contratos, diferenciando por
fonte." E de 18/12/2026, 10:09:57: "A deduplicação de contratos já existe na base de dados do sistema de captação.
Vamos trazer para cá." A comparação entre fontes é a da captação (contato/comparacao_entre_fontes.py), e esta peça só
lê o resultado dela: não compara de novo.

Entrada: a conexão do banco do piloto, a configuração da instância (a seção [cliente] com a cidade e os CNPJs, e a
seção [captacao] com o nome da função do banco da captação) e `pedir`, a função que faz um pedido à captação
(operação, argumentos) e devolve o resultado. Na nuvem `pedir` invoca a função; no teste é uma função de mentira.
O que acontece:
1- Lê as páginas de contratos.ler_do_cliente até a captação devolver proxima nula, antes de gravar qualquer coisa. Se
   passar de TEMPO_MAXIMO_S, a rotina falha sem gravar nada, e a noite seguinte tenta de novo.
2- Junta as cópias do mesmo contrato num grupo (as ligações da captação, e os grupos que o banco do piloto já tem). O
   contrato principal do grupo é o que já era principal (o menor, se vários), e na primeira vez o menor por fonte e
   chave. Cada cópia fica anotada com a fonte, a chave e o link dela.
3- O fim da vigência corrigido é a data de rescisão quando alguma cópia foi rescindida, e senão a maior data entre o
   fim do contrato, o fim pelos aditivos e o fim lido na conferência, de todas as cópias do grupo.
4- Grava só o que mudou: linha nova, linha com algum campo diferente, cópia nova ou cópia que trocou de contrato. Nada
   é apagado. O contrato principal que passa a ser cópia de outro ganha absorvido_por_fonte e absorvido_por_chave, e sai
   da visão contrato_do_cliente_sem_duplicado.
Saída: as contagens da rodada. A segunda rodada seguida, sem mudança na captação, grava 0 linhas.

Onde roda (decisão de 18/12/2026): a função do banco do piloto e a da captação ficam as duas na rede privada e uma não
alcança a outra, e endpoint de VPC e NAT são recurso pago. Por isso a leitura (`ler_da_captacao`, passos 1) roda numa função
pequena FORA da rede privada (contato/lambdas/compras_copia.py, carga-mapa-compras-copia), que manda o que leu para a função
do banco do piloto pela operação contratos_do_cliente.gravar, e esta grava (`gravar_lidos`, passos 2 a 4).

Nenhum nome de cidade, de fonte ou de CNPJ está neste código: tudo vem da configuração e dos dados.
"""
from __future__ import annotations

import json
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from carga_mapa import rodada
from contato import compras_da_copia, conferencia_da_copia, config, db, nuvem
from contato.codigo_html_no_texto import sem_codigo_html
from contato.nova_tentativa import com_nova_tentativa
from contato.porta_do_cpf import para_o_log

OP_DE_LEITURA = "contratos.ler_do_cliente"
OP_DE_GRAVACAO = "contratos_do_cliente.gravar"
OP_DE_COMPARACAO = "contratos.comparar_entre_fontes"
OP_DE_MARCAR = "contratos_do_cliente.marcar_copia"
# A hora da última cópia boa dos contratos, na tabela que já guarda o ponto de cada fonte. A aba de fornecedores mostra esse dia ao servidor.
CHAVE_DA_ULTIMA_COPIA = "contratos_do_cliente.ultima_copia_boa"
TEMPO_MAXIMO_S = 150.0  # as 51 paginas de 50 levaram 66 s em 18/12/2026, e a maior delas 5,5 s
# O tempo que a comparação da noite pode gastar antes de a leitura começar. A função da cópia tem 300 s, e cada pedido à
# captação espera no máximo 30 s (contato/nuvem.py): 90 + 30 de uma página em andamento + 120 + 30 de leitura + a gravação.
TEMPO_DA_COMPARACAO_S = 90.0
PAGINA_DA_COMPARACAO = 200
PAGINA = 50  # com 100 ou 200 por pagina a leitura passa do tempo da consulta nas chaves altas do Tribunal (18/12/2026)
LIMITE_DO_PEDIDO_BYTES = 5_000_000  # o pedido de uma Lambda vai até 6 MB, e fica margem para o envelope
MAXIMO_DE_PAGINAS = 200
PAGINA_MINIMA = 5  # a menor página a que a leitura desce quando o banco corta a consulta por tempo

COLUNAS_DO_CONTRATO = (
    "cnpj_orgao", "orgao", "secretaria_codigo", "secretaria", "objeto", "valor", "fornecedor_cnpj", "fornecedor",
    "assinada_em", "vigencia_inicio", "vigencia_fim", "fim_da_vigencia_corrigido", "aditivos", "rescindido",
    "rescindido_em", "tipo", "situacao", "cancelada", "absorvido_por_fonte", "absorvido_por_chave", "chave_da_compra",
)
# Os campos de um contrato lido que a gravação usa. O resto não vai à função do banco do piloto (cabe mais num pedido só).
CAMPOS_LIDOS = (
    "fonte", "chave_origem", "link_fonte", "link_origem", "unidade", "unidade_codigo", "cnpj_orgao", "orgao", "objeto",
    "valor_final", "fornecedor_cnpj", "fornecedor", "assinada_em", "vigencia_inicio", "vigencia_fim",
    "fim_da_vigencia_nos_aditivos", "fim_da_vigencia_no_contrato", "aditivos", "rescindido", "rescindido_em", "tipo",
    "situacao", "cancelada", "chave_compra",
)
CAMPOS_DA_LIGACAO = ("fonte", "chave_origem", "outra_fonte", "chave_origem_na_outra_fonte", "link_da_outra_fonte")
Chave = tuple[str, str]  # (fonte, chave_origem)
Pedir = Callable[[str, dict], Any]


class CopiaFalhou(RuntimeError):
    """A cópia não terminou, e nada foi gravado."""


def cliente_da_config(cfg: config.Config) -> dict:
    """A cidade e os CNPJs do cliente, lidos da configuração da instância."""
    cliente = cfg.dados.get("cliente")
    if not isinstance(cliente, dict) or not cliente.get("ibge"):
        raise CopiaFalhou(f"a configuracao da instancia {cfg.instancia} nao tem [cliente] com o codigo IBGE")
    # Os CNPJs moram no banco do piloto (tabela orgao_do_cliente) e entram em rotina(), pela operacao orgaos_do_cliente.listar.
    return {"cnpjs": [], "ibge": cliente.get("ibge")}


def pedir_pela_nuvem(cfg: config.Config) -> Pedir:
    """O `pedir` da nuvem: invoca a função do banco da captação (a seção [captacao] da configuração)."""
    funcao = (cfg.dados.get("captacao") or {}).get("funcao_do_banco")
    if not funcao:
        raise CopiaFalhou(f"a configuracao da instancia {cfg.instancia} nao tem [captacao].funcao_do_banco")

    def pedir(op: str, argumentos: dict) -> Any:
        resposta = nuvem.invocar(funcao, {"op": op, **argumentos})
        if not isinstance(resposta, Mapping) or not resposta.get("ok"):
            erro = resposta.get("erro") if isinstance(resposta, Mapping) else resposta
            raise CopiaFalhou(f"a captacao recusou {op}: {para_o_log(erro)[:300]}")
        return resposta["resultado"]
    return com_nova_tentativa(pedir)


def par_da_config(cfg: config.Config) -> tuple[str, str]:
    """As duas fontes que a captação compara para este cliente (seção [captacao], comparar_fonte e comparar_com)."""
    captacao = cfg.dados.get("captacao") or {}
    fonte, com = captacao.get("comparar_fonte"), captacao.get("comparar_com")
    if not fonte or not com:
        raise CopiaFalhou(f"a configuracao da instancia {cfg.instancia} nao tem [captacao] com comparar_fonte e comparar_com")
    return str(fonte), str(com)


def comparar_antes(pedir: Pedir, cliente: Mapping[str, Any], par: tuple[str, str], pagina: int | None = None,
                   tempo_maximo: float | None = None,
                   relogio: Callable[[], float] = time.monotonic) -> dict:
    """A comparação entre fontes dos contratos do cliente (a da captação, sem refazer o que já tem resultado), página
    a página até proxima vir nula. Passando de tempo_maximo, ou com erro numa página, para e devolve completa = False
    com o motivo: a cópia segue com as ligações que já existem, e a rodada seguinte continua de onde a fila parou
    (o que já tem resultado não entra de novo). Nunca levanta: a cópia não depende de a comparação acabar."""
    pagina = pagina or PAGINA_DA_COMPARACAO
    tempo_maximo = TEMPO_DA_COMPARACAO_S if tempo_maximo is None else tempo_maximo
    comeco = relogio()
    resultado: dict[str, Any] = {"completa": False, "paginas": 0, "comparadas": 0, "motivo": None}
    depois_de = None
    for _ in range(MAXIMO_DE_PAGINAS):
        argumentos: dict[str, Any] = {"fonte": par[0], "outra_fonte": par[1], "cnpjs": list(cliente["cnpjs"]), "limite": pagina}
        if cliente.get("ibge"):
            argumentos["ibge"] = cliente["ibge"]
        if depois_de is not None:
            argumentos["depois_de"] = depois_de
        try:
            resposta = pedir(OP_DE_COMPARACAO, argumentos)
        except Exception as erro:  # noqa: BLE001 - a cópia segue com o que há
            resultado["motivo"] = f"erro na pagina {resultado['paginas'] + 1}: {para_o_log(erro)[:200]}"
            return resultado
        resultado["paginas"] += 1
        resultado["comparadas"] += int(resposta.get("comparadas") or 0)
        depois_de = resposta.get("proxima")
        if depois_de is None:
            resultado["completa"] = True
            return resultado
        if relogio() - comeco > tempo_maximo:
            resultado["motivo"] = f"passou de {tempo_maximo:.0f} s: a rodada seguinte continua"
            return resultado
    resultado["motivo"] = f"passou de {MAXIMO_DE_PAGINAS} paginas: a rodada seguinte continua"
    return resultado


def ler_da_captacao(pedir: Pedir, cliente: Mapping[str, Any], pagina: int = PAGINA,
                    relogio: Callable[[], float] = time.monotonic) -> tuple[list[dict], list[dict]]:
    """Todas as páginas de contratos e de ligações do cliente, lidas um CNPJ por vez (18/12/2026: com 25 CNPJs numa
    consulta só a captação estoura o tempo da consulta em 5,7 s, e com 1 CNPJ responde em 1,4 s). O resultado é o da leitura
    conjunta: sem repetição e na ordem da chave. O ibge (contrato sem CNPJ de órgão) vai só no primeiro CNPJ, para não
    voltar repetido. O tempo máximo vale para a leitura inteira. Falha, sem devolver nada, se passar do tempo."""
    comeco = relogio()
    contratos: dict[tuple, dict] = {}
    ligacoes: dict[tuple, dict] = {}
    for posicao, cnpj in enumerate(dict.fromkeys(cliente["cnpjs"])):
        depois_de = None
        tamanho = pagina
        for _ in range(MAXIMO_DE_PAGINAS + 20):
            argumentos: dict[str, Any] = {"cnpjs": [cnpj], "limite": tamanho}
            if cliente.get("ibge") and posicao == 0:
                argumentos["ibge"] = cliente["ibge"]
            if depois_de is not None:
                argumentos["depois_de"] = depois_de
            try:
                resposta = pedir(OP_DE_LEITURA, argumentos)
            except CopiaFalhou as erro:
                # A consulta passou dos 5 s do banco (a página dos contratos do Município no TCE-MG leva de 4,4 a 5,7 s):
                # repete a mesma posição com metade da página, até 5 linhas, e segue com essa página nesse CNPJ.
                # Antes disso o pedido já foi repetido (contato/nova_tentativa.py), e por isso o tempo da leitura é conferido aqui também.
                if "statement timeout" not in str(erro) or tamanho <= PAGINA_MINIMA or relogio() - comeco > TEMPO_MAXIMO_S:
                    raise
                tamanho = max(PAGINA_MINIMA, tamanho // 2)
                continue
            for c in resposta["contratos"]:
                contratos.setdefault((c["fonte"], c["chave_origem"]), c)
            for lig in resposta["ligacoes"]:
                ligacoes.setdefault((lig["fonte"], lig["chave_origem"], lig["outra_fonte"]), lig)
            depois_de = resposta["proxima"]
            if depois_de is None:
                break
            if relogio() - comeco > TEMPO_MAXIMO_S:
                raise CopiaFalhou(f"a leitura da captacao passou de {TEMPO_MAXIMO_S:.0f} s e nada foi gravado")
        else:
            raise CopiaFalhou(f"a leitura da captacao passou de {MAXIMO_DE_PAGINAS} paginas e nada foi gravado")
        if relogio() - comeco > TEMPO_MAXIMO_S:
            raise CopiaFalhou(f"a leitura da captacao passou de {TEMPO_MAXIMO_S:.0f} s e nada foi gravado")
    return [contratos[k] for k in sorted(contratos)], [ligacoes[k] for k in sorted(ligacoes)]


def _dia(texto: Any) -> str | None:
    """Os 10 primeiros caracteres de uma data AAAA-MM-DD, ou nada quando o texto não parece data."""
    if isinstance(texto, str) and len(texto) >= 10 and texto[4] == "-" and texto[7] == "-":
        return texto[:10]
    return None


def fim_corrigido(copias: Sequence[Mapping[str, Any]]) -> str | None:
    """A data de fim do contrato olhando todas as cópias: a rescisão vale como o fim, e sem rescisão vale a maior data."""
    rescisoes = [d for d in (_dia(c.get("rescindido_em")) for c in copias if c.get("rescindido")) if d]
    if rescisoes:
        return min(rescisoes)
    datas = [d for c in copias for d in (_dia(c.get("vigencia_fim")), _dia(c.get("fim_da_vigencia_nos_aditivos")),
                                         _dia(c.get("fim_da_vigencia_no_contrato"))) if d]
    return max(datas) if datas else None


def _grupos(nos: set[Chave], pares: Sequence[tuple[Chave, Chave]]) -> dict[Chave, list[Chave]]:
    """Os grupos de cópias do mesmo contrato (união dos pares), cada um com os nós em ordem."""
    pai = {no: no for no in nos}

    def raiz(no: Chave) -> Chave:
        while pai[no] != no:
            pai[no] = pai[pai[no]]
            no = pai[no]
        return no

    for a, b in pares:
        pai.setdefault(a, a)
        pai.setdefault(b, b)
        ra, rb = raiz(a), raiz(b)
        if ra != rb:
            pai[max(ra, rb)] = min(ra, rb)
    grupos: dict[Chave, list[Chave]] = {}
    for no in sorted(pai):
        grupos.setdefault(raiz(no), []).append(no)
    return grupos


def _linha_do_contrato(principal: Mapping[str, Any], copias: Sequence[Mapping[str, Any]]) -> dict:
    """A linha de contrato_do_cliente: os campos da cópia principal, a secretaria de qualquer cópia que a tenha e as
    datas e os aditivos olhando o grupo todo."""
    com_secretaria = next((c for c in [principal, *copias] if c.get("unidade") or c.get("unidade_codigo")), principal)
    rescindidas = [c for c in copias if c.get("rescindido")]
    aditivos = [c["aditivos"] for c in copias if c.get("aditivos") is not None]
    linha = {
        "cnpj_orgao": principal.get("cnpj_orgao"), "orgao": principal.get("orgao"),
        "secretaria_codigo": com_secretaria.get("unidade_codigo"), "secretaria": com_secretaria.get("unidade"),
        "objeto": principal.get("objeto"), "valor": principal.get("valor_final"),
        "fornecedor_cnpj": principal.get("fornecedor_cnpj"), "fornecedor": principal.get("fornecedor"),
        "assinada_em": principal.get("assinada_em"), "vigencia_inicio": principal.get("vigencia_inicio"),
        "vigencia_fim": principal.get("vigencia_fim"), "fim_da_vigencia_corrigido": fim_corrigido(copias),
        "aditivos": max(aditivos) if aditivos else None,
        "rescindido": 1 if rescindidas else (0 if any(c.get("rescindido") == 0 for c in copias) else None),
        "rescindido_em": min((d for d in (_dia(c.get("rescindido_em")) for c in rescindidas) if d), default=None),
        "tipo": principal.get("tipo"), "situacao": principal.get("situacao"),
        "cancelada": 1 if all(c.get("cancelada") for c in copias) else 0,
        "absorvido_por_fonte": None, "absorvido_por_chave": None,
        # a chave da compra que deu origem ao contrato: a da cópia principal, ou a de qualquer cópia que a tenha
        "chave_da_compra": next((c["chave_compra"] for c in [principal, *copias] if c.get("chave_compra")), None),
    }
    return {c: sem_codigo_html(v) for c, v in linha.items()}   # o contrato que entrou com o código é corrigido na primeira cópia


def _existentes(con: db.Conexao) -> tuple[dict[Chave, dict], dict[Chave, dict]]:
    contratos = {(l["fonte"], l["chave_origem"]): {c: l[c] for c in COLUNAS_DO_CONTRATO}
                 for l in con.execute("SELECT fonte, chave_origem, " + ", ".join(COLUNAS_DO_CONTRATO)
                                      + " FROM contrato_do_cliente").fetchall()}
    copias = {(l["fonte"], l["chave_origem"]): {"contrato_fonte": l["contrato_fonte"],
                                                 "contrato_chave": l["contrato_chave"], "link": l["link"]}
              for l in con.execute("SELECT fonte, chave_origem, contrato_fonte, contrato_chave, link "
                                   "FROM copia_do_contrato_do_cliente").fetchall()}
    return contratos, copias


def enxugar(lidos: Sequence[Mapping[str, Any]], ligacoes: Sequence[Mapping[str, Any]]) -> tuple[list[dict], list[dict]]:
    """Só os campos que a gravação usa, para o pedido à função do banco do piloto caber no limite de uma Lambda."""
    return ([{c: x.get(c) for c in CAMPOS_LIDOS} for x in lidos],
            [{c: x.get(c) for c in CAMPOS_DA_LIGACAO} for x in ligacoes])


def copiar(con: db.Conexao, pedir: Pedir, cliente: Mapping[str, Any], pagina: int = PAGINA,
           relogio: Callable[[], float] = time.monotonic) -> dict:
    """Uma rodada da cópia. Lê tudo da captação antes de gravar, e grava só o que mudou, numa transação só."""
    lidos, ligacoes = ler_da_captacao(pedir, cliente, pagina, relogio)
    return gravar_lidos(con, lidos, ligacoes)


def gravar_lidos(con: db.Conexao, lidos: Sequence[Mapping[str, Any]], ligacoes: Sequence[Mapping[str, Any]]) -> dict:
    """A parte da cópia que grava no banco do piloto, com o que a leitura trouxe. Grava só o que mudou, numa transação só."""
    dados: dict[Chave, dict] = {(c["fonte"], c["chave_origem"]): c for c in lidos}
    links = {no: c.get("link_fonte") or c.get("link_origem") for no, c in dados.items()}
    pares: list[tuple[Chave, Chave]] = []
    for ligacao in ligacoes:
        a = (ligacao["fonte"], ligacao["chave_origem"])
        b = (ligacao["outra_fonte"], ligacao["chave_origem_na_outra_fonte"])
        pares.append((a, b))
        if b not in links:  # a cópia que a captação achou fora da lista de CNPJs: só o link dela entra
            links[b] = ligacao.get("link_da_outra_fonte")
    antes_contratos, antes_copias = _existentes(con)
    for no, copia in antes_copias.items():  # o grupo que o piloto já tem continua junto
        pares.append((no, (copia["contrato_fonte"], copia["contrato_chave"])))
    grupos = _grupos(set(dados) | set(antes_contratos) | set(antes_copias), pares)
    agora = db.agora_iso()
    novos_contratos: dict[Chave, dict] = {}
    novas_copias: dict[Chave, dict] = {}
    contagem = {"contratos_lidos": len(lidos), "grupos": len(grupos), "contratos_novos": 0, "contratos_mudados": 0,
                "copias_novas": 0, "copias_mudadas": 0, "absorvidos": 0, "sem_mudanca": 0}
    for membros in grupos.values():
        com_dado = [no for no in membros if no in dados]
        ja_principais = [no for no in membros if no in antes_contratos and antes_contratos[no]["absorvido_por_fonte"] is None]
        candidatos = ja_principais or com_dado
        if not candidatos:
            continue  # grupo que a captação deixou de devolver: fica como está, nada é apagado
        principal = min(candidatos)
        copias_com_dado = [dados[no] for no in membros if no in dados]
        if principal in dados:
            linha = _linha_do_contrato(dados[principal], copias_com_dado)
        else:  # o principal não veio hoje: ele só muda se ficar sabendo que é cópia de outro
            linha = dict(antes_contratos[principal])
        novos_contratos[principal] = linha
        for no in membros:
            if no != principal and no in antes_contratos and antes_contratos[no]["absorvido_por_fonte"] is None:
                absorvido = dict(antes_contratos[no])
                absorvido["absorvido_por_fonte"], absorvido["absorvido_por_chave"] = principal
                novos_contratos[no] = absorvido
            if no in links or no in antes_copias:
                novas_copias[no] = {"contrato_fonte": principal[0], "contrato_chave": principal[1],
                                    "link": links.get(no) or antes_copias.get(no, {}).get("link")}
    com_mudanca_c = {no: l for no, l in novos_contratos.items() if antes_contratos.get(no) != l}
    com_mudanca_k = {no: k for no, k in novas_copias.items() if antes_copias.get(no) != k}
    contagem["contratos_novos"] = sum(1 for no in com_mudanca_c if no not in antes_contratos)
    contagem["contratos_mudados"] = len(com_mudanca_c) - contagem["contratos_novos"]
    contagem["absorvidos"] = sum(1 for l in com_mudanca_c.values() if l["absorvido_por_fonte"] is not None)
    contagem["copias_novas"] = sum(1 for no in com_mudanca_k if no not in antes_copias)
    contagem["copias_mudadas"] = len(com_mudanca_k) - contagem["copias_novas"]
    contagem["sem_mudanca"] = len(novos_contratos) - len(com_mudanca_c)
    if com_mudanca_c or com_mudanca_k:
        with db.escrever(con):
            for (fonte, chave), linha in com_mudanca_c.items():
                _gravar_contrato(con, fonte, chave, linha, agora)
            for (fonte, chave), copia in com_mudanca_k.items():
                _gravar_copia(con, fonte, chave, copia, agora)
    return contagem


def marcar_copia(con: db.Conexao) -> dict:
    """Grava a hora em que a cópia dos contratos terminou conferida. A noite sem contrato novo também conta, e a que falhou não chega aqui."""
    agora = db.agora_iso()
    with db.escrever(con):
        con.execute("INSERT INTO identidade_do_banco_e_ponto_de_parada_de_cada_fonte (chave, valor) VALUES (%s, %s) "
                    "ON CONFLICT (chave) DO UPDATE SET valor = excluded.valor", (CHAVE_DA_ULTIMA_COPIA, agora))
    return {"ultima_copia": agora}


def ultima_copia(con: db.Conexao) -> str | None:
    """Só lê: a hora da última cópia boa dos contratos, ou None enquanto nenhuma cópia terminou desde que a marca existe."""
    linha = con.execute("SELECT valor FROM identidade_do_banco_e_ponto_de_parada_de_cada_fonte WHERE chave = %s", (CHAVE_DA_ULTIMA_COPIA,)).fetchone()
    return linha["valor"] if linha else None


def contar(con: db.Conexao) -> dict:
    """Só lê: as contagens do que a cópia noturna deixou no banco do piloto (a tabela é pequena, uns milhares de linhas).
    contratos é o total de linhas de contrato_do_cliente, absorvidos os que viraram cópia de outro contrato (saem da visão
    contrato_do_cliente_sem_duplicado), sem_duplicado os que a visão mostra, com_secretaria os que têm o nome da secretaria
    preenchido (de todos e dos que a visão mostra), com_chave_da_compra os que trazem a chave da compra de origem e copias as linhas de copia_do_contrato_do_cliente."""
    linha = con.execute(
        "SELECT COUNT(*) AS contratos, "
        "COUNT(*) FILTER (WHERE absorvido_por_fonte IS NOT NULL) AS absorvidos, "
        "COUNT(*) FILTER (WHERE absorvido_por_fonte IS NULL) AS sem_duplicado, "
        "COUNT(*) FILTER (WHERE secretaria IS NOT NULL AND secretaria <> '') AS com_secretaria, "
        "COUNT(*) FILTER (WHERE absorvido_por_fonte IS NULL AND secretaria IS NOT NULL AND secretaria <> '') "
        "AS sem_duplicado_com_secretaria, "
        "COUNT(*) FILTER (WHERE chave_da_compra IS NOT NULL AND chave_da_compra <> '') AS com_chave_da_compra "
        "FROM contrato_do_cliente").fetchone()
    copias = con.execute("SELECT COUNT(*) AS copias FROM copia_do_contrato_do_cliente").fetchone()
    return {**{c: int(linha[c]) for c in ("contratos", "absorvidos", "sem_duplicado", "com_secretaria",
                                          "sem_duplicado_com_secretaria", "com_chave_da_compra")}, "copias": int(copias["copias"])}


def por_secretaria(con: db.Conexao, usuario_id: int, dono: str | None = None) -> dict:
    """Só lê (22/12/2026, Decisão 102): quantos contratos o piloto tem de cada secretaria ou fundo, pelo nome original que o contrato traz.
    Entrada: o usuário em cujo nome a leitura roda (a central enxerga o cadastro inteiro, uma secretaria só o dela) e, se quiser,
    o slug de uma secretaria em `dono`. Processamento: cada nome distinto de secretaria da visão contrato_do_cliente_sem_duplicado
    é ligado ao cadastro pelo mesmo caminho da busca (plano_pdf.no_cadastro, nome ou apelido sem acento e sem maiúscula). Saída:
    por_nome (nome original, quantos contratos, slug do dono ou nulo), por_dono (slug e quantos), sem_dono (contratos cujo nome o
    cadastro não reconhece), sem_secretaria, total e o_usuario_ve, que é a soma dos donos desse usuário (o total, se for a
    central). Com `dono`, vem também chaves: fonte, chave e nome original de cada contrato desse dono."""
    from contato import acesso_do_piloto, plano_pdf

    quem = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if quem is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    with acesso_do_piloto.visao_do_usuario(con, usuario_id) as v:
        cadastro = [{"slug": l["slug"], "nome": l["nome"], "apelidos": json.loads(l["apelidos"] or "[]")}
                    for l in v.execute("SELECT slug, nome, apelidos FROM secretaria ORDER BY nome").fetchall()]
    linhas = con.execute("SELECT secretaria, COUNT(*) AS n FROM contrato_do_cliente_sem_duplicado GROUP BY secretaria").fetchall()
    por_nome: list[dict] = []
    por_dono: dict[str, int] = {}
    sem_dono = sem_secretaria = 0
    dono_do_nome: dict[str | None, str | None] = {}
    for l in linhas:
        nome, n = l["secretaria"], int(l["n"])
        achada = plano_pdf.no_cadastro(nome, cadastro) if nome else None
        slug = achada["slug"] if achada else None
        dono_do_nome[nome] = slug
        por_nome.append({"secretaria": nome, "contratos": n, "dono": slug})
        if not nome:
            sem_secretaria += n
        elif slug is None:
            sem_dono += n
        else:
            por_dono[slug] = por_dono.get(slug, 0) + n
    por_nome.sort(key=lambda x: (-x["contratos"], x["secretaria"] or ""))
    total = sum(x["contratos"] for x in por_nome)
    saida: dict[str, Any] = {
        "papel": quem.papel, "secretarias_do_usuario": [c["slug"] for c in cadastro], "por_nome": por_nome,
        "por_dono": dict(sorted(por_dono.items())), "sem_dono": sem_dono, "sem_secretaria": sem_secretaria, "total": total,
        "o_usuario_ve": total if quem.papel == "central" else sum(por_dono.get(c["slug"], 0) for c in cadastro)}
    if dono is not None:
        nomes = [n for n, s in dono_do_nome.items() if s == dono and n]
        saida["chaves"] = [[l["fonte"], l["chave_origem"], l["secretaria"]] for l in con.execute(
            "SELECT fonte, chave_origem, secretaria FROM contrato_do_cliente_sem_duplicado WHERE secretaria = ANY(%s) "
            "ORDER BY fonte, chave_origem", (nomes,)).fetchall()]
    return saida


def compras_por_secretaria(con: db.Conexao, usuario_id: int, origem: str, visao: Callable | None = None) -> dict:
    """Só lê (22/12/2026, Decisão 102, acréscimo): quantas compras da cidade (a `origem` que o chamador diz) o piloto tem de cada secretaria ou fundo, e quantas cada
    usuário enxerga. Entrada: o usuário em cujo nome a leitura roda e a origem das compras. Processamento: a unidade que a compra traz é ligada ao cadastro
    pelo mesmo caminho da busca (plano_pdf.no_cadastro), e a compra também fica visível à secretaria cujo item do plano anual está
    ligado a ela com situação certa (a regra de busca_do_piloto.buscar). Saída: por_unidade (nome original, compras, dono),
    por_dono (slug e quantas compras trazem a unidade dele), pelo_plano (slug e quantas compras ele vê só pela ligação do plano),
    sem_dono, total e o_usuario_ve (as compras distintas que a regra de busca mostra a esse usuário, todas se for a central).
    `visao` só muda na prova desfeita (contato/isolamento_pelo_plano.py), que conta dentro da transação dela."""
    from contato import acesso_do_piloto, plano_pdf

    quem = acesso_do_piloto.usuario_por_id(con, usuario_id)
    if quem is None:
        raise acesso_do_piloto.AcessoNegado("usuario fora do cadastro")
    with (visao or acesso_do_piloto.visao_do_usuario)(con, usuario_id) as v:
        cadastro = [{"id": int(l["id"]), "slug": l["slug"], "nome": l["nome"], "apelidos": json.loads(l["apelidos"] or "[]")}
                    for l in v.execute("SELECT id, slug, nome, apelidos FROM secretaria ORDER BY nome").fetchall()]
    ids = [c["id"] for c in cadastro]
    linhas = con.execute("SELECT unidade, COUNT(*) AS n FROM compra_publicada_do_orgao WHERE origem = %s GROUP BY unidade", (origem,)).fetchall()
    por_unidade: list[dict] = []
    por_dono: dict[str, int] = {}
    sem_dono = 0
    for l in linhas:
        achada = plano_pdf.no_cadastro(l["unidade"], cadastro) if l["unidade"] else None
        slug = achada["slug"] if achada else None
        por_unidade.append({"unidade": l["unidade"], "compras": int(l["n"]), "dono": slug})
        if slug is None:
            sem_dono += int(l["n"])
        else:
            por_dono[slug] = por_dono.get(slug, 0) + int(l["n"])
    por_unidade.sort(key=lambda x: (-x["compras"], x["unidade"] or ""))
    total = sum(x["compras"] for x in por_unidade)
    # O nome da secretaria vem do cadastro lido acima, e não de um JOIN com a tabela secretaria: fora da visão do usuário a regra de acesso
    # por linha não devolve secretaria nenhuma ao usuário restrito do ar, e a contagem dava sempre zero (24/12/2026).
    slug_do_id = {c["id"]: c["slug"] for c in cadastro}
    pelo_plano = {slug_do_id[r["secretaria_id"]]: int(r["n"]) for r in con.execute(
        "SELECT s.secretaria_id, COUNT(DISTINCT c.chave_origem) AS n FROM compra_publicada_do_orgao c "
        "JOIN ligacao_do_plano_anual l ON l.chave_alvo = c.chave_origem AND l.tipo_alvo = 'compra' AND l.situacao = 'certa' "
        "JOIN secretaria_do_item_do_plano s ON s.id_pca = l.id_pca AND s.numero_item = l.numero_item "
        "WHERE c.origem = %s AND s.secretaria_id = ANY(%s::int[]) GROUP BY s.secretaria_id", (origem, ids)).fetchall()}
    if quem.papel == "central":
        ve = total
    else:
        ve = int(con.execute(
            "SELECT COUNT(*) AS n FROM compra_publicada_do_orgao c WHERE c.origem = %s AND (c.unidade = ANY(%s::text[]) "
            "OR c.chave_origem IN (SELECT l.chave_alvo FROM ligacao_do_plano_anual l JOIN secretaria_do_item_do_plano s "
            "ON s.id_pca = l.id_pca AND s.numero_item = l.numero_item WHERE l.tipo_alvo = 'compra' AND l.situacao = 'certa' "
            "AND s.secretaria_id = ANY(%s::int[])))",
            (origem, [u["unidade"] for u in por_unidade if u["dono"] and u["unidade"]], ids)).fetchone()["n"])
    return {"papel": quem.papel, "secretarias_do_usuario": [c["slug"] for c in cadastro], "por_unidade": por_unidade,
            "por_dono": dict(sorted(por_dono.items())), "pelo_plano": dict(sorted(pelo_plano.items())), "sem_dono": sem_dono,
            "total": total, "o_usuario_ve": ve}


def _gravar_contrato(con: db.Conexao, fonte: str, chave: str, linha: Mapping[str, Any], agora: str) -> None:
    colunas = ("fonte", "chave_origem", *COLUNAS_DO_CONTRATO, "copiado_em", "atualizado_em")
    atualiza = ", ".join(f"{c} = EXCLUDED.{c}" for c in (*COLUNAS_DO_CONTRATO, "atualizado_em"))
    con.execute(
        f"INSERT INTO contrato_do_cliente ({', '.join(colunas)}) VALUES ({', '.join(['%s'] * len(colunas))}) "
        f"ON CONFLICT (fonte, chave_origem) DO UPDATE SET {atualiza}",
        (fonte, chave, *(linha[c] for c in COLUNAS_DO_CONTRATO), agora, agora))


def _gravar_copia(con: db.Conexao, fonte: str, chave: str, copia: Mapping[str, Any], agora: str) -> None:
    con.execute(
        "INSERT INTO copia_do_contrato_do_cliente (fonte, chave_origem, contrato_fonte, contrato_chave, link, "
        "copiado_em, atualizado_em) VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (fonte, chave_origem) DO UPDATE SET "
        "contrato_fonte = EXCLUDED.contrato_fonte, contrato_chave = EXCLUDED.contrato_chave, link = EXCLUDED.link, "
        "atualizado_em = EXCLUDED.atualizado_em",
        (fonte, chave, copia["contrato_fonte"], copia["contrato_chave"], copia["link"], agora, agora))


def rotina(instancia: str = "compras", pedir: Pedir | None = None, pedir_ao_piloto: Pedir | None = None,
           relogio: Callable[[], float] = time.monotonic, par: tuple[str, str] | None = None) -> dict:
    """A rotina do relógio diário do piloto (23:50 de Brasília), que roda FORA da rede privada: primeiro pede à captação a
    comparação entre fontes dos contratos do cliente (comparar_antes, com limite de tempo), depois lê o que a captação
    tem e manda para a função do banco do piloto gravar. O resultado traz a chave "comparacao", que diz se ela ficou
    completa. O cliente, o par de fontes e os nomes das duas funções vêm da configuração.

    Desde 20/12/2026 (item 0.1.14) a mesma rotina traz também as compras dos órgãos da lista, tiradas da lista que a captação
    já lê do Brasil inteiro (contato/compras_da_copia.py), na chave "compras" do resultado. As duas partes são independentes: a
    que falhar não impede a outra de gravar, e a rotina levanta o erro no fim, para a invocação ficar marcada como falha.

    Desde 22/12/2026 (item 0.1.19) cada parte, depois de gravar, pede ao piloto a operação copia.conferir com as chaves que mandou
    (contato/conferencia_da_copia.py). A chave que não está no piloto vira erro da parte, com até 50 chaves no texto, e o resultado
    traz as contagens em resultado["conferencia"] (a dos contratos) e em resultado["compras"]["conferencia"] (a das compras)."""
    cfg = config.carregar(instancia)
    funcao = (cfg.dados.get("piloto") or {}).get("funcao_do_banco")
    if not funcao:
        raise CopiaFalhou(f"a configuracao da instancia {cfg.instancia} nao tem [piloto].funcao_do_banco")
    ao_piloto = pedir_ao_piloto or _pedir_a(funcao)
    pedir_a_captacao = pedir or pedir_pela_nuvem(cfg)
    cliente = cliente_da_config(cfg)
    cnpjs = list(ao_piloto("orgaos_do_cliente.listar", {})["cnpjs"])
    if not cnpjs:
        raise CopiaFalhou("o banco do piloto nao tem nenhum orgao incluido em orgao_do_cliente")
    cliente = {**cliente, "cnpjs": cnpjs}
    resultado: dict[str, Any] = {}
    erros: list[str] = []
    try:
        comparacao = comparar_antes(pedir_a_captacao, cliente, par or par_da_config(cfg), relogio=relogio)
        lidos, ligacoes = ler_da_captacao(pedir_a_captacao, cliente, relogio=relogio)
        lidos, ligacoes = enxugar(lidos, ligacoes)
        tamanho = len(json.dumps({"contratos": lidos, "ligacoes": ligacoes}, ensure_ascii=False).encode("utf-8"))
        if tamanho > LIMITE_DO_PEDIDO_BYTES:
            raise CopiaFalhou(f"o que a captacao devolveu ({tamanho} bytes) nao cabe num pedido so a funcao do banco do piloto, e nada foi gravado")
        resultado.update({**ao_piloto(OP_DE_GRAVACAO, {"contratos": lidos, "ligacoes": ligacoes}), "comparacao": comparacao})
        if lidos:  # item 0.1.19: todo contrato lido tem de estar no piloto depois da gravação
            conferencia = ao_piloto(conferencia_da_copia.OP, {"contratos": [[c["fonte"], c["chave_origem"]] for c in lidos]})
            resultado["conferencia"] = conferencia
            falta = conferencia_da_copia.faltas(conferencia)
            if falta:
                raise CopiaFalhou(falta)
            resultado.update(ao_piloto(OP_DE_MARCAR, {}))  # só a cópia gravada e conferida vira a data que a aba de fornecedores mostra
    except Exception as erro:  # noqa: BLE001 - a das compras ainda roda, e o erro sobe no fim
        erros.append(f"contratos: {erro}")
    try:
        resultado["compras"] = compras_da_copia.copiar(
            pedir_a_captacao, ao_piloto, cnpjs, cliente["ibge"], desde=(cfg.dados.get("leitor") or {}).get("compras_desde"),
            cidade=(cfg.dados.get("cliente") or {}).get("nome"), relogio=relogio)
    except Exception as erro:  # noqa: BLE001 - os contratos já gravaram, e o erro sobe no fim
        resultado["compras"] = getattr(erro, "resultado_da_rodada", None) or {}
        erros.append(f"compras: {erro}")
    if erros:
        raise rodada.com_contagens(CopiaFalhou(" | ".join(erros)), resultado)
    return resultado


def _pedir_a(funcao: str) -> Pedir:
    def pedir(op: str, argumentos: dict) -> Any:
        resposta = nuvem.invocar(funcao, {"op": op, **argumentos})
        if not isinstance(resposta, Mapping) or not resposta.get("ok"):
            erro = resposta.get("erro") if isinstance(resposta, Mapping) else resposta
            raise CopiaFalhou(f"a funcao do banco do piloto recusou {op}: {para_o_log(erro)[:300]}")
        return resposta["resultado"]
    return com_nova_tentativa(pedir)
