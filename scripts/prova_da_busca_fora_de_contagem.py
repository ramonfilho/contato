"""Prova real da busca fora de Contagem (item 0.1.4, 19/12/2026): os 9 casos de scripts/gabarito_da_busca_fora_de_contagem.py contra o portal.

Entrada: um esquema do Postgres de teste já carregado com o material de Contagem (scripts/prova_da_base_de_leitura.py --etapa carregar --manter),
o gabarito (escrito antes) e a rede do portal nacional. O texto dos arquivos baixados é lido por scripts/texto_do_portal.py (pdftotext e OCR
do Mac, com a medida de legibilidade que recusa texto ilegível), que é de outro ramo: o caminho vem de --texto-do-portal.
O que acontece: para cada caso roda contato.busca_fora_de_contagem.buscar com um pedido por vez e pausa de 3 s, e compara o resultado com
o `esperado` do gabarito. Para no primeiro bloqueio do portal. Nada é gravado fora do esquema de teste.
Saída: o relatório por caso no terminal, com o número de pedidos ao portal e o que foi gravado.

Uso: ~/.venvs/contato/bin/python scripts/prova_da_busca_fora_de_contagem.py --esquema NOME [--texto-do-portal CAMINHO] [--so N]

Prova no ar (depois da publicação): ~/.venvs/contato/bin/python scripts/prova_da_busca_fora_de_contagem.py --no-ar --usuario-id ID --so 1
e de novo com --so 7. As operações (base_de_leitura.buscar e compra_de_fora.*) vão pela função carga-mapa-compras-banco, com o perfil
`agentes` da AWS, e a busca roda aqui no Mac, fora da rede privada. A compra baixada fica gravada no banco do ar com origem busca_fora.

Caso 8, ressalva do coordenador (19/12/2026): conta como acerto, porque a compra achada é transporte de alunos para programa pedagógico, vizinha da rota diária de transporte escolar, mesmo sem a palavra "escolar" no objeto.
"""
from __future__ import annotations

import argparse
import importlib.util
import sys
import tempfile
import time
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import gabarito_da_busca_fora_de_contagem as gabarito  # noqa: E402

from contato import busca_fora_de_contagem as busca  # noqa: E402
from contato import db  # noqa: E402
from contato import documentos_da_compra_leitor as leitor  # noqa: E402
from contato.lambdas import compras_banco  # noqa: E402

URL_TESTE = "postgresql://127.0.0.1:5499/contato_teste"


def carregar_texto_do_portal(caminho: Path | None):
    candidatos = [caminho] if caminho else [Path(__file__).resolve().parent / "texto_do_portal.py"]
    for c in candidatos:
        if c and c.exists():
            especificacao = importlib.util.spec_from_file_location("texto_do_portal", c)
            modulo = importlib.util.module_from_spec(especificacao)
            especificacao.loader.exec_module(modulo)
            return modulo
    sys.exit("scripts/texto_do_portal.py nao encontrado: passe --texto-do-portal com o caminho do arquivo do ramo carga-texto-do-portal")


def contexto_real(con, texto_do_portal) -> busca.Contexto:
    def ler(corpo: bytes) -> str:
        with tempfile.TemporaryDirectory() as pasta:
            arquivo = Path(pasta) / "arquivo"
            arquivo.write_bytes(corpo)
            return texto_do_portal.texto_do_arquivo(arquivo)[0]

    return busca.Contexto(banco=lambda op, args: compras_banco.executar(con, op, args), baixar=leitor.buscar_do_portal,
                          ritmo=leitor.Ritmo(time.sleep, time.monotonic), ler_texto=ler,
                          aceita_texto=lambda t: bool(t.strip()) and not texto_do_portal.medida(t)["ilegivel"])


