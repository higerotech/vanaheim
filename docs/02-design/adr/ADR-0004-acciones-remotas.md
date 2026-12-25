# ADR-0004: Acciones remotas por ssh con comando forzado `vanaheim-orden` y lista cerrada por host

* **Estado:** accepted (Gate 1, Jeremi, 2026-12-25)
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 02-design
* **Versión:** 1.0.0
* **ID:** ADR-0004
* **Supersede / Superseded-by:** —
* **Controles OWASP afectados:** A01 (control de acceso), A05 (inyección), A09 (registro)
* **Requisitos:** US-020, US-022, US-023 (AC-200 a AC-207, AC-220 a AC-224, AC-230 a AC-235), RNF-102, RNF-103,
  RNF-104, THR-001, THR-002

## Contexto

La lista cerrada que Jeremi aprobó en CP-0.3 incluye cuatro tipos de acción:

- reiniciar contenedores y servicios de una lista por host;
- silenciar una alerta 1, 4 o 24 h y quitar los silencios creados desde Vör;
- lanzar una medida de Sleipnir;
- las de energía (ADR-0005).

En midgard y nidavellir, algunas de esas órdenes exigen root: `docker restart` y `systemctl restart`. Gjallarhorn
(Alertmanager) y Sleipnir no publican puertos al host: solo se alcanzan por la red Docker. Sleipnir tampoco tiene hoy
una medida a demanda.

## Decisión

1. **Una llave ed25519 propia de Vanaheim por host destino**, generada en el Pi y guardada en
   `~vanaheim-acciones/.ssh/` con modo 600. Nunca sale del Pi. En cada host, la llave va en
   `~vanaheim/.ssh/authorized_keys` del usuario `vanaheim`, que no tiene contraseña, no está en el grupo `docker` y
   tiene esta línea:

   ```
   from="192.0.2.171",restrict,command="sudo -n /usr/local/sbin/vanaheim-orden" ssh-ed25519 AAAA… vanaheim@nodepi
   ```

   `restrict` quita pty, reenvíos y agente (RNF-102).
2. **sudoers con un solo comando y sin argumentos:** `vanaheim ALL=(root) NOPASSWD: /usr/local/sbin/vanaheim-orden ""`.
   Las comillas vacías prohíben pasarle argumentos. La petición no viaja en `SSH_ORIGINAL_COMMAND`, que sudo borra y
   que es texto libre: viaja **por stdin, como un objeto JSON**
   ([contrato](../contratos/orden-v1.schema.json)).
3. **`vanaheim-orden` es un binario de Rust estático:**
   - lee como mucho 4 KiB de stdin, con 5 s de plazo, y deserializa con `deny_unknown_fields` (RNF-103);
   - valida la orden contra `/etc/vanaheim/lista-cerrada.yaml`, de root y con modo 644
     ([ejemplo](../contratos/lista-cerrada.ejemplo.yaml));
   - ejecuta un **argv fijo con `std::process::Command`, nunca una shell**: el nombre del contenedor sale de la lista,
     no de la petición. La petición solo elige una entrada;
   - registra cada orden en el journal del host, aceptada o rechazada, con `SYSLOG_IDENTIFIER=vanaheim-orden`
     (AC-233);
   - responde con un JSON `{ok, codigo, salida_resumida, duracion_ms}`, con la salida recortada a 1 KiB y sin
     variables de entorno.
4. **Órdenes por tipo:**

   | Orden | argv que ejecuta `vanaheim-orden` | Límite |
   |---|---|---|
   | `reiniciar_contenedor` | `docker restart --time 20 <contenedor de la lista>` | Enfriamiento de 1 min por host si es destructiva (AC-222) |
   | `reiniciar_servicio` | `systemctl restart <unidad de la lista>.service` | Igual |
   | `silenciar` | `docker exec yggdrasil-alertmanager amtool silence add alertname=<alerta> --duration=<1h, 4h o 24h> --comment=vanaheim:<origen> --alertmanager.url=http://localhost:9093` | `alertname` con el patrón `^[A-Za-z][A-Za-z0-9_]{0,63}$` y presente en las alertas activas |
   | `quitar_silencio` | `docker exec yggdrasil-alertmanager amtool silence expire <id>` | Solo si el silencio tiene el comentario `vanaheim:` (AC-201) |
   | `medir_sleipnir` | `docker kill --signal=USR1 yggdrasil-throughput-probe` | Una vez cada 10 min: cada medida gasta datos de las WAN |

   `silenciar` es la única orden con argumentos variables. Van como argv separado, nunca interpolados en una cadena,
   y validados con el patrón.
5. **En el Pi, `acciones`:**
   - aplica antes de conectarse la lista, la confirmación (simple o reforzada) y el enfriamiento;
   - usa `ssh -o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=yes`, con un `known_hosts` propio y el
     plazo total de 15 s de AC-206, y no reintenta;
   - audita cada decisión con los campos del [contrato de auditoría](../contratos/auditoria-v1.schema.json).

   La lista también se valida en el host: dos validaciones independientes, la del Pi y la de `vanaheim-orden`.
6. **Cambios en yggdrasil:** `sleipnir.sh` atiende `SIGUSR1` para despertar del `sleep` y medir en el momento.

## Alternativas consideradas

| Opción | Pros | Contras | Riesgo de seguridad |
|---|---|---|---|
| **Comando forzado con JSON por stdin, sudo de un solo binario** (elegida) | Dos capas (lista en el Pi y en el host); sin shell; argv fijo | Un binario más que desplegar en cada host | Bajo |
| `SSH_ORIGINAL_COMMAND` parseado por un script de shell | Simple | Una shell parseando texto del cliente: el ejemplo clásico de inyección (AC-203) | Alto |
| Usuario `vanaheim` en el grupo `docker` | Sin sudo | El grupo `docker` equivale a root sin límite si se escapa del comando | Alto |
| sudoers con cada comando y sus argumentos | Sin binario propio | `amtool` necesita argumentos variables: comodines en sudoers, frágiles | Medio |
| API HTTP de Alertmanager publicada a la LAN | Sin ssh para silenciar | Otra puerta en midgard, y Alertmanager no tiene autenticación | Medio |

## Consecuencias

- **Positivas:**
  - Robar la llave del Pi solo permite las órdenes de la lista, desde la IP del Pi, y queda registrado en el host.
  - Cambiar la lista exige root en el host.
- **Negativas / deuda asumida:**
  - La lista vive en dos sitios: en el Pi, para ofrecer las acciones, y en cada host, para validarlas. El instalador la
    copia desde una sola fuente versionada en el repo, con los datos de la instalación en un fichero aparte que no va
    al repo.
  - Una llave por host significa rotar dos llaves: `vanaheim-instalar --rotar-llaves`.
- **Impacto en el threat model:** cubre THR-001 (llave robada), THR-002 (inyección en el comando forzado), THR-018
  (repudio en el host) y THR-019 (elevación en `vanaheim-orden`).
