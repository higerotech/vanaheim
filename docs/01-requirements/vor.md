# PRD — Vör de solo lectura y plataforma del nodo (R1, MVP)

* **Estado:** approved
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 01-requirements
* **Versión:** 0.1.0
* **Gate:** 0
* **Feature ID:** EP-000, EP-001
* **ASVS objetivo:** L2
* **Visión general, objetivos y amenazas:** [`vanaheim.md`](vanaheim.md). Fuente de verdad: [`vanaheim.yaml`](vanaheim.yaml).

## Problema y objetivo

Resuelve la **vista dispersa** (OBJ-001). Hoy, saber qué falla obliga a mirar la tablet, Grafana, ntfy y una sesión
ssh desde el PC. Vör lo junta en una pantalla de terminal, en el monitor junto al rack y por ssh, y sigue informando
aunque midgard (donde viven Mimir y Nornas) haya caído.

**No-objetivos en R1:**

- **No hay acciones.** Llegan en R2 (`acciones.md`).
- **No hay historia propia.** Las gráficas leen la última hora de Mimir.
- **No hay sensores físicos todavía.** El bloque existe y dice «sin sensores» hasta R3 y R5.

## Recorrido

```mermaid
journey
  title Jeremi sospecha que falla internet
  section Hoy
    Abre la tablet o Grafana: 3: Jeremi
    Busca qué WAN cayó: 2: Jeremi
    Abre el PC y entra por ssh a midgard: 1: Jeremi
  section Con Vör
    Mira el monitor junto al rack: 5: Jeremi
    La cabecera dice DEGRADADA, wan2 en rojo: 5: Jeremi
    Entra al detalle de wan2 con Intro: 4: Jeremi
  section Midgard caído
    Vör dice midgard no responde, sondeo local: 4: Jeremi
    Sabe que el problema es midgard, no internet: 5: Jeremi
```

## Escenarios

| Escenario | Resultado esperado | AC |
|---|---|---|
| Todo bien | Cabecera NORMAL; los cuatro bloques con datos frescos | AC-101, AC-106 |
| Cae wan2 | Cabecera DEGRADADA; wan2 marcada con el incidente | AC-100, AC-102 |
| Gjallarhorn no responde | Cabecera SIN DATOS, con el motivo | AC-101 |
| Nornas responde con un resumen de hace 2 min | SIN DATOS con la antigüedad: nunca verde sin saber | AC-110 |
| midgard caído entero | «midgard no responde (sondeo local)» | AC-121 |
| midgard vivo, Nornas caído | «midgard vivo, Yggdrasil sin responder» | AC-122 |
| Token incorrecto | «sin autorización», sin mostrar el token | AC-112 |
| Terminal de 60×20 | Solo el estado global y el tamaño mínimo | AC-151 |
| Ctrl+C en la consola física | Vör se relanza; no hay shell | AC-141, AC-143 (MU-007) |
| Resumen falso de un impostor en la LAN | El sondeo local y el token lo hacen detectable | RNF-108 (MU-010) |

## Contexto técnico ya decidido

- **Fuentes:**
  - el resumen v2 de Hlidskjalf (`/hlidskjalf/resumen`, contrato en yggdrasil
    `docs/02-design/hlidskjalf-v2-contratos.md`), con estado global, incidentes, avisos, nodos y frescura;
  - Mimir, para el detalle y las gráficas;
  - un sondeo local propio.
- **Pantallas:**
  - el monitor HDMI existente, en tty1 (unas 240×67 celdas a 1080p con la fuente por defecto);
  - ssh desde 80×24.
- **Tecnología:** Rust con ratatui, en el workspace de Cargo del repo. Hay un presupuesto de memoria y CPU para el Pi
  3B (1 GB de RAM).

## Historias y criterios

<!-- generado:inicio -->
_Sección generada desde `vanaheim.yaml` con `python tools/prd.py`: no editar a mano._

### EP-000 · Plataforma del nodo

