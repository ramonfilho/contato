"""Agente redator, versão 5: um pedido de IA por documento, e depois os programas que revisam. O documento já sai revisado.

Uso: python3 -B escreve.py CASO [CASO ...] --raiz PASTA [--sem_reducao] [--juntos 3]
     python3 -B escreve.py CASO --mostra termo|estudo [--sem_reducao]     (só imprime o pedido, sem chamar a IA)
Quando a entrada pede estudo e termo, cada rodada escreve um: o estudo sai primeiro, e o termo recebe o estudo revisado.
Documento já escrito não é refeito.

Usa as funções do redige.py da primeira versão e não muda nada lá. O que esta versão tem de novo:
  ordens     o como_entregar.txt desta pasta
  redução    1) o texto fixo do formato vai com um código, a IA escreve só o código, e o programa cola o texto
             2) a parte fixa do pedido vem primeiro, para a API guardar na memória (cache) entre uma compra e outra
  revisão    origem.py, consumo.py, afirmacao.py, quatro_regras.py e perguntas.py, nessa ordem, depois da lei e da lista curta
"""
import argparse
import concurrent.futures as cf
import json
import os
import re
import subprocess
import sys
import time

import textos as tx
import ultima_compra
import afirmacao
import consumo
import corrige_lei
import lista_curta
import origem
import perguntas
import quatro_regras
import redige
import separa_entrada
import usos

# dólar por milhão de tokens do Sonnet 5.6, página pública de preços vista em 31/12/2026:
# entrada, gravação na memória por 5 minutos e por 1 hora, leitura da memória, saída
PRECO = {'entrada': 2.0, 'grava_5m': 2.5, 'grava_1h': 4.0, 'le': 0.10, 'saida': 10.0}


# ---------- o texto fixo do formato, com código ----------

# o pedaço que falta em frase da lei: o art. 155 e o art. 156 da Lei 14.133 dizem qual é
COMPLETA = [(r'^\[muda\] causa à', 'dar causa à'), (r'^\[muda\] de entregar a documentação', 'deixar de entregar a documentação'),
            (r'^\[muda\] manter a proposta', 'não manter a proposta'), (r'^\[muda\] celebrar o contrato', 'não celebrar o contrato'),
            (r'^\[muda\] o retardamento', 'ensejar o retardamento'), (r'^\[muda\] a licitação ou praticar', 'fraudar a licitação ou praticar'),
            (r'^\[muda\] de modo inidôneo', 'comportar-se de modo inidôneo'), (r'^\[muda\] ato lesivo previsto no art\. 5º da Lei \[muda\] nº', 'praticar ato lesivo previsto no art. 5º da Lei nº'),
            (r'^\[muda\] (?:a )?(natureza|implantação)', r'a \1'), (r'^\[muda\] (?:as )?(peculiaridades|circunstâncias)', r'as \1'),
            (r'^\[muda\] danos que', 'os danos que'), (r'gestor do contato', 'gestor do contrato'), (r'14\.1333', '14.133'), (r'”$', ''),
            (r'^OBRIGAÇÕES DA CONTRATADA 8\.2\.1 ', ''),
            # erro de concordância do texto publicado
            (r'ficará sujeita, sem', 'ficará sujeito, sem'), (r'solicitado a contratada', 'solicitado à contratada'), (r'causados a Administração', 'causados à Administração'),
            (r'condicionado a conferência e atesto', 'condicionado à conferência e ao atesto'), (r'reserva-se ao direito', 'reserva-se o direito')]


def texto_fixo(entrada):
    """{código: texto} das frases do formato que não mudam de uma compra para outra, e o formato com os códigos na frente."""
    fixos, saida = {}, []
    for linha in redige.formato(entrada).split('\n'):
        m = re.match(r'^\s*"(.+?)"\s*$', linha)
        if not m:
            saida.append(linha)
            continue
        t = m.group(1)
        for padrao, novo in COMPLETA:
            t = re.sub(padrao, novo, t)
        # desconto da garantia só cabe quando há garantia: fica por conta de quem escreve
        if '[muda]' in t or len(t) < 45 or 'garantia prestada' in t:
            saida.append(f'"{t}"')
            continue
        codigo = f'T{len(fixos) + 1:02d}'
        fixos[codigo] = t
        saida.append(f'{{{codigo}}} "{t}"')
    return fixos, '\n'.join(saida)


