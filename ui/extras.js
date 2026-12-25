'use strict';
/* 1.3: secciones, etiquetas, informe, adjuntos, archivo y cambio de hosting. */

const CONSERVAR = [[0, 'Guardarlo siempre'], [24, 'Guardarlo 2 años'], [12, 'Guardarlo 1 año'], [6, 'Guardarlo 6 meses'], [3, 'Guardarlo 3 meses']];
const dia_ = iso => iso ? new Date(iso.slice(0, 10) + 'T00:00:00').toLocaleDateString('es-ES', {day: 'numeric', month: 'long', year: 'numeric'}) : '';
const activos = () => datos.buzones.filter(b => !b.archivado);

// un texto o una opción; null si se cancela
function pedirTexto(tituloD, boton, {valor = '', opciones = [], lista = [], texto = ''} = {}) {
  const d = $('dlg-texto'), campo = $('i-texto'), elige = $('s-texto');
  $('t-texto').textContent = tituloD;
  $('x-texto').textContent = texto;
  $('x-texto').hidden = !texto;
  $('si-texto').textContent = boton;
  campo.hidden = !!opciones.length;
  elige.hidden = !opciones.length;
  campo.value = valor;
  elige.innerHTML = opciones.map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join('');
  if (opciones.length) elige.value = valor || opciones[0][0];
  $('l-texto').innerHTML = lista.map(v => `<option value="${esc(v)}"></option>`).join('');
  d.returnValue = 'no';
  d.showModal();
  return new Promise(res => d.addEventListener('close', () =>
    res(d.returnValue === 'si' ? (opciones.length ? elige.value : campo.value.trim()) : null), {once: true}));
}

/* ---- Etiquetas y secciones ---- */
function colorDe(nombre) {
  const elegido = (preferencias.colores || {})[nombre];
  if (elegido != null) return elegido;
  return [...nombre.toLowerCase()].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 997, 7) % 6;
}
const COLORES = ['Azul', 'Naranja', 'Verde', 'Morado', 'Amarillo', 'Turquesa'];
async function ponColor(nombre, color) {
  preferencias.colores = {...preferencias.colores, [nombre]: color};
  await api.color_etiqueta(nombre, color);
}
const chip = n => `<button type="button" class="etiqueta color-${colorDe(n)}" data-etiqueta="${esc(n)}">${esc(n)}</button>`;
const todasLasEtiquetas = () => [...new Set(datos.buzones.flatMap(b => b.etiquetas || []))].sort((a, b) => a.localeCompare(b));
const secciones = () => [...new Set([...(preferencias.secciones || []), ...datos.buzones.map(b => b.seccion).filter(Boolean)])];
const enOrden = lista => [...lista].sort((a, b) => (a.orden ?? 1e6) - (b.orden ?? 1e6));

// guarda el orden entero: las secciones y cada buzón en su sitio
async function reordena(nombres, lista) {
  preferencias.secciones = nombres;
  await api.ordenar({secciones: nombres, buzones: lista.map(b => ({id: b.id, seccion: b.seccion || ''}))});
}

// mueve buzones a una sección, delante de «antes» (o al final)
async function mueve(ids, destino, antes) {
  const lista = enOrden(datos.buzones), los = lista.filter(b => ids.includes(b.id));
  const resto = lista.filter(b => !ids.includes(b.id));
  los.forEach(b => b.seccion = destino);
  const donde = antes ? resto.findIndex(b => b.id === antes) : -1;
  resto.splice(donde < 0 ? resto.length : donde, 0, ...los);
  await reordena(secciones(), resto);
  await buzones(true);
}

async function nuevaSeccion(ids) {
  const nombre = await pedirTexto('Nueva sección', 'Crear');
  if (!nombre) return;
  const nombres = secciones().includes(nombre) ? secciones() : [...secciones(), nombre];
  preferencias.secciones = nombres;
  if (ids && ids.length) await mueve(ids, nombre);
  else { await reordena(nombres, enOrden(datos.buzones)); await buzones(true); }
}

function menuSeccion(nombre, boton) {
  const r = boton.getBoundingClientRect();
  menu(r.right - 220, r.bottom + 4, [
    ['Copiar la sección', async () => {
      const x = await api.copiar_todos(activos().filter(b => b.seccion === nombre).map(b => b.id).concat('-'));
      if (x.error) error($('fallo'), x.error); else trabajo();
    }],
    ['Informe PDF', () => informe(nombre)], null,
    ['Subir', () => opcionesSeccion(nombre, 'subir')], ['Bajar', () => opcionesSeccion(nombre, 'bajar')],
    ['Cambiar el nombre…', () => opcionesSeccion(nombre, 'nombre')],
    ['Cambiar el color…', () => menu(r.right - 220, r.bottom + 4, COLORES.map((n, i) =>
      [n + (i === colorDe(nombre) ? ' ✓' : ''), async () => { await ponColor(nombre, i); await buzones(true); }, i]))],
    ['Quitar la sección', () => opcionesSeccion(nombre, 'quitar')],
  ]);
}

