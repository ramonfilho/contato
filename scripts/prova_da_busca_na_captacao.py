"""Prova da busca de compra parecida dentro do banco da captação (item 0.1.12): o tempo nos 9 casos do gabarito da busca de fora e em mais 30
pedidos, numa base de teste com o volume da publicacao, o tempo e o espaço das migrações 0028 (o índice de palavras do objeto) e 0029 (as
palavras guardadas numa tabela ao lado, na ordem da data), e quanto a escrita do dia fica mais lenta com os gatilhos da 0029 (20/12/2026).

O que é medido e o que é montado:
- MEDIDO: o tempo de cada etapa dentro de compra_parecida_na_captacao.buscar (campo tempos_ms da resposta), o tempo de cada migração a partir
  da 0028 (com os índices concorrentes, sobre a base já carregada), o tamanho do que cada uma cria (pg_total_relation_size), e o tempo de
  gravar lotes de publicações pela mesma função da carga do dia (publicacao.gravar_com_marca) com os gatilhos da 0029 ligados e desligados,
  tudo no Postgres local de teste (scripts/postgres_teste.sh iniciar), num esquema novo que some no fim.
- COMPARADO (com --antes): o arquivo da busca de uma versão anterior (por exemplo o do PR 231, tirado com git show) roda intercalado com o
  atual, pedido a pedido, na mesma base, e a prova confere que as compras, a ordem, os pesos, as palavras que decidem e o número de
  candidatas saem iguais. A versão anterior roda com o teto de --teto-antes-ms (padrão 180 s), para o pedido que no ar pararia em 8 s
  também ter resultado para comparar.
- MONTADO: a base. O banco da captação do ar não é copiado. A tabela sintética tem --linhas linhas (padrão 3.390.000, as 3,39 milhões do
  ar em 20/12/2026) com a mistura de fonte, etapa, esfera e UF da amostra real e as palavras sorteadas na frequência das palavras da amostra
  real (a amostra são objetos de publicações reais lidos no ar, só leitura, pelo perfil agentes). Mais as linhas da amostra, tal como vieram,
  e as linhas reais das duas compras do gabarito que o verificador achou no ar (chafariz de Jataí e vigilância da UFMT). Palavras sorteadas
  não têm o agrupamento que o texto real tem (palavras raras que aparecem juntas), então o tempo da consulta é uma boa medida, e o que a
  consulta acha em objeto de verdade só se confere no ar, depois da migração.
Uso: ~/.venvs/contato/bin/python scripts/prova_da_busca_na_captacao.py [--amostra amostra.jsonl] [--linhas N] [--repeticoes 3]
     [--sem-nuvem] [--antes arquivo_da_busca_de_antes.py]
Sem --amostra, lê 12.000 objetos no ar (24 chamadas de leitura, perfil agentes, função contato-venda-banco, operação consulta.ler).
Com --sem-nuvem, nada vai ao ar: a amostra tem de vir em --amostra, e as duas compras reais do gabarito ficam de fora da base.
"""
from __future__ import annotations

import argparse
import datetime as dt
import importlib.util
import json
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import psycopg  # noqa: E402

import gabarito_da_busca_fora_de_contagem as gabarito  # noqa: E402

from contato import compra_parecida_na_captacao as busca  # noqa: E402
from contato import db, publicacao  # noqa: E402

