"""As três compras que podem servir de modelo, na mesma página em que a pessoa já está, com a melhor já escolhida (31/12/2026).

Para que serve: escolher a compra que serve de modelo sem uma tela nem um clique a mais. Quem concorda com a sugestão a confirma junto com o Confirmar e seguir da página Complete o pedido. Quem saiu
dela antes de a lista chegar escolhe na página da compra. A busca inteira, com outros órgãos, continua na página das compras parecidas (contato/tela_compras_parecidas.py).
Entrada: a fonte da tela, quem está com a página aberta e o número da compra. Na hora de gravar, o que veio no formulário, com a lista assinada pelo servidor.
Processamento: é a mesma busca da página das compras parecidas, em até PRAZO_S ("Três segundos pode ir para cinco", Ramon, 31/12/2026). Quando a IA responde a tempo, a que ela disse que é a mesma coisa,
ou a mais parecida, vem escolhida. Quando ela diz que nenhuma tem relação com o pedido, nada vem escolhido. Seguir sem modelo só vem marcado para quem já escolheu assim. Quando ela não responde a tempo, sai a lista achada pelas palavras, sem aviso
de erro e sem nenhuma escolhida: o sistema não escolhe no lugar da pessoa.
Saída: o pedaço da página com as três, e a escolha gravada em nome da pessoa, com a sugestão que ela viu (`sugerida`), para se medir quantas vezes a sugestão da IA foi aceita.
Quem chama: contato/tela_da_compra.py e contato/tela_do_complemento.py. Como se prova: tests/test_modelo_em_tres.py."""
from __future__ import annotations

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from contato import etapas_da_compra as etapas
from contato import tela_compras_parecidas as parecidas
from contato.porta_do_cpf import para_o_log
from contato.tela_visual import _e

PRAZO_S = 5.0                # do pedido da página até a lista na tela
FOLGA_DO_CAMINHO_S = 0.7     # do servidor até a tela da pessoa, dentro dos 5 segundos
FOLGA_DA_LISTA_S = 0.6       # entre a IA que não respondeu e a lista por palavras pronta para sair
PRAZO_DO_VETOR_S = 1.5       # a busca pelo sentido que não chega até aqui sai só pelas palavras. Em 192 buscas de 24/12/2026 a lista inteira levou 1,7 s na mediana
ACAO, CAMPO, SEM = "as_tres", "modelo_da_compra", "sem_modelo"
PROCURANDO = "O sistema está procurando compras parecidas com este pedido."
FRASES = {"escolheu": "A que já está escolhida é a mesma coisa que o pedido. Se outra servir melhor, troque aqui.", "parecida": "Nenhuma é igual ao pedido. A mais parecida já está escolhida, e você pode trocar aqui.",
          "nenhuma": "Nenhuma compra de Contagem tem relação com este pedido. Escolha uma assim mesmo, ou siga sem modelo.", "falhou": "Escolha a que serve de modelo para os documentos."}
CONTINUA_SEM = "Se uma destas servir de modelo, escolha aqui."
FALTA_AQUI = '<p class="falta-aqui">Preencha este campo.</p>'          # só aparece no quadro em vermelho, quando a pessoa tentou avançar sem escolher (compra.js)
FALTA_ESCOLHER = "Escolha uma das compras, ou siga sem modelo."


def cabe(cascata: dict[str, Any], compra: dict[str, Any]) -> bool:
    """A compra ainda não tem modelo, e a pessoa faz a parte da secretaria nela."""
    s = etapas.situar(compra)
    return s["momento"] in ("escolher", etapas.NO_PEDIDO) and etapas.e_a_vez_de(cascata["usuario"], compra, s)


def ainda_sem(cascata: dict[str, Any], compra: dict[str, Any]) -> bool:
    """A compra segue sem modelo, e o estudo ainda não começou a ser escrito: quem faz a parte da secretaria ainda escolhe uma das três, na mesma página (02/01/2027)."""
    m, s = compra["modelo"], etapas.situar(compra)
    return bool(m and m["origem"] == SEM and s["momento"] == "escrever" and s["etapa"] == "estudo-tecnico") and etapas.pode_escolher_o_modelo(cascata["usuario"], compra, "estudo_tecnico")


