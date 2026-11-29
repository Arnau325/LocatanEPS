# Plug&Place

Plug&Place compara ubicaciones en la Unión Europea y Noruega según las necesidades de tu proyecto. Puedes ajustar prioridades y requisitos, explorar el mapa y el ranking, y comparar hasta tres zonas.

## Desplegar la aplicación

### 1. Prepara el equipo

- En Windows o macOS, instala **Docker Desktop**. En Linux, instala **Docker Engine con Docker Compose v2**. Inicia Docker y comprueba que `docker compose version` y `docker info` funcionan.
- Instala **Python 3.10 o superior** y **GNU Make**. En Windows puedes ejecutar el desplegador desde PowerShell sin instalar Make. Docker instala las dependencias de la aplicación dentro de los contenedores.

Abre la terminal en la raíz del repositorio, donde está el `Makefile`.

### 2. Configura la clave de Locatan

Si aún no existe, crea `.env` como copia de `.env.example`. Puedes hacerlo desde el explorador de archivos o con uno de estos comandos:

```bash
# Linux o macOS
test -f .env || cp .env.example .env
```

```powershell
# Windows
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Edita estas líneas en el `.env` de la raíz:

```dotenv
LOCATAN_API_KEY=tu_clave
DATA_MODE=live
NEXT_PUBLIC_USE_MOCKS=false
```

### 3. Prepara la cartografía

Hazlo una vez por directorio de datos. Puedes saltar este paso si `DATA_DIR/geography` ya contiene `geometry.geojson`, `regions.json` y `sampling.geojson`.

Revisa las [condiciones de uso y atribución de GISCO](https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units). Si las aceptas, ejecuta:

```bash
docker compose run --rm --no-deps --build -v "./data/snapshots:/geo-output" -e DATA_DIR=/geo-output -e PYTHONPATH=/app/backend api python scripts/data.py prepare-geography --accept-gisco-terms
```

Si cambiaste `DATA_DIR`, sustituye `./data/snapshots` por esa ruta en el montaje del comando.

### 4. Arranca Plug&Place

```bash
make deploy
```

Si tu ejecutable se llama `python` en lugar de `python3`, usa `make deploy DEPLOY_PYTHON=python`. En Windows, la alternativa desde PowerShell es:

```powershell
py -3 scripts/deploy.py deploy
```

Cuando la Web esté lista, abre [Plug&Place en localhost:3000](http://localhost:3000). La [documentación de la API](http://localhost:8000/docs) está en el puerto 8000. Si alguno de esos puertos está ocupado por una instancia anterior, detenla antes del despliegue. Los contenedores siguen funcionando al cerrar la terminal.

### Gestionar el despliegue

| Acción | Comando |
| --- | --- |
| Ver el estado | `docker compose ps` |
| Seguir los registros | `docker compose logs -f` |
| Detener la aplicación | `docker compose down` |

La caché SQLite se guarda en un volumen de Docker y se conserva al detener o actualizar la aplicación. Para actualizarla, ejecuta de nuevo el comando de despliegue desde la copia actualizada del repositorio.

Por defecto, la aplicación solo es accesible desde el propio equipo. Para publicarla en un servidor, configura `SITEOPTIMA_BIND=0.0.0.0`, `NEXT_PUBLIC_API_URL` con la URL pública de la API y `CORS_ALLOWED_ORIGINS` con el origen público de la web. Configura HTTPS y enruta las peticiones con un proxy inverso antes de exponer el servicio.
