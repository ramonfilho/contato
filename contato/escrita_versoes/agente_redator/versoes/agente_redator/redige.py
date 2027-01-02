"""Agente redator, versão mais simples: um pedido de IA por documento, sem ferramenta e sem segunda passada.
Depois da IA, dois passos de programa: corrige_lei.py (lei citada com número errado) e lista_curta.py (no máximo 5 perguntas).

Uso: python3 redige.py CASO [CASO ...] [--modelo sonnet] [--juntos 4] [--raiz PASTA]
     python3 redige.py CASO --mostra termo|estudo     (só imprime o pedido, sem chamar a IA)
Quando a entrada pede estudo e termo, o estudo sai primeiro e o termo recebe o estudo.
Documento já escrito não é refeito. Para refazer, apague a pasta do caso.
A resposta da IA, sem mudança, fica em respostas_da_ia/. O que o programa corrigiu fica em lei_corrigida/.
"""
import argparse
import concurrent.futures as cf
import json
import os
import re
import subprocess
import sys
import tempfile
import time

import yaml

AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(AQUI))
sys.path.insert(0, AQUI)
import corrige_lei  # noqa: E402
import lista_curta  # noqa: E402
import separa_entrada  # noqa: E402
import usos  # noqa: E402

BASE = os.path.dirname(os.path.dirname(AQUI))
LETRAS_DA_PARECIDA = 45000   # o mesmo teto do sistema (entrada.txt, parte 2)
CORTE_EM_SEGUNDOS = 215      # nenhum comando passa de 4 minutos
# dólar por milhão de tokens, entrada e saída, pela tabela pública da API, vista em 31/12/2026
PRECO = {'sonnet': (2.0, 10.0), 'haiku': (0.1, 0.5), 'opus': (4.0, 20.0)}


def ler(*partes):
    with open(os.path.join(BASE, *partes), encoding='utf-8') as f:
        return f.read()


# ---------- as ordens: a especificação mais o jeito de entregar ----------

def ordens(doc):
    """A especificação sem o cabeçalho, sem o número das decisões e sem as partes do outro documento."""
    t = ler('especificacao.txt')
    t = t[t.index('O SEU TRABALHO'):]
    t = re.sub(r' \((?:\d{3}(?:, )?)+\)|\s\(leitura do chat\)', '', t)
    t = t.replace(' Onde ela entra ainda não foi decidido.', '')
    fora = {'termo': ['PARTES DO ESTUDO'], 'estudo': ['PARTES OBRIGATÓRIAS DO TERMO', 'FORMATO']}[doc]
    blocos = [b for b in re.split(r'\n\s*\n', t) if not any(b.strip().startswith(f) for f in fora)]
    return ler('versoes', 'agente_redator', 'como_entregar.txt').strip() + '\n\n' + '\n\n'.join(blocos).strip()


# ---------- a parte da lista da lei que vale para esta compra ----------

def _limpa_lei(t):
    # saem as linhas que são de quem julga (programa, leitura, exemplos) e as perguntas em aberto
    sai = re.compile(r'^\s*(Programa|Presente|Ausente|Também presente|Leitura|Como descobrir|Falta quando|Quando exige: SEMPRE)')
    t = '\n'.join(x for x in t.split('\n') if not sai.match(x) and not re.match(r'^=+$', x))
    t = re.sub(r' ?\([^()]*(?:pergunta|decisão|linha) \d+[^()]*\)| ?\(leitura minha\)', '', t)
    # saem também as frases de quem montou a lista: dúvidas, perguntas e notas de trabalho
    t = re.sub(r'EM DÚVIDA: (Decretos municipais 200/2013[^.]*)\. Eles regulam as leis antigas,[^.]*\.', r'\1: regulam as leis antigas.', t)
    nota = (r'ESTUDO\.txt|pergunta \d|leitura minha|EM DÚVIDA|baixado hoje|O que julgar|Os exemplos são|um programa confere|programa confere'
            r'|vale na data|reprova|Vale a pergunta')
    linhas = []
    for x in t.split('\n'):
        margem = x[:len(x) - len(x.lstrip())]
        frases = [f for f in re.split(r'(?<=[.?"])\s+(?=[A-ZÉÀ"])', x.strip()) if not re.search(nota, f)]
        if frases or not x.strip():
            linhas.append(margem + ' '.join(frases))
    t = '\n'.join(linhas).replace('| quem confere', '')
    t = re.sub(r'\| *(?:programa e leitura|programa|leitura) *$', '', t, flags=re.M)
    return re.sub(r'\n{3,}', '\n\n', t).strip()