COMO_USAR = """O TEXTO FIXO
Algumas frases do formato trazem um código, como {T07}. Quando a frase serve a esta compra sem mudar nada, escreva só o número do item e o código, assim: "6.3. {T07}". O programa põe o texto no lugar.
Não copie por extenso a frase que tem código. Se a frase precisa mudar para esta compra, escreva a sua, sem código.
Um código por item ou letra, no lugar da frase inteira. O código não entra na tabela nem no meio de outra frase."""


def cola(documento, fixos):
    """Troca o código pelo texto. Devolve (documento, códigos usados, letras coladas)."""
    usados = [c for c in re.findall(r'\{(T\d+)\}', documento) if c in fixos]
    # depois do número do item, a frase começa com maiúscula
    documento = re.sub(r'(?m)^(\s*\d[\d.]*\.?\s+)\{(T\d+)\}[.;]?', lambda m: m.group(1) + (lambda x: x[:1].upper() + x[1:])(fixos.get(m.group(2), '')), documento)
    documento = re.sub(r'\{(T\d+)\}[.;]?', lambda m: fixos.get(m.group(1), ''), documento)
    return documento, usados, sum(len(fixos[c]) for c in usados)


# ---------- o pedido ----------

def ordens(doc):
    antigo, novo = redige.ler('versoes', 'agente_redator', 'como_entregar.txt').strip(), redige.ler('versoes', 'agente_redator_5', 'como_entregar.txt').strip()
    t = redige.ordens(doc)
    assert t.startswith(antigo)
    t = novo + t[len(antigo):]
    # a especificação repete a regra antiga do fiscal, que é leitura do chat e vale só com a lista cheia
    return t.replace('como no nome do fiscal, deixe o lugar aberto, sem pergunta', 'como no nome de quem assina, deixe o lugar aberto, sem pergunta')


def pedido(caso, doc, estudo=None, feitas=None, reduz=True):
    """(parte fixa, parte da compra, textos fixos)"""
    e = separa_entrada.entrada(caso)['entrada']
    msg = redige.material(caso, doc, *((estudo, feitas) if estudo else ()))
    if consumo.itens_de_consumo(caso):      # a garantia em meses não serve para o que se consome
        msg = re.sub(r'\n- garantia do produto: [^\n]*', '', msg)
    if ultima := ultima_compra.bloco(caso):
        antes, pedido_final = msg.split('\n\n===== O PEDIDO =====')
        msg = f'{antes}\n\n===== ÚLTIMA COMPRA DA SECRETARIA: LUGAR E HORÁRIO =====\n{ultima}\n\n===== O PEDIDO ====={pedido_final}'
    if not reduz:
        return ordens(doc), msg, {}
    fixo, fixos = [ordens(doc)], {}
    partes = re.split(r'(?:^|\n\n)(?====== [^\n]+ =====\n)', msg)
    movel = []
    for p in (x for x in partes if x.strip()):
        titulo = re.match(r'===== (.+?) =====', p).group(1)
        if titulo == 'O FORMATO DO TERMO':
            fixos, com_codigo = texto_fixo(e)
            fixo += [COMO_USAR, f'===== {titulo} =====\n{com_codigo.strip()}']
        elif titulo == 'O QUE A LEI EXIGE NESTA COMPRA':
            fixo.insert(1, p.strip())
        else:
            movel.append(p.strip())
    return '\n\n'.join(fixo), '\n\n'.join(movel), fixos


# ---------- a chamada, pela assinatura ----------