URL_TESTE = "postgresql://127.0.0.1:5499/contato_teste"
FUNCAO, REGIAO = "contato-venda-banco", "us-east-1"
COMPRAS_DO_GABARITO = ("33004540000100-1-000126/2026", "01165729000180-1-000397/2026")
HORA = "2026-12-20T10:00:00-03:00"
MEDIA_DE_PALAVRAS = (6, 26)
# Os 30 pedidos a mais da prova de resultado igual (20/12/2026): compras comuns de prefeitura, pedidos de palavras muito comuns (que passam
# do teto de 6.000 candidatas), um com endereço de site, um com hífen, um com número de rua, e os três parâmetros fora do padrão.
PEDIDOS_A_MAIS: tuple[dict, ...] = (
    {"objeto": "Aquisição de medicamentos para a farmácia básica municipal"},
    {"objeto": "Contratação de empresa para fornecimento de merenda escolar"},
    {"objeto": "Locação de veículos com motorista para a secretaria de saúde", "limite": 20},
    {"objeto": "Aquisição de pneus, câmaras de ar e protetores para a frota municipal"},
    {"objeto": "Serviços de manutenção preventiva e corretiva de elevadores"},
    {"objeto": "AQUISIÇÃO DE MATERIAL DE EXPEDIENTE E PAPELARIA"},
    {"objeto": "Contratação de show artístico para a festa do padroeiro"},
    {"objeto": "Fornecimento de oxigênio medicinal em cilindros"},
    {"objeto": "Coleta, transporte e destinação final de resíduos sólidos urbanos", "primeiro_ano": 2022},
    {"objeto": "Pavimentação asfáltica em CBUQ de vias urbanas"},
    {"objeto": "Aquisição de uniformes escolares e kits de material escolar para os alunos da rede municipal de ensino"},
    {"objeto": "Recapagem de pneus"},
    {"objeto": "Serviços de dedetização, desratização e descupinização"},
    {"objeto": "Aquisição de cestas básicas para famílias em situação de vulnerabilidade social", "primeiro_ano": 2025},
    {"objeto": "Contratação de empresa especializada em engenharia para elaboração de projetos de drenagem pluvial"},
    {"objeto": "Aquisição de gêneros alimentícios da agricultura familiar para o PNAE"},
    {"objeto": "Serviço de telefonia móvel e internet 4G"},
    {"objeto": "Manutenção de ar-condicionado split e instalação de novos aparelhos"},
    {"objeto": "Aquisição de equipamentos de informática conforme especificações disponíveis em www.prefeitura.mg.gov.br"},
    {"objeto": "Reforma da escola municipal situada na Rua das Flores, 123, bairro Centro"},
    {"objeto": "Locação de impressoras multifuncionais com fornecimento de toner", "limite": 1},
    {"objeto": "Aquisição de combustível gasolina comum e óleo diesel S10"},
    {"objeto": "Serviços de lavanderia hospitalar"},
    {"objeto": "Contratação de seguro veicular para a frota"},
    {"objeto": "Aquisição de mobiliário escolar: carteiras, cadeiras e mesas"},
    {"objeto": "Prestação de serviços de vigilância armada e desarmada nas unidades de saúde"},
    {"objeto": "Aquisição de câmeras de videomonitoramento e sistema de reconhecimento facial"},
    {"objeto": "Serviço de buffet para eventos institucionais", "primeiro_ano": 2023},
    {"objeto": "Aquisição de ambulância tipo UTI móvel"},
    {"objeto": "Hospedagem de sistemas em nuvem e licenças de software de gestão pública"},
)
GATILHOS_DA_0029 = ("palavras_da_publicacao_ao_inserir_ou_apagar", "palavras_da_publicacao_ao_mudar", "palavras_da_publicacao_ao_esvaziar")


def ler_no_ar(sql: str, perfil: str) -> list[list]:
    carga = json.dumps({"op": "consulta.ler", "sql": sql})
    r = subprocess.run(["aws", "lambda", "invoke", "--profile", perfil, "--region", REGIAO, "--function-name", FUNCAO, "--cli-binary-format",
                        "raw-in-base64-out", "--cli-read-timeout", "30", "--payload", carga, "/dev/stdout"], capture_output=True, text=True, check=False)
    inicio = r.stdout.find('{"ok"')
    resposta = json.JSONDecoder().raw_decode(r.stdout[inicio:])[0] if inicio >= 0 else {}
    if resposta.get("ok") is not True:
        raise SystemExit(f"a leitura no ar falhou: {str(resposta)[:200]}")
    return resposta["resultado"]["linhas"]


def amostra_do_ar(perfil: str) -> list[list]:
    linhas = []
    for _ in range(24):
        linhas += ler_no_ar("SELECT fonte, etapa, esfera, uf, objeto FROM publicacao TABLESAMPLE SYSTEM (0.03) WHERE objeto IS NOT NULL LIMIT 500", perfil)
    return linhas


def compras_do_gabarito_no_ar(perfil: str) -> list[list]:
    colunas = ("fonte, etapa, chave_origem, chave_compra, cnpj_orgao, orgao, esfera, uf, municipio, objeto, valor_estimado, valor_final, "
               "publicada_em, assinada_em, situacao")
    achadas = ler_no_ar(f"SELECT {colunas} FROM publicacao WHERE fonte = 'pncp' AND chave_origem IN ({', '.join(repr(c) for c in COMPRAS_DO_GABARITO)})", perfil)
    achadas += ler_no_ar(f"SELECT {colunas} FROM publicacao WHERE cnpj_orgao IN ('01165729000180') AND chave_compra IN ({', '.join(repr(c) for c in COMPRAS_DO_GABARITO)})", perfil)
    return achadas