def lei(entrada, doc):
    t = ler('lista_da_lei.txt')
    partes = re.split(r'\n=+\n(\d+)\. ([^\n]+)\n=+\n', t)
    sec = {int(partes[i]): partes[i + 1] + '\n' + partes[i + 2] for i in range(1, len(partes), 3)}
    produto = 'art. 40, § 1º' in ' '.join(map(str, entrada['lei']['normas_na_data_da_compra']))
    forma = str(entrada['forma_da_compra']).lower()
    if doc == 'termo':
        corpo = sec[3]
        if not produto:
            corpo = re.sub(r'\nT14 A T17\..*?(?=\nT18\.)', '\n', corpo, flags=re.S)
    else:
        corpo = sec[4]
    quando = '2.6' if 'credenciamento' in forma else '2.4' if 'preg' in forma or 'concorr' in forma else '2.5'
    m = re.search(rf'\n{re.escape(quando)} .*?(?=\n\n)', sec[2] + '\n\n', re.S)
    return '\n\n'.join(_limpa_lei(x) for x in (m.group(), corpo, sec[5], sec[6], sec[7]))


# ---------- o formato da secretaria ----------

def qual_formato(entrada):
    s = str(entrada['pedido']['secretaria']).lower()
    forma = str(entrada['forma_da_compra']).lower()
    direta_ou_cred = not re.search('preg|concorr', forma)
    if s.startswith('secretaria municipal de saúde'):
        return 'saude_principal_15_partes.txt'
    if 'transcon' in s.split('participam')[0] and 'credenciamento' not in forma:
        return 'transcon.txt'
    if 'obras e serviços urbanos' in s and not direta_ou_cred:
        return 'obras_licitacao.txt'
    return 'formato_da_lei.txt'


def formato(entrada):
    t = ler('formatos', qual_formato(entrada))
    estrutura = t[t.index('ESTRUTURA, NA ORDEM'):t.index('COMO LER O TEXTO QUE SE REPETE')]
    resto = t[t.index('TEXTO QUE SE REPETE (literal)'):]
    # o número de lei errado do original sai certo, para o agente não copiar
    resto = resto.replace('14.1333', '14.133')
    return re.sub(r'\(\d+ de \d+\) ', '', estrutura + resto)


# ---------- o material ----------

def material(caso, doc, estudo=None, perguntas=None):
    d = separa_entrada.entrada(caso)
    e = d['entrada']
    e.get('alem_das_seis', {}).pop('usos_mais_comuns_de_contagem', None)   # entram pela tabela do usos.py
    partes = [('A COMPRA', yaml.safe_dump(e, allow_unicode=True, sort_keys=False, width=100000))]
    if d['texto_do_anexo']:
        partes.append(('ARQUIVO ANEXADO PELO SERVIDOR', d['texto_do_anexo']))
    if doc == 'termo':
        partes.append(('O FORMATO DO TERMO', formato(e)))
    partes.append(('O QUE A LEI EXIGE NESTA COMPRA', lei(e, doc)))
    partes.append(('PRAZOS MAIS COMUNS DE CONTAGEM', usos.tabela(e)))
    if d['texto_da_parecida']:
        p = re.sub(r'\n\s*\n+', '\n', re.sub(r'[ \t]+', ' ', d['texto_da_parecida']))
        partes.append(('COMPRA PARECIDA', p[:LETRAS_DA_PARECIDA]))
    if doc == 'estudo':
        fim = ('Escreva o estudo técnico preliminar desta compra, com as 13 partes na ordem do art. 18, § 1º, da Lei 14.133.'
               ' O termo sai depois, e as 5 perguntas valem para os dois. Escolha as que mais importam à compra inteira.')
    else:
        fim = 'Escreva o termo de referência desta compra, no formato acima.'
        if estudo:
            feitas = lista_curta.le(perguntas)
            restam = max(0, lista_curta.MAXIMO - len(feitas))
            partes.append(('O ESTUDO TÉCNICO DESTA COMPRA, JÁ ESCRITO', estudo))
            partes.append(('PERGUNTAS JÁ FEITAS NO ESTUDO', perguntas or 'nenhuma'))
            fim += (' O termo não desdiz o estudo. Valor que o estudo sugeriu é o mesmo aqui.'
                    ' Lugar que o estudo deixou aberto fica aberto aqui, com o mesmo número, e a pergunta dele não se repete.')
            if restam:
                n = max([p[0] for p in feitas] or [0]) + 1
                fim += (f' O estudo já usou {len(feitas)} das 5 perguntas. Restam {restam} para o termo, e a primeira nova leva o número {n}.'
                        ' Devolva em <conferir> só as novas. Sem pergunta nova, devolva <conferir> vazio.')
            else:
                fim += (' O estudo já usou as 5 perguntas. O termo não faz nenhuma: o que faltar sai como sugestão com origem,'
                        ' ou como [ABERTO: o que falta], sem número. Devolva <conferir> vazio.')
    return '\n\n'.join(f'===== {t} =====\n{x.strip()}' for t, x in partes) + '\n\n===== O PEDIDO =====\n' + fim


