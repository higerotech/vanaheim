# PRD — Energía por GPIO (R4)

* **Estado:** approved
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 01-requirements
* **Versión:** 0.1.0
* **Gate:** 0
* **Feature ID:** EP-004
* **ASVS objetivo:** L2
* **Visión general, objetivos y amenazas:** [`vanaheim.md`](vanaheim.md). Fuente de verdad: [`vanaheim.yaml`](vanaheim.yaml).

## Problema y objetivo

Resuelve **recuperar los hosts sin presencia física** (OBJ-002). midgard y nidavellir no arrancan solos al volver
la corriente (Jeremi, 2026-12-25), y un host colgado solo se recupera pulsando su botón. Vanaheim, en el mismo UPS y
junto a los dos, cierra los contactos de encendido y reset de cada placa base con optoacopladores, lee el LED de
encendido y, tras un apagón que agotó el UPS, los enciende solo.

**Datos de partida:**

- Mimir registra 2 apagones en 90 días.
- midgard y nidavellir son placas ATX con los conectores PWR_SW, RESET_SW y PWR_LED accesibles (CP-0.1).
- Los botones físicos siguen funcionando en paralelo.

**No-objetivos:**

- **Apagado ordenado por ssh:** es otra acción, la de reiniciar o apagar servicios.
- **Wake-on-LAN.**
- **Energía de otros equipos:** NAS, routers de los proveedores, tablet.
- **Leer el UPS:** NUT queda pendiente de saber el modelo.
- **Apagar o resetear sin una persona que lo pida:** lo único automático es encender tras un apagón.

## Recorrido

```mermaid
journey
  title Vuelve la luz tras un apagón largo
  section Hoy
    Vuelve la corriente, la casa sin internet: 1: Familia
    Alguien va al rack a pulsar midgard: 2: Jeremi
    Y después nidavellir: 2: Jeremi
  section Con Vanaheim
    El Pi arranca solo con la corriente: 5: Vanaheim
    A los 2 min enciende midgard: 5: Vanaheim
    A los 3 min más, nidavellir: 5: Vanaheim
    Vör muestra los dos de vuelta: 5: Jeremi
```

## Escenarios

| Escenario | Resultado esperado | AC |
|---|---|---|
| Encender nidavellir apagado | Pulsación de 500 ms; LED encendido en 10 s; Thor de vuelta en 10 min | AC-400, AC-401 |
| «Encender» un host ya encendido | Rechazado: sería pedirle un apagado ordenado | AC-402 |
| nidavellir colgado | Apagado forzado de 6 a 7 s, o reset de 200 ms, con confirmación reforzada | AC-410, AC-420 |
| Host con LED encendido y sin respuesta | «Encendido, sin respuesta (¿colgado?)» | AC-431 |
| LED apagado pero Thor publica | Incoherencia: revisar el cableado | AC-435 |
| El Pi se reinicia 10 veces | Ningún host cambia de estado | AC-441 (MU-006) |
| Vuelve la luz tras agotar el UPS | midgard a los 2 min y nidavellir 3 min después, una sola vez | AC-450, AC-451 |
| Host apagado a propósito | Sin encendido automático si está desactivado para él | AC-452, AC-454 |

## Hardware

Lo compra y lo instala Jeremi. El ADR del Gate 1 fija el esquema y las piezas:

- Un optoacoplador por contacto (PWR_SW y RESET_SW) y otro por LED (PWR_LED), para cada host. En total: 4 salidas y
  2 entradas de GPIO.
- Resistencias de pull-down en el lado del Pi y cableado en paralelo con los botones del frontal.
- Prueba en banco con una placa ATX de pruebas antes de tocar midgard o nidavellir.

## Historias y criterios

<!-- generado:inicio -->
_Sección generada desde `vanaheim.yaml` con `python tools/prd.py`: no editar a mano._

### EP-004 · Energía por GPIO

Encender, apagado forzado y reset de midgard y nidavellir con optoacopladores; lectura del LED de encendido; estado seguro al arrancar el Pi. Objetivos: OBJ-002. MoSCoW: Must.