Workspace de Cargo, compilación cruzada a aarch64, empaquetado y despliegue en el Pi, usuarios y permisos, integración con Yggdrasil (alias DNS, Mimir, Loki, tarjeta en Hlidskjalf) y presupuesto de RAM y CPU. Objetivos: OBJ-001, OBJ-002, OBJ-003, OBJ-004. MoSCoW: Must.

#### US-001 (P1)

Como administrador, quiero instalar y actualizar Vanaheim en el Pi con un artefacto compilado por el CI, para no compilar en el Pi y poder volver atrás. _Actor: Jeremi._

- <a id="AC-001"></a>**AC-001** (funcional): CUANDO se fusiona un cambio en main EL CI DEBERÁ publicar un artefacto para aarch64-unknown-linux-gnu con su suma SHA-256.

- <a id="AC-002"></a>**AC-002** (funcional)

  ```gherkin
  Dado un Pi con la versión N instalada
  Cuando se ejecuta el instalador con la versión N+1
  Entonces los servicios quedan en N+1 y la instalación anterior se conserva para volver atrás
  ```

- <a id="AC-003"></a>**AC-003** (funcional)

  ```gherkin
  Dado el Pi en la versión N+1
  Cuando se ejecuta el instalador con --volver
  Entonces los servicios vuelven a N en 60 s o menos
  ```

- <a id="AC-004"></a>**AC-004** (error)

  ```gherkin
  Dado un artefacto cuya suma SHA-256 no coincide
  Cuando se ejecuta el instalador
  Entonces aborta sin tocar la instalación actual y lo dice
  ```

- <a id="AC-005"></a>**AC-005** (funcional): CUANDO el instalador se ejecuta dos veces con la misma versión EL SISTEMA DEBERÁ quedar idéntico y no reiniciar ningún servicio la segunda vez.

- <a id="AC-006"></a>**AC-006** (seguridad): EL SISTEMA DEBERÁ ejecutar cada servicio con su propio usuario sin privilegios; solo el de energía pertenece al grupo gpio y solo el de acciones tiene las llaves ssh.

- <a id="AC-007"></a>**AC-007** (funcional): EL SISTEMA DEBERÁ mostrar en Vör la versión instalada y su commit.

**DoD:** el DoD base, más: Instalador probado en el Pi real y en una VM aarch64 de CI.

#### US-002 (P1)

Como administrador, quiero que Vanaheim quepa holgado en un Pi 3B, para que Vör, la captura y el SO no se pisen. _Actor: Jeremi._

- <a id="AC-010"></a>**AC-010** (limite): EL SISTEMA DEBERÁ mantener la memoria residente (RSS) de Vör en 30 MB o menos con los cuatro bloques llenos.

- <a id="AC-011"></a>**AC-011** (limite) · **obligación de prueba**: EL SISTEMA DEBERÁ mantener la suma de RSS de todos los servicios de Vanaheim en 150 MB o menos, sin contar rtl_433.

- <a id="AC-012"></a>**AC-012** (limite): EL SISTEMA DEBERÁ mantener el uso medio de CPU de Vör en el 10 % de un núcleo o menos con refresco cada 5 s.

- <a id="AC-013"></a>**AC-013** (limite): EL SISTEMA DEBERÁ escribir en la SD 50 MB al día o menos entre todos los servicios de Vanaheim (journald incluido).

- <a id="AC-014"></a>**AC-014** (funcional): CUANDO un servicio supera su límite de memoria de systemd (MemoryMax) EL SISTEMA DEBERÁ reiniciarlo y publicar el reinicio como métrica.

**DoD:** el DoD base, más: Medición de RSS, CPU y escrituras durante 24 h en el Pi real, adjunta al PR.

#### US-003 (P1)

Como administrador, quiero que Vanaheim sea un nodo más de Yggdrasil, para que sus fallos lleguen por la cadena de alertas de siempre. _Actor: Jeremi._