# ---------- a chamada ----------

def chama(sistema, mensagem, modelo, esforco):
    vazio = tempfile.mkdtemp()
    amb = {k: os.environ[k] for k in ('HOME', 'PATH', 'USER', 'TMPDIR') if k in os.environ}   # sem chave paga
    amb['LANG'] = 'pt_BR.UTF-8'
    cmd = ['claude', '-p', '--model', modelo, '--effort', esforco, '--safe-mode', '--tools', '', '--strict-mcp-config',
           '--setting-sources', '', '--disable-slash-commands', '--no-session-persistence', '--output-format', 'json',
           '--system-prompt', sistema]
    ini = time.time()
    r = subprocess.run(cmd, input=mensagem, capture_output=True, text=True, cwd=vazio, env=amb, timeout=CORTE_EM_SEGUNDOS)
    os.rmdir(vazio)
    if not r.stdout.strip():
        raise RuntimeError(r.stderr[-300:])
    j = json.loads(r.stdout)
    if j.get('is_error'):
        raise RuntimeError(str(j.get('result'))[:300])
    u = j['usage']
    entra = u['input_tokens'] + u['cache_creation_input_tokens'] + u['cache_read_input_tokens']
    p = PRECO[modelo]
    medida = {'modelo': list(j['modelUsage']), 'esforco': esforco, 'segundos': round(time.time() - ini, 1),
              'tokens_entrada': entra, 'tokens_saida': u['output_tokens'],
              'tokens_de_pensamento': (u.get('output_tokens_details') or {}).get('thinking_tokens'),
              'dolar_pela_tabela_da_api': round((entra * p[0] + u['output_tokens'] * p[1]) / 1e6, 5),
              'dolar_dito_pelo_claude': round(j['total_cost_usd'], 5), 'parou_por': j['stop_reason']}
    return j['result'], medida


def separa(resposta):
    d = re.search(r'<documento>\s*(.*?)\s*</documento>', resposta, re.S)
    c = re.search(r'<conferir>\s*(.*?)\s*</conferir>', resposta, re.S)
    if not d or not c:
        raise ValueError('a resposta veio sem o documento ou sem a lista')
    return d.group(1) + '\n', c.group(1) + '\n'


def grava(pasta, nome, texto):
    with open(os.path.join(pasta, nome), 'w', encoding='utf-8') as f:
        f.write(texto)


def grava_medida(caminho, pasta, medida):
    """O detalhe por documento vai para medidas/, e o resumo, com os mesmos nomes da outra versão, para a pasta do caso."""
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    grava(os.path.dirname(caminho), os.path.basename(caminho), json.dumps(medida, ensure_ascii=False, indent=1))
    d = medida['documentos']
    if not d:
        return
    soma = lambda k: sum(x[k] for x in d.values())   # noqa: E731
    linhas = ['versao: agente_redator', f'documentos: {len(d)}', f"tempo_em_segundos: {soma('segundos'):.1f}",
              f"tempo_por_documento: {soma('segundos') / len(d):.1f}", f"tokens_de_entrada: {soma('tokens_entrada')}",
              f"tokens_de_saida: {soma('tokens_saida')}", f"custo_em_dolar: {soma('dolar_pela_tabela_da_api'):.4f}"]
    for doc, m in d.items():
        linhas.append(f"{doc}: modelo {m['modelo'][0]}, {m['segundos']} s, {m['tokens_entrada']} tokens de entrada, "
                      f"{m['tokens_saida']} de saída, US$ {m['dolar_pela_tabela_da_api']:.4f}")
    grava(pasta, 'tempo_e_custo.txt', '\n'.join(linhas) + '\n')


def anota_a_lei(raiz, caso, por_documento):
    """O registro do que o passo da lei corrigiu, e do que ele viu e deixou para uma pessoa."""
    os.makedirs(os.path.join(raiz, 'lei_corrigida'), exist_ok=True)
    grava(os.path.join(raiz, 'lei_corrigida'), caso + '.json', json.dumps(por_documento, ensure_ascii=False, indent=1) + '\n')