#### US-040 (P1)

Como administrador, quiero encender desde Vör un host apagado, para no ir a pulsar su botón. _Actor: Jeremi._

- <a id="AC-400"></a>**AC-400** (funcional)

  ```gherkin
  Dado nidavellir con el LED de encendido apagado
  Cuando pido «encender» en Vör y confirmo
  Entonces Vanaheim cierra el contacto de encendido 500 ms y el LED se enciende en 10 s o menos
  ```

- <a id="AC-401"></a>**AC-401** (funcional)

  ```gherkin
  Dado un host encendido por Vanaheim
  Cuando pasan 10 min o menos
  Entonces Thor del host vuelve a publicar en Mimir
  ```

- <a id="AC-402"></a>**AC-402** (seguridad)

  ```gherkin
  Dado un host con el LED de encendido encendido
  Cuando alguien pide «encender»
  Entonces Vör lo rechaza: una pulsación corta pediría un apagado ordenado
  ```

- <a id="AC-403"></a>**AC-403** (error)

  ```gherkin
  Dado un host que no enciende el LED en 10 s tras la pulsación
  Cuando vence el plazo
  Entonces Vör dice «no encendió», lo registra y no repite la pulsación sola
  ```

- <a id="AC-404"></a>**AC-404** (limite) · **obligación de prueba**: EL SISTEMA DEBERÁ mantener la pulsación de encendido entre 400 y 600 ms.

**DoD:** el DoD base, más: Prueba en banco con una placa ATX de pruebas antes de cablear midgard o nidavellir; Fotos del cableado y esquema en el PR.

#### US-041 (P1)

Como administrador, quiero apagar a la fuerza o resetear un host colgado, para recuperarlo cuando no responde a nada. _Actor: Jeremi._

- <a id="AC-410"></a>**AC-410** (funcional) · **obligación de prueba**

  ```gherkin
  Dado nidavellir colgado (no responde a ping ni a ssh) con el LED encendido
  Cuando pido «apagado forzado» con la confirmación reforzada
  Entonces Vanaheim cierra el contacto de encendido entre 6 y 7 s y el LED se apaga
  ```

- <a id="AC-411"></a>**AC-411** (seguridad): EL SISTEMA DEBERÁ exigir la confirmación reforzada de US-022 para el apagado forzado.

- <a id="AC-412"></a>**AC-412** (error)

  ```gherkin
  Dado un apagado forzado cuyo LED sigue encendido a los 10 s
  Cuando vence el plazo
  Entonces Vör lo dice y lo registra; no repite
  ```

- <a id="AC-413"></a>**AC-413** (funcional): EL SISTEMA DEBERÁ ofrecer, tras un apagado forzado con éxito, encender el host de nuevo (con su propia confirmación).

- <a id="AC-420"></a>**AC-420** (funcional)

  ```gherkin
  Dado un host colgado con el LED encendido
  Cuando pido «reset» con la confirmación reforzada
  Entonces Vanaheim cierra el contacto de reset 200 ms y Thor del host vuelve a publicar en 10 min o menos
  ```

- <a id="AC-421"></a>**AC-421** (limite): EL SISTEMA DEBERÁ mantener la pulsación de reset entre 100 y 300 ms.

- <a id="AC-422"></a>**AC-422** (seguridad): EL SISTEMA DEBERÁ exigir la confirmación reforzada de US-022 para el reset.

**DoD:** el DoD base.

#### US-043 (P1)

Como administrador, quiero ver si cada host tiene la fuente encendida, para distinguir «apagado» de «colgado» y de «sin red». _Actor: Jeremi._

- <a id="AC-430"></a>**AC-430** (funcional): EL SISTEMA DEBERÁ leer el LED de encendido de midgard y nidavellir cada segundo y publicarlo como métrica.

