"""Gerador da lista de exigências da lei e dos decretos (item 0.1.5): refaz, byte a byte, contato/dados/exigencias_da_lei_e_dos_decretos.jsonl.

Para que serve: o arquivo da lista nasceu de um script fora do repositório. Aqui moram o script e as escolhas feitas à mão.
Entrada: analises/dados/gerador_das_exigencias/normas_por_artigo.jsonl (texto da Lei 14.133 e dos decretos de Contagem, por artigo,
com a situação de cada versão. Lei e decreto são públicos, por isso o arquivo está no repositório) e as escolhas em spec_lei.py,
spec_dec.py e spec_novas.py (artigo, dispositivo, documento, frase, quando se aplica e conferência de cada exigência).
O que acontece: para cada escolha, o gerador pega a redação que vale do artigo (a alterada, quando há duas), separa o dispositivo,
tira as notas de alteração do fim do trecho e monta a chave.
Saída: a lista e o arquivo de testes com o texto dos artigos citados.
"""