async function opcionesSeccion(nombre, que) {
  let nombres = secciones();
  const i = nombres.indexOf(nombre), lista = enOrden(datos.buzones);
  if (que === 'subir' && i > 0) [nombres[i - 1], nombres[i]] = [nombres[i], nombres[i - 1]];
  if (que === 'bajar' && i < nombres.length - 1) [nombres[i + 1], nombres[i]] = [nombres[i], nombres[i + 1]];
  if (que === 'quitar' || que === 'nombre') {
    const nuevo = que === 'quitar' ? '' : await pedirTexto('Nombre nuevo', 'Guardar', {valor: nombre});
    if (nuevo === null) return;
    if (que === 'nombre' && !nuevo) return;
    if (nuevo) await ponColor(nuevo, colorDe(nombre));  // el color va con la sección
    nombres = [...new Set(nombres.map(n => n === nombre ? nuevo : n).filter(Boolean))];
    lista.forEach(b => { if (b.seccion === nombre) b.seccion = nuevo; });
    datos.buzones.forEach(b => { if (b.seccion === nombre) b.seccion = nuevo; });
  }
  await reordena(nombres, lista);
  await buzones(true);
}

async function informe(seccionI) {
  const meses = [0, 1, 2, 3].map(n => {
    const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - n);
    return [`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`, d.toLocaleDateString('es-ES', {month: 'long', year: 'numeric'})];
  });
  const mes = await pedirTexto(`Informe de ${seccionI || 'todos los buzones'}`, 'Elegir carpeta y crear', {opciones: meses});
  if (!mes) return;
  const r = await api.informe({seccion: seccionI, mes});
  if (r.error) await preguntar('No se ha podido crear', r.error, 'Entendido', false, '');
}

/* ---- Arrastrar y soltar ---- */
let arrastrado = null; // {buzon: id} o {seccion: nombre}
let recien = new Set();  // lo recién soltado se ilumina un momento

