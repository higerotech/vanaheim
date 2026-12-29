# ADR-0006: Datos y observabilidad: puertas mínimas hacia Mimir y Loki, Gná ligero y SQLite en la SD

* **Estado:** accepted (Gate 1, Jeremi, 2026-12-25)
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 02-design
* **Versión:** 1.3.2 (revisión del 2026-12-28, T-021)
* **ID:** ADR-0006
* **Supersede / Superseded-by:** —
* **Controles OWASP afectados:** A01 (control de acceso), A02 (configuración), A09 (registro y monitorización)
* **Requisitos:** US-003 (AC-020 a AC-024), US-013 (AC-131), AC-234, RNF-002, RNF-005, RNF-104, RNF-108, RNF-109,
  Urd RF09 y RNF03, THR-007, THR-009

## Contexto

Infraestructura de Yggdrasil observada en midgard el 2026-12-25:

- **Mimir (Prometheus 3.14):** sin puertos publicados y con `--web.enable-lifecycle`. Quien lo alcance puede apagarlo
  con `POST /-/quit`.
- **Loki:** recibe a nidavellir por `loki-puerta`, un socat que solo admite un rango de origen
  (`LOKI_EMISORES=192.0.2.2/32`) y reenvía toda la API de Loki, lectura incluida. Retiene 90 días.
- **Nornas** sirve el resumen v2 en `192.0.2.1:1880/hlidskjalf/resumen`, con token.
- **Alertmanager** y **Sleipnir** sin puertos publicados (ver ADR-0004).
- **En nidavellir, Gná es Grafana Alloy,** con `mem_limit` de 256 MB. Solo él supera el presupuesto completo del Pi.

Los requisitos piden:

- gráficas de la última hora de Mimir en Vör (AC-131);
- las métricas de cada servicio en Mimir (AC-021);
- los eventos y la auditoría en Loki, con 400 días para la auditoría y para los eventos confidenciales (AC-234 y la
  clasificación de datos);
- reanudar sin pérdida si Loki cae (AC-234);
- 50 MB al día o menos de escrituras en la SD (AC-013).

## Decisión

1. **Puerta de Vanaheim en midgard:** un nginx en el compose de yggdrasil, con `read_only`, `cap_drop: ALL`, 64 MB y
   el digest fijado. Tiene dos servidores, y los dos admiten solo a `192.0.2.171`:

   | Escucha | Admite | Hacia | Todo lo demás |
   |---|---|---|---|
   | `192.0.2.1:9090` | `GET /api/v1/query` y `GET /api/v1/query_range`, con consultas sencillas | `mimir:9090` | 403 |
   | `192.0.2.1:3101` | `POST /loki/api/v1/push`, en JSON sin comprimir y 1 MB como máximo | `loki:3100` | 403; más de 1 MB, 413 |

   Desde la red, el Pi **lee Mimir sin poder apagarlo** y **escribe en Loki sin poder leerlo**. Así, un Pi
   comprometido no saca de Loki los eventos de puertas ni la auditoría (MU-008). La `loki-puerta` de nidavellir no se
   toca.

   Precisiones del X1 de T-031 (Jeremi, 2026-12-26):
   - **Red:** llega a Mimir por una red propia que solo comparten las dos, y a Loki por `yggdrasil_loki_entrada`. No
     alcanza a Grafana, Alertmanager ni al resto de `heimdall`.
   - **Origen:** la IP admitida sale del `.env` de midgard. Sin ella, la puerta arranca y no deja entrar a nadie.
   - **Consultas:** 5 por segundo, con ráfagas de 10, y 10 s de plazo, para que un fallo del Pi no sature Mimir. Lo que
     pase del límite recibe un 429. Los envíos a Loki no se limitan aquí: ya lo hace Loki.
   - **Reinicios:** resuelve `mimir` y `loki` en cada petición, no solo al arrancar, y arranca aunque no estén.
   - **Vecino ARP fijo del Pi (THR-026):** se aplica sin recargar la red de midgard y queda guardado para los arranques.
     La MAC se toma de la reserva de dnsmasq del propio midgard y no se publica. No protege de quien clone también la
     MAC, y si se cambia la placa del Pi hay que repetir la instalación.

   Cambios al construirla (Jeremi, 2026-12-26 y 2026-12-27). La segunda revisión tumbó Mimir y Loki con peticiones que
   la puerta dejaba pasar, así que ahora también limita qué se pide:
   - **Consultas sencillas:** una métrica con etiquetas exactas (`=`) y, como mucho, una función de tiempo (`rate`,
     `increase`, `avg_over_time`, `max_over_time` o `min_over_time`) de hasta 1 h. Los parámetros son `query`, `start`,
     `end`, `step`, `time` y `timeout`. Lo demás da 403: operadores, agregaciones, regex, subconsultas y funciones
     anidadas. Lo que Vör necesite más complejo se calcula con una regla de grabación en yggdrasil, y él lee el resultado.
   - **Envíos en JSON sin comprimir:** con `Content-Encoding`, protobuf u otro tipo, 403. Un envío comprimido de 1 MB se
     convierte en mucho más dentro de Loki.
   - **Envíos grandes a la vez:** caben unos 2 MB en vuelo; lo que no cabe recibe un 500, y con más de 64 envíos a la vez,
     un 429. Quien envía tiene que reintentar.
   - **Mimir** limita cada consulta a 500 000 muestras y 30 s, y pasa de 512 a 768 MB.
   - **Configuración:** la puerta aplica sola sus ficheros nuevos en 30 s. Si no valen, sigue con los anteriores.
   - **Vecino fijo:** un temporizador lo repone cada minuto, porque un corte de cable lo borra. Además pide
     `dhcp-broadcast` en dnsmasq: sin esa opción, la respuesta de DHCP al Pi suelta el vecino.
   - **Queda abierto:** cientos de MB de registros normales seguidos todavía pueden tumbar Loki. Se cierra en yggdrasil
     (HIG-328) antes de que Gná empiece a enviar (T-040).