def montar_a_base(con: db.Conexao, amostra: list[list], reais: list[list], linhas: int) -> None:
    """A tabela sintética: mistura e palavras da amostra, mais a amostra e as linhas reais do gabarito."""
    palavras = [p for l in amostra for p in re.findall(r"[^\W\d_]{3,}", l[4].lower())]
    sorteio = random.Random(20122026)
    tipos = [(f, e, es, uf) for f, e, es, uf, _ in amostra]
    inicio = time.time()
    with con.cursor() as cur, cur.copy(
            "COPY publicacao (fonte, chave_origem, etapa, cnpj_orgao, orgao, esfera, uf, municipio, objeto, valor_estimado, valor_final, "
            "assinada_em, publicada_em, chave_compra, lido_em, atualizado_em) FROM STDIN") as copia:
        for g in range(1, linhas + 1):
            f, e, es, uf = sorteio.choice(tipos)
            quantas = sorteio.randint(*MEDIA_DE_PALAVRAS)
            dia = (dt.date(2022, 1, 1) + dt.timedelta(days=sorteio.randrange(1800))).isoformat()
            cnpj = f"{g % 99999999:014d}"
            copia.write_row((f, f"sint-{g}", e, cnpj, f"Orgao {g % 5000}", es, uf, f"Cidade {g % 3000}", " ".join(sorteio.choices(palavras, k=quantas)),
                             1000 + g % 100000, 900 + g % 90000, dia if e == "contrato" else None,
                             None if (e == "contrato" and f == "tce_mg") else f"{dia}T10:00:00-03:00",
                             f"{cnpj}-1-{g % 9000}/2025" if (f == "pncp" and e == "contrato") else None, HORA, HORA))
    print(f"linhas sintéticas: {linhas} em {time.time() - inicio:.0f} s", flush=True)
    for n, (f, e, es, uf, objeto) in enumerate(amostra):
        con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, esfera, uf, objeto, publicada_em, lido_em, atualizado_em) VALUES "
                    "(%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                    (f, f"real-{n}", e, es, uf, objeto, "2025-06-01T10:00:00-03:00" if f != "tce_mg" else None, HORA, HORA))
    for l in reais:
        (fonte, etapa, chave, chave_compra, cnpj, orgao, esfera, uf, municipio, objeto, v_est, v_fin, pub, ass, sit) = l
        con.execute("INSERT INTO publicacao (fonte, chave_origem, etapa, chave_compra, cnpj_orgao, orgao, esfera, uf, municipio, objeto, valor_estimado, "
                    "valor_final, publicada_em, assinada_em, situacao, lido_em, atualizado_em) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) "
                    "ON CONFLICT DO NOTHING", (fonte, chave, etapa, chave_compra, cnpj, orgao, esfera, uf, municipio, objeto, v_est, v_fin, pub, ass, sit, HORA, HORA))
    con.execute("ANALYZE publicacao")


class _Desfaz(Exception):
    """Levantada no fim de cada medida da escrita: o bloco de db.escrever desfaz tudo, e a base volta como estava."""