// Mientras arrastras, la fila (o la sección entera) ya está donde va a caer, en
// transparencia, y las demás se apartan. Al soltar se guarda lo que se ve.
function arrastre(ul) {
  let llevados = [], soltado = false;
  const hijos = () => [...ul.children];
  const cabecera = li => { while (li && !li.classList.contains('grupo-t')) li = li.previousElementSibling; return li; };
  const bloque = h => { const b = [h]; while (h.nextElementSibling && !h.nextElementSibling.classList.contains('grupo-t')) b.push(h = h.nextElementSibling); return b; };
  const limpia = () => {
    llevados.forEach(x => x.classList.remove('llevado'));
    ul.querySelectorAll('.destino').forEach(x => x.classList.remove('destino'));
    ul.classList.remove('arrastrando');
    document.querySelector('.fantasma')?.remove();
  };
  // coloca lo llevado delante de «ref» y anima a los que se apartan
  const coloca = ref => {
    if (ref === llevados[0] || (llevados.at(-1).nextElementSibling === ref && llevados.every((x, i) => !i || llevados[i - 1].nextElementSibling === x))) return;
    const antes = new Map(hijos().map(x => [x, x.getBoundingClientRect().top]));
    const eran = arrastrado.buzon ? llevados.map(cabecera) : [];
    llevados.forEach(x => ul.insertBefore(x, ref));
    eran.forEach((h, i) => { // el contador de cada sección, al día
      const ahora = cabecera(llevados[i]);
      if (h !== ahora) for (const [c, n] of [[h, -1], [ahora, 1]]) { const s = c?.querySelector('.pliegue small'); if (s) s.textContent = Number(s.textContent) + n; }
    });
    if (!matchMedia('(prefers-reduced-motion: reduce)').matches) for (const x of hijos()) {
      const dy = antes.get(x) - x.getBoundingClientRect().top;
      if (dy) x.animate([{transform: `translateY(${dy}px)`}, {transform: 'none'}], {duration: 200, easing: 'cubic-bezier(.2,.8,.2,1)'});
    }
    ul.querySelectorAll('.destino').forEach(x => x.classList.remove('destino'));
    if (arrastrado.buzon) cabecera(llevados[0])?.classList.add('destino');
  };
  ul.ondragstart = e => {
    const li = e.target.closest('li[draggable="true"]');
    if (!li) return;
    const id = li.dataset.ficha;
    // si el que coges está marcado, van todos los marcados
    const ids = !id ? [] : lista_.marcados.has(id) ? [...lista_.marcados] : [id];
    arrastrado = id ? {buzon: id, ids} : {seccion: li.dataset.sec};
    soltado = false;
    // sin orden propio todavía, vale el que se está viendo
    if (datos.buzones.every(b => b.orden == null)) ul.querySelectorAll('li.buzon').forEach((x, i) => { datos.buzones.find(b => b.id === x.dataset.ficha).orden = i; });
    llevados = id ? hijos().filter(x => ids.includes(x.dataset.ficha)) : bloque(li);
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', '');
    const f = document.createElement('div');
    f.className = 'fantasma';
    const titulo = document.createElement('b'), pie = document.createElement('small');
    titulo.textContent = !id ? li.dataset.sec : ids.length > 1 ? `${ids.length} buzones` : datos.buzones.find(b => b.id === id).correo;
    pie.textContent = !id ? `Sección · ${plural(datos.buzones.filter(b => !b.archivado && b.seccion === li.dataset.sec).length, 'buzón', 'buzones')}` : 'Suéltalo donde quieras que quede';
    f.append(titulo, pie);
    document.body.append(f);
    e.dataTransfer.setDragImage(f, 24, 24);
    setTimeout(() => { // después de la foto, para que el fantasma no salga apagado
      f.style.visibility = 'hidden';
      ul.classList.add('arrastrando');
      llevados.forEach(x => x.classList.add('llevado'));
    });
  };
  const sobre = e => {
    if (!arrastrado || !ul.isConnected) return;
    e.preventDefault();
    const li = e.target.closest('#filas > li');
    // lo que aún se está moviendo no cuenta: así no baila
    if (!li || llevados.includes(li) || li.getAnimations().some(a => a.playState === 'running')) return;
    const mitad = x => { const r = x.getBoundingClientRect(); return r.top + r.height / 2; };
    if (arrastrado.seccion) {
      const h = cabecera(li);
      if (!h?.dataset.sec || h === llevados[0]) return;
      const suyo = bloque(h), r0 = h.getBoundingClientRect().top, r1 = suyo.at(-1).getBoundingClientRect().bottom;
      const baja = hijos().indexOf(llevados[0]) < hijos().indexOf(h);
      if (baja && e.clientY > (r0 + r1) / 2) coloca(suyo.at(-1).nextElementSibling);
      else if (!baja && e.clientY < (r0 + r1) / 2) coloca(h);
      return;
    }
    if (li.dataset.ficha) {
      if (li.draggable) coloca(e.clientY > mitad(li) ? li.nextElementSibling : li);
    } else if (li.dataset.sec !== undefined) {  // cabecera: arriba, al final de la anterior; abajo, el primero
      coloca(e.clientY < mitad(li) && li.previousElementSibling ? li : li.nextElementSibling);
    } else coloca(li);  // «Archivados»
  };
  const suelta = async e => {
    const que = arrastrado;
    if (!que || !ul.isConnected) return;
    e.preventDefault();
    soltado = true;
    const primero = llevados[0];
    limpia();
    arrastrado = null;
    if (que.seccion) {
      // las que el filtro esconde no se mueven de su sitio
      const vistas = hijos().map(x => x.dataset.sec).filter(Boolean);
      let k = 0;
      await reordena(secciones().map(n => vistas.includes(n) ? vistas[k++] : n), enOrden(datos.buzones));
      return buzones(true);
    }
    let antes = primero;
    while (antes && que.ids.includes(antes.dataset.ficha)) antes = antes.nextElementSibling;
    recien = new Set(que.ids);
    await mueve(que.ids, cabecera(primero)?.dataset.sec || '', antes?.dataset.ficha);
    setTimeout(() => { recien = new Set(); }, 1500);
  };
  // también en los márgenes: se guarda lo que se está viendo
  app.ondragover = sobre;
  app.ondrop = suelta;
  ul.ondragend = () => {
    const cancelado = !soltado && arrastrado;
    limpia();
    arrastrado = null;
    if (cancelado) buzones(true);  // Escape o soltar fuera: todo vuelve a su sitio
  };
}