def chama(sistema, mensagem, onde):
    amb = {k: os.environ[k] for k in ('HOME', 'PATH', 'USER', 'TMPDIR') if k in os.environ}      # sem chave paga
    amb['LANG'] = 'pt_BR.UTF-8'
    vazio = os.path.join(onde, 'vazio')
    os.makedirs(vazio, exist_ok=True)
    cmd = ['claude', '-p', '--model', 'sonnet', '--effort', 'medium', '--safe-mode', '--tools', '', '--strict-mcp-config', '--setting-sources', '',
           '--disable-slash-commands', '--no-session-persistence', '--output-format', 'json', '--system-prompt', sistema]
    ini = time.time()
    r = subprocess.run(cmd, input=mensagem, capture_output=True, text=True, cwd=vazio, env=amb, timeout=redige.CORTE_EM_SEGUNDOS)
    if not r.stdout.strip():
        raise RuntimeError(r.stderr[-300:])
    j = json.loads(r.stdout)
    if j.get('is_error'):
        raise RuntimeError(str(j.get('result'))[:300])
    u = j['usage']
    g = u.get('cache_creation') or {}
    g1h, g5m = g.get('ephemeral_1h_input_tokens', 0), g.get('ephemeral_5m_input_tokens', 0)
    entra = u['input_tokens'] + u['cache_creation_input_tokens'] + u['cache_read_input_tokens']
    sem = (entra * PRECO['entrada'] + u['output_tokens'] * PRECO['saida']) / 1e6
    com = (u['input_tokens'] * PRECO['entrada'] + g5m * PRECO['grava_5m'] + g1h * PRECO['grava_1h'] + u['cache_read_input_tokens'] * PRECO['le']
           + u['output_tokens'] * PRECO['saida']) / 1e6
    return j['result'], {'modelo': list(j['modelUsage']), 'segundos': round(time.time() - ini, 1), 'tokens_entrada': entra, 'lidos_da_memoria': u['cache_read_input_tokens'],
                         'gravados_na_memoria': u['cache_creation_input_tokens'], 'tokens_saida': u['output_tokens'],
                         'tokens_de_pensamento': (u.get('output_tokens_details') or {}).get('thinking_tokens'),
                         'dolar_sem_memoria': round(sem, 5), 'dolar_com_memoria': round(com, 5), 'parou_por': j['stop_reason']}


# ---------- a revisão ----------

def revisa(docs, caso, lista, assuntos, ultimo=True):
    """Os programas que rodam depois da IA. O estudo sozinho não completa a lista, porque o termo ainda vai usar as perguntas."""
    registro = {}
    docs, lista, registro['origem'] = origem.conserta(docs, caso, lista)
    docs, lista, registro['consumo'] = consumo.conserta(docs, caso, lista)
    docs, lista, assuntos, registro['afirmacao'] = afirmacao.conserta(docs, caso, lista, assuntos)
    docs, lista, assuntos, registro['quatro_regras'] = quatro_regras.conserta(docs, caso, lista, assuntos)
    if ultimo:
        docs, lista, registro['perguntas'] = perguntas.conserta(docs, caso, lista, assuntos)
        assuntos = registro['perguntas']['assuntos']
        # o que foi aberto ou trocado depois passa de novo pela 386
        docs, lista, assuntos, registro['no_fim'] = quatro_regras.conserta(docs, caso, lista, assuntos, ['12_gestor', '18_escondido', '13_ultima_compra', '14_lugar_com_nome', '17_exigido'])
    return docs, lista, assuntos, registro


def acaba(raiz, caso, doc, resposta, fixos, estudo, feitas, medida):
    pasta, e = os.path.join(raiz, 'saidas', caso), separa_entrada.entrada(caso)['entrada']
    documento, lista = redige.separa(resposta)
    documento, usados, letras = cola(documento, fixos)
    medida['documentos'][doc].update(codigos_usados=len(usados), letras_coladas=letras, letras_do_documento=len(documento))
    data = corrige_lei.data_da_compra(e)
    documento, lei_doc, avisos = corrige_lei.corrige(documento, data)
    lista, lei_lista, _ = corrige_lei.corrige(lista, data)
    docs = {'estudo': estudo, doc: documento} if estudo else {doc: documento}
    docs, texto, info = lista_curta.fecha(docs, (feitas.rstrip('\n') + '\n' if feitas else '') + lista)
    medida['documentos'][doc]['perguntas_da_ia'] = info['perguntas_da_ia']
    docs, texto, assuntos, registro = revisa(docs, caso, texto, info['assuntos'], ultimo=doc == 'termo')
    registro['assuntos'] = assuntos
    registro['lei'] = {'corrigiu': lei_doc + lei_lista, 'viu_e_nao_mexeu': avisos}
    for d, t in docs.items():
        redige.grava(pasta, d + '.txt', t)
    if doc == 'estudo':
        com_assunto = ''.join(f'{p[0]}. [{a}] {p[2]}\n' for p, a in zip(lista_curta.le(texto), assuntos))
        redige.grava(pasta, 'conferir_do_estudo.txt', com_assunto)
    else:
        redige.grava(pasta, 'o_que_conferir.txt', texto)
        if estudo:
            os.remove(os.path.join(pasta, 'conferir_do_estudo.txt'))
    os.makedirs(os.path.join(raiz, 'registro'), exist_ok=True)
    redige.grava(os.path.join(raiz, 'registro'), f'{caso}_{doc}.json', json.dumps(registro, ensure_ascii=False, indent=1) + '\n')


