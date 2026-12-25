# Glosario — lenguaje ubicuo de Vanaheim

* **Estado:** approved
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 00-project
* **Versión:** 0.1.0

Los términos de Urd están en `urd/docs/00-project/glossary.md`, que sigue vigente.

## Nodo y plataforma

| Término | Definición |
|---|---|
| **Vanaheim** | El sistema completo y el nodo: la Raspberry Pi 3B con sus servicios. El hostname técnico no cambia; `vanaheim.casa.lan` es un alias. |
| **Yggdrasil** | La plataforma de observabilidad de la casa: Mimir, Gjallarhorn, Hlidskjalf, Thor… Vanaheim es un mundo más. |
| **midgard** | El appliance de red de la casa: router con dos WAN y Mimir, Gjallarhorn y Nornas en contenedores. |
| **nidavellir** | El segundo servidor de la LAN, para cómputo y aplicaciones. |
| **Host** | midgard, nidavellir o Vanaheim. |
| **Resumen** | El estado de la casa que calcula Nornas para Hlidskjalf (`/hlidskjalf/resumen`): incidentes, avisos, nodos y frescura. |
| **Incidente** | Una o más alertas disparadas de la misma entidad, sin silenciar. Tiene el mismo sentido que en Yggdrasil. |
| **Frescura** | Antigüedad de un dato. Vör la muestra siempre y no pinta en verde lo que no sabe. |

## Vör

| Término | Definición |
|---|---|
| **Vör** | La aplicación de terminal con el estado de la casa y las acciones. |
| **Bloque** | Cada sección de la pantalla de Vör: red, nodos, alertas, sensores. |
| **Consola física** | Vör en el monitor HDMI del Pi, en tty1, abierta a quien pase por delante. |
| **Sesión ssh** | Vör abierta por ssh con la llave de un usuario autorizado. |
| **Sondeo local** | Comprobaciones que hace el propio Pi (ping, DNS, TCP) sin pasar por Mimir. Es el testigo independiente de midgard. |
| **Acción** | Una operación de la lista cerrada que cambia algo: reiniciar, silenciar, lanzar o encender. |
| **Lista cerrada** | Las únicas acciones que un host acepta de Vanaheim: cada host las valida con un comando forzado. |
| **PIN** | Secreto numérico que la consola física pide antes de cada acción. |
| **Auditoría** | Registro de cada acción: quién, desde dónde, qué, cuándo y con qué resultado. |

## Energía

| Término | Definición |
|---|---|
| **Pulsación corta** | Cierre del contacto del botón de encendido durante ~0,5 s: enciende el host o le pide un apagado ordenado. |
| **Apagado forzado** | Cierre del contacto del botón de encendido durante ≥ 5 s: la fuente se corta sin apagado ordenado. |
| **Reset** | Cierre del contacto de reset de la placa base: reinicio en frío inmediato. |
| **LED de encendido** | La señal del conector del LED de la placa base, leída con un optoacoplador: dice si el host tiene la fuente encendida. |
| **Optoacoplador** | Componente que cierra el contacto de la placa base sin conexión eléctrica con el Pi. |

## Radio

| Término | Definición |
|---|---|
| **SDR** | Receptor de radio definido por software; aquí, un dongle RTL2832. |
| **rtl_433** | Programa que decodifica cientos de protocolos de sensores de 315, 433, 868 y 915 MHz. |
| **Sensor dado de alta** | Un sensor de radio cuyo modelo e ID se registraron como de la casa. Solo los dados de alta llegan a Vör como sensores. |
| **Inventario** | La lista de todo lo que rtl_433 oye, de la casa o no, con su última vez y su intensidad. |
| **Barrido** | Medida de la potencia por frecuencia en un rango (rtl_power) para ver qué bandas están ocupadas. |
| **ADS-B** | Señales de posición que emiten los aviones en 1090 MHz. |
| **Turno** | El periodo en que el único dongle deja los 433 MHz para barrer o escuchar ADS-B. Durante el turno los sensores están **sordos**. |