def por_que_sem(usuario_id: int, compra: dict[str, Any]) -> str:
    """O motivo de a compra estar sem modelo. Só uma pessoa grava isso, e a frase diz quem e quando."""
    from contato import tela_da_compra  # ela abre este arquivo
    m = compra["modelo"]
    quem = "você" if m["usuario_id"] == usuario_id else (compra["pessoas"].get(str(m["usuario_id"])) or {}).get("nome") or "alguém"
    return f'Esta compra está sem modelo porque {quem} escolheu seguir assim {tela_da_compra.quando(m["escolhida_em"])}.'


def lugar(base: str, compra_id: int, *, escolhida: str = "", obriga: bool = False) -> str:
    """O lugar das três na página. O compra.js pede a lista assim que a página abre, e a pessoa segue usando o resto."""
    return (f'<fieldset class="as-tres" data-assunto="modelo-da-compra" data-as-tres="{_e(base)}/compra" data-escolhida="{_e(escolhida)}"{" data-obriga" if obriga else ""}><legend>Compra que serve de modelo</legend>'
            f'<p class="ajuda" role="status">{PROCURANDO}</p><p class="ajuda">{_outras(base, compra_id)}</p>{FALTA_AQUI}</fieldset>')


def _outras(base: str, compra_id: int, trocar: str = "") -> str:
    return f'<a href="{_e(base)}{parecidas.ROTA}?processo={compra_id}&amp;de=compra{trocar}">Procurar outras, também em outros órgãos</a>'


def _procurar(tela: Any, fonte: Any, usuario_id: int, p: dict[str, Any], texto: str, ate: float) -> dict[str, Any] | None:
    """A lista, ou None quando o banco não respondeu dentro do prazo. A página pede de novo sozinha, e a pessoa não fica parada."""
    fila = ThreadPoolExecutor(1)
    try:
        return fila.submit(fonte.tres_compras, usuario_id, p["tipo"], texto, p["processo"]["secretaria"], prazo_s=max(0.5, ate - FOLGA_DA_LISTA_S - time.monotonic())).result(timeout=max(0.5, ate - time.monotonic()))
    except TimeoutError:
        print("[tela-do-piloto] as tres compras: a busca passou do prazo", file=sys.stderr, flush=True)
    except tela.FonteIndisponivel as falha:
        if "palavra que a busca entenda" in str(falha):
            return {"compras": [], "sugerida": None, "modelo_disse": "nenhuma", "medida": {}}
        print(para_o_log(f"[tela-do-piloto] as tres compras: a busca caiu: {para_o_log(falha)[:200]}"), file=sys.stderr, flush=True)
    finally:
        fila.shutdown(wait=False)
    return None


