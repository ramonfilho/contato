"""A conta que explica a quantidade. Sai escrita sempre que a entrada tem os números dela, e cada conta é refeita aqui.

Cada regra lê um jeito de escrever a conta, e não um caso. O item que nenhuma regra explica vira pergunta, e o programa não inventa a base.
"""
import re

import objeto
from leitura import frases, maiuscula, minuscula, plural, ponto
from mudancas import ATE, M
from numeros import PALAVRA, inteiro, num

N = r'(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)'
VEZES = {**PALAVRA, 'outro': 1, 'outra': 1}
# o que mostra de onde saiu a média, na mesma frase dela ou perto dela no papel anexado
FONTE = (r'\d{2}/\d{2}/\d{4} (?:a|até) \d|levantamento|hist[óo]rico|contrato (?:anterior|\d)|registros?\b|relat[óo]rio|medi[çd]|'
         r'sistema|pesquisa|nota fiscal|fichas?\b|[úu]ltimos \d+ meses|em 20\d\d')
GENTE = r'(?:pacientes?|pessoas?|alunos?|servidor(?:es)?|guardas?|usu[áa]rios?|aparelhos?|unidades?|salas?|equipes?|[óo]rg[ãa]os|escolas?|ve[íi]culos?|animais)'


def um_numero(s):
    return VEZES.get(s.lower(), None) if not s[0].isdigit() else num(s)