/* ---- Adjuntos grandes ---- */
async function grandes(id) {
  const b = datos.buzones.find(x => x.id === id);
  seccion('buzones');
  pinta(`${VOLVER}<h1>Lo que más <em>ocupa</em></h1>${quien(b.correo)}<div class="tarjeta"><p class="quieta" id="cuantos" role="status">Mirando la copia…</p>
    <ul class="correos" id="correos"></ul><p class="error" id="fallo" role="alert" hidden></p>
    <button class="btn naranja ancho" id="sacar" hidden>Guardar sus adjuntos en una carpeta</button>
    <p class="quieta">Para liberar sitio en el buzón, bórralos desde tu correo o usa ${b.tipo === 'google' || b.archivado ? '«Liberar espacio»' : `<button type="button" class="liga" data-accion="liberar" data-id="${id}">Liberar espacio</button>`}. La copia los conserva según el plazo del buzón.</p></div>`);
  vuelta = {vista: 'ficha', id};
  const r = await api.grandes(id);
  if (!$('correos')) return;
  if (r.error) { $('cuantos').textContent = ''; return error($('fallo'), r.error); }
  const lista = r.correos;
  $('cuantos').textContent = lista.length ? `${plural(lista.length, 'correo', 'correos')} de más de 1 MB, el mayor primero.` : 'No hay ningún correo de más de 1 MB.';
  $('correos').innerHTML = lista.map((m, i) => `<li><input type="checkbox" data-i="${i}" ${m.adjuntos.length ? 'checked' : ''} aria-label="Marcar ${esc(m.asunto)}">
    <div><b>${tamano(m.bytes)} · ${esc(m.asunto || '(sin asunto)')}</b><small>${esc(m.de)} · ${esc(m.carpeta)}</small><small>${esc(m.adjuntos.join(', ') || 'Sin adjuntos')}</small></div></li>`).join('');
  $('sacar').hidden = !lista.length;
  $('sacar').onclick = async () => {
    const elegidos = [...$('correos').querySelectorAll('input:checked')].map(c => ({dir: lista[c.dataset.i].dir, clave: lista[c.dataset.i].clave}));
    $('fallo').hidden = true;
    const s = await api.guardar_adjuntos(id, elegidos);
    if (s.error) return error($('fallo'), s.error);
    if (s.archivos != null) $('cuantos').textContent = `${plural(s.archivos, 'archivo guardado', 'archivos guardados')} en ${s.carpeta}${s.fallos ? ` · ${s.fallos} correos no se han podido leer` : ''}.`;
  };
}

/* ---- El buzón que se va ---- */
async function archivar(id) {
  const b = datos.buzones.find(x => x.id === id);
  const meses = await pedirTexto('¿Cuánto hay que conservarlo?', 'Copiar y archivar',
    {texto: `${b.correo} ya no se va a usar.`, opciones: [['12', '1 año'], ['6', '6 meses'], ['24', '2 años'], ['60', '5 años'], ['0', 'Sin fecha']]});
  if (meses === null) return;
  let r = await api.archivar(id, Number(meses));
  if (r.falta_clave) {
    const clave = await preguntar('Contraseña', `Escribe la de ${b.correo}.`, 'Copiar y archivar', true);
    if (!clave) return;
    r = await api.archivar(id, Number(meses), clave);
  }
  if (r.error) return ficha(id, r.error);
  trabajo();
}

async function resultadoArchivo(t) {
  const r = t.resultado, bien = r.estado === 'bien';
  datos = await api.inicio();
  pinta(`<h1>${bien ? 'Buzón <em>archivado</em>' : 'No se ha <em>archivado</em>'}</h1>${quien(t.correo)}
    ${bien ? `<div class="firma hecha" aria-hidden="true"></div><p class="sub">${plural(r.correos, 'correo copiado y comprobado', 'correos copiados y comprobados')} uno a uno.</p>
      <p class="sub">Ya puedes dar de baja la cuenta en el servidor. La copia se queda en este ordenador.</p>`
    : `<div class="tarjeta">${lista((r.problemas || []).map(esc))}<p>El buzón sigue como estaba.</p></div>`}
    <div class="fila centro">${!bien && r.sin_copia != null ? '<button class="btn naranja" id="sin-copia">Archivar con la última copia</button>' : ''}<button class="btn naranja" data-accion="buzones">Hecho</button></div>`);
  if ($('sin-copia')) $('sin-copia').onclick = async () => {
    if (!await preguntar('¿La cuenta ya no existe?', 'Se archiva la última copia completa. Lo que entrara después no estará.', 'Archivar', false)) return;
    const x = await api.archivar(t.id, r.sin_copia, '', true);
    if (x.error) return ficha(t.id, x.error);
    trabajo();
  };
}

