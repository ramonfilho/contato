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

  // Compras parecidas de outros órgãos: a página já está na tela, e a busca de fora entra no lugar da mensagem de espera quando responde.
  function procurarDeFora(form) {
    var espera = $('.espera', form), botao = $('button', form), aviso = $('.br-message', form);
    if (aviso) aviso.remove();
    if (espera) espera.hidden = false;
    if (botao) botao.hidden = true;
    form.setAttribute('aria-busy', 'true');
    var dados = new URLSearchParams(new FormData(form));
    dados.append('pedaco', '1');
    fetch(form.action, { method: 'POST', body: dados, credentials: 'same-origin' }).then(function (r) {
      if (!r.ok) throw new Error('resposta ' + r.status);
      return r.text();
    }).then(function (html) {
      var novo = new DOMParser().parseFromString(html, 'text/html').getElementById('de-fora');
      if (!novo) throw new Error('sem o pedaco');
      form.replaceWith(novo);
      ligarDeFora(novo);
    }).catch(function () {
      form.removeAttribute('aria-busy');
      if (espera) espera.textContent = 'A busca em outros órgãos não respondeu.';
      if (botao) { botao.hidden = false; botao.textContent = 'Tentar de novo'; }
    });
  }
  function ligarDeFora(form) {
    if (!form || !form.matches('form[data-de-fora]')) return;
    form.addEventListener('submit', function (e) { e.preventDefault(); procurarDeFora(form); });
    if (form.getAttribute('data-de-fora') === 'ja') procurarDeFora(form);
  }
  ligarDeFora($('#de-fora'));

  // Compras parecidas de Contagem: a página abre com a mensagem de espera, e a lista entra no lugar quando a busca responde.
  var espera = $('#carregando');
  function esperando(sim) {
    var lista = $('#lista'), frase = $('.espera span', espera);
    espera.hidden = !sim;
    frase.textContent = sim ? $('[data-mensagem]', espera).getAttribute('data-mensagem') : '';
    if (lista) { lista.hidden = sim; lista.setAttribute('aria-busy', sim ? 'true' : 'false'); }
  }
  function procurarLista(form) {
    esperando(true);
    var dados = new URLSearchParams(new FormData(form));
    dados.append('pedaco', '1');
    fetch(form.action, { method: 'POST', body: dados, credentials: 'same-origin' }).then(function (r) {
      if (!r.ok) throw new Error('resposta ' + r.status);
      return r.text();
    }).then(function (html) {
      var nova = new DOMParser().parseFromString(html, 'text/html').getElementById('lista');
      if (!nova || $('form[data-lista]', nova)) throw new Error('sem a lista');
      $('#lista').replaceWith(nova);
      esperando(false);
      ligarDeFora($('#de-fora'));
    }).catch(function () {
      esperando(false);
      $('.falha', form).hidden = false;
      $('button', form).textContent = 'Tentar de novo';
    });
  }
  if (espera) {
    var porVir = $('form[data-lista]'), outroTexto = $('form.procurar');
    if (porVir) {
      porVir.addEventListener('submit', function (e) { e.preventDefault(); procurarLista(porVir); });
      procurarLista(porVir);
    }
    // Procurar de novo troca de página: a mensagem fica na tela até a nova chegar.
    if (outroTexto) outroTexto.addEventListener('submit', function () { esperando(true); });
    window.addEventListener('pageshow', function (e) { if (e.persisted) esperando(false); });
  }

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
})();
