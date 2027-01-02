"""Quem pede: a escolha do responsável na página do pedido (Ramon, 02/01/2027, às 08:33).

Para que serve: o papel do pedido sai com o nome, o cargo e a matrícula de quem responde por ele, e não sempre com os de quem abriu a compra.
Entrada: a pessoa cadastrada na secretaria que pede, ou o nome, o cargo e a matrícula de quem não tem cadastro, escritos na página.
O que acontece:
1- `da_tela` traz as pessoas da secretaria que pede e quem abriu o pedido, mesmo sendo de outro setor (Ramon, 02/01/2027), só com o nome e o cargo, e diz se quem abriu a página pode cadastrar gente nela;
2- `conferir` confere tudo de novo no servidor. A pessoa de outra secretaria que não abriu o pedido, a bloqueada e a que não existe são recusadas com a mesma frase;
3- `gravar` guarda a escolha em campo_da_compra, na etapa pedido, com quem escolheu e quando. O cargo e a matrícula que faltavam vão para o cadastro quando quem escreve cuida daquele usuário, e nos outros casos
   valem só para esta compra. O responsável não cadastrado vale sempre só para ela.
Saída: os campos quem_pede (o número da pessoa, ou "fora"), quem_pede_nome, quem_pede_cargo e quem_pede_matricula. O nome do campo termina em "nome" de propósito: a saída dos dados do teste (migração 0060) acha
por ele o nome digitado. Quem junta a escolha com o cadastro é contato/falta_no_pedido.py (`responsavel`), e por ele a página, as 9 etapas e o PDF dizem a mesma pessoa.
Quem usa: contato/complemento_do_pedido.py e contato/endereco_e_motivo.py. A tela é contato/tela_de_quem_pede.py. Como se prova: tests/test_quem_pede.py.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from contato import acesso_do_piloto, db, falta_no_pedido
from contato.falta_no_pedido import QUEM_PEDE, QUEM_PEDE_FORA
from contato.porta_do_cpf import texto_sem_cpf
from contato.processo_da_compra import ProcessoInvalido

ETAPA = "pedido"
TAMANHOS = {"nome": 120, "cargo": 120, "matricula": 30}          # os do cadastro (migração 0062)
NOMES = {"nome": "o nome", "cargo": "o cargo", "matricula": "a matrícula"}
NAO_E_DAQUI = "esta pessoa não está cadastrada na secretaria que pede. Escolha outra na lista, ou siga com um responsável não cadastrado"


def quem_pode_pedir(con: db.Conexao, secretaria_id: int, aberto_por: int | None) -> list[dict[str, Any]]:
    """Quem entra no sistema pela secretaria e quem abriu este pedido, de qualquer setor, em ordem de nome, e o que falta no cadastro de cada um. O e-mail e a matrícula não saem daqui."""
    return [{"id": l["id"], "nome": l["nome"], "cargo": l["cargo"] or "", "faltam": [c for c in ("cargo", "matricula") if l[f"sem_{c}"]], "de_fora": l["de_fora"]} for l in con.execute(
        "SELECT id, nome, cargo, cargo IS NULL AS sem_cargo, matricula IS NULL AS sem_matricula, NOT (papel = 'secretaria' AND secretaria_id = %s) AS de_fora FROM usuario WHERE (papel = 'secretaria' AND secretaria_id = %s OR id = %s) AND apagada_em IS NULL "
        "AND acesso_bloqueado_em IS NULL ORDER BY lower(nome), id", (secretaria_id, secretaria_id, aberto_por)).fetchall()]


def _cadastra_nela(usuario: acesso_do_piloto.Usuario, secretaria_id: int) -> bool:
    """O setor de compras cadastra em todas. Na secretaria, só quem recebeu o poder de criar os acessos dela (migração 0054)."""
    return usuario.papel == "central" or usuario.cria_acessos and usuario.secretaria_id == secretaria_id


def da_tela(con: db.Conexao, usuario_id: int, secretaria_id: int, aberto_por: int | None) -> dict[str, Any]:
    usuario = acesso_do_piloto.usuario_por_id(con, usuario_id)
    return {"pessoas": quem_pode_pedir(con, secretaria_id, aberto_por), "pode_cadastrar": usuario is not None and _cadastra_nela(usuario, secretaria_id)}


def campos_gravados(v: db.Conexao, processo_id: int) -> dict[str, str | None]:
    return {l["campo"]: l["valor"] for l in v.execute("SELECT DISTINCT ON (campo) campo, valor FROM campo_da_compra WHERE processo_id = %s AND etapa = %s AND starts_with(campo, %s) ORDER BY campo, id DESC",
                                                      (processo_id, ETAPA, QUEM_PEDE)).fetchall()}


def de_agora(con: db.Conexao, campos: Mapping[str, str | None], aberto_por: int) -> dict[str, Any]:
    """O responsável que vale hoje, com o cadastro dele. `campos` e `aberto_por` já vieram da visão do usuário, que confere se ele vê a compra."""
    escolhida = campos.get(QUEM_PEDE) or ""
    ids = [aberto_por, *([int(escolhida)] if escolhida.isdigit() else [])]
    pessoas = {str(l["id"]): dict(l) for l in con.execute("SELECT id, nome, papel, cargo, matricula, portaria, apagada_em IS NOT NULL AS apagada FROM usuario WHERE id = ANY(%s)", (ids,)).fetchall()}
    return falta_no_pedido.quem_responde(campos, pessoas, aberto_por)


def conferir(con: db.Conexao, usuario_id: int, secretaria_id: int, aberto_por: int | None, agora: Mapping[str, Any], enviado: Any) -> dict[str, Any]:
    """{"falta": bool, "campos": o que gravar, "no_cadastro": o que completa o cadastro}. `agora` é o responsável de hoje: a página pode mandar o mesmo de volta, mesmo que ele já não entre no sistema."""
    if not isinstance(enviado, Mapping) or set(enviado) - {"quem", *TAMANHOS} or not all(isinstance(x, str) for x in enviado.values()):
        raise ProcessoInvalido("o responsável vem com quem ele é, o nome, o cargo e a matrícula")
    quem, ditos = enviado.get("quem", "").strip(), {c: " ".join(enviado.get(c, "").split()) for c in TAMANHOS}
    for c, texto in ditos.items():
        if len(texto) > TAMANHOS[c]:
            raise ProcessoInvalido(f"{NOMES[c]} de quem pede pode ter até {TAMANHOS[c]} letras e números")
    ditos = {c: texto_sem_cpf(texto)[:TAMANHOS[c]] for c, texto in ditos.items()}
    if not quem:          # ninguém foi escolhido, e o que já valia continua
        return {"falta": True, "campos": {}, "no_cadastro": None}
    if quem == QUEM_PEDE_FORA:
        return {"falta": not all(ditos.values()), "campos": _para_gravar(QUEM_PEDE_FORA, ditos), "no_cadastro": None}
    dela = next((p for p in quem_pode_pedir(con, secretaria_id, aberto_por) if str(p["id"]) == quem), None)
    if dela is None:
        if quem != str(agora.get("id")) or agora.get("do_setor"):
            raise ProcessoInvalido(NAO_E_DAQUI)
        return {"falta": falta_no_pedido.falta_no_responsavel(agora), "campos": {}, "no_cadastro": None}
    completa = {c: ditos[c] for c in dela["faltam"] if ditos[c]}
    usuario, no_cadastro = acesso_do_piloto.usuario_por_id(con, usuario_id), None
    if completa and usuario is not None and (usuario.papel == "central" if dela["de_fora"] else _cadastra_nela(usuario, secretaria_id)) and not any("•" in x for x in completa.values()):
        no_cadastro = {"id": dela["id"], **completa}
    return {"falta": len(completa) < len(dela["faltam"]), "campos": _para_gravar(quem, {"nome": dela["nome"], **({} if no_cadastro else completa)}), "no_cadastro": no_cadastro}


def _para_gravar(quem: str, ditos: Mapping[str, str]) -> dict[str, str | None]:
    return {QUEM_PEDE: quem, **{f"{QUEM_PEDE}_{c}": ditos.get(c) or None for c in TAMANHOS}}


def gravar(a: db.Conexao, usuario_id: int, processo_id: int, conferido: Mapping[str, Any]) -> None:
    """Só o que mudou ganha linha. `a` é a transação em nome do usuário, e a regra de acesso do banco confere de novo se ele vê a compra e se cuida do cadastro."""
    antes, hora = campos_gravados(a, processo_id), db.agora_iso()
    for campo, valor in conferido["campos"].items():
        if valor != antes.get(campo):
            a.execute("INSERT INTO campo_da_compra (processo_id, etapa, campo, valor, usuario_id, gravado_em) VALUES (%s, %s, %s, %s, %s, %s)", (processo_id, ETAPA, campo, valor, usuario_id, hora))
    if novo := conferido["no_cadastro"]:
        tem = a.execute("SELECT cargo, matricula, portaria FROM usuario WHERE id = %s", (novo["id"],)).fetchone()
        if tem is None or a.execute("SELECT compras_identifica_usuario(%s, %s, %s, %s) AS id", (
                novo["id"], tem["cargo"] or novo.get("cargo"), tem["matricula"] or novo.get("matricula"), tem["portaria"])).fetchone()["id"] is None:
            raise ProcessoInvalido(NAO_E_DAQUI)
