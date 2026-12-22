/* Movimento e pequenos apoios da tela do piloto. Sem biblioteca. Tudo que a página faz sem este arquivo continua funcionando. */
(function () {
  'use strict';
  var reduz = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var todos = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); };

  // Números do resumo contam até o valor (a ideia do Count Up do site). Com movimento reduzido o número já vem pronto.
  function reais(centavos) {
    var v = (centavos / 100).toFixed(2).split('.');
    return 'R$ ' + v[0].replace(/\B(?=(\d{3})+(?!\d))/g, '.') + ',' + v[1];
  }
  if (!reduz) {
    todos('[data-count],[data-moeda]').forEach(function (el) {
      var moeda = el.hasAttribute('data-moeda');
      var alvo = Number(moeda ? el.getAttribute('data-moeda') : el.getAttribute('data-count'));
      if (!isFinite(alvo) || alvo <= 0) return;
      var inicio = null, duracao = 900;
      function passo(t) {
        if (inicio === null) inicio = t;
        var f = Math.min(1, (t - inicio) / duracao), e = 1 - Math.pow(1 - f, 3), v = Math.round(alvo * e);
        el.textContent = moeda ? reais(v) : v.toLocaleString('pt-BR');
        if (f < 1) requestAnimationFrame(passo);
      }
      requestAnimationFrame(passo);
    });
  }

  // Carregando: ao filtrar, ordenar ou trocar de página, a tabela vira linhas-esqueleto até a nova página chegar.
  var area = $('#area');
  function carregando() { if (area) area.setAttribute('aria-busy', 'true'); }
  var filtros = $('#filtros');
  if (filtros) filtros.addEventListener('submit', carregando);
  todos('[data-carrega]').forEach(function (a) { a.addEventListener('click', function (e) {
    if (!e.ctrlKey && !e.metaKey && !e.shiftKey) carregando(); }); });
  window.addEventListener('pageshow', function () { if (area) area.setAttribute('aria-busy', 'false'); });

  // Retorno das ações: o aviso curto depois de exportar.
  function aviso(texto) {
    var lugar = $('.avisos'); if (!lugar) return;
    var el = document.createElement('div'); el.className = 'aviso'; el.textContent = texto; lugar.appendChild(el);
    setTimeout(function () { el.classList.add('saindo'); setTimeout(function () { el.remove(); }, 300); }, 3500);
  }
  todos('[data-aviso]').forEach(function (a) { a.addEventListener('click', function () { aviso(a.getAttribute('data-aviso')); }); });

  // Menu lateral como gaveta no celular.
  var botao = $('.menu-botao'), veu = $('.veu');
  function gaveta(abre) {
    document.body.classList.toggle('menu-aberto', abre);
    if (botao) botao.setAttribute('aria-expanded', abre ? 'true' : 'false');
    if (veu) veu.hidden = !abre;
    if (abre) { var p = $('.lateral a'); if (p) p.focus(); } else if (botao) botao.focus();
  }
  if (botao) botao.addEventListener('click', function () { gaveta(!document.body.classList.contains('menu-aberto')); });
  if (veu) veu.addEventListener('click', function () { gaveta(false); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && document.body.classList.contains('menu-aberto')) gaveta(false); });

  // Compras parecidas (item 0.1.13): a parte de fora chega depois da de Contagem.
  function pedirJson(url, depois, falhou) {
    fetch(url, { credentials: 'same-origin', headers: { accept: 'application/json' } }).then(function (r) {
      return r.json().then(function (d) { if (r.ok) depois(d); else falhou(d); });
    }).catch(function () { falhou(null); });
  }

  // A baixa no navegador (Decisão 66, 21/12/2026): o servidor nunca espera o portal. O navegador baixa a lista de arquivos e o PDF da compra
  // mais parecida direto do portal federal, tira o texto com o pdf.js e mostra o começo dele. Depois manda o texto inteiro ao sistema, com o
  // bilhete daquele arquivo, e o sistema o guarda só para este servidor (os outros baixam o arquivo por conta própria, até a leitura da noite
  // conferir). Arquivo sem bilhete (número acima do teto da página) é mostrado e não é enviado. Portal recusando ou fora: o aviso diz o
  // motivo e o botão tenta de novo, sem pausa nenhuma.
  var LISTA_MAX = 2 * 1024 * 1024, ARQUIVO_MAX = 20 * 1024 * 1024, TEXTO_MAX = 1500000, TRECHO = 1200, TEXTO_MIN = 200;
  var PRAZO_LISTA_MS = 10000, PRAZO_ARQUIVO_MS = 30000, ARQUIVOS_POR_COMPRA = 3;
  var pdfjsPronto = null;
  function marca(nome) { try { performance.mark('compra-parecida:' + nome); } catch (e) { /* navegador sem marcas */ } }
  function pdfjs(el) {
    if (!pdfjsPronto) {
      pdfjsPronto = import(el.getAttribute('data-pdfjs')).then(function (m) {
        m.GlobalWorkerOptions.workerSrc = el.getAttribute('data-pdfjs-worker'); return m;
      });
      pdfjsPronto.catch(function () { pdfjsPronto = null; });
    }
    return pdfjsPronto;
  }
  function Falha(motivo, para) { this.motivo = motivo; this.para = !!para; }
  function baixar(url, prazo, maximo) {
    var corte = typeof AbortController === 'function' ? new AbortController() : null;
    var relogio = setTimeout(function () { if (corte) corte.abort(); }, prazo);
    return fetch(url, { mode: 'cors', credentials: 'omit', redirect: 'follow', signal: corte ? corte.signal : undefined }).then(function (r) {
      if (r.status === 429) throw new Falha('o portal recusou o pedido por excesso de pedidos', true);
      if (r.status === 204) return new ArrayBuffer(0);
      if (!r.ok) throw new Falha('o portal respondeu com erro ' + r.status);
      var tamanho = Number(r.headers.get('content-length'));
      if (tamanho > maximo) throw new Falha('o arquivo passou do tamanho que a tela lê');
      return r.arrayBuffer();
    }).then(function (b) {
      clearTimeout(relogio);
      if (b.byteLength > maximo) throw new Falha('o arquivo passou do tamanho que a tela lê');
      return b;
    }, function (e) {
      clearTimeout(relogio);
      throw e instanceof Falha ? e : new Falha('o portal não respondeu', true);
    });
  }
  function dobra(s) { return String(s || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim(); }
  function escolher(lista, alvo) {
    // a mesma escolha do leitor (busca_fora_de_contagem._baixar_e_gravar): os tipos pedidos na ordem de preferência, depois o número do arquivo
    if (!Array.isArray(lista)) return [];
    return lista.filter(function (a) {
      if (!a || typeof a.sequencialDocumento !== 'number') return false;
      if (alvo.contrato) return dobra(a.tipoDocumentoNome) === 'contrato';
      return a.statusAtivo !== false && alvo.tipos.indexOf(a.tipoDocumentoId) >= 0;
    }).sort(function (a, b) {
      var ta = alvo.contrato ? 0 : alvo.tipos.indexOf(a.tipoDocumentoId), tb = alvo.contrato ? 0 : alvo.tipos.indexOf(b.tipoDocumentoId);
      return ta - tb || a.sequencialDocumento - b.sequencialDocumento;
    }).slice(0, ARQUIVOS_POR_COMPRA);
  }
  function ehPdf(bytes) {
    var cabeca = new Uint8Array(bytes, 0, Math.min(1024, bytes.byteLength));
    for (var i = 0; i + 4 < cabeca.length; i++) {
      if (cabeca[i] === 37 && cabeca[i + 1] === 80 && cabeca[i + 2] === 68 && cabeca[i + 3] === 70 && cabeca[i + 4] === 45) return true;  // %PDF-
    }
    return false;
  }
  function textoDaPagina(doc, n) {
    return doc.getPage(n).then(function (pagina) { return pagina.getTextContent(); }).then(function (c) {
      return c.items.map(function (it) { return (it.str || '') + (it.hasEOL ? '\n' : ''); }).join('');
    });
  }
  // O texto das páginas: as primeiras, uma a uma, até o começo do texto encher o trecho (ele vai para a tela na hora, por `primeiro`), e as
  // outras todas juntas, para o texto inteiro que vai ao sistema.
  function lerPdf(m, bytes, primeiro) {
    var tarefa = m.getDocument({ data: new Uint8Array(bytes), isEvalSupported: false, disableFontFace: true, useSystemFonts: false,
                                 stopAtErrors: false, disableAutoFetch: true, disableStream: true, verbosity: 0 });
    return tarefa.promise.then(function (doc) {
      var paginas = [], mostrado = false;
      function seguinte(n) {
        if (n > doc.numPages) return Promise.resolve();
        return textoDaPagina(doc, n).then(function (s) {
          paginas.push(s);
          if (paginas.join('').replace(/\s+/g, '').length >= TRECHO) { mostrado = true; primeiro(paginas.join('\n'), doc.numPages); return n + 1; }
          return seguinte(n + 1);
        });
      }
      return seguinte(1).then(function (proxima) {
        var resto = [];
        // a página que não abre vira texto vazio: o começo já está na tela, e o resto do texto ainda serve à próxima busca deste servidor
        for (var n = proxima || doc.numPages + 1; n <= doc.numPages; n++) resto.push(textoDaPagina(doc, n).catch(function () { return ''; }));
        return Promise.all(resto);
      }).then(function (outras) {
        var texto = paginas.concat(outras).join('\f');
        tarefa.destroy();
        if (texto.replace(/\s+/g, '').length < TEXTO_MIN) throw new Falha('o arquivo do portal é imagem, sem texto para ler');
        if (!mostrado) primeiro(texto, doc.numPages);
        return { texto: texto.slice(0, TEXTO_MAX), paginas: doc.numPages };
      });
    }, function () { throw new Falha('o arquivo do portal não abriu como PDF'); });
  }
  function mostrar(lugar, arquivo, texto, paginas) {
    var h = document.createElement('h3'), sub = document.createElement('p'), p = document.createElement('p');
    h.textContent = 'O texto chegou';
    sub.className = 'sub';
    sub.textContent = [arquivo.tipoDocumentoNome, arquivo.titulo, paginas + (paginas === 1 ? ' página' : ' páginas')].filter(Boolean).join(' · ');
    p.className = 'trecho';
    p.textContent = texto.replace(/\s+/g, ' ').trim().slice(0, TRECHO);
    lugar.textContent = '';
    lugar.appendChild(h); lugar.appendChild(sub); lugar.appendChild(p);
    lugar.hidden = false;
  }
  function enviar(el, alvo, arquivo, tamanho, lido) {
    var bilhete = Array.isArray(alvo.bilhetes) ? alvo.bilhetes[arquivo.sequencialDocumento - 1] : null;
    if (typeof bilhete !== 'string') return Promise.resolve(null);
    return fetch(el.getAttribute('data-envio'), {
      method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/json', accept: 'application/json' },
      body: JSON.stringify({ chave_compra: alvo.chave, sequencial_documento: arquivo.sequencialDocumento,
                             tipo_documento_id: typeof arquivo.tipoDocumentoId === 'number' ? arquivo.tipoDocumentoId : null,
                             tipo_documento_nome: arquivo.tipoDocumentoNome || null, titulo: arquivo.titulo || null, paginas: lido.paginas,
                             bytes_do_arquivo: tamanho || null, texto: lido.texto, bilhete: bilhete })
    }).then(function (r) { marca('envio'); return r.json(); }).catch(function () { return null; });
  }
  function baixarNoNavegador(el) {
    var alvos, lugar = el.nextElementSibling, aviso = $('.texto-do-aviso', el), botao = $('.tentar-de-novo', el);
    try { alvos = JSON.parse(el.getAttribute('data-alvos')) || []; } catch (e) { alvos = []; }
    if (!alvos.length || !lugar || typeof fetch !== 'function') return;
    var textoDoAviso = aviso ? aviso.textContent : '';
    function tentarArquivos(m, alvo, escolhidos, i) {
      if (i >= escolhidos.length) return Promise.reject(new Falha('a compra não tem PDF com texto no portal'));
      var arquivo = escolhidos[i];
      return baixar(alvo.lista + '/' + arquivo.sequencialDocumento, PRAZO_ARQUIVO_MS, ARQUIVO_MAX).then(function (bytes) {
        marca('arquivo');
        if (!ehPdf(bytes)) throw new Falha('o arquivo do portal não é PDF');
        var tamanho = bytes.byteLength;   // antes do pdf.js: ele passa o buffer à linha dele, e o byteLength daqui vira 0
        return lerPdf(m, bytes, function (comeco, paginas) {
          mostrar(lugar, arquivo, comeco, paginas); marca('texto');
          todos('.baixando-a-compra').forEach(function (linha) { linha.remove(); });
          el.hidden = true;
        }).then(function (lido) { return enviar(el, alvo, arquivo, tamanho, lido); });
      }).catch(function (f) {
        if (f instanceof Falha && f.para) throw f;
        return tentarArquivos(m, alvo, escolhidos, i + 1);
      });
    }
    function tentarCompra(i, ultima) {
      if (i >= alvos.length) return Promise.reject(ultima || new Falha('o portal não tem PDF com texto dessas compras'));
      var alvo = alvos[i];
      return Promise.all([baixar(alvo.lista, PRAZO_LISTA_MS, LISTA_MAX), pdfjs(el)]).then(function (r) {
        marca('lista');
        var lista = r[0].byteLength ? JSON.parse(new TextDecoder('utf-8').decode(r[0])) : [];
        return tentarArquivos(r[1], alvo, escolher(lista, alvo), 0);
      }).catch(function (f) {
        if (f instanceof Falha && f.para) throw f;
        return tentarCompra(i + 1, f instanceof Falha ? f : new Falha('o leitor de PDF da tela não abriu'));
      });
    }
    function comecar() {
      if (botao) botao.hidden = true;
      if (aviso) aviso.textContent = textoDoAviso;
      el.classList.remove('sem-texto');
      el.hidden = false;
      marca('inicio');
      tentarCompra(0).then(function () { el.remove(); }, function (f) {
        if (aviso) aviso.textContent = 'O portal federal não entregou o arquivo agora: ' + ((f && f.motivo) || 'o portal não respondeu') +
          '. As compras abaixo têm o link do portal.';
        el.classList.add('sem-texto');
        el.hidden = false;
        if (botao) botao.hidden = false;
      });
    }
    if (botao) botao.addEventListener('click', comecar);
    comecar();
  }
  todos('[data-alvos]').forEach(baixarNoNavegador);
  todos('[data-de-fora]').forEach(function (el) {
    pedirJson(el.getAttribute('data-de-fora'), function (d) {
      el.innerHTML = d.html; el.removeAttribute('aria-busy');
      todos('[data-alvos]', el).forEach(baixarNoNavegador);
    }, function (d) {
      el.removeAttribute('aria-busy');
      var p = $('.sub', el);
      if (p) p.textContent = (d && d.erro) || 'As compras de outras cidades não vieram. Busque de novo para tentar outra vez.';
    });
  });
})();