def banco_no_ar(perfil: str):
    """As operações do banco pela função da nuvem (mesmo caminho de scripts/texto_do_portal.py envia): o payload é {"op": ..., **argumentos}."""
    import json
    import subprocess

    def chamar(op: str, args: dict):
        with tempfile.TemporaryDirectory() as tmp:
            entrada, saida = Path(tmp) / "in.json", Path(tmp) / "out.json"
            entrada.write_text(json.dumps({"op": op, **args}))
            subprocess.run(["aws", "lambda", "invoke", "--profile", perfil, "--region", "us-east-1", "--function-name", "carga-mapa-compras-banco",
                            "--cli-binary-format", "raw-in-base64-out", "--cli-read-timeout", "120", "--payload", f"fileb://{entrada}", str(saida)],
                           check=True, capture_output=True)
            resposta = json.loads(saida.read_text())
        if not resposta.get("ok"):
            raise RuntimeError(f"{op}: {resposta.get('erro')}")
        return resposta["resultado"]

    return chamar


def confere_no_ar(caso: dict, r: dict) -> list[str]:
    """O que se vê só pela resposta (sem ler o banco): a busca rodou, achou no grupo certo, e o material de fora vem separado, com origem."""
    e, erros = caso["esperado"], []
    if not r["busca_fora"]["rodou"]:
        return [f"a busca fora nao rodou: {r['busca_fora']['aviso']}"]
    if "contagem_tem_parecida" in e and r["sinal"]["contagem_tem_compra_parecida"] != e["contagem_tem_parecida"]:
        erros.append(f"sinal de Contagem {r['sinal']['contagem_tem_compra_parecida']}, esperado {e['contagem_tem_parecida']}")
    # O grupo municipal tem duas etapas (Minas e Brasil) com o mesmo nome: vale a que achou, e sem achado a última que rodou.
    nome = "federal" if e.get("federal") else "municipal"
    do_grupo = [g for g in r["busca_fora"]["grupos"] if g["grupo"] == nome]
    grupo = next((g for g in do_grupo if g["achou"]), do_grupo[-1] if do_grupo else None)
    if grupo is None or not grupo["achou"]:
        return erros + ["a busca nao achou compra com o documento pedido"]
    esfera = e.get("esfera", "municipal")
    fora = [c for c in r["outra_esfera"]["compras_parecidas"] if c["chave_compra"] == grupo["chave_compra"]]
    if not fora or fora[0]["origem"] != "busca_fora" or fora[0]["esfera"] != esfera:
        erros.append(f"a compra achada nao vem em outra_esfera com origem busca_fora e esfera {esfera}")
    if not any(t["origem"] == "busca_fora" and t["tipo_da_parte"] == caso["tipo"] for t in r["outra_esfera"]["trechos"]):
        erros.append("nenhum trecho do tipo pedido vindo de fora")
    if any(c["origem"] != "contagem" for c in r["compras_parecidas"]):
        erros.append("material de fora misturado na lista de Contagem")
    return erros


def dobra(t: str) -> str:
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()


