# PRD — Acciones con PIN (R2)

* **Estado:** approved
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 01-requirements
* **Versión:** 0.1.0
* **Gate:** 0
* **Feature ID:** EP-002
* **ASVS objetivo:** L2
* **Visión general, objetivos y amenazas:** [`vanaheim.md`](vanaheim.md). Fuente de verdad: [`vanaheim.yaml`](vanaheim.yaml).

## Problema y objetivo

Resuelve **actuar sin PC** (OBJ-003) y aporta a **recuperar sin ir** (OBJ-002). Hoy, reiniciar un contenedor o
silenciar una alerta exige abrir el PC, entrar por ssh y escribir el comando. Vör lo hace en 4 pasos o menos:

- en la consola física, con un PIN por acción;
- por ssh, con la llave del usuario.

Lo que Vanaheim puede hacer en cada host lo limita una **lista cerrada**, que valida el propio host.

**No-objetivos:**

- **No hay comandos libres** ni shell remota desde Vör.
- **No se actúa sobre equipos fuera de Yggdrasil:** ni la tablet, ni el NAS, ni los routers de los proveedores.
- **No se cambia la configuración de Yggdrasil:** reglas, umbrales o despliegues.
- **El PIN no se gestiona desde la consola.**

## Lista cerrada propuesta

La revisa Jeremi en CP-0.3; el detalle por host se cierra en el diseño.

| Acción | Destinos | Confirmación |
|---|---|---|
| Reiniciar un contenedor | Los de Yggdrasil y los servicios hermanos de cada host (los que vigila Thor) | Normal; reforzada en midgard |
| Reiniciar un servicio systemd | Lista por host: `pia-tunel`, `wan-balancer`, `dnsmasq`… en midgard; los de Vanaheim | Reforzada en midgard |
| Silenciar una alerta | Cualquier alerta disparada, 1, 4 o 24 h | Normal |
| Quitar un silencio | Solo los creados desde Vör | Normal |
| Lanzar una medida de Sleipnir | wan1 o wan2 | Normal |
| Encender, apagado forzado y reset | midgard y nidavellir (EP-004) | Encender normal; el resto reforzada |

## Recorrido

```mermaid
journey
  title Jeremi reinicia un contenedor caído desde la consola
  section Hoy
    Ve el aviso en la tablet: 4: Jeremi
    Va al PC y abre una terminal: 2: Jeremi
    Entra por ssh y escribe docker restart: 2: Jeremi
  section Con Vör
    Selecciona el servicio caído: 5: Jeremi
    Elige reiniciar y teclea el PIN: 4: Jeremi
    Confirma y ve el resultado en 30 s: 5: Jeremi
```

## Escenarios

| Escenario | Resultado esperado | AC |
|---|---|---|
| Reinicio por ssh | Sin PIN; resultado en 30 s; queda en la auditoría con la huella de la llave | AC-200, AC-205, AC-230 |
| Reinicio desde la consola | PIN, confirmación y resultado | AC-210, AC-204 |
| 3 PIN incorrectos | Bloqueo de 15 min y aviso por Gjallarhorn | AC-213 (MU-003) |
| Alguien vio el PIN | Bloqueo exponencial, aviso y auditoría; cambio de PIN por ssh | AC-214, AC-240 (MU-002) |
| Reiniciar dnsmasq en midgard | Confirmación reforzada escribiendo «midgard» y aviso de que la casa se queda sin DNS | AC-220, AC-221 |
| Orden fuera de la lista o con metacaracteres | El host la rechaza y la registra | AC-203 (MU-005) |
| El Pi comprometido usa la llave | Solo puede pedir lo de la lista, y desde la IP del Pi | RNF-102 (MU-004) |
| midgard no responde | «No se pudo» en 15 s, sin reintento | AC-206 |

## Historias y criterios

<!-- generado:inicio -->
_Sección generada desde `vanaheim.yaml` con `python tools/prd.py`: no editar a mano._

### EP-002 · Acciones con PIN

Lista cerrada por host con comando forzado; PIN en la consola y llave por ssh; confirmaciones; auditoría en journald y Loki. Objetivos: OBJ-003, OBJ-002. MoSCoW: Must.

#### US-020 (P1)

Como administrador por ssh, quiero ejecutar desde Vör una acción de la lista cerrada, para corregir un fallo sin abrir otra terminal. _Actor: Jeremi._

