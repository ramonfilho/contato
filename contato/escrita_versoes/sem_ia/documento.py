"""Numera as partes e escreve o documento em texto simples."""


def escreve(titulo, cabecalho, partes):
    linhas = [titulo, ''] + cabecalho + ['']
    for n, (nome, blocos) in enumerate(partes, 1):
        linhas += [f'{n}. {nome}', '']
        k = j = 0
        for b in blocos:
            if not b:
                continue
            if isinstance(b, str):
                if j:
                    linhas += [f'{n}.{k}.{j}. {b}', '']
                    j += 1
                else:
                    k += 1
                    linhas += [f'{n}.{k}. {b}', '']
            elif b[0] == 'sub':
                k, j = k + 1, 1
                linhas += [f'{n}.{k} {b[1]}', '']
            elif b[0] == 'fim_sub':
                j = 0
            elif b[0] == 'lista':
                linhas += [f'   {chr(97 + i)}) {x}' for i, x in enumerate(b[1])] + ['']
            elif b[0] == 'tabela':
                _, cab, corpo, total = b
                linhas += [' | '.join(cab)] + [' | '.join(x) for x in corpo] + ([total] if total else []) + ['']
    return '\n'.join(linhas).rstrip() + '\n'