/* ---- Cambio de hosting ---- */
let resultadoComparar = null, clavesNuevas = '';
const PASOS = ['Elegir', 'Copiar', 'Subir', 'Comparar', 'Cambiar el DNS', 'Terminar'];

function clavesDe(texto) {
  const salida = {};
  for (const linea of texto.split(/\r?\n/)) {
    const m = linea.match(/^\s*([^\s;,:]+@[^\s;,:]+)[\s;,:]+(.*?)\s*$/);
    if (m) salida[m[1].toLowerCase()] = m[2];
  }
  return salida;
}

async function migracion() {
  await carga();
  seccion('recuperar');
  vuelta = {vista: 'recuperar'};
  const m = {servidor: '', puerto: '993', paso: 0, ids: [], ...preferencias.migracion};
  const los = activos().filter(b => m.ids.includes(b.id));
  if (!los.length) m.paso = 0;
  const guarda = cambios => { Object.assign(m, cambios); return guardaPreferencias({migracion: {...m}}); };
  const va = async paso => { await guarda({paso}); migracion(); };
  const claves = () => `<label class="campo">Contraseñas en el servidor nuevo, una cuenta por línea
    <textarea id="claves" class="secreta" rows="4" spellcheck="false" placeholder="ana@tuempresa.com  su-contraseña">${esc(clavesNuevas || los.map(b => b.correo + '  ').join('\n'))}</textarea></label>
    <label class="check"><input type="checkbox" id="ver"> Ver las contraseñas</label><p class="quieta">No se guardan hasta que cambies el servidor de cada buzón.</p>`;
  const cuerpo = [
    () => `<label class="campo">Servidor de correo nuevo<input type="text" id="servidor" value="${esc(m.servidor)}" placeholder="mail.tuempresa.com" spellcheck="false"></label>
      <p class="quieta">Usa un nombre que ya apunte al servidor nuevo (el que te da el proveedor), no tu dominio de siempre.</p>
      <details><summary class="enlace">Otro puerto</summary><label class="campo">Puerto (993; 143 usa STARTTLS)<input type="text" inputmode="numeric" id="puerto" value="${esc(m.puerto)}"></label></details>
      <ul class="filas">${activos().map(b => `<li><label class="check"><input type="checkbox" data-id="${b.id}" ${!m.ids.length || m.ids.includes(b.id) ? 'checked' : ''}><span>${esc(b.correo)}</span></label></li>`).join('')}</ul>
      <p class="quieta" style="margin-bottom:14px">Antes, crea en el servidor nuevo las mismas cuentas.</p><button class="btn naranja ancho" id="seguir">Empezar</button>`,
    () => `<p>Copia completa y comprobada de ${plural(los.length, 'buzón', 'buzones')}.</p><button class="btn naranja ancho" id="copiar">Copiar ahora</button><button class="btn claro ancho" data-va="2">Ya está copiado</button>`,
    () => `<p>Sube cada copia a <b>${esc(m.servidor)}</b>. No duplica lo que ya esté.</p>${claves()}<button class="btn naranja ancho" id="subir">Subir</button><button class="btn claro ancho" data-va="3">Ya está subido</button>`,
    () => `<p>Cuenta los correos en <b>${esc(m.servidor)}</b> y los compara con la última copia.</p>
      ${resultadoComparar ? `<table class="tabla"><tbody><tr><th>Buzón</th><td>Copia</td><td>Nuevo</td></tr>${resultadoComparar.map(x => `<tr><th scope="row">${esc(x.correo)}${x.problema ? `<small class="rojo">${esc(x.problema)}</small>` : x.nuevo < x.copia ? `<small class="rojo">Faltan ${miles(x.copia - x.nuevo)}</small>` : '<small>Completo</small>'}</th><td>${miles(x.copia)}</td><td>${miles(x.nuevo)}</td></tr>`).join('')}</tbody></table>` : ''}
      ${claves()}<button class="btn naranja ancho" id="comparar">Comparar</button><button class="btn claro ancho" data-va="4">Seguir</button>`,
    () => `<p><b>Cambia ahora el DNS (registro MX) en tu proveedor de dominio.</b></p><p>Si no sabes hacerlo, pídeselo a quien lleva tu web o a tu proveedor.</p>
      <ol><li>Espera unas horas a que se extienda.</li><li>Configura el correo de cada persona con el servidor nuevo.</li><li>Vuelve aquí y recoge lo que entrara en el antiguo mientras tanto.</li></ol>
      <button class="btn naranja ancho" data-va="1">Recoger lo último (copiar y subir otra vez)</button><button class="btn claro ancho" data-va="5">Ya no llega nada al antiguo</button>`,
    () => `<p>Los buzones pasan a copiarse desde <b>${esc(m.servidor)}</b>. Las copias se quedan donde están.</p>
      <p class="quieta">La primera copia desde el servidor nuevo vuelve a bajar todo: ocupará el doble. El plazo de lo borrado y la limpieza del servidor se apagan: actívalos de nuevo cuando esté todo.</p>${claves()}
      <button class="btn naranja ancho" id="cambiar">Cambiar el servidor</button><button class="btn claro ancho" id="acabar">Terminar sin cambiar</button>`];
  pinta(`${VOLVER}<h1>Cambio de <em>proveedor</em></h1>
    <ol class="pasos">${PASOS.map((p, i) => `<li class="${i === m.paso ? 'aqui' : i < m.paso ? 'hecho' : ''}"${i === m.paso ? ' aria-current="step"' : ''}>${p}</li>`).join('')}</ol>
    <div class="tarjeta">${cuerpo[m.paso]()}<p class="error" id="fallo" role="alert" hidden></p></div>
    ${m.paso ? '<div class="otras"><button type="button" class="enlace" data-va="0">Cambiar buzones o servidor</button></div>' : ''}`, false, false);
  if ($('claves')) {
    $('claves').oninput = () => { clavesNuevas = $('claves').value; };
    $('ver').onchange = () => $('claves').classList.toggle('secreta', !$('ver').checked);
  }
  for (const x of app.querySelectorAll('[data-va]')) x.onclick = () => va(Number(x.dataset.va));
  if ($('seguir')) $('seguir').onclick = async () => {
    const servidor = $('servidor').value.trim().toLowerCase(), ids = [...app.querySelectorAll('input[data-id]:checked')].map(c => c.dataset.id);
    if (!/^[a-z0-9.-]+\.[a-z0-9-]+$/.test(servidor)) return error($('fallo'), 'Escribe el servidor nuevo, por ejemplo mail.tuempresa.com.', 'servidor');
    if (!ids.length) return error($('fallo'), 'Marca algún buzón.');
    const marcados_ = activos().filter(b => ids.includes(b.id)).map(b => b.correo);
    const doble = marcados_.find((c, i) => marcados_.indexOf(c) !== i);
    if (doble) return error($('fallo'), `Marca solo uno de los dos buzones ${doble}.`);
    resultadoComparar = null;
    await guarda({servidor, ids, puerto: $('puerto').value.trim() || '993'});
    va(1);
  };
  if ($('copiar')) $('copiar').onclick = async () => {
    const r = await api.copiar_todos(m.ids);
    if (r.error) return error($('fallo'), r.error);
    await guarda({paso: 2});
    trabajo();
  };
  if ($('subir')) $('subir').onclick = async () => {
    const claves_ = clavesDe($('claves').value);
    const faltan = los.filter(b => !claves_[b.correo]);
    if (faltan.length) return error($('fallo'), 'Falta la contraseña de ' + faltan.map(b => b.correo).join(', '), 'claves');
    const r = await api.restaurar_varias({ids: los.map(b => b.id), lista: los.map(b => `${b.correo} ${claves_[b.correo]}`).join('\n'), servidor: m.servidor, puerto: m.puerto, que: 'todo'});
    if (r.error) return error($('fallo'), r.error);
    await guarda({paso: 3});
    trabajo();
  };
  if ($('comparar')) $('comparar').onclick = async () => {
    const r = await api.comparar({servidor: m.servidor, puerto: m.puerto, ids: m.ids, claves: clavesDe($('claves').value)});
    if (r.error) return error($('fallo'), r.error);
    trabajo();
  };
  const fin = async () => { clavesNuevas = ''; resultadoComparar = null; await guardaPreferencias({migracion: {servidor: '', paso: 0, ids: []}}); };
  if ($('cambiar')) $('cambiar').onclick = async () => {
    const claves_ = clavesDe($('claves').value), fallan = [];
    if (!await preguntar('¿Cambiar el servidor?', `Los ${los.length > 1 ? `${los.length} buzones` : 'datos del buzón'} pasarán a conectarse a ${m.servidor}. La próxima copia vuelve a bajar todo; lo ya copiado se queda.`, 'Cambiar')) return;
    $('cambiar').disabled = true;
    for (const b of los) {
      if (b.servidor.toLowerCase() === m.servidor) continue;
      const r = await api.cambiar_servidor(b.id, m.servidor, claves_[b.correo] || '', m.puerto);
      if (r.falta_clave) fallan.push(`${b.correo}: falta su contraseña.`);
      else if (r.error) fallan.push(`${b.correo}: ${r.error}`);
    }
    if (!$('cambiar')) return;
    $('cambiar').disabled = false;
    if (fallan.length) return error($('fallo'), fallan.join(' '));
    await fin();
    buzones();
  };
  if ($('acabar')) $('acabar').onclick = async () => { await fin(); buzones(); };
}

