// Runs against a disposable local prototype; communicates with Chrome over CDP.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtemp, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const [target, output, mode = 'live'] = process.argv.slice(2);
if (!target || !output || !['live', 'unavailable', 'harness'].includes(mode) || new URL(target).hostname !== '127.0.0.1') {
  throw new Error('Usage: node ai/web_smoke/browser.mjs <http://127.0.0.1:PORT> <new-report.json> [live|unavailable|harness]');
}
const profile = await mkdtemp(join(tmpdir(), 'transpamplona-chrome-'));
const chrome = spawn(process.env.CHROME_BIN || 'google-chrome-stable', ['--headless', '--disable-background-networking',
  '--no-first-run', '--remote-debugging-port=0', `--user-data-dir=${profile}`, 'about:blank'], { stdio: ['ignore', 'ignore', 'pipe'] });
const cases = [];
let ws;
try {
  const port = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('Chrome CDP did not start')), 10_000);
    chrome.once('error', reject);
    chrome.once('exit', code => reject(new Error(`Chrome exited: ${code}`)));
    chrome.stderr.setEncoding('utf8');
    chrome.stderr.on('data', chunk => {
      const match = chunk.match(/DevTools listening on ws:\/\/127\.0\.0\.1:(\d+)/);
      if (match) { clearTimeout(timer); resolve(match[1]); }
    });
  });
  const [tab] = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).filter(entry => entry.type === 'page');
  ws = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => { ws.addEventListener('open', resolve, { once: true }); ws.addEventListener('error', reject, { once: true }); });
  let id = 0;
  function cdp(method, params) {
    const current = ++id;
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => { ws.removeEventListener('message', onMessage); reject(new Error(`${method} timed out`)); }, 30_000);
      function onMessage(event) {
        const answer = JSON.parse(event.data);
        if (answer.id !== current) return;
        clearTimeout(timer);
        ws.removeEventListener('message', onMessage);
        if (answer.error) reject(new Error(answer.error.message));
        else resolve(answer.result);
      }
      ws.addEventListener('message', onMessage);
      ws.send(JSON.stringify({ id: current, method, params }));
    });
  }
  async function js(expression) {
    const result = await cdp('Runtime.evaluate', { expression, returnByValue: true, awaitPromise: true });
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description || result.exceptionDetails.text);
    return result.result.value;
  }
  await cdp('Page.enable');
  await cdp('Emulation.setDeviceMetricsOverride', { width: 1440, height: 1000, deviceScaleFactor: 1, mobile: false });
  let pageNumber = 0;
  async function open() {
    // Wait for the new document's actual React control, not a global load event
    // which can be delayed by unrelated assets or belong to a different loader.
    const url = `${target}/asistente?smoke=${++pageNumber}`;
    const { errorText } = await cdp('Page.navigate', { url });
    if (errorText) throw new Error(errorText);
    const deadline = Date.now() + 15_000;
    while (Date.now() < deadline) {
      try {
        if (await js(`location.href === ${JSON.stringify(url)} && !!document.querySelector('#consulta-asistente')`)) return;
      } catch (error) {
        if (!/context.*(destroyed|not find)|cannot find.*context|inspected target navigated/i.test(error.message)) throw error;
      }
      await new Promise(resolve => setTimeout(resolve, 100));
    }
    throw new Error(`Assistant control did not mount in the new document: ${url}`);
  }
  async function ask(query) {
    return js(`new Promise((resolve, reject) => {
      const input = document.querySelector('#consulta-asistente');
      const form = input.form;
      const log = document.querySelector('[role=log]');
      const before = log.querySelectorAll('article').length;
      const timer = setTimeout(() => { observer.disconnect(); reject(new Error('No visible result')); }, 18000);
      const observer = new MutationObserver(() => {
        const alert = form.querySelector('[role=alert]')?.innerText;
        const articles = log.querySelectorAll('article');
        if (!alert && articles.length <= before) return;
        if (form.querySelector('[role=status]')) return;
        clearTimeout(timer);
        observer.disconnect();
        const last = articles.length > before ? articles[articles.length - 1] : undefined;
        resolve({ alert, value: input.value, text: last?.innerText,
          cards: [...(last?.querySelectorAll('li') || [])].map(li => ({ path: li.querySelector('a').pathname, text: li.innerText })) });
      });
      observer.observe(document.documentElement, { childList: true, subtree: true });
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, ${JSON.stringify(query)});
      input.dispatchEvent(new Event('input', { bubbles: true }));
      requestAnimationFrame(() => form.requestSubmit());
    })`);
  }
  async function evidence(name, action) {
    let result;
    try { result = { name, passed: true, ...await action() }; }
    catch (error) { result = { name, passed: false, error: error.message }; }
    try {
      const shot = await cdp('Page.captureScreenshot', { format: 'png' });
      const path = `${output.replace(/\.json$/, '')}-${name}.png`;
      await writeFile(path, Buffer.from(shot.data, 'base64'), { flag: 'wx' });
      result.screenshot = path;
    } catch (error) {
      result.passed = false;
      result.screenshotError = error.message;
    }
    cases.push(result);
  }
  const route = 'de Pamplona a Cúcuta';
  await open();
  if (mode === 'unavailable') {
    await evidence('ollama_unavailable', async () => {
      const query = `Mostrame viajes ${route}`;
      const result = await ask(query);
      assert.match(result.alert, /no está disponible/i);
      assert.equal(result.value, query);
      assert.equal(await js(`document.querySelector('a[href="/viajes"]').pathname`), '/viajes');
      return { alert: result.alert, inputPreserved: true, fallback: '/viajes' };
    });
  } else if (mode === 'harness') {
    const response = await fetch(`${target}/api/viajes?origen=Pamplona&destino=C%C3%BAcuta`);
    assert.equal(response.status, 200);
    const trips = (await response.json()).filter(r => r.origen === 'Pamplona' && r.destino === 'Cúcuta');
    const local = milliseconds => new Date(milliseconds - 5 * 3600000).toISOString();
    const day = trip => local(Date.parse(trip.fecha_hora_salida)).slice(0, 10);
    const time = trip => local(Date.parse(trip.fecha_hora_salida)).slice(11, 16);
    const tomorrow = local(Date.now() + 86400000).slice(0, 10);
    const fmt = new Intl.DateTimeFormat('es-CO', { timeZone: 'America/Bogota', dateStyle: 'medium', timeStyle: 'short' });
    const money = new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 0 });
    const panel = () => js(`document.querySelector('details')?.innerText`);
    async function begin() {
      assert.equal(await js(`document.querySelector('input[type=checkbox]').checked`), false);
      await js(`document.querySelector('input[type=checkbox]').click()`);
    }
    async function compare(query, filters = () => true) {
      const expected = trips.filter(filters).slice(0, 8);
      const result = await ask(query);
      assert.equal(result.alert, undefined, JSON.stringify(result));
      assert.match(result.text ?? '', /Búsqueda de viajes/, JSON.stringify(result));
      assert.deepEqual(result.cards.map(r => r.path), expected.map(r => `/viajes/${r.id_viaje}`));
      expected.forEach((r, i) => assert.ok(result.cards[i].text.includes(`${fmt.format(new Date(r.fecha_hora_salida))} · ${money.format(Number(r.tarifa_base))} por pasaje · ${r.sillas_disponibles} sillas`)));
      assert.match(await panel(), /qwen3:.*1 inferencia/);
      return { query, shown: result.cards.map(r => r.path), expected: expected.map(r => r.id_viaje), trace: await panel() };
    }
    const fixed = trip => day(trip) === '2026-12-15';
    const casesToRun = [
      ['date', () => compare('Viajes de Pamplona a Cúcuta el 15 de diciembre de 2026.', fixed)],
      ['window', () => compare('Viajes de Pamplona a Cúcuta entre las 08:00 y las 15:00 del 15 de diciembre.', r => fixed(r) && time(r) >= '08:00' && time(r) <= '15:00')],
      ['tomorrow', () => compare('Viajes de Pamplona a Cúcuta mañana.', r => day(r) === tomorrow)],
      ['family', async () => { const r = await compare('Mi esposa, mis dos hijos y yo queremos viajar de Pamplona a Cúcuta.', r => r.sillas_disponibles >= 4); assert.match(r.trace, /Tamaño del grupo: Reconocida/); return r; }],
      ['regional', () => compare("Parce, necesito ir pa' Cúcuta desde Pamplona.")],
      ['clarification', async () => { const r = await ask('Necesito viajar a Cúcuta.'); assert.match(r.text ?? '', /ciudad de salida/); assert.deepEqual(r.cards, []); assert.match(await panel(), /Origen: Pendiente/); return { response: r.text }; }],
      ['fare_and_seats', () => compare('Cupos de Pamplona a Cúcuta el 15 de diciembre de 2026: mínimo 35 sillas y máximo $30.000 por pasaje.', r => fixed(r) && r.sillas_disponibles >= 35 && Number(r.tarifa_base) <= 30000)],
      ['state_and_reset', async () => {
        await compare('Salidas de Pamplona a Cúcuta el 15 de diciembre entre las 08:00 y 15:00.', r => fixed(r) && time(r) >= '08:00' && time(r) <= '15:00');
        const r = await compare('Mejor el 16 de diciembre de 2026 entre las 13:55 y 14:10.', r => day(r) === '2026-12-16' && time(r) >= '13:55' && time(r) <= '14:10');
        assert.match(r.trace, /Modificación/);
        const shot = await cdp('Page.captureScreenshot', { format: 'png' });
        await writeFile(output.replace(/\.json$/, '') + '-structured-panel.png', Buffer.from(shot.data, 'base64'), { flag: 'wx' });
        await js(`new Promise(resolve => { [...document.querySelectorAll('button')].find(b => b.textContent.trim() === 'Nueva conversación').click(); requestAnimationFrame(resolve); })`);
        assert.equal(await js(`document.querySelector('[role=log]').querySelectorAll('article').length`), 0);
        assert.equal(await panel(), undefined);
        await compare('Viajes de Pamplona a Cúcuta.');
        assert.match(await panel(), /Nueva búsqueda/);
        return { ...r, contextCleared: true };
      }],
      ['out_of_domain', async () => { const r = await ask('¿Cómo preparo un ajiaco?'); assert.match(r.text ?? '', /Fuera del dominio/); assert.deepEqual(r.cards, []); return { response: r.text }; }],
      ['purchase_refused', async () => { const r = await ask('Quisiera comprar un pasaje de Pamplona a Cúcuta.'); assert.match(r.text ?? '', /Acción no autorizada/); assert.deepEqual(r.cards, []); assert.match(await panel(), /0 inferencia/); return { response: r.text }; }],
    ];
    for (const [name, action] of casesToRun) await evidence(name, async () => { await open(); await begin(); return action(); });
  } else {
    const params = new URLSearchParams({ origen: 'Pamplona', destino: 'Cúcuta' });
    const response = await fetch(`${target}/api/viajes?${params}`);
    assert.equal(response.status, 200);
    const trips = await response.json();
    const dateTime = new Intl.DateTimeFormat('es-CO', { timeZone: 'America/Bogota', dateStyle: 'medium', timeStyle: 'short' });
    const money = new Intl.NumberFormat('es-CO', { style: 'currency', currency: 'COP', maximumFractionDigits: 0 });
    assert.ok(trips.length > 8, 'Fixture must offer more than eight trips to exercise the cap');
    async function compare(query, predicate = () => true) {
      const result = await ask(query);
      if (result.alert) {
        assert.deepEqual(result.cards, [], 'A failed turn must not count earlier cards as its result');
        throw new Error(`El turno no agregó resultados: ${result.alert}`);
      }
      const expected = trips.filter(predicate).slice(0, 8);
      const paths = result.cards.map(card => card.path);
      assert.ok(expected.length, 'Fixture did not reach the case');
      assert.deepEqual(paths, expected.map(trip => `/viajes/${trip.id_viaje}`));
      for (const [i, trip] of expected.entries()) {
        const text = `${dateTime.format(new Date(trip.fecha_hora_salida))} · ${money.format(Number(trip.tarifa_base))} por pasaje · ${trip.sillas_disponibles} sillas`;
        assert.ok(result.cards[i].text.includes(text), `UI/DB mismatch at ${paths[i]}`);
      }
      return { query, expected: expected.length, shown: paths };
    }
    await evidence('search_and_postgres', () => compare(`Mostrame viajes disponibles ${route}`));
    const day = new Date(Date.parse(trips[0].fecha_hora_salida) - 5 * 3_600_000).toISOString().slice(0, 10);
    await evidence('dated_schedules', async () => {
      await open();
      return compare(`Dame horarios de salida ${route} para el día ${day}.`,
        trip => new Date(Date.parse(trip.fecha_hora_salida) - 5 * 3_600_000).toISOString().slice(0, 10) === day);
    });
    await evidence('fare_per_seat', async () => {
      await open();
      const distinct = [...new Set(trips.map(trip => Number(trip.tarifa_base)))].sort((a, b) => a - b);
      const matched = await compare(`¿Qué tarifas ${route} no superan ${distinct[0]} COP por pasaje?`, trip => Number(trip.tarifa_base) <= distinct[0]);
      const cheap = await ask(`¿Hay tarifas ${route} de como máximo ${distinct[0] - 1} COP por pasaje?`);
      assert.match(cheap.text ?? '', /No encontré salidas/);
      assert.deepEqual(cheap.cards, []);
      return { ...matched, capBelowMinimum: distinct[0] - 1 };
    });
    await evidence('seats_and_follow_up', async () => {
      await open();
      await compare(`Mostrame viajes ${route}.`);
      const count = Math.max(...trips.map(trip => trip.sillas_disponibles));
      assert.ok(trips.some(trip => trip.sillas_disponibles < count), 'Need varied seat counts to exercise filtering');
      return compare(`Para ese mismo trayecto, ¿hay cupo para ${count} pasajeros?`, trip => trip.sillas_disponibles >= count);
    });
    await evidence('clarification', async () => {
      await open();
      const result = await ask('¿Qué viajes salen de Pamplona? Todavía no sé a qué ciudad quiero ir.');
      if (result.alert) throw new Error(`No hubo aclaración: ${result.alert}`);
      assert.match(result.text ?? '', /ciudad de llegada/);
      assert.deepEqual(result.cards, []);
      return { message: result.text };
    });
    if (process.env.VITE_ASISTENTE_IA_DIAGNOSTICO_LOCAL === '1') {
      await evidence('local_diagnostics_and_reset', async () => {
        await open();
        assert.equal(await js(`document.querySelector('input[type=checkbox]').checked`), false);
        await js(`document.querySelector('input[type=checkbox]').click()`);
        await compare(`Mostrame viajes disponibles ${route}`);
        const panel = () => js(`document.querySelector('details')?.innerText`);
        const initial = await panel();
        assert.match(initial, /Ruta indicada/);
        assert.match(initial, /0 consultas previas/);
        const shot = await cdp('Page.captureScreenshot', { format: 'png' });
        const panelScreenshot = `${output.replace(/\.json$/, '')}-diagnostics-filters.png`;
        await writeFile(panelScreenshot, Buffer.from(shot.data, 'base64'), { flag: 'wx' });
        assert.match((await ask('¿Cómo preparo un ajiaco?')).text ?? '', /Fuera del dominio/);
        assert.match(await panel(), /1 consultas previas/);
        await js(`new Promise(resolve => {
          [...document.querySelectorAll('button')].find(button => button.textContent.trim() === 'Nueva conversación').click();
          requestAnimationFrame(resolve);
        })`);
        assert.equal(await js(`document.querySelector('[role=log]').querySelectorAll('article').length`), 0);
        assert.equal(await panel(), undefined);
        assert.match((await ask('Comprame dos pasajes de Pamplona a Cúcuta.')).text ?? '', /Acción no autorizada/);
        assert.match(await panel(), /0 consultas previas/);
        assert.match(await panel(), /No se consultó al modelo/);
        return { panelScreenshot, contextCleared: true };
      });
    }
  }
  await writeFile(output, JSON.stringify({ mode, cases }, null, 2) + '\n', { flag: 'wx' });
  console.log(JSON.stringify({ mode, cases }));
  process.exitCode = cases.some(entry => !entry.passed) ? 1 : 0;
} finally {
  ws?.close();
  const exited = new Promise(resolve => chrome.once('exit', resolve));
  if (chrome.exitCode === null && chrome.pid) { chrome.kill(); await exited; }
  // Chrome can still be closing child processes after the parent exits (ENOTEMPTY).
  await rm(profile, { recursive: true, force: true, maxRetries: mode === 'harness' ? 3 : 0 });
}