2. **Etiquetas de Loki**, de cardinalidad baja y fija:
   - `host="vanaheim"`;
   - `servicio`: `acciones`, `energia`, `urd`, `vanaheimd` o `radio`;
   - `clase`: `publica`, `interna` o `confidencial`, según la clasificación de datos.

   El detalle va en el cuerpo JSON de cada línea, nunca en etiquetas.
3. **Retención por flujo en Loki:** `retention_stream` con `{host="vanaheim", clase="confidencial"}` a 9600 h (400
   días). El resto sigue en 90 días. Es la auditoría y, cuando lleguen, los eventos de puertas y movimiento.
4. **Gná del Pi:** un binario de Rust de unos 5 MB que:
   - sigue el journal de las unidades `vanaheim-*` y `urd`;
   - toma solo los registros con el campo `VANAHEIM_CLASE`, que los servicios escriben con `sd_journal` nativo;
   - los envía a Loki por lotes, cada 5 s o cada 500 líneas, en JSON sin comprimir y sin pasar de 1 MB por lote;
   - reintenta si la puerta contesta 429 o 5xx;
   - guarda su **cursor de journald** en `/var/lib/vanaheim-gna/cursor` solo tras un envío confirmado.

   Si Loki o midgard caen, los eventos esperan en el journal persistente (ADR-0003) y Gná reanuda desde el cursor
   (AC-234). Se reutiliza el nombre Gná porque cumple el mismo papel que en nidavellir.
5. **Métricas:** cada servicio publica `/metrics` en su puerto (9472 a 9476), y el cortafuegos del Pi solo deja entrar
   a midgard. En yggdrasil se añaden:
   - los objetivos de Prometheus con `host="vanaheim"`;
   - una alerta de servicio caído por puerto, a los 5 min (AC-022), con pruebas de promtool probadas contra el Mimir
     real.

   El catálogo de métricas está en [contratos/metricas.md](../contratos/metricas.md).