def confere(caso: dict, r: dict, con) -> list[str]:
    e, erros = caso["esperado"], []
    grupos = {g["grupo"]: g for g in r["busca_fora"]["grupos"]}
    if not r["busca_fora"]["rodou"]:
        return [f"a busca fora nao rodou: {r['busca_fora']['aviso']}"]
    if "contagem_tem_parecida" in e and r["sinal"]["contagem_tem_compra_parecida"] != e["contagem_tem_parecida"]:
        erros.append(f"sinal de Contagem {r['sinal']['contagem_tem_compra_parecida']}, esperado {e['contagem_tem_parecida']}")
    if "contagem_tem_documento_do_tipo" in e and r["sinal"]["tem_documento_do_tipo"] != e["contagem_tem_documento_do_tipo"]:
        erros.append("o sinal do documento do tipo difere do esperado")
    if e.get("compra_de_contagem_na_frente") and (not r["compras_parecidas"] or r["compras_parecidas"][0]["chave_compra"] != e["compra_de_contagem_na_frente"]):
        erros.append("a compra de Contagem esperada nao esta na frente")
    grupo = grupos.get("federal" if e.get("federal") else "municipal")
    if grupo is None or not grupo["achou"]:
        return erros + ["a busca nao achou compra com o documento pedido (resultado nao_achou)"]
    linha = con.execute("SELECT objeto, esfera, uf, municipio, ano_da_compra, origem FROM compra_publicada_do_orgao WHERE chave_origem = %s",
                        (grupo["chave_compra"],)).fetchone()
    if linha["esfera"] != e.get("esfera", "municipal") or linha["origem"] != "busca_fora":
        erros.append(f"esfera/origem {linha['esfera']}/{linha['origem']}")
    if (linha["ano_da_compra"] or 0) < gabarito.PRIMEIRO_ANO:
        erros.append(f"ano {linha['ano_da_compra']} antes de 2024")
    if not any(dobra(p) in dobra(linha["objeto"] or "") for p in caso["palavras_do_objeto"]):
        erros.append(f"o objeto nao fala do assunto: {linha['objeto'][:90]}")
    if e.get("uf_preferida") == "MG" and grupo["etapa"] == "MG" and linha["uf"] != "MG":
        erros.append("etapa MG com UF diferente")
    if e.get("so_do_tipo_que_falta") and {t["tipo_da_parte"] for t in r["outra_esfera"]["trechos"] if t["origem"] == "busca_fora"} - {caso["tipo"]}:
        erros.append("veio de fora um tipo que nao e o que falta")
    if e.get("contrato"):
        if "-2-" not in grupo["chave_compra"]:
            erros.append("a chave nao e de contrato (CNPJ-2-SEQ/ANO)")
        if not con.execute("SELECT 1 FROM parte_do_documento_da_compra WHERE chave_compra = %s AND tipo = 'contrato' AND separacao = 'segura'", (grupo["chave_compra"],)).fetchone():
            erros.append("nenhuma parte segura do tipo contrato")
    if any(c["origem"] != "contagem" for c in r["compras_parecidas"]):
        erros.append("material de fora misturado na lista de Contagem")
    return erros


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--esquema", default=None, help="o esquema de teste carregado (obrigatório sem --no-ar)")
    ap.add_argument("--texto-do-portal", type=Path, default=None)
    ap.add_argument("--so", type=int, default=None, help="roda só o caso de número N (1 a 9)")
    ap.add_argument("--teto", type=int, default=None, help="MAXIMO_DE_COMPRAS_TENTADAS desta rodada (padrão: o do código)")
    ap.add_argument("--limpar-fora", action="store_true", help="antes de cada caso apaga a compra de fora que as rodadas anteriores guardaram (esquema de teste), para medir o tempo da busca inteira")
    ap.add_argument("--no-ar", action="store_true", help="roda contra o banco do ar pela função da nuvem (só depois da publicação)")
    ap.add_argument("--usuario-id", type=int, default=None, help="com --no-ar: o id de um usuario do cadastro do ar")
    ap.add_argument("--perfil", default="agentes", help="com --no-ar: o perfil da AWS")
    ap.add_argument("--diagnostico", action="store_true", help="mostra, de cada compra tentada, os arquivos e as partes que ficaram")
    a = ap.parse_args()
    texto = carregar_texto_do_portal(a.texto_do_portal)
    if a.teto:
        busca.MAXIMO_DE_COMPRAS_TENTADAS = a.teto
    if not a.no_ar and not a.esquema:
        sys.exit("pede --esquema (ou --no-ar com --usuario-id)")
    if a.no_ar:
        if not a.usuario_id:
            sys.exit("--no-ar pede --usuario-id")
        banco = banco_no_ar(a.perfil)
        for n, caso in enumerate(gabarito.CASOS, 1):
            if a.so and n != a.so:
                continue
            ctx = contexto_real(None, texto)
            ctx.banco = banco
            inicio = time.time()
            r = busca.buscar(ctx, a.usuario_id, tipo=caso["tipo"], objeto=caso["objeto"], limite=6,
                             incluir_federal=bool(caso["esperado"].get("federal")), incluir_municipal=not caso["esperado"].get("federal"))
            erros = confere_no_ar(caso, r)
            print(f"{n}- {caso['nome']}  [{'ACERTOU' if not erros else 'DIFERENTE'}]  ({time.time() - inicio:.0f} s, {ctx.pedidos} pedidos)")
            for g in r["busca_fora"]["grupos"]:
                print(f"   {g['grupo']}/{g['etapa']}: achou={g['achou']} compra={g['chave_compra']} tentadas={len(g['tentadas'])}")
            for e in erros:
                print(f"   DIFERENTE: {e}")
        return
    con = db.conectar("compras", f"{URL_TESTE}?options=-c%20search_path%3D{a.esquema}", pasta_migracoes=compras_banco.PASTA)
    usuario = con.execute("SELECT id FROM usuario WHERE email = 'central@prova.invalid'").fetchone()["id"]
    for n, caso in enumerate(gabarito.CASOS, 1):
        if a.so and n != a.so:
            continue
        if a.limpar_fora:
            fora = "(SELECT chave_origem FROM compra_publicada_do_orgao WHERE origem = 'busca_fora')"
            for tabela in ("parte_do_documento_da_compra", "texto_do_documento_da_compra", "documento_da_compra", "leitura_de_documentos_da_compra"):
                con.execute(f"DELETE FROM {tabela} WHERE chave_compra IN {fora}")
            con.execute("DELETE FROM compra_publicada_do_orgao WHERE origem = 'busca_fora'")
        ctx = contexto_real(con, texto)
        inicio = time.time()
        federal = bool(caso["esperado"].get("federal"))
        r = busca.buscar(ctx, usuario, tipo=caso["tipo"], objeto=caso["objeto"], limite=6, incluir_federal=federal, incluir_municipal=not federal)
        erros = confere(caso, r, con)
        print(f"\n{n}- {caso['nome']}  [{'ACERTOU' if not erros else 'DIFERENTE'}]  ({time.time() - inicio:.0f} s, {ctx.pedidos} pedidos)")
        print(f"   sinal: tem parecida={r['sinal']['contagem_tem_compra_parecida']} mais parecida={r['sinal']['semelhanca_da_mais_parecida']} tem doc do tipo={r['sinal']['tem_documento_do_tipo']}")
        for g in r["busca_fora"]["grupos"]:
            print(f"   {g['grupo']}/{g['etapa']}: achou={g['achou']} compra={g['chave_compra']} guardada={g['ja_guardada']} tentadas={len(g['tentadas'])} palavras={g['palavras_usadas']}")
            if g["chave_compra"]:
                c = con.execute("SELECT orgao, municipio, uf, esfera, ano_da_compra, left(objeto, 110) AS objeto FROM compra_publicada_do_orgao WHERE chave_origem = %s", (g["chave_compra"],)).fetchone()
                print(f"      {c['orgao']} | {c['municipio']}/{c['uf']} | {c['esfera']} | {c['ano_da_compra']} | {c['objeto']}")
        for t in [t for t in r["outra_esfera"]["trechos"] if t["origem"] == "busca_fora"][:2]:
            print(f"      trecho {t['tipo_da_parte']} p.{t['pagina']}: {t['texto'][:100]!r}")
        if a.diagnostico:
            for g in r["busca_fora"]["grupos"]:
                for chave in g["tentadas"]:
                    docs = con.execute("SELECT sequencial_documento, tipo_nome, titulo FROM documento_da_compra WHERE chave_compra = %s", (chave,)).fetchall()
                    ps = con.execute("SELECT tipo, separacao, motivo, pagina_inicial, pagina_final FROM parte_do_documento_da_compra WHERE chave_compra = %s ORDER BY ordem", (chave,)).fetchall()
                    print(f"      tentada {chave}: {len(docs)} arquivo(s) lidos {[d['tipo_nome'] for d in docs]}, partes {[(p['tipo'], p['separacao'], p['pagina_inicial'], p['pagina_final']) for p in ps]}")
        print(f"   TEMPO {time.time() - inicio:.1f} s")
        for e in erros:
            print(f"   DIFERENTE: {e}")
        if not r["busca_fora"]["rodou"]:
            print("   parou: o portal falhou, nenhum caso seguinte roda")
            break
    con.close()


if __name__ == "__main__":
    main()