def custo_da_escrita(con: db.Conexao, lotes: int = 20, tamanho: int = 500, repeticoes: int = 3) -> dict[str, dict[str, float]]:
    """Quanto a escrita do dia fica mais lenta com os gatilhos da 0029. Grava lotes de `tamanho` publicações (500, o teto de um pedido à
    Lambda banco) pela função da carga (publicacao.gravar_com_marca, sem a marca de produto) em três casos: publicações novas (o gatilho
    calcula o vetor), o reenvio sem mudança (o WHEN do gatilho não chama a função) e o objeto que mudou (o gatilho refaz o vetor). Cada caso
    roda com os gatilhos ligados e desligados (ALTER TABLE ... DISABLE TRIGGER dentro da mesma transação), intercalados, e a transação é
    desfeita no fim de cada medida. Devolve, por caso, o melhor tempo em segundos de cada lado e quanto o ligado é mais lento."""
    colunas = ", ".join(publicacao.CAMPOS)
    base = [{c: (float(linha[c]) if c in publicacao.CAMPOS_VALOR and linha[c] is not None else linha[c]) for c in publicacao.CAMPOS} for linha in con.execute(
        f"SELECT {colunas} FROM publicacao WHERE cancelada = 0 AND (esfera IN ('M', 'F') OR fonte = 'tce_mg') "
        "ORDER BY md5(chave_origem) LIMIT %s", (lotes * tamanho,)).fetchall()]
    casos = {"novas": [{**linha, "chave_origem": linha["chave_origem"] + "-nova"} for linha in base], "reenvio_sem_mudanca": base,
             "objeto_mudou": [{**linha, "objeto": (linha["objeto"] or "") + " revisado"} for linha in base]}
    resultado: dict[str, dict[str, float]] = {}
    for nome, itens in casos.items():
        melhor = {True: float("inf"), False: float("inf")}
        for _ in range(repeticoes):
            for ligado in (True, False):
                try:
                    with db.escrever(con):
                        if not ligado:
                            for gatilho in GATILHOS_DA_0029:
                                con.execute(f"ALTER TABLE publicacao DISABLE TRIGGER {gatilho}")
                        inicio = time.perf_counter()
                        for k in range(0, len(itens), tamanho):
                            publicacao.gravar_com_marca(con, itens[k:k + tamanho], marcar=False)
                        melhor[ligado] = min(melhor[ligado], time.perf_counter() - inicio)
                        raise _Desfaz
                except _Desfaz:
                    pass
        resultado[nome] = {"com_gatilho_s": round(melhor[True], 3), "sem_gatilho_s": round(melhor[False], 3),
                           "mais_lenta_pct": round((melhor[True] / melhor[False] - 1) * 100, 1)}
    return resultado


def _busca_de_antes(arquivo: Path, teto_ms: int):
    """O arquivo da busca de outra versão, carregado com outro nome. O resto do pacote (db, base_de_leitura) é o atual."""
    spec = importlib.util.spec_from_file_location("busca_de_antes", arquivo)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    modulo.TEMPO_MAXIMO_DA_CONSULTA_MS = teto_ms
    return modulo


def _o_que_compara(r: dict) -> tuple:
    return (r["compras"], r["palavras_do_pedido"], r["palavras_que_decidem"], r["candidatas_cortadas"], r["candidatas_lidas"])