def situacao(raiz, caso):
    """O próximo documento que falta: 'estudo', 'termo' ou None."""
    pasta = os.path.join(raiz, 'saidas', caso)
    if os.path.exists(os.path.join(pasta, 'termo.txt')):
        return None
    com_estudo = 'estudo' in str(separa_entrada.entrada(caso)['entrada']['documento_pedido'])
    return 'estudo' if com_estudo and not os.path.exists(os.path.join(pasta, 'estudo.txt')) else 'termo'


def escreve(caso, raiz, reduz=True):
    doc = situacao(raiz, caso)
    if not doc:
        return f'{caso} | pronto'
    pasta = os.path.join(raiz, 'saidas', caso)
    os.makedirs(pasta, exist_ok=True)
    le = lambda n: open(os.path.join(pasta, n), encoding='utf-8').read() if os.path.exists(os.path.join(pasta, n)) else ''   # noqa: E731
    estudo, feitas = (le('estudo.txt'), le('conferir_do_estudo.txt')) if doc == 'termo' else ('', '')
    guarda = os.path.join(raiz, 'medidas', caso + '.json')
    os.makedirs(os.path.dirname(guarda), exist_ok=True)
    medida = json.load(open(guarda, encoding='utf-8')) if os.path.exists(guarda) else {'caso': caso, 'reducao': reduz, 'programas': 18, 'documentos': {}, 'falhas': []}
    try:
        fixo, movel, fixos = pedido(caso, doc, estudo, feitas, reduz)
        resposta, medida['documentos'][doc] = chama(fixo, movel, raiz)
        os.makedirs(os.path.join(raiz, 'respostas_da_ia'), exist_ok=True)
        redige.grava(os.path.join(raiz, 'respostas_da_ia'), f'{caso}_{doc}.txt', resposta)
        acaba(raiz, caso, doc, resposta, fixos, estudo, feitas, medida)
        fim = json.dumps(medida['documentos'][doc], ensure_ascii=False)
    except (subprocess.TimeoutExpired, RuntimeError, ValueError) as erro:
        medida['documentos'].pop(doc, None)
        medida['falhas'].append({'documento': doc, 'erro': type(erro).__name__ + ': ' + str(erro)[-200:]})
        fim = 'FALHOU ' + medida['falhas'][-1]['erro'][:200]
    redige.grava(os.path.dirname(guarda), caso + '.json', json.dumps(medida, ensure_ascii=False, indent=1))
    return f'{caso} | {doc} | {fim}'


if __name__ == '__main__':
    a = argparse.ArgumentParser()
    a.add_argument('casos', nargs='+')
    a.add_argument('--raiz')
    a.add_argument('--juntos', type=int, default=3)
    a.add_argument('--sem_reducao', action='store_true')
    a.add_argument('--mostra', choices=['termo', 'estudo'])
    o = a.parse_args()
    if o.mostra:
        f, m, x = pedido(o.casos[0], o.mostra, reduz=not o.sem_reducao)
        print('##### PARTE FIXA #####\n' + f + '\n\n##### PARTE DA COMPRA #####\n' + m)
        sys.exit()
    if not o.raiz:
        a.error('diga a pasta onde gravar, com --raiz')
    with cf.ThreadPoolExecutor(o.juntos) as fila:
        for linha in fila.map(lambda c: escreve(c, o.raiz, not o.sem_reducao), o.casos):
            print(linha, flush=True)
