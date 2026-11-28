# Estado de implementación de SiteOptima

## P0 entregado y verificado

| Área | Entrega |
| --- | --- |
| Configuración | Tres perfiles YAML con los pesos del roadmap y registro de 13 indicadores. Los selectores, criterios y umbrales de la UI salen de la API. |
| Scoring | MCDA determinista con límites versionados, cobertura mínima del 45 %, descuento conservador por criterios faltantes, rango por faltantes, requisitos en tres estados, ranking por límite inferior y explicaciones basadas en evidencia. |
| API | Diez endpoints FastAPI bajo `/api/v1`, errores uniformes, límites de petición, CORS restringido y contratos OpenAPI/JSON Schema con TypeScript generado. Los análisis recientes se mantienen en memoria hasta 128 entradas. |
| Dashboard | Configuración, mapa MapLibre, ranking, detalle con trazabilidad, gráficos y comparación de hasta tres regiones. La vista móvil alterna entre configuración/ranking, mapa y detalle. |
| Geografía | Fixture de 251 regiones (UE-27 + Noruega) y 3.012 observaciones sintéticas. Preparación local verificada de GISCO NUTS 2024 para los 28 países soportados (UE-27 + NO) con atribución y archivos separados para mapa y muestreo. |
| Pipeline | Descubrimiento, piloto puntual y regional acotados, agregaciones regionales, QA y publicación atómica de snapshots Parquet. Los análisis leen el snapshot local. |
| Infraestructura | Lockfiles, Makefile, configuración CI y Compose. Compose se comprobó con `docker compose config`. La ejecución local se validó mediante los comandos del repositorio. |

## Locatan y datos reales

La CLI lee automáticamente `LOCATAN_API_KEY` del `.env` raíz. El presupuesto de pago predeterminado es 0 y el piloto por CLI solo utiliza operaciones gratuitas. El cliente limita concurrencia y reintentos, admite `--dry-run` y reserva presupuesto para búsquedas de pago expresamente autorizadas en código. La API del dashboard no recibe la clave. [Referencia y precios de Locatan](https://www.locatan.com/docs/pricing)

Se verificaron en vivo el catálogo público (274 campos), la cobertura de España y el OpenAPI público. La cobertura de Search en España declara granos `municipi`, `barri` y `tract`. El piloto regional opera sobre coordenadas muestreadas. Cuatro indicadores tienen mapping verificado en catálogo: baja pendiente, exposición a inundación, distancia a aeropuertos y distancia a subestaciones. Queda pendiente validar respuestas de esos campos con la clave del equipo, su procedencia, vigencia y permisos de persistencia. La lectura del `.env` y el envío de la autorización se probaron con transporte simulado. [Mappings y versión del contrato](config/mappings/locatan.yaml)

Aún no hay indicadores reales publicados ni un perfil habilitado para puntuar datos reales. `DATA_MODE=real` exige un snapshot validado y requiere cobertura del perfil con evidencia material de Locatan. La demo está etiquetada permanentemente como simulada. La cartografía oficial se prepara en datos locales ignorados por Git, con atribución y condiciones de uso no comercial. Una copia limpia incluye geometría esquemática para arrancar sin red. [Condiciones de GISCO](https://ec.europa.eu/eurostat/web/gisco/geodata/statistical-units)

## Pendientes dentro del P0

1. Ejecutar el piloto autenticado con la clave del equipo, revisar la licencia de cada insumo y contrastar unidades, nulabilidad y distribución.
2. Conseguir indicadores autorizados adicionales para mejorar la cobertura con los pesos iniciales. La ingestión automática de Eurostat queda pendiente hasta confirmar las bases de la hackathon y validar series, años y correspondencias NUTS. El importador Parquet acepta observaciones normalizadas autorizadas.
3. Publicar un primer snapshot real en España y calibrar límites de utilidad, cobertura espacial y representatividad. Documentar el efecto de refinar la rejilla y medir latencia HTTP con el snapshot real. El benchmark sintético con 500 regiones dio 74 ms p95 en el motor y 322 ms p95 en el caso de uso con serialización, medidos por separado y sin HTTP.
4. Verificar el flujo sobre un entorno contenedorizado o desplegado cuando se disponga del entorno autorizado.

## Fuera del MVP

Cuentas, autenticación multiempresa, historial persistente, exportación de informes, análisis de sensibilidad, asistentes de IA, parcelas, estimaciones financieras, nuevos países con datos reales, PostGIS y despliegue externo.

## Verificación

- Python 3.12: 53 pruebas de scoring, API, contratos, Parquet, geometría y Locatan con transporte simulado. Starlette emitió un aviso de deprecación en su cliente de pruebas.
- Frontend: 3 pruebas Vitest y 2 recorridos Playwright con Chromium, incluidos los tres perfiles, el recálculo, el comparador y la vista móvil.
- Ruff, ESLint, TypeScript estricto, bytecode de Python, build de producción de Next.js y validación de Compose completados. Instalación desde lockfiles en una copia limpia.
- `make discover` consultó los endpoints públicos sin clave. `make collect` se verificó en dry-run puntual y regional. `make snapshot` construyó Parquet fixture con 19 regiones y cartografía oficial preparada en local.
