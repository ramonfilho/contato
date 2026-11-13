"""Preço de disputa: o que a Bring Data pode cobrar numa dispensa ou num pregão de Câmara.

Três peças, cada uma num módulo:

1- planilha.py: os valores de entrada da planilha de preço das Câmaras (a versão com a voz, de 5 postos) e as
   fórmulas dela (o piso de R$ 2 mil de lucro por mês, o menor valor vendável e o valor por dispensa).
2- praticados.py: os preços que os órgãos já pagaram por sistemas parecidos com os nossos, tirados dos contratos
   publicados no PNCP (preço final, órgão e porte do fornecedor).
3- lance.py: o preço mínimo de cada disputa, que sai da planilha, nunca fica abaixo do piso e é marcado quando
   fica muito abaixo do praticado. A saída é o valor final mínimo sigiloso que o fornecedor programa no lance
   automático da plataforma (IN SEGES/ME 67/2021, art. 9º).

Nenhuma peça entra em plataforma de disputa. O lance quem manda é a própria plataforma, até o mínimo programado.
"""