- <a id="AC-020"></a>**AC-020** (funcional): EL SISTEMA DEBERÁ resolver vanaheim.casa.lan a la IP del Pi en el DNS de midgard.

- <a id="AC-021"></a>**AC-021** (funcional): EL SISTEMA DEBERÁ publicar las métricas propias de Vanaheim en un endpoint que Mimir lee con host="vanaheim".

- <a id="AC-022"></a>**AC-022** (error)

  ```gherkin
  Dado un servicio de Vanaheim caído
  Cuando pasan 5 min
  Entonces Gjallarhorn tiene una alerta de ese servicio con host="vanaheim"
  ```

- <a id="AC-023"></a>**AC-023** (funcional): EL SISTEMA DEBERÁ mostrar una tarjeta VANAHEIM en Hlidskjalf con los mismos campos que las de MIDGARD y NIDAVELLIR.

- <a id="AC-024"></a>**AC-024** (funcional): EL SISTEMA DEBERÁ enviar los eventos y la auditoría de Vanaheim a Loki con la etiqueta host="vanaheim".

**DoD:** el DoD base, más: Reglas nuevas con pruebas de promtool en el repo yggdrasil; Consultas probadas contra el Mimir real.

### EP-001 · Vör de solo lectura

Cuatro bloques (red, nodos y servicios, alertas, sensores), detalle por entidad, frescura, sondeo local y dos pantallas (consola física y ssh). Objetivos: OBJ-001. MoSCoW: Must.

#### US-010 (P1)

Como administrador, quiero ver en una sola pantalla el estado global y los cuatro bloques (red, nodos y servicios, alertas, sensores), para saber qué falla sin abrir otra herramienta. _Actor: Jeremi._

- <a id="AC-100"></a>**AC-100** (funcional)

  ```gherkin
  Dado un resumen de Hlidskjalf en estado DEGRADADA con un incidente de wan2
  Cuando abro Vör
  Entonces la cabecera dice DEGRADADA y el bloque de red marca wan2 con la severidad y el título del incidente
  ```

- <a id="AC-101"></a>**AC-101** (funcional): EL SISTEMA DEBERÁ mostrar el estado global con el mismo valor que estado_global.estado del resumen (NORMAL, DEGRADADA, CRITICA o SIN_DATOS).

- <a id="AC-102"></a>**AC-102** (funcional): EL SISTEMA DEBERÁ mostrar en el bloque de red, por WAN: en ruta, pérdida, latencia p95 y la última medida de Sleipnir; y el túnel PIA con su número de equipos.

- <a id="AC-103"></a>**AC-103** (funcional): EL SISTEMA DEBERÁ mostrar en el bloque de nodos, por host (midgard, nidavellir, vanaheim): CPU, RAM, temperatura, disco más lleno, servicios caídos, último respaldo y última actualización.

- <a id="AC-104"></a>**AC-104** (funcional): EL SISTEMA DEBERÁ listar en el bloque de alertas los incidentes y avisos del resumen, ordenados por severidad y después por antigüedad, con los silenciados aparte.

- <a id="AC-105"></a>**AC-105** (funcional): EL SISTEMA DEBERÁ mostrar en el bloque de sensores cada sensor dado de alta con su valor, su unidad y su frescura; sin sensores, el bloque lo dice.

- <a id="AC-106"></a>**AC-106** (limite): EL SISTEMA DEBERÁ refrescar los datos cada 5 s y pintar la primera pantalla en 2 s o menos desde que se lanza.

- <a id="AC-107"></a>**AC-107** (seguridad): EL SISTEMA DEBERÁ ser de solo lectura en R1: ninguna tecla de Vör cambia nada fuera de su propia vista.

**DoD:** el DoD base, más: Cronometraje de 5 casos frente a las herramientas actuales (línea base de OBJ-001).

#### US-011 (P1)

Como administrador, quiero que Vör diga cuándo un dato es viejo o falta, para no fiarme de un verde que no sabe. _Actor: Jeremi._