- <a id="AC-200"></a>**AC-200** (funcional)

  ```gherkin
  Dado un contenedor de la lista de midgard caído
  Cuando lo selecciono en Vör, elijo «reiniciar» y confirmo
  Entonces el contenedor se reinicia y Vör muestra el resultado en 30 s o menos
  ```

- <a id="AC-201"></a>**AC-201** (funcional): EL SISTEMA DEBERÁ ofrecer solo las acciones de la lista cerrada: reiniciar un contenedor o servicio de la lista de cada host, silenciar una alerta 1, 4 o 24 h, quitar un silencio creado desde Vör, lanzar una medida de Sleipnir y las de energía (EP-004).

- <a id="AC-202"></a>**AC-202** (seguridad): EL SISTEMA DEBERÁ ejecutar cada acción en el host destino con una llave ssh propia de Vanaheim y un comando forzado que rechaza todo lo que no esté en la lista de ese host.

- <a id="AC-203"></a>**AC-203** (seguridad) · **obligación de prueba**

  ```gherkin
  Dado el comando forzado de midgard
  Cuando recibe «reiniciar ; rm -rf /» o un contenedor fuera de la lista
  Entonces lo rechaza sin ejecutar nada y lo registra
  ```

- <a id="AC-204"></a>**AC-204** (funcional): EL SISTEMA DEBERÁ pedir confirmación explícita (nombre de la acción y del destino) antes de ejecutar cualquier acción.

- <a id="AC-205"></a>**AC-205** (seguridad): EN una sesión ssh EL SISTEMA DEBERÁ autorizar la acción por la llave del usuario que abrió la sesión, sin pedir PIN.

- <a id="AC-206"></a>**AC-206** (error)

  ```gherkin
  Dado el host destino sin responder
  Cuando ejecuto una acción
  Entonces Vör dice que no se pudo, en 15 s o menos, y no la reintenta sola
  ```

- <a id="AC-207"></a>**AC-207** (limite): EL SISTEMA DEBERÁ completar cualquier acción en 4 pasos o menos desde el elemento seleccionado, contando la confirmación.

**DoD:** el DoD base, más: Lista cerrada por host revisada por Jeremi en el PRD antes de implementar.

#### US-021 (P1)

Como administrador frente al monitor, quiero actuar desde la consola física con un PIN, para no necesitar un PC al lado del rack. _Actor: Jeremi._

- <a id="AC-210"></a>**AC-210** (seguridad)

  ```gherkin
  Dada Vör en la consola física
  Cuando elijo una acción
  Entonces Vör pide el PIN antes de la confirmación, y sin el PIN correcto no ejecuta nada
  ```

- <a id="AC-211"></a>**AC-211** (seguridad): EL SISTEMA DEBERÁ pedir el PIN en cada acción: no queda una sesión autorizada abierta.

- <a id="AC-212"></a>**AC-212** (seguridad): EL SISTEMA DEBERÁ ocultar los dígitos del PIN al teclearlo y no mostrar su longitud.

- <a id="AC-213"></a>**AC-213** (seguridad) · **obligación de prueba**: CUANDO se introducen 3 PIN incorrectos seguidos EL SISTEMA DEBERÁ bloquear las acciones de la consola 15 min y avisar por Gjallarhorn.

- <a id="AC-214"></a>**AC-214** (seguridad) · **obligación de prueba**: CUANDO el bloqueo termina y vuelve a haber 3 fallos EL SISTEMA DEBERÁ duplicar el bloqueo (15, 30, 60 min…) hasta un máximo de 24 h.

- <a id="AC-215"></a>**AC-215** (seguridad): EL SISTEMA DEBERÁ comprobar el PIN en un servicio aparte, nunca en el proceso de Vör de la consola, que no puede leer su hash.

- <a id="AC-216"></a>**AC-216** (limite) · **obligación de prueba**: EL SISTEMA DEBERÁ exigir un PIN de 6 a 12 dígitos.

**DoD:** el DoD base.

#### US-022 (P1)

Como administrador, quiero una confirmación reforzada en las acciones que pueden dejar la casa sin red, para no cortarla por un error de dedo. _Actor: Jeremi._

- <a id="AC-220"></a>**AC-220** (seguridad): EL SISTEMA DEBERÁ exigir, para el apagado forzado, el reset y cualquier reinicio sobre midgard, escribir el nombre del host como confirmación.

- <a id="AC-221"></a>**AC-221** (funcional): EL SISTEMA DEBERÁ advertir antes de confirmar que midgard es el router: la casa y la sesión ssh se quedarán sin red.