/* ---- Partes de la ficha ---- */
function organizar(b) {
  const dominio = b.correo.split('@')[1];
  const propone = (b.etiquetas || []).includes(dominio) || PUBLICOS.test(dominio) ? '' : `<button type="button" class="enlace" id="pon-dominio">+ ${esc(dominio)}</button>`;
  return `<div class="caja" id="organizar"><h2>Organizar</h2>
    <label class="campo">Sección<select id="o-seccion"><option value="">Sin sección</option>${secciones().map(s => `<option ${s === b.seccion ? 'selected' : ''}>${esc(s)}</option>`).join('')}<option value="+">Nueva sección…</option></select></label>
    <div class="etiquetas">${(b.etiquetas || []).map(n => `<span class="etiqueta color-${colorDe(n)}"><button type="button" data-color="${esc(n)}" data-tip="Cambiar de color">${esc(n)}</button><button type="button" data-quita="${esc(n)}" aria-label="Quitar ${esc(n)}">×</button></span>`).join('')}</div>
    <form class="pegado" id="o-nueva" novalidate><input type="text" id="o-etiqueta" maxlength="24" placeholder="Etiqueta nueva" list="o-lista" aria-label="Etiqueta nueva"><button class="btn claro">Añadir</button></form>
    <datalist id="o-lista">${todasLasEtiquetas().map(n => `<option value="${esc(n)}"></option>`).join('')}</datalist>${propone}</div>`;
}