- <a id="AC-110"></a>**AC-110** (funcional) · **obligación de prueba**: CUANDO el último resumen recibido tiene más de 60 s EL SISTEMA DEBERÁ poner la cabecera en SIN DATOS con la antigüedad, como la tablet.

- <a id="AC-111"></a>**AC-111** (funcional): EL SISTEMA DEBERÁ atenuar y marcar con su antigüedad cada bloque cuya fuente (frescura del resumen o Mimir) supere su umbral.

- <a id="AC-112"></a>**AC-112** (error)

  ```gherkin
  Dado que Nornas responde 401 por un token incorrecto
  Cuando Vör pide el resumen
  Entonces muestra «sin autorización» en la cabecera, no un estado y nunca el token
  ```

- <a id="AC-113"></a>**AC-113** (error)

  ```gherkin
  Dado un resumen con un campo desconocido o una versión distinta de 2
  Cuando Vör lo recibe
  Entonces sigue pintando lo que conoce y avisa de la versión, sin cerrarse
  ```

- <a id="AC-114"></a>**AC-114** (error): SI la terminal se redimensiona o una respuesta no se puede leer, EL SISTEMA DEBERÁ seguir funcionando y no dejar la terminal en modo raw al salir.

**DoD:** el DoD base.

#### US-012 (P1)

Como administrador, quiero que Vör sepa por sí mismo si midgard, nidavellir o internet responden, para diagnosticar aunque midgard (donde viven Mimir y Nornas) haya caído. _Actor: Jeremi._

- <a id="AC-120"></a>**AC-120** (funcional): EL SISTEMA DEBERÁ sondear desde el Pi cada 10 s: ping a midgard y nidavellir, DNS de midgard, TCP al puerto de Nornas y ping a dos destinos de internet.

- <a id="AC-121"></a>**AC-121** (funcional)

  ```gherkin
  Dado midgard sin responder al ping ni a Nornas
  Cuando abro Vör
  Entonces la cabecera dice «midgard no responde (sondeo local)» con la hora del último contacto, en lugar de un estado del resumen
  ```

- <a id="AC-122"></a>**AC-122** (funcional)

  ```gherkin
  Dado midgard que responde al ping pero Nornas no
  Cuando abro Vör
  Entonces distingue «midgard vivo, Yggdrasil sin responder»
  ```

- <a id="AC-123"></a>**AC-123** (funcional): EL SISTEMA DEBERÁ publicar el resultado del sondeo local como métricas, para que Mimir vea también la vista desde el Pi.

- <a id="AC-124"></a>**AC-124** (limite) · **obligación de prueba**: EL SISTEMA DEBERÁ declarar caído un destino tras 3 sondeos fallidos seguidos y recuperado tras 1 bueno.

**DoD:** el DoD base.

#### US-013 (P2)

Como administrador, quiero entrar al detalle de una entidad (WAN, host, servicio, alerta o sensor), para ver sus datos y su historia reciente sin salir de Vör. _Actor: Jeremi._

- <a id="AC-130"></a>**AC-130** (funcional)

  ```gherkin
  Dado el bloque de alertas con un incidente seleccionado
  Cuando pulso Intro
  Entonces veo sus alertas, etiquetas, desde cuándo y si está silenciado
  ```

- <a id="AC-131"></a>**AC-131** (funcional): EL SISTEMA DEBERÁ mostrar en el detalle de un host o una WAN una gráfica de la última hora de su métrica principal, leída de Mimir.

- <a id="AC-132"></a>**AC-132** (funcional): EL SISTEMA DEBERÁ permitir navegar entre bloques y elementos solo con el teclado (Tab, flechas, Intro, Esc) y mostrar la ayuda con «?».

- <a id="AC-133"></a>**AC-133** (funcional): EL SISTEMA DEBERÁ filtrar la lista de alertas o servicios por texto con «/».