6. **Lecturas de `vanaheimd`:**
   - **Resumen de Hlidskjalf:** el token vive en `/etc/vanaheim/hlidskjalf.token`, de `root:vanaheim` con modo 640.
     Se pide cada 5 s con 3 s de plazo, y si el resumen tiene más de 60 s o no responde, se marca la antigüedad
     (AC-111 y RNF-108). Sigue el esquema v2 de yggdrasil
     (`deploy/nornas/contratos/hlidskjalf-resumen-v2.schema.json`), con las reglas de abajo para lo que se aparte de él.
     Desde T-021 trae también el túnel PIA y, por host, CPU, RAM, última actualización y respaldos. Son opcionales: un Nornas
     anterior no los manda y eso no deja incompleto el resumen.
   - **Mimir:** solo bajo demanda, cuando una sesión de Vör abre un detalle, y con una caché de 30 s compartida entre
     sesiones. Solo consultas sencillas, las que admite la puerta (punto 1).

   Reglas del cliente del resumen (X1 y CP-2.1 de T-010, Jeremi, 2026-12-27):
   - **Petición:** cada 5 s, con 3 s de plazo y 256 KB como máximo. No sigue redirecciones ni usa los proxies del
     entorno, para que el token solo llegue a Nornas.
   - **Estado global:** el mismo valor que `estado_global.estado`. Si falta o no se reconoce, SIN DATOS, nunca NORMAL.
   - **Antigüedad:** desde que llegó el último resumen bueno, como en la tablet y sin usar la hora del Pi. Con 60 s
     justos todavía vale; por encima, SIN DATOS con la antigüedad. Un resumen con el mismo `generado` que el anterior
     se muestra, pero no renueva la antigüedad.
   - **Fallo de red, 5xx o respuesta ilegible, o falta la dirección o un token válido:** se conserva el último resumen
     hasta los 60 s, con el motivo del fallo.
   - **401:** «sin autorización» desde la primera respuesta, sin estado global. Se recupera solo cuando el token vuelve a
     valer. Un fallo de red no lo tapa; si lo que falla es el fichero del token o la dirección, se dice esa causa, con
     SIN DATOS. El estado de antes del 401 no vuelve a salir.
   - **Campos desconocidos u otra versión (AC-113):** se usa lo que se entiende. Con otra versión, se avisa. Un campo
     desconocido en la versión 2 se ignora sin aviso, porque Nornas puede añadir campos sin cambiar de versión. Una parte
     que falta o está mal formada queda marcada como incompleta, nunca como vacía, y el resto sigue.
   - **Token:** se lee en cada petición, así que se cambia sin reiniciar. Se rechaza si tiene menos de 32 caracteres o si
     lo puede leer cualquier usuario. Nunca sale en registros, errores ni pantalla. Viaja sin cifrar por la LAN, igual
     que el de la tablet.
   - **Textos:** sin caracteres de control, invisibles ni de cambio de dirección, y con 300 caracteres como máximo, para
     que un texto del resumen no pueda manipular la terminal de Vör ni engañar a quien lo lee.
   - **Configuración:** la dirección de Nornas vive en `/etc/vanaheim/vanaheimd.conf`, que escribe Jeremi en el Pi; el
     repositorio solo lleva un ejemplo. Si falta la dirección o el token, el servicio sigue en marcha y lo dice.
   - **Registro:** solo los cambios de estado, para no gastar la SD.
   - **Comprobación a mano:** `vanaheimd --resumen` hace una sola petición y enseña el resultado, sin el token.

   Reglas del sondeo local (X1 de T-011, Jeremi, 2026-12-27):
   - **Destinos (AC-120):** ping a `midgard`, `nidavellir`, `internet_1` e `internet_2`; consulta DNS a midgard
     (`dns_midgard`); y conexión TCP a Nornas (`nornas`), sin petición ni token.
   - **Direcciones:** en `/etc/vanaheim/vanaheimd.conf`, como IP y no como nombre, para no depender del DNS que se prueba.
     La de Nornas es la de `resumen`, y el DNS que se prueba es el de la dirección de midgard. Un destino sin dirección no
     se sondea, y el registro lo dice. Tampoco si es una dirección del propio Pi (loopback o `0.0.0.0`), que siempre
     respondería.
   - **Ritmo:** cada 10 s, con 2 s de plazo y todos a la vez. Uno caído no retrasa a los demás ni al resumen.
   - **DNS:** se pregunta por un nombre de la casa, que también está en la configuración. Así un corte de internet no
     parece un fallo de midgard. Solo vale una respuesta con dirección.
   - **Caído o recuperado (AC-124):** caído tras 3 fallos seguidos y arriba con 1 bueno. Al arrancar es «desconocido»
     hasta tener 1 bueno o 3 fallos; nunca sale arriba por defecto.
   - **Último contacto:** se guarda el momento de la última respuesta de cada destino, para que Vör lo enseñe (AC-121).
   - **Métricas:** en `:9472/metrics`, según el contrato. Un destino desconocido o sin configurar no publica estado, y
     uno cuyo último sondeo falló no publica latencia. Si el sondeo se bloquea y lleva más de 30 s sin acabar, tampoco se
     publica nada de ese destino: un «arriba» viejo no vale.
   - **Puerto 9472 ocupado:** el servicio sigue sondeando, lo registra y lo reintenta.
   - **Registro:** solo los cambios de estado, para no gastar la SD.
