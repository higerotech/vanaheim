# Project Charter — Vanaheim, centro de control y captura de la casa

* **Estado:** approved
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 00-project
* **Versión:** 0.1.0
* **Sponsor:** Jeremi
* **Owner del proyecto:** Jeremi

## Visión

Confirmada por Jeremi el 2026-12-25:

1. Una Raspberry Pi 3B, junto a midgard y en el UPS, es el centro de control y captura del mundo físico de la casa.
2. **Vör** junta en una pantalla de terminal internet, nodos, servicios, alertas y sensores. No depende de midgard
   para saber si midgard cayó.
3. Vör permite actuar: reiniciar, silenciar, encender o apagar hosts. En la consola pide PIN; por ssh basta con
   la llave.
4. Capta el tanque de agua (**Urd**), los sensores de 433 MHz y el estado de la radio.
5. Todo publica en Mimir y Loki, y Yggdrasil lo vigila como un nodo más.

Vanaheim es el mundo de los Vanir, los dioses de la naturaleza, el clima y la cosecha, del que viene Freyja. Vör
es la diosa a la que nada se le puede ocultar. Los dos nombres siguen la convención de
[Yggdrasil](https://github.com/higerotech/yggdrasil) (`docs/00-project/naming.md`). Como Bragi y Urd, Vanaheim
vive en su propio repositorio porque tiene hardware, datos y ciclo de vida propios. Urd se fusionó aquí el
2026-12-25 con su historia (`urd/`).

## Alcance

**Incluye:**

- **El nodo.** Una Raspberry Pi 3 Model B Rev 1.2 (1 GB de RAM, SD de 64 GB) con Raspberry Pi OS 12 de 64 bits sin
  escritorio, conectada por cable, junto a midgard y nidavellir y en el mismo UPS. Hoy es un host vigilado de
  Yggdrasil (HIG-269, versión 0.5.40).
- **Vör**, en Rust con ratatui, en dos pantallas:
  - en la consola física (monitor HDMI en tty1, con un usuario sin privilegios);
  - por ssh desde cualquier terminal de 80×24 en adelante.

  Muestra cuatro bloques:
  - internet y red: wan1, wan2, PIA y Sleipnir;
  - nodos y servicios: Thor;
  - alertas: Gjallarhorn;
  - sensores físicos.

  Lee el resumen de Hlidskjalf y Mimir, y hace un sondeo local propio.
- **Acciones desde Vör** sobre midgard y nidavellir, de una lista cerrada:
  - reiniciar contenedores y servicios;
  - silenciar alertas;
  - lanzar Sleipnir;
  - encender, apagar a la fuerza y resetear.

  En la consola física exigen PIN y por ssh, la llave del usuario. Todo queda en auditoría.
- **Energía:** encendido, apagado forzado (pulsación de 5 s) y reset de midgard y nidavellir desde el GPIO, con
  optoacopladores sobre los conectores de la placa base, más la lectura del LED de encendido.
- **Urd:** el tanque de agua, con su Gate 0 ya aprobado (v0.1.0 en su repo). Tiene un Arduino Mega 2560 con
  HC-SR04 y DHT11, conectado al Pi por USB. El enlace al tanque (~9 m) se decide en un ADR del Gate 1.
- **Radio**, con un SDR RTL2832:
  - sensores comerciales de 433 MHz (clima, contactos de puerta, PIR) decodificados con rtl_433;
  - inventario de lo que emite en 433 y 868 MHz;
  - barrido de espectro;
  - ADS-B.

  El diseño deja preparado un segundo dongle.
- **Integración con Yggdrasil:** métricas en Mimir, eventos en Loki, alertas por Gjallarhorn, alias DNS
  `vanaheim.casa.lan` y una tarjeta del nodo en Hlidskjalf.
- **Servicios de captura en Rust**, en el mismo workspace de Cargo que Vör.

**No incluye (no-scope):**

- **Acceso desde fuera de la LAN.** Vör se usa en la casa o por la VPN que ya exista; Vanaheim no abre puertos.
- **Actuadores domésticos:** relés de luces, cerraduras, bombas o válvulas. Solo se actúa sobre los hosts y los
  servicios de Yggdrasil.
- **Wifi en el Pi**, que está apagado por decisión del 2026-12-25. El SDR no ve 2,4 ni 5 GHz (cubre ~24–1766 MHz),
  así que no hay evaluación de wifi.
- **Transmitir por radio.** El SDR solo recibe.
- **Zigbee, Z-Wave y Home Assistant.** Freyja sigue reservada en la convención de nombres.
- **Lectura del UPS por NUT,** hasta saber marca y modelo (supuesto abierto).
- **Reemplazar Hlidskjalf.** Vör es una segunda interfaz que usa el mismo resumen.
- **Videovigilancia,** que es cosa de Fenrir.

## Mapa mental del alcance

```mermaid
mindmap
  root((Vanaheim))
    Vor
      Internet y red
      Nodos y servicios
      Alertas
      Sensores
      Acciones con PIN
    Energia
      Encender
      Apagado forzado
      Reset
      LED de encendido
    Urd
      Nivel del tanque
      Temperatura y humedad
      Llegadas de agua
    Radio
      Sensores de 433 MHz
      Inventario 433 y 868 MHz
      Barrido de espectro
      ADS-B
    Integracion
      Mimir y Loki
      Gjallarhorn
      Hlidskjalf
      Thor
    No-scope
      Acceso fuera de la LAN
      Actuadores domesticos
      Wifi y transmision
      Zigbee y Home Assistant
```

## Stakeholders

| Rol | Persona | Interés |
|---|---|---|
| Sponsor, owner, admin y Director que aprueba los gates | Jeremi | Ver y operar la casa desde un solo lugar y recuperar los hosts sin ir a pulsar botones |
| Usuarios de la consola física | Familia | Ver el estado de la casa. Solo pueden actuar con el PIN |

## Criterios de éxito

Las cifras son propuestas (`[SUPUESTO]`) y se fijan con línea base en P1 y P2.

1. **Vista única:** desde que se abre Vör hasta saber qué falla y dónde, ≤ 30 s, sin abrir otra herramienta.
2. **Recuperación:** un host apagado o colgado vuelve a estar operativo en ≤ 10 min desde que se pide en Vör, sin
   presencia física.
3. **Actuar sin PC:** una acción de la lista cerrada se ejecuta desde Vör en ≤ 4 pasos, contando el PIN.
4. **Mundo físico:** cada sensor instalado publica a Mimir y, si deja de hacerlo, avisa en ≤ 15 min.
5. **Sin daño:** ninguna acción se ejecuta sin autorización, y el 100 % queda en auditoría.

## Riesgos iniciales

| Riesgo | Impacto | Mitigación |
|---|---|---|
| El Pi sufre subtensión: 18 caídas en 33 min el 2026-12-25, con la fuente actual | SD corrupta, USB inestable (Arduino y SDR) y reinicios | Fuente de 5,1 V y 2,5 A, hub USB alimentado y las alertas `HostSubtension` de Yggdrasil antes de F3 |
| Un Pi 3B tiene 1 GB de RAM, CPU lenta y un bus USB 2.0 compartido con Ethernet | Vör lenta y el SDR pierde muestras | Rust; presupuesto de RAM y CPU por servicio como RNF; el SDR a 1–2 Msps |
| Vanaheim guarda llaves que reinician y apagan midgard, el router de la casa | Quien tome el Pi puede dejar la casa sin red | Lista cerrada con comando forzado; PIN en la consola; doble confirmación para apagar midgard; auditoría |
| Los optoacopladores van sobre la placa base de los hosts | Un cableado mal hecho o un pulso espurio al arrancar el Pi apaga un host | Pines con pull-down y estado seguro al arrancar; prueba en banco; doble confirmación |
| La radio de 433 MHz no tiene autenticación | Un emisor cualquiera se hace pasar por un sensor, como una puerta que «se cierra» | Los sensores se dan de alta por ID; avisos de ID desconocido; nunca se automatiza nada crítico sobre un evento de radio |
| Los eventos de puertas y movimiento revelan cuándo la casa está vacía, y se guardan 400 días | Privacidad y seguridad física si se filtran | Clase **Confidencial**; no salen de la LAN; acceso restringido en Loki y en los respaldos |
| La SD se desgasta con escrituras | Pi inservible | Nada pesado en la SD: las series van a Mimir y los eventos a Loki |
| Un solo dongle RTL2832 no escucha dos bandas a la vez | Sensores sordos durante el barrido o el ADS-B | Turnos visibles en Vör; segundo dongle opcional |
