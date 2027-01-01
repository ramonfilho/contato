"""As decisões da compra, tiradas por regra da entrada. O termo e o estudo leem daqui, e por isso não se contradizem."""
import re

import entrega
import horario
import lista_por_objeto
import objeto
import usos
from mudancas import ATE, M
from contas_da_quantidade import Conta
from leitura import Campo, Valor, maiuscula, minuscula, pergunta_da_lacuna, plural, ponto, rotulo_da_lacuna
from numeros import brl, data_br, dias, extenso, feminino, inteiro, soma_meses
from perguntas import Perguntas

DISPENSA = {2025: (125451.15, 62725.59), 2026: (130984.20, 65492.11), 2027: (137634.36, 68817.19)}
PEQUENA = {2025: 80000.0, 2026: 80000.0, 2027: 137634.36}
# prazos mais usados nas compras parecidas de Contagem, contados por usos.py
USO = {k: v[0] for k, v in usos.USO['todas'].items()}
MESES = {n: k for k, n in enumerate('janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro'.split(), 1)}


def do_ano(tabela, ano):
    return tabela[min(max(ano, 2025), 2027)]


class Compra:
    def __init__(self, entrada):
        self.e = e = entrada
        self.q = Perguntas()
        self.ano = e.data.year
        self.tipo = objeto.tipo(e)
        self.familia, self.dados = objeto.familia_da_compra(e, self.tipo)
        if self.tipo == 'locacao':
            objeto.para_aluguel(self.dados)
        self.objeto = objeto.descreve(e, self.tipo, self.dados)
        self.srp = 'registro de preços' in e.forma
        if M >= 1:
            self.objeto = objeto.descreve_por_nome(e, self.tipo, self.dados, self.srp)
        self.do_objeto = 'do r' + self.objeto[1:] if self.objeto.startswith('Registro') else {'bem': 'da c', 'servico': 'da c', 'locacao': 'do a', 'imovel': 'do a'}[self.tipo] + self.objeto[1:]
        self.credenciamento = 'credenciamento' in e.forma
        self.inexigibilidade = 'inexigibilidade' in e.forma
        self.dispensa = 'dispensa' in e.forma
        self.emergencia = self.dispensa and bool(re.search(r'75, VIII', e.base) or 'emerg' in e.forma)
        self.por_valor = self.dispensa and not self.emergencia
        self.licitacao = not (self.credenciamento or self.inexigibilidade or self.dispensa)
        self.desconto = 'maior desconto' in e.forma
        self.lotes = sorted({m.group(1) for i in e.itens if (m := re.match(r'Lote (\d+)', i.texto))})
        self.engenharia = bool(re.search(r'75, I\b', e.base))
        self.quem = self._quem()
        self.formato = self._formato()
        self._orgao()
        self._entregas()
        self._continuo()
        self._vigencia()
        self._quantidades()
        self._precos()
        self._estudo()
        self._dotacao()
        self._plano()
        self._plano_do_termo()
        self._regulado()
        self._anexos()
        self._forma()
        self.horario, self.sem_horario = [], False
        if M >= 7:
            horario.monta(self)
        self.lista_do_objeto = lista_por_objeto.monta(self) if ATE >= 1 else []
        if self.sem_horario and 'objeto' not in self.horario_vai_em:
            self.q.faz('horario', horario.pergunta(self))
            horario.abre(self, 'horario')
        self._avisos()
        self._lugares_em_duvida()
        if not e.quer_estudo:
            self.q.do_resto.add('fontes')       # a lei pede as fontes no estudo. No termo elas podem estar em documento separado
        if not e.plano.falta and not self.fora_do_plano:
            self.q.do_resto.add('plano')        # o pedido já diz se está no plano. A linha, o valor e a data dela ninguém exige

    def _lugares_em_duvida(self):
        """O pedido em papel diz 140 unidades e a lista diz 115: o número fica aberto no texto até a resposta."""
        self.lugar_dito = self.e.endereco.texto.rstrip('.')
        p, n = re.search(r'(?:cerca de|aproximadamente) (\d+) unidades', self.e.texto_do_anexo), re.match(r'(\d+) unidades', self.lugar_dito)
        if M >= 5 and p and n and p.group(1) != n.group(1):
            aberto = self.q.escolher(f'{n.group(1)} ou {p.group(1)}', 'volume', f'São {n.group(1)} unidades, como na lista, ou {p.group(1)}, como no pedido em papel?', [n.group(1), p.group(1)])
            self.local = self.local.replace(n.group(), aberto + ' unidades', 1)
            self.lugar_dito = self.lugar_dito.replace(n.group(), aberto + ' unidades', 1)

    # ---------------------------------------------------------------- quem compra e em que formato
    def _quem(self):
        return self.e.secretaria.texto.rstrip('.')

    def _orgao(self):
        s = self.quem
        self.varias = s.count(',') >= 4 or 'Participam' in s
        if self.varias and not re.match(r'(Secretaria|Fundação|Autarquia)', s):
            self.para = 'para as secretarias de ' + s
        else:
            self.para = 'para a ' + s
        for k, f in enumerate(self.e.secretaria.lacunas):
            self.q.faz(f'orgao{k}', (self.e.secretaria.nota + ' ' + pergunta_da_lacuna(f)).strip())
        self.gerencia = '{{orgao0}}' if self.e.secretaria.lacunas else ''

    def _formato(self):
        s = self.quem
        if re.match(r'Secretaria Municipal de Saúde', s):
            return 'saude'
        primeiro = re.split(r',|\. ', s)[0]
        if 'TransCon' in primeiro and not self.credenciamento and self.familia != 'imprensa':
            return 'transcon'
        if re.match(r'Secretaria Municipal de Obras', s) and self.licitacao and self.tipo == 'servico':
            return 'obras'
        return 'lei'

    # ---------------------------------------------------------------- entrega, prazo e vigência
    def _entregas(self):
        e = self.e
        t = e.entregas.texto.rstrip('.')
        self.unica = t == '1' or bool(re.match(r'1, ', t))
        self.por_demanda = 'por demanda' in t.lower()
        n = int(t) if t.isdigit() else None
        inter = e.intervalo_entre_entregas.texto.rstrip('.')
        if self.unica:
            self.cronograma = 'A entrega é única.' if self.tipo == 'bem' else 'O objeto é entregue de uma vez só.'
        elif n:
            if not inter:
                inter_txt = ', com intervalo ' + self.q.aberto('intervalo', 'intervalo', 'Qual é o intervalo entre as entregas?')
            else:
                inter_txt = f', uma a cada {inter}'
            self.cronograma = f'São {n} ({feminino(extenso(n))}) entregas{inter_txt}.'
        elif t.startswith('Por ') and not t.startswith('Por demanda'):
            self.cronograma = 'O serviço é feito ' + minuscula(t) + '.' + (f' O intervalo é de {inter}.' if re.match(r'\d', inter) and 'cada' not in t else '')
        elif t.lower().startswith('por demanda'):
            resto = t[len('por demanda'):].strip(' ,')
            nome = 'A entrega é parcelada, conforme a necessidade' if self.tipo == 'bem' else 'O serviço é feito por demanda'
            self.cronograma = nome + (f', {resto}' if resto else '') + '.'
        elif t:
            if re.match(r'\d', t):
                self.cronograma = f'O cronograma é este: {t}.'
            elif re.match(r'(parcelada|serviço|em rotina)', t):
                self.cronograma = ('A entrega é ' if t.startswith('parcelada') else 'É ') + t + '.'
            else:
                self.cronograma = maiuscula(t) + '.'
            if inter and not e.intervalo_entre_entregas.nao_se_aplica and self.e.itens[0].quantidade != 1:
                self.cronograma += f' O intervalo é de {inter}.' if re.match(r'\d', inter) else f' O intervalo: {inter}.'
        else:
            self.cronograma = 'O cronograma das entregas é ' + self.q.aberto('cronograma', 'cronograma',
                                                                           'Em quantas entregas ou etapas, e com que intervalo?') + '.'
        for k, f in enumerate(e.entregas.lacunas):
            self.cronograma += f' {maiuscula(rotulo_da_lacuna(f))}: ' + self.q.aberto(rotulo_da_lacuna(f), f'entregas{k}', 'Sobre a entrega: ' + minuscula(pergunta_da_lacuna(f))) + '.'
        if e.intervalo_entre_entregas.nota:
            self.cronograma += ' ' + e.intervalo_entre_entregas.nota
        if M >= 5 and t:
            self.cronograma = entrega.cronograma(t, inter if not e.intervalo_entre_entregas.nao_se_aplica else '', self.tipo, self.cronograma)
            if 'em número a combinar' in self.cronograma:
                self.cronograma = self.cronograma.replace('em número a combinar', 'e o número de parcelas é ' + self.q.aberto('número', 'entregas9', 'Em quantas parcelas é a entrega? O pedido só diz que o número é a combinar.'))
            for k, f in enumerate(e.entregas.lacunas):
                self.cronograma += f' {maiuscula(rotulo_da_lacuna(f))}: ' + self.q.aberto(rotulo_da_lacuna(f), f'entregas{k}', 'Sobre a entrega: ' + minuscula(pergunta_da_lacuna(f))) + '.' if f'entregas{k}' not in self.cronograma else ''
        # prazo
        t = e.prazo.texto
        nome = {'bem': 'de entrega', 'servico': 'para começar', 'locacao': 'de entrega', 'imovel': 'de entrega'}[self.tipo]
        m = re.search(r'traz (dois|duas|três|quatro|\d+) prazos[^:]*:\s*(.+)', t)
        if m:
            self.prazo = 'O prazo é ' + self.q.escolher(' ou '.join(re.split(r', | e (?=\d)', m.group(2).rstrip('.'))), 'prazo',
                                                        f'O pedido traz {m.group(1)} prazos que não batem. Qual vale?',
                                                        re.split(r', | e (?=\d)', m.group(2).rstrip('.')))
        elif not t:
            extra = e.prazo.nota
            self.prazo = (extra + ' ' if extra and 'só seria' not in extra else '')
            if not extra or 'só seria' in extra:
                self.prazo = f'O prazo {nome} é ' + self.q.aberto('prazo', 'prazo', f'Qual é o prazo {nome}, e a partir de quando ele conta?') + '.'
        elif re.match(r'\d', t):
            executa = re.match(r'\d+ dias \w+ para (executar|começar)', t)
            if executa:
                t = re.sub(r' para (executar|começar)', '', t, count=1)
                nome = 'de execução' if executa.group(1) == 'executar' else 'para começar'
            self.prazo = f'O prazo {nome} é de {t}'
        elif self.emergencia and re.match(r'[Aa]té \d', t):
            self.prazo = 'O serviço dura ' + minuscula(t)
        elif re.match(r'(até|em)\b', t) and self.tipo == 'bem':
            self.prazo = 'A entrega ocorre ' + t
        else:
            self.prazo = maiuscula(t)
        self.prazo = ponto(self.prazo.strip())
        if M >= 5 and t and not m:
            self.prazo = entrega.prazo(t, self.prazo)
        for k, f in enumerate(e.prazo.lacunas):
            self.prazo += f' {maiuscula(rotulo_da_lacuna(f))}: ' + self.q.aberto('data ou prazo', f'prazo_falta{k}', 'Sobre o prazo do contrato: ' + minuscula(pergunta_da_lacuna(f))) + '.'
        # lugar
        t = e.endereco.texto.rstrip('.')
        self.local_falta = e.endereco.falta
        self.local = t or self.q.aberto('endereço', 'local', 'Qual é o endereço da entrega ou do serviço?')
        self.horario_vai_em = ''
        self.local_falta_o_da_entrega = bool(e.endereco.lacunas) and 'endereço da entrega' in ' '.join(e.endereco.lacunas).lower()
        if M >= 7 and self.local_falta_o_da_entrega and horario.procura(self.quem, '', e.data, 'sede')[0]:
            x = horario.procura(self.quem, '', e.data, 'sede')[0]
            self.local += f'. A entrega dos documentos é na {horario.ENDERECO_DE_OBRAS} (sugestão: é o endereço da secretaria no edital do {x.compra}, a última compra dela que foi lida)'
            return
        for k, f in enumerate(e.endereco.lacunas):
            self.local += '. O endereço da entrega é ' + self.q.aberto('endereço', f'local{k}', pergunta_da_lacuna(f))

    def _continuo(self):
        e = self.e
        unidades = ' '.join(i.unidade for i in e.itens)
        escopo = all(i.unidade in ('serviço', 'vaga', 'projeto') for i in e.itens)
        periodo = len(re.findall(r'\d{2}/\d{2}/\d{4}', e.prazo.texto)) >= 2
        self.periodo = periodo
        self.escopo = self.tipo == 'servico' and escopo
        self.continuo = bool(e.norma(r'10[67].*cont[íi]nu')) or (self.tipo in ('servico', 'locacao') and not (
            escopo or periodo or self.credenciamento or self.emergencia or self.srp))
        self.mensal = 'mês' in unidades

    def _vigencia(self):
        e = self.e
        textos = ' '.join(i.texto + '. ' + i.unidade for i in e.itens)
        fatos = ' '.join(f for a in e.anexos for f in a.fatos) + ' ' + e.texto_do_anexo
        extra = ' '.join(e.extras.values())
        q12 = next((i.quantidade for i in e.itens if i.unidade == 'mês'), None)
        n = motivo = None
        self.vigencia_dias = None
        self.sem_contrato = False
        if self.emergencia:
            m = re.search(r'[Aa]té (\d+) dias', e.prazo.texto)
            if m and int(m.group(1)) <= 365:
                self.vigencia_dias = int(m.group(1))
                self.vigencia = (f'O contrato vale por até {dias(self.vigencia_dias, "dias")}, ou até a licitação terminar, o que vier antes. '
                                 'Ele não pode ser prorrogado (Lei nº 14.133/2021, art. 75, VIII).')
            else:
                self.vigencia = ('O contrato vale por ' + self.q.aberto('prazo, de até 1 ano', 'vigencia', 'Por quanto tempo vale o contrato de emergência? O limite é 1 ano.')
                                 + ' e não pode ser prorrogado (Lei nº 14.133/2021, art. 75, VIII).')
            self.vigencia_curta = self.vigencia
            self.meses = None
            return
        if m := re.search(r'(\d+) meses de contrato', extra):
            n, motivo = int(m.group(1)), 'que é o prazo do pedido'
        elif m := re.search(r'por (\d+) meses', textos):
            n, motivo = int(m.group(1)), 'que é o período escrito no item'
        elif q12:
            n, motivo = int(q12), 'que é a quantidade de meses do pedido'
        elif m := re.search(r'vig[êe]ncia (?:do Contrato Administrativo |do contrato )?(?:será |é )?(?:por |de )?(\d+)\s*(?:\([^)]*\)\s*)?meses', fatos, re.I):
            n, motivo = int(m.group(1)), 'é o prazo do pedido em papel'
        elif self.srp:
            self.vigencia = ('A ata de registro de preços vale por 1 (um) ano, contado da publicação, e pode ser prorrogada por mais 1 (um) ano, '
                             'se o preço continuar vantajoso (Lei nº 14.133/2021, art. 84). Cada contrato ou nota de empenho que sair da ata '
                             'vale até o recebimento definitivo e o pagamento do que foi pedido.')
            self.vigencia_curta, self.meses = self.vigencia, 12
            return
        elif self.periodo:
            ds = re.findall(r'\d{2}/\d{2}/\d{4}', e.prazo.texto)
            self.vigencia = (f'O aluguel vai de {ds[0]} a {ds[1]}. O compromisso vale da ordem de fornecimento até a retirada do bem, o recebimento definitivo e o pagamento. '
                             'Não há prorrogação, porque a necessidade acaba com a data do evento.')
            self.vigencia_curta, self.meses, self.sem_contrato = self.vigencia, None, self.por_valor
            return
        elif m := re.search(r'(?:durante|para|por) (\d+) meses', e.entregas.texto + ' ' + e.motivo.texto):
            n, motivo = int(m.group(1)), 'que é o período da quantidade pedida'
        elif self.unica and self.por_valor:
            self.sem_contrato = True
            self.vigencia = ('A nota de empenho e a ordem de fornecimento ficam no lugar do contrato, porque a compra é dispensa por valor (Lei nº 14.133/2021, art. 95, I). '
                             'O compromisso vale do recebimento da ordem até o recebimento definitivo e o pagamento. Não há prorrogação, porque a entrega é única.')
            self.vigencia_curta, self.meses = self.vigencia, None
            return
        sugerida = n is None
        if sugerida:
            n = USO['vigencia']
            motivo = usos.origem(self.tipo, 'vigencia')[1]
        self.meses = n
        base = f'O contrato vale por {n} ({extenso(n)}) meses, contados da assinatura ({motivo if sugerida else "sugestão tirada do pedido: " + motivo.replace("que é ", "é ", 1)}).'
        if self.tipo == 'imovel':
            pro = (' Ele pode ser prorrogado por acordo entre as partes, enquanto a necessidade durar e o preço continuar vantajoso. '
                   'O aluguel segue também a Lei nº 8.245/1991.')
        elif self.continuo:
            oque = {'servico': 'o serviço é contínuo', 'locacao': 'o aluguel de equipamento segue a regra do serviço contínuo', 'bem': 'o fornecimento é contínuo'}[self.tipo]
            pro = (f' Ele pode ser prorrogado até o limite de 10 (dez) anos, porque {oque}, se a autoridade atestar que o preço continua vantajoso '
                   '(Lei nº 14.133/2021, arts. 106 e 107).')
        elif self.escopo:
            pro = ' Se o objeto não ficar pronto nesse prazo, a vigência é prorrogada até a conclusão (Lei nº 14.133/2021, art. 111).'
        elif self.credenciamento:
            pro = (' Ele pode ser prorrogado enquanto o credenciamento estiver aberto e a necessidade durar' + (', até o limite de 10 (dez) anos (Lei nº 14.133/2021, art. 107).' if M >= 5 else '.'))
            if self.continuo or e.norma('106 e 107'):
                pro = (' Ele pode ser prorrogado até o limite de 10 (dez) anos, porque o serviço é contínuo, se a autoridade atestar que o preço continua vantajoso '
                       '(Lei nº 14.133/2021, arts. 106 e 107).')
        else:
            pro = ' Não está prevista prorrogação.'
        if m := re.search(r'credenciamento aberto por (\d+) meses', extra):
            pro += f' O credenciamento fica aberto a novos interessados por {m.group(1)} ({extenso(int(m.group(1)))}) meses.'
        self.vigencia = base + pro
        self.vigencia_curta = self.vigencia

    # ---------------------------------------------------------------- quantidade e conta
    def _quantidades(self):
        e = self.e
        faltam = [i for i in e.itens if i.quantidade is None]       # todas numa pergunta só, por causa do limite de 5
        ditos = ' '.join(f'No item {i.numero}, o pedido diz: "{ponto(i.nota_da_quantidade)}"' for i in faltam if i.nota_da_quantidade)
        quais = f'do item {faltam[0].numero}' if len(faltam) == 1 else 'dos itens ' + ', '.join(str(i.numero) for i in faltam)
        for i in e.itens:
            if i.quantidade is None:
                i.q_texto = self.q.aberto('quantidade', 'quantidade0', f'Qual é a quantidade {quais}, e de que conta ela vem? {ditos}'.strip(), grupo='nao_bate' if ditos else 'falta')
            else:
                i.q_texto = inteiro(i.quantidade)
        qs = [i.quantidade for i in e.itens]
        self.soma_q = sum(qs) if None not in qs else None
        self.conta = Conta(self).monta()
        if M >= 5 and (m := re.search(r'(\d+) meses de contrato', ' '.join(e.extras.values()))):
            self.conta.insert(0, f'As quantidades são para {m.group(1)} meses, que é o prazo do contrato.')
        if M >= 4:
            self._unidade()
            varios = self.varias or bool(re.search(r'\b(?:dois|três|quatro|cinco|seis|\d+) órgãos', e.motivo.texto))
            if varios and 'memoria' in self.q.todas:
                p, o, g = self.q.todas['memoria']
                self.q.todas['memoria'] = (p + ' E quanto cabe a cada órgão?', o, g)

    def _unidade(self):
        """Item pedido em unidade, vendido em caixa, com uma quantidade que não fecha caixas."""
        for i in self.e.itens:
            m = re.search(r'caixa com (?:pelo menos |no mínimo )?(\d+)', i.texto)
            if m and i.unidade == 'unidade' and i.quantidade and i.quantidade % int(m.group(1)):
                n = int(m.group(1))
                a = int(i.quantidade // n)
                self.q.faz('unidade', f'A compra do item {i.numero} é por unidade ou por caixa? O pedido traz {inteiro(i.quantidade)} unidades, e a caixa tem {n}. São {inteiro(a)} caixas e sobra.',
                           ['Por unidade', f'Por caixa: {inteiro(a + 1)} caixas'], 'nao_bate')
                self.conta.append(f'O item {i.numero} é pedido em unidade, e a caixa tem {n}. A compra é por [ESCOLHER, {{{{unidade}}}}: unidade ou caixa].')

    def frases_do_motivo(self):
        from leitura import frases
        fs = [ponto(f) for f in frases(self.e.motivo.texto)]
        return [entrega.com_sujeito(f) for f in fs] if M >= 5 else fs

    # ---------------------------------------------------------------- preço
    def _precos(self):
        e, q = self.e, self.q
        self.sem_custo = e.sem_custo
        self.sigilo = bool(e.sigilo and e.sigilo.texto)
        self.preco_diverge = False
        if self.sem_custo:
            self.total_texto, self.totais = 'sem custo para a prefeitura', []
            return
        soma, inteira = 0, True
        origens = [o for _, o in e.total.alternativas]
        contas = []
        for i in e.itens:
            grupo = 'grupo todo' in i.unitario.nota
            i.mes = 'por mês' in i.unitario.nota
            if i.unitario.diverge or i.total.diverge:
                self.preco_diverge, inteira = True, False
                for k, (v, _) in enumerate(i.unitario.alternativas):
                    if i.quantidade and k < len(i.total.alternativas):
                        dito = i.total.alternativas[k][0]
                        if abs(v * i.quantidade - dito) > 0.011:
                            contas.append(f'No item {i.numero}, {brl(v)} vezes {inteiro(i.quantidade)} dá {brl(round(v * i.quantidade, 2))}, e a entrada diz {brl(dito)}.')
                continue
            if i.unitario.valor is None:
                inteira = False
                continue
            if grupo:
                certo = i.total.valor
                if self.meses and certo and abs(i.unitario.valor * self.meses - certo) > 0.011:
                    contas.append(f'No item {i.numero}, {brl(i.unitario.valor)} por mês, em {self.meses} meses, não dá {brl(certo)}.')
            else:
                certo = round(i.unitario.valor * i.quantidade, 2) if i.quantidade is not None else i.total.valor
                if i.total.valor is not None and certo is not None and abs(certo - i.total.valor) > 0.011:
                    contas.append(f'No item {i.numero}, {brl(i.unitario.valor)} vezes {inteiro(i.quantidade)} dá {brl(certo)}, e a entrada diz {brl(i.total.valor)}.')
            soma += certo or 0
        self.soma = round(soma, 2) if inteira else None
        alts = e.total.alternativas
        self.totais = [v for v, _ in alts]
        sem_origem = [f'A entrada não diz de onde saiu {m.group(0)}.' for f in e.fontes.lacunas if (m := re.search(r'R\$ [\d.]+,\d\d', f))]
        sem_origem += [f'A entrada não diz de onde saiu o preço do {m.group(1)}.' for f in e.fontes.lacunas if (m := re.search(r'[Pp]ara o (\w+), VAZI', f))]
        if len(alts) > 1 or self.preco_diverge:
            opcoes = [brl(v) + (f', {o}' if o else '') for v, o in alts]
            aviso = ''
            if self.soma is not None:
                aviso = f' A soma dos itens dá {brl(self.soma)}.'
            q.faz('preco', ' '.join(('A entrada traz mais de um valor para a compra. Qual vale?' + aviso + ' ' + ' '.join(contas + sem_origem)).split()), opcoes, 'nao_bate')
            self.preco_diverge = True
            self.total_texto = f'[ESCOLHER, {{{{preco}}}}: {" ou ".join(brl(v) for v, _ in alts)}]'
        elif alts:
            v = alts[0][0]
            if contas or (self.soma is not None and abs(self.soma - v) > 0.011):
                extra = f' A soma dos itens dá {brl(self.soma)}, e o total escrito é {brl(v)}.' if self.soma is not None and abs(self.soma - v) > 0.011 else ''
                self.total_texto = q.escolher(f'{brl(v)} ou {brl(self.soma or v)}', 'preco', 'A conta do preço não fecha. ' + ' '.join(contas) + extra + ' Qual valor vale?')
                self.preco_diverge = True
            else:
                from numeros import reais_extenso
                self.total_texto = f'{brl(v)} ({reais_extenso(v)})'
        else:
            self.total_texto = q.aberto('valor total', 'preco', 'Qual é o valor estimado da compra, e de onde ele saiu?')
        if self.sigilo and M < 4:      # a entrada já diz que a secretaria quer o sigilo
            q.faz('sigilo', f'O orçamento fica em sigilo até o julgamento? O valor na entrada é {brl(self.totais[0]) if self.totais else "desconhecido"}, e ele não foi escrito nos documentos.',
                  ['Sim', 'Não, escrever o valor'], 'nao_bate')
        self._fontes()

    def _fontes(self):
        e, q = self.e, self.q
        ns = [i.quantos_precos for i in e.itens if i.quantos_precos]
        self.fontes = maiuscula(ponto(e.fontes.texto)) if e.fontes.texto else ''
        if self.inexigibilidade and self.fontes:       # fornecedor único: a prova do preço é a nota fiscal dele, e não três cotações
            self.fontes_incompletas = self.poucos = False
            self._preco_velho()
            return
        incompleta = e.fontes.falta or (e.fontes.lacunas and not (self.preco_diverge and all('ara ' in f for f in e.fontes.lacunas)))
        laudo = any('laudo' in f.lower() for f in e.fontes.lacunas)
        if incompleta and not laudo:
            if e.fontes.falta:
                q.faz('fontes', 'De onde saíram os preços? Falta a lista das fontes, com a data de cada uma.')
            else:
                q.faz('fontes', 'Falta a lista dos preços pesquisados, com a data de cada um. Ela está no processo?', ['Sim', 'Não'])
        self.fontes_incompletas = bool(incompleta and not laudo)
        if ns and min(ns) < 3 and e.menos_de_3.falta:
            q.faz('menos3', f'A estimativa usa {"um preço só" if min(ns) == 1 else str(min(ns)) + " preços"}, e a regra pede três. A justificativa foi aprovada (Decreto 826/2023, art. 6º, § 6º)?',
                  ['Sim', 'Não'], 'lei')
        self.poucos = bool(ns and min(ns) < 3 and e.menos_de_3.falta)
        self._preco_velho()

    def _preco_velho(self):
        """Preço de mais de 6 meses antes da compra."""
        e, q, velhas = self.e, self.q, []
        self.velho = ''
        limite = soma_meses(e.data, -6)
        for m in re.finditer(r'\d{2}/\d{2}/\d{4}', e.fontes.texto):
            if data_br(m.group()) < limite:
                velhas.append(m.group())
        for m in re.finditer(r'(?:de|em) (' + '|'.join(MESES) + r') de (\d{4})', e.fontes.texto):
            if (int(m.group(2)), MESES[m.group(1)]) < (limite.year, limite.month):
                velhas.append(f'{m.group(1)} de {m.group(2)}')
        velhas = [v for v in velhas if not re.search(r'(?:aditivo|acordo)[^.]{0,40}' + re.escape(v), e.fontes.texto)]
        if velhas:
            self.velho = ' e '.join(velhas)
            if not self.inexigibilidade:
                q.faz('velho', f'Há preço de {self.velho}, mais de 6 meses antes da compra. Ele foi atualizado ou justificado (Decreto 826/2023, art. 5º)?',
                      ['Sim', 'Não'], 'lei', f' O preço de {self.velho} tem mais de 6 meses. Antes da aprovação, ele precisa ser atualizado ou justificado (Decreto Municipal nº 826/2023, art. 5º).')

    def linhas_de_preco(self):
        """[(item, unidade, quantidade, unitário, total)] já em texto."""
        saida = []
        for i in self.e.itens:
            if i.unitario.diverge:
                u, t = f'[{i.unitario.ou()}]', f'[{i.total.ou()}]'
            else:
                u = brl(i.unitario.valor) if i.unitario.valor is not None else '[PREENCHER, {{preco}}: preço]'
                t = brl(i.total.valor) if i.total.valor is not None else '[PREENCHER, {{preco}}: total]'
                if M >= 4 and self.preco_diverge and len(self.e.itens) == 1:        # a tabela não crava um preço que a frase de cima deixa em dúvida
                    u, t = '[PREENCHER, {{preco}}: preço]', self.total_texto
            saida.append((str(i.numero), i.texto, i.unidade, i.q_texto, u, t))
        return saida

    # ---------------------------------------------------------------- estudo
    def _estudo(self):
        e, q, b = self.e, self.q, self.e.estudo_bruto
        self.tem_estudo_proprio = e.quer_estudo
        baixa = b.lower()
        num_est = re.search(r'(\d{3}/\d{4})', b)
        dados = [f for a in e.anexos if 'estudo' in a.nome.lower() for f in a.fatos]
        dados_txt = (' Confira estes dados dele. ' + ' '.join(re.sub(r'^(\w+) dele', r'\1 do estudo', f) for f in dados)) if dados else ''
        direta = 'I' if (self.dispensa or self.inexigibilidade) else 'IV' if 'padronizad' in baixa else 'I'
        if e.quer_estudo:
            q.fracas.add('estudo')
            self.estudo = 'A necessidade, a conta das quantidades e a escolha da solução estão no estudo técnico preliminar desta compra, que acompanha este termo de referência.'
            if num_est and 'reaproveitar' in baixa:
                q.faz('estudo', f'A secretaria queria reaproveitar o estudo {num_est.group(1)}. Um estudo novo foi escrito para esta compra. Vale o novo?' + dados_txt,
                      ['Sim, vale o novo', 'Não, vale o antigo'], 'lei', f' O estudo {num_est.group(1)}, de outra compra, não foi reaproveitado.')
                self.estudo += '{{aviso:estudo}}'
            if self.credenciamento and 'não existe ainda' not in baixa:
                q.faz('estudo', 'O credenciamento já tem um estudo aprovado, ou vale o que foi escrito agora?', ['Vale o escrito agora', 'Já existe, nº ____'], 'lei')
        elif self.emergencia:
            self.estudo = ('O estudo técnico preliminar não foi feito. Ele é dispensável na emergência (Decreto Municipal nº 832/2023, art. 4º, § 2º, IV), '
                           'e o tempo de fazer o estudo deixaria o serviço parado.')
        elif num_est:
            n = num_est.group(1)
            self.estudo = (f'Esta compra usa o estudo técnico preliminar nº {n}, feito para uma compra anterior. O reaproveitamento é permitido quando o estudo atende a necessidade por inteiro '
                           f'e a autoridade aprova a justificativa (Decreto Municipal nº 832/2023, art. 4º, § 1º, III). Aprovação: ')
            self.estudo += q.aberto('cargo e data', 'estudo', f'O estudo {n} atende esta compra por inteiro, e a autoridade aprovou o uso dele?{dados_txt}', ['Sim, em __/__/____', 'Não'], 'lei') + '.'
        elif re.match(r'feito', baixa):
            self.estudo = 'A necessidade está demonstrada no estudo técnico preliminar nº ' + q.aberto('número do estudo', 'estudo', 'O estudo técnico foi feito, segundo o pedido. Qual é o número dele?') + '.'
        elif re.match(r'(dispensado|não feito)', baixa):
            m = re.search(r'(?:justificativa: |não feito, )(.+?)(?:\.|$)', b, re.I)
            porque = m.group(1) if m else ''
            porque = re.sub(r'^por ser ', 'é ', re.sub(r'^pel[oa] ', '', porque))
            frase = f'O motivo é este: {porque}.' if porque else 'O motivo é que a compra é direta, sem disputa.'
            self.estudo = (f'O estudo técnico preliminar não foi feito. {frase} O decreto municipal permite não fazer o estudo nesse caso, com justificativa aprovada pela autoridade '
                           f'(Decreto Municipal nº 832/2023, art. 4º, § 1º, {direta}). Aprovação: ')
            self.estudo += q.aberto('cargo e data', 'estudo', 'A autoridade aprovou a justificativa para não fazer o estudo técnico?', ['Sim, em __/__/____', 'Não'], 'lei') + '.'
        else:
            self.estudo = ('A fundamentação completa está no estudo técnico preliminar ou na justificativa aprovada para não fazer esse estudo (Decreto Municipal nº 832/2023, art. 4º, § 1º, I): '
                           + q.aberto('número do estudo ou da aprovação', 'estudo', 'Há estudo técnico desta compra, ou justificativa aprovada para não fazer?',
                                      ['Há estudo, nº ____', 'Há justificativa aprovada', 'Nenhum dos dois']) + '.')

    # ---------------------------------------------------------------- verba
    def _dotacao(self):
        e, q = self.e, self.q
        bruto = e.dotacao_bruta
        limpo = re.sub(r',? como está escrito', '', e.dotacao.texto).rstrip('.')
        self.dotacao_aberta = False
        if self.srp:
            nat = re.search(r'natureza (\d[\d.]+(?:[- ]\d{2}\b)?)', bruto)
            self.dotacao = ('A compra é por registro de preços. A dotação orçamentária é indicada no momento da contratação, antes de assinar o contrato ou emitir a nota de empenho '
                            '(Decreto Municipal nº 846/2023, art. 18).')
            if nat:
                self.dotacao += f' A natureza de despesa prevista é {nat.group(1)}.'
            return
        if e.dotacao.nao_se_aplica or self.sem_custo:
            self.dotacao = 'Não há dotação a indicar, porque a contratação não gera gasto para a prefeitura.' + (' Também não gera receita.' if 'receita' in bruto else '')
            return
        # cada origem fala de um código. Se duas origens dão códigos diferentes, a verba não bate
        blocos = re.findall(r'(.*?)\[([^\]]+)\]', bruto)
        if not blocos or 'A minuta do contrato diz' in bruto:
            blocos = [(f, '') for f in e.dotacao.notas] or [(bruto, '')]

        def fontes(s):
            return set(re.findall(r'(?<![\d.])\d{7,9}(?![\d.])', re.sub(r'\d{4}\.\d{2}\.[\d.]+', '', s))) - set(re.findall(r'(?<!\d)[34]\d{7}(?!\d)(?=,)', s))

        grupos = [(fontes(s), o, s) for s, o in blocos if fontes(s)]
        diverge = len(grupos) > 1 and len({frozenset(g[0]) for g in grupos}) > 1
        problemas = []
        if e.dotacao.falta and not diverge:
            nota = f' {e.dotacao.nota}' if e.dotacao.nota else ''
            q.faz('dotacao', f'Qual é a dotação orçamentária (código, natureza e fonte)?{nota} Há verba da União?')
            self.dotacao = 'A despesa corre pela dotação ' + '[PREENCHER, {{dotacao}}: código, natureza e fonte].'
            if M >= 5 and (m := re.search(r'(duas|três) fontes, (.*\d.*)$', e.dotacao.nota)):
                self.dotacao += f' O pedido já traz as fontes: {ponto(m.group(2))}'
            self.dotacao_aberta = True
            return
        if diverge:
            so_fonte = not limpo or all(not re.search(r'\d\.\d', g[2]) for g in grupos[1:])
            if limpo and so_fonte:
                fs = [sorted(g[0])[0] for g in grupos]
                base = re.sub(r'[.,]?\s*[Ff]onte.*$', '', limpo).strip()
                q.sugestoes['dotacao'] = f'{fs[0]} (sugestão: é a fonte que está no {grupos[0][1]}. O {grupos[1][1]} traz {fs[1]})'
                self.dotacao = f'A despesa corre pela dotação {base}, fonte ' + q.escolher(' ou '.join(fs), 'dotacao', 'A fonte do dinheiro aparece com dois números. Qual vale?',
                                                                                         [f'{f}, {g[1]}' for f, g in zip(fs, grupos)]) + '.'
            else:
                textos = [ponto(re.sub(r'^,?\s*e\s+', '', s.strip().strip(','))) for _, _, s in grupos]
                q.sugestoes['dotacao'] = textos[0].rstrip('.') + f' (sugestão: é a que está no {grupos[0][1] or "pedido"}. Outro papel traz outra: {textos[1].rstrip(".")})'
                q.faz('dotacao', 'A dotação aparece de dois jeitos. Qual vale?', [(f'{o}: ' if o else '') + t.rstrip('.') for (_, o, _), t in zip(grupos, textos)], 'nao_bate')
                self.dotacao = 'A despesa corre pela dotação [ESCOLHER, {{dotacao}}: código, natureza e fonte].'
            self.dotacao_aberta = True
        else:
            self.dotacao = f'A despesa corre pela dotação {limpo}.'
        for f in {x for g in grupos for x in g[0]}:
            if len(f) != 8:
                problemas.append(f'A fonte {f} tem {len(f)} algarismos, e a de Contagem tem 8.')
        natureza = re.findall(r'natureza\s+([\d.]+)', limpo) + re.findall(r'\.\d{4}\.(\d{8})\b|-(3\d{7})-', limpo)
        natureza = [n if isinstance(n, str) else ''.join(n) for n in natureza]
        for n in natureza:
            d = re.sub(r'\D', '', n)
            if d[2:4] in ('50', '60'):
                problemas.append(f'A natureza {n} é de repasse a entidade, e não de compra.')
        if limpo and not natureza and not diverge:
            problemas.append('A natureza de despesa parece incompleta. Ela tem pelo menos 6 algarismos.')
        if problemas:
            if diverge:
                t, o, g = q.todas['dotacao']
                q.todas['dotacao'] = (t + ' ' + ' '.join(sorted(problemas)), o, g)
            else:
                q.faz('dotacao', ' '.join(sorted(problemas)) + f' O pedido traz "{limpo}". Qual é a dotação certa?', None, 'nao_bate')
                q.sugestoes['dotacao'] = f'{limpo} (sugestão: é a do pedido. ' + ' '.join(sorted(problemas)).rstrip('.') + ')'
                self.dotacao = 'A despesa corre pela dotação [ESCOLHER, {{dotacao}}: código, natureza e fonte].'
                self.dotacao_aberta = True

    # ---------------------------------------------------------------- plano anual
    def _plano_do_termo(self):
        """Mudança 4: a linha do plano é parte do estudo. No termo ela só entra quando o pedido a traz, e não gasta pergunta."""
        self.plano_no_termo = self.plano
        if M < 4:
            return
        limpo = re.split(r' (?:Conferir na|Número da linha:) ', self.plano.replace('{{aviso:plano}}', ''))[0]
        self.plano_no_termo = '' if 'PREENCHER' in limpo else limpo
        if not self.e.quer_estudo:
            self.q.todas.pop('plano', None)

    def _plano(self):
        e, q, t = self.e, self.q, self.e.plano.texto.rstrip('.')
        self.fora_do_plano = bool(re.search(r'não está no plano', t))
        if self.fora_do_plano:
            q.fracas.add('plano')
        partes = [p.strip() for p in t.split('|')]
        if self.fora_do_plano:
            porque = re.sub(r'^.*?não está no plano[.,]?\s*', '', t)
            self.plano = 'A compra não está no plano de contratações anual.' + (f' O motivo é este: {ponto(minuscula(porque))}' if porque else '')
            self.plano += ' Por isso ela pede a revisão do plano e a aprovação do Secretário Municipal de Planejamento e Gestão (Decreto Municipal nº 1.316/2024, art. 14, parágrafo único).'
            q.faz('plano', 'A compra está fora do plano anual. O Secretário de Planejamento já aprovou (Decreto 1.316/2024, art. 14)?', ['Sim', 'Não'], 'lei')
            if M < 4:
                self.plano += ' Situação da aprovação: [PREENCHER, {{plano}}: data].'
            return
        if M >= 6 and (dito := re.search(r'está no plano\b(?:[^.]*?plano)? de (\d{4})( da [A-ZÀ-Ú][\wÀ-ú]+)?', e.plano.nota or '')) and (e.plano.falta or not t):
            # a lei pede dizer que está no plano. O número da linha ninguém pede
            self.plano = f'A compra está no plano de contratações anual de {dito.group(1)}{dito.group(2) or ""}, segundo o pedido.'
            if int(dito.group(1)) != self.ano:
                q.do_resto.add('plano')
                q.faz('plano', f'O pedido cita o plano anual de {dito.group(1)}, e a compra é de {self.ano}. Ela está também no plano de {self.ano}?', ['Sim', 'Não, porque ____'], 'nao_bate')
                self.plano += ' Conferir na {{plano}}.'
            return
        if M >= 6 and (e.plano.falta or not t):
            nota = f' {e.plano.nota}' if e.plano.nota else ''
            self.plano = 'Previsão no plano de contratações anual: ' + q.aberto('plano anual em que a compra está, ou o motivo de não estar', 'plano', f'A compra está no plano anual?{nota}',
                                                                              ['Está, no plano de ____', 'Não está, porque ____']) + '.'
            return
        if e.plano.falta or not t:
            nota = f' {e.plano.nota}' if e.plano.nota else ''
            self.plano = 'Linha da compra no plano de contratações anual: ' + q.aberto('ano e número da linha', 'plano', f'A compra está no plano anual? Qual é a linha?{nota}',
                                                                                    ['Está, linha ____', 'Não está']) + '.'
            return
        if len(partes) > 2:
            cabeca = f'{partes[0]}, {partes[1] if re.search("ite[mn]", partes[1]) else "linha " + partes[1]}, {", ".join(partes[2:])}'
        else:
            cabeca = t
        if re.match(r'(Está|O )', cabeca):
            self.plano = cabeca.replace('Está', 'A compra está', 1) + '.'
        elif re.match(r'\d{4}', cabeca):
            self.plano = f'A compra está no plano de contratações anual de {cabeca}.'
        else:
            self.plano = f'A compra está no {cabeca}.'
        duvidas, avisos = [], []
        for f in e.plano.lacunas if M < 6 else [x for x in e.plano.lacunas if 'número da linha' not in x]:
            duvidas.append(pergunta_da_lacuna(re.sub(r', e a compra saiu.*', '', f)).replace('da linha?', 'da linha desta compra no plano anual?'))
        if e.plano.nota and 'ligação' in e.plano.nota:
            duvidas.append(f'Ninguém escreveu que a linha do plano "{cabeca}" é desta compra. É ela mesma?')
            avisos.append('O pedido não liga esta linha a esta compra, e a ligação precisa ser confirmada antes da aprovação.')
        elif e.plano.nota:
            duvidas.append(e.plano.nota)
        m = re.search(r'\b(20\d\d)\b', t)
        if m and int(m.group(1)) != self.ano and not re.search(r'/' + m.group(1), t):
            duvidas.append(f'O plano é de {m.group(1)}, e a compra é de {self.ano}. A linha ainda vale?')
            avisos.append(f'O plano é de {m.group(1)}, e a compra é de {self.ano}. Antes da aprovação, falta confirmar que a linha ainda vale.')
        v = Valor(e.plano_valor.bruto)
        if v.valor and self.totais and v.valor < min(self.totais) - 0.01 and not self.sigilo:
            duvidas.append(f'A linha do plano prevê {brl(v.valor)}, menos que o valor da compra. O plano foi ajustado?')
            avisos.append(f'A linha do plano prevê {brl(v.valor)}, menos que o valor da compra, e o plano precisa de ajuste antes da aprovação.')
        if duvidas:
            self.plano += ' ' + ('Número da linha: [PREENCHER, {{plano}}: número].' if any('número da linha' in d for d in duvidas) else 'Conferir na {{plano}}.')
            q.faz('plano', ' '.join(duvidas), None, 'lei', ' ' + ' '.join(d for d in avisos if d) if any(avisos) else '')
            self.plano += '{{aviso:plano}}'

    # ---------------------------------------------------------------- norma do objeto
    def _regulado(self):
        e, q, r = self.e, self.q, self.e.regulado
        self.regulado = []
        if r.nao_se_aplica:
            return
        if r.falta and not r.lacunas:
            if not e.cabe('regulado'):
                return
            q.faz('regulado', 'Este objeto precisa de registro, licença ou alvará próprio? Qual?', ['Não', 'Sim: ____'])
            self.regulado = ['Registro, licença ou alvará próprio do objeto: [PREENCHER, {{regulado}}: qual, ou "nenhum"].']
            return
        if r.texto:
            self.regulado = [r.texto.rstrip('.')]
        if r.lacunas:
            q.faz('regulado', ' '.join(pergunta_da_lacuna(f) for f in r.lacunas))
            q.fortes.add('regulado')
            self.regulado.append('Licença exigida: [PREENCHER, {{regulado}}: qual]')
        elif re.search(r'fala também', r.nota):
            m = re.search(r'fala também em (.+?)\.', r.nota)
            q.faz('regulado', f'O pedido fala também em {m.group(1)}. Ele vale para este produto?', ['Sim', 'Não'], 'nao_bate',
                  f' O pedido fala também em {m.group(1)}, e falta confirmar se ele vale para este produto.')
        elif re.search(r'não (está|diz)', r.nota):
            q.faz('norma', f'A empresa e o objeto devem cumprir esta exigência: {minuscula(self.regulado[0])}. Qual é a norma que pede isso?',
                  aviso=f' O pedido não diz qual norma pede esta exigência: {minuscula(self.regulado[0])}.')
        elif r.nota:        # norma citada só no pedido em papel
            m = re.search(r'cita as? (.+?)\.?$', r.nota)
            if m:
                q.faz('norma', f'O pedido em papel cita as normas {m.group(1)}. Elas ainda valem para este produto?', ['Sim', 'Não'], 'lei',
                      f' O pedido em papel cita as normas {m.group(1)}, e falta confirmar se elas ainda valem.')

    # ---------------------------------------------------------------- anexos
    def _anexos(self):
        """Põe cada fato do anexo na parte certa, por palavra. Fato que fala do próprio papel não vai para o texto."""
        self.fatos = {k: [] for k in ('requisito', 'qualificacao', 'pagamento', 'preco', 'escolha', 'local')}
        self.exclusividade = None
        for a in self.e.anexos:
            baixo = (a.nome + ' ' + a.tipo).lower()
            if 'estudo' in a.nome.lower() or 'consumo' in baixo:
                continue
            for f in a.fatos:
                if re.match(r'(O DFD|Diz que o (?:estudo|plano)|Diz em um|Em \d{4} a|O nome|Mandam)', f) or re.search(r'com nome e matrícula|gestor e o fiscal', f):
                    continue
                if re.search(r'só a |único|exclusiv', f):
                    self.fatos['escolha'].append(maiuscula(re.sub(r'^Diz que ', '', f)))
                    self.exclusividade = a
                elif re.search(r'atestado|capacidade técnica', f, re.I):
                    self.fatos['qualificacao'].append(f)
                elif re.search(r'\d+% em \d+ dias', f):
                    self.fatos['pagamento'].append(f)
                elif re.search(r'R\$|cotaç|[Mm]édia|[Pp]reço', f):
                    self.fatos['preco'].append(f)
                elif re.search(r'vigência', f, re.I):
                    continue
                elif re.search(r'[Ll]ocais podem|unidades, .*total|vagas por unidade', f):
                    if 'podem' in f:
                        self.fatos['local'].append(f)
                elif re.search(r'[Aa]prova', f):
                    self.fatos['escolha'].append(f'O documento "{a.nome}" {minuscula(f)}')
                else:
                    self.fatos['requisito'].append(f)
            if a.nao_publicado and 'judici' not in baixo:
                self.q.faz('anexo_' + a.nome, f'O documento "{a.nome}" está no processo? O pedido fala dele, e ele não veio.', ['Sim', 'Não'], 'lei',
                           f' O documento "{a.nome}", citado no pedido, precisa estar no processo.')
                if a is self.exclusividade:       # a prova do fornecedor único decide o caminho da compra
                    self.q.todas['exclusividade'] = self.q.todas.pop('anexo_' + a.nome)
                    self.q.avisos['exclusividade'] = self.q.avisos.pop('anexo_' + a.nome)
        self.fabricante = bool(self.e.norma(r'art\. 41, I')) or bool(re.search(r'\b(?:Microsoft|MMT-)', ' '.join(i.texto for i in self.e.itens)))

    # ---------------------------------------------------------------- escolha da empresa
    def _forma(self):
        e, q, b = self.e, self.q, self.e.base
        lim_eng, lim = do_ano(DISPENSA, self.ano)
        limite = lim_eng if self.engenharia else lim
        vs = self.totais
        F = []
        if self.por_valor:
            inc = 'I' if self.engenharia else 'II'
            F.append(f'A empresa é escolhida por dispensa de licitação em razão do valor, com aviso eletrônico (Lei nº 14.133/2021, art. 75, {inc}, e Decreto Municipal nº 875/2023). Vence o menor preço'
                     + (' por item.' if len(e.itens) > 1 else '.'))
            if vs and all(v < limite for v in vs):
                F.append(f'O valor estimado fica abaixo do limite de {brl(limite)}, que vale em {self.ano}.')
            elif vs:
                q.faz('limite', f'O valor da compra passa do limite da dispensa, que é {brl(limite)} em {self.ano}. A compra muda para licitação?', ['Sim', 'Não, o valor é ____'], 'nao_bate')
                F.append(f'O limite da dispensa em {self.ano} é {brl(limite)}. Conferir na {{{{limite}}}}.')
            q.faz('ramo', 'Quanto a unidade já gastou neste ano com compras do mesmo ramo? A soma com esta compra '
                  f'precisa ficar abaixo de {brl(limite)}.', ['Fica abaixo', 'Passa'], 'lei')
            F.append('O limite conta a soma do que a unidade já gastou no ano com o mesmo ramo (Lei nº 14.133/2021, art. 75, § 1º). Conferir na {{ramo}}.')
            if M >= 5:
                F.append(f'A disputa é só para microempresa e empresa de pequeno porte, porque {"cada item" if len(e.itens) > 1 else "o valor"} não passa de {brl(do_ano(PEQUENA, self.ano))} (Lei Complementar nº 123/2006, arts. 48, I, e 49, IV).')
            else:
                F.append('A compra é feita, de preferência, de microempresa ou empresa de pequeno porte (Lei Complementar nº 123/2006, art. 49, IV).')
        elif self.emergencia:
            F.append('A empresa é escolhida por dispensa de licitação, por emergência (Lei nº 14.133/2021, art. 75, VIII). Vence o menor preço.')
            F.append('A contratação é só para manter o serviço enquanto a licitação não termina. Os preços seguem os do mercado, e a prefeitura precisa concluir a licitação ' + ('e apurar se algum agente público deu causa à emergência ' if M >= 5 else '') + '(Lei nº 14.133/2021, art. 75, § 6º).')
            q.faz('emergencia', 'A licitação que vai substituir este contrato já foi aberta? Qual é o número do processo?', None, 'lei')
            if e.cabe('emergencia'):
                F.append('Processo da licitação em andamento: [PREENCHER, {{emergencia}}: número].')
        elif self.inexigibilidade:
            inc = (re.search(r'74, (I{1,3}|IV|V)\b(?:, ([a-h]))?', b) or [None, ''])
            letra = inc.group(2) if hasattr(inc, 'group') else ''
            inc = inc.group(1) if hasattr(inc, 'group') else ''
            self.inciso74 = inc
            cita = f'Lei nº 14.133/2021, art. 74, {inc}' + (f', "{letra}"' if letra else '')
            if inc == 'I':
                F.append(f'A contratação é direta, por inexigibilidade de licitação, porque só um fornecedor vende o produto ({cita}). A escolha da empresa vem dessa exclusividade.')
                F += self.fatos['escolha']
                F.append('A exclusividade se prova com atestado, contrato, declaração do fabricante ou outro documento idôneo (Lei nº 14.133/2021, art. 74, § 1º).')
                if not self.exclusividade:
                    q.faz('exclusividade', 'A prova de que o fornecedor é o único está no processo?', ['Sim', 'Não'], 'lei')
            elif inc == 'III':
                F.append(f'A contratação é direta, por inexigibilidade de licitação, porque o serviço é técnico, intelectual e feito por empresa de notória especialização ({cita}). A escolha da empresa vem dessa especialização.')
                F += [f for f in self.frases_do_motivo() if re.search(r'único|autorizad|especializ', f)]
                q.faz('exclusividade', 'Os documentos que provam a notória especialização da empresa estão no processo (Lei 14.133, art. 74, § 3º)?', ['Sim', 'Não'], 'lei',
                      ' Os documentos que provam a notória especialização precisam estar no processo (Lei nº 14.133/2021, art. 74, § 3º).')
                F.append('A empresa não pode passar o serviço a outra nem trocar os profissionais que justificaram a escolha (Lei nº 14.133/2021, art. 74, § 4º).')
            elif inc == 'V':
                F.append(f'A contratação é direta, por inexigibilidade de licitação, porque a localização e as características do imóvel tornam necessária a escolha dele ({cita}).')
                F += [f for f in self.frases_do_motivo() if re.search(r'imóvel|lugar|tamanho', f)]
                if M >= 4:
                    F.append('A lei pede três documentos no processo (Lei nº 14.133/2021, art. 74, § 5º): a avaliação prévia do imóvel, a certidão de que não há imóvel público vago que sirva e a justificativa de por que tem de ser este imóvel.')
                q.faz('imovel', 'Estes três documentos estão no processo: o laudo de avaliação, a certidão de que não há imóvel público vago que sirva e a justificativa da escolha deste imóvel?',
                      ['Sim, os três', 'Falta: ____'], 'lei')
                F += [] if M >= 4 else ['A lei pede três documentos no processo (Lei nº 14.133/2021, art. 74, § 5º): a avaliação prévia do imóvel [PREENCHER, {{imovel}}: data], '
                         'a certidão de que não há imóvel público vago que sirva [PREENCHER, {{imovel}}: data] e a justificativa de por que tem de ser este imóvel [PREENCHER, {{imovel}}: data].']
            else:
                F.append(f'A contratação é direta, por inexigibilidade de licitação ({cita or "Lei nº 14.133/2021, art. 74"}).')
            if inc != 'V':
                F.append('O preço se prova com nota fiscal ou contrato do mesmo fornecedor com outro cliente, de até 1 (um) ano antes (Lei nº 14.133/2021, art. 23, § 4º).')
                q.faz('prova_preco', 'As notas fiscais ou contratos do fornecedor com outros clientes, de até 1 ano, que provam o preço, estão no processo?'
                      + (f' A entrada só traz a proposta dele, de {self.velho}.' if self.velho else ''), ['Sim', 'Não'], 'lei')
        elif self.credenciamento:
            incisos = sorted(set(re.findall(r'79, (I{1,3}|IV)\b', b)), key=len)
            nomes = {'I': 'contratação de vários ao mesmo tempo, em condições iguais', 'II': 'escolha feita por quem usa o serviço', 'III': 'mercado com preço que muda o tempo todo'}
            base79 = f'art. 79, {incisos[0]}' if len(incisos) == 1 else 'art. 79'
            F.append(f'A contratação é por credenciamento (Lei nº 14.133/2021, art. 74, IV, e {base79}, e Decreto Municipal nº 855/2023). Todo interessado que cumpre as exigências é credenciado. Não há disputa de preço, porque o valor é o mesmo para todos.'
                     if not self.sem_custo else
                     f'A contratação é por credenciamento (Lei nº 14.133/2021, art. 74, IV, e {base79}, e Decreto Municipal nº 855/2023). Todo interessado que cumpre as exigências é credenciado. Não há disputa de preço, porque não há pagamento.')
            regra = self.e.extras.get('quem_escolhe_a_clinica') or next((v for k, v in e.extras.items() if k.startswith('quem_escolhe')), '')
            if len(incisos) > 1:
                q.faz('credenciamento', 'A entrada cita mais de uma hipótese de credenciamento do art. 79 da Lei 14.133. Qual vale?', [f'inciso {i}, {nomes[i]}' for i in incisos], 'nao_bate')
                q.sugestoes['credenciamento'] = f'art. 79, {incisos[0]} (sugestão: a entrada cita também o inciso {incisos[-1]})'
                F.append('Hipótese do credenciamento: [ESCOLHER, {{credenciamento}}: art. 79, ' + ' ou '.join(incisos) + '].')
            duas = re.findall(r'([^\[\]]+)\[([^\]]+)\]', regra)
            if len(duas) > 1:
                ops = [f'{re.sub(r"^ ?e ", "", a).strip(" ,")}, segundo o {o}' for a, o in duas]
                q.faz('distribui', 'Quem escolhe o credenciado de cada atendimento? A entrada traz dois jeitos.', ops, 'nao_bate')
                q.sugestoes['distribui'] = f'{ops[0].replace(", segundo o", " (sugestão: é a regra do")})'
                F.append('Quem escolhe o credenciado de cada demanda: [ESCOLHER, {{distribui}}: a regra].')
            elif re.search(r'sorteio|rodízio', e.entregas.texto, re.I):
                F.append('A demanda é dividida ' + minuscula(e.entregas.texto.split('.')[0]) + '.')
            else:
                q.faz('distribui', 'Como a demanda é dividida entre os credenciados?', ['Rodízio', 'Sorteio', 'Escolha de quem usa'])
                F.append('A demanda é dividida entre os credenciados por [PREENCHER, {{distribui}}: regra].')
        else:
            crit = 'maior desconto' if self.desconto else 'menor preço'
            por = f' por lote' if self.lotes else ' por item' if len(e.itens) > 1 else ''
            inc33 = 'II' if self.desconto else 'I'
            sistema = ', com registro de preços (Lei nº 14.133/2021, arts. 82 a 86, e Decreto Municipal nº 846/2023)' if self.srp else ''
            mod = 'concorrência' if 'concorrência' in e.forma else 'pregão eletrônico'
            F.append(f'A empresa é escolhida por {mod}{sistema}, pelo critério de {crit}{por} (Lei nº 14.133/2021, art. 28, {"II" if mod == "concorrência" else "I"}, e art. 33, {inc33}).')
            if self.lotes and M >= 6:        # o formulário pede o motivo do lote
                F.append('Os itens ficam em lote por este motivo: cada lote junta bens do mesmo tipo de uso, que a mesma empresa fornece e mantém.')
            if mod != 'concorrência':
                F.append('O pregão cabe porque o objeto é comum. A qualidade dele se descreve no edital por especificações usuais de mercado (Lei nº 14.133/2021, art. 6º, XIII e XLI).')
            if self.desconto:
                F.append('O desconto é dado sobre o preço global fixado no edital e vale também para os aditivos (Lei nº 14.133/2021, art. 34, § 2º).')
            F += self._pequena_empresa()
        self.forma_textos = F

    def _pequena_empresa(self):
        teto = do_ano(PEQUENA, self.ano)
        if self.lotes:
            alvo = 'lote'
            grupos = {l: [sum((i.total.valor or 0) for i in self.e.itens if i.texto.startswith(f'Lote {l}'))] for l in self.lotes}
        else:
            alvo = 'item'
            grupos = {str(i.numero): [v for v, _ in i.total.alternativas] for i in self.e.itens}
        dentro = [k for k, v in grupos.items() if v and max(v) <= teto]
        fora = [k for k, v in grupos.items() if v and min(v) > teto]
        duvida = [k for k in grupos if k not in dentro and k not in fora]
        so_um = len(grupos) == 1
        T = []

        def lista(ks):
            return ks[0] if len(ks) == 1 else ', '.join(ks[:-1]) + ' e ' + ks[-1]

        cita = '(Lei Complementar nº 123/2006, art. 48, I)'
        if dentro:
            quem = 'A disputa é' if so_um else 'Todos os itens são' if len(dentro) == len(grupos) else f'{"O" if len(dentro) == 1 else "Os"} {alvo}{"" if len(dentro) == 1 else "s" if alvo == "lote" else ""} {lista(dentro)} {"é" if len(dentro) == 1 else "são"}'
            if alvo == 'item' and len(dentro) > 1 and len(dentro) != len(grupos):
                quem = f'Os itens {lista(dentro)} são'
            exclusivo = 'exclusiva' if so_um else 'exclusivos' if len(dentro) > 1 else 'exclusivo'
            T.append(f'{quem} {exclusivo} para microempresa e empresa de pequeno porte, porque o valor {"" if so_um else "de cada um "}não passa de {brl(teto)} {cita}. '
                     'A regra não vale se faltarem três empresas desse porte na região capazes de cumprir as exigências (art. 49, II, da mesma lei).')
        if fora:
            nome = 'O valor' if so_um else f'O valor {"do" if len(fora) == 1 else "dos"} {alvo if len(fora) == 1 else {"item": "itens", "lote": "lotes"}[alvo]} {lista(fora)}'
            if self.sigilo:
                nome = 'O valor de cada lote' if len(fora) == len(grupos) and not so_um else nome
            if self.tipo == 'bem' and self.familia != 'software':
                if M >= 5:
                    T.append(f'{nome} passa de {brl(teto)}. ' + self._cota(fora))
                else:
                    T.append(f'{nome} passa de {brl(teto)}. Por isso a disputa é aberta, com cota de até 25% (vinte e cinco por cento) da quantidade para microempresa e empresa de pequeno porte, porque o produto pode ser dividido (Lei Complementar nº 123/2006, art. 48, III).')
            else:
                T.append(f'{nome} passa de {brl(teto)}, e por isso a disputa é aberta a empresas de qualquer porte. A microempresa e a empresa de pequeno porte têm preferência no empate (Lei Complementar nº 123/2006, art. 44).')
        if duvida:
            q1 = f'Com um dos valores, {"o item" if len(duvida) == 1 else "os itens"} {lista(duvida)} {"fica" if len(duvida) == 1 else "ficam"} até {brl(teto)} e {"seria" if len(duvida) == 1 else "seriam"} só para pequena empresa. Com o outro, não. A resposta depende do valor escolhido na pergunta sobre o preço.'
            T.append(f'{"O item" if len(duvida) == 1 else "Os itens"} {lista(duvida)}: [ESCOLHER, {{{{preco}}}}: só para pequena empresa ou disputa aberta]. ' + q1.replace('Com um dos valores', 'Com um dos valores da entrada').replace(' A resposta depende do valor escolhido na pergunta sobre o preço.', ''))
        return T

    def _cota(self, numeros):
        """A cota da pequena empresa em número: 25% da quantidade, arredondado para baixo, e o resto na disputa aberta."""
        partes = []
        for i in self.e.itens:
            if str(i.numero) in numeros and i.quantidade:
                n = int(i.quantidade * 0.25)
                qual = '' if len(self.e.itens) == 1 else f' do item {i.numero}'
                partes.append(f'cota reservada de {inteiro(n)} {plural(i.unidade, n)}{qual}, só para microempresa e empresa de pequeno porte, e cota principal de {inteiro(i.quantidade - n)}, com disputa aberta')
        self.cotas = ', mais '.join(partes)
        return (f'Por isso a quantidade é dividida em {self.cotas} (sugestão: é a cota máxima da lei, de 25%, porque o produto pode ser dividido. Lei Complementar nº 123/2006, art. 48, III).')

    # ---------------------------------------------------------------- avisos e sugestões
    def _avisos(self):
        e, q = self.e, self.q
        t = ' '.join(i.texto for i in e.itens)
        self.repasse = re.search(r'repasse|convênio|emenda|Ministério', e.motivo.texto)
        if self.repasse and M >= 3:       # o motivo cita o repasse, e nem sempre é ele que paga esta compra
            frase = next(f for f in self.frases_do_motivo() if re.search(r'repasse|convênio|emenda|Ministério', f))
            sinal = q.faz('repasse', 'O dinheiro do repasse citado no motivo paga esta compra? Se pagar, ela segue também as regras federais do repasse (Decreto 832/2023, art. 1º, § 2º).', ['Sim', 'Não'], 'falta')
            self.texto_do_repasse = f'O motivo cita um repasse: "{frase}" O pedido não diz se ele paga esta compra ({sinal}).'
        elif self.repasse:
            q.faz('uniao', 'O motivo fala em repasse da União. A compra segue também as regras federais do repasse (Decreto 832/2023, art. 1º, § 2º)? Alguém já conferiu?', ['Sim', 'Não'], 'lei')
        elif self.srp and not e.dotacao.falta:
            q.faz('uniao', 'Alguma parte desta compra será paga com verba da União?', ['Não', 'Sim'], 'lei',
                  ' Se houver verba da União, a compra segue também as regras federais do repasse (Decreto Municipal nº 832/2023, art. 1º, § 2º).')
        if self.tipo == 'bem' and re.search(r'\bgourmet|premium|luxo\b', t, re.I):
            q.faz('luxo', f'O item pede qualidade "{re.search("gourmet|premium|luxo", t, re.I).group().lower()}". A declaração de que não é bem de luxo está no processo (Decreto 827/2023, art. 10)?', ['Sim', 'Não'], 'lei',
                  ' A declaração de que não é bem de luxo precisa estar no processo (Decreto Municipal nº 827/2023, art. 10).')
        if self.familia in ('software',) or (self.familia == 'eletro' and re.search(r'impressora|computador|notebook|monitor', t, re.I)):
            ok = any('Parecer' in a.nome and 'Tecnologia' in a.nome for a in e.anexos)
            if not ok:
                q.faz('ti', 'A Secretaria de Tecnologia já validou esta compra (Decreto 1.379/2024, art. 1º)?', ['Sim', 'Não'], 'lei',
                      ' A compra precisa da validação da Secretaria de Tecnologia antes da aprovação (Decreto Municipal nº 1.379/2024, art. 1º).')
        if self.fabricante and self.tipo == 'bem':
            self.motivo_fabricante = self._fabricante()
        if M < 6:        # o gestor é campo fixo da tela, preenchido pelo sistema, e não gasta pergunta
            q.faz('gestor', 'Quem é o gestor e quem é o fiscal do contrato? Nome, cargo e matrícula de cada um.' if M < 4 else 'Quem é o gestor do contrato? Nome, cargo e matrícula.', None, 'assinatura')
        q.faz('assina', 'Quem assina os documentos? Nome, cargo e matrícula de quem elaborou e de quem aprova.', None, 'assinatura')
        # o que o programa escolhe sai como sugestão, com a origem ao lado, e não gasta pergunta
        for prazo in ('pagamento', 'troca', 'definitivo', 'garantia'):
            q.sugestoes[prazo] = usos.origem(self.tipo, prazo)[1]
        q.sugestoes['subcontratacao'] = 'sugestão: a lei deixa o edital proibir, no art. 122, § 2º, da Lei nº 14.133/2021'
        q.sugestoes['garantia_do_contrato'] = 'sugestão: a lei deixa a escolha com a autoridade, no art. 96 da Lei nº 14.133/2021'
        q.sugestoes['garantia_de_obras'] = 'sugestão: é o percentual do formato de Obras, e o máximo do art. 98 da Lei nº 14.133/2021'
        p = e.parecida.get('compra')
        nome = re.match(r'[^,]+(?:, processo [^,]+)?', p.texto).group().rstrip('.') if p and p.texto else ''
        self.validade = self.reposicao = ''
        if self.dados.get('validade') and self.tipo == 'bem':
            v = usos.validade_da_parecida(e.texto_da_parecida)
            if v:
                self.validade = f'pelo menos {v}, contada da entrega (sugestão tirada da compra parecida, {nome})'
            else:
                self.validade = 'pelo menos ' + q.aberto('prazo', 'validade', 'Qual é a validade mínima do produto na entrega?') + ', contada da entrega'
                if M >= 6 and not e.cabe('validade'):
                    self.validade = ''
        if self.tipo == 'locacao':
            r = usos.reposicao_da_parecida(e.texto_da_parecida)
            ds = re.findall(r'\d{2}/\d{2}/\d{4}', e.prazo.texto) if self.periodo else []
            dura = (data_br(ds[1]) - data_br(ds[0])).days if ds else None
            cabe = r and (dura is None or r[1] == 'horas' or r[0] < dura / 2)
            if cabe:
                self.reposicao = f'{dias(*r)} (sugestão tirada da compra parecida, {nome})'
            else:
                nota = f' A compra parecida traz {r[0]} {r[1]}, e este aluguel dura só {dura} dias.' if r else ''
                self.reposicao = q.aberto('prazo', 'reposicao', 'Em quanto tempo a empresa troca o bem que parar de funcionar?' + nota)
                if M >= 6 and not e.cabe('reposicao'):
                    self.reposicao = ''

    def _fabricante_por_item(self):
        """Mudança 2: o motivo do fabricante tem de cobrir todos os itens. O item sem motivo vira pergunta."""
        art = 'Lei nº 14.133/2021, art. 41, I'
        judicial = next((f for f in self.frases_do_motivo() if re.search(r'judicia', f)), '')
        if judicial:
            motivo = ponto(re.split(r',? e (?=(?:a prefeitura|o município|a secretaria|não)\b)', judicial)[0].rstrip('.'))
            texto = f'Todos os itens indicam o fabricante, por este motivo: {minuscula(motivo)}'
            if self.licitacao:
                self.q.faz('fabricante', 'As decisões judiciais exigem o produto deste fabricante em todos os itens, ou aceitam um igual?', ['Só este', 'Aceitam igual'], 'falta')
                return texto + f' A lei só permite indicar o fabricante com justificativa formal ({art}). Conferir na {{{{fabricante}}}}.'
            return texto + (' Só esse produto cumpre a ordem.' if self.exclusividade else '') + f' ({art}).'.replace(' (', ' A lei permite nesse caso (', 1)
        cobertos, porque = set(), [f for f in self.fatos['escolha'] if re.search(r'compatib|padroniza', f)]
        for f in porque:
            for sigla in re.findall(r'\b[A-Z]{3,}\b', f):       # "compatibilidade com o SIGM" cobre o item que o motivo liga ao SIGM
                for frase in self.frases_do_motivo():
                    if sigla in frase:
                        cobertos |= {int(n) for n in re.findall(r'\b[Ii]tem (\d+)', frase)}
        faltam = [i.numero for i in self.e.itens if i.numero not in cobertos]
        partes = []
        if cobertos:
            quais = 'O item ' + str(min(cobertos)) + ' indica' if len(cobertos) == 1 else 'Os itens ' + ' e '.join(map(str, sorted(cobertos))) + ' indicam'
            partes.append(f'{quais} o fabricante para manter a compatibilidade com o que a prefeitura já usa ({art}, "b"). ' + ' '.join(porque))
        if faltam:
            nos = f'no item {faltam[0]}' if len(faltam) == 1 else 'nos itens ' + ', '.join(map(str, faltam[:-1])) + f' e {faltam[-1]}'
            so = ' O motivo que veio só cobre o item ' + ' e '.join(map(str, sorted(cobertos))) + '.' if cobertos else ''
            aberto = self.q.aberto('motivo' if M < 8 else 'motivo do fabricante', 'fabricante', f'Qual é o motivo de escolher este fabricante {nos}?{so} Sem motivo, a lei não deixa indicar o fabricante (Lei 14.133, art. 41, I).')
            partes.append(f'O motivo de indicar o fabricante {nos} é este: {aberto}.')
        return ' '.join(partes)

    def _fabricante(self):
        """Por que o fabricante aparece no item: só com o que a entrada diz."""
        if M >= 2:
            return self._fabricante_por_item()
        m = self.e.motivo.texto
        porque = [f for f in self.fatos['escolha'] if 'compatib' in f]
        if porque:
            return ('O item indica o fabricante. A lei permite isso para manter a compatibilidade com o que a prefeitura já usa (Lei nº 14.133/2021, art. 41, I, "b"). ' + ' '.join(porque))
        frase = next((f for f in self.frases_do_motivo() if re.search(r'judicia', f)), '')
        if frase:
            texto = f'O item indica o fabricante por este motivo: {minuscula(frase)}'
            if self.licitacao:
                self.q.faz('fabricante', 'As decisões judiciais exigem o produto deste fabricante, ou aceitam um igual?', ['Só este', 'Aceitam igual'], 'lei')
                texto += ' A lei só permite indicar o fabricante com justificativa formal (Lei nº 14.133/2021, art. 41, I). Conferir na {{fabricante}}.'
            else:
                texto += ' Só esse produto cumpre a ordem.' if 'bomba' in m else ''
            return texto
        self.q.faz('fabricante', 'O item indica o fabricante. Qual é a justificativa (Lei 14.133, art. 41, I)?', None, 'lei')
        return 'O item indica o fabricante. Justificativa: [PREENCHER, {{fabricante}}: motivo] (Lei nº 14.133/2021, art. 41, I).'
