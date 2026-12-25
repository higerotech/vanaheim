# ADR-0008: Radio con RTL2832: rtl_433 en un usuario propio, turnos para un dongle y diseño para dos (preliminar)

* **Estado:** proposed (preliminar: se revisa cuando EP-005 y EP-006 tengan historias, en el incremento 0.1.x del
  Gate 0)
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 02-design
* **Versión:** 0.1.0
* **ID:** ADR-0008
* **Supersede / Superseded-by:** —
* **Controles OWASP afectados:** A05 (entradas no confiables), A06 (diseño inseguro)
* **Requisitos:** EP-005 y EP-006 (sin historias todavía), AC-011 (rtl_433 fuera del presupuesto), SUP-003, THR-024

## Contexto

Jeremi tiene un dongle RTL2832 y quiere:

- sensores de 433 MHz: clima, contactos de puerta y PIR;
- inventario de lo que transmite en 433 y 868 MHz;
- barrido de espectro;
- ADS-B.

El Gate 0 dejó estas épicas sin historias. En el Gate 1, Jeremi pidió un ADR preliminar para fijar ya las decisiones
que condicionan la plataforma.

Restricciones conocidas:

- Un RTL2832 sintoniza **una sola frecuencia central a la vez**, con hasta unos 2,4 MS/s. Los 433 MHz, los 868 MHz y
  ADS-B (1090 MHz) no caben juntos.
- **Solo recibe:** no transmite y no ve el wifi.
- Cualquiera puede transmitir en 433 MHz: **las tramas son entradas no confiables**, y los sensores baratos no se
  autentican.
- En el Pi 3B, el bus USB 2.0 es compartido con Ethernet, y el dongle consume unos 280 mA.

## Decisión (preliminar)

1. **Decodificadores externos empaquetados, sin reimplementarlos en Rust:**
   - `rtl_433` para los sensores y el inventario (`-F json`);
   - `rtl_power` para el barrido;
   - un decodificador ADS-B (`readsb` o `dump1090-fa`), que se elige con las historias.

   La decisión «todo en Rust» se aplica al código de Vanaheim: el servicio `radio`, en Rust, lanza el decodificador,
   lee su salida JSON y la valida.
2. **Aislamiento:**
   - los decodificadores corren con el usuario `vanaheim-radio`, con `DeviceAllow=` solo para el dongle y sin red,
     salvo el socket local hacia `radio`;
   - endurecimiento de systemd como en ADR-0002 y su propio `MemoryMax`, fuera del presupuesto de 150 MB (AC-011);
   - cada evento se valida (tamaño, campos y rangos) antes de publicarse. **Ningún evento de radio dispara una
     acción**: Vanaheim no tiene actuadores domésticos.
3. **Turnos con un dongle:**
   - el modo por defecto es «sensores 433 MHz», continuo;
   - el barrido y ADS-B son modos bajo demanda desde Vör, con duración acotada, y al terminar se vuelve a 433 MHz;
   - Vör muestra que mientras tanto no hay sensores.

   **Con un segundo dongle**, uno queda fijo en 433 MHz y el otro atiende los modos bajo demanda. Cada dongle se
   identifica por un número de serie que se graba con `rtl_eeprom`.
4. **Datos:**
   - los eventos de puertas y PIR son **confidenciales**: van a Loki con `clase="confidencial"` y se guardan 400 días
     (ADR-0006);
   - el clima es interno y va a Mimir como métricas;
   - el inventario y los barridos se guardan 30 días (SUP-003, todavía como supuesto).
5. **Integridad:** los sensores de 433 MHz no se autentican. Vör marca su origen como «radio, sin autenticar», y un
   sensor nuevo no entra en el panel hasta que Jeremi lo da de alta por su id.
6. **Hardware reservado:** un puerto del hub USB alimentado, una antena para 433 MHz junto al rack, y otra para 1090
   MHz más adelante.

## Alternativas consideradas

| Opción | Pros | Contras | Riesgo de seguridad |
|---|---|---|---|
| **rtl_433 y compañía como procesos aislados, puente en Rust** (preliminar) | Decodificadores maduros con cientos de protocolos | Código en C que procesa radio no confiable | Medio, contenido con usuario propio y sin red |
| Reimplementar los decodificadores en Rust | Todo en Rust | Años de trabajo para igualar a rtl_433 | Bajo, a un costo inasumible |
| rtl_433 en Docker | Aislamiento conocido | Docker no está en el Pi (ADR-0001) | — |
| Un pasarela comercial de 433 MHz con MQTT | Sin SDR | Otro dispositivo; no hace inventario, barrido ni ADS-B | Medio |

## Consecuencias

- **Positivas:** la plataforma ya reserva puerto, usuario, etiquetas y retención. La radio se suma sin cambiar los
  ADR anteriores.
- **Negativas / deuda asumida:**
  - código en C que procesa entradas hostiles;
  - con un solo dongle, los modos se excluyen.
- **Impacto en el threat model:** THR-024 (tramas de radio falsificadas o malformadas).
- **Pendiente:** historias de EP-005 y EP-006, modelos de sensores (PA-003), elección del decodificador ADS-B y
  retención del inventario (SUP-003).
