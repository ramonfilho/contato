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

  // Compras parecidas (item 0.1.13): a parte de fora chega depois da de Contagem, e o texto baixado na hora entra no lugar do aviso.
  function pedirJson(url, depois, falhou) {
    fetch(url, { credentials: 'same-origin', headers: { accept: 'application/json' } }).then(function (r) {
      return r.json().then(function (d) { if (r.ok) depois(d); else falhou(d); });
    }).catch(function () { falhou(null); });
  }
  function esperarTexto(el) {
    var url = el.getAttribute('data-texto'), teto = Number(el.getAttribute('data-teto')) || 60, inicio = Date.now();
    var lugar = el.nextElementSibling;
    function pergunta() {
      if ((Date.now() - inicio) / 1000 >= teto) {
        var t = $('.texto-do-aviso', el); if (t) t.textContent = el.getAttribute('data-sem-texto');
        el.classList.add('sem-texto'); return;
      }
      pedirJson(url, function (d) {
        if (!d.chegou) { setTimeout(pergunta, 1000); return; }
        if (lugar && lugar.classList.contains('texto-de-fora')) { lugar.innerHTML = d.html; lugar.hidden = false; }
        todos('.baixando-a-compra').forEach(function (linha) { linha.remove(); });
        el.remove();
      }, function () { setTimeout(pergunta, 1000); });
    }
    setTimeout(pergunta, 1000);
  }
  todos('[data-texto]').forEach(esperarTexto);
  todos('[data-de-fora]').forEach(function (el) {
    pedirJson(el.getAttribute('data-de-fora'), function (d) {
      el.innerHTML = d.html; el.removeAttribute('aria-busy');
      todos('[data-texto]', el).forEach(esperarTexto);
    }, function (d) {
      el.removeAttribute('aria-busy');
      var p = $('.sub', el);
      if (p) p.textContent = (d && d.erro) || 'As compras de outras cidades não vieram. Busque de novo para tentar outra vez.';
    });
  });
})();