- <a id="AC-134"></a>**AC-134** (error)

  ```gherkin
  Dado Mimir sin responder
  Cuando abro el detalle de un host
  Entonces la gráfica dice «Mimir sin responder» y el resto del detalle se ve
  ```

**DoD:** el DoD base.

#### US-014 (P1)

Como miembro de la familia, quiero ver Vör siempre en el monitor junto al rack, para saber de un vistazo si la casa está bien. _Actor: Familia._

- <a id="AC-140"></a>**AC-140** (funcional): CUANDO arranca el Pi EL SISTEMA DEBERÁ mostrar Vör en tty1 en 90 s o menos, sin pedir usuario.

- <a id="AC-141"></a>**AC-141** (funcional): CUANDO Vör termina o falla en la consola EL SISTEMA DEBERÁ relanzarla en 10 s o menos.

- <a id="AC-142"></a>**AC-142** (seguridad): EL SISTEMA DEBERÁ ejecutar Vör de la consola con un usuario sin shell interactiva, sin sudo y sin acceso a llaves ni secretos.

- <a id="AC-143"></a>**AC-143** (seguridad)

  ```gherkin
  Dada Vör en la consola
  Cuando alguien pulsa Ctrl+C, Ctrl+Z o Ctrl+Alt+F2
  Entonces no obtiene una shell: Vör se relanza o la otra consola pide usuario y contraseña
  ```

- <a id="AC-144"></a>**AC-144** (funcional): EL SISTEMA DEBERÁ usar en el monitor HDMI una fuente y un tamaño con los que los cuatro bloques quepan sin desplazamiento.

- <a id="AC-145"></a>**AC-145** (funcional): EL SISTEMA DEBERÁ evitar que el monitor se apague por inactividad mientras Vör está en la consola.

**DoD:** el DoD base, más: Prueba en el monitor HDMI real con foto en el PR.

#### US-015 (P1)

Como administrador, quiero abrir Vör por ssh desde el PC o el móvil, para ver la casa desde cualquier terminal de la LAN. _Actor: Jeremi._

- <a id="AC-150"></a>**AC-150** (funcional) · **obligación de prueba**

  ```gherkin
  Dada una terminal de 80x24
  Cuando abro Vör por ssh
  Entonces veo el estado global y los cuatro bloques en forma compacta, sin cortar texto a media palabra
  ```

- <a id="AC-151"></a>**AC-151** (limite): SI la terminal mide menos de 80x24 EL SISTEMA DEBERÁ mostrar solo el estado global y un aviso con el tamaño mínimo.

- <a id="AC-152"></a>**AC-152** (funcional): EL SISTEMA DEBERÁ funcionar en terminales sin color verdadero (256 colores) y comunicar la severidad también con texto o símbolo, no solo con color.

- <a id="AC-153"></a>**AC-153** (funcional): EL SISTEMA DEBERÁ permitir varias sesiones de Vör a la vez (consola y ssh) sin que una afecte a otra.

- <a id="AC-154"></a>**AC-154** (limite): EL SISTEMA DEBERÁ ser usable con 200 ms de latencia de red en la sesión ssh (redibujo incremental).

**DoD:** el DoD base, más: Prueba desde un móvil con Termius o similar.

### Requisitos no funcionales y de seguridad

