# SiteOptima

SiteOptima compara regiones NUTS 2 para orientar la búsqueda de ubicaciones para centros de datos, fábricas generalistas y parques de atracciones. El dashboard permite ajustar pesos y requisitos, consultar el mapa y el ranking, revisar cada indicador y comparar hasta tres regiones.

## Arranque local

Requiere GNU Make, Node.js 22 o superior y uv. El backend usa Python 3.12 y `make bootstrap` instala las dependencias de ambos proyectos desde sus lockfiles.

```bash
make bootstrap
make demo
```

Abre [el dashboard en localhost](http://localhost:3000) o [la API interactiva](http://localhost:8000/docs). La demo funciona sin clave ni llamadas a Locatan. Incluye las 251 regiones NUTS 2 de UE-27 y Noruega con indicadores sintéticos y límites esquemáticos. Para usar límites oficiales en local, prepara antes la geografía con `make geography ARGS=--accept-gisco-terms` y reinicia. La cartografía GISCO tiene condiciones de uso no comercial y atribución. [Condiciones de GISCO](https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units)

`make dev` usa la configuración del `.env` de la raíz y arranca API y frontend. `docker compose up --build` es la alternativa con contenedores. Solo se publican puertos de loopback en esa configuración.

## Añadir la clave de Locatan

`make bootstrap` crea el `.env` de la raíz si hace falta. Si ya instalaste las dependencias, también puedes crearlo desde la plantilla.

```bash
cp -n .env.example .env
```

Edita en **el `.env` de la raíz** esta línea. El resto de valores sirve para el piloto inicial.

```dotenv
LOCATAN_API_KEY=tu_clave
```

```bash
make discover
make collect
```

El proceso local lee la clave automáticamente. `discover` inspecciona el catálogo y la cobertura. `collect` realiza un piloto pequeño con operaciones gratuitas documentadas. También puedes usar `make collect ARGS="--dry-run"` para ver el plan sin peticiones. El presupuesto de pago sigue en 0 céntimos por defecto. El frontend y la API de análisis funcionan sobre snapshots y no reciben la clave. [Precios de Locatan](https://www.locatan.com/docs/pricing)

## Snapshots

`make snapshot` verifica y genera un artefacto Parquet de demostración. Para modo real se necesitan observaciones con permiso de persistencia, una geometría oficial y un snapshot que supere los controles de calidad y cobertura del contrato de datos.

```bash
make snapshot ARGS="--mode real --observations data/staging/observations.json --confirm-data-rights --publish"
```

Una vez publicado el snapshot real, ajusta `DATA_MODE=real` en `.env`, deja `NEXT_PUBLIC_USE_MOCKS=false` y ejecuta `make dev` de nuevo. El comando de piloto no crea por sí solo un snapshot apto para puntuar.

## Pruebas y contratos

```bash
make test
make check
(cd frontend && npx --no-install playwright install chromium)
make test-e2e
make contracts
```

`make test-e2e` arranca y detiene ambos servidores en modo demostración. Si ya dispones de Chromium, puedes indicar su ruta con `PLAYWRIGHT_CHROMIUM_EXECUTABLE=/ruta/al/chromium`. La CI comprueba la compilación, las pruebas y la sincronización de OpenAPI con los tipos TypeScript.

Consulta el [contrato de datos](docs/data-dictionary.md), el [contrato HTTP](contracts/interface-v1.md) y el [estado de implementación](IMPLEMENTATION_STATUS.md).
