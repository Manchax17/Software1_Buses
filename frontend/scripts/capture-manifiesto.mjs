/** Capturas con fixtures: no acreditan integración con el backend de Juan.
 * Requiere Playwright (o PLAYWRIGHT_MODULE) y Chrome (CHROME_PATH opcional).
 * Ejecutar desde frontend después de npm run build.
 */
import { spawn } from 'node:child_process';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import assert from 'node:assert/strict';
import { manifiestoFixture } from '../src/test/fixtures/manifiesto.ts';

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright');
const output = resolve('../backend/.venv/evidencias/manifiesto');
await mkdir(output, { recursive: true });
const port = 4179;
const server = spawn(process.execPath, ['node_modules/vite/bin/vite.js', 'preview', '--host', '127.0.0.1', '--port', String(port), '--strictPort'], { windowsHide: true, stdio: 'pipe' });
let log = '';
server.stdout.on('data', (data) => { log += data; });
server.stderr.on('data', (data) => { log += data; });
const url = `http://127.0.0.1:${port}`;
let browser;
try {
  let ready = false;
  for (let i = 0; i < 60; i++) {
    if (server.exitCode !== null) throw new Error(log);
    try { ready = (await fetch(url)).ok; } catch {}
    if (ready) break;
    await new Promise((r) => setTimeout(r, 250));
  }
  assert(ready, 'Vite no inició');
  browser = await chromium.launch({ headless: true, ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : { channel: 'chrome' }) });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, deviceScaleFactor: 1 });
  const errors = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const user = { id_usuario: 77, nombre: 'Admin Prueba', correo: 'admin@example.com', rol: 'ADMINISTRADOR', estado: 'ACTIVO' };
  await page.addInitScript((user) => {
    localStorage.setItem('transporte_token', 'fixture-no-real');
    localStorage.setItem('transporte_usuario', JSON.stringify(user));
  }, user);
  let body = manifiestoFixture;
  let status = 200;
  await page.route('**/api/**', (route) => {
    const path = new URL(route.request().url()).pathname;
    return route.fulfill({ status: path === '/api/usuarios/yo' ? 200 : status, contentType: 'application/json', body: JSON.stringify(path === '/api/usuarios/yo' ? user : body) });
  });
  await page.goto(`${url}/admin/viajes/284/pasajeros`);
  await page.getByRole('table', { name: 'Pasajeros confirmados' }).waitFor();
  assert.equal(await page.getByRole('progressbar').getAttribute('value'), '70');
  await page.screenshot({ path: resolve(output, '01-escritorio-fixture.png'), fullPage: true });
  await page.getByRole('searchbox').fill('sin coincidencias');
  await page.getByText('No hay pasajeros que coincidan con la búsqueda.').waitFor();
  await page.screenshot({ path: resolve(output, '02-busqueda-vacia-fixture.png'), fullPage: true });
  await page.getByRole('searchbox').fill('');
  await page.setViewportSize({ width: 390, height: 844 });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false, 'Desbordamiento horizontal de la página móvil');
  await page.screenshot({ path: resolve(output, '03-movil-fixture.png'), fullPage: true });
  await page.setViewportSize({ width: 1440, height: 1000 });
  body = { ...manifiestoFixture, vendidos: 0, ocupacion: 0, pasajeros: [] };
  await page.reload();
  await page.getByText('Este viaje aún no tiene pasajeros con tiquetes vendidos.').waitFor();
  await page.screenshot({ path: resolve(output, '04-sin-ventas-fixture.png'), fullPage: true });
  status = 403;
  body = { detail: 'Sin permiso' };
  await page.reload();
  await page.getByRole('alert').waitFor();
  await page.screenshot({ path: resolve(output, '05-error-403-fixture.png'), fullPage: true });
  assert.deepEqual(errors, [], 'Errores JavaScript en navegador');
  console.log(`5 capturas generadas en ${output}; sin errores JavaScript ni overflow móvil.`);
} finally {
  await browser?.close();
  server.kill();
}