- <a id="AC-431"></a>**AC-431** (funcional)

  ```gherkin
  Dado un host con el LED encendido que no responde al sondeo local
  Cuando abro Vör
  Entonces el host aparece como «encendido, sin respuesta (¿colgado?)»
  ```

- <a id="AC-432"></a>**AC-432** (funcional)

  ```gherkin
  Dado un host con el LED apagado
  Cuando abro Vör
  Entonces aparece «apagado» y la acción ofrecida es «encender»
  ```

- <a id="AC-433"></a>**AC-433** (funcional): EL SISTEMA DEBERÁ tratar un LED que parpadea (suspensión) como un estado propio, no como encendido ni apagado.

- <a id="AC-434"></a>**AC-434** (error): SI la lectura del LED falla o es incoherente EL SISTEMA DEBERÁ mostrar el estado de encendido como «desconocido» y no ofrecer acciones de energía para ese host.

- <a id="AC-435"></a>**AC-435** (funcional)

  ```gherkin
  Dado un host con el LED apagado que sigue publicando en Thor
  Cuando abro Vör
  Entonces marca la incoherencia («LED apagado, host vivo: revisar el cableado»)
  ```

**DoD:** el DoD base.

#### US-044 (P1)

Como administrador, quiero que el Pi nunca pulse un botón por accidente, para que un reinicio del Pi no apague midgard. _Actor: Jeremi._

- <a id="AC-440"></a>**AC-440** (seguridad): EL SISTEMA DEBERÁ mantener abiertos los contactos de encendido y reset durante el arranque, el apagado y un fallo del Pi, con resistencias de pull-down en el lado del Pi.

- <a id="AC-441"></a>**AC-441** (seguridad)

  ```gherkin
  Dados midgard y nidavellir encendidos
  Cuando el Pi se reinicia 10 veces seguidas, incluido cortándole la corriente
  Entonces ninguno de los dos cambia de estado
  ```

- <a id="AC-442"></a>**AC-442** (seguridad): EL SISTEMA DEBERÁ permitir manejar los pines de energía solo al servicio de energía, y a este solo por una interfaz local que exige una acción autorizada por EP-002.

- <a id="AC-443"></a>**AC-443** (funcional): EL SISTEMA DEBERÁ dejar los botones físicos de los hosts funcionando igual que antes, en paralelo con Vanaheim.

- <a id="AC-444"></a>**AC-444** (seguridad): EL SISTEMA DEBERÁ conectar cada contacto de la placa base a través de un optoacoplador, sin conexión eléctrica directa entre el Pi y los hosts.

- <a id="AC-445"></a>**AC-445** (seguridad): SI el servicio de energía termina a mitad de una pulsación EL SISTEMA DEBERÁ abrir el contacto en 1 s o menos.

**DoD:** el DoD base, más: Prueba de 10 reinicios y 10 cortes de corriente del Pi con los hosts conectados.

#### US-045 (P1)

Como administrador, quiero que tras un apagón que agotó el UPS Vanaheim encienda midgard y nidavellir solo, para que la casa vuelva sin que nadie vaya. _Actor: Jeremi._

- <a id="AC-450"></a>**AC-450** (funcional) · **obligación de prueba**

  ```gherkin
  Dado que el Pi arranca tras un corte de corriente y encuentra midgard y nidavellir con el LED apagado
  Cuando pasan 2 min desde su arranque con la corriente estable
  Entonces enciende midgard y, 3 min después, nidavellir
  ```

- <a id="AC-451"></a>**AC-451** (seguridad): EL SISTEMA DEBERÁ encender solo hosts con el LED apagado y solo una vez por arranque del Pi; nunca apaga ni resetea por su cuenta.

- <a id="AC-452"></a>**AC-452** (funcional): EL SISTEMA DEBERÁ permitir desactivar el encendido automático por host en la configuración.

- <a id="AC-453"></a>**AC-453** (auditoria): EL SISTEMA DEBERÁ registrar el encendido automático en la auditoría con origen «automático tras apagón».

