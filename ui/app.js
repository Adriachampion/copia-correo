'use strict';
const app = document.getElementById('app');
const $ = id => document.getElementById(id);
const esc = t => String(t ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const miles = n => (Number(n) || 0).toLocaleString('es-ES', {useGrouping: 'always'});
const plural = (n, uno, varios) => `${miles(n)} ${n === 1 ? uno : varios}`;
const tamano = b => b >= 1e9 ? (b / 1e9).toLocaleString('es-ES', {maximumFractionDigits: 1}) + ' GB' : Math.max(1, Math.round(b / 1e6)) + ' MB';
let api, datos = {buzones: [], destino: ''}, sondeo;

// quieto: un refresco solo, que no debe mover a quien está mirando
// para devolver el foco al mismo sitio al repintar
function senas(e) {
  if (!e || !app.contains(e)) return '';
  if (e.id) return '#' + CSS.escape(e.id);
  const d = [...e.attributes].filter(a => a.name.startsWith('data-') && a.name !== 'data-tip');
  return d.length ? e.localName + d.map(a => `[${a.name}="${CSS.escape(a.value)}"]`).join('') : '';
}

// La pastilla que se desliza bajo la opción elegida. Recuerda dónde estaba cada
// selector, para moverse aunque la pantalla se haya pintado de nuevo.
const dondeEstaba = new Map();
function deslizadores() {
  for (const grupo of document.querySelectorAll('.elige, .fichas')) {
    const clave = [...grupo.querySelectorAll('button')].map(b => b.textContent.replace(/[\d\s()]+/g, '')).join('|');
    const elegido = grupo.querySelector('button[aria-pressed=true]');
    let pastilla = grupo.querySelector(':scope > .deslizador');
    if (!elegido || !elegido.offsetWidth) { pastilla?.remove(); grupo.classList.remove('con-deslizador'); continue; }
    const sitio = [elegido.offsetLeft, elegido.offsetTop, elegido.offsetWidth, elegido.offsetHeight];
    const poner = ([x, y, w, h]) => Object.assign(pastilla.style, {transform: `translate(${x}px, ${y}px)`, width: w + 'px', height: h + 'px'});
    if (!pastilla) {
      pastilla = document.createElement('i');
      pastilla.className = 'deslizador';
      pastilla.setAttribute('aria-hidden', 'true');
      grupo.append(pastilla);
      poner(dondeEstaba.get(clave) || sitio);
      pastilla.offsetWidth; // que el punto de partida cuente antes de moverse
    }
    grupo.classList.add('con-deslizador');
    pastilla.classList.add('mueve');
    poner(sitio);
    dondeEstaba.set(clave, sitio);
  }
}
new MutationObserver(deslizadores).observe(document.getElementById('app'), {childList: true, subtree: true, attributes: true, attributeFilter: ['aria-pressed']});
addEventListener('resize', deslizadores);

function pinta(html, quieto, ancha) {
  const foco = senas(document.activeElement);
  const mismo = quieto || /\[data-(ver|tipo|tema)=|^#(agrupa|act-b)$/.test(foco);
  clearTimeout(sondeo);
  $('lado').inert = false; // solo se bloquea mientras hay un trabajo en pantalla
  $('tip').hidden = true;
  const arriba = quieto ? app.scrollTop : 0;
  document.body.classList.remove('en-visor');
  // al repintar lo que ya estaba a la vista, nada vuelve a «entrar»
  app.innerHTML = `<div class="pantalla${ancha ? ' ancha' : ''}${mismo ? ' quieta-p' : ''}">${html}</div>`;
  document.body.classList.toggle('con-pie', !!app.querySelector('.portada') || ['ajustes', 'ayuda'].includes(vuelta.vista));
  app.scrollTop = arriba;
  // «Volver» va en la línea del título, sin una franja propia
  const atras = app.querySelector('.pantalla > p:first-child > .volver');
  if (atras) {
    atras.parentElement.remove();
    let donde = app.querySelector('.v-barra, .cabeza, .titulo');
    const titular = !donde && app.querySelector('h1');
    if (titular) {
      donde = document.createElement('div');
      donde.className = 'con-volver';
      titular.replaceWith(donde);
      donde.append(titular);
    }
    (donde || app.firstElementChild).prepend(atras);
  }
  // con «Volver» es un paso de una sección: el título, donde en las secciones
  app.firstElementChild.classList.toggle('flujo', !!atras);
  ojos(app);
  const h = app.querySelector('h1');
  const antes = mismo && foco && app.querySelector(foco);
  if (antes) antes.focus({preventScroll: true});
  else if (h && !quieto) { h.tabIndex = -1; h.focus({preventScroll: true}); }
}

const OJO = '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/><path class="raya" d="M4 4l16 16"/></svg>';

// el único control para ver una contraseña, en todos los campos
function ojos(donde) {
  for (const campo of donde.querySelectorAll('input[type=password]')) {
    const caja = document.createElement('span'), boton = document.createElement('button');
    caja.className = 'clave';
    boton.type = 'button';
    boton.className = 'ojo';
    boton.innerHTML = OJO;
    const pon = ver => {
      campo.type = ver ? 'text' : 'password';
      boton.setAttribute('aria-pressed', ver);
      boton.setAttribute('aria-label', ver ? 'Ocultar la contraseña' : 'Mostrar la contraseña');
      boton.dataset.tip = boton.getAttribute('aria-label');
    };
    boton.onclick = () => pon(campo.type === 'password');
    pon(false);
    campo.replaceWith(caja);
    caja.append(campo, boton);
  }
}

// correos de grandes proveedores: nunca están en Dinahosting
const PUBLICOS = /^(gmail|googlemail|outlook|hotmail|live|msn|yahoo|ymail|icloud|me|mac|aol|gmx|proton|protonmail|telefonica|movistar|orange|ono|vodafone|terra)\./;

// en Dinahosting el servidor lleva el dominio con guiones en vez de puntos
function sugerir(boton, correo) {
  const dominio = (correo.trim().toLowerCase().split('@')[1] || '');
  const vale = /^[a-z0-9-]+(\.[a-z0-9-]+)+$/.test(dominio) && !PUBLICOS.test(dominio);
  boton.hidden = !vale;
  boton.dataset.servidor = vale ? dominio.replace(/\./g, '-') + '.correoseguro.dinaserver.com' : '';
  boton.textContent = vale ? 'Usar ' + boton.dataset.servidor : '';
  boton.parentElement.hidden = !vale;
}

/* Los datos del servidor, igual en todas las pantallas que conectan: un desplegable
   cerrado, porque casi nunca hacen falta, y siempre disponible. */
function bloqueServidor({usuario = false, ayuda = 'Automático', valor = '', titulo = 'Servidor de correo', sugiere = false} = {}) {
  return `<p class="pie"><button type="button" class="liga" id="abrir" aria-expanded="false" aria-controls="avanzado">Poner los datos del servidor a mano</button></p>
    <div id="avanzado" hidden>
      <label class="campo">${titulo}<input type="text" id="servidor" value="${esc(valor)}" placeholder="${ayuda}" spellcheck="false"></label>
      ${sugiere ? '<p class="pie sugerencia" hidden><button type="button" class="enlace" id="sugerido" hidden></button></p>' : ''}
      <label class="campo">Puerto (993; 143 usa STARTTLS)<input type="text" inputmode="numeric" id="puerto" value="993"></label>
      ${usuario ? '<label class="campo">Usuario, si no es el correo<input type="text" id="usuario" placeholder="Igual que el correo" spellcheck="false"></label>' : ''}
    </div>`;
}

function verServidor(ver) {
  $('avanzado').hidden = !ver;
  $('abrir').setAttribute('aria-expanded', ver);
  if (ver) $('avanzado').scrollIntoView({block: 'nearest'});
}

// con dos cuentas de la misma dirección, el servidor es lo único que las distingue
function nombreCuenta(b) {
  return datos.buzones.filter(x => x.correo === b.correo).length > 1 ? `${b.correo} · ${b.proveedor || b.servidor}` : b.correo;
}

function fecha(iso) {
  if (!iso) return 'Nunca';
  const d = new Date(iso), hoy = new Date(), ayer = new Date(Date.now() - 864e5);
  const hora = d.toLocaleTimeString('es-ES', {hour: '2-digit', minute: '2-digit'});
  if (d.toDateString() === hoy.toDateString()) return 'Hoy ' + hora;
  if (d.toDateString() === ayer.toDateString()) return 'Ayer ' + hora;
  return d.toLocaleDateString('es-ES', {day: 'numeric', month: 'short', year: d.getFullYear() === hoy.getFullYear() ? undefined : 'numeric'});
}

const cuando = b => ({dia: `Cada día, ${b.hora}`, semana: `Lunes, ${b.hora}`, mes: `Día 1, ${b.hora}`}[b.repetir] || 'A mano');

// boton: el que confirma; no: el otro, o '' si solo se informa
function preguntar(titulo, texto, boton, conClave, no = 'Volver') {
  const d = $('dlg-pregunta');
  $('t-pregunta').textContent = titulo;
  $('p-pregunta').textContent = texto;
  $('si-pregunta').textContent = boton;
  $('c-pregunta').hidden = !conClave;
  $('no-pregunta').textContent = no;
  $('no-pregunta').hidden = !no;
  $('i-pregunta').value = '';
  $('i-pregunta').required = !!conClave;
  if ($('i-pregunta').type === 'text') $('i-pregunta').nextElementSibling.click();
  d.returnValue = 'no';
  d.showModal();
  if (!conClave && no) $('no-pregunta').focus(); // Intro no debe borrar ni parar nada
  return new Promise(res => d.addEventListener('close', () =>
    res(d.returnValue === 'si' ? (conClave ? $('i-pregunta').value : true) : null), {once: true}));
}

function error(donde, texto, campo) {
  donde.textContent = texto;
  donde.hidden = false;
  app.querySelectorAll('[aria-invalid]').forEach(e => e.removeAttribute('aria-invalid'));
  const c = campo && $(campo);
  if (c) { c.setAttribute('aria-invalid', 'true'); c.focus(); }
  donde.scrollIntoView({block: 'nearest'});
}

const quien = (correo, id) => `<p class="quien"${id ? ` id="${id}"` : ''}>${esc(correo)}</p>`;
function agendaTexto(r) {
  const partes = [];
  if (r.contactos != null) partes.push(plural(r.contactos, 'contacto', 'contactos'));
  if (r.calendarios != null) partes.push(plural(r.calendarios, 'cita', 'citas'));
  return partes.join(' y ');
}
const VOLVER = '<p><button class="icono volver" data-tip="Volver" aria-label="Volver" data-accion="volver"><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M19 12H5M11 6l-6 6 6 6"/></svg></button></p>';

// «Volver» a una sección concreta
const atrasA = (vista, nombre = 'Volver') => VOLVER.replace('data-accion="volver"', `data-accion="${vista}"`).replace(/Volver/g, nombre);

/* ---- Alta ---- */
const opcionesRepetir = v => [['no', 'No repetir'], ['dia', 'Cada día'], ['semana', 'Cada semana (lunes)'], ['mes', 'Cada mes (día 1)']]
  .map(([k, t]) => `<option value="${k}" ${k === v ? 'selected' : ''}>${t}</option>`).join('');

// lo escrito no se pierde por salir de la pantalla; la contraseña no se guarda
let borrador = {};
const DEL_BORRADOR = ['correo', 'destino', 'repetir', 'hora', 'servidor', 'puerto', 'usuario'];

let antesDeNuevo = '';
function nuevo() {
  seccion('nuevo');
  if (vuelta.vista !== 'nuevo') antesDeNuevo = ['buzones', 'inicio'].includes(vuelta.vista) ? vuelta.vista : '';
  vuelta = {vista: 'nuevo'};
  pinta(`${antesDeNuevo && datos.buzones.length ? atrasA(antesDeNuevo) : ''}${titulo('¿Qué buzón <em>copiamos</em>?', '', 'Escribe tu dirección y contraseña para hacer la primera copia.')}
    <form class="tarjeta" id="alta" novalidate>
      <label class="campo">Correo<input type="email" id="correo" placeholder="nombre@tuempresa.com" autocomplete="off" spellcheck="false"></label>
      <label class="campo">Contraseña<input type="password" id="clave" autocomplete="off"><small class="quieta">La misma con la que entras a tu correo.</small></label>
      <div class="nota" id="google" hidden><b>Es una cuenta de Google.</b> No uses tu contraseña de siempre:
        <ol><li>Activa la verificación en dos pasos.</li><li>Crea una «contraseña de aplicación».</li><li>Pégala aquí debajo.</li></ol>
        <button type="button" class="enlace" data-enlace="https://support.google.com/accounts/answer/185833?hl=es">Ver cómo se hace</button></div>
      <p class="nota" id="microsoft" hidden><b>Es una cuenta de Microsoft</b> (Outlook, Hotmail, Microsoft 365). Todavía no podemos copiarla. Escríbenos a hola@thebits.net y te ayudamos.</p>
      <label class="campo">Guardar la copia en<span class="pegado"><input type="text" id="destino" value="${esc(datos.destino)}" readonly><button type="button" class="btn claro" id="cambiar">Cambiar</button></span></label>
      <p class="quieta" id="aviso-nas" hidden>¿Van a consultar esta copia otras personas? Guárdala en una carpeta compartida (NAS).</p>
      <p class="nota" id="nube" hidden><b>Esa carpeta se sube a OneDrive.</b> Tu correo se subiría a internet, sin protección. Si no quieres, pulsa «Cambiar».</p>
      <label class="check"><input type="checkbox" id="recordar" checked> Recordar la contraseña en este ordenador</label>
      <label class="campo">Repetir la copia sola<select id="repetir">${opcionesRepetir('no')}</select></label>
      <label class="campo" id="c-hora">A las<input type="time" id="hora" value="09:00"></label>
      <p class="quieta">Se copian tus carpetas, correos y adjuntos, y los contactos y calendarios si tu servidor los ofrece.</p>
      <p class="error" id="fallo" role="alert" hidden></p>
      <button class="btn naranja ancho" id="crear">Crear copia</button>
      <p class="quieta" id="espera" role="status" hidden>Puede tardar unos minutos. No cierres la ventana.</p>
      ${bloqueServidor({usuario: true, sugiere: true})}
    </form>
    <div class="opciones-v">${opcion('data-accion="varias"', 'varias', '¿Tienes varias cuentas?', 'Añádelas y cópialas todas de una vez.')}</div>`);
  for (const k of DEL_BORRADOR) if (borrador[k] !== undefined) $(k).value = borrador[k];
  if (borrador.recordar === false) $('recordar').checked = false;
  $('alta').addEventListener('input', () => {
    for (const k of DEL_BORRADOR) borrador[k] = $(k).value;
    borrador.recordar = $('recordar').checked;
  });
  $('abrir').onclick = () => verServidor($('avanzado').hidden);
  $('correo').oninput = () => sugerir($('sugerido'), $('correo').value);
  sugerir($('sugerido'), $('correo').value);
  $('sugerido').onclick = () => { $('servidor').value = borrador.servidor = $('sugerido').dataset.servidor; $('servidor').oninput(); };
  const hora = () => $('c-hora').hidden = $('repetir').value === 'no';
  $('repetir').onchange = hora; hora();
  const nube = async () => {
    const ruta = $('destino').value, si = await api.en_la_nube(ruta), red = await api.en_red(ruta);
    if ($('nube')) $('nube').hidden = !si;
    if ($('aviso-nas')) $('aviso-nas').hidden = si || red;
  };
  nube();
  $('cambiar').onclick = async () => { const c = await api.elegir_carpeta($('destino').value); if (c) { $('destino').value = borrador.destino = c; nube(); } };
  let enviando = false;
  const microsoft = () => $('crear').disabled = enviando || (!$('microsoft').hidden && !$('servidor').value.trim());
  let porDominio = '';
  const avisos = () => {
    const a_mano = $('servidor').value.trim().toLowerCase();
    $('google').hidden = porDominio !== 'google' || !['', 'imap.gmail.com', 'imap.googlemail.com'].includes(a_mano);
    $('microsoft').hidden = porDominio !== 'microsoft' || !!a_mano;
    microsoft();
  };
  $('servidor').oninput = avisos;
  let pedido = 0;
  $('correo').onchange = async () => {
    const n = ++pedido, tipo = await api.detectar($('correo').value.trim());
    if (n !== pedido || !$('google')) return;
    porDominio = tipo;
    avisos();
  };
  $('alta').onsubmit = async e => {
    e.preventDefault();
    const boton = $('crear');
    if (boton.disabled) return;
    enviando = boton.disabled = true; boton.textContent = 'Entrando en tu correo…'; $('fallo').hidden = true;
    $('lado').inert = true; $('espera').hidden = false;
    const otras = app.querySelector('[data-accion="varias"]');
    otras.disabled = true;
    const envio = {correo: $('correo').value, clave: $('clave').value, destino: $('destino').value,
      recordar: $('recordar').checked, repetir: $('repetir').value, hora: $('hora').value,
      servidor: $('servidor').value, puerto: $('puerto').value, usuario: $('usuario').value};
    const r = await api.alta(envio);
    if (!boton.isConnected) return;
    if (r.id) {
      borrador = {destino: borrador.destino}; // el siguiente buzón, a la misma carpeta
      if (r.aviso) await preguntar('No se ha podido programar', r.aviso + ' La copia se hace ahora igualmente.', 'Entendido', false, '');
      await copiar(r.id); return;
    }
    enviando = boton.disabled = false; boton.textContent = 'Crear copia';
    $('lado').inert = false; $('espera').hidden = true; otras.disabled = false;
    if (r.avanzado) verServidor(true);
    error($('fallo'), r.error, r.campo);
  };
  $('correo').focus();
  if ($('correo').value) $('correo').onchange();
  nube();
}

/* ---- Varias cuentas a la vez ---- */
let cuentas = '';
function varias(restaurando) {
  let carpeta = '';
  seccion(restaurando ? 'recuperar' : 'nuevo');
  pinta(`${VOLVER}<h1>${restaurando ? 'Restaurar varias <em>cuentas</em>' : 'Varias <em>cuentas</em>'}</h1>
    <form class="tarjeta" id="varias" novalidate autocomplete="off">
      ${restaurando ? `<div class="campo">Carpeta con las copias<div class="fila"><button type="button" class="btn claro" id="elegir">Elegir carpeta</button></div><small class="quieta" id="elegida">La que tiene dentro una carpeta por dirección.</small></div>` : ''}
      <label class="campo">${restaurando ? 'Cuentas y contraseñas (vacío: todas, con las guardadas)' : 'Una cuenta por línea: correo y contraseña'}
        <textarea id="lista" class="secreta" rows="5" spellcheck="false" placeholder="ana@tuempresa.com  su-contraseña"></textarea></label>
      <label class="check"><input type="checkbox" id="ver"> Ver las contraseñas</label>
      ${restaurando ? `<label class="campo">Qué restaurar<select id="que"><option value="todo">Todo lo guardado</option><option value="ultima">Lo que había en la última copia</option></select></label>
        ${bloqueServidor({titulo: 'Servidor nuevo, solo si cambias de proveedor', ayuda: 'El de cada cuenta'})}`
    : `<label class="campo">Guardar las copias en<span class="pegado"><input type="text" id="destino" value="${esc(datos.destino)}" readonly><button type="button" class="btn claro" id="cambiar">Cambiar</button></span></label>
        <label class="campo">Repetir la copia<select id="repetir">${opcionesRepetir('no')}</select></label>
        <label class="campo" id="c-hora">A las<input type="time" id="hora" value="13:00"></label>
        ${bloqueServidor({titulo: 'Servidor de correo, el mismo para todas'})}
        <p class="quieta">Las contraseñas se guardan en el Administrador de credenciales de Windows, no en un archivo.</p>`}
      <p class="error" id="fallo" role="alert" hidden></p>
      <button class="btn naranja ancho" id="empezar">${restaurando ? 'Restaurar' : 'Añadir y copiar'}</button>
    </form>`);
  $('lista').value = cuentas;
  $('lista').oninput = () => { cuentas = $('lista').value; };
  $('ver').onchange = () => $('lista').classList.toggle('secreta', !$('ver').checked);
  $('abrir').onclick = () => verServidor($('avanzado').hidden);
  if (!restaurando) {
    const hora = () => { $('c-hora').hidden = $('repetir').value === 'no'; };
    $('repetir').onchange = hora; hora();
    $('cambiar').onclick = async () => { const c = await api.elegir_carpeta($('destino').value); if (c) $('destino').value = c; };
  }
  if (restaurando) $('elegir').onclick = async () => {
    const elegida = await api.elegir_carpeta(datos.destino);
    if (elegida) { carpeta = elegida; $('elegida').textContent = elegida; }
  };
  $('varias').onsubmit = async e => {
    e.preventDefault();
    if (restaurando) {
      const n = $('lista').value.split('\n').filter(l => l.trim()).length;
      if (n && !await preguntar('¿Subir el correo?', `Se subirá a ${plural(n, 'cuenta', 'cuentas')}${$('servidor').value.trim() ? ` en ${$('servidor').value.trim()}` : ''}. No se borra ni se duplica lo que ya esté.`, 'Restaurar')) return;
    }
    $('empezar').disabled = true;
    const r = restaurando
      ? await api.restaurar_varias({carpeta, lista: $('lista').value, servidor: $('servidor').value, puerto: $('puerto').value, que: $('que').value})
      : await api.alta_varias({lista: $('lista').value, repetir: $('repetir').value, hora: $('hora').value,
        destino: $('destino').value, servidor: $('servidor').value, puerto: $('puerto').value});
    if (r.error) { $('empezar').disabled = false; return error($('fallo'), r.error); }
    $('lista').value = cuentas = '';
    trabajo();
  };
}

/* ---- La cola, abajo a la derecha ---- */
// mientras se copia o se revisa se puede seguir usando el programa
const SIN_BLOQUEO = ['copia', 'todos', 'comprobacion'];
const HACIENDO = {copia: 'Copiando', todos: 'Copiando', comprobacion: 'Revisando', restauracion: 'Restaurando', restaurar_varias: 'Restaurando',
  liberar: 'Liberando espacio', importar: 'Importando', archivo: 'Archivando', segunda: 'Segunda copia', comparar: 'Comparando', mover: 'Moviendo'};
let sondeoCola, enPantalla = 0, colaPintada = '';

// lo que se pide mientras hay otra cosa en marcha se pone a la cola
const arranca = r => {
  if (!r.encolado) return trabajo();
  $('cola').classList.remove('plegada');
  $('cola-cabeza').setAttribute('aria-expanded', 'true');
  return vigilaCola();
};

async function vigilaCola() {
  clearTimeout(sondeoCola);
  if (!api.cola) return;
  const c = await api.cola();
  if (!c || !c.esperan) return;
  pintaCola(c);
  if (c.actual || c.esperan.length) sondeoCola = setTimeout(vigilaCola, 500);
}

function pintaCola({actual, esperan, hechos}) {
  // lo que bloquea la ventana ya se está viendo entero
  const aLaVista = actual && (!SIN_BLOQUEO.includes(actual.tipo) || actual.n === enPantalla && $('relleno'));
  const hay = esperan.length || hechos.length || (actual && !aLaVista);
  $('cola').hidden = !hay;
  document.body.classList.toggle('con-cola', !!hay);
  if (!hay) { colaPintada = ''; return; }
  const quien_ = t => t.correo || plural(t.cuantos || (t.ids || []).length, 'buzón', 'buzones');
  const firma = JSON.stringify([actual && actual.n, esperan.map(e => e.n), hechos.map(h => h.n)]);
  if (firma !== colaPintada) {
    colaPintada = firma;
    const titulo = actual ? `${HACIENDO[actual.tipo] || 'Trabajando'}${esperan.length ? ` · ${esperan.length} en espera` : ''}` : 'Terminado';
    $('cola-titulo').textContent = titulo;
    $('cola-lista').innerHTML = hechos.map(h => `<li class="${h.estado === 'bien' ? 'bien' : 'mal'}"><i aria-hidden="true">${h.estado === 'bien' ? '✓' : '!'}</i>
        <div><b>${esc(h.correo || 'Varios buzones')}</b><small>${h.estado === 'bien' ? 'Terminado' : h.estado === 'cancelada' ? 'Parado' : 'Hay algo que revisar'}</small></div>
        ${h.id ? `<button type="button" class="enlace" data-ficha="${h.id}">Ver</button>` : ''}</li>`).join('')
      + (actual ? `<li class="ahora"><i aria-hidden="true">›</i><div><button type="button" class="enlace" data-cola="ver" id="cola-quien"></button><small id="cola-paso"></small><span class="avance"><span id="cola-avance"></span></span></div>
        <button type="button" class="quita" data-cola="parar" aria-label="Parar" data-tip="Parar">×</button></li>` : '')
      + esperan.map(e => `<li><i aria-hidden="true">…</i><div><b>${esc(quien_(e))}</b><small>${e.tipo === 'comprobacion' ? 'Revisión en espera' : 'Copia en espera'}</small></div>
        <button type="button" class="quita" data-cola-quita="${e.n}" aria-label="Quitar de la cola" data-tip="Quitar de la cola">×</button></li>`).join('')
      + (hechos.length ? '<li class="pie-cola"><button type="button" class="enlace" data-cola="limpiar">Quitar lo terminado</button></li>' : '');
  }
  if (actual) {
    $('cola-quien').textContent = quien_(actual);
    $('cola-paso').textContent = actual.total ? actual.hechos >= actual.total ? 'Comprobando que está todo…' : `${miles(actual.hechos)} de ${miles(actual.total)}` : 'Preparando…';
    $('cola-avance').style.width = actual.total ? Math.min(100, actual.hechos / actual.total * 100) + '%' : '4%';
  }
}

$('cola').addEventListener('click', async e => {
  const b = e.target.closest('button');
  if (!b) return;
  if (b.id === 'cola-cabeza') return b.setAttribute('aria-expanded', !$('cola').classList.toggle('plegada'));
  if (b.dataset.cola === 'ver') { await trabajo(); }
  else if (b.dataset.cola === 'parar') { if (await preguntar('¿Paramos?', 'Lo ya hecho se conserva. Lo que espera en la cola sigue.', 'Parar', false, 'Seguir')) await api.cancelar(); }
  else if (b.dataset.cola === 'limpiar') await api.olvidar_hechos();
  else if (b.dataset.colaQuita) await api.quitar_cola(Number(b.dataset.colaQuita));
  else return;
  colaPintada = '';
  vigilaCola();
});

/* ---- Trabajo en marcha ---- */
async function copiar(id) {
  let r = await api.copiar(id);
  if (r.falta_clave) {
    const b = (await api.inicio()).buzones.find(x => x.id === id);
    const clave = await preguntar('Contraseña', `Escribe la de ${b.correo}.`, 'Copiar', true);
    if (!clave) return ficha(id);
    r = await api.copiar(id, clave);
  }
  if (r.error) { await ficha(id); const e = $('e-' + id); if (e) error(e, r.error); return; }
  if (r.encolado) await ficha(id, 'Puesto en la cola: empezará cuando acabe lo que está en marcha.');
  arranca(r);
}

async function trabajo() {
  const t0 = await api.estado_trabajo();
  if (t0.tipo === 'liberar') return trabajoLiberar(t0);
  if (t0.tipo === 'importar') return trabajoImportar(t0);
  const varias = t0.tipo === 'restaurar_varias', todos = t0.tipo === 'todos', copia = todos || t0.tipo === 'copia' || t0.tipo === 'archivo', repaso = t0.tipo === 'comprobacion';
  const otro = {segunda: 'Haciendo la <em>segunda copia</em>', comparar: '<em>Comparando</em> los dos servidores', archivo: 'La copia <em>final</em>', mover: '<em>Moviendo</em> la copia'}[t0.tipo];
  pinta(`<h1>${otro || (repaso ? 'Comprobando tu <em>copia</em>' : copia ? 'Copiando tu <em>correo</em>' : 'Restaurando tu <em>correo</em>')}</h1>
    ${quien(t0.correo, 'quien')}
    <div class="firma" aria-hidden="true"><div class="liquido libera" id="relleno"></div></div>
    <p class="cifra"><span id="hechos">0</span> <small id="total"></small></p>
    <p class="haciendo" id="haciendo" aria-live="polite">Preparando…</p>
    <div class="fila centro"><button class="btn claro" id="parar">${repaso ? 'Parar' : 'Cancelar'}</button></div>
    <p class="quieta">${t0.tipo === 'mover' ? 'La original no se quita hasta comprobar que la nueva está entera.' : t0.tipo === 'segunda' || t0.tipo === 'comparar' ? 'Solo se lee: el correo no se toca.' : repaso ? 'Se lee cada archivo guardado. No hace falta internet.' : copia ? 'Si cancelas, la próxima vez sigue donde se quedó.' : 'Si cancelas, lo ya subido se queda y no se repetirá.'}</p>`);
  const libre = SIN_BLOQUEO.includes(t0.tipo);
  $('lado').inert = !libre;
  enPantalla = t0.n || 0;
  if (libre) $('parar').insertAdjacentHTML('afterend', '<button class="btn claro" data-accion="volver">Seguir usando el programa</button>');
  vigilaCola();
  $('parar').onclick = async () => {
    if (await preguntar('¿Paramos?', t0.tipo === 'mover' ? 'La copia que se está moviendo se queda donde estaba.' : repaso ? 'No se sabrá si la copia está bien.' : copia ? 'La copia quedará incompleta.' : 'La restauración quedará a medias.', 'Parar', false, 'Seguir')) {
      await api.cancelar();
      if ($('parar')) { $('parar').disabled = true; $('parar').textContent = 'Parando…'; }
    }
  };
  const mira = async () => {
    const t = await api.estado_trabajo(t0.n);
    if (!$('relleno') || enPantalla !== (t0.n || 0)) return;
    if (!t.activo) { $('lado').inert = false; if ($('dlg-pregunta').open) $('dlg-pregunta').close('no'); if (t.n && api.olvidar_hechos) api.olvidar_hechos(t.n); return t.tipo === 'segunda' || t.tipo === 'mover' ? resultadoTodos(t) : t.tipo === 'archivo' ? resultadoArchivo(t) : t.tipo === 'comparar' ? (resultadoComparar = t.resultado.comparados || [], migracion()) : todos || varias ? resultadoTodos(t) : repaso ? resultadoRepaso(t) : copia ? resultadoCopia(t) : resultadoRestauracion(t); }
    $('relleno').style.height = altura(t.total ? t.hechos / t.total : 0.001);
    if (todos || varias || otro) $('quien').textContent = t.correo;
    $('hechos').textContent = miles(t.hechos);
    $('total').textContent = t.total ? 'de ' + miles(t.total) : '';
    const nombre = (t.carpeta || '').replace(/^INBOX$/i, 'Entrada').replace(/^INBOX[./]/i, '');
    const texto = t.tipo === 'mover' ? 'Copiando y comparando archivos…' : t.segunda ? 'Actualizando la segunda copia…' : t.tipo === 'comparar' ? 'Contando correos…' : t.comprobando || (t.total && t.hechos >= t.total) ? 'Comprobando que está todo…' : nombre ? `${copia ? 'Guardando' : 'Restaurando'} ${nombre}` : 'Preparando…';
    if ($('haciendo').textContent !== texto) $('haciendo').textContent = texto;
    sondeo = setTimeout(mira, 300);
  };
  mira();
}

function trabajoImportar(t0) {
  pinta(`<h1>Importando tu <em>correo</em></h1>${quien(t0.correo)}
    <p class="cifra" id="hechos">0</p><p class="haciendo" id="haciendo" aria-live="polite">Leyendo el archivo…</p>
    <div class="fila centro"><button class="btn claro" id="parar">Cancelar</button></div>
    <p class="quieta">Solo se lee: el original no se toca.</p>`);
  $('lado').inert = true;
  $('parar').onclick = async () => { await api.cancelar(); if ($('parar')) { $('parar').disabled = true; $('parar').textContent = 'Parando…'; } };
  const mira = async () => {
    const t = await api.estado_trabajo();
    if (!$('parar')) return;
    if (!t.activo) { $('lado').inert = false; return resultadoImportar(t); }
    $('hechos').textContent = miles(t.hechos);
    if (t.carpeta) $('haciendo').textContent = t.carpeta.replace(/^INBOX$/i, 'Entrada');
    sondeo = setTimeout(mira, 300);
  };
  mira();
}

const lista = v => v.slice(0, 6).map(p => `<p>${p}</p>`).join('') + (v.length > 6 ? `<p>Y ${v.length - 6} más.</p>` : '');

async function resultadoCopia(t) {
  const r = t.resultado;
  datos = await api.inicio();
  const b = datos.buzones.find(x => x.id === t.id);
  if (r.estado === 'bien') {
    pinta(`<h1>Copia completa y <em>comprobada</em></h1>
      ${quien(t.correo)}
      <div class="firma hecha" aria-hidden="true"></div>
      <div class="tres"><div><b>${miles(r.correos)}</b>correos comprobados</div><div><b>${tamano(r.bytes)}</b>en tu ordenador</div><div><b>${esc(b ? cuando(b) : 'A mano')}</b>cuándo se copia</div></div>
      <p class="sub">${agendaTexto(r) ? `También ${agendaTexto(r)}.` : 'Este servidor no ofrece contactos ni calendarios: solo se ha copiado el correo.'}</p>
      <div class="fila centro"><button class="btn naranja" data-ficha="${t.id}">Ver el buzón</button><button class="btn claro" data-accion="buscar" data-id="${t.id}">Ver los correos</button><button class="btn claro" data-accion="nuevo">Añadir otro buzón</button></div>
      <div class="otras"><button type="button" class="enlace" data-accion="abrir" data-id="${t.id}">Abrir carpeta</button> <button type="button" class="enlace" data-accion="inicio">Ir a Inicio</button></div>
      <p class="error" hidden id="e-${t.id}" role="alert"></p>
      ${r.perdidos ? `<p class="nota" style="margin-top:12px">${plural(r.perdidos, 'correo antiguo estaba dañado', 'correos antiguos estaban dañados')} y ya no está en el servidor: no se puede recuperar.</p>` : ''}
      <p class="quieta" style="overflow-wrap:anywhere">La copia no va cifrada: cuida quién usa este ordenador.</p>`);
    return;
  }
  const titulo = r.estado === 'cancelada' ? 'Copia <em>a medias</em>'
    : r.faltan === 1 ? 'Falta <em>1</em> correo' : r.faltan > 0 ? `Faltan <em>${miles(r.faltan)}</em> correos` : 'No se ha podido <em>copiar</em>';
  pinta(`<h1>${titulo}</h1>${quien(t.correo)}
    <div class="tarjeta buzon"><div class="marco mal" aria-hidden="true"></div><div>
      ${lista(r.problemas.map(p => `<b>${esc(p)}</b>`))}
      <p style="margin:6px 0 14px">${r.correos ? `${plural(r.correos, 'correo guardado', 'correos guardados')}. ` : ''}Al volver a intentarlo solo se descarga lo que falta.</p>
      <div class="fila"><button class="btn naranja" data-accion="copiar" data-id="${t.id}">Volver a intentar</button>
      <button class="btn claro" data-ficha="${t.id}">${r.clave_mal ? 'Cambiar contraseña' : 'Ver el buzón'}</button>
      <button class="btn claro" data-accion="inicio">Más tarde</button></div>
    </div></div>`);
}

async function resultadoTodos(t) {
  datos = await api.inicio();
  const r = t.resultado, vuelta = t.tipo === 'restaurar_varias', segunda_ = t.tipo === 'segunda', mover_ = t.tipo === 'mover';
  const arreglar = correo => {
    const b = datos.buzones.find(x => x.correo === correo);
    return b ? `<br><button type="button" class="btn claro mini" data-ficha="${b.id}">Arreglar</button>` : '';
  };
  pinta(`<h1>${r.estado === 'bien' ? mover_ ? 'Copias <em>movidas</em>' : segunda_ ? 'Segunda copia <em>al día</em>' : `Todos <em>${vuelta ? 'restaurados' : 'copiados'}</em>` : r.estado === 'cancelada' ? `${vuelta ? 'Restauración' : 'Copia'} <em>parada</em>` : 'Hay algo que <em>revisar</em>'}</h1>
    <div class="tarjeta">${(r.buzones || []).map(b => `<p><b>${esc(b.correo)}</b><br>${b.estado === 'bien' ? (mover_ ? 'Movida.' : segunda_ ? 'Al día.' : vuelta ? plural(b.correos, 'correo restaurado', 'correos restaurados') : plural(b.correos, 'correo comprobado', 'correos comprobados')) : esc(b.problema || 'Se quedó a medias.') + arreglar(b.correo)}</p>`).join('')}
    ${(r.sin_clave || []).map(c => `<p><b>${esc(c)}</b><br>Sin copiar: falta su contraseña.${arreglar(c)}</p>`).join('')}
    ${(r.problemas || []).map(p => `<p>${esc(p)}</p>`).join('')}</div>
    <div class="fila centro">${!segunda_ && preferencias.migracion && preferencias.migracion.paso ? '<button class="btn naranja" data-accion="migracion">Seguir con el cambio</button>' : ''}<button class="btn naranja" data-accion="buzones">Ver los buzones</button><button class="btn claro" data-accion="inicio">Ir a Inicio</button></div>`);
}

function resultadoRepaso(t) {
  const r = t.resultado, bien = r.estado === 'bien';
  pinta(`<h1>${bien ? 'Tu copia está <em>bien</em>' : r.estado === 'cancelada' ? 'Comprobación <em>parada</em>' : 'La copia tiene <em>problemas</em>'}</h1>
    ${quien(t.correo)}
    ${bien ? '<div class="firma hecha" aria-hidden="true"></div>' : ''}
    ${r.correos ? `<p class="sub">${plural(r.correos, 'correo leído', 'correos leídos')}</p>` : ''}
    ${r.problemas.length ? `<div class="tarjeta">${lista(r.problemas.map(esc))}<p>Pulsa «Volver a copiar»: copia lo que siga en el servidor.</p></div>` : ''}
    <div class="fila centro">${r.problemas.length ? `<button class="btn naranja" data-accion="copiar" data-id="${t.id}">Volver a copiar</button>` : ''}
    <button class="btn ${r.problemas.length ? 'claro' : ''}" data-ficha="${t.id}">Volver al buzón</button></div>`);
}

function resultadoRestauracion(t) {
  const suyo = datos.buzones.find(b => b.correo === t.correo);
  const r = t.resultado, bien = r.estado === 'bien', nada = bien && !r.subidos;
  pinta(`<h1>${nada ? 'No faltaba <em>nada</em>' : bien ? 'Tu correo ha <em>vuelto</em>' : r.estado === 'cancelada' ? 'Restauración <em>parada</em>' : 'No se ha podido <em>restaurar todo</em>'}</h1>
    ${quien(t.correo)}
    ${bien ? '<div class="firma hecha" aria-hidden="true"></div>' : ''}
    ${nada ? `<p class="sub">Todo lo de la copia ya está en el buzón. Para algo que borraste hace tiempo, pulsa «Restaurar» y elige «Todo lo guardado».</p>` : ''}
    ${r.subidos === undefined ? '' : `<div class="tres"><div><b>${miles(r.subidos)}</b>restaurados</div><div><b>${miles(r.omitidos)}</b>ya estaban</div><div><b>${miles(r.fallos)}</b>fallos</div></div>`}
    ${agendaTexto(r) ? `<p class="sub">También ${agendaTexto(r)}.</p>` : ''}
    ${(r.problemas || []).length ? `<div class="tarjeta">${lista(r.problemas.map(esc))}<p>Puedes repetirlo: no se duplica nada.</p></div>` : ''}
    <div class="fila centro">${bien ? '' : '<button class="btn naranja" data-accion="reintentar">Volver a intentar</button>'}
    ${suyo ? `<button class="btn ${bien ? '' : 'claro'}" data-ficha="${suyo.id}">Ver el buzón</button>` : ''}
    ${bien ? '<button class="btn claro" data-accion="restaurar">Restaurar otra cosa</button>' : ''}<button class="btn claro" data-accion="inicio">Ir a Inicio</button></div>`);
}

/* ---- Restaurar ---- */
let intento = null; // lo último que se pidió, para repetirlo sin rellenar nada
async function restaurar(id, previo) {
  datos = await api.inicio();
  seccion('recuperar');
  const e = previo || {origen: id || (datos.buzones[0] || {}).id || '', correo: '', clave: '', que: 'ultima', servidor: '', otra: null};
  if (!previo) e.correo = (datos.buzones.find(b => b.id === e.origen) || {}).correo || '';
  let otraClave = !!e.otraClave;
  // la contraseña guardada solo sirve para su propio servidor
  const conocido = () => datos.buzones.find(b => b.correo === $('correo').value.trim().toLowerCase() && b.tiene_clave
    && ['', b.servidor].includes($('servidor').value.trim()));
  const guardado = () => !otraClave && conocido();
  pinta(`${VOLVER}<h1>Restaura tu <em>correo</em></h1>
    <form class="tarjeta" id="devolver" novalidate>
      ${!datos.buzones.length && !e.otra ? '<div class="campo">Tu copia<div class="fila"><button type="button" class="btn claro" id="buscar">Elegir la carpeta de tu copia</button></div></div>' : ''}
      <label class="campo" id="c-origen">Qué copia<select id="origen">
        ${datos.buzones.map(b => `<option value="${b.id}">${esc(nombreCuenta(b))}</option>`).join('')}
        ${e.otra ? `<option value="otra">${esc(e.otra.carpeta)}</option>` : ''}
      </select></label>
      <label class="campo">¿A qué buzón?<input type="email" id="correo" value="${esc(e.correo)}" spellcheck="false" autocomplete="off"></label>
      <label class="campo" id="c-cuenta" hidden>Esa dirección está en dos sitios: ¿a cuál?<select id="cuenta"></select></label>
      <p class="nota" id="distinto" hidden><b>Es un buzón distinto</b> al de la copia. Comprueba que es el que quieres.</p>
      <p class="pie" id="p-otra" style="margin:-6px 0 12px" hidden><button type="button" class="liga" id="otra-clave">Usar otra contraseña</button></p>
      <label class="campo" id="c-clave">Contraseña de ese buzón<input type="password" id="clave" value="${esc(e.clave)}" autocomplete="off"></label>
      ${e.solo ? `<p class="nota"><b>${plural(e.cuantos, 'correo elegido', 'correos elegidos')}</b> en la búsqueda. Vuelven a su carpeta.</p>` : ''}
      <fieldset class="opciones" ${e.solo ? 'hidden' : ''}><legend>Qué restaurar</legend>
        <label><input type="radio" name="que" value="ultima"><b>Como estaba</b>en la última copia</label>
        <label><input type="radio" name="que" value="todo"><b>Todo lo guardado</b>también lo que borraste</label>
      </fieldset>
      <p class="nota" id="ojo" hidden>Volverán correos borrados, spam incluido, y alguno puede salir en dos carpetas.</p>
      <details style="margin-bottom:10px" id="d-elegir" ${e.solo ? 'hidden' : ''}><summary class="enlace">Carpetas y fechas</summary>
        <div class="par"><label class="campo">Desde<input type="date" id="desde" value="${esc(e.desde || '')}"></label>
        <label class="campo">Hasta<input type="date" id="hasta" value="${esc(e.hasta || '')}"></label></div>
        <div class="cabecera"><b>Carpetas</b><button type="button" class="enlace" id="r-todas">Marcar todas</button></div>
        <ul class="filas" id="r-filas"></ul></details>
      ${datos.buzones.length || e.otra ? `<p class="pie" ${e.solo ? 'hidden' : ''}><button type="button" class="liga" id="buscar">Usar otra copia</button></p>` : ''}
      ${bloqueServidor({usuario: true, sugiere: true, titulo: 'Servidor de correo del destino', valor: e.servidor})}
      <p class="error" id="fallo" role="alert" hidden></p>
      <button class="btn naranja ancho">Continuar</button>
    </form>`);
  const f = $('devolver');
  const sinCopia = !datos.buzones.length && !e.otra;
  if (!sinCopia) $('origen').value = e.origen;
  $('d-elegir').hidden = !!e.solo || sinCopia;
  f.que.value = e.que;
  $('c-origen').hidden = !!e.solo || sinCopia || (datos.buzones.length === 1 && !e.otra); // una sola copia: nada que elegir
  const correoDeLaCopia = () => e.origen === 'otra' ? e.otra.correo : (datos.buzones.find(b => b.id === e.origen) || {}).correo;
  const revisa = () => {
    $('ojo').hidden = !!e.solo || f.que.value !== 'todo';
    const c = $('correo').value.trim().toLowerCase(), o = correoDeLaCopia();
    $('distinto').hidden = !c || !o || !o.includes('@') || c === o;  // lo importado no es un buzón
    $('c-clave').hidden = !!guardado();
    $('p-otra').hidden = !guardado();
    const suyas = datos.buzones.filter(b => b.correo === c);
    $('c-cuenta').hidden = suyas.length < 2;
    if (suyas.length > 1) {
      const puesto = $('servidor').value.trim() || (suyas.find(b => b.id === e.origen) || suyas[0]).servidor;
      $('cuenta').innerHTML = suyas.map(b => `<option value="${esc(b.servidor)}" ${b.servidor === puesto ? 'selected' : ''}>${esc(b.proveedor || b.servidor)} (${esc(b.servidor)})</option>`).join('');
    }
  };
  // qué carpetas y fechas: por defecto, todo
  let plan = null, fuera = new Set(e.fuera || []);
  const entre = () => [$('desde').value ? segundos(new Date($('desde').value + 'T00:00:00')) : null,
    $('hasta').value ? segundos(new Date($('hasta').value + 'T00:00:00')) + 86400 : null];
  const dentro = m => { const [a, z] = entre(); return (a === null && z === null) || (m[0] !== null && (a === null || m[0] >= a) && (z === null || m[0] < z)); };
  const cuantosDe = c => c.correos.filter(m => (f.que.value === 'todo' || m[1]) && dentro(m)).length;
  const pintaCarpetas = () => {
    if (!plan || !$('r-filas')) return;
    $('r-filas').innerHTML = plan.map((c, i) => `<li><label class="check"><input type="checkbox" data-r="${i}" ${fuera.has(c.dir) ? '' : 'checked'}><span>${esc(c.nombre)}</span><small>${miles(cuantosDe(c))}</small></label></li>`).join('');
  };
  const cargaPlan = async () => {
    const b = datos.buzones.find(x => x.id === $('origen').value);
    const carpeta = $('origen').value === 'otra' ? e.otra.carpeta : b && b.carpeta;
    plan = null;
    if (!carpeta || e.solo) return;
    const r = await api.restaurar_plan(carpeta);
    if (!r.error) { plan = r.carpetas; pintaCarpetas(); }
  };
  $('d-elegir').ontoggle = () => { if ($('d-elegir').open && !plan) cargaPlan(); };
  $('r-filas').onchange = ev => { const c = plan[ev.target.dataset.r]; ev.target.checked ? fuera.delete(c.dir) : fuera.add(c.dir); };
  $('r-todas').onclick = () => { fuera = new Set(); pintaCarpetas(); };
  if (e.desde || e.hasta || fuera.size) { $('d-elegir').open = true; cargaPlan(); }
  f.addEventListener('input', ev => { if (ev.target.matches('#desde, #hasta, [name=que]')) pintaCarpetas(); });
  $('abrir').onclick = () => verServidor($('avanzado').hidden);
  $('puerto').value = e.puerto || '993';
  $('usuario').value = e.usuario || '';
  if (e.servidor || e.usuario || (e.puerto && e.puerto !== '993')) verServidor(true);
  $('cuenta').onchange = () => { $('servidor').value = $('cuenta').value; $('clave').value = ''; otraClave = false; revisa(); };
  f.oninput = ev => { if (ev.target.id === 'cuenta') return; sugerir($('sugerido'), $('correo').value); revisa(); };
  $('sugerido').onclick = () => { $('servidor').value = $('sugerido').dataset.servidor; revisa(); };
  sugerir($('sugerido'), $('correo').value);
  $('otra-clave').onclick = () => { otraClave = true; revisa(); $('clave').focus(); };
  $('origen').onchange = () => { plan = null; fuera = new Set(); $('d-elegir').open = false; e.origen = $('origen').value; $('correo').value = correoDeLaCopia() || ''; $('clave').value = ''; revisa(); };
  // la contraseña escrita es de un buzón: si cambia el destino, se borra
  $('correo').onchange = () => { $('clave').value = ''; otraClave = false; revisa(); };
  $('buscar').onclick = async () => {
    const carpeta = await api.elegir_carpeta(datos.destino);
    if (!carpeta) return;
    const r = await api.mirar_copia(carpeta);
    if (r.error) return error($('fallo'), r.error);
    restaurar(null, {origen: 'otra', otra: r, correo: r.correo.includes('@') ? r.correo : '', clave: '', que: f.que.value, servidor: $('servidor').value, puerto: $('puerto').value, usuario: $('usuario').value});
  };
  revisa();
  f.onsubmit = async ev => {
    ev.preventDefault();
    Object.assign(e, {origen: $('origen').value, correo: $('correo').value.trim(), clave: guardado() ? '' : $('clave').value,
      que: f.que.value, servidor: $('servidor').value.trim(), puerto: $('puerto').value.trim(), usuario: $('usuario').value.trim(), otraClave,
      desde: $('desde').value, hasta: $('hasta').value, fuera: [...fuera]});
    const b = datos.buzones.find(x => x.id === e.origen);
    const carpeta = e.origen === 'otra' ? e.otra.carpeta : b && b.carpeta;
    if (!carpeta) return error($('fallo'), 'Elige qué copia quieres restaurar.');
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(e.correo)) return error($('fallo'), 'Escribe el correo de destino completo.', 'correo');
    // la misma dirección en dos sitios: se manda el elegido, aunque no se haya tocado
    if (!e.servidor && !$('c-cuenta').hidden) e.servidor = $('cuenta').value;
    if (!guardado() && !e.clave) return error($('fallo'), 'Escribe la contraseña del buzón de destino.', 'clave');
    const m = await api.mirar_copia(carpeta);
    if (m.error) return error($('fallo'), m.error);
    const todo = e.que === 'todo' || !m.hay_ultima;
    let solo = e.solo, cuantos = e.solo ? e.cuantos : todo ? m.todo : m.ultima, desde = null, hasta = null;
    if (!e.solo && (e.desde || e.hasta || fuera.size)) {
      if (!plan) await cargaPlan();
      if (!plan) return error($('fallo'), 'No se han podido leer las carpetas de la copia.');
      [desde, hasta] = entre();
      const elegidas = plan.filter(c => !fuera.has(c.dir));
      cuantos = elegidas.reduce((s, c) => s + cuantosDe(c), 0);
      if (!cuantos) return error($('fallo'), 'Con esas carpetas y fechas no hay nada que restaurar.');
      if (fuera.size) solo = elegidas.map(c => ({dir: c.dir}));
    }
    const va = await api.destino_restauracion({carpeta, correo: e.correo, servidor: e.servidor});
    const otroBuzon = (correoDeLaCopia() || '').includes('@') && e.correo.toLowerCase() !== correoDeLaCopia();
    pinta(`<h1>¿Lo <em>restauramos</em>?</h1>
      <div class="tarjeta" style="text-align:center"><p class="cifra">${miles(cuantos)}</p><p>${cuantos === 1 ? 'correo' : 'correos'} a</p>
      <p style="font-size:var(--t-sub);font-weight:600;overflow-wrap:anywhere">${esc(e.correo)}</p>
      <p class="quieta">${va.servidor ? `en el servidor <b>${esc(va.servidor)}</b>` : 'en el servidor de su dominio, que se busca solo'}</p>
      ${otroBuzon ? `<p class="nota" style="margin-top:12px"><b>Ojo:</b> no es el buzón de la copia (${esc(correoDeLaCopia())}).</p>` : ''}
      ${!e.solo && e.que === 'ultima' && !m.hay_ultima ? '<p class="nota" style="margin-top:12px">Esta copia es antigua: solo se puede restaurar todo lo guardado.</p>' : ''}
      <p style="color:var(--tb-gray-600);margin-top:10px">No se borra nada de ese buzón ni se repite lo que ya tiene.</p></div>
      <p class="error" id="fallo" role="alert" hidden></p>
      <div class="fila centro"><button class="btn naranja" id="si">Restaurar</button><button class="btn claro" id="atras">Volver</button></div>`);
    $('atras').onclick = () => restaurar(null, e);
    $('si').onclick = async () => {
      $('si').disabled = true;
      intento = {...e};
      const r = await api.restaurar({carpeta, correo: e.correo, clave: e.clave, que: todo ? 'todo' : 'ultima', servidor: e.servidor, puerto: e.puerto, usuario: e.usuario, solo, desde, hasta});
      if (r.error) { $('si').disabled = false; return error($('fallo'), r.error); }
      trabajo();
    };
  };
}

/* ---- Buscar en la copia ---- */
let hallazgo = null; // lo buscado y marcado, para no perderlo al volver
let copiaAbierta = null; // una copia de otro, abierta solo para mirarla
let enVentana = false; // el visor suelto en su propia ventana: solo lee

async function modoVisor(cual) {
  enVentana = true;
  document.body.classList.add('ventana-visor');
  await carga();
  copiaAbierta = {id: 'copia', ...cual};
  await explorar('copia');
}

// lo pide la ventana del visor: se restaura aquí
async function restaurarDesdeVisor(q) {
  datos = await api.inicio();
  const suyo = datos.buzones.find(x => x.carpeta === q.carpeta);
  copiaAbierta = {id: 'copia', carpeta: q.carpeta, correo: q.correo};
  await restaurarDe(suyo || copiaAbierta, q.solo, q.cuantos);
}

// sin configurar su buzón: se elige la carpeta y se lee lo que hay
async function abrirCopia() {
  const r = await api.abrir_copia();
  if (r.error) return preguntar('No se puede abrir', r.error, 'Entendido');
  if (!r.copias) return;
  const abre = c => { copiaAbierta = {id: 'copia', ...c}; hallazgo = null; return explorar('copia'); };
  if (r.copias.length === 1) return abre(r.copias[0]);
  seccion('buscar');
  vuelta = {vista: 'buscar'};
  pinta(`${VOLVER}<h1>¿Qué <em>buzón</em>?</h1><div class="caja"><ul class="filas-a">${r.copias.map((c, i) => `<li><button type="button" class="quien-es" data-i="${i}"><b>${esc(c.correo)}</b><small>${esc(c.carpeta)}</small></button></li>`).join('')}</ul></div>`);
  for (const boton of app.querySelectorAll('[data-i]')) boton.onclick = () => abre(r.copias[boton.dataset.i]);
}

async function explorar(id) {
  datos = await api.inicio();
  const archivo = (datos.importados || []).find(x => x.id === id);
  const copias = [...datos.buzones, ...(datos.importados || []).filter(x => x.esta)];
  const todo = id === '*';  // buscar en todos a la vez; si no, se explora uno
  const b = todo ? {id} : (copiaAbierta && copiaAbierta.id === id ? copiaAbierta : null) || archivo || datos.buzones.find(x => x.id === id);
  if (!b) return inicio();
  seccion('buscar');
  if (!hallazgo || hallazgo.id !== id) hallazgo = {id, texto: '', dir: '', buzon: '', borrados: false, adjuntos: false, anio: 0, plegadas: new Set(), dentro: false, ver: 100, abierto: '', marcados: new Set()};
  const h = hallazgo;
  if (todo) vuelta = {vista: 'buscar'};
  else {
    if (vuelta.vista !== 'explorar') h.desde = vuelta;
    vuelta = h.desde || {vista: 'inicio'};
  }
  const cambiable = !enVentana && copias.includes(b) || todo;  // una copia abierta de fuera no cambia de modo
  const laterales = !todo && cambiable && preferencias.explorador && copias.length > 1;
  // las marcas dicen de qué buzón son y siguen al cambiar de vista
  const cual = m => (m.id || b.id) + '|' + m.dir + '/' + m.clave;
  const copia = i => i === b.id && !todo ? b : copias.find(x => x.id === i);
  // una copia quitada no deja marcas ni filtro sueltos
  for (const x of h.marcados) if (!copia(x.split('|')[0])) h.marcados.delete(x);
  if (!copias.some(c => c.id === h.buzon)) h.buzon = '';
  pinta(`${todo || vuelta.vista === 'buscar' ? '' : VOLVER}<div class="v-barra${todo ? ' todo' : ''}">
      <h1>${todo ? 'Consultar' : esc(b.correo)}</h1>
      <div class="campo-b">
        <input type="search" id="texto" value="${esc(h.texto)}" placeholder="${todo ? 'Buscar en todas tus copias: persona, dirección o asunto' : 'Buscar persona, dirección o asunto'}" aria-label="Buscar" autocomplete="off" spellcheck="false">
        <button type="button" id="v-filtrar" popovertarget="v-filtros" aria-label="Filtros" data-tip="Filtros">${trazo('<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>')}<b id="n-filtros" hidden></b></button>
      </div>
      ${cambiable ? `<button type="button" class="icono" id="explorador" aria-pressed="${!todo}" aria-label="Modo explorador" data-tip="${todo ? 'Modo explorador: buzones y carpetas a la izquierda' : 'Salir del modo explorador'}">${trazo('<path d="M4 5h16v14H4ZM10 5v14M6 9h2M6 12h2"/>')}</button>` : ''}
      <button type="button" class="icono" id="v-mas" aria-label="Exportar y abrir otras copias" data-tip="Exportar y abrir otras copias">⋯</button>
      <button type="button" class="icono" id="otra-ventana" data-tip="Abrir en otra ventana" aria-label="Abrir en otra ventana">${trazo('<path d="M14 5h5v5M19 5l-8 8M11 6H7a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2v-4"/>')}</button>
      <div class="activos" id="activos"></div>
      <div class="v-filtros" id="v-filtros" popover role="group" aria-label="Filtros">
        ${todo && copias.length > 1 ? `<label class="campo">Buzón<select id="buzon-f"><option value="">Todos los buzones</option>${copias.map(x => `<option value="${esc(x.id)}" ${x.id === h.buzon ? 'selected' : ''}>${esc(x.correo)}</option>`).join('')}</select></label>` : ''}
        <label class="campo">Fecha<select id="anio-f"><option value="">Cualquier fecha</option></select></label>
        <label class="opcion"><span>Buscar también en el texto<small>Tarda más: abre cada correo.</small></span><input type="checkbox" id="dentro" ${h.dentro ? 'checked' : ''}></label>
        <label class="opcion"><span>Solo borrados<small>Los que ya no estaban en el buzón.</small></span><input type="checkbox" id="borrados" ${h.borrados ? 'checked' : ''}></label>
        <label class="opcion"><span>Con adjuntos</span><input type="checkbox" id="con-adjunto" ${h.adjuntos ? 'checked' : ''}></label>
      </div>
    </div>
    <div class="visor${todo ? ' todo' : ''}">
      <div class="tarjeta lateral">
        ${laterales ? `<nav class="arbol buzones-v" aria-label="Buzones">${copias.map(x => `<button type="button" data-copia="${esc(x.id)}" data-tip="${esc(x.correo)}" ${x.id === id ? 'aria-current="true"' : ''}><span>${esc(x.correo)}</span></button>`).join('')}</nav>` : ''}
        <nav class="arbol" id="arbol" aria-label="Carpetas"></nav>
        <div id="v-otros" hidden>
        ${todo ? '' : '<button type="button" class="enlace" id="mbox" data-tip="Un archivo por carpeta, para Thunderbird y otros programas">Exportar a MBOX</button>'}
        ${todo ? '' : '<button type="button" class="enlace solo-viewer" id="outlook">Preparar para Outlook</button>'}
        <button type="button" class="enlace" data-accion="abrircopia" data-tip="Una copia hecha en otro ordenador o guardada en un NAS">Abrir otra copia</button>
        <button type="button" class="enlace" data-accion="importar" data-tip="Outlook (PST u OST), MBOX o EML">Abrir un archivo</button>
        </div>
        <p class="quieta" id="mbox-estado" role="status"></p>
      </div>
      <section class="tarjeta lista-c">
        <p class="quieta" id="cuantos" role="status">Leyendo la copia… La primera vez puede tardar.</p>
        <button class="enlace" id="entera" hidden></button>
        <ul class="correos" id="correos"></ul>
        <button class="btn claro ancho" id="mas" hidden>Ver más</button>
        <p class="error" id="fallo" role="alert" hidden></p>
        <div class="barra" id="barra" hidden><span id="marcados"></span><button type="button" class="enlace" id="desmarcar">Desmarcar todo</button><button class="btn naranja" id="recuperar">Restaurar</button></div>
      </section>
      <section class="tarjeta lectura" id="lectura">
        <div id="l-correo" hidden>
          <div class="l-barra"><button type="button" class="icono" id="l-volver" data-tip="Volver a la lista" aria-label="Volver a la lista"><svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M19 12H5m6-6-6 6 6 6"/></svg></button>
            <span id="l-donde" class="quieta"></span><button type="button" class="icono" id="l-antes" aria-label="Más reciente">‹</button><button type="button" class="icono" id="l-despues" aria-label="Más antiguo">›</button></div>
          <h2 id="l-asunto"></h2><p id="l-datos"></p>
          <ul class="adjuntos" id="l-adjuntos"></ul>
          <div class="fila"><button class="btn naranja mini" id="l-restaurar">Restaurar este correo</button><button class="btn claro mini" id="l-abrir">Abrir en mi programa de correo</button></div>
          <p class="error" id="l-fallo" role="alert" hidden></p>
          <div id="l-texto" tabindex="0"></div>
          <p class="quieta" id="l-aviso" hidden></p>
          <iframe id="l-html" class="hoja" sandbox="" referrerpolicy="no-referrer" aria-label="El correo" hidden></iframe>
        </div>
      </section>
    </div>`);
  app.querySelector('.pantalla').classList.add('visor-p');
  document.body.classList.add('en-visor');
  $('otra-ventana').hidden = enVentana || todo;
  const pasaA = destino => {  // lo escrito, los filtros y lo marcado van contigo
    hallazgo = {...h, id: destino, dir: '', abierto: '', ver: 100, plegadas: new Set()};
    vuelta = {vista: 'buscar'};
    explorar(destino);
  };
  $('v-filtros').ontoggle = e => {
    if (e.newState !== 'open') return;
    $('tip').hidden = true;  // que la ayuda del botón no asome por detrás
    const r = $('v-filtrar').getBoundingClientRect(), p = $('v-filtros');
    p.style.left = Math.max(8, Math.min(r.right - p.offsetWidth, innerWidth - p.offsetWidth - 8)) + 'px';
    p.style.top = r.bottom + 8 + 'px';
  };
  // lo que filtra se ve sin abrir el panel, y se quita de un clic
  const activos_ = () => {
    const puestos = [['buzon-f', h.buzon && (copia(h.buzon) || {}).correo], ['anio-f', h.anio], ['dentro', h.dentro && 'En el texto'],
      ['borrados', h.borrados && 'Solo borrados'], ['con-adjunto', h.adjuntos && 'Con adjuntos']].filter(f => f[1]);
    $('n-filtros').hidden = !puestos.length;
    $('n-filtros').textContent = puestos.length;
    $('activos').innerHTML = puestos.map(([i, t]) => `<button type="button" data-fuera="${i}" aria-label="Quitar el filtro ${esc(t)}">${esc(t)} <span aria-hidden="true">×</span></button>`).join('');
    for (const x of $('activos').querySelectorAll('button')) x.onclick = () => {
      const c = $(x.dataset.fuera);
      if (c.type === 'checkbox') c.checked = false; else c.value = '';
      c.dispatchEvent(new Event('change'));
    };
  };
  if ($('explorador')) $('explorador').onclick = async () => {
    const si = $('explorador').getAttribute('aria-pressed') !== 'true', destino = si ? h.buzon || copias[0].id : '*';
    await guardaPreferencias({explorador: si});
    pasaA(destino);
  };
  for (const x of app.querySelectorAll('[data-copia]')) x.onclick = () => pasaA(x.dataset.copia);
  if ($('buzon-f')) $('buzon-f').onchange = () => { h.buzon = $('buzon-f').value; h.ver = 100; busca(); };
  $('v-mas').onclick = () => {
    const r = $('v-mas').getBoundingClientRect();
    menu(r.right - 220, r.bottom + 4, [...$('v-otros').querySelectorAll('button')].filter(x => getComputedStyle(x).display !== 'none').map(x => [x.textContent, () => x.click()]));
  };
  $('otra-ventana').onclick = async () => {
    const r = await api.abrir_visor({carpeta: b.carpeta, correo: b.correo});
    if (r.error) error($('fallo'), r.error);
  };
  let turno = 0, espera, vistos = [];
  const deQuien = () => new Set([...h.marcados].map(x => x.split('|')[0]));
  const barra = () => {
    const de = [...deQuien()], varios = de.length > 1;
    const aLaVista = new Set(vistos.map(cual)), ocultos = [...h.marcados].filter(x => !aLaVista.has(x)).length;
    $('barra').hidden = !h.marcados.size;
    $('marcados').textContent = plural(h.marcados.size, 'correo marcado', 'correos marcados')
      + (varios ? ' de varios buzones. Restáuralos de un buzón cada vez' : de.length && de[0] !== b.id ? ` de ${copia(de[0]).correo}` : '')
      + (ocultos ? ` · ${miles(ocultos)} no ${ocultos === 1 ? 'está' : 'están'} en la lista` : '');
    $('recuperar').disabled = varios;
  };
  const restaurarEstos = (solo, cuantos, de = copia([...deQuien()][0])) => restaurarDe(de, solo, cuantos);
  const senalar = () => {
    for (const fila of $('correos').querySelectorAll('.fila-c')) {
      const m = vistos[fila.dataset.i];
      fila.toggleAttribute('aria-current', cual(m) === h.abierto);
    }
  };
  let arribaLista = 0;
  const abrir = async i => {
    const m = vistos[i = +i];
    if (!app.querySelector('.visor.leyendo')) arribaLista = app.querySelector('.lista-c').scrollTop;
    h.abierto = cual(m);
    senalar();
    $('l-donde').textContent = `${miles(i + 1)} de ${miles(vistos.length)}`;
    $('l-antes').disabled = !i;
    $('l-despues').disabled = i === vistos.length - 1;
    $('l-antes').onclick = () => abrir(i - 1);
    $('l-despues').onclick = () => abrir(i + 1);
    await abrirCorreo(todo ? copia(m.id) : b, m);
  };
  const cerrar = () => {
    app.querySelector('.visor').classList.remove('leyendo');
    $('l-correo').hidden = true;
    app.querySelector('.lista-c').scrollTop = arribaLista;
    const fila = $('correos').querySelector('button[aria-current]');
    h.abierto = '';
    if (fila) fila.focus({preventScroll: true});
    senalar();
  };
  $('l-volver').onclick = cerrar;
  $('lectura').onkeydown = e => { if (e.key === 'Escape') cerrar(); };
  const arbol = carpetas => {
    const puesto = n => ({Entrada: 0, Enviados: 1, Borradores: 2, Spam: 4, Papelera: 5})[carpetaLlana(n)] ?? 3;
    const orden = [...carpetas].sort((x, y) => puesto(x.nombre) - puesto(y.nombre) || x.nombre.localeCompare(y.nombre, 'es'));
    const todas = carpetas.reduce((s, c) => s + c.n, 0), nombres = orden.map(c => c.nombre);
    const fila = (dir, nombre, n, hondo, hijas) => `<button type="button" data-dir="${esc(dir)}" ${dir === h.dir ? 'aria-current="true"' : ''} style="--hondo:${hondo}" ${hijas ? `aria-expanded="${!h.plegadas.has(dir)}"` : ''}>${hijas ? `<i class="pliega-c" aria-hidden="true">${h.plegadas.has(dir) ? '▸' : '▾'}</i>` : ''}<span>${esc(nombre)}</span><small>${miles(n)}</small></button>`;
    const es = (hija, madre) => hija.startsWith(madre + '/') || hija.startsWith(madre + '.');
    const cerradas = orden.filter(c => h.plegadas.has(c.id)).map(c => c.nombre);
    $('arbol').innerHTML = fila('', 'Todas las carpetas', todas, 0) + orden.map(c => {
      // subcarpeta solo si la de arriba está en la lista: «Sr. Pérez» no es una
      const padres = nombres.filter(p => c.nombre.startsWith(p + '/') || c.nombre.startsWith(p + '.'));
      const padre = padres.sort((x, y) => y.length - x.length)[0];
      if (cerradas.some(m => es(c.nombre, m))) return '';
      return fila(c.id, carpetaLlana(padre ? c.nombre.slice(padre.length + 1) : c.nombre), c.n, padres.length, nombres.some(x => es(x, c.nombre)));
    }).join('');
    const pliega = (boton, cerrar) => {
      cerrar ? h.plegadas.add(boton.dataset.dir) : h.plegadas.delete(boton.dataset.dir);
      arbol(carpetas);
      $('arbol').querySelector(`[data-dir="${CSS.escape(boton.dataset.dir)}"]`).focus();
    };
    for (const boton of $('arbol').querySelectorAll('button')) {
      boton.onclick = e => {
        if (e.target.closest('.pliega-c')) return pliega(boton, !h.plegadas.has(boton.dataset.dir));
        h.dir = boton.dataset.dir; h.ver = 100; busca();
      };
      boton.onkeydown = e => { if (boton.hasAttribute('aria-expanded') && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) { e.preventDefault(); pliega(boton, e.key === 'ArrowLeft'); } };
    }
    $('mbox').textContent = h.dir ? 'Exportar carpeta' : 'Exportar todo';
  };
  const lista = $('correos');
  const busca = async () => {
    if ($('correos') !== lista) return;
    activos_();
    const mio = ++turno;
    const filtros = {texto: h.texto, borrados: h.borrados, dentro: h.dentro && !!h.texto, limite: h.ver, adjuntos: h.adjuntos, anio: h.anio};
    const r = await (todo ? api.buscar_todo({...filtros, id: h.buzon}) : api.buscar({...filtros, carpeta: b.carpeta, dir: h.dir}));
    if (mio !== turno || $('correos') !== lista) return;
    if (r.error) { $('cuantos').textContent = ''; return error($('fallo'), r.error); }
    vistos = r.correos;
    if (!todo) arbol(r.carpetas);
    const anios = [...new Set([...(r.anios || []), ...(h.anio ? [h.anio] : [])])].sort((x, y) => y - x);
    $('anio-f').innerHTML = '<option value="">Cualquier fecha</option>' + anios.map(a => `<option value="${a}">${a}</option>`).join('');
    $('anio-f').value = h.anio || '';
    $('cuantos').textContent = !r.total ? (h.texto || h.adjuntos || h.anio ? 'No hay nada con esos filtros.' : 'Aquí no hay correos.') : r.total > r.correos.length
      ? `${miles(r.total)} correos, los más recientes primero.` : plural(r.total, 'correo', 'correos');
    if (r.faltan && r.faltan.length) $('cuantos').textContent += ` Sin mirar: ${r.faltan.join(', ')}. ¿Está conectado el disco?`;
    $('mas').hidden = r.total <= r.correos.length;
    const c = !todo && r.carpetas.find(x => x.id === h.dir);
    $('entera').hidden = !c || !c.n || !!h.texto || h.borrados || h.adjuntos || !!h.anio;
    if (c) { $('entera').textContent = `Restaurar la carpeta entera (${miles(c.n)})`; $('entera').onclick = () => restaurarEstos([{dir: c.id}], c.n, b); }
    $('correos').innerHTML = r.correos.map((m, i) => `<li data-i="${i}">
      <input type="checkbox" data-i="${i}" ${h.marcados.has(cual(m)) ? 'checked' : ''} aria-label="Marcar ${esc(m.asunto)}">
      <button type="button" class="fila-c" data-i="${i}"><b>${esc(soloNombre(m.de) || '(sin remitente)')}</b>
      <span class="que">${todo ? `<small>${esc(m.buzon)}</small>` : ''}${h.dir ? '' : `<small>${esc(carpetaLlana(m.carpeta))}</small>`}${m.borrado ? '<em>borrado</em>' : ''}<span class="asunto">${esc(m.asunto || '(sin asunto)')}</span></span>
      <time>${esc(fechaCorta(m.fecha))}</time></button></li>`).join('');
    for (const casilla of $('correos').querySelectorAll('input')) casilla.onchange = () => {
      const m = vistos[casilla.dataset.i], clave = cual(m);
      casilla.checked ? h.marcados.add(clave) : h.marcados.delete(clave);
      barra();
    };
    for (const fila of $('correos').querySelectorAll('.fila-c')) {
      fila.onclick = () => abrir(fila.dataset.i);
      fila.onkeydown = e => {  // flechas: pasar de un correo a otro
        const paso = {ArrowDown: 1, ArrowUp: -1}[e.key];
        const otra = paso && $('correos').querySelectorAll('.fila-c')[+fila.dataset.i + paso];
        if (!otra) return;
        e.preventDefault(); otra.focus();
      };
    }
    senalar();
    barra();
  };
  const escribir = () => { h.texto = $('texto').value; h.ver = 100; clearTimeout(espera); espera = setTimeout(busca, h.dentro ? 700 : 250); };
  $('texto').oninput = escribir;
  $('dentro').onchange = () => { h.dentro = $('dentro').checked; activos_(); if (h.texto) { $('cuantos').textContent = 'Buscando…'; busca(); } };
  $('borrados').onchange = () => { h.borrados = $('borrados').checked; h.ver = 100; busca(); };
  $('con-adjunto').onchange = () => { h.adjuntos = $('con-adjunto').checked; h.ver = 100; busca(); };
  $('anio-f').onchange = () => { h.anio = Number($('anio-f').value); h.ver = 100; busca(); };
  $('mas').onclick = () => { h.ver += 200; busca(); };
  if ($('mbox')) $('mbox').onclick = async () => {
    const estado = $('mbox-estado');
    $('mbox').disabled = true;
    estado.textContent = '';
    const reloj = setInterval(async () => {
      const [hechos, total] = await api.estado_exportar();
      if (total && $('mbox').disabled) estado.textContent = `Exportando ${miles(hechos)} de ${miles(total)}…`;
    }, 500);
    const r = await api.exportar_mbox({carpeta: b.carpeta, dir: h.dir});
    clearInterval(reloj);
    $('mbox').disabled = false;
    estado.textContent = r.error || (r.destino ? `${plural(r.correos, 'correo', 'correos')} en ${plural(r.archivos, 'archivo', 'archivos')}, en ${r.destino}.${r.fallos ? ` ${miles(r.fallos)} no se han podido leer.` : ''}` : '');
  };
  if ($('outlook')) $('outlook').onclick = () => prepararOutlook(b, h.dir);
  $('desmarcar').onclick = () => {
    h.marcados.clear();
    for (const casilla of $('correos').querySelectorAll('input')) casilla.checked = false;
    barra();
  };
  $('recuperar').onclick = () => restaurarEstos([...h.marcados].map(x => { const [dir, clave] = x.slice(x.indexOf('|') + 1).split('/'); return {dir, clave}; }), h.marcados.size);
  barra();
  busca();
  if (todo) $('texto').focus({preventScroll: true});
}

// los nombres que pone el servidor, como los diría cualquiera
const CARPETAS = {sent: 'Enviados', 'sent items': 'Enviados', 'sent messages': 'Enviados', drafts: 'Borradores',
  trash: 'Papelera', 'deleted items': 'Papelera', 'deleted messages': 'Papelera', junk: 'Spam', spam: 'Spam',
  'junk e-mail': 'Spam', archive: 'Archivo'};
const carpetaLlana = n => n.split(/([./])/).map(t => CARPETAS[t.toLowerCase()] || t).join('');
const soloNombre = de => {  // sin expresiones que se atasquen con un remitente enorme
  const n = de.trimEnd(), i = n.endsWith('>') ? n.lastIndexOf('<') : -1;
  return (i < 0 ? n : n.slice(0, i)).trim().replace(/^"(.*)"$/, '$1') || de;
};
const fechaCorta = f => {
  if (!f) return '';
  const d = new Date(f), hoy = new Date();
  return d.toDateString() === hoy.toDateString() ? d.toLocaleTimeString('es-ES', {hour: '2-digit', minute: '2-digit'})
    : d.toLocaleDateString('es-ES', d.getFullYear() === hoy.getFullYear() ? {day: 'numeric', month: 'short'} : {day: 'numeric', month: 'numeric', year: '2-digit'});
};

// con sitio, el correo se lee al lado; si no, en una ventana
const anchaLectura = () => !!$('l-correo');

// de un archivo importado no se sabe el buzón: se restaura como «otra copia»
async function restaurarDe(b, solo, cuantos) {
  if (enVentana) return api.recuperar_en_principal({carpeta: b.carpeta, correo: b.correo, solo, cuantos});
  vuelta = {vista: 'explorar', id: hallazgo && $('correos') ? hallazgo.id : b.id};
  const suya = datos.buzones.includes(b);
  const otra = suya ? null : await api.mirar_copia(b.carpeta);
  restaurar(null, {origen: suya ? b.id : 'otra', correo: suya ? b.correo : '', clave: '', que: 'todo', servidor: '', otra, solo, cuantos});
}

async function abrirCorreo(b, m) {
  const quien = {carpeta: b.carpeta, dir: m.dir, clave: m.clave};
  const c = await api.ver(quien);
  if (c.error) return error($('fallo'), c.error);
  const lado = anchaLectura() && $('l-correo'), p = lado ? 'l-' : 'v-';
  $(p + 'asunto').textContent = c.asunto || '(sin asunto)';
  $(p + 'datos').textContent = `De: ${c.de}\nPara: ${c.para}\n${c.fecha}`;
  adjuntosDe(p, quien, c.adjuntos);
  const hoja = c.html ? hojaDe(c.html, c.imagenes || {}) : null;
  $(p + 'texto').textContent = hoja ? '' : c.texto || '(sin texto)';
  $(p + 'texto').hidden = !!hoja;
  $(p + 'html').hidden = !hoja;
  $(p + 'html').srcdoc = hoja ? hoja.html : '';
  $(p + 'aviso').hidden = !hoja || !hoja.fuera;
  $(p + 'aviso').textContent = 'Las imágenes de internet no se cargan: así quien lo envió no sabe que lo has abierto.';
  $(p + 'fallo').hidden = true;
  $(p + 'abrir').onclick = async () => { const r = await api.abrir_correo(quien); if (r.error) error($(p + 'fallo'), r.error); };
  $(p + 'restaurar').onclick = () => { if (!lado) $('dlg-correo').close(); restaurarDe(b, [{dir: m.dir, clave: m.clave}], 1); };
  if (!lado) return $('dlg-correo').showModal();
  app.querySelector('.visor').classList.add('leyendo');
  $('l-correo').hidden = false;
  $('lectura').scrollTop = 0;
}

// el correo con su formato: sin nada que se ejecute, pulse o salga a internet
const NO_PASA = 'script,noscript,iframe,frame,frameset,object,embed,applet,link,meta,base,input,button,textarea,select,video,audio,source,svg,math,template,portal';
function hojaDe(codigo, imagenes) {
  const doc = new DOMParser().parseFromString(codigo, 'text/html');  // inerte: no carga ni ejecuta
  for (const e of doc.querySelectorAll(NO_PASA)) e.remove();
  let fuera = 0;
  for (const e of doc.querySelectorAll('*')) {
    const enlace = e.matches('a,area') && e.getAttribute('href');
    for (const {name} of [...e.attributes])
      if (/^on|^(href|xlink:href|srcset|action|formaction|ping|background|poster|http-equiv|target|autofocus)$/i.test(name)) e.removeAttribute(name);
    if (enlace && /^(https?|mailto):/i.test(enlace)) { e.setAttribute('title', enlace); e.setAttribute('data-enlace', ''); }
    const src = e.getAttribute('src');
    if (src === null) continue;
    const suya = src.startsWith('cid:') ? imagenes[src.slice(4)] : /^data:image\/(png|jpe?g|gif|webp);/i.test(src) && src;
    if (e.localName === 'img' && suya) e.setAttribute('src', suya);
    else { e.removeAttribute('src'); fuera++; }
  }
  const estilos = [...doc.querySelectorAll('style')].map(e => e.textContent).join('\n').replace(/</g, '\\3C ');
  for (const e of doc.querySelectorAll('style')) e.remove();
  return {fuera, html: `<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
<style>html{background:#fff;color:#111;font:14px/1.5 sans-serif;overflow-wrap:anywhere}img{max-width:100%}img:not([height]){height:auto}[data-enlace]{color:#06c;text-decoration:underline}</style>
<style>${estilos}</style>${doc.body.outerHTML}`};
}

const trazo = d => `<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${d}</svg>`;

function adjuntosDe(p, quien, lista) {
  $(p + 'adjuntos').innerHTML = lista.map((a, n) => `<li>${a.imagen ? `<img src="${esc(a.imagen)}" alt="">` : ''}
    <span><b>${esc(a.nombre)}</b><small>${tamano(a.bytes)}</small></span>
    <button type="button" class="icono" data-n="${n}" data-que="abrir" aria-label="Abrir ${esc(a.nombre)}" data-tip="Abrir">${trazo('<path d="M14 5h5v5M19 5l-8 8M11 6H7a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h9a2 2 0 0 0 2-2v-4"/>')}</button><button type="button" class="icono" data-n="${n}" data-que="guardar" aria-label="Guardar ${esc(a.nombre)}" data-tip="Guardar">${trazo('<path d="M12 4v11m-5-5 5 5 5-5M5 20h14"/>')}</button></li>`).join('');
  for (const boton of $(p + 'adjuntos').querySelectorAll('button')) boton.onclick = async () => {
    const datos = {...quien, n: +boton.dataset.n};
    const r = await (boton.dataset.que === 'abrir' ? api.abrir_adjunto(datos) : api.guardar_adjunto(datos));
    $(p + 'fallo').hidden = true;
    if (r.error) error($(p + 'fallo'), r.error);
    else if (r.archivo) {
      boton.innerHTML = trazo('<path d="m5 13 4 4 10-10"/>');
      boton.dataset.tip = 'Guardado';
      boton.setAttribute('aria-label', 'Guardado');
    }
  };
}

// un PST (u OST, MBOX, EML) se convierte en una copia y se mira como las demás
async function abrirArchivo() {
  const r = await api.importar_correo(false);
  if (r.error) return preguntar('No se puede abrir', r.error, 'Entendido');
  if (!r.nada) trabajo();
}

/* ---- Historial ---- */
function textoSuceso(s) {
  const mal = s.estado !== 'bien';
  if (s.tipo === 'borrado_copia') return s.todo ? 'Copia borrada de este ordenador' : `${plural(s.borrados, 'correo vencido borrado', 'correos vencidos borrados')} de la copia`;
  return s.tipo === 'copia' ? (mal ? (s.estado === 'cancelada' ? 'Copia parada' : 'Copia incompleta') : `Copia correcta · ${plural(s.correos, 'correo', 'correos')}${s.contactos != null || s.citas != null ? ', ' + agendaTexto({contactos: s.contactos, calendarios: s.citas}) : ''}`)
    : s.tipo === 'comprobacion' ? (mal ? 'Comprobación con problemas' : `Copia comprobada · ${plural(s.correos, 'correo', 'correos')}`)
    : s.tipo === 'restauracion' ? `${plural(s.subidos, 'correo restaurado', 'correos restaurados')} en ${s.destino}${s.fallos ? ` · ${plural(s.fallos, 'fallo', 'fallos')}` : ''}`
    : `${s.automatica ? 'Limpieza automática: ' : ''}${plural(s.borrados, 'correo borrado', 'correos borrados')} del servidor · ${s.borrados ? tamano(s.bytes) : '0 MB'}`;
}
function suceso(s) {
  const mal = s.estado !== 'bien';
  return `<li class="${mal ? 'mal' : ''}"><div><b>${esc(textoSuceso(s))}</b>${mal && s.problema ? `<span>${esc(s.problema)}</span>` : ''}<small>${esc(fecha(s.fecha))}</small></div></li>`;
}

document.addEventListener('click', async e => {
  const b = e.target.closest('button');
  if (!b || !api) return;
  const {accion, id, enlace} = b.dataset;
  if ('cerrar' in b.dataset) b.closest('dialog').close();
  if (enlace) api.abrir_enlace(enlace);
  if (accion === 'inicio') inicio();
  else if (accion === 'volver') volver();
  else if (accion === 'atras-importar') ir(antesDeImportar);
  else if (accion === 'buzones') buzones(false, b.dataset.filtro || '');
  else if (accion === 'actividad') actividad();
  else if (accion === 'ajustes') ajustesPrograma();
  else if (accion === 'nuevo') nuevo();
  else if (accion === 'varias') varias(false);
  else if (accion === 'varias-restaurar') varias(true);
  else if (accion === 'copiar') { b.disabled = true; copiar(id); }
  else if (accion === 'restaurar') restaurar(id);
  else if (accion === 'reintentar' && intento && intento.devolver) {
    const r = await api.devolver(intento.devolver);
    if (r.error) ficha(intento.devolver, r.error); else trabajo();
  } else if (accion === 'reintentar') restaurar(null, intento || undefined);
  else if (accion === 'liberar') { b.disabled = true; liberarEspacio(id); }
  else if (accion === 'buscar') id ? explorar(id) : buscar();
  else if (accion === 'abrircopia') abrirCopia();
  else if (accion === 'abrirarchivo') abrirArchivo();
  else if (accion === 'importar') importarCorreo();
  else if (b.dataset.importado) quitarImportado(b.dataset.importado);
  else if (accion === 'todos') { b.disabled = true; const r = await api.copiar_todos(); if (r.error) { b.disabled = false; b.textContent = r.error; } else arranca(r); }
  else if (accion === 'comprobar') {
    const r = await api.comprobar(id);
    if (!r.error) arranca(r); else if ($('e-' + id)) error($('e-' + id), r.error);
  }
  else if (accion === 'abrir') { const r = await api.abrir_carpeta(id); if (r.error && $('e-' + id)) error($('e-' + id), r.error); }
});

ojos($('dlg-pregunta'));
// soltar un enlace o un archivo sobre la ventana no debe cambiar de página
for (const tipo of ['dragover', 'drop']) document.addEventListener(tipo, e => e.preventDefault());
$('enviar-opinion').onclick = async () => {
  if (!api) return;
  const r = await api.enviar_opinion($('i-opinion').value);
  $('e-opinion').textContent = r.error || 'Revisa tu correo y pulsa enviar. Si no se ha abierto, usa «Copiar texto».';
};
$('copiar-opinion').onclick = async () => {
  try { await navigator.clipboard.writeText($('i-opinion').value); $('e-opinion').textContent = 'Copiado. Pégalo en un correo a hola@thebits.net.'; }
  catch { $('i-opinion').select(); $('e-opinion').textContent = 'Pulsa Ctrl+C y pégalo en un correo a hola@thebits.net.'; }
};

// un fallo inesperado no puede dejar la pantalla esperando para siempre
window.addEventListener('unhandledrejection', () => {
  if (!api) return;
  pinta(`<h1>Algo ha <em>fallado</em></h1><p class="sub">Tus copias siguen en su sitio.</p>
    <div class="fila centro"><button class="btn naranja" data-accion="inicio">Volver al inicio</button></div>`);
});
