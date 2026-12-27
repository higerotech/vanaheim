# Contratos de Vanaheim

* **Estado:** approved
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 02-design
* **Versión:** 0.2.3

Vanaheim no expone una API HTTP propia: sus interfaces son sockets Unix locales, el comando forzado de los hosts,
`/metrics` y los eventos de journald hacia Loki. Por eso los contratos son esquemas JSON (draft 2020-12), no
OpenAPI. Cada uno lleva su versión en el nombre, y un cambio incompatible crea un fichero nuevo (`-v2`).

| Contrato | Entre | Fichero | ADR |
|---|---|---|---|
| Protocolo local | Vör, vanaheimd, acciones y energia | [ipc-v1.schema.json](ipc-v1.schema.json) | ADR-0002 |
| Orden remota | acciones y `vanaheim-orden` en cada host | [orden-v1.schema.json](orden-v1.schema.json) | ADR-0004 |
| Lista cerrada | Instalación del Pi y de los hosts | [lista-cerrada.ejemplo.yaml](lista-cerrada.ejemplo.yaml) | ADR-0004 |
| Auditoría | acciones y energia, hacia journald y Loki | [auditoria-v1.schema.json](auditoria-v1.schema.json) | ADR-0004 y ADR-0006 |
| Métricas | Cada servicio, hacia Mimir | [metricas.md](metricas.md) | ADR-0006 |
| Trama serie URD1 | Mega y urd | [`urd/docs/02-design/contrato-serie.md`](../../../urd/docs/02-design/contrato-serie.md), sin cambios | ADR-0007 |

## Lo que se consume de Yggdrasil

**Resumen v2 de Hlidskjalf:**

- Se consume `GET /hlidskjalf/resumen`, con el esquema
  `higerotech/yggdrasil:deploy/nornas/contratos/hlidskjalf-resumen-v2.schema.json`.
- `vanaheimd` no descarta un resumen entero porque no cumpla ese esquema (AC-113):
  - ignora los campos desconocidos y, con otra versión, usa lo que entiende y avisa de ella;
  - una parte mal formada queda marcada como incompleta, y el resto sigue;
  - sin un `estado_global` válido, la cabecera es SIN DATOS;
  - una respuesta que no es JSON o pasa de 256 KB cuenta como un fallo: vale el resumen anterior hasta los 60 s.

  Las reglas completas están en el punto 6 de [ADR-0006](../adr/ADR-0006-datos-y-observabilidad.md).
- Campos que usa Vör:

  | Campo del resumen | Bloque de Vör |
  |---|---|
  | `estado_global`, `frescura` | Cabecera y antigüedad (AC-111) |
  | `wan`, `hogar` | Internet y red |
  | `hosts`, `servicios` | Nodos y servicios |
  | `alertas`, `incidentes`, `avisos` | Alertas activas |
  | `contadores` | Línea de totales |

  Los sensores de Urd los toma `vanaheimd` de `/metrics` de `urd` en el propio Pi, sin pasar por midgard (RNF-004).

**Consultas a Mimir:** solo `GET /api/v1/query_range` para la última hora con paso de 15 s (240 puntos), por la puerta
de Vanaheim (ADR-0006). Las consultas viven en el código, son fijas por tipo de elemento y se prueban contra el Mimir
real antes de cada PR. La puerta solo admite una métrica con etiquetas exactas y, como mucho, `rate`, `increase` o
`avg|max|min_over_time` de hasta 1 h. Con más de 5 por segundo contesta 429.

**Envío a Loki:** `POST /loki/api/v1/push`, con las etiquetas `host`, `servicio` y `clase` (ADR-0006), en
JSON sin comprimir (`Content-Type: application/json`) y 1 MB como máximo. Ante un 429 o un 5xx se reintenta.