7. **SQLite de Urd en la SD:**
   - modo WAL, `synchronous=NORMAL` y una escritura por minuto (Urd RNF03);
   - 400 días de muestras por minuto son unas 576 000 filas, del orden de 40 MB. Una purga diaria borra lo que pase de
     400 días;
   - **respaldo nocturno:** `VACUUM INTO` a un fichero temporal en `/var/lib/urd/respaldo/`, que se envía por ssh a
     midgard con una llave propia de Urd y comando forzado `rrsync -wo <directorio de respaldos de Vanaheim en el
     NAS>`. Esa llave solo puede escribir en ese directorio. Se queda la última copia local y el NAS guarda 30 noches.
8. **Presupuesto de escritura en la SD (AC-013), estimado:**

   | Fuente | Cálculo | Al día |
   |---|---|---|
   | journald | Tope de 64 MB y rotación; Vanaheim escribe eventos, no trazas | menos de 10 MB |
   | SQLite de Urd | 1440 escrituras con WAL y checkpoint (unos 8 KB cada una) | unos 12 MB |
   | Respaldo nocturno | Una copia de unos 40 MB, sobrescrita | unos 40 MB, **una vez** |
   | Estado de acciones y cursor de Gná | Unos pocos KB | menos de 1 MB |

   El respaldo diario solo agota el presupuesto si se hace en la SD. Por eso **`VACUUM INTO` escribe en `/run`**
   (tmpfs), que tiene 450 MB de RAM libres, y de ahí se envía. El total queda en unos 25 MB al día. Se mide en el
   primer Bolt de R1.

## Alternativas consideradas

| Opción | Pros | Contras | Riesgo de seguridad |
|---|---|---|---|
| **nginx con rutas permitidas y Gná propio** (elegida) | Lectura y escritura separadas; Mimir no se puede apagar desde el Pi; poco consumo | Un contenedor más en midgard y un binario más en el Pi | Bajo |
| socat como `loki-puerta` | Patrón ya revisado en yggdrasil | Expone `/-/quit` de Mimir y la lectura de Loki | Alto para Mimir |
| Alloy en el Pi | El mismo Gná que en nidavellir | 256 MB: no cabe en el presupuesto de 150 MB | — |
| Cada servicio envía a Loki directamente | Sin Gná | Cada servicio tendría que guardar lo pendiente; se perderían eventos si el proceso cae | Medio para la auditoría |
| Historia propia de Vör en SQLite | Sin depender de Mimir | Duplica Mimir y escribe en la SD; descartado en el Gate 0 | — |

## Consecuencias

- **Positivas:**
  - La auditoría y los eventos confidenciales viven 400 días en Loki y no se leen desde el Pi.
  - El Pi escribe poco en la SD.
  - Si midgard cae, nada se pierde: queda en el journal.
- **Negativas / deuda asumida:**
  - Tres cambios en yggdrasil, que van con su issue y su PR allí: la puerta, la retención por flujo y los objetivos y
    alertas.
  - Gná es un componente propio que mantener.
- **Impacto en el threat model:** cubre THR-007 (lectura de la auditoría), THR-009 (resumen falso o caído), THR-013
  (abuso de la API de Mimir) y THR-014 (lectura de Loki desde la LAN).