def _medir(modulo, con: db.Conexao, pedido: dict, repeticoes: int) -> tuple[float, dict]:
    """O melhor tempo total de `repeticoes` buscas. Busca de mais de 2 s não repete: uma basta para saber que passou do teto."""
    melhor = None
    for _ in range(repeticoes):
        resposta = modulo.buscar(con, **pedido)
        if melhor is None or resposta["tempos_ms"]["total"] < melhor["tempos_ms"]["total"]:
            melhor = resposta
        if resposta["tempos_ms"]["total"] > 2000:
            break
    return melhor["tempos_ms"]["total"], melhor


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--amostra", type=Path, default=None)
    ap.add_argument("--linhas", type=int, default=3_390_000)
    ap.add_argument("--repeticoes", type=int, default=3)
    ap.add_argument("--perfil", default="agentes")
    ap.add_argument("--manter", action="store_true")
    ap.add_argument("--sem-nuvem", action="store_true")
    ap.add_argument("--antes", type=Path, default=None, help="o arquivo compra_parecida_na_captacao.py de outra versão, para comparar")
    ap.add_argument("--teto-antes-ms", type=int, default=180_000)
    a = ap.parse_args()
    if a.amostra and a.amostra.exists():
        amostra = [json.loads(l) for l in a.amostra.read_text().splitlines() if l.strip()]
    elif a.sem_nuvem:
        raise SystemExit("--sem-nuvem precisa de --amostra com um arquivo que exista")
    else:
        amostra = amostra_do_ar(a.perfil)
        if a.amostra:
            a.amostra.write_text("\n".join(json.dumps(l, ensure_ascii=False) for l in amostra))
    reais = [] if a.sem_nuvem else compras_do_gabarito_no_ar(a.perfil)
    print(f"amostra real: {len(amostra)} objetos. Linhas reais do gabarito: {len(reais)}", flush=True)
    antes = _busca_de_antes(a.antes, a.teto_antes_ms) if a.antes else None
    esquema = f"captacao_indice_{int(time.time())}"
    with psycopg.connect(URL_TESTE, autocommit=True) as c:
        c.execute(f"CREATE SCHEMA {esquema}")
    url = f"{URL_TESTE}?options=-c%20search_path%3D{esquema}"
    ate_a_27 = Path(tempfile.mkdtemp())
    for p in db.PASTA_MIGRACOES.glob("*.sql"):
        if int(p.name[:4]) <= 27:
            shutil.copy(p, ate_a_27 / p.name)
    con = db.conectar("venda", url, pasta_migracoes=ate_a_27)
    try:
        montar_a_base(con, amostra, reais, a.linhas)
        tabela = con.execute("SELECT pg_size_pretty(pg_table_size('publicacao')) AS t, count(*) AS n FROM publicacao").fetchone()
        print(f"publicacao: {tabela['n']} linhas, tabela {tabela['t']}", flush=True)
        # Cada migração da 0028 em diante, uma por vez, com o tempo e o tamanho do que ela cria.
        pendentes = sorted(p for p in db.PASTA_MIGRACOES.glob("*.sql") if int(p.name[:4]) >= 28)
        for arquivo in pendentes:
            shutil.copy(arquivo, ate_a_27 / arquivo.name)
            t = time.time()
            aplicadas = db.migrar(con, ate_a_27)
            print(f"migração {aplicadas} ({arquivo.stem}) em {time.time() - t:.0f} s", flush=True)
        for nome in ("idx_publicacao_palavras_do_objeto", "palavras_da_publicacao", "palavras_da_publicacao_pkey",
                     "idx_palavras_da_publicacao_vetor", "idx_palavras_da_publicacao_data"):
            tamanho = con.execute("SELECT pg_total_relation_size(to_regclass(%s)) AS b", (nome,)).fetchone()["b"]
            if tamanho is not None:
                print(f"  {nome}: {tamanho / 1e6:.0f} MB ({tamanho / tabela['n']:.1f} bytes por linha da publicacao)", flush=True)
        pedidos = [(f"caso {n} ({c['nome'][:40]})", {"objeto": c["objeto"]}) for n, c in enumerate(gabarito.CASOS, start=1)]
        pedidos += [(f"pedido a mais {n}", pedido) for n, pedido in enumerate(PEDIDOS_A_MAIS, start=1)]
        do_gabarito, iguais = [], 0
        for numero, (nome, pedido) in enumerate(pedidos, start=1):
            if antes is not None:
                tempo_antes, resposta_antes = _medir(antes, con, pedido, a.repeticoes)
            tempo, melhor = _medir(busca, con, pedido, a.repeticoes)
            if numero <= len(gabarito.CASOS):
                do_gabarito.append(tempo)
            por_grupo = {g: [c for c in melhor["compras"] if c["grupo"] == g] for g in busca.GRUPOS}
            linha = (f"{nome}: {melhor['tempos_ms']} candidatas {melhor['candidatas_lidas']}, cortada {melhor['candidatas_cortadas']}, "
                     f"achadas { {g: len(l) for g, l in por_grupo.items()} }")
            if antes is not None:
                igual = _o_que_compara(resposta_antes) == _o_que_compara(melhor)
                iguais += igual
                linha += f". Antes {tempo_antes:.0f} ms, resultado {'igual' if igual else 'DIFERENTE'}"
            print(linha, flush=True)
        print(f"total dos 9 casos do gabarito (ms): mediana {statistics.median(do_gabarito):.0f}, pior {max(do_gabarito):.0f}. Teto: 500 ms")
        if antes is not None:
            print(f"resultado igual ao de antes em {iguais} de {len(pedidos)} pedidos")
        for caso, medida in custo_da_escrita(con).items():
            print(f"escrita do dia, {caso}: {medida}", flush=True)
        for chave in (COMPRAS_DO_GABARITO if reais else ()):
            print("a compra do gabarito", chave, "foi achada pelo caso", [
                n for n, caso in enumerate(gabarito.CASOS, start=1)
                if any((c["baixar"] or {}).get("compra", {}) and c["baixar"]["compra"]["chave"] == chave for c in busca.buscar(con, objeto=caso["objeto"])["compras"])])
    finally:
        con.close()
        if not a.manter:
            with psycopg.connect(URL_TESTE, autocommit=True) as c:
                c.execute(f"DROP SCHEMA {esquema} CASCADE")
        else:
            print("esquema mantido:", esquema)


if __name__ == "__main__":
    main()
