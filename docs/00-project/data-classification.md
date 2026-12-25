# Clasificación de datos — Vanaheim

* **Estado:** draft
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 00-project
* **Versión:** 0.0.1

Los datos de Urd (muestras, llegadas y calibración) siguen la clasificación de
`urd/docs/00-project/data-classification.md`, con una diferencia: ahora el servicio corre en el Pi y no en midgard.

| Dato | Clase | Dónde vive | Protección | Tránsito | Retención |
|---|---|---|---|---|---|
| **PIN de la consola** | **Secreto** | Solo su hash argon2id, en un fichero del Pi legible únicamente por el servicio de acciones | Nunca en el repo, en un log, en Loki ni en los respaldos en claro | No viaja: se comprueba en el Pi | Hasta que se cambie |
| **Llaves ssh de acciones** (Vanaheim → midgard, nidavellir) | **Secreto** | `~/.ssh` del usuario del servicio de acciones en el Pi, con modo 600 | En cada host, comando forzado con una lista cerrada; sin shell | ssh en la LAN | Hasta que se rote |
| **Token del resumen de Hlidskjalf** | **Secreto** (es de Yggdrasil) | Fichero de entorno del Pi, con modo 600 | Nunca se imprime | HTTP en la LAN hacia Nornas | Hasta que se rote |
| **Eventos de puertas y movimiento** | **Confidencial**: revelan cuándo la casa está vacía | Loki, en midgard | Etiqueta propia; no salen de la LAN; no van a los avisos push con detalle | Del Pi a Loki por la LAN | **400 días** (Jeremi, 2026-12-25) |
| **Auditoría de acciones** (quién, desde dónde, qué, cuándo, resultado) | **Confidencial** | journald del Pi y Loki | Nunca incluye el PIN ni el contenido de las llaves | Del Pi a Loki por la LAN | 400 días, como los eventos `[SUPUESTO]` |
| **Lecturas de clima y consumo** | **Interno** | Mimir | Como el resto de las series de Yggdrasil | `/metrics` en la LAN | La de Mimir |
| **Inventario de radio** (IDs y modelos que se oyen, incluidos los de vecinos) | **Interno**: puede incluir dispositivos de terceros | Mimir (recuentos) y Loki (detalle) | El repo nunca lleva IDs reales | LAN | 30 días `[SUPUESTO]` |
| **Barridos de espectro** | **Público** (lo que hay en el aire) | Ficheros en el Pi o en el NAS; nunca en la SD de forma continua | — | LAN | 30 días `[SUPUESTO]` |
| **ADS-B** (aviones) | **Público** | Memoria de Vör; recuentos en Mimir | — | LAN | Sin historial propio `[SUPUESTO]` |
| **Estado de los hosts y del LED de encendido** | **Interno** | Mimir | — | LAN | La de Mimir |
| **IPs, MACs, números de serie e IDs de sensores de la casa** | **Interno** | Solo en el Pi y en los hosts | El repo es público: ejemplos RFC 5737 e IDs ficticios | — | — |

## Reglas

1. Los datos **Confidenciales** y **Secretos** no salen de la LAN. Un aviso push dice «puerta del patio abierta» en
   el mejor caso, nunca el historial.
2. El PIN y las llaves no aparecen en logs, en Loki, en el repo ni en la salida de un comando.
3. La SD del Pi no guarda series ni eventos de forma continua: se desgasta y no tiene respaldo.
4. Los respaldos del Pi, si los hay, cifran o excluyen los ficheros con secretos `[SUPUESTO]`.
5. El repo solo lleva ejemplos: hosts en `192.0.2.0/24`, IDs de sensores ficticios y un hash de PIN de prueba.