| ID | Requisito | ASVS | OWASP |
|---|---|---|---|
| RNF-001 | Primera pantalla de Vör en 2 s o menos; refresco cada 5 s | — | — |
| RNF-002 | Vör 30 MB de RSS o menos; Vanaheim entero 150 MB o menos sin rtl_433; 50 MB al día o menos de escrituras en la SD | — | — |
| RNF-003 | La consola muestra Vör en 90 s tras el arranque y la relanza en 10 s si termina | — | — |
| RNF-004 | Vör sigue informando con midgard caído gracias al sondeo local; nada de Vanaheim depende de internet | — | — |
| RNF-005 | Cada servicio de Vanaheim publica sus métricas en Mimir y sus eventos en Loki con host=vanaheim | — | — |
| RNF-006 | La severidad se comunica con texto o símbolo además del color | — | — |
| RNF-105 | Los artefactos se verifican por SHA-256 al instalar; cargo audit y cargo deny en el CI; Cargo.lock versionado (AC-001, AC-004) | V14.2.1 | A03 |
| RNF-107 | Vör en la consola corre con un usuario sin shell ni privilegios y se relanza al terminar; ninguna tecla da una shell (AC-142, AC-143) | V4.1.3 | A01 |
| RNF-108 | Vör pide el resumen con el token de Hlidskjalf y, si Nornas no responde, lo dice; el sondeo local confirma de forma independiente si midgard vive (AC-112, AC-121) | V9.2.1 | A08 |

### Obligaciones de prueba

| AC | Técnica | Fronteras críticas | Invariantes | Oráculo |
|---|---|---|---|---|
| AC-011 | bva_3_valores | rss_total_mb: 149, 150, 151 | — | Presupuesto de RNF-002 sobre los 907 MiB del Pi (validado por: Jeremi (CP-0.3, 2026-12-25)) |
| AC-110 | bva_3_valores | antiguedad_resumen_s: 59, 60, 61 | con más de 60 s nunca se muestra NORMAL | Contrato de Hlidskjalf V2, sección 4 (la tablet usa 60 s) (validado por: Jeremi (CP-0.3, 2026-12-25)) |
| AC-124 | bva_3_valores, tabla_decision | fallos_sondeo_seguidos: 2, 3, 4 | un sondeo bueno recupera el destino | Regla de AC-124 (validado por: Jeremi (CP-0.3, 2026-12-25)) |
| AC-150 | bva_3_valores | tamano_terminal: 79x24, 80x23, 80x24, 81x25, 240x67 | nunca se corta una palabra a la mitad; el estado global se ve en cualquier tamaño | AC-150 y AC-151; capturas aprobadas por Jeremi (pruebas de instantánea) (validado por: Jeremi (CP-0.3, 2026-12-25)) |

### Trazabilidad

