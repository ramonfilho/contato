/* Pacote de interface, versão 1.0.1. Um arquivo só, sem biblioteca e sem nada de fora.
   Ele se usa junto com o interface.css. O que cada função faz está em demonstracao.html, e como pôr num projeto está em README.md.
   Textos e tempos se trocam pondo, antes deste arquivo, window.UI_AJUSTES = { textos: {...}, tempos: {...} }.
   Nenhum estilo nem código é escrito dentro da página, e por isso ele funciona com a política de segurança que só aceita arquivos do próprio site. */
(function () {
  'use strict';
  if (window.UI && window.UI.versao) return;      // um elemento da página com id igual a UI também aparece em window.UI, e não é o pacote

  // ------------------------------------------------------------------------------------------------ textos e tempos

  const textos = {
    carregando: 'Carregando a página',
    buscando: 'Buscando',
    gravando: 'Enviando',
    pular: 'Pular para o conteúdo',
    fechar: 'Fechar',
    mostrar: 'Mostrar', esconder: 'Esconder', mostrarSenha: 'Mostrar a senha', esconderSenha: 'Esconder a senha',
    falta: 'Preencha o campo {campo}.', faltaEscolha: 'Escolha uma opção em {campo}.', faltaMarcar: 'Selecione a caixa {campo} para continuar.',
    email: 'Escreva o e-mail completo, como nome@exemplo.com.', endereco: 'Escreva o endereço completo, começando com https://.',
    curto: 'Escreva pelo menos {n} letras em {campo}.', comprido: 'Escreva no máximo {n} letras em {campo}.',
    formato: 'Confira o que foi escrito em {campo}.', menor: 'Use {n} ou mais em {campo}.', maior: 'Use {n} ou menos em {campo}.',
    numero: 'Escreva só números em {campo}.',
    resumo: 'Há {n} campos para corrigir', corrigido: 'corrigido',
    semRede: 'A internet caiu. O que você escreveu continua aqui, e o sistema tenta de novo sozinho.',
    esperandoRede: 'Esperando a internet voltar',
    umPorVez: 'A internet caiu, e "{oque}" está esperando para sair. Quando ela voltar, o sistema envia sozinho, e você continua daí.',
    redeVoltou: 'A internet voltou.',
    pedacoFalhou: '{oque} ainda não chegou. O sistema continua tentando sozinho.',
    pedacoRecusado: 'O sistema não encontrou esta parte: {oque}.',
    pedaco: 'Esta parte',
    arquivoDemora: 'O arquivo ainda não chegou: {oque}. O sistema está pedindo de novo sozinho.',
    arquivoParado: 'O arquivo pedido em “{oque}” não chegou em {n} tentativas.',
    arquivoParadoAvisado: 'O arquivo pedido em “{oque}” não chegou em {n} tentativas, e a equipe já foi avisada.',
    arquivoSemAcesso: 'Você não tem acesso a este arquivo: {oque}.',
    arquivoErrado: 'O arquivo não veio: {oque}. No lugar dele chegou uma página do sistema, e nada foi salvo. Abra a página de novo e veja o que falta.',
    arquivoRecusado: 'O sistema não encontrou este arquivo: {oque}. Ele pode ter mudado depois que você abriu esta página.',
    equipeAvisada: 'A equipe já foi avisada.',
    segundos: '{n} segundos',
    naoGravou: 'O sistema não confirmou o envio. O que você escreveu continua na tela.',
    insistindo: 'O sistema ainda não respondeu. O envio continua sozinho, sem repetir o registro.',
    caiu: 'O sistema caiu durante o envio, e o que você escreveu está de volta. Antes de enviar de novo, confira na lista se já foi gravado.',
    voltouTexto: 'O que você tinha escrito está de volta.',
    foraDoAr: 'O sistema está fora do ar. Esta página volta sozinha.',
    abrindo: 'Estamos abrindo esta página.',
    rascunho: 'Rascunho salvo às {hora}', rascunhoVoltou: 'Rascunho de {quando} recuperado.', apagarRascunho: 'Apagar rascunho',
    outroRascunho: 'Há outro rascunho deste formulário, de {quando}.', abrirOutro: 'Trocar pelo outro',
    sairTitulo: 'Sair sem salvar?', sairTexto: 'O que você mudou nesta página ainda não foi salvo.',
    continuarEditando: 'Continuar editando', descartar: 'Descartar', salvar: 'Salvar',
    manter: 'Manter como está', digite: 'Para confirmar, escreva {palavra}', digiteErro: 'Escreva {palavra} para confirmar.',
    confereTitulo: 'Confira antes de continuar', corrigir: 'Voltar e corrigir', emBranco: 'em branco',
    faixa: '{de} a {ate} de {total}', porPagina: 'Itens por página', paginas: 'Páginas da lista', pagina: 'Página {n}',
    anterior: 'Página anterior', proxima: 'Próxima página', primeira: 'Primeira página', ultima: 'Última página',
    buscarNaLista: 'Buscar nesta lista', todos: 'Todos', limpar: 'Limpar tudo', limparBusca: 'Limpar a busca', tirar: 'Tirar o filtro {filtro}',
    busca: 'Busca', vazia: 'Ainda não há nada nesta lista.', semResultado: 'Nada foi achado com o que você procurou.',
    nadaCom: 'Nada foi achado com "{termo}".', quisDizer: 'Você quis dizer', parecidos: 'Nada com "{termo}". Os mais parecidos são estes:',
    ordenar: 'Ordenar por {campo}', crescente: 'ordem crescente', decrescente: 'ordem decrescente',
    escolha: 'Escolha uma opção', opcoes: '{n} opções', opcao: '1 opção', abrirOpcoes: 'Abrir as opções', tirarItem: 'Tirar {item}', limparEscolha: 'Limpar a escolha',
    recentes: 'Usados há pouco',
    selecionar: 'Selecionar {item}', selecionarTodos: 'Selecionar todos desta página', selecionados: '{n} selecionados', selecionado: '1 selecionado', cancelarSelecao: 'Cancelar a seleção',
    acoes: 'Ações', passo: 'Passo {n} de {total}: {nome}', andamento: '{feito} de {total}', cancelar: 'Cancelar', arquivo: 'Enviando o arquivo',
    sessaoTitulo: 'O seu tempo de acesso está acabando', sessaoTexto: 'Faltam {n} segundos. Quer continuar trabalhando?',
    sessaoFica: 'Continuar trabalhando', sessaoSai: 'Sair', sessaoAcabou: 'O seu tempo de acesso acabou. Entre de novo para continuar.', saiu: 'Você saiu do sistema.',
    desfazer: 'Desfazer'
  };
  const tempos = {
    esqueleto: 300,          // a tela em desenho cinza
    roda: 1000,              // a roda de um pedaço
    contagem: 10000,         // a espera longa passa a dizer os segundos
    limite: 90000,           // o botão que grava volta se a página nova nunca chegou
    limiteDoLink: 30000,     // o link e a busca voltam antes, porque repetir uma leitura não faz mal
    perguntaSeArquivo: 2000, // o link que parece baixar arquivo confere se a resposta é mesmo um arquivo
    segundoClique: 700,      // o segundo clique de um clique duplo não vale na janela que acabou de abrir
    aviso: 8000,             // o aviso de acerto some
    corte: 20000,            // o pedaço que não respondeu é pedido de novo
    volta: 3000,             // de quanto em quanto tempo se pergunta se o sistema voltou
    digitando: 200,          // a sugestão espera a pessoa parar de digitar
    rascunho: 600,
    sessaoAntes: 60          // segundos antes do fim em que o aviso da sessão aparece
  };
  const ajustes = window.UI_AJUSTES || {};
  Object.assign(textos, ajustes.textos);
  Object.assign(tempos, ajustes.tempos);
  const OPCOES_POR_PAGINA = ajustes.porPagina || [25, 50, 100];
  const OPCOES_PARA_BUSCAR = ajustes.opcoesParaBuscar || 12;      // a lista com esta quantidade de opções, ou mais, ganha a escolha por digitação
  const LETRA_MINIMA = ajustes.letraMinima || 14;

  // ------------------------------------------------------------------------------------------------ apoios

  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const frase = (modelo, valores) => modelo.replace(/\{(\w+)\}/g, (t, k) => (valores && valores[k] !== undefined ? valores[k] : t));
  let contador = 0;
  const novoId = (nome) => 'ui-' + nome + '-' + (contador += 1);
  const numeroBr = (n) => Number(n).toLocaleString('pt-BR');
  const atraso = (fn, ms) => { let t; const g = (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; g.para = () => clearTimeout(t); return g; };

  function cria(tag, atributos, ...filhos) {
    const el = document.createElement(tag);
    Object.entries(atributos || {}).forEach(([k, v]) => {
      if (v === null || v === undefined || v === false) return;
      if (k === 'texto') el.textContent = v;
      else if (typeof v === 'function') el.addEventListener(k, v);
      else el.setAttribute(k, v === true ? '' : v);
    });
    el.append(...filhos.filter((f) => f !== null && f !== undefined && f !== false));
    return el;
  }

  const DESENHOS = {
    x: 'M6 6l12 12M18 6L6 18', certo: 'M5 13l4 4L19 7', erro: 'M12 7v6M12 17h.01M12 2a10 10 0 100 20 10 10 0 000-20z',
    info: 'M12 11v6M12 7h.01M12 2a10 10 0 100 20 10 10 0 000-20z', atencao: 'M12 9v5M12 18h.01M12 3L2 21h20L12 3z',
    antes: 'M15 6l-6 6 6 6', depois: 'M9 6l6 6-6 6', baixo: 'M6 9l6 6 6-6', pontos: 'M5 12h.01M12 12h.01M19 12h.01', vazio: 'M3 13l3-8h12l3 8v6H3v-6zM3 13h5l1 3h6l1-3h5'
  };
  function icone(nome) {
    const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    s.setAttribute('viewBox', '0 0 24 24');
    s.setAttribute('class', 'ui-icone');
    s.setAttribute('aria-hidden', 'true');
    p.setAttribute('d', DESENHOS[nome]);
    s.append(p);
    return s;
  }

  // O navegador pode proibir a guarda de dados. Nesse caso tudo funciona, e só não fica guardado.
  const guarda = (lugar) => {
    let area = null;
    try { area = window[lugar]; area.getItem('ui'); } catch (e) { area = null; }
    return {
      le(k) { try { return JSON.parse(area.getItem(k)); } catch (e) { return null; } },
      poe(k, v) { try { area.setItem(k, JSON.stringify(v)); } catch (e) { /* cheio ou proibido */ } },
      tira(k) { try { area.removeItem(k); } catch (e) { /* proibido */ } },
      chaves() { try { return Object.keys(area); } catch (e) { return []; } }
    };
  };
  const daAba = guarda('sessionStorage'), doAparelho = guarda('localStorage');

  // Sem acento, sem diferença de maiúscula e com um espaço só. Toda busca do pacote passa por aqui.
  const normaliza = (t) => String(t === null || t === undefined ? '' : t).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/\s+/g, ' ').trim();
  const pedacos = (t) => normaliza(t).split(' ').filter(Boolean);

  function distancia(a, b, teto) {
    if (Math.abs(a.length - b.length) > teto) return teto + 1;
    let antes = Array.from({ length: b.length + 1 }, (_, i) => i);
    for (let i = 1; i <= a.length; i += 1) {
      const linha = [i];
      for (let j = 1; j <= b.length; j += 1) linha[j] = Math.min(antes[j] + 1, linha[j - 1] + 1, antes[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      antes = linha;
    }
    return antes[b.length];
  }
  // A palavra mais parecida dentro do que existe na lista. Devolve a frase corrigida, ou nada.
  function corrige(termo, frases) {
    const existentes = new Map();
    frases.forEach((f) => String(f).split(/[^\p{L}\p{N}]+/u).forEach((p) => { if (p.length > 2 && !existentes.has(normaliza(p))) existentes.set(normaliza(p), p); }));
    let mudou = false;
    const saida = String(termo).trim().split(/\s+/).map((original) => {
      const p = normaliza(original);
      if (p.length < 4 || Array.from(existentes.keys()).some((e) => e.includes(p))) return original;
      let melhor = null, menor = p.length < 6 ? 1 : 2;
      existentes.forEach((escrita, e) => { const d = distancia(p, e, menor); if (d < menor || (d === menor && !melhor)) { melhor = escrita; menor = d; } });
      if (melhor) { mudou = true; return melhor.toLowerCase(); }
      return original;
    }).join(' ');
    return mudou ? saida : null;
  }

  // Destaca no texto o que combinou com a busca, com o acento e a maiúscula do original.
  function apagaDestaque(raiz) {
    $$('mark.ui-achado', raiz).forEach((m) => { const pai = m.parentNode; m.replaceWith(...m.childNodes); pai.normalize(); });
  }
  function destaca(raiz, termo) {
    apagaDestaque(raiz);
    const procurados = pedacos(termo);
    if (!procurados.length) return;
    const andador = document.createTreeWalker(raiz, NodeFilter.SHOW_TEXT, {
      acceptNode: (n) => (n.parentElement.closest('script,style,select,textarea,button,svg,[data-ui-menu],.ui-menu-caixa') ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT)
    });
    const nos = [];
    while (andador.nextNode()) nos.push(andador.currentNode);
    nos.forEach((no) => {
      let plano = '';
      const lugar = [];
      let i = 0;
      for (const letra of no.data) {
        const n = letra.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
        for (let k = 0; k < n.length; k += 1) lugar.push(i);
        plano += n;
        i += letra.length;
      }
      lugar.push(i);
      const trechos = [];
      procurados.forEach((p) => { let de = plano.indexOf(p); while (de >= 0) { trechos.push([lugar[de], lugar[de + p.length]]); de = plano.indexOf(p, de + p.length); } });
      if (!trechos.length) return;
      trechos.sort((a, b) => a[0] - b[0]);
      const juntos = [];
      trechos.forEach((t) => { const u = juntos[juntos.length - 1]; if (u && t[0] <= u[1]) u[1] = Math.max(u[1], t[1]); else juntos.push(t.slice()); });
      const pecas = [];
      let fim = 0;
      juntos.forEach(([de, ate]) => { pecas.push(no.data.slice(fim, de), cria('mark', { class: 'ui-achado', texto: no.data.slice(de, ate) })); fim = ate; });
      pecas.push(no.data.slice(fim));
      no.replaceWith(...pecas.filter((p) => p !== ''));
    });
  }

  // O que é dito a quem ouve a tela.
  const ouvintes = {};
  function fala(texto, urgente) {
    if (!document.body) return;
    const tipo = urgente ? 'assertive' : 'polite', casa = $('dialog[open]') || document.body;
    let o = ouvintes[tipo];
    if (!o) { o = ouvintes[tipo] = cria('div', { class: 'ui-ouvinte', 'aria-live': tipo }); }
    if (o.parentNode !== casa) casa.append(o);
    o.textContent = '';
    setTimeout(() => { o.textContent = texto; }, 60);
  }

  const parametro = (nome, base) => new URL(base || location.href, location.href).searchParams.get(nome);
  function comParametros(mudancas, base) {
    const u = new URL(base || location.href, location.href);
    Object.entries(mudancas).forEach(([k, v]) => { if (v === null || v === undefined || v === '') u.searchParams.delete(k); else u.searchParams.set(k, v); });
    return u.href;
  }
  function escreveEndereco(url, novoPasso) {
    try { history[novoPasso ? 'pushState' : 'replaceState'](novoPasso ? null : history.state, '', url); return true; } catch (e) { return false; }
  }
  // Só endereço deste mesmo sistema serve de volta depois da entrada.
  function enderecoNosso(e) {
    if (!e || !/^\/(?![\/\\])/.test(e) || /[\\\u0000-\u001f]/.test(e)) return null;
    try { const u = new URL(e, location.origin); return u.origin === location.origin ? u.pathname + u.search + u.hash : null; } catch (x) { return null; }
  }
  const comoChegou = () => { try { return performance.getEntriesByType('navigation')[0].type; } catch (e) { return 'navigate'; } };
  const usuario = () => { const e = $('[data-ui-usuario]'); return e ? e.getAttribute('data-ui-usuario') : ''; };
  const metodoDe = (f, b) => ((b && b.getAttribute('formmethod')) || f.getAttribute('method') || 'get').toLowerCase();
  const destinoDe = (f, b) => new URL((b && b.getAttribute('formaction')) || f.getAttribute('action') || location.href, location.href).href;

  // Um campo chamado id, ou reset, toma o lugar da propriedade do formulário. Por isso o nome vem do atributo e a limpeza vem do modelo do navegador.
  const idDe = (forma) => forma.getAttribute('id') || '';
  function limpaForma(forma) {
    HTMLFormElement.prototype.reset.call(forma);
    $$('select', forma).forEach((s) => s.uiEscolha && s.uiEscolha.atualiza());
  }
  // Põe um elemento de posição fixa num ponto da tela. Dentro de um bloco com transform, o navegador conta a partir do bloco, e a diferença é medida.
  function poeNaTela(el, x, y) {
    el.style.left = el.style.top = '0px';
    const r = el.getBoundingClientRect(), escala = (el.offsetWidth && r.width / el.offsetWidth) || 1;
    el.style.left = (x - r.left) / escala + 'px';
    el.style.top = (y - r.top) / escala + 'px';
  }

  // ------------------------------------------------------------------------------------------------ espera do botão (1, 2 e 10)

  const presos = new Map();
  function prende(el, texto) {
    if (!el || presos.has(el)) return;
    const cs = getComputedStyle(el), roda = cria('span', { class: 'ui-roda', 'aria-hidden': 'true' });
    const antes = { desligado: el.getAttribute('aria-disabled'), ocupado: el.getAttribute('aria-busy'), largura: el.style.minWidth, posicao: el.style.position, roda, filhos: null };
    const escrito = texto || el.getAttribute('data-ui-texto-espera');
    let jeito = 'margem';
    if (el.matches('input')) jeito = 'campo';
    else if (cs.display === 'inline' && el.matches('a')) jeito = 'linha';
    else if (el.offsetWidth <= 56) jeito = 'icone';
    else if (el.matches('a') && !/center/.test(cs.textAlign + cs.justifyContent)) jeito = 'fim';
    else if (parseFloat(cs.paddingLeft) < 24) jeito = 'dentro';
    if (jeito !== 'linha' && jeito !== 'campo') {
      const sobra = cs.boxSizing === 'border-box' ? 0 : ['paddingLeft', 'paddingRight', 'borderLeftWidth', 'borderRightWidth'].reduce((s, k) => s + parseFloat(cs[k]), 0);
      el.style.minWidth = (el.offsetWidth - sobra) + 'px';
      if (cs.position === 'static' && jeito !== 'dentro') el.style.position = 'relative';
      if (escrito && jeito !== 'icone') { antes.filhos = Array.from(el.childNodes); el.replaceChildren(escrito); }
      if (jeito === 'dentro') el.prepend(roda); else el.append(roda);
    }
    el.setAttribute('data-ui-esperando', jeito);
    el.setAttribute('aria-disabled', 'true');
    el.setAttribute('aria-busy', 'true');
    presos.set(el, antes);
  }
  function solta(el) {
    const antes = presos.get(el);
    if (!antes) return;
    presos.delete(el);
    antes.roda.remove();
    if (antes.filhos) el.replaceChildren(...antes.filhos);
    el.style.minWidth = antes.largura;
    el.style.position = antes.posicao;
    el.removeAttribute('data-ui-esperando');
    [['aria-disabled', antes.desligado], ['aria-busy', antes.ocupado]].forEach(([k, v]) => { if (v === null) el.removeAttribute(k); else el.setAttribute(k, v); });
  }
  // Para o botão que chama uma função do projeto: UI.espera(botao, promessa).
  function espera(el, promessa, texto) {
    prende(el, texto);
    const fim = () => solta(el);
    Promise.resolve(promessa).then(fim, fim);
    return promessa;
  }

  // ------------------------------------------------------------------------------------------------ troca de página (11)

  let viagem = null, barra = null;
  const enviando = new WeakSet();

  // O Safari congela a tela quando a troca de página começa: nada que o código mude depois disso aparece. Só continuam as animações de giro, de
  // deslize e de transparência que já estavam na tela. Por isso o cinza, a barra e o desenho entram todos antes da troca, os dois últimos
  // transparentes, e uma animação os revela sozinha depois de `tempos.esqueleto`. A troca só começa depois de a tela ser pintada.
  const revela = (el) => { el.classList.add('ui-revela'); el.style.animationDuration = tempos.esqueleto * 100 + 'ms'; return el; };

  function desenho(molde, altura) {
    const pulso = cria('div', { class: 'ui-pulso' }), caixa = cria('div', { class: 'ui-esqueleto', 'aria-hidden': 'true' }, pulso);
    const modelo = molde && molde[0] === '#' ? $(molde) : null;
    if (modelo && modelo.content) { pulso.append(modelo.content.cloneNode(true)); return caixa; }
    if (molde === 'cartoes') {
      const n = Math.max(3, Math.ceil(altura / 176) * 3);
      pulso.classList.add('ui-esqueleto-cartoes');
      for (let i = 0; i < n; i += 1) pulso.append(cria('div', {}, cria('i'), cria('i'), cria('i')));
      return caixa;
    }
    pulso.append(cria('i', { class: 'ui-esq-titulo' }));
    const linhas = Math.max(3, Math.floor((altura - 72) / 56));
    for (let i = 0; i < linhas; i += 1) {
      pulso.append(cria('div', { class: molde === 'texto' ? 'ui-esq-texto' : 'ui-esq-linha' }, cria('i'), molde !== 'texto' && cria('i'), molde !== 'texto' && cria('i')));
    }
    return caixa;
  }
  function fundoDe(el) {
    for (let e = el; e; e = e.parentElement) { const c = getComputedStyle(e).backgroundColor; if (c && !/^(transparent|rgba\(.*, 0\))$/.test(c)) return c; }
    return '#FFFFFF';
  }
  function cobre(regiao, molde) {
    if (regiao.querySelector(':scope > .ui-esqueleto')) return null;
    const r = regiao.getBoundingClientRect(), alto = Math.max(0, -r.top), visivel = Math.max(120, Math.min(r.height - alto, window.innerHeight - Math.max(r.top, 0)));
    const cinza = revela(desenho(molde || (regiao.querySelector('table') ? 'tabela' : 'texto'), visivel)), posicao = regiao.style.position, ocupado = regiao.getAttribute('aria-busy');
    if (getComputedStyle(regiao).position === 'static') regiao.style.position = 'relative';
    cinza.style.top = alto + 'px';
    cinza.style.height = visivel + 'px';
    cinza.style.backgroundColor = fundoDe(regiao);
    regiao.append(cinza);
    return {
      agora() { regiao.setAttribute('data-ui-coberta', ''); regiao.setAttribute('aria-busy', 'true'); },
      desfaz() {
        cinza.remove();
        regiao.removeAttribute('data-ui-coberta');
        regiao.style.position = posicao;
        if (ocupado === null) regiao.removeAttribute('aria-busy'); else regiao.setAttribute('aria-busy', ocupado);
      }
    };
  }
  const depoisDePintar = (fn) => {
    let feito = false;
    const vai = () => { if (!feito) { feito = true; fn(); } };
    // o Safari precisa de 3 pinturas (uns 50 milissegundos) para pôr o desenho cinza de pé, e os outros navegadores, de uma
    let faltam = 'GestureEvent' in window ? 3 : 1;
    const pinta = () => { faltam -= 1; if (faltam) requestAnimationFrame(pinta); else setTimeout(vai, 0); };
    requestAnimationFrame(pinta);
    setTimeout(vai, 200);      // a aba escondida não pinta
  };
  // `segue` começa a troca de página e devolve false quando outro código a cancelou. Sem ela, quem chamou cuida da troca.
  function parte(el, forma, regiao, molde, segue, destino) {
    chega();
    const v = viagem = { el, forma, capa: null, nome: el ? nomeDoBotao(el) : '' };
    if (el) prende(el);
    if (forma) enviando.add(forma);
    barra = revela(cria('div', { class: 'ui-barra-do-topo', 'aria-hidden': 'true' }));
    document.body.append(barra);
    if (regiao) v.capa = cobre(regiao, molde);
    v.t1 = setTimeout(() => { if (v.capa) v.capa.agora(); fala(forma && metodoDe(forma) === 'post' ? textos.gravando : textos.carregando); }, tempos.esqueleto);
    v.t2 = setTimeout(chega, forma && metodoDe(forma, el) === 'post' ? tempos.limite : tempos.limiteDoLink);
    if (segue) depoisDePintar(() => { if (viagem !== v) return; v.foi = true; if (segue() !== false) veSeFicou(v, destino); });
  }
  // A troca pode acabar sem página nova: a resposta era um arquivo, ou a pessoa apertou Parar ou Voltar. Nesses casos a espera sai da tela.
  const PARECE_ARQUIVO = /baix|export|downlo|relatorio|planilh|arquivo|anexo|document|extrato|boleto|recibo|imprim|pdf|csv|xls|zip/;
  function veSeFicou(v, destino) {
    if ('GestureEvent' in window) {       // o Safari para de pintar enquanto espera a página. Se ele volta a pintar, a espera acabou e a página é a mesma
      let batidas = 0;
      const relogio = setInterval(() => { if (viagem !== v) clearInterval(relogio); batidas = document.hidden ? 0 : batidas + 1; }, 50);
      const pinta = () => {
        if (viagem !== v) return;
        if (batidas >= 6) { clearInterval(relogio); setTimeout(() => { if (viagem === v) chega(); }, 300); return; }
        batidas = 0;
        requestAnimationFrame(pinta);
      };
      requestAnimationFrame(pinta);
    }
    // o Chrome não avisa que a resposta era um arquivo. Só para o que parece arquivo, o pacote pergunta o tipo da resposta, sem pedir o conteúdo
    const u = destino && new URL(destino, location.href);
    if (!u || u.origin !== location.origin || !PARECE_ARQUIVO.test(normaliza(v.nome + ' ' + u.pathname + u.search))) return;
    setTimeout(() => {
      if (viagem !== v) return;
      busca(u.href, { method: 'HEAD', cache: 'no-store' }, 10000).then((r) => {
        const tipo = r.headers.get('content-type') || '';
        if (viagem === v && r.ok && (/attachment/i.test(r.headers.get('content-disposition') || '') || (tipo && !/html|xml/i.test(tipo)))) chega();
      }).catch(() => {});
    }, tempos.perguntaSeArquivo);
  }
  if (window.navigation && window.navigation.addEventListener) {
    let mesmaPagina = 0;
    window.navigation.addEventListener('navigate', (e) => {
      const v = viagem;
      if (e.destination && e.destination.sameDocument) { if (e.navigationType !== 'traverse') mesmaPagina = Date.now(); return; }
      // um pushState da página no meio da espera também cancela o aviso, mas a troca continua
      if (v && v.foi && e.signal) e.signal.addEventListener('abort', () => setTimeout(() => { if (viagem === v && Date.now() - mesmaPagina > 100) chega(); }, 0));
    });
  }
  function chega() {
    if (!viagem) return;
    const v = viagem;
    viagem = null;
    clearTimeout(v.t1);
    clearTimeout(v.t2);
    if (v.capa) v.capa.desfaz();
    if (barra) barra.remove();
    barra = null;
    if (v.el) solta(v.el);
    if (v.forma) enviando.delete(v.forma);
  }
  // Segura a troca do navegador até a tela ser pintada. Se outro código da página ainda cuidar do mesmo clique e o cancelar, a troca não acontece.
  function segura(e) {
    const s = { outro: false };
    e.preventDefault();
    try {
      Object.defineProperty(e, 'defaultPrevented', { configurable: true, get: () => s.outro });
      Object.defineProperty(e, 'preventDefault', { configurable: true, value: () => { s.outro = true; } });
    } catch (erro) { /* o navegador não deixou, e a troca segue */ }
    return s;
  }
  // O envio de verdade, sem repetir os avisos de envio para os outros códigos da página. O valor e os endereços do botão clicado vão junto.
  function mandaForma(forma, b) {
    const antes = {}, dele = b && b.name ? cria('input', { type: 'hidden', name: b.name, value: b.value }) : null;
    if (dele) forma.append(dele);
    ['action', 'method', 'enctype'].forEach((k) => { if (b && b.hasAttribute('form' + k)) { antes[k] = forma.getAttribute(k); forma.setAttribute(k, b.getAttribute('form' + k)); } });
    HTMLFormElement.prototype.submit.call(forma);
    if (dele) dele.remove();
    Object.entries(antes).forEach(([k, v]) => { if (v === null) forma.removeAttribute(k); else forma.setAttribute(k, v); });
  }
  function regiaoDe(el) {
    const perto = el.closest('[data-ui-regiao]');
    return perto || $('[data-ui-conteudo]') || $('main');
  }
  const moldeDe = (el, regiao) => el.getAttribute('data-ui-esqueleto') || (regiao && regiao.getAttribute('data-ui-esqueleto')) || '';
  const ARQUIVO = /\.(pdf|docx?|xlsx?|pptx?|csv|ods|odt|zip|xml|json|txt|png|jpe?g|mp[34])$/i;

  // O link que troca de página nesta mesma aba. Os outros não ficam esperando.
  function linkQueTroca(a, e) {
    if (!a || !a.href || a.hasAttribute('download') || (a.target && a.target !== '_self')) return false;
    if (e && (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey)) return false;
    if (!/^(https?|file):$/.test(a.protocol)) return false;
    return !(a.href.split('#')[0] === location.href.split('#')[0] && a.href.includes('#'));
  }

  // ------------------------------------------------------------------------------------------------ internet caída (30)

  let faixaDaRede = null, sondando = null;
  const semRede = () => navigator.onLine === false;
  const sonda = () => fetch(location.href, { method: 'HEAD', cache: 'no-store', credentials: 'same-origin' }).then(() => true, () => false);
  let esperandoRede = null;       // um só por vez: quando a rede volta, só uma troca de página acontece
  function avisaRede() {
    if (!faixaDaRede) {
      faixaDaRede = cria('div', { class: 'ui-rede', role: 'status' });
      document.body.append(faixaDaRede);
      setTimeout(() => { if (faixaDaRede) faixaDaRede.append(icone('atencao'), cria('span', { texto: textos.semRede })); }, 30);
    }
    if (!sondando) sondando = setInterval(() => { sonda().then((ok) => { if (ok) redeVoltou(); }); }, tempos.volta);
  }
  function redeVoltou() {
    clearInterval(sondando);
    sondando = null;
    if (faixaDaRede) { faixaDaRede.remove(); faixaDaRede = null; fala(textos.redeVoltou); }
    const e = esperandoRede;
    esperandoRede = null;
    if (e) { solta(e.el); e.acao(); }
  }
  window.addEventListener('offline', () => { if (document.body) avisaRede(); });
  window.addEventListener('online', redeVoltou);
  function guardaParaDepois(el, acao, grava) {
    const antes = esperandoRede;
    avisaRede();
    if (antes && antes.grava) {       // o envio prometido sai primeiro, e o segundo clique é avisado em vez de cancelar o envio
      const dizeres = frase(textos.umPorVez, { oque: antes.nome });
      setTimeout(() => { const s = faixaDaRede && $('span', faixaDaRede); if (s) s.textContent = dizeres; }, 40);
      fala(dizeres);
      return;
    }
    if (antes) solta(antes.el);
    esperandoRede = { el, acao, grava, nome: nomeDoBotao(el) };
    prende(el, textos.esperandoRede);
    sonda().then((ok) => { if (ok) redeVoltou(); });
  }

  // ------------------------------------------------------------------------------------------------ janelas e perguntas (26, 28, 29, 46)

  const pilha = [];
  let ultimoToque = null, ultimoPonto = null, janelaMudou = null, voltaNossa = false;
  // A janela que abre ou fecha põe outro botão debaixo do mouse, e o segundo clique de um clique duplo cairia nele.
  const mudouJanela = () => { janelaMudou = ultimoPonto && Date.now() - ultimoPonto.quando < 1500 ? { x: ultimoPonto.x, y: ultimoPonto.y, quando: Date.now() } : null; };
  const segundoClique = (e) => !!janelaMudou && e.isTrusted && e.detail > 0 && Date.now() - janelaMudou.quando < tempos.segundoClique && Math.abs(e.clientX - janelaMudou.x) <= 10 && Math.abs(e.clientY - janelaMudou.y) <= 10;
  // Abrir uma janela põe um passo no histórico. Quem sai dela por um link usa esse passo, para o Voltar não ter um passo que não faz nada.
  const passoDaJanela = () => { const s = history.state; return !!(s && s.uiJanela && pilha.some((p) => p.historia && p.janela.id === s.uiJanela)); };
  const temFoco = (raiz) => $$('a[href],button,input,select,textarea,summary,[tabindex]', raiz).filter((e) => !e.disabled && e.tabIndex >= 0 && e.type !== 'hidden' && e.getClientRects().length);

  function abre(janela, opcoes) {
    if (typeof janela === 'string') janela = document.getElementById(janela.replace(/^#/, ''));
    if (!janela || janela.open) return janela;
    preparaJanela(janela);
    const o = opcoes || {}, topo = pilha[pilha.length - 1];
    // no Safari o clique não põe o cursor no botão, e quem recebe a volta é o último lugar clicado
    const ativo = document.activeElement, dono = ultimoToque && ultimoToque.isConnected && (!ativo || ativo.contains(ultimoToque)) ? ultimoToque : ativo;
    if (topo) { topo.suspensa = true; topo.janela.close(); }      // nunca uma janela sobre outra: a de baixo espera e volta
    const estado = { janela, dono, historia: !!o.historia, aoFechar: o.aoFechar };
    pilha.push(estado);
    janela.showModal();
    mudouJanela();
    const primeiro = $('[autofocus]', janela) || temFoco(janela).filter((e) => !e.classList.contains('ui-fecha'))[0] || temFoco(janela)[0];
    if (primeiro) primeiro.focus();
    if (estado.historia) { try { history.pushState({ uiJanela: janela.id }, ''); } catch (e) { estado.historia = false; } }
    return janela;
  }
  function fecha(janela, resposta, peloVoltar) {
    const i = pilha.findIndex((p) => p.janela === janela);
    if (i < 0) return;
    const [estado] = pilha.splice(i, 1);
    if (janela.open) janela.close();
    mudouJanela();
    if (estado.historia && !peloVoltar && history.state && history.state.uiJanela === janela.id) { voltaNossa = true; history.back(); }
    const baixo = pilha[pilha.length - 1];
    if (baixo && baixo.suspensa) { baixo.suspensa = false; baixo.janela.showModal(); }
    if (estado.dono && estado.dono.isConnected) estado.dono.focus();
    if (estado.aoFechar) estado.aoFechar(resposta);
  }
  function preparaJanela(janela) {
    if (janela.hasAttribute('data-ui-pronta')) return;
    janela.setAttribute('data-ui-pronta', '');
    janela.classList.add('ui-janela');
    if (!janela.id) janela.id = novoId('janela');
    const titulo = $('h1,h2,h3', janela);
    if (titulo && !janela.hasAttribute('aria-labelledby') && !janela.hasAttribute('aria-label')) { titulo.id = titulo.id || novoId('titulo'); janela.setAttribute('aria-labelledby', titulo.id); }
    if (!$('.ui-fecha', janela)) janela.append(cria('button', { type: 'button', class: 'ui-fecha', 'aria-label': textos.fechar, 'data-ui-fecha': '' }, icone('x')));
    janela.addEventListener('cancel', (e) => { e.preventDefault(); fecha(janela, 'fechou'); });
    janela.addEventListener('close', () => { const p = pilha.find((q) => q.janela === janela); if (p && !p.suspensa && !janela.open) fecha(janela, 'fechou'); });
    janela.addEventListener('keydown', (e) => {
      if (e.key !== 'Tab') return;
      const todos = temFoco(janela);
      if (!todos.length) { e.preventDefault(); return; }
      const dentro = janela.contains(document.activeElement) && document.activeElement !== janela, primeiro = todos[0], ultimo = todos[todos.length - 1];
      if (e.shiftKey && (!dentro || document.activeElement === primeiro)) { e.preventDefault(); ultimo.focus(); }
      else if (!e.shiftKey && (!dentro || document.activeElement === ultimo)) { e.preventDefault(); primeiro.focus(); }
    });
  }

  // Devolve a promessa de 'sim', 'nao', 'outro' ou 'fechou' (o X e o Esc, que nunca confirmam nada).
  function pergunta(o) {
    return new Promise((responde) => {
      const janela = cria('dialog', { class: 'ui-janela ui-pergunta' }, cria('h2', { texto: o.titulo }));
      if (o.texto) janela.append(cria('p', { texto: o.texto }));
      if (o.conteudo) janela.append(o.conteudo);
      let palavra = null;
      if (o.palavra) {
        palavra = cria('input', { type: 'text', id: novoId('palavra'), autocomplete: 'off', autocapitalize: 'none', spellcheck: 'false' });
        janela.append(cria('div', { class: 'ui-campo' }, cria('label', { for: palavra.id, texto: frase(textos.digite, { palavra: o.palavra }) }), palavra));
        palavra.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); sim.click(); } });
      }
      const nao = cria('button', { type: 'button', class: 'ui-botao', texto: o.nao || textos.manter, click: () => fecha(janela, 'nao') });
      const sim = cria('button', { type: 'button', class: 'ui-botao ' + (o.perigo ? 'ui-perigo' : 'ui-principal'), texto: o.sim, click: () => {
        if (palavra && normaliza(palavra.value) !== normaliza(o.palavra)) { erroNo(palavra, frase(textos.digiteErro, { palavra: o.palavra })); palavra.focus(); return; }
        fecha(janela, 'sim');
      } });
      const outro = o.outro && cria('button', { type: 'button', class: 'ui-botao', texto: o.outro, click: () => fecha(janela, 'outro') });
      if (!palavra) nao.setAttribute('autofocus', '');
      janela.append(cria('div', { class: 'ui-acoes' }, nao, outro, sim));
      document.body.append(janela);
      abre(janela, { aoFechar: (r) => { janela.remove(); responde(r); } });
      if (o.aoAbrir) o.aoAbrir(janela, (r) => fecha(janela, r));
    });
  }
  const nomeDoBotao = (b) => (b ? (b.value && b.matches('input') ? b.value : b.textContent).replace(/\s+/g, ' ').trim() : '');
  const perguntaDe = (el) => pergunta({
    titulo: el.getAttribute('data-ui-pergunta'), texto: el.getAttribute('data-texto'), sim: el.getAttribute('data-sim') || nomeDoBotao(el), nao: el.getAttribute('data-nao'),
    palavra: el.getAttribute('data-palavra'), perigo: el.getAttribute('data-perigo') !== 'nao'
  });

  window.addEventListener('popstate', () => { if (voltaNossa) voltaNossa = false; else if (viagem) { if (viagem.foi) window.stop(); chega(); } const topo = pilha[pilha.length - 1]; if (topo && topo.historia) fecha(topo.janela, 'fechou', true); });

  // ------------------------------------------------------------------------------------------------ avisos (24, 25, 27)

  const ICONE_DO_TIPO = { certo: 'certo', erro: 'erro', atencao: 'atencao', info: 'info' };
  let casaDosAvisos = null;
  // Fechado pelo teclado, o aviso devolve o cursor ao lugar em que a pessoa estava antes de entrar nele, ou ao conteúdo da página. Sem isso o Tab seguinte recomeçava no alto, a 27 paradas dali.
  function fechaAviso(el) {
    const dentro = el.contains(document.activeElement), volta = el.uiDeOnde;
    el.remove();
    const alvo = volta && volta.isConnected && volta.getClientRects().length ? volta : $('main');
    if (!dentro || !alvo) return;
    if (alvo !== volta && !alvo.hasAttribute('tabindex')) alvo.setAttribute('tabindex', '-1');
    alvo.focus({ preventScroll: alvo !== volta });
  }
  const guardaDeOnde = (el) => el.addEventListener('focusin', (e) => { if (e.relatedTarget && !el.contains(e.relatedTarget)) el.uiDeOnde = e.relatedTarget; });
  function avisoQueSome(filhos, tempo) {
    if (!casaDosAvisos) { casaDosAvisos = cria('div', { class: 'ui-avisos' }); }
    if (!casaDosAvisos.isConnected) document.body.append(casaDosAvisos);
    const caixa = cria('div', { class: 'ui-aviso', 'data-tipo': 'certo' }, icone('certo'), cria('div', { class: 'ui-aviso-texto' }, ...filhos));
    let resta = tempo || tempos.aviso, desde = Date.now(), t = null;
    const some = () => { clearTimeout(t); fechaAviso(caixa); };
    guardaDeOnde(caixa);
    const anda = () => { desde = Date.now(); clearTimeout(t); t = setTimeout(some, resta); };
    const para = () => { clearTimeout(t); resta = Math.max(1500, resta - (Date.now() - desde)); };
    caixa.append(cria('button', { type: 'button', class: 'ui-fecha', 'aria-label': textos.fechar, click: some }, icone('x')));
    caixa.addEventListener('mouseenter', para);
    caixa.addEventListener('mouseleave', anda);
    caixa.addEventListener('focusin', para);
    caixa.addEventListener('focusout', anda);
    casaDosAvisos.append(caixa);
    fala(caixa.textContent);
    anda();
    return { some, caixa };
  }
  function faixa(texto, tipo, antesDe) {
    const f = cria('div', { 'data-ui-aviso': tipo || 'info', texto });
    if (antesDe) antesDe.before(f); else ($('main') || document.body).prepend(f);
    ligaAviso(f);
    return f;
  }
  // UI.aviso('Pedido 42 aberto.', { link: ['Ver pedido', '/pedidos/42'], desfazer: funcao })
  function aviso(texto, o) {
    const p = o || {};
    if (p.tipo && p.tipo !== 'certo') return faixa(texto, p.tipo);
    const filhos = [cria('span', { texto })];
    let a = null;
    if (p.link) filhos.push(' ', cria('a', { href: p.link[1], texto: p.link[0] }));
    if (p.desfazer) filhos.push(' ', cria('button', { type: 'button', class: 'ui-botao ui-pequeno', texto: textos.desfazer, click: (e) => {
      espera(e.currentTarget, Promise.resolve(p.desfazer()).then(() => a.some()));
    } }));
    a = avisoQueSome(filhos, p.tempo);
    return a;
  }
  function ligaAviso(el) {
    const tipo = el.getAttribute('data-ui-aviso') || 'info';
    if (tipo === 'certo') {
      const repetido = /reload|back_forward/.test(comoChegou()) && !paginaPronta;
      const filhos = Array.from(el.childNodes);
      (el.getAttribute('data-tira') || '').split(' ').filter(Boolean).forEach((p) => escreveEndereco(comParametros({ [p]: null })));
      el.remove();
      if (!repetido) avisoQueSome(filhos, Number(el.getAttribute('data-tempo')) || 0);
      return;
    }
    el.classList.add('ui-faixa');
    if (!el.hasAttribute('role')) el.setAttribute('role', tipo === 'erro' ? 'alert' : 'status');
    const corpo = cria('div', { class: 'ui-aviso-texto' }, ...Array.from(el.childNodes));
    el.append(icone(ICONE_DO_TIPO[tipo] || 'info'), corpo, cria('button', { type: 'button', class: 'ui-fecha', 'aria-label': textos.fechar, click: () => fechaAviso(el) }, icone('x')));
    guardaDeOnde(el);
  }

  // ------------------------------------------------------------------------------------------------ formulários: erro no campo e resumo (14, 15)

  const nossos = new WeakSet(), comErro = new Map(), doServidor = new WeakSet();
  const camposDe = (forma) => Array.from(forma.elements).filter((c) => c.matches('input,select,textarea') && !c.disabled && !/^(hidden|submit|button|reset|image)$/.test(c.type) && !c.readOnly);
  const visivelDe = (campo) => (campo.uiEscolha ? campo.uiEscolha.input : campo);
  function rotulo(campo) {
    if (campo.hasAttribute('data-ui-nome')) return campo.getAttribute('data-ui-nome');
    let texto = '';
    if (campo.type === 'radio') { const l = campo.closest('fieldset') && $('legend', campo.closest('fieldset')); if (l) texto = l.textContent; }
    const donos = texto ? [] : (campo.uiRotulos || Array.from(campo.labels || []));
    if (donos.length) {
      const copia = donos[0].cloneNode(true);
      $$('input,select,textarea,button,svg,ul,.ui-erro,.ui-escolha,.ui-senha', copia).forEach((x) => x.remove());
      texto = copia.textContent;
    }
    const de = campo.getAttribute('aria-labelledby');
    texto = texto || campo.getAttribute('aria-label') || (de && de.split(' ').map((i) => { const x = document.getElementById(i); return x ? x.textContent : ''; }).join(' ')) || campo.placeholder || campo.name;
    return texto.replace(/\s+/g, ' ').replace(/[\s*:]+$/, '').trim();
  }
  function motivo(campo) {
    const v = campo.validity, nome = rotulo(campo), a = (k) => campo.getAttribute(k);
    const emBranco = campo.required && /^(text|search|email|tel|url|textarea|password)$/.test(campo.type) && !campo.value.trim();
    if (v.customError) return campo.validationMessage;
    if (v.badInput) return a('data-errado') || frase(textos.numero, { campo: nome });
    if (v.valueMissing || emBranco) {
      const modelo = campo.type === 'checkbox' ? textos.faltaMarcar : (campo.matches('select') || campo.type === 'radio' ? textos.faltaEscolha : textos.falta);
      return a('data-falta') || frase(modelo, { campo: nome });
    }
    if (v.valid) return '';
    if (a('data-errado')) return a('data-errado');
    if (v.typeMismatch) return campo.type === 'email' ? textos.email : textos.endereco;
    if (v.tooShort) return frase(textos.curto, { campo: nome, n: campo.minLength });
    if (v.tooLong) return frase(textos.comprido, { campo: nome, n: campo.maxLength });
    if (v.rangeUnderflow) return frase(textos.menor, { campo: nome, n: campo.min.replace('.', ',') });
    if (v.rangeOverflow) return frase(textos.maior, { campo: nome, n: campo.max.replace('.', ',') });
    return a('title') || frase(textos.formato, { campo: nome });
  }
  const donoDoErro = (campo) => (campo.type === 'radio' && campo.form ? (Array.from(campo.form.elements).find((c) => c.type === 'radio' && c.name === campo.name) || campo) : campo);
  function lugarDoErro(campo) {
    if (campo.type === 'radio') { const f = campo.closest('fieldset'); if (f) return f.lastElementChild; }
    const caixa = campo.closest('.ui-senha') || (campo.uiEscolha && campo.uiEscolha.caixa) || campo, dono = caixa.closest('label');
    if (dono) return dono;
    if (/checkbox|radio/.test(campo.type) && campo.labels && campo.labels[0]) return campo.labels[0].compareDocumentPosition(caixa) & 2 ? caixa : campo.labels[0];
    let depois = caixa;       // o nome que flutua dentro do campo depende de vir logo depois dele, e a frase do erro entra depois do nome
    for (let e = caixa.nextElementSibling; e && ((e.matches('label') && Array.from(campo.uiRotulos || campo.labels || []).includes(e)) || e.matches('.ui-senha-botao')); e = e.nextElementSibling) depois = e;
    return depois;
  }
  function erroNo(campo, texto) {
    campo = donoDoErro(campo);
    const alvo = visivelDe(campo);
    let e = comErro.get(campo);
    if (!e) {
      const p = cria('p', { class: 'ui-erro', id: novoId('erro') }, icone('erro'), cria('span'));
      lugarDoErro(campo).after(p);
      e = { p, antes: alvo.getAttribute('aria-describedby') };
      comErro.set(campo, e);
      alvo.setAttribute('aria-describedby', ((e.antes || '') + ' ' + p.id).trim());
      alvo.setAttribute('aria-invalid', 'true');
      alvo.setAttribute('data-ui-invalido', '');
    }
    e.p.lastChild.textContent = texto;
    e.p.classList.remove('ui-sentada');
    e.p.removeAttribute('style');
  }
  // A frase de quem só saiu do campo fica logo embaixo dele, por cima do que houver ali, e não ocupa lugar: nada da página se mexe, e o botão que a pessoa vai clicar continua
  // onde estava (28/12/2026). Ela nunca cobre o campo, porque a frase comprida quebra em 3 linhas e escondia o que a pessoa escreveu. Quando a pessoa entra em outro campo,
  // ela ganha a linha dela.
  // Quando a pessoa envia o formulário, ela passa a ocupar a linha dela, embaixo do campo.
  function senta(campo) {
    const e = comErro.get(donoDoErro(campo)), alvo = visivelDe(campo);
    if (!e || /checkbox|radio/.test(campo.type)) return;
    const p = e.p;
    p.classList.add('ui-sentada');
    const c = alvo.getBoundingClientRect(), base = p.offsetParent || document.documentElement, b = base.getBoundingClientRect();
    p.style.maxWidth = c.width - 16 + 'px';
    p.style.left = c.left + 8 - b.left - base.clientLeft + base.scrollLeft + 'px';
    p.style.top = c.bottom + 2 - b.top - base.clientTop + base.scrollTop + 'px';
  }
  window.addEventListener('resize', () => $$('.ui-sentada').forEach((p) => { const c = $('[aria-describedby~="' + p.id + '"]'); if (c) senta(c.uiSelect || c); }));
  function tiraErro(campo) {
    campo = donoDoErro(campo);
    const e = comErro.get(campo);
    if (!e) return;
    const alvo = visivelDe(campo);
    comErro.delete(campo);
    doServidor.delete(campo);
    e.p.remove();
    alvo.removeAttribute('aria-invalid');
    alvo.removeAttribute('data-ui-invalido');
    if (e.antes) alvo.setAttribute('aria-describedby', e.antes); else alvo.removeAttribute('aria-describedby');
    if (e.linha) { e.linha.classList.add('ui-corrigido'); e.linha.append(cria('span', { texto: ' (' + textos.corrigido + ')' })); }
  }
  // Mostra os erros de um formulário: um erro leva o cursor ao campo, e vários ganham a caixa do alto.
  function mostraErros(forma, erros) {
    const velho = $('.ui-resumo', forma);
    if (velho) velho.remove();
    erros.forEach(([campo, texto]) => erroNo(campo, texto));
    if (erros.length < 2) {
      if (erros.length) { const alvo = visivelDe(erros[0][0]); alvo.focus(); alvo.scrollIntoView({ block: 'center' }); fala(erros[0][1], true); }
      return;
    }
    const lista = cria('ul'), titulo = cria('p', { class: 'ui-resumo-titulo', texto: frase(textos.resumo, { n: erros.length }) });
    const caixa = cria('div', { class: 'ui-resumo', role: 'group', tabindex: '-1' }, titulo, lista);
    titulo.id = novoId('resumo');
    caixa.setAttribute('aria-labelledby', titulo.id);
    erros.forEach(([campo, texto]) => {
      const alvo = visivelDe(campo);
      alvo.id = alvo.id || novoId('campo');
      const linha = cria('li', {}, cria('a', { href: '#' + alvo.id, texto, click: (e) => { e.preventDefault(); alvo.focus(); alvo.scrollIntoView({ block: 'center' }); } }));
      comErro.get(donoDoErro(campo)).linha = linha;
      lista.append(linha);
    });
    forma.prepend(caixa);
    caixa.focus();
    caixa.scrollIntoView({ block: 'nearest' });
  }
  function confere(forma) {
    const erros = [], vistos = new Set();
    camposDe(forma).forEach((c) => {
      const dono = donoDoErro(c);
      if (vistos.has(dono) || !visivelDe(c).getClientRects().length) return;
      vistos.add(dono);
      const m = motivo(c);
      if (m) erros.push([dono, m]); else tiraErro(dono);
    });
    return erros;
  }
  const mexidos = new WeakSet();
  let comMouse = false, depoisDoMouse = [], relogioDoMouse = 0;
  // o apertar cancela o relógio do clique de antes, que soltava a frase entre o apertar e o soltar deste clique
  window.addEventListener('pointerdown', () => { comMouse = true; clearTimeout(relogioDoMouse); }, true);
  const mouseSolto = () => { clearTimeout(relogioDoMouse); relogioDoMouse = setTimeout(() => { comMouse = false; const f = depoisDoMouse; depoisDoMouse = []; f.forEach((x) => x()); }, 30); };
  window.addEventListener('pointerup', mouseSolto, true);
  window.addEventListener('pointercancel', mouseSolto, true);

  document.addEventListener('focusout', (e) => {
    const c = e.target.uiSelect || e.target, forma = c.form;
    if (!forma || !nossos.has(forma) || !c.matches('input,select,textarea') || c.type === 'radio') return;
    const para = e.relatedTarget;
    if (para && para.uiDaSenha === e.target) return;
    if (para && (para.closest('.ui-senha') || para.closest('.ui-escolha')) && (para.closest('.ui-senha,.ui-escolha').contains(e.target))) return;
    const agora = () => {
      if (!c.isConnected || document.activeElement === e.target || viagem) return;
      const vazio = c.type === 'checkbox' ? !c.checked : !c.value;
      // o campo vazio só é cobrado de quem escreveu nele ou passou por ele para ir a outro campo do mesmo formulário
      if (vazio && !mexidos.has(c) && !(para && para.form === forma && para.matches('input,select,textarea'))) return;
      const m = motivo(c);
      const linha = comErro.get(donoDoErro(c)), ocupa = linha && !linha.p.classList.contains('ui-sentada');
      if (m) { erroNo(c, m); if (!ocupa) senta(c); } else if (!doServidor.has(c)) tiraErro(c);
    };
    // quem saiu do campo clicando em outra coisa recebe a frase depois do clique, para o botão não fugir do mouse
    if (comMouse) depoisDoMouse.push(agora); else agora();
  });
  // Quem entra num campo, ou muda um, está preenchendo. A frase que estava por cima do que há embaixo ganha a linha dela, e o nome do campo seguinte volta a aparecer.
  // A mudança também conta porque no Safari o clique numa caixa de marcar não dá o foco.
  const acomoda = (forma) => $$('.ui-sentada', forma).forEach((p) => { p.classList.remove('ui-sentada'); p.removeAttribute('style'); });
  document.addEventListener('focusin', (e) => {
    const forma = e.target.form;
    if (!forma || !e.target.matches('input,select,textarea')) return;
    if (comMouse) depoisDoMouse.push(() => acomoda(forma)); else acomoda(forma);
  });
  const aoMudar = (e) => {
    const c = e.target;
    if (!c.matches || !c.matches('input,select,textarea')) return;
    mexidos.add(c);
    const dono = donoDoErro(c);
    if (comErro.has(dono) && (doServidor.has(dono) || !motivo(dono))) tiraErro(dono);
    if (c.form) acomoda(c.form);
  };
  document.addEventListener('input', aoMudar);
  document.addEventListener('change', aoMudar);

  // ------------------------------------------------------------------------------------------------ número do envio, texto guardado e rascunho (3, 16, 20, 21)

  const sorteia = () => {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('');
  };
  const NAO_GUARDA = /^(hidden|password|file|submit|button|reset|image)$/;
  const guardaveis = (forma) => Array.from(forma.elements).filter((c) => c.name && c.matches('input,select,textarea') && !NAO_GUARDA.test(c.type)
    && !c.hasAttribute('data-ui-senha') && !c.hasAttribute('data-ui-nao-guarda') && !/^(cc-|one-time-code)/.test(c.autocomplete || ''));
  // O valor que o servidor pôs no campo, antes de qualquer mudança.
  function doServidorNo(c) {
    if (/checkbox|radio/.test(c.type)) return c.defaultChecked;
    if (c.options) {
      const l = Array.from(c.options), d = l.filter((o) => o.defaultSelected).map((o) => o.value), livre = l.find((o) => !o.disabled);
      return c.multiple ? d : (d.length ? d[d.length - 1] : (livre ? livre.value : ''));
    }
    if (!c.matches('input')) return c.defaultValue;
    const n = c.cloneNode();
    n.value = c.defaultValue;       // o navegador arruma o valor de acordo com o tipo do campo, e a comparação é com o valor arrumado
    return n.value;
  }
  function noCampo(c) {
    if (/checkbox|radio/.test(c.type)) return c.checked;
    return c.multiple && c.options ? Array.from(c.selectedOptions, (o) => o.value) : c.value;
  }
  // Os campos em que a pessoa escreveu antes de o pacote chegar. Nada guardado passa por cima deles.
  const escritos = new WeakSet();
  function achaEscritos(forma) {
    const temGente = forma.contains(document.activeElement) || !!(navigator.userActivation && navigator.userActivation.hasBeenActive);
    guardaveis(forma).forEach((c) => { if (mexidos.has(c) || (temGente && JSON.stringify(noCampo(c)) !== JSON.stringify(doServidorNo(c)))) escritos.add(c); });
  }
  function valoresDe(forma, semEscritos) {
    return guardaveis(forma).map((c) => {
      const valor = semEscritos && escritos.has(c) ? doServidorNo(c) : noCampo(c);
      if (/checkbox|radio/.test(c.type)) return [c.name, c.type, valor, c.value];
      return [c.name, c.multiple && c.options ? 'multiplo' : 'texto', valor];
    });
  }
  function preenche(forma, valores, soVazios) {
    const vez = {};
    let mudou = false;
    const campos = guardaveis(forma);
    valores.forEach(([nome, tipo, valor, dele]) => {
      const iguais = campos.filter((c) => c.name === nome && (dele === undefined || c.value === dele)), k = nome + '|' + (dele === undefined ? '' : dele);
      const c = iguais[vez[k] || 0];
      vez[k] = (vez[k] || 0) + 1;
      if (!c || escritos.has(c)) return;
      const antes = JSON.stringify([c.value, c.checked]);
      if (tipo === 'multiplo') { if (soVazios && c.selectedOptions.length) return; Array.from(c.options).forEach((o) => { o.selected = valor.includes(o.value); }); if (valor.length) mudou = true; }
      else if (tipo === 'texto') { if (!valor || (soVazios && c.value)) return; c.value = valor; }
      else { if (soVazios) return; c.checked = valor; }
      if (JSON.stringify([c.value, c.checked]) === antes && tipo !== 'multiplo') return;
      mudou = true;
      c.dispatchEvent(new Event('input', { bubbles: true }));
      c.dispatchEvent(new Event('change', { bubbles: true }));
    });
    return mudou;
  }
  function nomeDaForma(forma) {
    const nome = forma.getAttribute('data-ui-rascunho') || idDe(forma);
    if (nome && !/^ui-forma-\d+$/.test(nome)) return nome;       // o id que o pacote criou muda de uma visita para outra
    const caminho = new URL(destinoDe(forma)).pathname;
    return caminho + '|' + $$('form').filter((f) => new URL(destinoDe(f)).pathname === caminho).indexOf(forma);
  }
  function numeraEnvio(forma) {
    const nome = forma.getAttribute('data-ui-numero') || 'ui_envio';
    if (nome === 'nao') return '';
    if (new URL(destinoDe(forma)).origin !== location.origin && location.protocol !== 'file:') return '';
    let campo = Array.from(forma.elements).find((c) => c.name === nome);
    if (campo && !campo.uiNumero) return campo.value;       // o servidor já pôs o número dele
    if (!campo) { campo = cria('input', { type: 'hidden', name: nome }); campo.uiNumero = true; forma.append(campo); }
    const conteudo = JSON.stringify(valoresDe(forma));
    // o mesmo conteúdo que ficou sem confirmação leva o mesmo número, e o servidor reconhece que já gravou
    if (!campo.value || forma.uiConteudo !== conteudo) { campo.value = sorteia(); forma.uiConteudo = conteudo; }
    return campo.value;
  }
  const ENVIO = 'ui:envio', ENTRADA = 'ui:entrada';
  function guardaEnvio(forma) {
    if (forma.hasAttribute('data-ui-sair')) return;
    if (forma.hasAttribute('data-ui-login')) { daAba.poe(ENTRADA, valoresDe(forma)); return; }       // o pedido que ficou pela metade continua guardado
    const numero = numeraEnvio(forma);
    daAba.poe(ENVIO, { forma: nomeDaForma(forma), compra: compraDaForma(forma), valores: valoresDe(forma), conteudo: forma.uiConteudo, numero, usuario: usuario(), rascunho: forma.hasAttribute('data-ui-rascunho'),
      guardado: forma.uiGuardaRascunho ? forma.uiGuardaRascunho() : null, quando: Date.now() });
  }

  // Cada rascunho tem um lugar só dele, e duas abas com o mesmo formulário não gravam uma por cima da outra.
  const casaDoRascunho = () => (usuario() ? doAparelho : daAba);
  const lugarDosRascunhos = (nome) => 'ui:' + (usuario() || 'aba') + ':rascunho:' + nome + '#';
  function rascunhosDe(nome) {       // do mais novo para o mais velho
    const casa = casaDoRascunho(), lugar = lugarDosRascunhos(nome);
    return casa.chaves().filter((k) => k.startsWith(lugar) && !k.slice(lugar.length).includes('#')).map((chave) => ({ chave, r: casa.le(chave) })).filter((x) => {
      if (x.r && Array.isArray(x.r.valores) && Date.now() - x.r.quando < 7 * 864e5) return true;
      casa.tira(x.chave);
      return false;
    }).sort((a, b) => b.r.quando - a.r.quando);
  }
  // Só sai o rascunho que foi enviado. Se outra aba escreveu nele depois, ele continua guardado.
  function tiraRascunho(g) {
    if (!g) return;
    const casa = g.chave.startsWith('ui:aba:') ? daAba : doAparelho, r = casa.le(g.chave);
    if (r && r.versao === g.versao) casa.tira(g.chave);
  }

  // A mesma página serve a todas as compras, e o texto guardado só volta ao formulário da compra em que foi escrito.
  const compraDaForma = (f) => { const c = Array.from(f.elements).find((e) => e.name === 'processo'); return (c && c.value) || parametro('processo', destinoDe(f)) || ''; };
  const achaForma = (nome) => $$('form').find((f) => nomeDaForma(f) === nome);
  const chegada = () => { try { return performance.getEntriesByType('navigation')[0]; } catch (e) { return null; } };
  const redirecionou = () => { const n = chegada(); return !!n && n.type === 'navigate' && n.redirectCount > 0; };
  // Muitos sistemas usam role="alert" também no aviso de acerto. A classe e as palavras dizem qual é. Na dúvida, a resposta que voltou sem mudar de endereço é erro.
  const DIZ_ERRO = /\b(erros?|errors?|falh\w*|invalid\w*|incorret\w*|recusad\w*|negad\w*|problemas?|sem sucesso|nao (foi|foram|pode|podem|podemos|pude|conseg\w*|deu|esta|existe|encontr\w*|aceit\w*|confere\w*|corresponde\w*)|ja (existe\w*|foi|foram|esta|estao|cadastrad\w*|usad\w*|possui|tem))\b/;
  const DIZ_CERTO = /\b(success\w*|sucesso|(salv|gravad|cadastrad|registrad|enviad|criad|atualizad|alterad|excluid|removid|concluid|abert|incluid|adicionad|confirmad|recebid|aprovad)[oa]s?|pronto|obrigad[oa])\b/;
  const PEDE_CONSERTO = /\b(preench\w*|inform\w*|corrij\w*|verifi\w*|confir[ae]\w*|tente\w*|obrigatori\w*|digit\w*|escolh\w*|selecion\w*)\b/;
  function alertaDeErro(e) {
    const texto = normaliza(e.textContent), classe = normaliza(e.getAttribute('class'));
    if (!texto) return false;
    if (/success|sucesso/.test(classe)) return false;
    if (/danger|error|erro/.test(classe) || DIZ_ERRO.test(texto)) return true;
    if (DIZ_CERTO.test(texto)) return false;
    return PEDE_CONSERTO.test(texto) || !redirecionou();
  }
  const temErroNaPagina = () => !!$('[data-ui-erro]') || $$('[data-ui-aviso="erro"]').some((e) => e.textContent.trim()) || $$('[role="alert"]:not([data-ui-aviso])').some(alertaDeErro);

  // O mesmo conteúdo que ficou sem confirmação volta a sair com o mesmo número.
  function devolveNumero(forma, r) {
    const nome = forma.getAttribute('data-ui-numero') || 'ui_envio';
    if (!r.numero || Array.from(forma.elements).some((c) => c.name === nome)) return;
    const n = cria('input', { type: 'hidden', name: nome, value: r.numero });
    n.uiNumero = true;
    forma.append(n);
    forma.uiConteudo = r.conteudo;
  }
  function retomaEnvio() {
    mesmaPagina();      // a resposta sai daqui, antes de o envio guardado mudar
    const digitado = daAba.le(ENTRADA), porta = $('[data-ui-login]');
    if (digitado) { daAba.tira(ENTRADA); if (porta && temErroNaPagina()) preenche(porta, digitado, true); }
    // a página do pedido recém-aberto não traz o aviso de acerto, e quem diz que ele foi gravado é o endereço. O nome sai dali, e abrir a página de novo não apaga outro rascunho
    const abriu = parametro('feito') === 'aberta';
    if (abriu) escreveEndereco(comParametros({ feito: null }));
    const r = daAba.le(ENVIO);
    if (!r) return;
    if (usuario() && r.usuario && r.usuario !== usuario()) { daAba.tira(ENVIO); return; }
    const voltando = $('[data-ui-volta]'), forma = achaForma(r.forma), voltou = comoChegou() === 'back_forward';
    if (voltando || (porta && forma !== porta)) {
      if (!r.passou) { if (voltando) r.caiu = true; else r.entrou = true; daAba.poe(ENVIO, r); }
      return;
    }
    const certo = $('[data-ui-aviso="certo"]'), erro = temErroNaPagina();
    // o pedido editado confirma do mesmo jeito. O nome dele fica no endereço, com a lista do que mudou, e por isso só vale na chegada do envio
    const editou = ['trocou', 'sem_troca'].includes(parametro('feito')) && r.forma.startsWith('troca-' + parametro('processo') + '-') && redirecionou();
    if ((certo && !erro || abriu && r.forma === 'pedido' || editou) && !voltou) { daAba.tira(ENVIO); daAba.tira('ui:meu-rascunho:' + r.forma); tiraRascunho(r.guardado);
      if (abriu) rascunhosDe(r.forma).filter((x) => JSON.stringify(x.r.valores) === JSON.stringify(r.valores)).forEach((x) => casaDoRascunho().tira(x.chave));      // o mesmo pedido, guardado por outra aba
      return;
    }
    if (!forma || (r.compra !== undefined && r.compra !== compraDaForma(forma))) {
      // Só o aviso de acerto apaga o rascunho. Uma página de erro, ou a página anterior aberta pelo Voltar, não confirma nada, e o envio continua guardado.
      // Sem rascunho e sem aviso, a resposta que levou a outro endereço é o acerto comum dos sistemas, e o envio está resolvido.
      // Quem entrou de novo também chega por um redirecionamento, e o texto dele espera a página da compra.
      if (!r.passou && !r.rascunho && !r.entrou && redirecionou()) { daAba.tira(ENVIO); return; }
      r.passou = true;
      daAba.poe(ENVIO, r);
      return;
    }
    if (abreVazio(forma) ? mesmaPagina() && (erro || !r.passou || voltou) && (erro || r.caiu || r.entrou || voltou) : erro || r.caiu || r.entrou || voltou) {
      // o rascunho pode ter sido mudado depois do envio, e nesse caso é ele que volta, em ligaRascunho
      const peloRascunho = voltou && !erro && !r.caiu && !r.entrou && r.rascunho && rascunhosDe(r.forma).length;
      const mudou = !peloRascunho && preenche(forma, r.valores, erro);
      if (!erro) devolveNumero(forma, r);
      if (mudou && r.caiu) faixa(textos.caiu, 'atencao', forma);
      else if (mudou && r.entrou) faixa(textos.voltouTexto, 'info', forma);
      if (r.caiu || r.entrou) daAba.tira(ENVIO);
      return;
    }
    if (r.passou || r.rascunho) devolveNumero(forma, r); else daAba.tira(ENVIO);
  }

  // O formulário com data-ui-abre-vazio abre sempre vazio. O texto guardado só volta quando a mesma página aparece de novo (recarregou, voltou com erro, a sessão caiu) ou quando
  // o endereço pede um rascunho (?rascunho=), no Continuar da lista. Os outros ficam guardados, e a lista os mostra (02/01/2027).
  const abreVazio = (forma) => forma.hasAttribute('data-ui-abre-vazio');
  let mesma = null;
  function mesmaPagina() {
    if (mesma === null) {
      const r = daAba.le(ENVIO);
      mesma = /reload|back_forward/.test(comoChegou()) || temErroNaPagina() || !!r && !!(r.caiu || r.entrou) && !r.passou;
    }
    return mesma;
  }
  function rascunhoDaVez(nome) {
    const todos = rascunhosDe(nome), pedido = parametro('rascunho');
    return todos.find((x) => (mesmaPagina() && x.chave === daAba.le('ui:meu-rascunho:' + nome)) || (pedido && x.chave === lugarDosRascunhos(nome) + pedido));
  }
  // O que vai voltar para o formulário, para a página criar antes as linhas que faltam.
  function oQueVolta(forma) {
    const nome = nomeDaForma(forma), r = daAba.le(ENVIO), vazio = abreVazio(forma);
    return [r && r.forma === nome && (!vazio || mesmaPagina()) ? r.valores : null].concat(vazio ? rascunhoDaVez(nome) : rascunhosDe(nome)).map((x) => (x && x.r ? x.r.valores : x)).filter(Boolean);
  }
  const guardados = (nome) => rascunhosDe(nome).map((x) => ({ id: x.chave.slice(lugarDosRascunhos(nome).length), quando: x.r.quando, valores: x.r.valores }));
  function eliminaGuardado(nome, id) {
    const chave = lugarDosRascunhos(nome) + id, r = daAba.le(ENVIO);
    casaDoRascunho().tira(chave);
    if (daAba.le('ui:meu-rascunho:' + nome) === chave) daAba.tira('ui:meu-rascunho:' + nome);
    if (r && r.guardado && r.guardado.chave === chave) daAba.tira(ENVIO);
  }

  const horaDe = (ms) => new Date(ms).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' });
  const quandoDe = (ms) => new Date(ms).toLocaleDateString('pt-BR') + ' às ' + horaDe(ms);
  function ligaRascunho(forma) {
    const nome = nomeDaForma(forma), casa = casaDoRascunho(), linha = cria('p', { class: 'ui-rascunho' }), MEU = 'ui:meu-rascunho:' + nome;
    const inicial = JSON.stringify(forma.uiInicial);
    let avisou = false, enviado = false, meu = null, ultimo = inicial, outros = [];       // meu: o lugar e a versão do rascunho desta aba
    forma.append(linha);
    const escreve = (dizeres, comApagar) => {
      linha.replaceChildren(...[dizeres, comApagar && cria('button', { type: 'button', class: 'ui-botao ui-pequeno', texto: textos.apagarRascunho, click: apaga })].filter(Boolean));
      if (outros.length) linha.append(' ' + frase(textos.outroRascunho, { quando: quandoDe(outros[0].r.quando) }) + ' ', cria('button', { type: 'button', class: 'ui-botao ui-pequeno', texto: textos.abrirOutro, click: troca }));
    };
    const larga = () => { meu = null; daAba.tira(MEU); };
    const grava = (calado) => {
      if (enviado) return;
      const valores = valoresDe(forma), conteudo = JSON.stringify(valores);
      if (conteudo === ultimo) return;       // nada mudou aqui, e o que outra aba apagou ou enviou não volta
      ultimo = conteudo;
      if (conteudo === inicial) { tiraRascunho(meu); larga(); escreve(''); return; }
      const la = meu && casa.le(meu.chave), agora = Date.now();
      // se outra aba escreveu neste rascunho, ou já o enviou, o texto desta aba ganha um lugar novo
      meu = { chave: la && la.versao === meu.versao ? meu.chave : lugarDosRascunhos(nome) + sorteia(), versao: sorteia() };
      casa.poe(meu.chave, { valores, quando: agora, versao: meu.versao });
      daAba.poe(MEU, meu.chave);
      const dito = frase(textos.rascunho, { hora: horaDe(agora) });
      escreve(dito);
      if (!avisou && calado !== true) { avisou = true; fala(dito); }
    };
    const logo = atraso(grava, tempos.rascunho);
    function apaga() {
      logo.para();
      tiraRascunho(meu);
      larga();
      const e = daAba.le(ENVIO);
      if (e && e.forma === nome) daAba.tira(ENVIO);
      limpaForma(forma);
      ultimo = forma.uiLimpo = JSON.stringify(valoresDe(forma));
      escreve('');
    }
    function mostra(x, todos, soVazios) {
      const mudou = preenche(forma, x.r.valores, soVazios);
      logo.para();
      meu = { chave: x.chave, versao: x.r.versao };
      daAba.poe(MEU, x.chave);
      ultimo = JSON.stringify(valoresDe(forma));
      outros = todos.filter((o) => o !== x && JSON.stringify(o.r.valores) !== JSON.stringify(x.r.valores));
      if (mudou) escreve(frase(textos.rascunhoVoltou, { quando: quandoDe(x.r.quando) }) + ' ', true); else escreve('');
    }
    function troca() {
      const chave = outros[0].chave;
      logo.para();
      grava(true);       // o texto que está na tela fica guardado antes de o outro entrar
      const todos = rascunhosDe(nome), x = todos.find((o) => o.chave === chave);
      if (!x) { outros = []; escreve(''); return; }
      guardaveis(forma).forEach((c) => escritos.delete(c));
      limpaForma(forma);
      mostra(x, todos, false);
      fala(linha.textContent);
    }
    forma.uiApagaRascunho = apaga;
    forma.uiGuardaRascunho = () => { logo.para(); grava(true); return meu; };
    forma.addEventListener('input', logo);
    forma.addEventListener('change', logo);
    window.addEventListener('pagehide', () => { if (mexidos.has(forma)) { logo.para(); grava(true); } });
    forma.addEventListener('input', () => mexidos.add(forma));
    forma.addEventListener('ui:gravado', () => { enviado = true; logo.para(); tiraRascunho(meu); larga(); escreve(''); setTimeout(() => { enviado = false; ultimo = JSON.stringify(valoresDe(forma)); }, 0); });
    const vazio = abreVazio(forma), x = vazio ? rascunhoDaVez(nome) : rascunhosDe(nome).find((o) => o.chave === daAba.le(MEU)) || rascunhosDe(nome)[0], todos = vazio ? [x].filter(Boolean) : rascunhosDe(nome);
    if (vazio && !x) daAba.tira(MEU);
    if (vazio && parametro('rascunho')) escreveEndereco(comParametros({ rascunho: null }));      // recarregar já acha o rascunho desta aba
    const soVazios = JSON.stringify(valoresDe(forma, true)) !== inicial || temErroNaPagina();
    if (guardaveis(forma).some((c) => escritos.has(c))) {       // a pessoa já começou outro texto: o rascunho antigo só completa o que falta, e continua guardado
      if (x) preenche(forma, x.r.valores, soVazios);
      outros = todos;
      mexidos.add(forma);
      logo();
    } else if (x) mostra(x, todos, soVazios);
  }

  const protegidas = new Set();
  let podeSair = false;
  const sujas = () => Array.from(protegidas).filter((f) => f.isConnected && f.uiLimpo !== JSON.stringify(valoresDe(f)) && !enviando.has(f));
  function ligaProtege(forma) {      // o formulário que voltou com erro ainda não foi salvo
    forma.uiLimpo = Array.from(forma.elements).some((c) => c.hasAttribute('data-ui-erro')) ? '' : JSON.stringify(forma.uiInicial);
    protegidas.add(forma);
  }
  window.addEventListener('beforeunload', (e) => { if (!podeSair && sujas().length) { e.preventDefault(); e.returnValue = ''; } });
  function perguntaAoSair(forma, segue) {
    const salva = forma.getAttribute('data-ui-protege') === 'salvar';
    pergunta({ titulo: textos.sairTitulo, texto: textos.sairTexto, nao: textos.continuarEditando, sim: salva ? textos.salvar : textos.descartar, outro: salva ? textos.descartar : null, perigo: !salva }).then((r) => {
      if (r !== 'sim' && r !== 'outro') return;
      if (salva && r === 'sim') { const b = principal(forma); if (b) b.click(); else forma.requestSubmit(); return; }
      if (forma.uiApagaRascunho) forma.uiApagaRascunho();
      podeSair = true;
      segue();
    });
  }

  // ------------------------------------------------------------------------------------------------ o caminho de todo clique e de todo envio

  const liberados = new WeakSet();
  const principal = (forma) => Array.from(forma.elements).find((b) => b.matches('button:not([type]),button[type="submit"],input[type="submit"]') && !b.disabled && !b.hidden);
  const tentaDeNovo = (forma, b) => { liberados.add(forma); if (b) b.click(); else forma.requestSubmit(); };

  window.addEventListener('click', (e) => {
    if (segundoClique(e)) { e.preventDefault(); e.stopImmediatePropagation(); return; }
    if (e.isTrusted && e.detail > 0) ultimoPonto = { x: e.clientX, y: e.clientY, quando: Date.now() };
    const alvo = e.target.closest ? e.target.closest('a,button,input,summary,[role="button"],[data-ui-linha]') : null;
    if (alvo) ultimoToque = alvo;
    const preso = e.target.closest && e.target.closest('[data-ui-esperando]');
    if (preso) { e.preventDefault(); e.stopImmediatePropagation(); return; }
    const p = e.target.closest && e.target.closest('[data-ui-pergunta]');
    if (p && !p.matches('form') && !(p.form && /^(submit|image)$/.test(p.type))) {
      if (liberados.delete(p)) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      perguntaDe(p).then((r) => { if (r === 'sim') { liberados.add(p); p.click(); } });
    }
  }, true);

  window.addEventListener('submit', (e) => {
    const forma = e.target, b = e.submitter || principal(forma);
    const para = () => { e.preventDefault(); e.stopImmediatePropagation(); };
    if (enviando.has(forma) || (b && presos.has(b))) { para(); return; }
    if (nossos.has(forma) && !(b && b.formNoValidate)) {
      const erros = confere(forma);
      if (erros.length) { para(); mostraErros(forma, erros); return; }
      const velho = $('.ui-resumo', forma);
      if (velho) velho.remove();
    }
    if (!liberados.delete(forma)) {
      const quem = b && b.hasAttribute('data-ui-pergunta') ? b : (forma.hasAttribute('data-ui-pergunta') ? forma : null);
      if (quem) { para(); perguntaDe(quem).then((r) => { if (r === 'sim') tentaDeNovo(forma, b); }); return; }
      if (forma.hasAttribute('data-ui-confere')) { para(); perguntaComResumo(forma, b).then((r) => { if (r === 'sim') tentaDeNovo(forma, b); }); return; }
    }
    $$('input[data-ui-senha]', forma).forEach((s) => s.uiEsconde());
  }, true);

  window.addEventListener('submit', (e) => {
    const forma = e.target, b = e.submitter || principal(forma), post = metodoDe(forma, b) === 'post';
    if (e.defaultPrevented || metodoDe(forma, b) === 'dialog') return;
    guardaRecente(forma);
    juntaSelecionados(forma);
    if (forma.hasAttribute('data-ui-sair')) esqueceTudo();
    if (post) guardaEnvio(forma);
    if (forma.hasAttribute('data-ui-envia')) { e.preventDefault(); envia(forma, b); return; }
    if (forma.hasAttribute('data-ui-baixa')) { e.preventDefault(); baixa(b, pedidoDe(forma, b)); return; }
    if (forma.hasAttribute('data-ui-alvo')) {
      e.preventDefault();
      const p = pedidoDe(forma, b), regiao = $(forma.getAttribute('data-ui-alvo'));
      enviando.add(forma);
      espera(b, carrega(regiao, p.url, { pedido: p.opcoes })).then(() => enviando.delete(forma));
      return;
    }
    if (semRede() && !liberados.delete(b || forma)) {
      e.preventDefault();
      guardaParaDepois(b, () => { liberados.add(forma); liberados.add(b || forma); if (b) b.click(); else forma.requestSubmit(); }, post);
      return;
    }
    const alvo = (b && b.getAttribute('formtarget')) || forma.getAttribute('target');
    if (alvo && alvo !== '_self') { prende(b); setTimeout(() => solta(b), 1500); return; }
    // o botão de outro formulário também tira a pessoa da página. O celular da Apple não faz a pergunta do navegador, e o que ela escreveu se perdia calado
    const suja = !podeSair && sujas().find((f) => f !== forma);
    if (suja) { e.preventDefault(); perguntaAoSair(suja, () => tentaDeNovo(forma, b)); return; }
    const regiao = post ? null : regiaoDe(forma);
    const s = segura(e);
    parte(b, forma, regiao, moldeDe(forma, regiao), () => { if (s.outro) return false; mandaForma(forma, b); return true; }, post ? destinoDe(forma, b) : pedidoDe(forma, b).url);
  });

  window.addEventListener('click', (e) => {
    if (e.defaultPrevented || !e.target.closest) return;
    const abridor = e.target.closest('[data-ui-abre]');
    if (abridor) { e.preventDefault(); abre(abridor.getAttribute('data-ui-abre'), { historia: true }); return; }
    const fechador = e.target.closest('[data-ui-fecha]');
    if (fechador && fechador.closest('dialog')) { e.preventDefault(); fecha(fechador.closest('dialog'), 'fechou'); return; }
    if (e.target.closest('[data-ui-imprime]')) { window.print(); return; }
    const a = e.target.closest('a[href]');
    if (!a) { cliqueNaLinha(e); return; }
    if (a.hasAttribute('data-ui-sair')) esqueceTudo();
    if (!linkQueTroca(a, e)) return;
    if (viagem && viagem.forma && !viagem.foi) { e.preventDefault(); return; }      // o envio ainda espera a pintura, uns 50 milissegundos, e o link o largava sem gravar nada
    if (a.hasAttribute('data-ui-alvo')) { e.preventDefault(); espera(a, carrega($(a.getAttribute('data-ui-alvo')), a.href, {})); return; }
    if (a.hasAttribute('data-ui-baixa')) { e.preventDefault(); baixa(a, { url: a.href, opcoes: {} }); return; }
    if (a.hasAttribute('data-ui-voltar')) voltaAoLugar(a);
    const suja = !podeSair && sujas()[0];
    if (suja) { e.preventDefault(); perguntaAoSair(suja, () => a.click()); return; }
    if (semRede() && !liberados.delete(a)) { e.preventDefault(); guardaParaDepois(a, () => { liberados.add(a); a.click(); }); return; }
    if (ARQUIVO.test(a.pathname)) { prende(a); setTimeout(() => solta(a), 2500); return; }
    const regiao = regiaoDe(a);
    const s = segura(e);
    parte(a, null, regiao, moldeDe(a, regiao), () => {
      if (s.outro) return false;
      if (passoDaJanela()) location.replace(a.href); else location.assign(a.href);
      return true;
    }, a.href);
  });

  window.addEventListener('keydown', () => { ultimoPonto = null; }, true);      // a janela que o teclado abriu ou fechou não segura o clique seguinte
  window.addEventListener('keydown', (e) => { if (e.key === 'Escape' && viagem && !e.defaultPrevented) { window.stop(); chega(); } });
  window.addEventListener('pageshow', (e) => { if (e.persisted) { chega(); Array.from(presos.keys()).forEach(solta); podeSair = false; } });
  window.addEventListener('touchstart', () => {}, { passive: true });      // sem isto o iPhone não mostra o aperto do botão

  function perguntaComResumo(forma, b) {
    const lista = cria('dl', { class: 'ui-conferencia' }), vistos = new Set();
    camposDe(forma).forEach((c) => {
      if (c.type === 'password' || c.hasAttribute('data-ui-senha') || (c.type === 'radio' && !c.checked) || !visivelDe(c).getClientRects().length || vistos.has(c)) return;
      let valor = c.value;
      if (c.matches('select')) valor = Array.from(c.selectedOptions, (o) => o.text).filter((t, i) => c.selectedOptions[i].value).join(', ');
      else if (c.type === 'checkbox') valor = c.checked ? 'sim' : 'não';
      else if (c.type === 'radio') valor = c.labels[0] ? c.labels[0].textContent.trim() : c.value;
      else if (c.type === 'date' && c.value) valor = c.value.split('-').reverse().join('/');
      else if (c.type === 'file') valor = Array.from(c.files, (f) => f.name).join(', ');
      if (!valor && !c.required && forma.getAttribute('data-ui-confere') !== 'tudo') return;
      lista.append(cria('div', {}, cria('dt', { texto: rotulo(c) }), cria('dd', { texto: valor || textos.emBranco })));
    });
    return pergunta({ titulo: forma.getAttribute('data-titulo') || textos.confereTitulo, conteudo: lista, sim: nomeDoBotao(b) || textos.salvar, nao: textos.corrigir });
  }

  // ------------------------------------------------------------------------------------------------ pedaço da tela (12 e 31), envio sem recarregar e arquivo

  const JUNTO = { 'X-Requested-With': 'interface' };
  function pedidoDe(forma, b) {
    const dados = new FormData(forma), url = destinoDe(forma, b), post = metodoDe(forma, b) === 'post';
    if (b && b.name) dados.append(b.name, b.value);
    if (!post) { const u = new URL(url); u.search = new URLSearchParams(Array.from(dados).filter(([, v]) => typeof v === 'string')).toString(); return { url: u.href, opcoes: {} }; }
    const temArquivo = Array.from(dados.values()).some((v) => typeof v !== 'string' && v.size);
    return { url, dados, temArquivo, opcoes: { method: 'POST', body: temArquivo || forma.enctype === 'multipart/form-data' ? dados : new URLSearchParams(dados) } };
  }
  function busca(url, opcoes, corte) {
    const c = new AbortController(), t = setTimeout(() => c.abort(), corte || tempos.corte);
    return fetch(url, Object.assign({ credentials: 'same-origin', signal: c.signal }, opcoes, { headers: Object.assign({}, JUNTO, opcoes && opcoes.headers) })).finally(() => clearTimeout(t));
  }
  // A sessão que venceu leva à página de entrada, e nunca põe a tela de entrada dentro de um pedaço.
  function sessaoVenceu(r) {
    const entrar = paginaDeEntrada();
    if (r.status !== 401 && !(r.redirected && entrar && new URL(r.url).pathname === new URL(entrar, location.href).pathname)) return false;
    if (entrar) { acabouASessao(); return true; }
    return false;
  }
  const dormir = (ms) => new Promise((ok) => { const t = setTimeout(fim, ms); function fim() { clearTimeout(t); window.removeEventListener('online', fim); ok(); } window.addEventListener('online', fim); });

  function carrega(regiao, url, o) {
    if (!regiao) return Promise.resolve();
    const vez = regiao.uiVez = (regiao.uiVez || 0) + 1, inicio = Date.now();
    const oque = regiao.getAttribute('data-o-que') || textos.pedaco, dizeres = regiao.getAttribute('data-frase') || textos.buscando;
    const texto = cria('span', { texto: dizeres }), aviso1 = cria('p', { class: 'ui-esperando' }, cria('span', { class: 'ui-roda', 'aria-hidden': 'true' }), texto);
    const vale = () => regiao.isConnected && regiao.uiVez === vez;
    $$(':scope > .ui-esperando', regiao).forEach((x) => x.remove());
    regiao.setAttribute('aria-busy', 'true');
    const t1 = setTimeout(() => { regiao.prepend(aviso1); fala(dizeres); }, tempos.roda);
    let falhas = 0;
    const t2 = setInterval(() => { if (!falhas && Date.now() - inicio >= tempos.contagem) texto.textContent = dizeres + ' (' + frase(textos.segundos, { n: Math.round((Date.now() - inicio) / 1000) }) + ')'; }, 1000);
    const acaba = () => { clearTimeout(t1); clearInterval(t2); aviso1.remove(); if (vale()) regiao.removeAttribute('aria-busy'); };
    const parado = (modelo) => { aviso1.classList.add('ui-parado'); texto.textContent = frase(modelo, { oque }); regiao.prepend(aviso1); fala(texto.textContent); };
    const tenta = () => busca(url, o && o.pedido).then((r) => {
      if (sessaoVenceu(r)) return null;
      if (r.status >= 400 && r.status < 500 && r.status !== 408 && r.status !== 429) { const e = new Error('recusado'); e.fim = true; throw e; }
      if (!r.ok) throw new Error('resposta ' + r.status);
      return r.text();
    }).then((html) => {
      if (!vale()) { acaba(); return; }
      if (html === null) return;
      const novo = new DOMParser().parseFromString(html, 'text/html'), mesmo = regiao.id && novo.getElementById(regiao.id);
      acaba();
      regiao.replaceChildren(...Array.from((mesmo || novo.body).childNodes, (n) => document.importNode(n, true)));
      regiao.dispatchEvent(new CustomEvent('ui:chegou', { bubbles: true }));
    }).catch((erro) => {
      if (!vale()) { acaba(); return null; }
      if (erro.fim) { clearTimeout(t1); clearInterval(t2); parado(textos.pedacoRecusado); $('.ui-roda', aviso1).remove(); regiao.removeAttribute('aria-busy'); return null; }
      falhas += 1;
      if (falhas === 2) { clearTimeout(t1); parado(regiao.getAttribute('data-falhou') || textos.pedacoFalhou); }
      return dormir(Math.min(15000, 1000 * Math.pow(2, falhas - 1))).then(tenta);
    });
    return tenta();
  }

  function guardaArquivo(r, url) {
    const nome = /filename\*?=(?:UTF-8'')?"?([^";]+)/i.exec(r.headers.get('content-disposition') || '');
    return r.blob().then((b) => {
      const u = URL.createObjectURL(b), a = cria('a', { href: u, download: nome ? decodeURIComponent(nome[1]) : new URL(r.url || url, location.href).pathname.split('/').pop() || 'arquivo', hidden: true });
      document.body.append(a);
      a.addEventListener('click', (e) => e.stopPropagation());
      a.click();
      setTimeout(() => { a.remove(); URL.revokeObjectURL(u); }, 10000);
    });
  }
  // O arquivo que não vem é pedido de novo sozinho, com o botão esperando. Na terceira falta a página para, avisa a equipe uma vez (o endereço vem em data-ui-falha, no
  // body), diz o que houve e solta o botão. A frase só diz que a equipe foi avisada depois de o servidor confirmar. O acesso negado não é defeito, e a equipe não recebe nada.
  function baixa(el, p) {
    const oque = nomeDoBotao(el) || 'arquivo', menu = el && el.closest('.ui-menu-caixa'), perto = menu ? menu.closest('.ui-rola') || menu.closest('table') || menu : el && (el.closest('p') || el);
    let falhas = 0;
    const tira = () => { if (el && el.uiFalhou) { el.uiFalhou.remove(); el.uiFalhou = null; } };
    // o botão diz em data-ui-baixa o que tem de chegar (pdf ou zip). O que chega diferente não é salvo, e a resposta traz a frase do que falta e o caminho: { aviso, link: [texto, endereco] }
    const TIPOS = { pdf: 'application/pdf', zip: 'application/zip' }, quer = TIPOS[el && el.getAttribute('data-ui-baixa')];
    if (quer) { const u = new URL(p.url, location.href); u.searchParams.set('na_tela', '1'); p = { url: u.href, opcoes: p.opcoes }; }
    if (el) el.uiVeio = false;
    const diz = (modelo, tipo, link) => {       // o aviso fica junto do botão, onde a pessoa está olhando
      tira();
      const f = faixa(frase(modelo, { oque, n: falhas }), tipo, perto);
      if (link) f.append(' ', cria('a', { href: link[1], texto: link[0] }));
      if (el) el.uiFalhou = f;
      f.scrollIntoView({ block: 'nearest' });
    };
    const avisa = () => {
      const para = document.body.getAttribute('data-ui-falha');
      return para ? busca(para, { method: 'POST', body: new URLSearchParams({ pagina: location.pathname }) }, 10000).then((r) => r.ok && !r.redirected, () => false) : Promise.resolve(false);
    };
    const tenta = () => busca(p.url, p.opcoes, 300000).then((r) => {
      if (sessaoVenceu(r)) { tira(); return null; }
      if (r.status === 403) { diz(textos.arquivoSemAcesso, 'erro'); return null; }
      const veio = r.headers.get('content-type') || '';
      if (r.status === 409 && /json/.test(veio)) return r.json().then((d) => diz(d.aviso, 'atencao', d.link));
      if (!r.ok) { const e = new Error('resposta ' + r.status); e.fim = r.status >= 400 && r.status < 500 && r.status !== 408 && r.status !== 429; throw e; }
      if (quer ? !veio.startsWith(quer) : /text\/html|json/.test(veio)) { diz(textos.arquivoErrado, 'erro'); return null; }
      return guardaArquivo(r, p.url).then(() => { tira(); if (el) el.uiVeio = true; });
    }).catch((erro) => {
      falhas += 1;
      if (erro.fim) return avisa().then((foi) => diz(textos.arquivoRecusado + (foi ? ' ' + textos.equipeAvisada : ''), 'erro'));
      if (falhas === 3) return avisa().then((foi) => diz(foi ? textos.arquivoParadoAvisado : textos.arquivoParado, 'erro'));
      if (falhas === 1) diz(textos.arquivoDemora, 'atencao');
      return dormir(1000 * falhas).then(tenta);
    });
    tira();
    return espera(el, tenta());
  }

  // Envia sem trocar de página. O servidor responde em JSON: { aviso, link: [texto, endereco], ir, erros: { campo: frase } }, ou em HTML para data-ui-alvo.
  // Quando a rede cai, o envio se repete com o mesmo número. Por isso o servidor precisa reconhecer o número repetido.
  function envia(forma, b) {
    const p = pedidoDe(forma, b);
    let falhas = 0, faixaDoErro = $('[data-ui-do-envio]', forma), medidor = null;
    if (faixaDoErro) faixaDoErro.remove();
    enviando.add(forma);
    prende(b);
    const diz = (texto, tipo) => { if (faixaDoErro) faixaDoErro.remove(); faixaDoErro = faixa(texto, tipo, forma.firstElementChild); faixaDoErro.setAttribute('data-ui-do-envio', ''); };
    const fim = () => { enviando.delete(forma); solta(b); if (medidor) medidor.tira(); };
    const manda = () => {
      if (!p.temArquivo) return busca(p.url, p.opcoes);
      return new Promise((ok, ruim) => {
        const x = new XMLHttpRequest();
        if (!medidor) { const lugar = cria('div'); forma.append(lugar); medidor = andamento(lugar, { total: 100, texto: textos.arquivo, unidade: '%', cancela: () => { x.abort(); fim(); } }); }
        x.open('POST', p.url);
        Object.entries(JUNTO).forEach(([k, v]) => x.setRequestHeader(k, v));
        x.upload.onprogress = (e) => { if (e.lengthComputable) medidor.anda(Math.round(e.loaded / e.total * 100)); };
        x.onload = () => ok(new Response(x.responseText, { status: x.status, headers: { 'content-type': x.getResponseHeader('content-type') || 'text/html' } }));
        x.onerror = ruim;
        x.send(p.dados);
      });
    };
    const chegou = (r, corpo) => {
      const json = /json/.test(r.headers.get('content-type') || '');
      let d = {};
      if (json) { try { d = JSON.parse(corpo) || {}; } catch (e) { d = null; } }
      fim();
      if (faixaDoErro) faixaDoErro.remove();
      if (!d || (!r.ok && !json)) { diz(textos.naoGravou, 'erro'); return; }       // a resposta chegou quebrada: repetir traria a mesma, e a pessoa decide
      if (!json) { const alvo = $(forma.getAttribute('data-ui-alvo') || 'x-nenhum'); if (alvo) alvo.replaceChildren(...Array.from(new DOMParser().parseFromString(corpo, 'text/html').body.childNodes, (n) => document.importNode(n, true))); }
      const erros = [], soltos = [];
      Object.entries(d.erros || {}).forEach(([nome, dito]) => {
        const texto = [].concat(dito).join(' '), c = Array.from(forma.elements).find((x) => x.name === nome && x.type !== 'hidden');
        if (c) erros.push([c, texto]); else if (texto) soltos.push(texto);       // o erro de um campo que não está na tela aparece no alto do formulário
      });
      if (erros.length || soltos.length) {
        const dizeres = [d.aviso].concat(soltos).filter(Boolean).join(' ');
        erros.forEach(([c]) => doServidor.add(c));
        if (dizeres) { diz(dizeres, 'erro'); if (!erros.length) faixaDoErro.scrollIntoView({ block: 'nearest' }); }
        mostraErros(forma, erros);
        return;
      }
      if (!r.ok) { diz(d.aviso || textos.naoGravou, 'erro'); return; }
      daAba.tira(ENVIO);
      forma.uiConteudo = null;
      forma.dispatchEvent(new CustomEvent('ui:gravado', { bubbles: true, detail: json ? d : corpo }));
      if (forma.hasAttribute('data-limpa')) limpaForma(forma);
      forma.uiLimpo = JSON.stringify(valoresDe(forma));
      if (json && d.aviso) aviso(d.aviso, { link: d.link });
      if (json && d.ir) { podeSair = true; parte(b, forma, null, '', () => { location.assign(d.ir); return true; }); }
    };
    // só a falta de resposta repete o envio
    const tenta = () => manda().then((r) => (sessaoVenceu(r) ? null : r.text().then((corpo) => [r, corpo]))).then((x) => { if (x && enviando.has(forma)) chegou(x[0], x[1]); }, () => {
      if (!enviando.has(forma)) return null;       // a pessoa cancelou
      falhas += 1;
      if (falhas === 1) diz(textos.insistindo, 'atencao');
      return dormir(Math.min(15000, 1000 * Math.pow(2, falhas - 1))).then(() => (enviando.has(forma) ? tenta() : null));
    });
    return tenta();
  }

  // ------------------------------------------------------------------------------------------------ barra de andamento (13)

  function andamento(el, o) {
    const total = Number(o.total) || 100, barrinha = cria('div', { class: 'ui-medida' }, cria('i')), conta = cria('span', { class: 'ui-conta' });
    const nome = cria('span', { texto: o.texto || '' });
    let feito = -1;
    el.classList.add('ui-andamento');
    barrinha.setAttribute('role', 'progressbar');
    barrinha.setAttribute('aria-valuemin', '0');
    barrinha.setAttribute('aria-valuemax', String(total));
    barrinha.setAttribute('aria-label', o.texto || textos.carregando);
    el.replaceChildren(cria('p', {}, nome, conta), barrinha);
    if (o.cancela) el.append(cria('button', { type: 'button', class: 'ui-botao ui-pequeno', texto: textos.cancelar, click: () => { o.cancela(); el.remove(); } }));
    const m = {
      anda(n, texto) {
        n = Math.min(total, Number(n));
        if (texto) nome.textContent = texto;
        if (!(n > feito)) return;       // nunca volta para trás
        const quarto = Math.floor(n / total * 4) > Math.floor(Math.max(0, feito) / total * 4);
        feito = n;
        conta.textContent = o.unidade ? n + o.unidade : frase(textos.andamento, { feito: numeroBr(n), total: numeroBr(total) });
        barrinha.firstChild.style.width = (n / total * 100) + '%';
        barrinha.setAttribute('aria-valuenow', String(n));
        barrinha.setAttribute('aria-valuetext', conta.textContent);
        if (quarto) fala((nome.textContent + ' ' + conta.textContent).trim());
        if (n === total) { const b = $('button', el); if (b) b.remove(); el.dispatchEvent(new CustomEvent('ui:terminou', { bubbles: true })); }
      },
      tira() { el.remove(); }
    };
    m.anda(o.feito || 0);
    return m;
  }
  function ligaAndamento(el) {
    const a = (k) => el.getAttribute(k), cancelar = a('data-cancela');
    const m = el.uiAndamento = andamento(el, { total: a('data-total'), feito: a('data-ui-andamento'), texto: a('data-texto'),
      cancela: cancelar && (() => { busca(cancelar, { method: 'POST' }).catch(() => {}); }) });
    new MutationObserver(() => m.anda(a('data-ui-andamento'))).observe(el, { attributes: true, attributeFilter: ['data-ui-andamento'] });
    const url = a('data-endereco');
    if (!url) return;
    const pergunta1 = () => {       // o servidor responde { feito, texto, ir }
      if (!el.isConnected) return;
      busca(url).then((r) => r.json()).then((d) => { m.anda(d.feito, d.texto); if (d.ir && d.feito >= Number(a('data-total'))) { location.assign(d.ir); return true; } return d.feito >= Number(a('data-total')); })
        .catch(() => false).then((acabou) => { if (!acabou) setTimeout(pergunta1, 1000); });
    };
    pergunta1();
  }

  // ------------------------------------------------------------------------------------------------ lista que flutua, usada pela escolha, pela sugestão e pelos usados há pouco

  function flutuante(input, escolhe) {
    const lista = cria('ul', { class: 'ui-lista', role: 'listbox', id: novoId('lista'), 'aria-label': rotulo(input) || textos.escolha, hidden: true });
    const nota = cria('p', { class: 'ui-lista-nota', hidden: true });
    let opcoes = [], ativa = -1;
    input.after(lista, nota);
    input.setAttribute('role', 'combobox');
    input.setAttribute('aria-autocomplete', 'list');
    input.setAttribute('aria-expanded', 'false');
    input.setAttribute('aria-controls', lista.id);
    input.setAttribute('autocomplete', 'off');
    const poe = () => {
      if (lista.hidden && nota.hidden) return;
      const r = input.getBoundingClientRect(), embaixo = window.innerHeight - r.bottom, paraCima = embaixo < 200 && r.top > embaixo;
      const largura = Math.max(r.width, 180), escala = (input.offsetWidth && r.width / input.offsetWidth) || 1;
      nota.style.width = lista.style.width = largura / escala + 'px';
      lista.style.maxHeight = Math.max(96, Math.min(320, (paraCima ? r.top : embaixo) - 12 - (nota.hidden ? 0 : 40))) / escala + 'px';
      const altura = (el) => (el.hidden ? 0 : el.getBoundingClientRect().height);
      if (!nota.hidden) poeNaTela(nota, r.left, paraCima ? r.top - altura(nota) - 2 - altura(lista) : r.bottom + 2);
      if (!lista.hidden) poeNaTela(lista, r.left, paraCima ? r.top - altura(lista) - 2 : r.bottom + 2 + altura(nota));
    };
    const seleciona = (i) => {
      ativa = i;
      Array.from(lista.children).forEach((li, k) => { li.setAttribute('aria-selected', k === i ? 'true' : 'false'); });
      const li = lista.children[i];
      if (li) { input.setAttribute('aria-activedescendant', li.id); li.scrollIntoView({ block: 'nearest' }); } else input.removeAttribute('aria-activedescendant');
    };
    const esconde = () => { lista.hidden = nota.hidden = true; ativa = -1; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); };
    lista.addEventListener('mousedown', (e) => e.preventDefault());
    nota.addEventListener('mousedown', (e) => e.preventDefault());
    lista.addEventListener('click', (e) => { const li = e.target.closest('li'); if (li) escolhe(opcoes[Array.from(lista.children).indexOf(li)]); });
    window.addEventListener('scroll', (e) => { if (e.target !== lista) poe(); }, true);
    window.addEventListener('resize', poe);
    return {
      esconde,
      get aberta() { return !lista.hidden || !nota.hidden; },
      get atual() { return lista.hidden ? null : opcoes[ativa]; },
      get quantas() { return lista.hidden ? 0 : opcoes.length; },
      mostra(novas, qual, termo, aviso1) {
        opcoes = novas;
        lista.replaceChildren(...novas.map((o) => {
          const li = cria('li', { role: 'option', id: novoId('op'), 'aria-selected': 'false' }, cria('span', { texto: o.texto }), o.detalhe && cria('small', { texto: o.detalhe }));
          if (o.escolhida) li.setAttribute('data-escolhida', '');
          if (termo) destaca(li, termo);
          return li;
        }));
        lista.hidden = !novas.length;
        nota.hidden = !aviso1;
        nota.textContent = aviso1 || '';
        input.setAttribute('aria-expanded', novas.length ? 'true' : 'false');
        poe();
        seleciona(novas.length ? qual : -1);
      },
      tecla(e) {
        if (lista.hidden && nota.hidden) return false;
        if (!lista.hidden && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); const n = opcoes.length; seleciona(e.key === 'ArrowDown' ? (ativa + 1) % n : (ativa <= 0 ? n : ativa) - 1); return true; }
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); esconde(); return true; }
        return false;
      }
    };
  }

  // ------------------------------------------------------------------------------------------------ escolher escrevendo um pedaço do nome (9)

  function filtraOpcoes(opcoes, termo) {
    const p = pedacos(termo), inteiro = normaliza(termo);
    if (!p.length) return opcoes;
    return opcoes.map((o) => {
      const t = o.plano;
      if (!p.every((x) => t.includes(x))) return null;
      return { o, nota: t === inteiro ? 0 : (t.startsWith(inteiro) ? 1 : (p.every((x) => (' ' + t).includes(' ' + x)) ? 2 : 3)) };
    }).filter(Boolean).sort((a, b) => a.nota - b.nota || a.o.i - b.o.i).map((x) => x.o);
  }
  function ligaEscolha(select) {
    if (select.uiEscolha || select.hasAttribute('data-ui-nativo') || select.size > 1) return;
    if (!select.hasAttribute('data-ui-escolha') && select.options.length < OPCOES_PARA_BUSCAR) return;
    const varios = select.multiple, vazia = Array.from(select.options).find((o) => !o.value);
    const input = cria('input', { type: 'text', class: 'ui-escolha-campo', id: (select.id || novoId('escolha')) + '-ui', placeholder: vazia ? vazia.text : textos.escolha, spellcheck: 'false', autocapitalize: 'none' });
    const seta = cria('button', { type: 'button', class: 'ui-escolha-seta', tabindex: '-1', 'aria-label': textos.abrirOpcoes }, icone('baixo'));
    const linha = cria('span', { class: 'ui-escolha-linha' }, input, seta), fichas = varios && cria('span', { class: 'ui-fichas' });
    const caixa = cria('span', { class: 'ui-escolha' }, fichas, linha), rotulos = Array.from(select.labels || []);
    const nome = rotulo(select);
    input.className += ' ' + select.className;
    if (!rotulos.length) input.setAttribute('aria-label', nome);
    select.uiRotulos = rotulos;
    const focado = document.activeElement === select;
    select.after(caixa);
    rotulos.forEach((l) => { if (l.htmlFor) l.htmlFor = input.id; });
    if (rotulos.length && !rotulos[0].htmlFor) input.setAttribute('aria-label', nome);
    select.addEventListener('focus', () => input.focus());
    select.classList.add('ui-fora');
    select.tabIndex = -1;
    select.setAttribute('aria-hidden', 'true');
    input.uiSelect = select;
    if (select.form) { if (!idDe(select.form)) select.form.setAttribute('id', novoId('forma')); input.setAttribute('form', idDe(select.form)); }
    const todas = () => Array.from(select.options).map((o, i) => ({ texto: o.text, plano: normaliza(o.text), detalhe: o.parentNode.label || '', valor: o.value, el: o, i, escolhida: o.selected && !!o.value })).filter((o) => o.valor && !o.el.disabled && !o.el.hidden);
    const lista = flutuante(input, (o) => pega(o));
    const avisaMudanca = () => { select.dispatchEvent(new Event('input', { bubbles: true })); select.dispatchEvent(new Event('change', { bubbles: true })); };
    let digitou = false, vista = null, agendada = false;
    const escolhidasAgora = () => Array.from(select.selectedOptions, (o) => o.index + '|' + o.text).join();
    // o código da página pode trocar a escolha sem avisar ninguém, pelo select ou por uma opção, e o campo à vista acompanha
    const mudaram = () => { if (agendada) return; agendada = true; queueMicrotask(() => { agendada = false; if (escolhidasAgora() !== vista) atualiza(); }); };
    const espia = (el, classe, nomes) => nomes.forEach((nome1) => {
      const d = Object.getOwnPropertyDescriptor(classe.prototype, nome1);
      if (d && d.set && !Object.prototype.hasOwnProperty.call(el, nome1)) Object.defineProperty(el, nome1, { configurable: true, enumerable: true, get() { return d.get.call(el); }, set(v) { d.set.call(el, v); mudaram(); } });
    });
    const espiaOpcoes = () => Array.from(select.options).forEach((o) => espia(o, HTMLOptionElement, ['selected']));
    espia(select, HTMLSelectElement, ['value', 'selectedIndex']);
    espiaOpcoes();
    function atualiza() {
      digitou = false;
      vista = escolhidasAgora();
      input.disabled = seta.disabled = select.disabled;
      input.required = false;
      if (select.required) input.setAttribute('aria-required', 'true');
      if (varios) {
        input.value = '';
        fichas.replaceChildren(...Array.from(select.selectedOptions).filter((o) => o.value).map((o) => cria('span', { class: 'ui-ficha' }, o.text,
          cria('button', { type: 'button', 'aria-label': frase(textos.tirarItem, { item: o.text }), click: () => { o.selected = false; atualiza(); avisaMudanca(); input.focus(); } }, icone('x')))));
      } else { const o = select.selectedOptions[0]; input.value = o && o.value ? o.text : ''; }
    }
    function pega(o) {
      if (!o) return;
      if (varios) o.el.selected = !o.el.selected; else select.value = o.valor;
      atualiza();
      lista.esconde();
      if (document.activeElement === input) input.select();
      fala(o.texto);
      avisaMudanca();
    }
    function mostra() {
      const termo = digitou ? input.value : '', achadas = filtraOpcoes(todas(), termo);
      if (achadas.length) {
        const atual = achadas.findIndex((o) => o.escolhida);
        lista.mostra(achadas, digitou || atual < 0 ? 0 : atual, termo);
        if (digitou) fala(achadas.length === 1 ? textos.opcao + ': ' + achadas[0].texto : frase(textos.opcoes, { n: achadas.length }));
        return;
      }
      const certo = corrige(termo, todas().map((o) => o.texto)), perto = certo ? filtraOpcoes(todas(), certo) : [];
      const dizeres = frase(perto.length ? textos.parecidos : textos.nadaCom, { termo });
      // a opção com data-ui-sempre, como a de cadastrar quem falta, fica à vista embaixo do aviso. Ela só vale com o clique ou com a seta, e nunca ao sair do campo
      const sempre = todas().filter((o) => o.el.hasAttribute('data-ui-sempre') && !perto.some((x) => x.el === o.el));
      lista.mostra(perto.concat(sempre), perto.length ? 0 : -1, certo, dizeres);
      fala(dizeres);
    }
    input.addEventListener('focus', () => input.select());
    // o clique seleciona o nome inteiro, e o que a pessoa digita entra no lugar dele. Sem isto, o navegador desfaz a seleção no fim do clique
    input.addEventListener('mousedown', (e) => { if (!digitou && e.button === 0) { e.preventDefault(); input.focus(); input.select(); } });
    input.addEventListener('click', () => { if (!lista.aberta) { mostra(); } });
    input.addEventListener('input', (e) => { e.stopPropagation(); digitou = true; mostra(); });
    input.addEventListener('change', (e) => e.stopPropagation());
    seta.addEventListener('mousedown', (e) => e.preventDefault());
    seta.addEventListener('click', () => { if (lista.aberta) lista.esconde(); else { input.focus(); digitou = false; mostra(); } });
    input.addEventListener('keydown', (e) => {
      if (!lista.aberta && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) { e.preventDefault(); mostra(); return; }
      if (e.key === 'Escape' && lista.aberta) { lista.tecla(e); atualiza(); input.select(); return; }
      if (lista.tecla(e)) return;
      if (e.key === 'Enter' && lista.aberta) { e.preventDefault(); e.stopPropagation(); pega(lista.atual); return; }
      if (e.key === 'Tab' && lista.aberta && digitou && input.value.trim()) pega(lista.atual);
      if (e.key === 'Backspace' && varios && !input.value && select.selectedOptions.length) { const s = Array.from(select.selectedOptions); s[s.length - 1].selected = false; atualiza(); avisaMudanca(); }
    });
    input.addEventListener('blur', () => {
      if (digitou && !varios && !input.value.trim() && vazia) { if (select.value) { select.value = ''; avisaMudanca(); } }
      else if (digitou && lista.quantas === 1 && lista.atual && !lista.atual.el.hasAttribute('data-ui-sempre')) { pega(lista.atual); }
      lista.esconde();
      if (digitou) atualiza();       // sem isto, a etiqueta clicada seria refeita no meio do clique
    });
    select.addEventListener('change', atualiza);
    if (select.form) select.form.addEventListener('reset', () => setTimeout(atualiza, 0));
    new MutationObserver(() => { espiaOpcoes(); atualiza(); }).observe(select, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled', 'required'] });
    select.uiEscolha = { input, caixa, atualiza };
    atualiza();
    if (focado) input.focus();
  }

  // ------------------------------------------------------------------------------------------------ sugestão enquanto digita e usados há pouco (38 e 39)

  const chaveRecentes = () => 'ui:' + (usuario() || 'aba') + ':recentes';
  const recentes = () => casaDoRascunho().le(chaveRecentes()) || [];
  function lembra(item) { casaDoRascunho().poe(chaveRecentes(), [item].concat(recentes().filter((r) => normaliza(r.texto) !== normaliza(item.texto))).slice(0, 10)); }
  function guardaRecente(forma) { Array.from(forma.elements).filter((c) => c.hasAttribute && c.hasAttribute('data-ui-recentes') && c.value.trim()).forEach((c) => lembra({ texto: c.value.trim() })); }

  function ligaSugestao(input) {
    const url = input.getAttribute('data-ui-sugere'), minimo = Number(input.getAttribute('data-minimo')) || 2, guardar = input.getAttribute('data-guarda');
    let vez = 0, controle = null;
    const lista = flutuante(input, (o) => pega(o));
    const escondido = guardar && input.form && Array.from(input.form.elements).find((c) => c.name === guardar);
    function pega(o) {
      if (!o) return;
      lista.esconde();
      if (o.endereco) { const a = cria('a', { href: o.endereco, hidden: true }); document.body.append(a); a.click(); setTimeout(() => a.remove(), 0); return; }
      input.value = o.texto;
      if (escondido) escondido.value = o.valor === undefined ? o.texto : o.valor;
      fala(o.texto);
      input.dispatchEvent(new CustomEvent('ui:escolheu', { bubbles: true, detail: o }));
      input.dispatchEvent(new Event('change', { bubbles: true }));
    }
    const deAntes = () => {
      const itens = input.hasAttribute('data-ui-recentes') ? recentes().slice(0, Number(input.getAttribute('data-ui-recentes')) || 5) : [];
      if (itens.length) lista.mostra(itens, -1, '', textos.recentes); else lista.esconde();
    };
    const pede = atraso(() => {
      const termo = input.value.trim();
      if (normaliza(termo).length < minimo) return;
      const minha = vez += 1;
      if (controle) controle.abort();
      controle = new AbortController();
      fetch(comParametros({ q: termo }, url), { credentials: 'same-origin', headers: JUNTO, signal: controle.signal }).then((r) => { if (!r.ok) throw new Error('resposta ' + r.status); return r.json(); }).then((d) => {
        if (minha !== vez || document.activeElement !== input) return;       // só a resposta da última letra entra
        const itens = d.slice(0, 10).map((o) => (typeof o === 'string' ? { texto: o } : o));
        if (itens.length) lista.mostra(itens, -1, termo); else lista.mostra([], -1, '', frase(textos.nadaCom, { termo }));
        fala(itens.length === 1 ? textos.opcao : frase(textos.opcoes, { n: itens.length }));
      }).catch(() => {});
    }, tempos.digitando);
    input.addEventListener('input', () => {
      if (escondido) escondido.value = '';
      if (!input.value.trim()) { vez += 1; pede.para(); deAntes(); return; }
      if (!url) { lista.esconde(); return; }
      pede();
    });
    input.addEventListener('focus', () => { if (!input.value.trim()) deAntes(); });
    input.addEventListener('click', () => { if (!input.value.trim() && !lista.aberta) deAntes(); });
    input.addEventListener('keydown', (e) => {
      if (lista.tecla(e)) return;
      if (e.key === 'Enter' && lista.atual) { e.preventDefault(); pega(lista.atual); }
    });
    input.addEventListener('blur', () => { vez += 1; pede.para(); lista.esconde(); });
    if (input.form) input.form.addEventListener('submit', () => { vez += 1; pede.para(); lista.esconde(); });
  }

  // ------------------------------------------------------------------------------------------------ páginas da lista (4, 5 e 6)

  function numerosDe(pagina, paginas) {
    const s = new Set([1, paginas]);
    for (let n = Math.max(1, pagina - 2); n <= Math.min(paginas, pagina + 2); n += 1) s.add(n);
    return Array.from(s).sort((a, b) => a - b);
  }
  function rodape(o) {
    const paginas = Math.max(1, Math.ceil(o.total / o.por)), pagina = Math.min(Math.max(1, o.pagina), paginas);
    const de = o.total ? (pagina - 1) * o.por + 1 : 0, ate = Math.min(o.total, pagina * o.por), caixa = cria('div', { class: 'ui-rodape' });
    caixa.append(cria('p', { class: 'ui-contador', texto: frase(textos.faixa, { de: numeroBr(de), ate: numeroBr(ate), total: numeroBr(o.total) }) }));
    const tamanhos = Array.from(new Set(OPCOES_POR_PAGINA.concat(o.por, o.porPadrao || o.por))).sort((a, b) => a - b);
    if (o.mudaPor && o.total > tamanhos[0]) {
      const s = cria('select', { id: novoId('por'), 'data-ui-nativo': '' }, ...tamanhos.map((n) => { const op = cria('option', { value: n, texto: n }); op.selected = n === o.por; return op; }));
      s.addEventListener('change', (e) => { e.stopPropagation(); o.mudaPor(Number(s.value)); });
      caixa.append(cria('div', { class: 'ui-por-pagina' }, cria('label', { for: s.id, texto: textos.porPagina }), s));
    }
    if (paginas < 2) return caixa;
    const item = (n, conteudo, nome, atual, longe) => {
      const a = cria('a', { href: o.endereco(n), 'aria-label': nome, 'aria-current': atual ? 'page' : null }, conteudo);
      if (o.vai) a.addEventListener('click', (e) => { if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return; e.preventDefault(); o.vai(n); });
      return cria('li', { class: longe ? 'ui-longe' : null }, a);
    };
    const parada = (ic, nome) => cria('li', {}, cria('span', { class: 'ui-parada', role: 'img', 'aria-label': nome + ', não há' }, icone(ic)));
    const ul = cria('ul', {}, pagina > 1 ? item(pagina - 1, icone('antes'), textos.anterior) : parada('antes', textos.anterior));
    let anterior = 0;
    numerosDe(pagina, paginas).forEach((n) => {
      if (n - anterior > 1) ul.append(cria('li', { class: 'ui-reticencias', 'aria-hidden': 'true', texto: '…' }));
      ul.append(item(n, String(n), frase(textos.pagina, { n }), n === pagina, Math.abs(n - pagina) === 2 && n !== 1 && n !== paginas));
      anterior = n;
    });
    ul.append(pagina < paginas ? item(pagina + 1, icone('depois'), textos.proxima) : parada('depois', textos.proxima));
    caixa.append(cria('nav', { class: 'ui-paginas', 'aria-label': o.nome || textos.paginas }, ul));
    return caixa;
  }
  // As páginas vêm do servidor: <nav data-ui-paginas data-total="312" data-pagina="3" data-por="25"></nav>
  function ligaPaginas(el) {
    const a = (k, padrao) => el.getAttribute(k) || padrao, nomePagina = a('data-campo', 'pagina'), nomePor = a('data-campo-por', 'por_pagina');
    const caixa = rodape({
      total: Number(a('data-total', 0)), pagina: Number(a('data-pagina', parametro(nomePagina) || 1)), por: Number(a('data-por', 25)), nome: a('aria-label'),
      endereco: (n) => comParametros({ [nomePagina]: n > 1 ? n : null }).split('#')[0] + (a('data-ancora') || ''),
      mudaPor: el.hasAttribute('data-por-fixo') ? null : (n) => {
        try { document.cookie = 'ui_por_pagina=' + n + ';path=/;max-age=31536000;samesite=lax'; } catch (e) { /* proibido */ }
        doAparelho.poe('ui:por', n);
        const l = cria('a', { href: comParametros({ [nomePor]: n, [nomePagina]: null }).split('#')[0] + (a('data-ancora') || ''), hidden: true });
        el.append(l);
        l.click();
      }
    });
    if (el.matches('nav')) { el.removeAttribute('aria-label'); el.setAttribute('role', 'presentation'); }
    el.replaceChildren(caixa);
  }

  // ------------------------------------------------------------------------------------------------ tabela (34 a 37, 40 a 43)

  const DATA = /^(\d{2})\/(\d{2})\/(\d{4})(?:\D+(\d{2}):(\d{2})(?::(\d{2}))?)?$/;
  const NUMERO = /^\(?\s*[-\u2212]?\s*(?:(?:R|US)?\$|€)?\s*[-\u2212]?\s*\d{1,3}(?:\.?\d{3})*(?:,\d+)?\s*%?\s*\)?$/, DECIMAL = /^[-\u2212]?\d+(\.\d+)?$/;
  const SEM_VALOR = /^(?:[\s\-\u2013\u2014\u2212_.\/]*|n\/?[acd]|s\/[dn])$/i;       // o traço no lugar do valor conta como vazio
  const alfabeto = new Intl.Collator('pt-BR', { numeric: true, sensitivity: 'base' });
  const cru = (celula) => (!celula ? '' : (celula.hasAttribute('data-valor') ? celula.getAttribute('data-valor') : celula.textContent).replace(/\s+/g, ' ').trim());
  // O número de uma data ou de um valor, ou null para o que não é nem uma coisa nem outra.
  function comoNumero(t, ehData) {
    if (ehData) { const d = DATA.exec(t); return d ? Date.UTC(+d[3], d[2] - 1, +d[1], +(d[4] || 0), +(d[5] || 0), +(d[6] || 0)) : null; }
    const s = t.replace(/\u2212/g, '-');
    if (DECIMAL.test(s) && !/^-?\d{1,3}(\.\d{3})+$/.test(s)) return Number(s);
    if (!NUMERO.test(s)) return null;
    return (/^\(|-/.test(s) ? -1 : 1) * Number(s.replace(/[^\d,]/g, '').replace(',', '.'));
  }
  // A primeira tabela sem id usa o endereço limpo. As outras levam um nome próprio, para a busca de uma não valer na outra.
  function lugarDaTabela(tabela) {
    if (tabela.id) return tabela.id;
    const n = $$('[data-ui-tabela]:not([id])').indexOf(tabela);
    const dividida = tabela.getAttribute('data-ui-tabela') !== 'servidor' && !!$('[data-ui-tabela="servidor"],[data-ui-paginas]');
    return n > 0 || dividida ? 'lista' + (n + 1) : '';
  }

  function ligaTabela(tabela) {
    const modo = tabela.getAttribute('data-ui-tabela'), ehTabela = tabela.matches('table'), corpo = ehTabela ? tabela.tBodies[0] : tabela;
    if (!corpo) return;
    const titulos = ehTabela && tabela.tHead ? Array.from(tabela.tHead.rows[0].cells) : [];
    const rotuloDe = (th) => (th.uiNome || (th.uiNome = th.textContent.replace(/\s+/g, ' ').trim()));
    titulos.forEach(rotuloDe);
    if (ehTabela) {
      const rola = cria('div', { class: 'ui-rola', role: 'region', 'aria-label': (tabela.caption && tabela.caption.textContent.trim()) || tabela.getAttribute('aria-label') || 'Tabela' });
      tabela.before(rola);
      rola.append(tabela);
      tabela.classList.add('ui-tabela');
      const mede = () => { if (rola.scrollHeight > rola.clientHeight + 1 || rola.scrollWidth > rola.clientWidth + 1) rola.tabIndex = 0; else rola.removeAttribute('tabindex'); };
      if (window.ResizeObserver) new ResizeObserver(mede).observe(rola); else mede();
      poeRotulos(tabela, corpo, titulos);
    }
    const moldura = tabela.closest('.ui-rola') || tabela, lugar = lugarDaTabela(tabela);
    if (tabela.hasAttribute('data-ui-seleciona')) ligaSelecao(tabela, corpo);
    if (modo === 'servidor') {
      titulos.filter((th) => th.hasAttribute('data-ordem')).forEach((th) => {
        const chave = th.getAttribute('data-ordem'), atual = parametro('ordem') === chave, desce = atual && parametro('dir') === 'desc';
        if (atual) th.setAttribute('aria-sort', desce ? 'descending' : 'ascending');
        const a = cria('a', { class: 'ui-ordena', href: comParametros({ ordem: chave, dir: atual && !desce ? 'desc' : 'asc', pagina: null }).split('#')[0] + (tabela.getAttribute('data-ancora') || '') }, ...Array.from(th.childNodes), seta());
        th.replaceChildren(a);
      });
      if (tabela.hasAttribute('data-total')) {
        const nav = cria('div', { 'data-ui-paginas': '' });
        ['data-total', 'data-pagina', 'data-por', 'data-ancora', 'data-campo', 'data-campo-por', 'data-por-fixo'].forEach((k) => { if (tabela.hasAttribute(k)) nav.setAttribute(k, tabela.getAttribute(k)); });
        moldura.after(nav);
      }
      return;
    }

    // Daqui para baixo, a lista inteira já veio na página.
    const prefixo = lugar ? lugar + '-' : '', porPadrao = Number(modo) || OPCOES_POR_PAGINA[0], chavePor = 'ui:por:' + (tabela.id || location.pathname + (lugar ? '#' + lugar : ''));
    let linhas = Array.from(corpo.children).filter((l) => !l.hasAttribute('data-ui-vazia')), vaziaDoServidor = Array.from(corpo.children).find((l) => l.hasAttribute('data-ui-vazia'));
    const celulas = (l) => (ehTabela ? Array.from(l.cells).filter((c) => !c.classList.contains('ui-coluna-escolha')) : []);
    const planos = new WeakMap();
    const planoDe = (l) => {
      if (!planos.has(l)) { const c = l.cloneNode(true); $$('[data-ui-menu],.ui-menu,.ui-coluna-escolha,button,script,template', c).forEach((x) => x.remove()); planos.set(l, normaliza(c.textContent)); }
      return planos.get(l);
    };
    const filtraveis = titulos.map((th, i) => ({ th, i, chave: normaliza(rotuloDe(th)).replace(/[^a-z0-9]+/g, '-') })).filter((f) => f.th.hasAttribute('data-ui-filtro'));
    const estado = { busca: '', ordem: null, dir: 'asc', pagina: 1, por: porPadrao, filtros: {} };
    const leEndereco = () => {
      const p = new URL(location.href).searchParams, n = (k) => p.get(prefixo + k);
      estado.busca = n('busca') || '';
      estado.ordem = n('ordem') === null || n('ordem') === '' ? null : Number(n('ordem'));
      estado.dir = n('dir') === 'desc' ? 'desc' : 'asc';
      estado.pagina = Number(n('pagina')) || 1;
      estado.por = Number(n('por')) || doAparelho.le(chavePor) || porPadrao;
      estado.filtros = {};
      filtraveis.forEach((f) => { const v = n('f-' + f.chave); if (v) estado.filtros[f.i] = v; });
    };
    const enderecoDe = (e) => {
      const m = {};
      m[prefixo + 'busca'] = e.busca;
      m[prefixo + 'ordem'] = e.ordem === null ? null : String(e.ordem);
      m[prefixo + 'dir'] = e.ordem === null || e.dir === 'asc' ? null : e.dir;
      m[prefixo + 'pagina'] = e.pagina > 1 ? String(e.pagina) : null;
      filtraveis.forEach((f) => { m[prefixo + 'f-' + f.chave] = e.filtros[f.i] || null; });
      return comParametros(m);
    };
    const muda = (mudancas, mesmoPasso) => { Object.assign(estado, { pagina: 1 }, mudancas); escreveEndereco(enderecoDe(estado), !mesmoPasso); desenha(); };

    const topo = cria('div', { class: 'ui-ferramentas' }), etiquetas = cria('div', { class: 'ui-etiquetas', hidden: true }), pe = cria('div');
    let campo = null, buscando = false, casaDaBusca = null;
    if (tabela.getAttribute('data-busca') !== 'nao') {
      campo = cria('input', { type: 'search', id: novoId('busca'), autocomplete: 'off', spellcheck: 'false' });
      casaDaBusca = cria('div', { class: 'ui-campo ui-campo-busca' }, cria('label', { for: campo.id, texto: tabela.getAttribute('data-busca') || textos.buscarNaLista }), campo);
      topo.append(casaDaBusca);
      const procura = atraso(() => { muda({ busca: campo.value.trim() }, buscando); buscando = !!campo.value.trim(); }, 120);
      campo.addEventListener('input', (e) => { e.stopPropagation(); procura(); });
      campo.addEventListener('keydown', (e) => { if (e.key === 'Escape' && campo.value) { e.preventDefault(); procura.para(); campo.value = ''; buscando = false; muda({ busca: '' }); } });
      campo.addEventListener('blur', () => { buscando = false; });
    }
    filtraveis.forEach((f) => {
      f.select = cria('select', { id: novoId('filtro'), 'data-ui-nativo': '' });
      f.select.addEventListener('change', (e) => { e.stopPropagation(); muda({ filtros: Object.assign({}, estado.filtros, { [f.i]: f.select.value || undefined }) }); });
      topo.append(cria('div', { class: 'ui-campo' }, cria('label', { for: f.select.id, texto: rotuloDe(f.th) }), f.select));
    });
    if (topo.children.length) moldura.before(topo);
    moldura.before(etiquetas);
    moldura.after(pe);

    titulos.forEach((th, i) => {
      if (th.hasAttribute('data-ui-fixa') || !rotuloDe(th) || th.classList.contains('ui-coluna-escolha')) return;
      const b = cria('button', { type: 'button', class: 'ui-ordena' }, ...Array.from(th.childNodes), seta());
      b.addEventListener('click', () => {
        const desce = estado.ordem === i && estado.dir === 'asc';
        muda({ ordem: i, dir: desce ? 'desc' : 'asc' });
        fala(frase(textos.ordenar, { campo: rotuloDe(th) }) + ', ' + (desce ? textos.decrescente : textos.crescente));
      });
      th.replaceChildren(b);
    });

    const passa = (k, menos) => pedacos(estado.busca).every((p) => planoDe(linhas[k]).includes(p)) && filtraveis.every((f) => f === menos || !estado.filtros[f.i] || cru(celulas(linhas[k])[f.i]) === estado.filtros[f.i]);
    function ordena(indices) {
      if (estado.ordem === null || !titulos[estado.ordem]) return indices;
      const valores = linhas.map((l) => { const v = cru(celulas(l)[estado.ordem]); return SEM_VALOR.test(v) ? '' : v; }), sentido = estado.dir === 'desc' ? -1 : 1;
      // a coluna segue o que a maioria das células é, e um texto no meio dos números vai para o fim sem mudar a ordem dos outros
      const cheios = valores.filter(Boolean), datas = cheios.filter((v) => comoNumero(v, true) !== null).length, numeros = cheios.filter((v) => comoNumero(v) !== null).length;
      const ehData = datas > numeros, conta = Math.max(datas, numeros) * 2 > cheios.length, contas = valores.map((v) => (conta && v ? comoNumero(v, ehData) : null));
      const grupo = (k) => (!valores[k] ? 2 : (conta && contas[k] === null ? 1 : 0));       // o vazio fica sempre no fim
      return indices.slice().sort((a, b) => grupo(a) - grupo(b) || sentido * (contas[a] !== null && contas[b] !== null ? contas[a] - contas[b] : alfabeto.compare(valores[a], valores[b])) || a - b);
    }
    function nada(conteudo) { return ehTabela ? cria('tr', { 'data-ui-vazia': '' }, cria('td', { colspan: Math.max(1, tabela.tHead ? tabela.tHead.rows[0].cells.length : 1) }, conteudo)) : cria('li', { 'data-ui-vazia': '' }, conteudo); }
    const limpaTudo = () => { if (campo) campo.value = ''; muda({ busca: '', filtros: {} }); if (campo) campo.focus(); };
    // A página pode pôr, tirar e trocar linhas depois que o pacote ligou. A lista guardada acompanha o que ela fez.
    let naTela = [];
    function poeEmDia(mudancas) {
      const daLista = mudancas.filter((m) => m.target === corpo);
      mudancas.forEach((m) => { if (m.target === corpo) return; let l = m.target; while (l && l.parentNode !== corpo) l = l.parentNode; if (l) planos.delete(l); });
      if (!daLista.length) return false;
      const agora = Array.from(corpo.children).filter((l) => !l.hasAttribute('data-ui-vazia'));
      const trocouTudo = naTela.length > 1 && daLista.some((m) => { const saiu = Array.from(m.removedNodes); return naTela.every((l) => saiu.includes(l)); });
      const antes = new Set(linhas), aqui = new Set(agora), novas = agora.filter((l) => !antes.has(l));
      if (trocouTudo) linhas = agora;
      else {
        const sairam = new Set(naTela.filter((l) => !aqui.has(l)));
        linhas = linhas.filter((l) => !sairam.has(l));
        if (estado.ordem === null) {       // a página trocou a ordem das linhas à vista
          const conhecidas = agora.filter((l) => antes.has(l)), lugares = conhecidas.map((l) => linhas.indexOf(l)).sort((a, b) => a - b);
          conhecidas.forEach((l, i) => { linhas[lugares[i]] = l; });
        }
        novas.forEach((l) => {
          let vizinha = l.nextElementSibling;
          while (vizinha && !linhas.includes(vizinha)) vizinha = vizinha.nextElementSibling;
          if (vizinha) linhas.splice(linhas.indexOf(vizinha), 0, l); else linhas.push(l);
        });
      }
      if (ehTabela) novas.forEach((l) => rotulaLinha(tabela, l, titulos));
      if (tabela.uiSelecao) tabela.uiSelecao.confereLinhas(linhas);
      return true;
    }
    const vigia = new MutationObserver((mudancas) => { if (poeEmDia(mudancas)) desenha(true); });
    function desenha(calado) {
      const pendentes = vigia.takeRecords();
      if (pendentes.length) poeEmDia(pendentes);
      if (casaDaBusca) casaDaBusca.hidden = !linhas.length;
      filtraveis.forEach((f) => { f.valores = Array.from(new Set(linhas.map((l) => cru(celulas(l)[f.i])).filter(Boolean))).sort(alfabeto.compare); });
      const todosIndices = linhas.map((_, k) => k), ficam = ordena(todosIndices.filter((k) => passa(k)));
      estado.pagina = Math.min(Math.max(1, estado.pagina), Math.max(1, Math.ceil(ficam.length / estado.por)));
      const daPagina = ficam.slice((estado.pagina - 1) * estado.por, estado.pagina * estado.por).map((k) => linhas[k]);
      if (campo && document.activeElement !== campo) campo.value = estado.busca;
      filtraveis.forEach((f) => {
        const conta = {};
        let total = 0;
        todosIndices.forEach((k) => { if (passa(k, f)) { const v = cru(celulas(linhas[k])[f.i]); conta[v] = (conta[v] || 0) + 1; total += 1; } });
        f.select.replaceChildren(cria('option', { value: '', texto: textos.todos + ' (' + numeroBr(total) + ')' }), ...f.valores.map((v) => cria('option', { value: v, texto: v + ' (' + numeroBr(conta[v] || 0) + ')', disabled: !conta[v] && estado.filtros[f.i] !== v })));
        f.select.value = estado.filtros[f.i] || '';
      });
      const ligados = filtraveis.filter((f) => estado.filtros[f.i]).map((f) => [rotuloDe(f.th) + ': ' + estado.filtros[f.i], () => muda({ filtros: Object.assign({}, estado.filtros, { [f.i]: undefined }) })]);
      if (estado.busca) ligados.unshift([textos.busca + ': ' + estado.busca, () => { if (campo) campo.value = ''; muda({ busca: '' }); }]);
      poeEtiquetas(etiquetas, ligados, limpaTudo);
      titulos.forEach((th, i) => { if (estado.ordem === i) th.setAttribute('aria-sort', estado.dir === 'desc' ? 'descending' : 'ascending'); else th.removeAttribute('aria-sort'); });
      const jaEstao = daPagina.length === corpo.children.length && daPagina.every((l, k) => corpo.children[k] === l);       // trocar as linhas tiraria o cursor de dentro delas
      if (daPagina.length) { if (!jaEstao) corpo.replaceChildren(...daPagina); }
      else if (!linhas.length) corpo.replaceChildren(vaziaDoServidor || nada(telaVazia(tabela.getAttribute('data-vazia') || textos.vazia)));
      else {
        const certo = estado.busca && corrige(estado.busca, linhas.map((l) => l.textContent));
        const v = telaVazia(estado.busca ? frase(textos.nadaCom, { termo: estado.busca }) : textos.semResultado);
        if (certo) v.append(cria('p', {}, textos.quisDizer + ' ', cria('button', { type: 'button', class: 'ui-link', texto: certo, click: () => { if (campo) campo.value = certo; muda({ busca: certo }); } }), '?'));
        v.append(cria('button', { type: 'button', class: 'ui-botao', texto: textos.limpar, click: limpaTudo }));
        corpo.replaceChildren(nada(v));
      }
      daPagina.forEach((l) => { apagaDestaque(l); if (estado.busca) destaca(l, estado.busca); });
      pe.replaceChildren(ficam.length ? rodape({
        total: ficam.length, pagina: estado.pagina, por: estado.por, porPadrao,
        endereco: (n) => enderecoDe(Object.assign({}, estado, { pagina: n })),
        vai: (n) => { muda({ pagina: n }); const r = moldura.getBoundingClientRect(); if (r.top < 0) moldura.scrollIntoView({ block: 'start' }); moldura.scrollTop = 0; const atual = $('.ui-paginas [aria-current]', pe); if (atual) atual.focus({ preventScroll: true }); },
        mudaPor: (n) => { doAparelho.poe(chavePor, n); muda({ por: n }); const s = $('.ui-por-pagina select', pe); if (s) s.focus(); }
      }) : '');
      if (tabela.uiSelecao) tabela.uiSelecao.confere();
      if (pronta && calado !== true) fala(ficam.length ? $('.ui-contador', pe).textContent : textos.semResultado);
      pronta = true;
      naTela = daPagina;
      vigia.takeRecords();       // o que o próprio desenho mudou não conta
    }
    let pronta = false;
    leEndereco();
    desenha();
    vigia.observe(corpo, { childList: true, subtree: true, characterData: true });
    window.addEventListener('popstate', () => { leEndereco(); if (campo) campo.value = estado.busca; desenha(); });
  }
  const seta = () => { const s = icone('baixo'); s.classList.add('ui-seta'); return s; };
  function poeRotulos(tabela, corpo, titulos) {
    if (tabela.hasAttribute('data-ui-sem-blocos')) return;
    tabela.classList.add('ui-blocos');
    Array.from(corpo.rows).forEach((l) => rotulaLinha(tabela, l, titulos));
  }
  function rotulaLinha(tabela, l, titulos) {
    if (!tabela.classList.contains('ui-blocos')) return;
    Array.from(l.cells).filter((c) => !c.classList.contains('ui-coluna-escolha')).forEach((c, i) => { if (c.colSpan === 1 && titulos[i] && titulos[i].uiNome) c.setAttribute('data-rotulo', titulos[i].uiNome); });
  }
  function telaVazia(texto) { return cria('div', { class: 'ui-vazio' }, icone('vazio'), cria('p', { texto })); }
  function poeEtiquetas(casa, ligados, limpaTudo) {
    casa.hidden = !ligados.length;
    casa.replaceChildren(...ligados.map(([texto, tira]) => cria('span', { class: 'ui-ficha' }, texto, typeof tira === 'string'
      ? cria('a', { href: tira, 'aria-label': frase(textos.tirar, { filtro: texto }) }, icone('x')) : cria('button', { type: 'button', 'aria-label': frase(textos.tirar, { filtro: texto }), click: tira }, icone('x')))));
    if (ligados.length) casa.append(typeof limpaTudo === 'string' ? cria('a', { class: 'ui-link', href: limpaTudo, texto: textos.limpar }) : cria('button', { type: 'button', class: 'ui-link', texto: textos.limpar, click: limpaTudo }));
  }
  // O formulário de filtros que o servidor atende: as etiquetas saem do que está preenchido nele.
  function ligaFiltros(forma) {
    const casa = cria('div', { class: 'ui-etiquetas', hidden: true }), usados = [], apaga = {};
    $$('option[data-quantos]', forma).forEach((o) => { o.textContent = o.textContent.trim() + ' (' + numeroBr(o.getAttribute('data-quantos')) + ')'; });
    const p = new URL(location.href).searchParams, volta = forma.getAttribute('data-ancora') || '';
    guardaveis(forma).forEach((c) => {
      const valor = p.get(c.name);
      if (!valor || apaga[c.name] === null) return;
      apaga[c.name] = null;
      const dito = c.matches('select') ? (Array.from(c.options).find((o) => o.value === valor) || { text: valor }).text.replace(/ \([\d.]+\)$/, '') : valor;
      usados.push([rotulo(c) + ': ' + dito, comParametros({ [c.name]: null, pagina: null }).split('#')[0] + volta]);
    });
    apaga.pagina = null;
    forma.after(casa);
    poeEtiquetas(casa, usados, comParametros(apaga).split('#')[0] + volta);
  }

  // Seleção de linhas (43). A linha diz quem ela é em data-id.
  function ligaSelecao(tabela, corpo) {
    const chave = 'ui:selecao:' + location.pathname + '#' + (lugarDaTabela(tabela) || 'tabela'), guardada = tabela.getAttribute('data-ui-tabela') === 'servidor';
    const escolhidas = new Set(guardada ? daAba.le(chave) || [] : []), barraDaSelecao = tabela.id && $('[data-ui-acoes="#' + tabela.id + '"]');
    const geral = cria('input', { type: 'checkbox', 'aria-label': textos.selecionarTodos, 'data-ui-nao-guarda': '' });
    const thGeral = cria('th', { class: 'ui-coluna-escolha', scope: 'col', 'data-ui-fixa': '' }, geral);
    const nomeDaLinha = (l) => cru(l.cells[0]);
    const preparaLinha = (l) => {
      if (!l.hasAttribute('data-id') || $(':scope > .ui-coluna-escolha', l)) return;
      const c = cria('input', { type: 'checkbox', 'aria-label': frase(textos.selecionar, { item: nomeDaLinha(l) }), 'data-ui-nao-guarda': '' });
      c.addEventListener('change', (e) => { e.stopPropagation(); if (c.checked) escolhidas.add(l.getAttribute('data-id')); else escolhidas.delete(l.getAttribute('data-id')); atualiza(); });
      l.prepend(cria('td', { class: 'ui-coluna-escolha' }, c));
    };
    Array.from(corpo.rows).forEach(preparaLinha);
    tabela.tHead.rows[0].prepend(thGeral);
    geral.addEventListener('change', (e) => {
      e.stopPropagation();
      Array.from(corpo.rows).forEach((l) => { const id = l.getAttribute('data-id'); if (id) { if (geral.checked) escolhidas.add(id); else escolhidas.delete(id); } });
      atualiza();
    });
    const conta = cria('span', { class: 'ui-contador' }), cancela = cria('button', { type: 'button', class: 'ui-link', texto: textos.cancelarSelecao, click: () => { escolhidas.clear(); atualiza(); geral.focus(); } });
    if (barraDaSelecao) { barraDaSelecao.classList.add('ui-selecao'); barraDaSelecao.prepend(conta); barraDaSelecao.append(cancela); barraDaSelecao.hidden = true; barraDaSelecao.uiEscolhidas = escolhidas; }
    function confereSelecao() {
      const visiveis = Array.from(corpo.rows).filter((l) => l.hasAttribute('data-id'));
      let n = 0;
      visiveis.forEach((l) => { preparaLinha(l); const sim = escolhidas.has(l.getAttribute('data-id')); $('.ui-coluna-escolha input', l).checked = sim; l.toggleAttribute('data-escolhida', sim); if (sim) n += 1; });
      geral.checked = n > 0 && n === visiveis.length;
      geral.indeterminate = n > 0 && n < visiveis.length;
    }
    function atualiza() {
      confereSelecao();
      if (guardada) daAba.poe(chave, Array.from(escolhidas));
      const texto = escolhidas.size === 1 ? textos.selecionado : frase(textos.selecionados, { n: numeroBr(escolhidas.size) });
      if (barraDaSelecao) { conta.textContent = texto; barraDaSelecao.hidden = !escolhidas.size; }
      fala(texto);
      tabela.dispatchEvent(new CustomEvent('ui:selecao', { bubbles: true, detail: Array.from(escolhidas) }));
    }
    // a linha que a página apagou sai da seleção
    const confereLinhas = (linhas) => {
      const existem = new Set(linhas.map((l) => l.getAttribute('data-id'))), sobram = Array.from(escolhidas).filter((id) => !existem.has(id));
      if (sobram.length) { sobram.forEach((id) => escolhidas.delete(id)); atualiza(); }
    };
    tabela.uiSelecao = { confere: confereSelecao, confereLinhas, ids: () => Array.from(escolhidas), limpa: () => { escolhidas.clear(); atualiza(); } };
    if (escolhidas.size) atualiza(); else confereSelecao();
    if (barraDaSelecao && barraDaSelecao.matches('form') && guardada) barraDaSelecao.addEventListener('submit', () => daAba.tira(chave));
  }
  function juntaSelecionados(forma) {
    if (!forma.uiEscolhidas) return;
    $$('input[data-ui-id]', forma).forEach((i) => i.remove());
    const nome = forma.getAttribute('data-campo') || 'ids';
    forma.uiEscolhidas.forEach((id) => forma.append(cria('input', { type: 'hidden', name: nome, value: id, 'data-ui-id': '' })));
  }

  // ------------------------------------------------------------------------------------------------ linha que leva ao item e menu de ações (44)

  function cliqueNaLinha(e) {
    const linha = e.target.closest('[data-ui-linha]');
    if (!linha || e.button !== 0 || e.target.closest('a,button,input,select,textarea,label,summary,.ui-menu-caixa') || String(window.getSelection())) return;
    const destino = linha.getAttribute('data-ui-linha'), link = (destino ? $$('a[href]', linha).find((a) => a.getAttribute('href') === destino) : $('a[href]', linha));
    const a = link || cria('a', { href: destino, hidden: true });
    if (!link) { document.body.append(a); setTimeout(() => a.remove(), 0); }
    a.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, view: window, metaKey: e.metaKey, ctrlKey: e.ctrlKey, shiftKey: e.shiftKey }));
  }
  function ligaMenu(caixa) {
    const nome = caixa.getAttribute('data-ui-menu') || textos.acoes, linha = caixa.closest('tr'), de = linha ? cru(Array.from(linha.cells).find((c) => !c.classList.contains('ui-coluna-escolha'))) : '';
    const botao = cria('button', { type: 'button', class: 'ui-menu-botao', 'aria-haspopup': 'menu', 'aria-expanded': 'false', 'aria-label': de ? nome + ' de ' + de : nome }, icone('pontos'));
    caixa.classList.add('ui-menu-caixa');
    caixa.setAttribute('role', 'menu');
    caixa.setAttribute('aria-label', nome);
    caixa.hidden = true;
    caixa.id = caixa.id || novoId('menu');
    botao.setAttribute('aria-controls', caixa.id);
    caixa.before(botao);
    const itens = () => $$('a,button', caixa);
    itens().forEach((i) => { i.setAttribute('role', 'menuitem'); i.tabIndex = -1; if (i.parentNode !== caixa) i.parentNode.setAttribute('role', 'none'); });
    const fechaMenu = (foca) => { if (caixa.hidden) return; caixa.hidden = true; botao.setAttribute('aria-expanded', 'false'); if (foca) botao.focus(); };
    const abreMenu = (qual) => {
      caixa.hidden = false;
      botao.setAttribute('aria-expanded', 'true');
      const r = botao.getBoundingClientRect(), alt = caixa.offsetHeight;
      poeNaTela(caixa, Math.max(8, Math.min(window.innerWidth - caixa.offsetWidth - 8, r.right - caixa.offsetWidth)), r.bottom + alt + 8 > window.innerHeight && r.top > alt ? r.top - alt - 2 : r.bottom + 2);
      const l = itens();
      if (l.length) l[qual < 0 ? l.length - 1 : 0].focus();
    };
    botao.addEventListener('click', () => { if (caixa.hidden) abreMenu(0); else fechaMenu(true); });
    botao.addEventListener('keydown', (e) => { if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); abreMenu(e.key === 'ArrowUp' ? -1 : 0); } });
    caixa.addEventListener('keydown', (e) => {
      const l = itens(), i = l.indexOf(document.activeElement);
      const vai = { ArrowDown: (i + 1) % l.length, ArrowUp: (i - 1 + l.length) % l.length, Home: 0, End: l.length - 1 }[e.key];
      if (vai !== undefined) { e.preventDefault(); l[vai].focus(); } else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); fechaMenu(true); } else if (e.key === 'Tab') fechaMenu(false);
    });
    caixa.addEventListener('click', (e) => { if (e.target.closest('a,button') && !e.target.closest('[data-ui-esperando]')) setTimeout(() => { if (!presos.size) fechaMenu(false); }, 0); });
    document.addEventListener('pointerdown', (e) => { if (!caixa.hidden && !caixa.contains(e.target) && !botao.contains(e.target)) fechaMenu(false); });
    window.addEventListener('scroll', () => fechaMenu(false), true);
  }

  // ------------------------------------------------------------------------------------------------ texto cortado e dica (42)

  let dica = null, donoDaDica = null;
  function poeDica() {
    if (!donoDaDica) return;
    const r = donoDaDica.getBoundingClientRect();
    if ((r.bottom < 0 || r.top > window.innerHeight) && document.activeElement !== donoDaDica) { escondeDica(); return; }
    dica.style.left = Math.max(8, Math.min(r.left, window.innerWidth - dica.offsetWidth - 8)) + 'px';
    dica.style.top = (r.bottom + dica.offsetHeight + 8 > window.innerHeight ? Math.max(8, r.top - dica.offsetHeight - 4) : r.bottom + 4) + 'px';
  }
  function mostraDica(el, texto) {
    escondeDica();
    if (!dica) { dica = cria('div', { class: 'ui-dica', role: 'tooltip', id: novoId('dica') }); dica.addEventListener('mouseleave', escondeDica); }
    ($('dialog[open]') || document.body).append(dica);
    dica.textContent = texto;
    donoDaDica = el;
    el.setAttribute('aria-describedby', dica.id);
    poeDica();
  }
  function escondeDica() { if (!donoDaDica) return; donoDaDica.removeAttribute('aria-describedby'); donoDaDica = null; dica.remove(); }
  function ligaDica(el) {
    const corta = el.hasAttribute('data-ui-corta');
    const texto = () => (corta ? (el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1 ? el.textContent.replace(/\s+/g, ' ').trim() : '') : el.getAttribute('data-ui-dica'));
    if (corta) { el.classList.add('ui-corta'); el.style.setProperty('--ui-linhas', el.getAttribute('data-ui-corta') || '2'); }
    const mede = () => { if (!el.matches('a,button,input,select,textarea')) { if (texto()) el.tabIndex = 0; else el.removeAttribute('tabindex'); } };
    el.uiMede = mede;
    mede();
    if (corta && window.ResizeObserver) new ResizeObserver(mede).observe(el);
    let t = null;
    const abre1 = () => { const x = texto(); if (x) mostraDica(el, x); };
    el.addEventListener('mouseenter', () => { t = setTimeout(abre1, 250); });
    el.addEventListener('mouseleave', () => { clearTimeout(t); setTimeout(() => { if (donoDaDica === el && !(dica && dica.matches(':hover')) && document.activeElement !== el) escondeDica(); }, 120); });
    el.addEventListener('focus', abre1);
    el.addEventListener('blur', escondeDica);
  }
  window.addEventListener('keydown', (e) => { if (e.key === 'Escape') escondeDica(); });
  window.addEventListener('scroll', poeDica, true);

  // ------------------------------------------------------------------------------------------------ voltar ao lugar, etapas, trilha (45, 47, 48)

  const LUGARES = 'ui:lugares', ROLAR = 'ui:rolar';
  window.addEventListener('pagehide', () => {
    const l = daAba.le(LUGARES) || {};
    delete l[location.pathname];
    l[location.pathname] = { url: location.href, y: Math.round(window.scrollY) };
    Object.keys(l).slice(0, -30).forEach((k) => delete l[k]);
    daAba.poe(LUGARES, l);
  });
  function voltaAoLugar(a) {
    const lugar = (daAba.le(LUGARES) || {})[a.pathname];
    if (!lugar) return;
    a.href = lugar.url;
    daAba.poe(ROLAR, lugar);
  }
  function rolaAoLugar() {
    const l = daAba.le(ROLAR);
    if (!l) return;
    daAba.tira(ROLAR);
    if (l.url === location.href) requestAnimationFrame(() => window.scrollTo({ top: l.y, behavior: 'instant' }));
  }
  function ligaEtapas(lista) {
    const itens = Array.from(lista.children), atual = Math.min(itens.length, Math.max(1, Number(lista.getAttribute('data-ui-etapas')) || 1));
    lista.classList.add('ui-etapas');
    itens.forEach((li, i) => {
      const n = i + 1, a = $('a', li);
      li.setAttribute('data-estado', n < atual ? 'feita' : (n === atual ? 'atual' : 'depois'));
      if (n === atual) (a || li).setAttribute('aria-current', 'step');
      if (n >= atual && a) { const s = cria('span', { texto: a.textContent, 'aria-current': n === atual ? 'step' : null }); a.replaceWith(s); if (n === atual) li.removeAttribute('aria-current'); }
    });
    lista.before(cria('p', { class: 'ui-etapas-curto', 'aria-hidden': 'true', texto: frase(textos.passo, { n: atual, total: itens.length, nome: itens[atual - 1].textContent.trim() }) }));
  }
  function ligaTrilha(nav) {
    nav.classList.add('ui-trilha');
    if (!nav.hasAttribute('aria-label')) nav.setAttribute('aria-label', 'Trilha');
    const itens = $$('li', nav), ultimo = itens[itens.length - 1], a = ultimo && $('a', ultimo);
    if (a) a.replaceWith(cria('span', { 'aria-current': 'page', texto: a.textContent }));
    else if (ultimo && !$('[aria-current]', ultimo)) ultimo.setAttribute('aria-current', 'page');
  }

  // ------------------------------------------------------------------------------------------------ sessão (49 e 50)

  const ONDE = 'ui:onde', SAIU = 'ui:saiu', FIM = 'ui:fim';
  const donoDaSessao = () => $('[data-ui-sessao]');
  const paginaDeEntrada = () => { const s = $('[data-entrar]'); return s ? s.getAttribute('data-entrar') : ''; };
  function esqueceTudo() {
    const u = usuario();
    podeSair = true;
    // o pedido que ela não terminou continua guardado, e só ela o vê quando entrar de novo (02/01/2027)
    doAparelho.chaves().filter((k) => u && k.startsWith('ui:' + u + ':') && !k.startsWith(lugarDosRascunhos('pedido'))).forEach(doAparelho.tira);
    daAba.chaves().filter((k) => k.startsWith('ui:')).forEach(daAba.tira);
    daAba.poe(SAIU, 1);
  }
  function acabouASessao() {
    const mexida = $$('form').find((f) => metodoDe(f) === 'post' && f.uiInicial && !f.hasAttribute('data-ui-sair') && JSON.stringify(valoresDe(f)) !== JSON.stringify(f.uiInicial));
    const e = daAba.le(ENVIO), saindo = e && achaForma(e.forma);
    if (mexida && !(saindo && enviando.has(saindo))) guardaEnvio(mexida);
    podeSair = true;
    const aqui = location.pathname + location.search + location.hash;
    location.assign(comParametros({ motivo: 'tempo', volta: aqui }, new URL(paginaDeEntrada(), location.href).href));
  }
  function ligaSessao(el) {
    let fim = Date.now() + Number(el.getAttribute('data-ui-sessao')) * 1000, aberta = null, acabou = false;
    const antes = Number(el.getAttribute('data-aviso-antes')) || tempos.sessaoAntes, renova = el.getAttribute('data-renova');
    doAparelho.poe(FIM, fim);
    window.addEventListener('storage', (e) => { if (e.key === FIM && Number(e.newValue) > fim) { fim = Number(e.newValue); if (aberta) aberta.fecha('ficou'); } });
    const anda = () => {
      const falta = Math.ceil((fim - Date.now()) / 1000);
      if (acabou) return;
      if (falta <= 0) { acabou = true; acabouASessao(); return; }
      if (falta > antes) return;
      if (aberta) { aberta.texto.textContent = frase(textos.sessaoTexto, { n: falta }); return; }
      aberta = { texto: { textContent: '' }, fecha() {} };
      pergunta({ titulo: textos.sessaoTitulo, texto: frase(textos.sessaoTexto, { n: falta }), sim: textos.sessaoFica, nao: textos.sessaoSai,
        aoAbrir: (j, f) => { aberta = { texto: $('p', j), fecha: f }; const sim = $('.ui-principal', j); sim.focus(); fala(textos.sessaoTitulo + '. ' + frase(textos.sessaoTexto, { n: falta }), true); } }).then((r) => {
        aberta = null;
        if (r === 'ficou') return;
        if (r === 'nao') { const sair = $('form[data-ui-sair],a[data-ui-sair]'); if (sair) { if (sair.matches('form')) sair.requestSubmit(); else sair.click(); return; } }
        busca(renova, { method: 'POST' }).then((x) => { if (!x.ok) throw new Error('resposta'); return /json/.test(x.headers.get('content-type') || '') ? x.json() : {}; })
          .then((d) => { fim = Date.now() + (Number(d.segundos) || Number(el.getAttribute('data-ui-sessao'))) * 1000; doAparelho.poe(FIM, fim); }).catch(() => { acabou = true; acabouASessao(); });
      });
    };
    setInterval(anda, 1000);
    document.addEventListener('visibilitychange', anda);
  }
  function veioDeDentro(forma) {
    const entrada = new URL(destinoDe(forma)).pathname;
    try { const u = new URL(document.referrer); return u.origin === location.origin && u.pathname !== entrada && (u.pathname + '/').startsWith(entrada.replace(/entrar$/, '')); } catch (e) { return false; }
  }
  function ligaEntrada(forma) {
    const pedida = enderecoNosso(parametro('volta')), onde = enderecoNosso(daAba.le(ONDE)), motivo1 = parametro('motivo'), saiu = daAba.le(SAIU) || motivo1 === 'saiu';
    const jaTem = Array.from(forma.elements).find((c) => c.name === 'volta'), volta = saiu ? null : (pedida || onde);
    if (jaTem && !enderecoNosso(jaTem.value)) jaTem.value = volta || '';
    if (volta && !jaTem) forma.append(cria('input', { type: 'hidden', name: 'volta', value: volta }));
    // Quem abriu o link de uma compra cai nela. Quem já estava no sistema cai em Compras: ou esta aba mostrava a mesma compra, ou o clique saiu de uma página daqui.
    // Depois da senha errada o endereço vem sem a volta, e vale o que o formulário já dizia.
    const caiu = !!onde && (!pedida || parametro('processo', onde) === parametro('processo', pedida)) || veioDeDentro(forma);
    if (volta && (pedida || !jaTem)) {
      const campo = Array.from(forma.elements).find((c) => c.name === 'caiu') || cria('input', { type: 'hidden', name: 'caiu' });
      campo.value = caiu ? '1' : '';
      if (!campo.form) forma.append(campo);
    }
    if (temErroNaPagina()) return;
    if (saiu) { daAba.tira(SAIU); faixa(textos.saiu, 'info', forma); } else if (motivo1 === 'tempo' || (onde && caiu)) faixa(textos.sessaoAcabou, 'info', forma);
  }

  // ------------------------------------------------------------------------------------------------ peças menores

  // Na página que tem o próprio visual, o campo fica onde está e do mesmo tamanho. O botão entra depois dele, e só é posto por cima.
  function soltaBotaoDaSenha(input, b) {
    const seguinte = input.nextElementSibling;
    b.classList.add('ui-solta');
    b.uiDaSenha = input;
    (seguinte && seguinte.matches('label') && Array.from(input.labels || []).includes(seguinte) ? seguinte : input).after(b);
    const poe = b.uiPoe = () => {
      b.hidden = !input.getClientRects().length;
      if (b.hidden) return;
      b.style.backgroundColor = fundoDe(input);
      const r = input.getBoundingClientRect(), n = b.getBoundingClientRect();
      poeNaTela(b, r.right - n.width - 4, r.top + (r.height - n.height) / 2);
    };
    poe();
    if (window.ResizeObserver) { const o = new ResizeObserver(poe); [input, input.parentElement, b.offsetParent, document.body].forEach((el) => { if (el) o.observe(el); }); }
    window.addEventListener('resize', poe);
    window.addEventListener('load', poe);
    window.addEventListener('scroll', poe, true);
    input.addEventListener('focus', poe);
    input.addEventListener('input', poe);
  }
  function ligaSenha(input) {
    if (input.hasAttribute('data-ui-sem-mostrar')) return;
    const focado = document.activeElement === input, seguinte = input.nextElementSibling;
    const b = cria('button', { type: 'button', class: 'ui-senha-botao', 'aria-label': textos.mostrarSenha, texto: textos.mostrar });
    input.setAttribute('data-ui-senha', '');
    if (document.documentElement.classList.contains('ui') && !(seguinte && seguinte.matches('label'))) {
      const caixa = cria('span', { class: 'ui-senha' });
      input.before(caixa);
      caixa.append(input, b);
      if (focado) input.focus();
    } else soltaBotaoDaSenha(input, b);
    const poe = (visivel) => { input.type = visivel ? 'text' : 'password'; b.textContent = visivel ? textos.esconder : textos.mostrar; b.setAttribute('aria-label', visivel ? textos.esconderSenha : textos.mostrarSenha); if (b.uiPoe) b.uiPoe(); };
    b.addEventListener('mousedown', (e) => e.preventDefault());
    b.addEventListener('click', () => { poe(input.type === 'password'); input.focus(); });
    input.uiEsconde = () => poe(false);
  }
  function ligaForma(forma) {
    forma.uiInicial = forma.uiInicial || valoresDe(forma);
    if (!forma.noValidate && !forma.hasAttribute('data-ui-nativo')) { forma.noValidate = true; nossos.add(forma); }
    const erros = Array.from(forma.elements).filter((c) => c.hasAttribute && c.hasAttribute('data-ui-erro')).map((c) => [c, c.getAttribute('data-ui-erro')]);
    if (erros.length) quandoPronta(() => { erros.forEach(([c]) => doServidor.add(donoDoErro(c))); mostraErros(forma, erros); });
  }
  function ligaRotulo(input) { input.id = input.id || novoId('campo'); input.before(cria('label', { for: input.id, class: 'ui-rotulo', texto: input.getAttribute('data-ui-rotulo') })); }
  // O cursor entra no instante em que o pacote acaba de ligar a página. O setTimeout chegava depois do que a pessoa já escrevia num computador ocupado, e a primeira letra se perdia ("entral@").
  // O formulário que chega com a página pronta espera só as peças dele ficarem ligadas, antes de qualquer tecla. O que volta com erro do servidor já tem o cursor no campo do erro.
  function quandoPronta(faz) { if (paginaPronta) queueMicrotask(faz); else document.addEventListener('ui:pronto', faz, { once: true }); }
  function ligaPrimeiroCampo(forma) {
    quandoPronta(() => {
      const a = document.activeElement, campos = camposDe(forma);
      if ((a && a !== document.body && a !== document.documentElement) || location.hash || campos.some((c) => c.hasAttribute('data-ui-erro')) || !window.matchMedia('(pointer: fine)').matches) return;
      const c = campos.map(visivelDe).find((x) => x.getClientRects().length && !x.value && !x.readOnly && !x.matches(':disabled'));
      if (c) c.focus();
    });
  }
  function ligaDepende(b) {
    const alvos = $$(b.getAttribute('data-ui-depende'));
    let preso = false;
    const olha = () => {
      const ocupado = alvos.some((a) => a.getAttribute('aria-busy') === 'true');
      if (ocupado && !presos.has(b)) { prende(b, b.getAttribute('data-texto-espera')); preso = true; } else if (!ocupado && preso) { preso = false; solta(b); }
    };
    alvos.forEach((a) => new MutationObserver(olha).observe(a, { attributes: true, attributeFilter: ['aria-busy'] }));
    olha();
  }
  function ligaVolta(el) {
    const destino = el.getAttribute('data-ui-volta') || location.href, verifica = el.getAttribute('data-verifica') || destino, inicio = Date.now();
    const texto = cria('span', { texto: el.getAttribute('data-frase') || textos.abrindo });
    el.classList.add('ui-volta');
    el.setAttribute('aria-busy', 'true');
    el.prepend(cria('p', { class: 'ui-esperando', role: 'status' }, cria('span', { class: 'ui-roda', 'aria-hidden': 'true' }), texto));
    const olha = () => busca(verifica, { cache: 'no-store' }, 8000).then((r) => r.ok, () => false).then((ok) => {
      if (ok) { location.replace(destino); return; }
      if (Date.now() - inicio > 9000) texto.textContent = textos.foraDoAr;
      setTimeout(olha, tempos.volta);
    });
    setTimeout(olha, tempos.volta);
  }
  function ligaQuisDizer(el) {
    const certo = el.getAttribute('data-ui-quis-dizer'), campo = el.getAttribute('data-campo') || 'q';
    el.classList.add('ui-quis-dizer');
    el.prepend(textos.quisDizer + ' ', cria('a', { href: comParametros({ [campo]: certo, pagina: null }), texto: certo }), '? ');
  }
  function ligaGaveta(b) {
    const corpo = $(b.getAttribute('data-ui-gaveta'));
    if (!corpo) return;
    const veu = cria('div', { class: 'ui-veu', hidden: true });
    corpo.classList.add('ui-gaveta');
    b.classList.add('ui-gaveta-botao');
    corpo.after(veu);
    corpo.id = corpo.id || novoId('gaveta');
    b.setAttribute('aria-controls', corpo.id);
    const poe = (sim) => { corpo.toggleAttribute('data-aberta', sim); veu.hidden = !sim; b.setAttribute('aria-expanded', String(sim)); if (sim) { const f = temFoco(corpo)[0]; if (f) f.focus({ preventScroll: true }); } };
    poe(false);
    b.addEventListener('click', () => { corpo.setAttribute('data-movimento', ''); poe(!corpo.hasAttribute('data-aberta')); });
    veu.addEventListener('click', () => { poe(false); b.focus(); });
    // o item que leva a outro ponto desta mesma página fecha a gaveta, para o conteúdo aparecer
    corpo.addEventListener('click', (e) => { const a = e.target.closest('a[href]'); if (a && corpo.hasAttribute('data-aberta') && !e.metaKey && !e.ctrlKey && !e.shiftKey && a.href.includes('#') && a.href.split('#')[0] === location.href.split('#')[0]) poe(false); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && corpo.hasAttribute('data-aberta')) { poe(false); b.focus(); } });
    corpo.addEventListener('focusout', (e) => { if (corpo.hasAttribute('data-aberta') && e.relatedTarget && !corpo.contains(e.relatedTarget) && e.relatedTarget !== b) poe(false); });
  }
  function poePular() {
    const conteudo = $('main') || $('[data-ui-conteudo]'), primeiro = $('a[href]');
    if (!conteudo || (primeiro && /^#./.test(primeiro.getAttribute('href')))) return;
    conteudo.id = conteudo.id || 'conteudo';
    if (!conteudo.hasAttribute('tabindex')) conteudo.tabIndex = -1;
    document.body.prepend(cria('a', { class: 'ui-pular', href: '#' + conteudo.id, texto: textos.pular }));
  }

  // A letra pequena demais sobe para o mínimo, e campo nenhum fica menor que o texto da página (53).
  function letraMinima(raiz) {
    const pequenas = new Set(), campos = new Set(), fora = 'script,style,noscript,template,sup,sub,svg,option,[data-ui-letra-livre],[data-ui-letra-livre] *,.ui-ouvinte,.ui-fora';
    const doCorpo = parseFloat(getComputedStyle(document.body).fontSize), minimoDoCampo = Math.max(LETRA_MINIMA, Math.min(16, doCorpo));
    const andador = document.createTreeWalker(raiz, NodeFilter.SHOW_TEXT);
    while (andador.nextNode()) {
      const no = andador.currentNode, pai = no.parentElement;
      if (!pai || pequenas.has(pai) || !no.data.trim() || pai.matches(fora)) continue;
      if (parseFloat(getComputedStyle(pai).fontSize) < LETRA_MINIMA - 0.01) pequenas.add(pai);
    }
    const lista = $$('input,select,textarea', raiz);
    if (raiz.matches && raiz.matches('input,select,textarea')) lista.push(raiz);
    lista.forEach((c) => { if (!/^(hidden|checkbox|radio|range|color|file)$/.test(c.type) && !c.matches(fora) && parseFloat(getComputedStyle(c).fontSize) < minimoDoCampo - 0.01) campos.add(c); });
    pequenas.forEach((e) => e.setAttribute('data-ui-letra', 'minima'));
    campos.forEach((e) => e.setAttribute('data-ui-letra', 'campo'));
  }

  // UI.conferir() lista o que ainda foge do padrão na página aberta. Serve para os testes de cada projeto (17, 18, 47 e 53).
  function conferir() {
    const achados = [], aponta = (regra, el, texto) => achados.push({ regra, texto, onde: el.outerHTML.slice(0, 120) });
    const vago = /^(enviar|ok|sim|nao|submit|clique aqui|confirmar)$/;
    $$('button,input[type="submit"],[role="button"]').forEach((b) => { const n = nomeDoBotao(b) || b.getAttribute('aria-label') || ''; if (!n && !b.hidden) aponta('botao-sem-nome', b, ''); else if (vago.test(normaliza(n))) aponta('botao-que-nao-diz-o-que-faz', b, n); });
    $$('input,select,textarea').forEach((c) => {
      if (/^(hidden|submit|button|reset|image)$/.test(c.type) || c.classList.contains('ui-fora') || !c.getClientRects().length || c.closest('.ui-coluna-escolha')) return;
      const l = Array.from(c.labels || []).find((x) => { const r = x.getBoundingClientRect(); return r.width > 2 && r.height > 2 && x.textContent.trim(); });
      if (!l && !c.closest('td')) aponta('campo-sem-nome-a-vista', c, c.name || '');
      if (!/checkbox|radio|range|color|file/.test(c.type) && parseFloat(getComputedStyle(c).fontSize) < LETRA_MINIMA) aponta('letra-pequena', c, getComputedStyle(c).fontSize);
    });
    $$('nav[aria-label="Trilha"] li:last-child a').forEach((a) => aponta('trilha-com-link-na-pagina-atual', a, a.textContent));
    return achados;
  }

  // ------------------------------------------------------------------------------------------------ liga tudo

  const PECAS = [
    ['form', ligaForma], ['input[type="password"]', ligaSenha], ['select', ligaEscolha], ['input[data-ui-rotulo],textarea[data-ui-rotulo],select[data-ui-rotulo]', ligaRotulo],
    ['form[data-ui-rascunho]', ligaRascunho], ['form[data-ui-protege]', ligaProtege], ['form[data-ui-filtros]', ligaFiltros], ['form[data-ui-login]', ligaEntrada],
    ['table[data-ui-tabela],ul[data-ui-tabela],ol[data-ui-tabela]', ligaTabela], ['[data-ui-paginas]', ligaPaginas], ['[data-ui-menu]', ligaMenu],
    ['dialog[data-ui-janela]', preparaJanela], ['[data-ui-aviso]', (el) => { if (!el.classList.contains('ui-faixa')) ligaAviso(el); }],
    ['[data-ui-carrega]', (el) => carrega(el, el.getAttribute('data-ui-carrega'), {})], ['[data-ui-andamento]', ligaAndamento],
    ['input[data-ui-sugere],input[data-ui-recentes]', ligaSugestao], ['[data-ui-destaca]', (el) => destaca(el, el.getAttribute('data-ui-destaca') || parametro('q') || '')],
    ['[data-ui-corta],[data-ui-dica]', ligaDica], ['[data-ui-etapas]', ligaEtapas], ['[data-ui-trilha]', ligaTrilha], ['[data-ui-quis-dizer]', ligaQuisDizer],
    ['[data-ui-volta]', ligaVolta], ['[data-ui-gaveta]', ligaGaveta], ['[data-ui-sessao]', ligaSessao], ['[data-ui-depende]', ligaDepende], ['form[data-ui-primeiro-campo]', ligaPrimeiroCampo]
  ];
  const ligados = new WeakMap();
  let paginaPronta = false;
  function liga(raiz) {
    PECAS.forEach(([seletor, funcao]) => {
      const els = $$(seletor, raiz);
      if (raiz.matches && raiz.matches(seletor)) els.unshift(raiz);
      els.forEach((el) => {
        const feitas = ligados.get(el) || new Set();
        if (feitas.has(funcao)) return;
        feitas.add(funcao);
        ligados.set(el, feitas);
        try { funcao(el); } catch (erro) { console.error('interface.js:', seletor, erro); }
      });
    });
    letraMinima(raiz === document ? document.body : raiz);
  }
  // O Safari pode ligar o pacote antes de o estilo da página chegar, e a letra é medida de novo quando tudo chegou.
  function medeLetraDeNovo() {
    $$('[data-ui-letra]').forEach((e) => e.removeAttribute('data-ui-letra'));
    letraMinima(document.body);
    $$('[data-ui-corta]').forEach((e) => e.uiMede && e.uiMede());
  }
  function comeca() {
    const u = usuario();
    if (u) {
      // outra pessoa entrou neste computador: o que era da anterior sai
      doAparelho.chaves().filter((k) => /^ui:[^:]+:(rascunho:|recentes$)/.test(k) && !k.startsWith('ui:' + u + ':')).forEach(doAparelho.tira);
      daAba.tira(SAIU);
      daAba.poe(ONDE, location.pathname + location.search + location.hash);
      const v = $('[data-ui-visto]');
      if (v) lembra({ texto: v.getAttribute('data-ui-visto'), endereco: location.pathname + location.search });
    }
    // o formulário tem de estar ligado, com os valores do servidor lidos, antes de o texto guardado voltar para ele
    $$('form').forEach((f) => { if (f.uiInicial) return; achaEscritos(f); f.uiInicial = valoresDe(f, true); });
    try { retomaEnvio(); } catch (erro) { console.error('interface.js:', erro); }
    liga(document);
    if (document.readyState !== 'complete') window.addEventListener('load', medeLetraDeNovo);
    poePular();
    // o passo que uma janela pôs no histórico sobra quando a página é aberta de novo com a janela fechada
    if (history.state && history.state.uiJanela) { voltaNossa = true; history.back(); }
    rolaAoLugar();
    if (semRede()) avisaRede();
    paginaPronta = true;
    const novas = new Set();
    let agendado = false;
    new MutationObserver((mudancas) => {
      mudancas.forEach((m) => m.addedNodes.forEach((n) => { if (n.nodeType === 1) novas.add(n); }));
      if (agendado || !novas.size) return;
      agendado = true;
      queueMicrotask(() => { agendado = false; const l = Array.from(novas); novas.clear(); l.forEach((n) => { if (n.isConnected && !n.closest('svg')) liga(n); }); });
    }).observe(document.body, { childList: true, subtree: true });
    document.documentElement.setAttribute('data-ui-ligado', '');
    document.dispatchEvent(new CustomEvent('ui:pronto'));
  }

  window.UI = { versao: '1.0.1', textos, tempos, liga, prende, solta, espera, chega, parte, aviso, faixa, pergunta, abre, fecha, carrega: (el, url, o) => carrega(typeof el === 'string' ? $(el) : el, url, o || {}),
    andamento: (el, o) => andamento(typeof el === 'string' ? $(el) : el, o), erroNo, tiraErro, normaliza, corrige, destaca, apagaDestaque, fala, conferir, oQueVolta, guardados, eliminaGuardado };

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', comeca); else comeca();
})();
