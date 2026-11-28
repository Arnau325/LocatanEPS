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

## Despliegue portable

El despliegue con contenedores funciona en Windows, macOS y Linux con Python 3.10 o superior, Docker Engine/Desktop y Docker Compose v2. El script crea `.env` desde `.env.example` si todavía no existe, construye las imágenes, levanta los servicios y espera a que la API y la web respondan:

```bash
python scripts/deploy.py
```

En Windows también puedes usar `py scripts/deploy.py`. Otros comandos disponibles son `status`, `logs` y `stop`, por ejemplo `python scripts/deploy.py logs`. El modo predeterminado es `fixture`; para `live`, configura `DATA_MODE=live`, `LOCATAN_API_KEY` y prepara la geografía en `DATA_DIR` antes de desplegar. La clave se entrega solo al contenedor de API.

Por defecto, Docker publica la aplicación solo en el propio equipo (`localhost:3000` y `localhost:8000`). Para un servidor accesible desde Internet, configura `SITEOPTIMA_BIND=0.0.0.0`, los puertos que necesites, `NEXT_PUBLIC_API_URL` con la URL pública de la API y `CORS_ALLOWED_ORIGINS` con el origen público de la web. Termina TLS HTTPS y enruta las peticiones con un proxy inverso; el script no crea DNS ni certificados. No expongas el puerto de la API directamente sin esa configuración.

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

Para consultar Locatan al ejecutar cada análisis, configura `DATA_MODE=live` y `LOCATAN_API_KEY` en el `.env` de la raíz, prepara la geografía oficial con `make geography ARGS=--accept-gisco-terms` y arranca `make dev`. El mapa abre con la UE-27 y Noruega. Puedes analizar el conjunto, solo la UE-27 o uno de los 28 países del catálogo.

Cada solicitud consulta únicamente los puntos del territorio elegido y los campos de los criterios con peso positivo y de los requisitos introducidos. El análisis puntúa las regiones NUTS 3 y obtiene la puntuación NUTS 2 a partir de la media de sus subregiones con puntuación. Parte de una cuadrícula de 100 km. Si supera el límite de 2.000 puntos, agrupa áreas de muestreo y mantiene al menos un punto por región con geometría de muestreo. Los resultados de territorios extensos tienen entonces menor resolución.

El análisis lee los datos de una caché SQLite y encola los puntos y campos pendientes con prioridad. Mientras el mapa del análisis esté visible, consulta los datos guardados cada cinco segundos y actualiza los colores con los mismos criterios y pesos. Las regiones por debajo del 45 % de cobertura quedan sin puntuación; por debajo del 70 %, la puntuación se ajusta a la baja y el panel lateral avisa de la incertidumbre. El mapa identifica las descargas pendientes y muestra la fecha de consulta del último dato utilizado.

El proceso de descarga arranca en segundo plano con la API en modo `live`. Prioriza España, Francia y Alemania antes de continuar con el resto del catálogo. Consulta un solo indicador por lote, con hasta cuatro puntos, hasta ocho lotes simultáneos por defecto y un plazo de 55 segundos por intento. `LOCATAN_LIVE_MAX_CONCURRENCY` permite ajustar la concurrencia (de 1 a 20). Los errores transitorios se reintentan progresivamente y el proceso respeta el intervalo indicado por Locatan al responder HTTP 429.

La caché local se guarda en `DATA_DIR/locatan-cache.sqlite3`. Puedes elegir otra ubicación con `LOCATAN_CACHE_PATH`. Docker Compose la conserva en el volumen `locatan-cache`. Los valores válidos se programan para actualización a los 30 días y siguen disponibles otros siete días mientras se renuevan, siempre sujetos a los filtros de calidad de cada indicador. Los estados de ausencia o falta de cobertura se vuelven a consultar al cabo de un día.

El modo `live` usa la geografía preparada sin requerir un snapshot de observaciones. El modo `real` conserva el flujo de análisis sobre snapshots publicados y `make demo` usa datos simulados.

El comando `make collect` para preparar snapshots sigue centrado en los pilotos NUTS 2 de España para fábricas, centros de datos y parques de atracciones. Con la geografía oficial ya preparada, puedes previsualizar la recogida nacional o consultar primero Cataluña:

```bash
make collect ARGS="--country ES --dry-run"
make collect ARGS="--country ES --region ES51 --step-km 100 --output data/staging/cataluna.json"
```

Cada ejecución genera un archivo de observaciones y otro con el sufijo `.coverage.json`. El informe indica qué fuentes y licencias devolvió Locatan y por qué faltan datos. El inventario conserva las licencias y atribuciones proporcionadas por Locatan. `--profile` permite acotar la recogida a `factory_locatan`, `data_center_locatan` o `theme_park_locatan`. Para la actualización nacional, usa `--country ES --output data/staging/observations.json`.

`make snapshot` verifica y genera un artefacto Parquet de demostración. Para modo real se necesitan observaciones con permiso de persistencia, una geometría oficial y un snapshot que supere los controles de calidad y cobertura del contrato de datos.

```bash
make snapshot ARGS="--mode real --observations data/staging/observations.json --confirm-data-rights --publish"
```

Una vez publicado el snapshot real, ajusta `DATA_MODE=real` en `.env`, deja `NEXT_PUBLIC_USE_MOCKS=false` y ejecuta `make dev` de nuevo. El comando de piloto no crea por sí solo un snapshot apto para puntuar.

Si ningún perfil reúne datos suficientes, el comando guarda el informe del intento y conserva el snapshot activo. Para una primera carga puedes añadir `--diagnostic` a la publicación real y abrir el mapa con las carencias de cada región.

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