```mermaid
requirementDiagram

functionalRequirement US_001 {
  id: "US-001"
  text: "Como administrador, quiero instalar y actualizar Vanaheim en el Pi con un artefacto compilado por el CI, para "
  risk: medium
  verifymethod: test
}

functionalRequirement US_002 {
  id: "US-002"
  text: "Como administrador, quiero que Vanaheim quepa holgado en un Pi 3B, para que Vör, la captura y el SO no se pise"
  risk: medium
  verifymethod: test
}

functionalRequirement US_003 {
  id: "US-003"
  text: "Como administrador, quiero que Vanaheim sea un nodo más de Yggdrasil, para que sus fallos lleguen por la caden"
  risk: medium
  verifymethod: test
}

functionalRequirement US_010 {
  id: "US-010"
  text: "Como administrador, quiero ver en una sola pantalla el estado global y los cuatro bloques (red, nodos y servic"
  risk: medium
  verifymethod: test
}

functionalRequirement US_011 {
  id: "US-011"
  text: "Como administrador, quiero que Vör diga cuándo un dato es viejo o falta, para no fiarme de un verde que no sab"
  risk: medium
  verifymethod: test
}

functionalRequirement US_012 {
  id: "US-012"
  text: "Como administrador, quiero que Vör sepa por sí mismo si midgard, nidavellir o internet responden, para diagnos"
  risk: medium
  verifymethod: test
}

functionalRequirement US_013 {
  id: "US-013"
  text: "Como administrador, quiero entrar al detalle de una entidad (WAN, host, servicio, alerta o sensor), para ver s"
  risk: medium
  verifymethod: test
}

functionalRequirement US_014 {
  id: "US-014"
  text: "Como miembro de la familia, quiero ver Vör siempre en el monitor junto al rack, para saber de un vistazo si la"
  risk: medium
  verifymethod: test
}

functionalRequirement US_015 {
  id: "US-015"
  text: "Como administrador, quiero abrir Vör por ssh desde el PC o el móvil, para ver la casa desde cualquier terminal"
  risk: medium
  verifymethod: test
}

designConstraint RNF_001 {
  id: "RNF-001"
  text: "Primera pantalla de Vör en 2 s o menos; refresco cada 5 s"
  risk: high
  verifymethod: test
}

designConstraint RNF_002 {
  id: "RNF-002"
  text: "Vör 30 MB de RSS o menos; Vanaheim entero 150 MB o menos sin rtl_433; 50 MB al día o menos de escrituras en la"
  risk: high
  verifymethod: test
}

designConstraint RNF_003 {
  id: "RNF-003"
  text: "La consola muestra Vör en 90 s tras el arranque y la relanza en 10 s si termina"
  risk: high
  verifymethod: test
}

designConstraint RNF_004 {
  id: "RNF-004"
  text: "Vör sigue informando con midgard caído gracias al sondeo local; nada de Vanaheim depende de internet"
  risk: high
  verifymethod: test
}

designConstraint RNF_005 {
  id: "RNF-005"
  text: "Cada servicio de Vanaheim publica sus métricas en Mimir y sus eventos en Loki con host=vanaheim"
  risk: high
  verifymethod: test
}

designConstraint RNF_006 {
  id: "RNF-006"
  text: "La severidad se comunica con texto o símbolo además del color"
  risk: high
  verifymethod: test
}

designConstraint RNF_105 {
  id: "RNF-105"
  text: "Los artefactos se verifican por SHA-256 al instalar; cargo audit y cargo deny en el CI; Cargo.lock versionado "
  risk: high
  verifymethod: test
}

designConstraint RNF_107 {
  id: "RNF-107"
  text: "Vör en la consola corre con un usuario sin shell ni privilegios y se relanza al terminar; ninguna tecla da una"
  risk: high
  verifymethod: test
}

designConstraint RNF_108 {
  id: "RNF-108"
  text: "Vör pide el resumen con el token de Hlidskjalf y, si Nornas no responde, lo dice; el sondeo local confirma de "
  risk: high
  verifymethod: test
}

element pruebas_US_001 {
  type: "pruebas de aceptación AC-001 a AC-007"
}

element pruebas_US_002 {
  type: "pruebas de aceptación AC-010 a AC-014"
}

element pruebas_US_003 {
  type: "pruebas de aceptación AC-020 a AC-024"
}

element pruebas_US_010 {
  type: "pruebas de aceptación AC-100 a AC-107"
}

element pruebas_US_011 {
  type: "pruebas de aceptación AC-110 a AC-114"
}

element pruebas_US_012 {
  type: "pruebas de aceptación AC-120 a AC-124"
}

element pruebas_US_013 {
  type: "pruebas de aceptación AC-130 a AC-134"
}

element pruebas_US_014 {
  type: "pruebas de aceptación AC-140 a AC-145"
}

element pruebas_US_015 {
  type: "pruebas de aceptación AC-150 a AC-154"
}

pruebas_US_001 - verifies -> US_001
pruebas_US_002 - verifies -> US_002
pruebas_US_003 - verifies -> US_003
pruebas_US_010 - verifies -> US_010
pruebas_US_011 - verifies -> US_011
pruebas_US_012 - verifies -> US_012
pruebas_US_013 - verifies -> US_013
pruebas_US_014 - verifies -> US_014
pruebas_US_015 - verifies -> US_015
RNF_001 - traces -> US_010
RNF_002 - traces -> US_002
RNF_003 - traces -> US_014
RNF_004 - traces -> US_012
RNF_005 - traces -> US_003
RNF_006 - traces -> US_015
RNF_105 - traces -> US_001
RNF_107 - traces -> US_014
RNF_108 - traces -> US_011
RNF_108 - traces -> US_012
```

<!-- generado:fin -->
