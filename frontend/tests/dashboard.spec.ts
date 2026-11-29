import { expect, test } from '@playwright/test';

test('UI limpia con hover en opciones, modo solo mapa, sostenibilidad 17,5 % y errores de carga solo en detalles', async ({ page }) => {
  test.setTimeout(60_000);
  const runtimeErrors: string[] = [];
  page.on('pageerror', (error) => runtimeErrors.push(error.message));
  await page.goto('/');

  await expect(page.getByText('Modo demostración', { exact: true })).toBeVisible({ timeout: 30000 });
  // Las cabeceras excesivamente descriptivas ya no existen
  await expect(page.getByText('Evalúa dónde ubicar tu próxima instalación.')).toHaveCount(0);
  await expect(page.getByText('Configura el análisis para ver la idoneidad regional.')).toHaveCount(0);
  await expect(page.getByText('Evaluación preliminar para orientar el estudio de ubicaciones.')).toHaveCount(0);

  await expect(page.getByRole('combobox', { name: 'Territorio' })).toHaveValue('EU27_NO');
  await expect(page.getByRole('combobox', { name: 'Subtipo de actividad' })).toHaveValue('regional_cloud');

  // Información de opciones oculta por defecto y visible al hacer hover
  const sustPopover = page.locator('.hover-popover', { hasText: /Equilibrio .* operativa/ });
  await expect(sustPopover).toBeHidden();
  await page.locator('.sustainability-card').hover();
  await expect(sustPopover).toBeVisible();
  await page.locator('.topbar').hover();

  const sustSwitch = page.getByRole('switch', { name: 'Incluir criterios de sostenibilidad y energías renovables' });
  await expect(sustSwitch).toHaveAttribute('aria-checked', 'true');
  await expect(page.locator('.sust-status-pill')).toHaveText('17,5 %');

  // Ficha metodológica compacta en acordeón
  await page.getByText('Datos no medibles y limitaciones', { exact: false }).click();
  await expect(page.getByText(/Capacidad eléctrica disponible por nudo/)).toBeVisible();

  const map = page.getByTestId('region-map');
  const canvas = map.locator('canvas');
  await expect(canvas).toBeVisible();
  const pathsBefore: string[] = [];
  page.on('request', (request) => { if (new URL(request.url()).pathname.endsWith('/regions')) pathsBefore.push(request.url()); });
  const before = await canvas.screenshot();

  await page.getByRole('button', { name: 'Ejecutar análisis' }).click();
  const ranking = page.getByRole('list', { name: 'Ranking de regiones' });
  await expect(ranking.getByRole('listitem')).toHaveCount(251);
  const score = ranking.locator('.score-chip').first();
  const previousTop = await ranking.getByRole('button').first().innerText();
  await expect(score).not.toHaveText('—');
  await expect(ranking.locator('.sust-pill').first()).toBeVisible();
  await expect.poll(async () => before.equals(await canvas.screenshot())).toBe(false);
  expect(pathsBefore).toEqual([]);

  // Selector de capa sostenible en el mapa
  const mapLayerGroup = page.getByRole('group', { name: 'Capa del mapa' });
  await expect(mapLayerGroup).toBeVisible();
  await mapLayerGroup.getByRole('button', { name: 'Sostenibilidad' }).click();
  await expect(page.getByText('🌱 Sostenibilidad · puntuación')).toBeVisible();
  await mapLayerGroup.getByRole('button', { name: 'Idoneidad' }).click();

  await ranking.getByRole('button').first().click();
  await expect(page.getByTestId('nuts3-drilldown')).toBeVisible();
  const detail = page.getByRole('region', { name: 'Detalle regional' });
  await expect(detail.getByText('Base operativa')).toBeVisible();
  await expect(detail.getByText('Sostenibilidad y renovables')).toBeVisible();
  await expect(detail.getByText('Fuentes y calidad de los datos', { exact: true })).toBeVisible();
  await expect(detail.getByRole('heading', { name: 'Verificaciones pendientes en parcela' })).toBeVisible();

  // Modo "Solo mapa": botón con indicador [M] y atajo de teclado M / Esc
  const soloMapaBtn = page.getByRole('button', { name: 'Solo mapa' });
  await expect(soloMapaBtn.locator('kbd')).toHaveText('M');
  await soloMapaBtn.click();
  await expect(page.locator('.sidebar')).toBeHidden();
  await expect(page.locator('.topbar')).toBeHidden();
  await expect(detail).toBeHidden();
  await expect(page.locator('.map-legend')).toBeHidden();
  await expect(canvas).toBeVisible();
  await page.getByRole('button', { name: 'Mostrar paneles' }).click();
  await expect(page.locator('.sidebar')).toBeVisible();
  await expect(detail).toBeVisible();

  // Atajo de teclado 'm' para entrar y salir del modo Solo mapa
  await page.keyboard.press('m');
  await expect(page.locator('.sidebar')).toBeHidden();
  await expect(page.getByRole('button', { name: 'Mostrar paneles' }).locator('kbd')).toHaveText('M');
  await page.keyboard.press('m');
  await expect(page.locator('.sidebar')).toBeVisible();

  await detail.getByRole('button', { name: 'Añadir al comparador' }).click();
  await ranking.getByRole('checkbox').nth(1).check();
  await ranking.getByRole('checkbox').nth(2).check();
  await expect(ranking.getByRole('checkbox').nth(3)).toBeDisabled();
  await page.getByRole('button', { name: 'Comparar regiones (3/3)' }).click();
  const comparison = page.getByRole('region', { name: 'Comparador de regiones' });
  await expect(comparison.getByRole('table')).toBeVisible();
  await expect(comparison.getByText('🌱 Sostenibilidad y renovables / 100')).toBeVisible();
  await comparison.getByRole('button', { name: 'Cerrar comparador' }).click();

  // Desactivar el interruptor de sostenibilidad (OFF) y recalcular con override experto
  await page.getByRole('button', { name: 'Configuración', exact: true }).click();
  await sustSwitch.click();
  await expect(sustSwitch).toHaveAttribute('aria-checked', 'false');
  await expect(page.locator('.sust-status-pill')).toHaveText('OFF');

  await page.getByText('Ajuste experto').click();
  await expect(page.getByRole('spinbutton', { name: 'Superficie de suelo llano' })).toBeVisible();
  await page.getByRole('slider', { name: 'Distancia a subestaciones' }).press('Home');
  await expect(page.locator('.origin-badge.manual').first()).toBeVisible();
  await page.getByRole('button', { name: 'Recalcular análisis' }).click();
  await expect(ranking.getByRole('button').first()).not.toHaveText(previousTop);
  await expect(ranking.locator('.sust-pill')).toHaveCount(0);

  // Inyectar un error de carga en la respuesta para verificar que aparece en Detalles (NUTS 2) y no en el mapa
  await page.route('**/v1/analyses', async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    if (Array.isArray(body.results) && body.results.length > 0) {
      body.results[0].coverage_diagnostics = ['grid_substation_distance:failed:fetch_error_timeout'];
    }
    await route.fulfill({ response, json: body });
  });
  await page.route('**/v1/analyses/*/regions/*', async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    body.coverage_diagnostics = ['grid_substation_distance:failed:fetch_error_timeout'];
    await route.fulfill({ response, json: body });
  });

  await page.getByRole('button', { name: 'Configuración', exact: true }).click();
  await page.getByRole('button', { name: 'Recalcular análisis' }).click();
  await ranking.getByRole('button').first().click();
  await detail.getByText(/Datos pendientes o no disponibles/).click();
  await expect(detail.getByText(/La fuente tardó demasiado en responder/)).toBeVisible();
  await page.unrouteAll({ behavior: 'ignoreErrors' });

  await page.getByRole('button', { name: 'Configuración', exact: true }).click();
  await page.getByRole('combobox', { name: 'Territorio' }).selectOption('ES');
  await page.getByRole('group', { name: 'Nivel territorial del mapa' }).getByRole('button', { name: 'Subregiones' }).click();
  await expect(page.getByRole('combobox', { name: 'Nivel territorial' })).toHaveValue('3');
  await page.getByText('Ajuste experto').click();
  await page.getByRole('spinbutton', { name: 'Capacidad eléctrica del nodo cercano' }).fill('20');
  await page.getByRole('spinbutton', { name: 'Superficie de suelo llano' }).fill('60');
  await page.getByRole('spinbutton', { name: 'Exposición regional a inundación' }).fill('0');
  await page.getByRole('button', { name: 'Recalcular análisis' }).click();
  await expect(ranking.getByRole('listitem')).toHaveCount(59);
  await expect(ranking.getByText('Incompatible', { exact: true }).first()).toBeVisible();
  await expect(runtimeErrors).toEqual([]);
});

