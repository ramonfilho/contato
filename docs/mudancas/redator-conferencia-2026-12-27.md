## Sem tag, 27/12/2026 (branch redator-conferencia-2026-12-27)

- Todo estudo técnico e todo termo passam por uma última conferência antes de a pessoa ver (`contato/redator_fim.py`). O programa procura os 22 problemas repetidos da leitura
  de 27/12/2026, conserta o que sabe, e o que sobra vira aviso ao lado do texto, um por problema, com o lugar.
- Nos 24 documentos de prova, o programa acha sozinho 226 dos 252 pares de documento e problema que os leitores marcaram (90%), e 243 dos 336 trechos (72%). Ele aponta 29 pares que os
  leitores não marcaram. Os testes foram acertados com 6 compras. Nas outras 6, cujos achados não foram lidos antes da medida, ele acha 110 de 125 pares (88%).
- A leitura do fim é do Haiku. Custa US$ 0,008 por documento e leva 28 segundos por chamada, com uma segunda leitura só das partes que mudaram.
- O filtro que apagou 13 frases certas em 8 documentos não apaga mais nenhuma delas. A ficha técnica do fabricante não é mais lida como fala do programa, nem a dotação como data.
- A frase que sai fica registrada inteira no resumo (`cortes`), com o motivo. Os alertas da ficha saem no resumo com o destino (`alertas`).
- A coluna "De onde vem a medida" saiu do documento e aparece só na tela, como aviso.