def pedaco(tela: Any, fonte: Any, cascata: dict[str, Any], numero: int, segredo: str, base: str, *, chegou_em: float, escolhida: str = "", obriga: bool = False) -> str | None:
    """As três com a melhor já escolhida, vazio quando não há mais o que escolher, ou None enquanto a busca não respondeu. `chegou_em` é a hora em que o pedido chegou (time.monotonic)."""
    usuario = cascata["usuario"]
    p = fonte.pedido_para_escolher(usuario["id"], numero, None, None)
    if not p["achou"]:
        return ""
    sem = ""
    if p["estado"]["situacao"] != "perguntar":
        compra = fonte.compra(usuario["id"], numero) if p["estado"]["situacao"] == SEM and escolhida and not obriga else None          # quem está sem modelo ainda vê as três na página do pedido
        if compra is None or not ainda_sem(cascata, compra):
            return ""
        sem = por_que_sem(usuario["id"], compra)
    texto = parecidas._para_fora(" ".join(p["texto"].split())[:parecidas.TAMANHO_DO_TEXTO], p["texto"])
    lista = _procurar(tela, fonte, usuario["id"], p, texto, chegou_em + PRAZO_S - FOLGA_DO_CAMINHO_S) if len(texto) >= 3 else {"compras": [], "sugerida": None, "modelo_disse": "nenhuma", "medida": {}}
    if lista is None:
        return None
    # a mesma linha da página das compras parecidas: por ela se contam o gasto, o tempo e o que a IA disse
    print(para_o_log(f"[tela-do-piloto] compras parecidas: {json.dumps({**lista['medida'], 'onde': 'as_tres', 'modelo_disse': lista['modelo_disse']})}"), flush=True)
    disse, compras = lista["modelo_disse"], lista["compras"]
    sugerida = lista["sugerida"] or (compras[0]["chave_compra"] if disse == "parecida" and compras else None)
    disse = "nenhuma" if not compras else disse
    marcada = escolhida if escolhida == SEM or escolhida in {c["chave_compra"] for c in compras} else sugerida or ""          # seguir sem modelo só vem marcado para quem já escolheu assim (02/01/2027)
    selo = parecidas.selar(segredo, {"u": usuario["id"], "p": numero, "t": p["tipo"], "x": texto or "sem texto", "s": sugerida, "c": [[c["chave_compra"], c["linhas_da_mesma_compra"]] for c in compras]})
    ditas = parecidas._ja_ditas(lista)

    def opcao(n: int, valor: str, dentro: str) -> str:
        return (f'<div class="br-radio"><input id="modelo-{n}" type="radio" name="{CAMPO}" value="{_e(valor)}"{" checked" if valor == marcada else ""}{f" required data-falta={chr(34)}{FALTA_ESCOLHER}{chr(34)}" if obriga else ""}>'
                f'<label for="modelo-{n}">{dentro}</label></div>')
    frase = CONTINUA_SEM if marcada == SEM and disse != "nenhuma" else FRASES[disse]          # "já está escolhida" não vale para quem escolheu seguir sem
    linhas = "".join(opcao(n, c["chave_compra"], _uma(c, p["tipo"], ditas.get(c["chave_compra"]))) for n, c in enumerate(compras, 1))
    return (f'<legend>Compra que serve de modelo</legend>{f"<p>{_e(sem)}</p>" if sem else ""}<p class="ajuda" role="status">{frase}</p><input type="hidden" name="lista_do_modelo" value="{_e(selo)}">{linhas}'
            f'{opcao(len(compras) + 1, SEM, "<strong>Seguir sem modelo.</strong> O sistema escreve só com o pedido e a lei.")}<p class="ajuda">{_outras(base, numero, "&amp;trocar=1" if sem else "")}</p>{FALTA_AQUI}')


def _uma(c: dict[str, Any], tipo: str, relacao: str | None) -> str:
    qual = {"igual": "Mesma coisa que o pedido", "parecida": "Parecida com o pedido", "nenhuma": "Sem relação com o pedido"}.get(relacao or "", "")
    falta = "" if tipo in (c["documentos"] or {}) else f"Sem {parecidas.TIPOS[tipo].lower()}"
    numero = f'{c["numero_da_compra"]}/{c["ano_da_compra"]}' if c.get("numero_da_compra") else str(c["ano_da_compra"])
    return f'<strong>{_e(parecidas._objeto(c))}</strong><small>{_e(". ".join(x for x in (qual, falta, c.get("secretaria"), numero, parecidas._valor(c)) if x))}</small>'


def gravar(fonte: Any, usuario_id: int, numero: int, campos: dict[str, str], segredo: str) -> bool:
    """A escolha que veio no formulário, em nome da pessoa. Falso quando não veio nenhuma, ou quando a lista não é a desta compra: aí a página da compra pergunta."""
    lista, escolha = parecidas.abrir_selo(segredo, campos.get("lista_do_modelo", "")), campos.get(CAMPO, "")
    if escolha == SEM and not campos.get("lista_do_modelo"):          # ela disse que segue sem modelo antes de a lista chegar
        p = fonte.pedido_para_escolher(usuario_id, numero, None, None)
        if not p["achou"]:
            return False
        texto = parecidas._para_fora(" ".join(p["texto"].split())[:parecidas.TAMANHO_DO_TEXTO], p["texto"])
        return "recusado" not in fonte.gravar_escolha(usuario_id, numero, {"tipo": p["tipo"], "texto_buscado": texto or "sem texto", "mostradas": [], "origem": "sem_modelo"})
    if not lista or not escolha or (lista.get("u"), lista.get("p")) != (usuario_id, numero):
        return False
    comum = {"tipo": lista["t"], "texto_buscado": lista["x"], "mostradas": [c[0] for c in lista["c"]], **({"sugerida": lista["s"]} if lista["s"] else {})}
    if escolha == SEM:
        return "recusado" not in fonte.gravar_escolha(usuario_id, numero, {**comum, "origem": "sem_modelo"})
    dela = next((c for c in lista["c"] if c[0] == escolha), None)
    return dela is not None and "recusado" not in fonte.gravar_escolha(usuario_id, numero, {**comum, "origem": "contagem", "chave_compra": dela[0], "linhas": dela[1]})