- <a id="AC-222"></a>**AC-222** (seguridad): EL SISTEMA DEBERÁ rechazar una segunda acción destructiva sobre el mismo host mientras no haya pasado 1 min desde la anterior.

- <a id="AC-223"></a>**AC-223** (funcional)

  ```gherkin
  Dada una confirmación reforzada abierta
  Cuando pasan 30 s sin completarla o pulso Esc
  Entonces se cancela sin ejecutar nada
  ```

- <a id="AC-224"></a>**AC-224** (seguridad)

  ```gherkin
  Dado un host cuyo sondeo dice que está apagado
  Cuando alguien pide un apagado forzado
  Entonces Vör lo rechaza: no hay nada que apagar
  ```

**DoD:** el DoD base.

#### US-023 (P1)

Como administrador, quiero un registro de cada acción, para saber quién hizo qué y desde dónde. _Actor: Jeremi._

- <a id="AC-230"></a>**AC-230** (auditoria): EL SISTEMA DEBERÁ registrar cada acción pedida con: fecha y hora, origen (consola o ssh con la huella de la llave), acción, destino, resultado y duración.

- <a id="AC-231"></a>**AC-231** (auditoria): EL SISTEMA DEBERÁ registrar también los intentos rechazados: PIN incorrecto, bloqueo, acción fuera de lista y destino caído.

- <a id="AC-232"></a>**AC-232** (seguridad): EL SISTEMA DEBERÁ no escribir nunca el PIN, su hash ni el contenido de una llave en el registro.

- <a id="AC-233"></a>**AC-233** (auditoria): EL SISTEMA DEBERÁ registrar en el host destino, además, cada comando que recibe su comando forzado.

- <a id="AC-234"></a>**AC-234** (auditoria): EL SISTEMA DEBERÁ enviar el registro a Loki y conservarlo 400 días; si Loki no responde, en journald del Pi hasta que vuelva.

- <a id="AC-235"></a>**AC-235** (funcional): EL SISTEMA DEBERÁ mostrar en Vör las 20 últimas acciones.

**DoD:** el DoD base.

#### US-024 (P2)

Como administrador, quiero fijar y cambiar el PIN de forma segura, para que nadie lo cambie desde la consola física. _Actor: Jeremi._

- <a id="AC-240"></a>**AC-240** (seguridad): EL SISTEMA DEBERÁ permitir fijar o cambiar el PIN solo con un comando de administración por ssh con sudo, nunca desde Vör.

- <a id="AC-241"></a>**AC-241** (seguridad): EL SISTEMA DEBERÁ guardar solo el hash argon2id del PIN, en un fichero con modo 600 del usuario del servicio de PIN.

- <a id="AC-242"></a>**AC-242** (seguridad): MIENTRAS no haya PIN fijado EL SISTEMA DEBERÁ dejar la consola física en solo lectura.

- <a id="AC-243"></a>**AC-243** (seguridad): EL SISTEMA DEBERÁ rechazar PIN triviales: todos los dígitos iguales o secuencias ascendentes y descendentes (123456, 654321).

- <a id="AC-244"></a>**AC-244** (auditoria): CUANDO se cambia el PIN EL SISTEMA DEBERÁ registrarlo en la auditoría y avisar por Gjallarhorn.

**DoD:** el DoD base.

### Requisitos no funcionales y de seguridad

| ID | Requisito | ASVS | OWASP |
|---|---|---|---|
| RNF-100 | Las acciones desde la consola física exigen un PIN por acción, con bloqueo exponencial tras 3 fallos (AC-210 a AC-216) | V2.2.1 | A07 |
| RNF-101 | El PIN se guarda solo como hash argon2id, legible únicamente por el servicio de PIN; se rechazan PIN triviales (AC-241, AC-243) | V2.4.1 | A04 |
| RNF-104 | La auditoría registra decisiones de autorización aceptadas y rechazadas, sin secretos; los eventos confidenciales van a Loki con acceso restringido (AC-230 a AC-234) | V7.2.1 | A09 |
| RNF-109 | Ningún secreto (PIN, hash, llaves, token) aparece en logs, en Loki, en el repo ni en la salida de un comando (AC-232) | V7.1.1 | A02 |

### Obligaciones de prueba