class Conta:
    def __init__(self, c):
        self.c, self.e, self.q = c, c.e, c.q
        self.linhas, self.ok, self.medias = [], set(), []
        self.t = c.e.motivo.texto
        self.itens = c.e.itens
        self.soma = c.soma_q
        self.so_uma = self.soma is not None and len({i.unidade for i in self.itens}) == 1
        self.fs = [ponto(f) for f in frases(self.t)]

    def explica(self, itens=None):
        self.ok |= {i.numero for i in (itens or self.itens)}

    def compara(self, calculado, conta):
        """A conta do motivo contra a quantidade pedida. O que não fecha vira pergunta."""
        q = self.soma
        self.explica()
        if abs(calculado - q) < 0.5:
            self.linhas.append(f'A conta é esta: {conta}. O resultado é igual à quantidade pedida.')
        elif 0 < q - calculado < 0.001 * q:
            self.linhas.append(f'A conta é esta: {conta}. O pedido arredonda para {inteiro(q)}.')
        else:
            self.q.faz('conta', f'A conta não fecha com o pedido. {maiuscula(conta)}, e o pedido traz {inteiro(q)}. Qual quantidade vale?',
                       [inteiro(calculado), inteiro(q), 'outra: ____'], 'nao_bate')
            self.linhas.append(f'O pedido traz {inteiro(q)}. A conta feita com os dados do pedido dá outro número: {conta} ({{{{conta}}}}).')

    # ------------------------------------------------------------ contas do total
    def por_mes(self):
        t = self.t
        if m := re.search(N + r' (?!animais|pessoas)([\wÀ-ú ]{1,25}?) por m[êe]s,? (?:durante|por|em) (\d+) meses', t):
            a, b = num(m.group(1)), int(m.group(3))
            self.medias.append(f'{m.group(1)} {m.group(2)} por mês')
            self.compara(a * b, f'{m.group(1)} {m.group(2)} por mês, vezes {b} meses, dá {inteiro(a * b)}')
        elif m := re.search(r'(?:consumo médio|média)[^.]{0,30}? de ' + N + r'( [\wÀ-ú]+)? por m[êe]s', t):
            a = num(m.group(1))
            self.medias.append(f'{m.group(1)}{m.group(2) or ""} por mês')
            meses = re.search(r'(?:para|por|durante) (\d+) meses', t)
            meses = int(meses.group(1)) if meses else self.c.meses
            extra = re.search(r'(?:soma|mais|acrescenta) (\d+)%', t)
            if meses:
                v, conta = a * meses, f'{m.group(1)}{m.group(2) or ""} por mês, vezes {meses} meses, dá {inteiro(a * meses)}'
                if extra:
                    v *= 1 + int(extra.group(1)) / 100
                    conta += f', e com mais {extra.group(1)}% dá {inteiro(round(v, 2))}'
                self.compara(v, conta)

    def parcelas(self):
        """"A conta: 25 de hoje, mais 4 para a fila, dá 32", com a parcela que sai de uma divisão."""
        m = re.search(r'A conta: ([^.]+?), dá ' + N, self.t)
        if not m or '%' in m.group(1):
            return
        ns = [num(x) for x in re.findall(r'(?:^|mais )' + N, m.group(1))]
        if not ns:
            return
        self.compara(sum(ns), f'{m.group(1)}, dá {inteiro(sum(ns))}')
        a = re.search(r'que são ' + N + r' (\w+) a mais por mês', self.t)
        b = a and re.search(r'[Cc]ada (\w+) faz(?: em média)? ' + N + ' ' + a.group(2) + r' por mês', self.t)
        if b:
            v = num(a.group(1)) / num(b.group(2))
            self.medias += [f'{a.group(1)} {a.group(2)} a mais por mês', f'{b.group(2)} {a.group(2)} por mês de cada {b.group(1)}']
            cima = int(v) + (v > int(v))
            dita = re.search(r'mais ' + str(cima) + r' (para [^,.]+)', m.group(1))
            if dita:
                self.linhas.append(f'A parcela de {cima} {dita.group(1)} vem desta conta: {a.group(1)} {a.group(2)} a mais por mês, divididas por {b.group(2)} de cada {b.group(1)}, '
                                   f'dão {inteiro(round(v, 2))}, que arredonda para {cima}.')

    def com_acrescimo(self):
        """"135.000 litros, mais 10% para ampliação, dá 148.500 litros por semestre", vezes o número de vezes no ano."""
        m = re.search(N + r' ([\wÀ-ú]+), mais (\d+)%([^,.]*), dá ' + N + r'(?: [\wÀ-ú]+)?( por \w+)?', self.t)
        if not m:
            return
        a, p, b = num(m.group(1)), int(m.group(3)), num(m.group(5))
        certo = round(a * (1 + p / 100), 2)
        if abs(certo - b) > 0.5:
            self.q.faz('conta', f'No motivo, {m.group(1)} mais {p}% dá {inteiro(certo)}, e o texto diz {m.group(5)}. Qual vale?', [inteiro(certo), m.group(5)], 'nao_bate')
        conta = f'{m.group(1)} {m.group(2)}, mais {p}%{m.group(4)}, dá {inteiro(certo)}{m.group(6) or ""}'
        vezes = re.match(r'(\d+) ([\wÀ-ú]+) por ano', self.e.entregas.texto)
        if vezes and abs(certo - self.soma) > 0.5:
            certo *= int(vezes.group(1))
            conta += f'. Com {vezes.group(1)} {vezes.group(2)} por ano, dá {inteiro(certo)}'
        self.compara(certo, conta)
        self.base = m.group(1)

    def media_sem_fonte(self):
        """Mudança 3: a conta que começa por uma média pede a origem dela. Sem período, contrato, registro nem levantamento, é a primeira pergunta."""
        faltam = []
        for m in self.medias:
            numero = re.escape(m.split()[0])
            frase = next((f for f in self.fs if re.search(r'(?<![\d.,])' + numero + r'(?![\d]|[.,]\d)', f)), '')
            papel = next((self.e.texto_do_anexo[max(0, x.start() - 250):x.end() + 250] for x in re.finditer(r'(?<![\d.,])' + numero + r'(?![\d]|[.,]\d)', self.e.texto_do_anexo)), '')
            if not re.search(FONTE, frase + ' ' + papel, re.I):
                faltam.append(m)
        if not faltam:
            return
        um = len(faltam) == 1
        quais = f'vem a média de {faltam[0]}' if um else 'vêm estes números: ' + ' e '.join(faltam)
        aberto = self.q.aberto('origem da média', 'media', f'De onde {quais}? O pedido não diz.',
                               ['Contrato anterior, nº ____', 'Registro de uso, de __/__/____ a __/__/____', 'Outra origem: ____'])
        self.linhas.append(f'O pedido não diz de onde {quais}. A origem é esta: {aberto}.')

    def total_do_anexo(self):
        """O anexo soma um total na mesma unidade, que o motivo e o pedido não trazem."""
        ditos = {num(x) for x in re.findall(N, self.t)} | {i.quantidade for i in self.itens}
        for a in self.e.anexos:
            for f in a.fatos:
                for m in re.finditer(N + r' (\w+)s no total', f):
                    if not any(m.group(2) in i.unidade for i in self.itens) or num(m.group(1)) in ditos:
                        continue
                    parte = f'a conta do pedido parte de {self.base}' if self.base else 'a conta do pedido parte de outro número'
                    duas = ''
                    if M >= 5 and (p := re.search(r'(?:cerca de|aproximadamente) (\d+) unidades', self.e.texto_do_anexo)) and (n := re.match(r'(\d+) unidades', self.e.endereco.texto)) and p.group(1) != n.group(1):
                        duas = f' E são {n.group(1)} unidades, como na lista, ou {p.group(1)}, como no pedido em papel?'
                    self.q.faz('volume', f'O anexo "{a.nome}" soma {m.group(1)} {m.group(2)}s, e {parte}. Qual vale?{duas}', [m.group(1), self.base or 'o do pedido'], 'nao_bate')
                    self.linhas.append(f'O anexo "{a.nome}" soma outro número, {m.group(1)} {m.group(2)}s ({{{{volume}}}}).')

    def calculado_pelo_setor(self):
        """"o setor calculou 2.000 antenas", e o pedido soma outro número."""
        nome = objeto.pedaco(self.itens[0].texto).split()[0].lower().rstrip('s')
        m = re.search(r'(?:calculou|estimou|pedido é de|precisa de) ' + N + r' ' + re.escape(nome) + r's?(?: para atender (?:perto de |cerca de )?' + N + r' (\w+))?', self.t, re.I)
        if m and abs(num(m.group(1)) - self.soma) > 0.5:
            conta = f'o motivo fala em {m.group(1)} {nome}s'
            if m.group(2) and num(m.group(1)) % num(m.group(2)) == 0:
                conta += f' para perto de {m.group(2)} {m.group(3)}, que são {inteiro(num(m.group(1)) / num(m.group(2)))} para cada uma'
            self.compara(num(m.group(1)), conta)

    def soma_dos_itens(self):
        """"O pedido é de 57 veículos": a soma dos itens bate com o total dito, e o contrato de hoje serve de base."""
        m = re.search(r'pedido é de ' + N + r' (\w+)', self.t)
        if not m or len(self.itens) < 2 or num(m.group(1)) != self.soma:
            return
        self.linhas.append('A soma dos itens é esta: ' + ' mais '.join(inteiro(i.quantidade) for i in self.itens) + f' dá {inteiro(self.soma)}, que é o total do pedido.')
        h = re.search(r'contrato de hoje tem ' + N + ' ' + m.group(2), self.t)
        if h and num(h.group(1)) != self.soma:
            d = self.soma - num(h.group(1))
            self.linhas.append(f'O contrato de hoje tem {h.group(1)} {m.group(2)}. O pedido traz {inteiro(abs(d))} a {"mais" if d > 0 else "menos"}.')
            self.dica = f'O contrato de hoje tem {h.group(1)} {m.group(2)}, e o pedido traz {inteiro(self.soma)}. De onde vêm a diferença e a quantidade de cada tipo?'

    # ------------------------------------------------------------ contas de cada item
    def por_vezes_no_ano(self):
        """Medida por serviço no texto do item: "São 5.258 metros quadrados, 8 vezes no ano"."""
        for i in self.itens:
            if (m := re.search(N + r' ([\wÀ-ú ]+?), (\d+) vezes no ano', i.texto)) and i.quantidade:
                a, b = num(m.group(1)), int(m.group(3))
                self.explica([i])
                if abs(a * b - i.quantidade) < 0.5:
                    self.linhas.append(f'Item {i.numero}: {m.group(1)} {m.group(2)}, vezes {b} serviços no ano, dá {inteiro(a * b)}.')
                else:
                    self.q.faz('conta', f'No item {i.numero}, {m.group(1)} vezes {b} dá {inteiro(a * b)}, e o pedido traz {inteiro(i.quantidade)}. Qual vale?',
                               [inteiro(a * b), inteiro(i.quantidade)], 'nao_bate')
                    self.linhas.append(f'Item {i.numero}: {m.group(1)} vezes {b} dá {inteiro(a * b)}, e o pedido traz {inteiro(i.quantidade)} ({{{{conta}}}}).')
            if m := re.search(r'soma ' + N + r' (de [\wÀ-ú]+) e ' + N + r' (de [\wÀ-ú]+)', i.texto):
                a = num(m.group(1)) + num(m.group(3))
                if re.search(r'(?<![\d.])' + re.escape(inteiro(a)) + r'(?![\d.]*\d)', i.texto):
                    self.linhas.append(f'A área do item {i.numero} soma {m.group(1)} {m.group(2)} mais {m.group(3)} {m.group(4)}, que dá {inteiro(a)}.')
                else:
                    self.q.faz('conta_area', f'No item {i.numero}, {m.group(1)} mais {m.group(3)} dá {inteiro(a)}. A área está certa?', None, 'nao_bate')

    def por_consumo_do_anexo(self):
        """Consumo por mês de cada produto, num anexo."""
        meses, erros = self.c.meses or 12, []
        for a in self.e.anexos:
            if 'consumo' not in (a.nome + a.tipo).lower():
                continue
            for f in a.fatos:
                m = re.match(r'([^:]+): ([\d, e]+)[^(]*(?:\((\d+) paciente)?', f)
                i = next((i for i in self.itens if m and i.texto.lower().startswith(m.group(1).lower())), None)
                if not i:
                    continue
                ns = [int(x) for x in re.findall(r'\d+', m.group(2))]
                por_mes, errado = sum(ns), i.quantidade and abs(sum(ns) * meses - i.quantidade) > 0.5
                dito = ' mais '.join(map(str, ns)) + (f' dá {por_mes}' if len(ns) > 1 else '') + f' por mês, vezes {meses} meses, dá {inteiro(por_mes * meses)}'
                if errado:
                    erros.append(f'No item {i.numero}, {dito}, e o pedido traz {inteiro(i.quantidade)}.')
                self.explica([i])
                self.linhas.append(f'Item {i.numero}: {dito} {plural(i.unidade, 2)}' + (f', e o pedido traz {inteiro(i.quantidade)} ({{{{conta}}}}).' if errado else '.'))
        if erros:
            self.q.faz('conta', 'O consumo por mês não bate com o pedido. ' + ' '.join(erros) + ' Quais quantidades valem?', ['As do pedido', 'As do consumo'], 'nao_bate')

    def por_item_no_motivo(self):
        """"Item 1, 24 caixas em um e 12 em outro. Item 3, 12 caixas nos dez.": cada parcela é a quantidade vezes o número de casos."""
        caso = re.search(r'por (processo|paciente|unidade|escola|pr[ée]dio|equipe)', self.t)
        for m in re.finditer(r'\b[Ii]tem (\d+), ([^.]+)', self.t):
            i = next((i for i in self.itens if str(i.numero) == m.group(1)), None)
            pares = re.findall(N + r'(?: \w+)? (?:em|nos|nas) (\w+)', m.group(2))
            if not i or not pares or i.quantidade is None or any(um_numero(b) is None for _, b in pares):
                continue
            total = sum(num(a) * um_numero(b) for a, b in pares)
            nome = caso.group(1) if caso else 'caso'
            dito = ', mais '.join(f'{a} {plural(i.unidade, num(a))} para ' + (f'1 {nome}' if um_numero(b) == 1 else f'cada um de {um_numero(b)} {nome}s') for a, b in pares)
            self.explica([i])
            if abs(total - i.quantidade) < 0.5:
                self.linhas.append(f'Item {i.numero}: {dito}, dá {inteiro(total)}.')
            else:
                self.q.faz('conta', f'No item {i.numero}, o consumo escrito no motivo dá {inteiro(total)}, e o pedido traz {inteiro(i.quantidade)}. Qual vale?',
                           [inteiro(total), inteiro(i.quantidade)], 'nao_bate')
                self.linhas.append(f'Item {i.numero}: {dito}, dá {inteiro(total)}, e o pedido traz {inteiro(i.quantidade)} ({{{{conta}}}}).')

    def por_mes_na_entrega(self):
        """"pelo menos 3 caixas por mês", para um item medido em caixa."""
        meses = re.search(r'para (\d+) meses', self.t)
        meses = int(meses.group(1)) if meses else self.c.meses
        for i in self.itens:
            u = re.escape(i.unidade.split()[0])
            m = i.numero not in self.ok and re.search(N + r' ' + u + r's? por mês', self.e.entregas.texto + ' ' + self.t)
            if m and meses and i.quantidade and num(m.group(1)) * meses == i.quantidade:
                self.explica([i])
                self.linhas.append(f'Item {i.numero}: {m.group(1)} {plural(i.unidade, num(m.group(1)))} por mês, vezes {meses} meses, dá {inteiro(i.quantidade)}.')

    def um_para_cada(self):
        """"20 guardas ... Cada guarda recebe um conjunto"."""
        t = self.t
        if (m := re.search(r'Cada (\w+) recebe um', t)) and (n := re.search(N + r' ' + m.group(1) + r's\b', t)):
            por_tipo = {}
            for i in self.itens:
                nome = objeto.pedaco(i.texto).split()[0].lower()
                por_tipo.setdefault(nome, []).append(i.quantidade or 0)
            if all(sum(v) == num(n.group(1)) for v in por_tipo.values()):
                self.explica()
                self.linhas.append(f'São {n.group(1)} {m.group(1)}s, e cada {m.group(1)} recebe um de cada tipo. As quantidades são: ' + ', '.join(
                    f'{k}, ' + (' mais '.join(map(inteiro, v)) + ' dá ' if len(v) > 1 else '') + inteiro(sum(v)) for k, v in por_tipo.items()) + '.')

    def parcelas_do_item(self):
        """"Vagas de atualização: 70 nas UPAs, 14 no hospital ...": as parcelas somam a quantidade de um item."""
        for f in self.fs:
            if ':' in f:
                ns = [num(x) for x in re.findall(N, f.split(':', 1)[1])]
                i = next((i for i in self.itens if len(ns) > 2 and i.quantidade == sum(ns)), None)
                if i:
                    self.explica([i])
                    self.linhas.append(f'Item {i.numero}: ' + ' mais '.join(inteiro(x) for x in ns) + f' dá {inteiro(sum(ns))}, que é a quantidade pedida.')

    def um_em_cada_endereco(self):
        if (m := re.match(r'Um[a]? (\w+) em cada endereço', self.e.endereco.texto)) and self.soma:
            n = len(frases(self.e.endereco.texto.split(':', 1)[-1]))
            if n == self.soma:
                self.explica()
                self.linhas.append(f'É um {m.group(1)} em cada endereço, e são {n} endereços.')

    def cobertura(self):
        """"1 licença para cada 2 núcleos": a conta de volta, do pedido para o que ele cobre."""
        cobre = [(i, m) for i in self.itens if i.quantidade and (m := re.search(r'1 (\w+) para cada (\d+) (\w+)', i.texto))]
        for i, m in cobre:
            self.linhas.append(f'Item {i.numero}: cada {m.group(1)} cobre {m.group(2)} {m.group(3)}, e {inteiro(i.quantidade)} {plural(m.group(1), i.quantidade)} cobrem {inteiro(i.quantidade * int(m.group(2)))}.')
        if cobre:
            nome = cobre[0][1].group(3)
            self.dica = (f'As quantidades cobrem ' + ', '.join(f'{inteiro(i.quantidade * int(m.group(2)))} {nome} no item {i.numero}' for i, m in cobre)
                         + f'. É esse o número de {nome} que a prefeitura precisa cobrir?')

    def um_no_lugar_de_um(self):
        if self.soma == 1 and len(self.itens) == 1:
            nome = objeto.pedaco(self.itens[0].texto).split()[0].lower()
            self.explica()
            if re.search(r'\b[OA] ' + re.escape(nome) + r'\b[^.]*(?:quebrad|não tem conserto|parou)', self.t):
                self.linhas.append(f'A conta é de um para um: 1 {nome} no lugar de 1 que quebrou.')
            else:
                self.linhas.append('O pedido é de uma unidade só, e por isso não há conta a fazer.')

    def meses_do_contrato(self):
        if self.soma and not self.ok and all(i.unidade == 'mês' for i in self.itens):
            self.explica()
            self.linhas.append(f'A quantidade é o número de meses do contrato: {inteiro(self.soma)}.')

    # ------------------------------------------------------------ o que ficou sem conta
    def sem_conta(self):
        """A base que falta vira pergunta, com a frase do pedido que mais ajuda."""
        faltam = [i for i in self.itens if i.numero not in self.ok and i.quantidade is not None]
        if not faltam:
            return
        qual = '' if len(faltam) == len(self.itens) else (f' do item {faltam[0].numero}' if len(faltam) == 1 else ' dos itens ' + ', '.join(str(i.numero) for i in faltam[:-1]) + f' e {faltam[-1].numero}')
        levantamento = next((f for f in self.fs if re.search(r'levantamento', f)), '')
        pistas = [levantamento] if levantamento else [f for f in self.fs if re.search(N + r' ' + GENTE + r'\b', f) or re.search(r'quantidade é', f)][:2]
        if self.dica:
            texto = self.dica
        else:
            if len(faltam) == 1:
                i = faltam[0]
                quanto = f'a {inteiro(i.quantidade)} {plural(i.unidade, i.quantidade)}' + (f' no item {i.numero}' if qual else '')
            else:
                quanto = f'às quantidades{qual}'
            texto = f'Como se chegou {quanto}? '
            texto += (('O pedido diz: "' + ' '.join(pistas) + '" Faltam os números da conta.') if pistas else 'O pedido não traz a conta. Uma frase com os números basta.')
        if levantamento and qual:
            self.linhas.append(maiuscula(qual.strip()[3:]) + f': {minuscula(levantamento)}')
        self.linhas.append(f'Os números que levaram à quantidade{qual} são estes: ' + self.q.aberto('base e números da conta', 'memoria', texto) + '.')

    dica = base = ''

    def monta(self):
        if self.so_uma and self.soma:
            self.por_mes()
            for regra in (self.parcelas, self.com_acrescimo, self.calculado_pelo_setor):
                if not self.ok:
                    regra()
            self.soma_dos_itens()
        self.por_vezes_no_ano()
        self.por_consumo_do_anexo()
        self.por_item_no_motivo()
        self.um_para_cada()
        self.parcelas_do_item()
        self.por_mes_na_entrega()
        self.um_em_cada_endereco()
        self.total_do_anexo()
        self.um_no_lugar_de_um()
        self.meses_do_contrato()
        if ATE >= 3:
            self.media_sem_fonte()
        if self.soma is None:
            self.linhas.append('A conta entra junto com a quantidade, na {{quantidade0}}.')
        else:
            self.cobertura()
            self.sem_conta()
        return self.linhas