def redige(caso, modelo, esforco, raiz):
    """Escreve o próximo documento que falta no caso. Devolve uma linha de situação."""
    pasta = os.path.join(raiz, 'saidas', caso)
    os.makedirs(pasta, exist_ok=True)
    e = separa_entrada.entrada(caso)['entrada']
    com_estudo = 'estudo' in str(e['documento_pedido'])
    tem = lambda n: os.path.exists(os.path.join(pasta, n))   # noqa: E731
    le = lambda n: open(os.path.join(pasta, n), encoding='utf-8').read()   # noqa: E731
    if tem('termo.txt'):
        return caso, 'pronto', True
    doc = 'estudo' if com_estudo and not tem('estudo.txt') else 'termo'
    segundo = doc == 'termo' and com_estudo
    extra = (le('estudo.txt'), le('conferir_do_estudo.txt')) if segundo else ()
    guarda = os.path.join(raiz, 'medidas', modelo, caso + '.json')
    medida = json.load(open(guarda, encoding='utf-8')) if os.path.exists(guarda) \
        else {'caso': caso, 'documentos': {}, 'falhas': []}
    try:
        resposta, m = chama(ordens(doc), material(caso, doc, *extra), modelo, esforco)
        os.makedirs(os.path.join(raiz, 'respostas_da_ia'), exist_ok=True)
        grava(os.path.join(raiz, 'respostas_da_ia'), f'{caso}_{doc}.txt', resposta)
        documento, lista = separa(resposta)
    except (subprocess.TimeoutExpired, RuntimeError, ValueError) as erro:
        medida['falhas'].append({'documento': doc, 'erro': type(erro).__name__ + ': ' + str(erro)[-200:]
                                 if not isinstance(erro, subprocess.TimeoutExpired) else f'passou de {CORTE_EM_SEGUNDOS} s'})
        grava_medida(guarda, pasta, medida)
        return caso, f'{doc} FALHOU: ' + medida['falhas'][-1]['erro'], False
    medida['documentos'][doc] = m
    acaba(raiz, caso, e, doc, documento, lista, extra, medida)
    grava_medida(guarda, pasta, medida)
    return caso, f"{doc} {m['segundos']} s, entrada {m['tokens_entrada']}, saída {m['tokens_saida']} " \
                 f"(pensamento {m['tokens_de_pensamento']}), US$ {m['dolar_pela_tabela_da_api']}", doc == 'termo'


def acaba(raiz, caso, e, doc, documento, lista, extra, medida):
    """Os dois passos de programa depois da IA: a lei e a lista curta. Grava os documentos."""
    pasta, data = os.path.join(raiz, 'saidas', caso), corrige_lei.data_da_compra(e)
    onde = os.path.join(raiz, 'lei_corrigida', caso + '.json')
    registro = json.load(open(onde, encoding='utf-8')) if extra and os.path.exists(onde) else {}
    documento, feitas, avisos = corrige_lei.corrige(documento, data)
    lista, na_lista, _ = corrige_lei.corrige(lista, data)
    registro[doc] = {'corrigiu': feitas + na_lista, 'viu_e_nao_mexeu': avisos}
    anota_a_lei(raiz, caso, registro)
    if doc == 'estudo':
        grava(pasta, 'estudo.txt', documento)
        grava(pasta, 'conferir_do_estudo.txt', lista)
        return
    docs = {'estudo': extra[0], 'termo': documento} if extra else {'termo': documento}
    docs, final, medida['lista'] = lista_curta.fecha(docs, (extra[1].rstrip('\n') + '\n' if extra else '') + lista)
    for nome, texto in docs.items():
        grava(pasta, nome + '.txt', texto)
    grava(pasta, 'o_que_conferir.txt', final)
    if extra:
        os.remove(os.path.join(pasta, 'conferir_do_estudo.txt'))


if __name__ == '__main__':
    a = argparse.ArgumentParser()
    a.add_argument('casos', nargs='*')
    a.add_argument('--modelo', default='sonnet', choices=list(PRECO))
    a.add_argument('--esforco', default='medium')
    a.add_argument('--juntos', type=int, default=4)
    a.add_argument('--raiz', default=AQUI)
    a.add_argument('--mostra', choices=['termo', 'estudo'])
    o = a.parse_args()
    casos = o.casos or separa_entrada.lista()
    if o.mostra:
        print('##### ORDENS #####\n' + ordens(o.mostra) + '\n\n##### MATERIAL #####\n' + material(casos[0], o.mostra))
        sys.exit()
    with cf.ThreadPoolExecutor(o.juntos) as fila:
        for caso, linha, _ in fila.map(lambda c: redige(c, o.modelo, o.esforco, o.raiz), casos):
            print(caso, '|', linha, flush=True)