- <a id="AC-454"></a>**AC-454** (limite)

  ```gherkin
  Dado un Pi que se reinicia con la corriente estable y los hosts apagados a propósito
  Cuando arranca
  Entonces no los enciende si el encendido automático está desactivado para ellos
  ```

**DoD:** el DoD base, más: Prueba real cortando la corriente al conjunto (UPS en bypass) con aviso a la familia.

### Requisitos no funcionales y de seguridad

| ID | Requisito | ASVS | OWASP |
|---|---|---|---|
| RNF-106 | Los pines de energía arrancan y caen en estado abierto (pull-down) y solo el servicio de energía puede manejarlos (AC-440 a AC-445) | V4.1.5 | A10 |

### Obligaciones de prueba

| AC | Técnica | Fronteras críticas | Invariantes | Oráculo |
|---|---|---|---|---|
| AC-404 | bva_3_valores | pulsacion_encendido_ms: 399, 400, 401, 599, 600, 601 | la pulsación de encendido nunca dura 4 s o más (eso es un apagado forzado) | Especificación ATX: pulsación corta para encender; 4 s o más fuerzan el apagado (validado por: Jeremi (CP-0.3, 2026-12-25)) |
| AC-410 | bva_3_valores | pulsacion_apagado_ms: 5999, 6000, 6001, 6999, 7000, 7001 | el apagado forzado supera con margen los 4 s del estándar | Especificación ATX y prueba en banco con la placa real (validado por: Jeremi (CP-0.3, 2026-12-25)) |
| AC-450 | tabla_decision, abuso | estado_led_al_arrancar: apagado, encendido, parpadeo, ilegible; segundos_desde_arranque_pi: 119, 120, 121 | solo enciende con el LED apagado; como mucho una vez por host y por arranque; nunca apaga ni resetea | AC-450 a AC-454 (validado por: Jeremi (CP-0.3, 2026-12-25)) |

### Trazabilidad

```mermaid
requirementDiagram

functionalRequirement US_040 {
  id: "US-040"
  text: "Como administrador, quiero encender desde Vör un host apagado, para no ir a pulsar su botón."
  risk: medium
  verifymethod: test
}

functionalRequirement US_041 {
  id: "US-041"
  text: "Como administrador, quiero apagar a la fuerza o resetear un host colgado, para recuperarlo cuando no responde "
  risk: medium
  verifymethod: test
}

functionalRequirement US_043 {
  id: "US-043"
  text: "Como administrador, quiero ver si cada host tiene la fuente encendida, para distinguir «apagado» de «colgado» "
  risk: medium
  verifymethod: test
}

functionalRequirement US_044 {
  id: "US-044"
  text: "Como administrador, quiero que el Pi nunca pulse un botón por accidente, para que un reinicio del Pi no apague"
  risk: medium
  verifymethod: test
}

functionalRequirement US_045 {
  id: "US-045"
  text: "Como administrador, quiero que tras un apagón que agotó el UPS Vanaheim encienda midgard y nidavellir solo, pa"
  risk: medium
  verifymethod: test
}

designConstraint RNF_106 {
  id: "RNF-106"
  text: "Los pines de energía arrancan y caen en estado abierto (pull-down) y solo el servicio de energía puede manejar"
  risk: high
  verifymethod: test
}

element pruebas_US_040 {
  type: "pruebas de aceptación AC-400 a AC-404"
}

element pruebas_US_041 {
  type: "pruebas de aceptación AC-410 a AC-422"
}

element pruebas_US_043 {
  type: "pruebas de aceptación AC-430 a AC-435"
}

element pruebas_US_044 {
  type: "pruebas de aceptación AC-440 a AC-445"
}

element pruebas_US_045 {
  type: "pruebas de aceptación AC-450 a AC-454"
}

pruebas_US_040 - verifies -> US_040
pruebas_US_041 - verifies -> US_041
pruebas_US_043 - verifies -> US_043
pruebas_US_044 - verifies -> US_044
pruebas_US_045 - verifies -> US_045
RNF_106 - traces -> US_044
```

<!-- generado:fin -->