function seguridad(b) {
  const e = b.ensayo, c = b.copia2 || {}, segunda_ = preferencias.segunda;
  return `<div class="caja"><h2>Seguridad de la copia</h2>
    <p class="${e && e.fallos ? 'estado mal' : 'quieta'}" id="ensayo" role="status">${e ? `Revisión rápida del ${dia_(e.fecha)}: ${plural(e.revisados, 'correo abierto', 'correos abiertos')}, ${e.fallos ? plural(e.fallos, 'dañado', 'dañados') : 'todos bien'}.` : 'Todavía sin revisar.'}</p>
    <div class="acciones"><button type="button" class="btn claro mini" id="ensayar">Revisión rápida (25 correos)</button>${b.ultima ? `<button type="button" class="btn claro mini" data-accion="comprobar" data-id="${b.id}">Revisar toda la copia</button>` : ''}</div>
    <p class="${c.error ? 'estado mal' : 'quieta'}">${!segunda_ ? 'Recomendado: una segunda copia en un disco USB o NAS.' : c.error ? `Segunda copia: ${esc(c.error)}` : c.fecha ? `Segunda copia al día: ${esc(fecha(c.fecha))}.` : 'La segunda copia se hará con la próxima copia.'}</p>
    ${segunda_ ? '' : '<button type="button" class="btn claro mini" data-accion="segunda">Elegir dónde</button>'}
    <label class="campo">Correos que ya no están en tu buzón<select id="conservar">${CONSERVAR.map(([v, n]) => `<option value="${v}" ${(b.conservar || 0) === v ? 'selected' : ''}>${n}</option>`).join('')}</select></label>
    <p class="quieta">Cuánto tiempo los guarda tu copia. Nada se borra solo: te avisamos aquí y decides tú. Lo que liberes con el programa no vence nunca.</p>
    ${b.conservar && b.por_vencer ? `<p class="estado mal">${plural(b.por_vencer.correos, 'correo ha pasado', 'correos han pasado')} del plazo (${pesa(b.por_vencer.bytes)}).</p><button type="button" class="btn claro mini" id="vencidos">Borrar de la copia</button>` : ''}</div>`;
}

