# Contrato de métricas de Vanaheim

* **Estado:** approved
* **Fecha:** 2026-12-28
* **Decisores:** Jeremi
* **Fase AI-DLC:** 02-design
* **Versión:** 0.2.4
* **Requisitos:** AC-014, AC-021, AC-022, AC-123, AC-430, Urd RS07, RNF-005

Formato de exposición de Prometheus en `/metrics`. Mimir lee cada puerto con `job="vanaheim"`, `host="vanaheim"` y la
etiqueta `servicio`, desde que existe su servicio, y descarta una lectura con más de 500 series. `servicio` es el nombre
de la unidad sin `vanaheim-`: vanaheimd, acciones, energia, urd y gna, sin tilde. Una etiqueta `host` o `servicio` que
traiga la métrica llega como `exported_host` o `exported_servicio`: así hay que consultar el `host` de acciones y de
energia. Los nombres siguen la convención de Yggdrasil, con el prefijo `vanaheim_` y las unidades en el
nombre. Ninguna métrica lleva en una etiqueta un secreto, un id de solicitud ni la huella de una llave.

| Puerto | Servicio | Métrica | Tipo | Etiquetas | Para qué |
|---|---|---|---|---|---|
| 9472 | vanaheimd | `vanaheim_sondeo_arriba` | gauge 0/1 | `destino` (midgard, nidavellir, dns_midgard, nornas, internet_1, internet_2) | Vista desde el Pi (AC-120, AC-123). Sin serie mientras sea desconocido, falte su dirección o el último sondeo tenga más de 30 s |
| 9472 | vanaheimd | `vanaheim_sondeo_rtt_segundos` | gauge | `destino` | Latencia del último sondeo. Sin serie si falló o tiene más de 30 s |
| 9472 | vanaheimd | `vanaheim_resumen_edad_segundos` | gauge | — | Antigüedad del resumen de Hlidskjalf (AC-111). Sin serie hasta el primer resumen |
| 9472 | vanaheimd | `vanaheim_sesiones_vor` | gauge | `origen` (consola, ssh) | Sesiones de Vör suscritas (AC-153). `consola` es el usuario `vor`; `ssh`, los demás. Con 0 sesiones, la serie vale 0 |
| 9472 | vanaheimd | `vanaheim_build_info` | gauge 1 | `version`, `commit` | Versión instalada (AC-007). Pendiente de tarea |
| 9473 | acciones | `vanaheim_acciones_total` | counter | `accion`, `host`, `resultado` (ok, error, rechazada) | Uso y fallos |
| 9473 | acciones | `vanaheim_pin_fallos_total` | counter | — | Intentos fallidos de PIN |
| 9473 | acciones | `vanaheim_pin_bloqueado` | gauge 0/1 | — | Alerta «consola bloqueada» por Gjallarhorn (AC-213) |
| 9473 | acciones | `vanaheim_pin_fijado` | gauge 0/1 | — | Consola en solo lectura si es 0 (AC-242) |
| 9474 | energia | `vanaheim_energia_led` | gauge | `host`; valores: 0 apagado, 1 encendido, 2 suspendido, -1 sin lectura | Estado de la fuente (AC-430) |
| 9474 | energia | `vanaheim_energia_pulsos_total` | counter | `host`, `pulso`, `resultado` | Uso |
| 9474 | energia | `vanaheim_energia_pulso_ultimo_ms` | gauge | `host`, `pulso` | Duración real del último pulso, para vigilar las tolerancias (AC-404, AC-410, AC-421) |
| 9474 | energia | `vanaheim_energia_encendido_automatico_total` | counter | `host` | US-045 |
| 9475 | urd | `urd_nivel_porcentaje`, `urd_volumen_litros`, `urd_altura_mm`, `urd_consumo_litros_minuto`, `urd_temperatura_aire_celsius`, `urd_humedad_aire_porcentaje`, `urd_entrada_estado` | gauge | — | Urd RF01 a RF05 |
| 9475 | urd | `urd_tramas_total` | counter | `resultado` (valida, descartada_formato, descartada_suma, descartada_rango) | Urd RS03 y RS07 |
| 9475 | urd | `urd_tramas_perdidas_total`, `urd_reconexiones_total` | counter | — | Salto del contador `n` y reconexiones USB (RS07, ADR-0007) |
| 9475 | urd | `urd_ultima_trama_timestamp_segundos` | gauge | — | Aviso «sin datos» a los 5 min (Urd RNF01) |
| 9476 | gná | `vanaheim_gna_enviadas_total`, `vanaheim_gna_pendientes` | counter, gauge | — | Lo que espera en journald a que vuelva Loki (AC-234) |
| todos | todos | `process_resident_memory_bytes`, `process_cpu_seconds_total` | gauge, counter | — | Presupuesto de RNF-002 (AC-010 a AC-012) |

Los reinicios por `MemoryMax` (AC-014) los cuenta Thor desde systemd (`NRestarts` de cada unidad), sin que el servicio
lo sepa. Las reglas y alertas se escriben en yggdrasil, con pruebas de promtool y probadas contra el Mimir real antes
del PR:

- servicio caído durante 5 min (AC-022);
- consola bloqueada;
- PIN sin fijar;
- Urd sin datos;
- Gná con eventos pendientes durante más de 15 min.