| AC | Técnica | Fronteras críticas | Invariantes | Oráculo |
|---|---|---|---|---|
| AC-203 | abuso, particion_equivalencia, pbt | orden_recibida: orden exacta de la lista, orden con espacio final, metacaracteres ; && | $() ` > <, destino fuera de la lista, cadena vacía, UTF-8 inválido | solo se ejecuta una orden que coincide byte a byte con una entrada de la lista; nunca se invoca una shell | La lista blanca de cada host, escrita a mano en el PRD de F2 (validado por: Jeremi (CP-0.3, 2026-12-25)) |
| AC-213 | bva_3_valores, tabla_decision, abuso | fallos_seguidos: 2, 3, 4 | con el bloqueo activo, ningún PIN (ni el correcto) ejecuta una acción; un acierto pone el contador a 0 | Regla de AC-213 y AC-214 (validado por: Jeremi (CP-0.3, 2026-12-25)) |
| AC-214 | bva_3_valores, pbt | bloqueos_consecutivos: 1, 2, 7, 8 | duración = min(15 · 2^(n-1), 1440) min; la duración nunca baja mientras no haya un acierto | Cálculo manual de la serie 15, 30, 60, 120, 240, 480, 960, 1440 (validado por: Jeremi (CP-0.3, 2026-12-25)) |
| AC-216 | bva_3_valores, particion_equivalencia | longitud_pin: 5, 6, 7, 11, 12, 13 | solo dígitos 0-9 | Regla de AC-216 (validado por: Jeremi (CP-0.3, 2026-12-25)) |

### Trazabilidad

```mermaid
requirementDiagram

functionalRequirement US_020 {
  id: "US-020"
  text: "Como administrador por ssh, quiero ejecutar desde Vör una acción de la lista cerrada, para corregir un fallo s"
  risk: medium
  verifymethod: test
}

functionalRequirement US_021 {
  id: "US-021"
  text: "Como administrador frente al monitor, quiero actuar desde la consola física con un PIN, para no necesitar un P"
  risk: medium
  verifymethod: test
}

functionalRequirement US_022 {
  id: "US-022"
  text: "Como administrador, quiero una confirmación reforzada en las acciones que pueden dejar la casa sin red, para n"
  risk: medium
  verifymethod: test
}

functionalRequirement US_023 {
  id: "US-023"
  text: "Como administrador, quiero un registro de cada acción, para saber quién hizo qué y desde dónde."
  risk: medium
  verifymethod: test
}

functionalRequirement US_024 {
  id: "US-024"
  text: "Como administrador, quiero fijar y cambiar el PIN de forma segura, para que nadie lo cambie desde la consola f"
  risk: medium
  verifymethod: test
}

designConstraint RNF_100 {
  id: "RNF-100"
  text: "Las acciones desde la consola física exigen un PIN por acción, con bloqueo exponencial tras 3 fallos (AC-210 a"
  risk: high
  verifymethod: test
}

designConstraint RNF_101 {
  id: "RNF-101"
  text: "El PIN se guarda solo como hash argon2id, legible únicamente por el servicio de PIN; se rechazan PIN triviales"
  risk: high
  verifymethod: test
}

designConstraint RNF_104 {
  id: "RNF-104"
  text: "La auditoría registra decisiones de autorización aceptadas y rechazadas, sin secretos; los eventos confidencia"
  risk: high
  verifymethod: test
}

designConstraint RNF_109 {
  id: "RNF-109"
  text: "Ningún secreto (PIN, hash, llaves, token) aparece en logs, en Loki, en el repo ni en la salida de un comando ("
  risk: high
  verifymethod: test
}

element pruebas_US_020 {
  type: "pruebas de aceptación AC-200 a AC-207"
}

element pruebas_US_021 {
  type: "pruebas de aceptación AC-210 a AC-216"
}

element pruebas_US_022 {
  type: "pruebas de aceptación AC-220 a AC-224"
}

element pruebas_US_023 {
  type: "pruebas de aceptación AC-230 a AC-235"
}

element pruebas_US_024 {
  type: "pruebas de aceptación AC-240 a AC-244"
}

pruebas_US_020 - verifies -> US_020
pruebas_US_021 - verifies -> US_021
pruebas_US_022 - verifies -> US_022
pruebas_US_023 - verifies -> US_023
pruebas_US_024 - verifies -> US_024
RNF_100 - traces -> US_021
RNF_101 - traces -> US_024
RNF_104 - traces -> US_023
RNF_109 - traces -> US_023
```

<!-- generado:fin -->
