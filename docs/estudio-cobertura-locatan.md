# Disponibilidad de indicadores de Locatan y efecto en la puntuación

El 29 de noviembre de 2026 se revisaron los 18 indicadores activos del catálogo, los estados de la caché SQLite y los pesos iniciales de los perfiles. Se contrastaron los indicadores con poca evidencia mediante consultas gratuitas de `Fetch` en varios puntos de España, Francia y Alemania. Los recuentos de SQLite corresponden a puntos de muestreo con respuesta guardada. Su distribución depende de los análisis solicitados.

## Indicadores con mayor impacto

| Indicador | Evidencia observada | Decisión |
| --- | --- | --- |
| Superficie protegida | Cero mediciones válidas en SQLite. Locatan devolvió `failed` sin valor en cuatro puntos de España, incluida Cataluña. Representaba el 11,1 % del peso inicial del complejo turístico y el 6,7 % de procesos químicos. | Retirado del catálogo, los perfiles, el asesor, los requisitos y la cola de descarga. |
| Temperatura media | En 2.000 respuestas guardadas había 8 valores válidos de Cataluña, 1.981 restricciones de acceso y 11 puntos fuera de cobertura. La consulta directa devolvió valores en Barcelona y Girona, y HTTP 403 en Madrid, París y Berlín. Pesaba el 22,2 % en centros de datos hyperscale y el 15,4 % en nube regional. | Se conserva para Cataluña y se excluye del cálculo fuera de su huella gratuita documentada. |
| Distancia a aeródromos | La caché mostraba 9 valores válidos y 6.522 respuestas fuera de cobertura. Barcelona y Girona devolvieron distancias. Madrid y París quedaron fuera. Es el único criterio con peso inicial positivo en I+D digital. | Se conserva donde Locatan devuelve distancias. Una región sin criterios aplicables queda sin puntuación. |
| Carreteras y subestaciones | Había 877 y 1.814 valores válidos respectivamente, además de miles de respuestas fuera de cobertura. En Modo libre cada criterio pesaba el 28,6 %. | Se conservan dentro de su huella de cobertura. |
| Otros indicadores de cobertura limitada | Locatan devolvió valores para ferrocarril, puerto, educación superior, viviendas turísticas y agua en los puntos catalanes correspondientes. También se verificaron capacidad de red en España y recurso eólico y cobertura del suelo en varios países. | Se conservan con diagnóstico regional de cobertura. |

Locatan distingue las restricciones y los puntos fuera de cobertura de las ausencias y los fallos de consulta. En el análisis en vivo se redistribuyen los pesos proporcionalmente cuando una exclusión de cobertura o de acceso está confirmada para la región. Las consultas pendientes, los errores temporales y los datos de menor confianza siguen reduciendo la cobertura efectiva. Los requisitos explícitos sin evidencia quedan sin verificar. [Documentación de cobertura de Locatan](https://www.locatan.com/docs/concepts/coverage)

## Comprobación en la aplicación

Resultados con los pesos iniciales y la caché local, antes y después del cambio. La mediana se calcula sobre las regiones con puntuación.

| Territorio y subtipo | Regiones puntuadas | Mediana anterior | Mediana nueva |
| --- | ---: | ---: | ---: |
| España · Centro de datos hyperscale | 59/59 | 57,44 | 73,64 |
| España · Complejo turístico | 59/59 | 32,89 | 98,20 |
| Alemania · Planta de procesos químicos | 400/400 | 26,67 | 80,00 |
| España · I+D digital | 2/59 | 83,90 | 83,90 |

La puntuación se interpreta junto con los criterios que conservan peso en cada región. Una puntuación alta puede depender de pocos criterios cuando el proveedor confirma una cobertura limitada.