function enlazaFicha(b) {
  const id = b.id;
  // lo de «Organizar» se guarda al momento: no hay que reponerlo tras repintar
  const olvida = () => app.querySelectorAll('#organizar [data-tocado]').forEach(c => delete c.dataset.tocado);
  const pon = async nombres => { await api.etiquetar(id, {etiquetas: nombres}); olvida(); ficha(id, '', true); };
  $('o-nueva').onsubmit = e => { e.preventDefault(); const n = $('o-etiqueta').value.trim(); if (n) pon([...(b.etiquetas || []), n]); };
  if ($('pon-dominio')) $('pon-dominio').onclick = () => pon([...(b.etiquetas || []), b.correo.split('@')[1]]);
  for (const x of app.querySelectorAll('[data-quita]')) x.onclick = () => pon(b.etiquetas.filter(n => n !== x.dataset.quita));
  for (const x of app.querySelectorAll('[data-color]')) x.onclick = async () => {
    const n = x.dataset.color, color = (colorDe(n) + 1) % 6;
    await ponColor(n, color);
    ficha(id, '', true);
  };
  $('o-seccion').onchange = async () => {
    let s = $('o-seccion').value;
    if (s === '+') s = await pedirTexto('Nueva sección', 'Crear');
    if (s !== null) await api.etiquetar(id, {seccion: s});
    olvida();
    ficha(id, '', true);
  };
  $('ensayar').onclick = async () => {
    $('ensayar').disabled = true;
    const r = await api.ensayar(id);
    if (r.error) { $('ensayar').disabled = false; $('ensayo').textContent = r.error; } else ficha(id, '', true);
  };
  if ($('vencidos')) $('vencidos').onclick = async () => {
    const v = await api.contar_vencidos(id);
    if (v.error || !v.correos) return ficha(id, v.error || 'No hay nada que borrar.', true);
    let donde = 'aqui';
    if (preferencias.segunda) donde = await pedirTexto('¿De dónde los borramos?', 'Seguir', {opciones: [['aqui', 'Solo de este ordenador'], ['dos', 'También de la segunda copia: no quedará ninguna']]});
    if (!donde) return;
    const queda = donde === 'dos' ? 'Se borran también de la segunda copia: no quedará ninguna.' : preferencias.segunda ? 'En la segunda copia se quedan.' : 'No tienes segunda copia: es la única que queda.';
    if (!await mantenido('¿Borrar de la copia?', `${plural(v.correos, 'correo', 'correos')} (${pesa(v.bytes)}) de ${b.correo} que ya no están en el buzón. ${queda} No se puede deshacer.`, 'Mantén pulsado para borrar')) return;
    const r = await api.quitar_vencidos(id, donde === 'dos', v.correos);
    ficha(id, r.error || `${plural(r.borrados, 'correo borrado', 'correos borrados')} de la copia.`, true);
  };
  $('renombrar').onclick = async () => {
    const n = await pedirTexto('Poner nombre', 'Guardar', {valor: b.nombre || '', texto: `Para reconocer ${b.correo}. Déjalo vacío para quitarlo.`});
    if (n === null) return;
    await api.renombrar(id, n);
    ficha(id, '', true);
  };
  if ($('mover')) $('mover').onclick = async () => {
    const c = await api.elegir_carpeta(b.carpeta);
    if (!c) return;
    if (!await preguntar('¿Mover la copia?', `La copia de ${b.correo} (${pesa(b.bytes)}) pasará a ${c}. La original no se quita hasta comprobar que la nueva está entera.`, 'Mover')) return;
    const r = await api.mover_copias(c, id);
    if (r.error) return ficha(id, r.error);
    trabajo();
  };
  if ($('borrar-copia')) $('borrar-copia').onclick = async () => {
    preguntaBorrar('¿Borrar la copia?', `${b.correo}${b.bytes ? ` (${pesa(b.bytes)})` : ''}. Se quita de este ordenador y no se puede deshacer. La segunda copia no se toca.`, 'Mantén pulsado para borrar',
      {nota: b.liberados ? `${plural(b.liberados, 'correo que liberaste del servidor solo está', 'correos que liberaste del servidor solo están')} aquí.` : ''}, async () => {
        const r = await api.borrar_copia(id);
        ficha(id, r.error || 'Copia borrada. El buzón ya no se repite.', true);
      });
  };
  $('conservar').onchange = async () => {
    const meses = Number($('conservar').value);
    let r = await api.conservar(id, meses);
    if (r.confirmar) {
      const si = await preguntar('Plazo para lo borrado', `Lo que ya no esté en el buzón y lleve más de ${meses} meses así quedará señalado para que lo borres tú. Ahora mismo serían ${plural(r.confirmar.correos, 'correo', 'correos')} (${pesa(r.confirmar.bytes)}).`, 'Activar');
      r = si ? await api.conservar(id, meses, true) : {};
    }
    delete $('conservar').dataset.tocado;
    ficha(id, r.error || '', true);
  };
}
