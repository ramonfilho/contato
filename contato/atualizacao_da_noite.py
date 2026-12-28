"""A atualização das fontes dentro da leitura da noite: os decretos de Contagem (item 0.1.7) e as decisões dos tribunais (item 0.1.11).

Por que existe: as Decisões 97 e 98 do Ramon (22/12/2026, perto das 15h): "Decisão 97 roda dentro da leitura da meia-noite e meia." e
"Decisão 98, também dentro da leitura da meia-noite e meia." O leitor da noite (contato/leitor_da_noite.py) chama esta etapa primeiro,
antes dos arquivos das compras, com um teto de tempo dela (TEMPO_S).
Quem usa o que produz: o texto das normas por artigo no banco (operação normas.gravar, item 0.1.6) e as decisões dos tribunais no banco
(operação decisoes.gravar, item 0.1.8). O aviso sai pelo código de saída 3 do leitor da noite, que o alarme da tarefa parada com erro
(carga_mapa/terraform/alerta.tf) manda por e-mail.

Entrada: o estado no S3 (s3://<balde>/atualizacao_das_fontes/estado.tar.gz), a função do banco do piloto e as variáveis do contêiner:
- ATUALIZACAO_DAS_FONTES_LIGADA=1 liga a etapa (desligada, o leitor da noite nem chama esta peça).
- ATUALIZACAO_BALDE: o nome do balde do estado.
- LEITOR_DA_NOITE_DECRETOS_AGORA=1: o botão dos decretos (o disparo à mão com o campo decretos), que varre sem esperar os 30 dias.
- CLASSIFICACAO_DAS_DECISOES: desligada, regra ou regra_e_par (contato/classificador_das_decisoes.py, Decisões 101 e 120).
- AVISO_DE_NORMA_DE_FORA=1: a norma citada fora da base que não é decreto de Contagem também avisa, uma vez só (Decisão 214, ligada).
- DIARIO_DO_TCE_MG_BLOQUEADO_SEM_ALARME=1: a recusa do diário do TCE-MG (403, 429 ou captcha) vai para a nota do relatório em vez do
  aviso, e a noite não sai com o código 3 por causa dela. O diário recusou a nuvem dos Estados Unidos com HTTP 403 na prova de
  22/12/2026, e a Decisão 113 do Ramon (22/12/2026, às 16:33:11: "Sim, pode testar SP.") aprovou testar a região de São Paulo e tirar o
  e-mail de alarme dessa leitura até ela funcionar. A falha do diário que não é recusa (extrator, rede), a do TCU, a dos decretos e a
  da gravação continuam no aviso. O pedido de cada noite continua, então a leitura volta sozinha no dia em que o diário aceitar.
  Enquanto o diário recusar, a noite na nuvem também pede uma vez cada um dos outros endereços oficiais do TCE-MG
  (contato/decisoes_doc_tce_mg.sonda_enderecos: etce, dadosabertos, tcjuris, www e mapjuris) e põe o código de resposta de cada um
  na nota e em decisoes.tce_mg.outros_enderecos. O Ramon descartou a leitura pelo Mac (22/12/2026, às 17:25:32: "Não. Solução online
  é o desejado aqui."), e a sonda mede qual endereço aceita a nuvem. Ela só lê a página inicial e nunca muda o aviso.
- DIARIO_DO_TCE_MG_POR_SAO_PAULO: o ARN da função que repassa cada pedido ao diário a partir de São Paulo (contato/repasse_do_diario.py,
  Decisão 174, 23/12/2026: "174: sim"). Vazia, o pedido sai direto do contêiner. Com ela no ar, a chave do item anterior nasce desligada, e a
  recusa volta ao aviso e ao e-mail.
O que acontece, nesta ordem:
1- estado: baixa o pacote do S3 para uma pasta temporária. Na primeira vez (o objeto não existe) a pasta nasce da semente que vai na
   imagem: contato/dados/base_dos_decretos (a Lei 14.133, os 34 decretos de Contagem e o normas_por_artigo.jsonl do item 0.1.6) e
   contato/dados/atualizacao_das_decisoes (as leituras de modelo (Sonnet 5.5) e os processos com ementa da rodada de 22/12/2026). Nas outras noites,
   o decreto que a semente tem e o estado não tem é copiado para o estado (semente_nova no relatório), e a varredura o grava.
2- decretos (contato/normas_atualizacao.varrer): roda quando nunca rodou, quando a última varredura tem 30 dias ou mais (a cadência da
   entrada 1069 do registro de decisões) ou quando o botão pediu. Os registros por artigo das normas que mudaram vão ao banco inteiros,
   em lotes de até 200 linhas que nunca partem um artigo (a gravação classifica as versões de um artigo dentro do lote). Depois, a
   operação normas.releitura recebe as normas que a varredura leu no portal (o dia vira conferida_em no catálogo, Decisão 105: "Cento e
   cinco, reler tudo.") e as normas citadas e fora da base com quem cita (Decisão 106), que ficam no banco como citadas e não guardadas.
   De 29/12 a 31/01, uma vez por semana, lê também a página da Lei 14.133 na Câmara e avisa quando o decreto anual dos valores chega
   (contato/valores_da_lei.py, Decisão 152). A leitura mora nesta etapa e não tem agendamento próprio.
2.1- leis (contato/leis_conferencia.py, Decisão 335, 27/12/2026): lê nos portais oficiais as normas com 7 dias ou mais sem conferência e grava o que mudou. O
   artigo que mudou sai no aviso com as frases do redator que dependem dele. Mora nesta etapa e não tem agendamento próprio. Logo depois,
   contato/leis_do_pacote.py grava as obrigações que o pacote traz lidas, só dos artigos com o mesmo texto e que o banco ainda não tem.
3- decisões: pede ao banco as chaves guardadas (decisoes.chaves) e roda o diário do TCE-MG (a janela vai da última decisão guardada, ou
   do último dia lido, menos 7 dias, até hoje) e o CSV do informativo do TCU (só quando o ETag mudou). Só a decisão de chave nova entra.
   As novas passam pelo classificador das decisões e vão ao banco em lotes de até 200 linhas. A edição cujo PDF não veio (maior que o limite
   da função de São Paulo, falha de rede ou falta de tempo) sai no aviso com o número e o motivo, e nada dela é gravado. O número
   dela fica no lido_ate.json, e ela é pedida de novo toda noite, mesmo fora da janela e sem limite de noites, até ser lida.
   A busca e a edição que o diário recusa e a página de norma que o portal recusa ganham a marca da regra comum (25/12/2026,
   carga_mapa/recusa_do_portal.py), que fica no banco (contato/recusas_no_banco.py). Na noite seguinte o item recusado é o último, e na segunda
   recusa ele vai para a lista visível, sai no aviso uma vez, e os outros são lidos. Antes disso toda noite parava no mesmo item.
4- o estado volta ao S3. A parte cuja gravação no banco falhou volta ao que era antes, para a próxima noite tentar de novo.
Saída: o relatório (dict) com decretos, decisoes, aviso (lista de textos), nota (o que não pede alarme) e segundos. Nenhuma senha ou chave entra nele.
Robô honesto: os leitores de cada portal fazem uma requisição por vez, com 3 s entre elas, TLS ligado, e param na primeira recusa.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import os
import shutil
import tarfile
import tempfile
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from carga_mapa import recusa_do_portal, rodada
from contato import classificador_das_decisoes as classificador
from contato.respostas_guardadas import PelaFuncaoDoBanco
from contato import decisoes_atualizacao as da
from contato import decisoes_doc_tce_mg as doc
from contato import normas_atualizacao as na
from contato import leis_conferencia, leis_do_pacote, leis_fontes, normas_corte, recusas_no_banco, repasse_do_diario, valores_da_lei

CHAVE_LIGADA = "ATUALIZACAO_DAS_FONTES_LIGADA"
CHAVE_BALDE = "ATUALIZACAO_BALDE"
CHAVE_DECRETOS_AGORA = "LEITOR_DA_NOITE_DECRETOS_AGORA"
CHAVE_CLASSIFICACAO = "CLASSIFICACAO_DAS_DECISOES"
CHAVE_AVISO_DE_FORA = "AVISO_DE_NORMA_DE_FORA"
CHAVE_DIARIO_SEM_ALARME = "DIARIO_DO_TCE_MG_BLOQUEADO_SEM_ALARME"
OBJETO_DO_ESTADO = "atualizacao_das_fontes/estado.tar.gz"
DIAS_DOS_DECRETOS = 30            # entrada 1069 do registro: "pode ser a cada 30 dias, com um botão"
RESERVA_DAS_DECISOES_S = 300.0     # o que a conferência das leis deixa para as decisões dos tribunais
TEMPO_S = 900.0                   # 15 minutos: a varredura dos decretos leva uns 3 e o diário de uma semana uns 2
TETO_DE_DECISOES_DO_PAR = 50      # por noite, só com a classificação em regra_e_par (duas chamadas por decisão)
LOTE = 200                        # o máximo de linhas que normas.gravar e decisoes.gravar aceitam por chamada
LOTE_DA_RELEITURA = 500           # o máximo de normas de cada lista que normas.releitura aceita por chamada (migração 0042)
SEMENTE = Path(__file__).resolve().parent / "dados"
SEMENTE_DOS_DECRETOS = SEMENTE / "base_dos_decretos"
SEMENTE_DAS_DECISOES = SEMENTE / "atualizacao_das_decisoes"
PASTA_DOS_DECRETOS = "decretos"
PASTA_DAS_DECISOES = "decisoes"
PASTA_DO_DIARIO = "tce_mg"        # dentro de decisoes/: o processos_com_ementa.json fica, o pdf/ e o txt/ da noite não sobem
ARQUIVO_DO_LIDO_ATE = "lido_ate.json"
EDICOES_QUE_FALTARAM = "tce_mg_edicoes_que_faltaram"      # no lido_ate.json: edição -> data (dd/mm/aaaa)
BUSCA_QUE_FALTA_DESDE = "busca_que_falta_desde"          # em lido_ate.json: o começo do período da primeira noite em que uma busca do diário não veio
ARQUIVO_DO_ETAG = "tcu_estado.json"
LEITURAS_DO_TCE_MG = "leituras_tce_mg.jsonl"
LEITURAS_DO_TCU = "tcu_leituras.jsonl"
Pedir = Callable[[str, dict], Any]


def ligada(ambiente: Mapping[str, str]) -> bool:
    return ambiente.get(CHAVE_LIGADA) == "1"


# ---------------------------------------------------------------------------------------------------------------------------------
# O estado no S3
# ---------------------------------------------------------------------------------------------------------------------------------
def _nao_existe(erro: Exception) -> bool:
    codigo = str(((getattr(erro, "response", None) or {}).get("Error") or {}).get("Code", ""))
    return codigo in ("NoSuchKey", "404", "NotFound")


def baixa_estado(s3, balde: str, pasta: Path) -> bool:
    """Abre o pacote do estado na pasta. Devolve False quando o objeto não existe (a primeira noite)."""
    try:
        corpo = s3.get_object(Bucket=balde, Key=OBJETO_DO_ESTADO)["Body"].read()
    except Exception as erro:  # o boto3 levanta ClientError, e só o "não existe" vira primeira noite
        if _nao_existe(erro):
            return False
        raise
    with tarfile.open(fileobj=io.BytesIO(corpo), mode="r:gz") as pacote:
        pacote.extractall(pasta, filter="data")
    return True


def semeia(pasta: Path) -> None:
    """A primeira noite: a pasta do estado nasce da semente que vai na imagem."""
    shutil.copytree(SEMENTE_DOS_DECRETOS, pasta / PASTA_DOS_DECRETOS, dirs_exist_ok=True)
    shutil.copytree(SEMENTE_DAS_DECISOES, pasta / PASTA_DAS_DECISOES, dirs_exist_ok=True)


def _semeia_as_federais(base: Path) -> list[str]:
    """As normas federais (leis_federais/, Decisão 106, 23/12/2026) que a semente tem e o estado não, com a cópia de referência da Lei
    14.133 na Câmara. A cópia de referência só vai junto com a página dela, porque o corte compara uma com a outra."""
    copiados = []
    for p in normas_corte.arquivos_federais(SEMENTE_DOS_DECRETOS):
        destino = base / normas_corte.PASTA_FEDERAL / p.name
        if destino.exists():
            continue
        destino.parent.mkdir(exist_ok=True)
        shutil.copy2(p, destino)
        copiados.append(p.name)
        if p.name == Path(normas_corte.LEI_NA_CAMARA).name:
            (base / normas_corte.LEI_NA_CAMARA_REFERENCIA).parent.mkdir(exist_ok=True)
            shutil.copy2(SEMENTE_DOS_DECRETOS / normas_corte.LEI_NA_CAMARA_REFERENCIA, base / normas_corte.LEI_NA_CAMARA_REFERENCIA)
    return copiados


def semeia_o_que_falta(pasta: Path) -> list[str]:
    """As noites com estado no S3: a norma que entrou na semente depois da primeira noite (um arquivo decreto_*, lei_* ou
    lei_complementar_* da semente que o estado não tem) é copiada para o estado, e a varredura seguinte a corta e grava no banco como norma
    nova. Foi assim que os decretos de Contagem citados pelos da base entraram (Decisão 108, 22/12/2026), e as leis municipais citadas por
    eles (Decisão 107, 22/12/2026). Nada que o estado já tem é sobrescrito, porque a cópia do estado é a que a varredura mantém em dia.
    Quando a semente traz em texto (.md) a norma que o estado guarda em PDF, o PDF vai para anteriores/, porque a varredura só relê o texto
    e a mesma norma em dois arquivos seria cortada duas vezes. É o caso do Decreto 969/2023 (Decisão 105, 22/12/2026)."""
    origem = SEMENTE_DOS_DECRETOS / na.PASTA_DOS_DECRETOS
    destino = pasta / PASTA_DOS_DECRETOS / na.PASTA_DOS_DECRETOS
    if not origem.is_dir() or not destino.is_dir():
        return []
    copiados = _semeia_as_federais(pasta / PASTA_DOS_DECRETOS)
    tem = {p.name for p in destino.iterdir()}
    for p in normas_corte.arquivos_das_normas(origem):
        if p.name not in tem:
            shutil.copy2(p, destino / p.name)
            copiados.append(p.name)
            if p.suffix == ".md":
                norma = normas_corte.ARQUIVO_DA_NORMA.match(p.name).groups()[:3]
                for velho in normas_corte.arquivos_das_normas(destino):
                    if velho.suffix == ".pdf" and normas_corte.ARQUIVO_DA_NORMA.match(velho.name).groups()[:3] == norma:
                        (destino / na.PASTA_DOS_ANTERIORES).mkdir(exist_ok=True)
                        os.replace(velho, destino / na.PASTA_DOS_ANTERIORES / velho.name)
    return copiados


def _fora_do_pacote(info: tarfile.TarInfo) -> tarfile.TarInfo | None:
    partes = Path(info.name).parts
    if len(partes) >= 3 and partes[:2] == (PASTA_DAS_DECISOES, PASTA_DO_DIARIO) and partes[2] in ("pdf", "txt"):
        return None
    return info


def sobe_estado(s3, balde: str, pasta: Path) -> int:
    """Empacota decretos/ e decisoes/ (sem os PDFs e textos do diário da noite) e sobe. Devolve o tamanho em bytes."""
    memoria = io.BytesIO()
    with tarfile.open(fileobj=memoria, mode="w:gz") as pacote:
        for nome in (PASTA_DOS_DECRETOS, PASTA_DAS_DECISOES):
            if (pasta / nome).exists():
                pacote.add(pasta / nome, arcname=nome, filter=_fora_do_pacote)
    corpo = memoria.getvalue()
    s3.put_object(Bucket=balde, Key=OBJETO_DO_ESTADO, Body=corpo)
    return len(corpo)


def _guarda_copia(origem: Path, destino: Path) -> None:
    if origem.exists():
        shutil.copytree(origem, destino)


def _volta_copia(copia: Path, destino: Path) -> None:
    if destino.exists():
        shutil.rmtree(destino)
    if copia.exists():
        shutil.copytree(copia, destino)


def _le_json(caminho: Path) -> dict:
    return json.loads(caminho.read_text(encoding="utf-8")) if caminho.exists() else {}


def _grava_json(caminho: Path, dado: dict) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dado, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------------------------------------------------------------
# Lotes para o banco
# ---------------------------------------------------------------------------------------------------------------------------------
def lotes_por_artigo(registros: list[dict], tamanho: int = LOTE) -> list[list[dict]]:
    """Lotes de até `tamanho` linhas, na ordem do arquivo, sem partir as versões de um artigo entre dois lotes."""
    grupos: dict[tuple, list[dict]] = {}
    for r in registros:
        grupos.setdefault((r["norma"], r.get("esfera"), r["numero"], r["ano"], r["artigo"]), []).append(r)
    lotes: list[list[dict]] = []
    atual: list[dict] = []
    for grupo in grupos.values():
        if len(grupo) > tamanho:
            raise ValueError(f"o artigo {grupo[0]['artigo']} de {grupo[0]['norma']} {grupo[0]['numero']}/{grupo[0]['ano']} tem mais de {tamanho} versões")
        if len(atual) + len(grupo) > tamanho:
            lotes.append(atual)
            atual = []
        atual.extend(grupo)
    if atual:
        lotes.append(atual)
    return lotes


def _em_lotes(linhas: list[dict], tamanho: int = LOTE) -> list[list[dict]]:
    return [linhas[i:i + tamanho] for i in range(0, len(linhas), tamanho)]


def _soma(respostas: list[dict], campos: tuple[str, ...]) -> dict:
    return {c: sum(int(r.get(c, 0)) for r in respostas) for c in campos}


# ---------------------------------------------------------------------------------------------------------------------------------
# Os decretos
# ---------------------------------------------------------------------------------------------------------------------------------
def decretos_na_vez(raiz: Path, hoje: dt.date, botao: bool, dias: int = DIAS_DOS_DECRETOS) -> tuple[bool, str]:
    """Varre quando o botão pediu, quando nunca varreu, ou quando a última varredura tem `dias` ou mais."""
    if botao:
        return True, "o botão pediu"
    ultima = na.le_ultima_varredura(raiz)
    varrida = ultima.get("varrida_em", "")
    if not varrida:
        return True, "nunca varrida"
    if any(vezes == 1 for vezes, _ in ultima.get(na.NAO_ABRIRAM, {}).values()):      # como a página recusada: a noite seguinte pede de novo, e depois disso vale a cadência
        return True, "uma norma nova não abriu na última varredura"
    passados = (hoje - dt.date.fromisoformat(varrida)).days
    return passados >= dias, f"{passados} dias desde a última varredura ({varrida})"


def atualiza_decretos(pedir: Pedir, raiz: Path, hoje: dt.date, *, botao: bool, cliente: na.Cliente,
                      aviso_de_norma_de_fora: bool) -> dict:
    """A varredura (contato/normas_atualizacao.py) e a gravação das normas tocadas. Devolve o relatório curto e o aviso."""
    vez, motivo = decretos_na_vez(raiz, hoje, botao)
    if not vez:
        return {"rodou": False, "motivo": motivo, "aviso": []}
    rel = na.varrer(raiz, cliente, hoje=hoje.isoformat(), gravar=True, aviso_de_norma_de_fora=aviso_de_norma_de_fora,
                    recusas=recusas_no_banco.NoBanco(pedir, recusas_no_banco.NORMAS),
                    recusas_da_camara=recusas_no_banco.NoBanco(pedir, recusas_no_banco.NORMAS_FEDERAIS))
    tocadas = rel["registros"]["normas_tocadas"]
    curto = {"rodou": True, "motivo": motivo, "lista": rel["lista"], "relidos": rel["relidos"], "pedidos": rel["pedidos"],
             "mudados": [x["arquivo"] for x in rel["mudados"]], "baixados": rel["baixados"], "sem_link": rel["sem_link"],
             "decretos_de_compras_novos": [f"decreto {x['numero']}/{x['ano']}" for x in rel["decretos_de_compras_novos"]],
             "candidatas": len(rel["candidatas"]), "pedem_login": len(rel["pedem_login"]), "falhas": rel["falhas"][:5],
             "bloqueio": rel["bloqueio"], "bloqueio_da_camara": rel["bloqueio_da_camara"], "entraram_na_lista": rel["entraram_na_lista"],
             "registros": rel["registros"],
             "citadas_fora_da_base": len(rel["citadas_fora_da_base"]),
             "decretos_de_contagem_fora_da_base": sum(1 for c in rel["citadas_fora_da_base"] if c["decreto_de_contagem"]),
             "normas_de_fora_novas": rel["normas_de_fora_novas"], "aviso": list(rel["aviso"]), "gravacao": None}
    if tocadas:
        arquivo = na._pasta_dos_decretos(raiz) / na.ARQUIVO_DOS_REGISTROS
        registros = [json.loads(x) for x in arquivo.read_text(encoding="utf-8").splitlines() if x.strip()]
        respostas = [pedir("normas.gravar", {"linhas": lote}) for lote in lotes_por_artigo(na.registros_das_normas(registros, tocadas))]
        curto["gravacao"] = {"lotes": len(respostas), **_soma(respostas, ("linhas", "novas", "mudadas", "iguais"))}
    curto["releitura"] = grava_releitura(pedir, hoje, rel)
    return curto


def citadas_para_o_banco(citadas: list[dict]) -> list[dict]:
    """As citadas fora da base no formato de normas.releitura: o tipo no vocabulário do banco (lei_complementar, decreto_lei)."""
    return [{"esfera": c["esfera"], "tipo": c["tipo"].replace(" ", "_").replace("-", "_"), "numero": c["numero"], "ano": c["ano"],
             "citada_em": c["citada_em"]} for c in citadas]


def grava_releitura(pedir: Pedir, hoje: dt.date, rel: dict, tamanho: int = LOTE_DA_RELEITURA) -> dict:
    """Manda ao banco o que a varredura leu no portal (conferida_em de cada norma, Decisão 105) e as normas citadas e fora da base
    (Decisão 106), em chamadas de até `tamanho` normas de cada lista. Devolve as contagens somadas."""
    lidas = list({(x["esfera"], x["tipo"], x["numero"], x["ano"]): x for x in rel["lidas_no_portal"]}.values())
    citadas = citadas_para_o_banco(rel["citadas_fora_da_base"])
    voltas = max(1, -(-max(len(lidas), len(citadas)) // tamanho))
    respostas = [pedir("normas.releitura", {"dia": hoje.isoformat(), "relidas": lidas[i * tamanho:(i + 1) * tamanho],
                                            "citadas": citadas[i * tamanho:(i + 1) * tamanho]}) for i in range(voltas)]
    soma = _soma(respostas, ("relidas", "conferidas", "citadas", "citadas_novas", "citadas_mudadas"))
    soma["fora_do_catalogo"] = [n for r in respostas for n in r.get("fora_do_catalogo", [])]
    return soma


# ---------------------------------------------------------------------------------------------------------------------------------
# As decisões
# ---------------------------------------------------------------------------------------------------------------------------------
def _sonda_sem_erro(sonda: Callable[[], list[dict]]) -> list[dict]:
    """A sonda dos outros endereços nunca derruba a noite: a falha dela vira um item com o erro."""
    try:
        return sonda()
    except Exception as erro:  # noqa: BLE001
        return [{"nome": "sonda", "url": "", "codigo": 0, "bytes": 0, "titulo": "", "borda_f5": False,
                 "erro": f"{type(erro).__name__}: {str(erro)[:120]}"}]


def _resumo_do_endereco(e: dict) -> str:
    """Uma linha por endereço: etce HTTP 200 (3230 bytes), www HTTP 403 (0 bytes, borda F5) ou tcjuris sem resposta (URLError)."""
    if not e.get("codigo"):
        return f"{e.get('nome')} sem resposta ({e.get('erro')})"
    return f"{e['nome']} HTTP {e['codigo']} ({e.get('bytes', 0)} bytes{', borda F5' if e.get('borda_f5') else ''})"


def _aviso_das_edicoes_sem_leitura(faltam: dict[int, str], textos: dict) -> str:
    motivos = {f["edicao"]: f["erro"] for f in textos.get("falhas", [])}
    lista = ", ".join(f"edição {e}, de {data}: {motivos.get(e, 'o tempo da etapa acabou antes do download')}" for e, data in faltam.items())
    return (f"diário do TCE-MG: {len(faltam)} edição(ões) sem leitura, e nada delas foi gravado. Elas são pedidas de novo toda noite, "
            f"sem limite de noites, até serem lidas ({lista})")


def classifica_e_grava(pedir: Pedir, novas: list[dict], chave: str, modo: str, **kwargs) -> tuple[dict, dict | None, list[dict]]:
    """O caminho de toda decisão nova depois da regra: a classificação e a gravação. Devolve o relatório de cada uma e as linhas que foram
    ao banco. A prova com gravação (contato/prova_do_par.py --grava) passa por aqui, para provar o mesmo código da noite."""
    try:
        c = classificador.classifica(novas, chave, TETO_DE_DECISOES_DO_PAR, modo=modo, **{"guarda": PelaFuncaoDoBanco(pedir, espera=False), **kwargs})
    finally:       # o que foi pago vai ao banco mesmo quando a classificação para no meio
        rodada.gravar_chamadas(lambda evento: pedir(evento["op"], {"linhas": evento["linhas"]}), "leitura_da_noite")
    classificacao = {"modo": modo, **{k: c[k] for k in ("pela_regra", "lidas_pelo_par", "chamadas", "classificadas",
                                                        "sem_classe", "aguardando", "motivos", "custo_usd")}}
    linhas = da.para_gravar(c["linhas"])
    if not linhas:
        return classificacao, None, []
    respostas = [pedir("decisoes.gravar", {"linhas": lote}) for lote in _em_lotes(linhas)]
    return classificacao, {"lotes": len(respostas), **_soma(respostas, ("linhas", "novas", "mudadas", "iguais"))}, linhas


def atualiza_decisoes(pedir: Pedir, pasta: Path, hoje: dt.date, *, cliente: doc.Cliente, abre_csv=None, modo: str,
                      chave_do_modelo: Callable[[], str], abre_modelo=None, limite_s: float = da.LIMITE_S,
                      recusa_do_diario_sem_alarme: bool = False, sonda: Callable[[], list[dict]] | None = None) -> dict:
    """O TCE-MG e o TCU contra as chaves do banco, a classificação das novas e a gravação. Devolve o relatório curto, o aviso e a
    nota. Com recusa_do_diario_sem_alarme, a recusa do diário do TCE-MG vai para a nota (Decisão 113), e o resto continua no aviso.
    Com sonda, a recusa do diário também pede os outros endereços oficiais do TCE-MG e põe o código de cada um na nota."""
    aviso: list[str] = []
    nota: list[str] = []
    guardadas = pedir("decisoes.chaves", {})["decisoes"]
    rel: dict[str, Any] = {"guardadas": len(guardadas), "tce_mg": None, "tcu": None, "classificacao": None, "gravacao": None}
    novas: list[dict] = []
    lido = _le_json(pasta / ARQUIVO_DO_LIDO_ATE)
    trabalho = pasta / PASTA_DO_DIARIO
    trabalho.mkdir(parents=True, exist_ok=True)
    leituras = da.le_jsonl(pasta / LEITURAS_DO_TCE_MG) if (pasta / LEITURAS_DO_TCE_MG).exists() else []
    recusas = recusas_no_banco.NoBanco(pedir, recusas_no_banco.DIARIO)
    da_recusa = nota if recusa_do_diario_sem_alarme else aviso
    try:
        t = da.atualiza_tce_mg(cliente, guardadas, leituras, trabalho, hoje, limite_s=limite_s, so_novas=True,
                               lido_ate=lido.get("tce_mg", ""),
                               que_faltaram={int(e): data for e, data in lido.get(EDICOES_QUE_FALTARAM, {}).items()}, recusas=recusas,
                               desde_a_falta=lido.get(BUSCA_QUE_FALTA_DESDE, ""))
        rel["tce_mg"] = {k: t.get(k) for k in ("janela", "edicoes_achadas", "linhas_da_janela", "novas", "iguais", "republicadas",
                                                 "bloqueio")}
        rel["tce_mg"]["buscas_que_faltaram"] = t["busca"]["buscas_que_faltaram"]
        rel["tce_mg"]["edicoes_lidas"] = len(list((trabalho / "txt").glob("*.txt"))) if (trabalho / "txt").exists() else 0
        novas += t.get("novas_inteiras", [])
        if "sem_leitura" in t:        # a recusa já na busca não chega aqui, e a lista das noites anteriores fica como está
            faltam = t["sem_leitura"]
            rel["tce_mg"]["edicoes_sem_leitura"] = list(faltam)
            lido = {k: v for k, v in lido.items() if k != EDICOES_QUE_FALTARAM}
            if faltam:
                lido[EDICOES_QUE_FALTARAM] = {str(e): data for e, data in faltam.items()}
            if recusas.entraram_na_lista:
                da_recusa.append("diário do TCE-MG: " + recusa_do_portal.aviso(recusas.entraram_na_lista))
            descansam = [str(e) for e in faltam if recusas.descansa(str(e)) and str(e) not in recusas.entraram_na_lista]
            pedidas = {e: data for e, data in faltam.items() if not recusas.descansa(str(e))}
            if not t.get("bloqueio"):
                if pedidas:
                    aviso.append(_aviso_das_edicoes_sem_leitura(pedidas, t["textos"]))
                if descansam:
                    nota.append(f"edições do diário do TCE-MG que esperam a vez, porque ele as recusou: {', '.join(descansam)}")
        if t.get("bloqueio"):
            da_recusa.append(f"diário do TCE-MG recusou: {t['bloqueio']} (sem alarme, pela chave {CHAVE_DIARIO_SEM_ALARME})" if recusa_do_diario_sem_alarme
                             else f"diário do TCE-MG parou: {t['bloqueio']}")
            if sonda is not None:
                rel["tce_mg"]["outros_enderecos"] = enderecos = _sonda_sem_erro(sonda)
                nota.append("outros endereços do TCE-MG pela nuvem: " + ", ".join(_resumo_do_endereco(e) for e in enderecos))
    except Exception as erro:  # noqa: BLE001 - o diário caiu (extrator, rede): o TCU segue
        rel["tce_mg"] = {"erro": f"{type(erro).__name__}: {str(erro)[:200]}"}
        aviso.append(f"diário do TCE-MG falhou: {rel['tce_mg']['erro']}")
    estado_tcu = _le_json(pasta / ARQUIVO_DO_ETAG)
    estado_tcu_novo = None
    try:
        texto, estado_tcu_novo = da.baixa_csv_se_mudou(estado_tcu, abre=abre_csv)
        if texto is None:
            rel["tcu"] = {"csv": "sem mudança desde a última cópia"}
        else:
            leituras_tcu = {x["key"]: x for x in da.le_jsonl(pasta / LEITURAS_DO_TCU)} if (pasta / LEITURAS_DO_TCU).exists() else {}
            u = da.atualiza_tcu(texto, guardadas, leituras_tcu, so_novas=True)
            rel["tcu"] = {"csv": "mudou ou primeira cópia", **{k: u[k] for k in ("itens", "linhas", "novas", "iguais")}}
            novas += u.get("novas_inteiras", [])
    except Exception as erro:  # noqa: BLE001
        rel["tcu"] = {"erro": f"{type(erro).__name__}: {str(erro)[:200]}"}
        aviso.append(f"informativo do TCU falhou: {rel['tcu']['erro']}")
        estado_tcu_novo = None
    chave = ""
    if modo == "regra_e_par" and any(classificador.precisa_do_modelo(x) for x in novas):
        chave = chave_do_modelo()
    kwargs = {} if abre_modelo is None else {"abre": abre_modelo}
    rel["classificacao"], rel["gravacao"], _ = classifica_e_grava(pedir, novas, chave, modo, **kwargs)
    # só depois da gravação: o dia lido e o ETag andam quando o que eles cobrem já está no banco. O dia anda mesmo com edição faltando,
    # porque ela tem o próprio lugar na lista das que faltaram
    if rel["tce_mg"] and "erro" not in rel["tce_mg"]:
        # A busca que não veio segura o dia lido e o começo do período: só ela sabe das edições que as outras não acham. Sem o começo guardado, ele andaria com as
        # decisões que as outras gravam, e a edição dos dias em que ela faltou nunca seria lida (conferência de 26/12/2026).
        if rel["tce_mg"]["buscas_que_faltaram"] and "sem_leitura" in t:
            lido[BUSCA_QUE_FALTA_DESDE] = dt.datetime.strptime(rel["tce_mg"]["janela"][0], "%d/%m/%Y").date().isoformat()
        elif not rel["tce_mg"].get("bloqueio"):
            lido.pop(BUSCA_QUE_FALTA_DESDE, None)
            lido["tce_mg"] = hoje.isoformat()
        if lido:
            _grava_json(pasta / ARQUIVO_DO_LIDO_ATE, lido)
    if estado_tcu_novo is not None:
        _grava_json(pasta / ARQUIVO_DO_ETAG, estado_tcu_novo)
    rel["aviso"] = aviso
    rel["nota"] = nota
    return rel


# ---------------------------------------------------------------------------------------------------------------------------------
# A etapa inteira
# ---------------------------------------------------------------------------------------------------------------------------------
def rodar(pedir: Pedir, ambiente: Mapping[str, str], *, hoje: dt.date, s3, ssm=None, tempo_s: float = TEMPO_S,
          relogio: Callable[[], float] = time.monotonic, cliente_dos_decretos: na.Cliente | None = None,
          cliente_do_diario: doc.Cliente | None = None, abre_csv=None, abre_modelo=None,
          sonda_dos_enderecos: Callable[[], list[dict]] | None = None, leitor_das_leis: leis_fontes.Leitor | None = None) -> dict:
    """Uma noite da atualização das fontes: estado, decretos, decisões e estado de volta. A falha de uma parte não apaga a outra.
    A sonda dos outros endereços do TCE-MG e a conferência das leis só rodam quando vêm (a nuvem passa as de verdade, e o teste passa uma falsa ou nenhuma)."""
    inicio = relogio()
    if tempo_s < 60:
        return {"situacao": "sem_tempo", "aviso": [], "motivo": f"a etapa recebeu {tempo_s:.0f} s, e a varredura precisa de minutos"}
    balde = ambiente.get(CHAVE_BALDE, "")
    if not balde:
        return {"situacao": "sem_balde", "aviso": [f"{CHAVE_BALDE} veio vazio: a atualização das fontes não rodou"]}
    modo = ambiente.get(CHAVE_CLASSIFICACAO, "desligada")
    if modo not in classificador.MODOS:
        modo = "desligada"
    r: dict[str, Any] = {"situacao": "rodou", "estado": None, "decretos": None, "decisoes": None, "aviso": [], "nota": []}
    with tempfile.TemporaryDirectory(prefix="atualizacao_das_fontes_") as tmp:
        pasta, copias = Path(tmp) / "estado", Path(tmp) / "antes"
        pasta.mkdir()
        try:
            achou = baixa_estado(s3, balde, pasta)
        except Exception as erro:  # noqa: BLE001 - sem o estado, nada roda: rodar da semente regravaria o que já está no S3
            return {"situacao": "sem_estado", "erro": f"{type(erro).__name__}: {str(erro)[:200]}",
                    "aviso": [f"o estado da atualização das fontes não foi lido do S3: {type(erro).__name__}"]}
        if not achou:
            semeia(pasta)
        r["estado"] = "do S3" if achou else "da semente (primeira noite)"
        r["semente_nova"] = semeia_o_que_falta(pasta) if achou else []
        _guarda_copia(pasta / PASTA_DOS_DECRETOS, copias / PASTA_DOS_DECRETOS)
        _guarda_copia(pasta / PASTA_DAS_DECISOES, copias / PASTA_DAS_DECISOES)
        cliente = cliente_dos_decretos or na.Cliente()
        try:
            r["decretos"] = atualiza_decretos(pedir, pasta / PASTA_DOS_DECRETOS, hoje, botao=ambiente.get(CHAVE_DECRETOS_AGORA) == "1",
                                              cliente=cliente,
                                              aviso_de_norma_de_fora=ambiente.get(CHAVE_AVISO_DE_FORA) == "1")
            r["aviso"] += r["decretos"]["aviso"]
        except Exception as erro:  # noqa: BLE001 - a varredura ou a gravação caiu: a pasta volta ao que era, e a próxima noite tenta
            _volta_copia(copias / PASTA_DOS_DECRETOS, pasta / PASTA_DOS_DECRETOS)
            r["decretos"] = {"rodou": False, "erro": f"{type(erro).__name__}: {str(erro)[:200]}"}
            r["aviso"].append(f"atualização dos decretos falhou: {r['decretos']['erro']}")
        try:
            r["valores_da_lei"] = valores_da_lei.confere(pasta / PASTA_DOS_DECRETOS, cliente, hoje)
            r["aviso"] += r["valores_da_lei"].pop("aviso")
            r["nota"] += r["valores_da_lei"].pop("nota")
        except Exception as erro:  # noqa: BLE001 - o aviso dos valores nunca derruba a noite
            r["valores_da_lei"] = {"rodou": False, "erro": f"{type(erro).__name__}: {str(erro)[:200]}"}
            r["aviso"].append(f"a leitura dos valores da Lei 14.133 falhou: {r['valores_da_lei']['erro']}")
        if leitor_das_leis is not None:
            try:
                r["leis"] = leis_conferencia.conferir(pedir, hoje, leitor=leitor_das_leis, pasta=pasta / PASTA_DOS_DECRETOS, relogio=relogio, tempo_s=max(0.0, min(
                    leis_conferencia.TEMPO_S, tempo_s - (relogio() - inicio) - RESERVA_DAS_DECISOES_S - leis_do_pacote.TEMPO_S)))
                r["aviso"] += r["leis"].pop("aviso")
                r["nota"] += r["leis"].pop("nota")
            except Exception as erro:  # noqa: BLE001 - a conferência das leis nunca derruba a noite
                r["leis"] = {"erro": f"{type(erro).__name__}: {str(erro)[:200]}"}
                r["aviso"].append(f"a conferência semanal das leis falhou: {r['leis']['erro']}")
            try:
                r["obrigacoes_da_lei"] = leis_do_pacote.levar(pedir, relogio=relogio, tempo_s=max(0.0, min(
                    leis_do_pacote.TEMPO_S, tempo_s - (relogio() - inicio) - RESERVA_DAS_DECISOES_S)))
                r["nota"] += r["obrigacoes_da_lei"].pop("nota")
            except Exception as erro:  # noqa: BLE001 - as obrigações da lei nunca derrubam a noite
                r["obrigacoes_da_lei"] = {"erro": f"{type(erro).__name__}: {str(erro)[:200]}"}
                r["aviso"].append(f"a gravação das obrigações da lei falhou: {r['obrigacoes_da_lei']['erro']}")
        sobra = tempo_s - (relogio() - inicio)
        if sobra < 60:
            r["decisoes"] = {"rodou": False, "motivo": "o tempo da etapa acabou nos decretos"}
        else:
            try:
                r["decisoes"] = atualiza_decisoes(
                    pedir, pasta / PASTA_DAS_DECISOES, hoje, cliente=cliente_do_diario or doc.Cliente(), abre_csv=abre_csv, modo=modo,
                    chave_do_modelo=lambda: classificador.chave_do_parametro(ssm), abre_modelo=abre_modelo,
                    limite_s=max(60.0, min(da.LIMITE_S, sobra - 120)),
                    recusa_do_diario_sem_alarme=ambiente.get(CHAVE_DIARIO_SEM_ALARME) == "1", sonda=sonda_dos_enderecos)
                r["aviso"] += r["decisoes"].pop("aviso")
                r["nota"] += r["decisoes"].pop("nota")
            except Exception as erro:  # noqa: BLE001
                _volta_copia(copias / PASTA_DAS_DECISOES, pasta / PASTA_DAS_DECISOES)
                r["decisoes"] = {"rodou": False, "erro": f"{type(erro).__name__}: {str(erro)[:200]}"}
                r["aviso"].append(f"atualização das decisões falhou: {r['decisoes']['erro']}")
        try:
            r["bytes_do_estado"] = sobe_estado(s3, balde, pasta)
        except Exception as erro:  # noqa: BLE001
            r["aviso"].append(f"o estado da atualização das fontes não subiu ao S3: {type(erro).__name__}")
    r["segundos"] = round(relogio() - inicio, 1)
    return r


def rodar_na_nuvem(pedir: Pedir, ambiente: Mapping[str, str], tempo_s: float = TEMPO_S) -> dict:
    """O que o leitor da noite chama: os clientes de verdade (boto3 só aqui) e o dia de hoje em Brasília."""
    from zoneinfo import ZoneInfo

    import boto3  # só na nuvem: os testes passam um S3 de mentira
    hoje = dt.datetime.now(ZoneInfo("America/Sao_Paulo")).date()
    regiao = ambiente.get("AWS_REGION") or os.environ.get("AWS_REGION")
    return rodar(pedir, ambiente, hoje=hoje, s3=boto3.client("s3", region_name=regiao), ssm=boto3.client("ssm", region_name=regiao),
                 tempo_s=tempo_s, sonda_dos_enderecos=doc.sonda_enderecos, cliente_do_diario=repasse_do_diario.cliente_do_diario(ambiente),
                 leitor_das_leis=leis_fontes.Leitor())