test('diferencia subtipos en Planta industrial y Ocio/Turismo (Hotel/Resort) y soporta vista móvil', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/');
  await page.getByRole('combobox', { name: 'Territorio' }).selectOption('NO');
  await page.getByRole('combobox', { name: 'Instalación' }).selectOption('factory');
  await page.getByRole('combobox', { name: 'Subtipo de actividad' }).selectOption('food_beverage');
  await page.getByRole('button', { name: 'Ejecutar análisis' }).click();
  await expect(page.getByRole('list', { name: 'Ranking de regiones' })).toBeVisible();
  await page.getByRole('button', { name: 'Configuración', exact: true }).click();
  await page.getByRole('combobox', { name: 'Sector' }).selectOption('tourism');
  await expect(page.getByRole('combobox', { name: 'Instalación' })).toHaveValue('theme_park');
  await page.getByRole('combobox', { name: 'Subtipo de actividad' }).selectOption('water_park');
  await page.getByRole('button', { name: 'Recalcular análisis' }).click();
  await expect(page.getByRole('list', { name: 'Ranking de regiones' }).getByRole('listitem')).toHaveCount(7);
  await page.getByRole('button', { name: 'Mapa', exact: true }).click();
  await expect(page.getByText(/Ocio y turismo de gran formato \(Parque acuático\) · .*puntuadas/)).toBeVisible();
  await expect(page.getByTestId('region-map').locator('canvas')).toBeVisible();
  await page.getByRole('button', { name: 'Configuración y ranking' }).click();
  await page.getByRole('list', { name: 'Ranking de regiones' }).getByRole('button').first().click();
  await expect(page.getByRole('region', { name: 'Detalle regional' })).toBeVisible();
});
