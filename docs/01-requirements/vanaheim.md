# PRD — Vanaheim (visión general del Gate 0)

* **Estado:** approved
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 01-requirements
* **Versión:** 0.1.0
* **Gate:** 0
* **Feature ID:** VAN (épicas EP-000 a EP-006)
* **ASVS objetivo:** L2, por las acciones sobre el router y los datos de ocupación
* **Fuente de verdad:** [`vanaheim.yaml`](vanaheim.yaml). Este documento la presenta; si discrepan, manda el YAML.

## Problema

Aprobado en CP-0.1 por Jeremi el 2026-12-25.

> Como administrador de la casa, tengo dificultad para saber qué falla y actuar sobre ello, porque el estado está
> repartido entre la tablet, Grafana, los avisos de ntfy y sesiones ssh desde el PC. Además, los hosts no vuelven
> solos tras un apagón que agota el UPS, y no hay medida del mundo físico (agua, clima, puertas). Eso resulta en
> diagnósticos lentos, visitas físicas para pulsar botones y eventos de la casa de los que me entero por casualidad.

**Evidencia:**

- Mimir registra 2 apagones en 90 días, con 55 min de `CorrienteCaida` disparada.
- midgard y nidavellir arrancaron 12 veces cada uno desde el 2026-10-15.
- Los hosts no arrancan solos al volver la corriente (Jeremi).

**JTBD.** Cuando algo falla en la casa, quiero verlo y corregirlo desde una sola pantalla, sin PC ni visita física,
para recuperar el servicio rápido y saber qué pasa en el mundo físico.

**Alcance negativo:**

- acceso fuera de la LAN;
- actuadores domésticos;
- wifi y transmisión por radio;
- Zigbee, Z-Wave y Home Assistant;
- NUT, hasta conocer el UPS;
- reemplazar Hlidskjalf;
- videovigilancia.

## Objetivos

| ID | Objetivo | KR | Línea base | Plazo |
|---|---|---|---|---|
| OBJ-001 | Vista única del estado de la casa | Diagnóstico en 30 s o menos, en 5 de 5 casos | Se mide en el primer Bolt de F1 | Cierre de F1 |
| OBJ-002 | Recuperar los hosts sin presencia física | Host operativo en 10 min o menos desde la acción, en 3 de 3 pruebas por host | Se mide en el primer Bolt de F4 | Cierre de F4 |
| OBJ-003 | Actuar sin PC y sin riesgo | 4 pasos o menos por acción; 100 % auditado; 0 acciones sin autorización | Hoy: PC, ssh y comando | Cierre de F2 |
| OBJ-004 | Ver el mundo físico | 100 % de los sensores dados de alta con dato fresco; aviso en 15 min o menos si uno calla; Urd cumple sus 5 criterios | 0 sensores | Cierre de F3 y F5 |
| OBJ-005 | Conocer el entorno de radio | Inventario de 7 días en 433 y 868 MHz; barrido cada 6 h o menos; ADS-B a demanda | No existe | Cierre de F6 |

## Mapa de impacto

```mermaid
flowchart LR
  OBJ1[OBJ-001 Vista única] --> A1[Jeremi abre Vör<br/>en lugar de 3 herramientas] --> EP1[EP-001 Vör de solo lectura]
  OBJ3[OBJ-003 Actuar sin PC] --> A3[Jeremi actúa desde Vör<br/>con PIN o llave] --> EP2[EP-002 Acciones con PIN]
  OBJ2[OBJ-002 Recuperar sin ir] --> A2[Vanaheim pulsa los botones<br/>de midgard y nidavellir] --> EP4[EP-004 Energía por GPIO]
  OBJ2 --> A3
  OBJ4[OBJ-004 Mundo físico] --> A4[Los sensores publican<br/>y avisan si callan] --> EP3[EP-003 Urd]
  A4 --> EP5[EP-005 Sensores de 433 MHz]
  OBJ5[OBJ-005 Entorno de radio] --> A5[El SDR inventaría y barre] --> EP6[EP-006 Evaluación de RF]
  EP0[EP-000 Plataforma del nodo] -.-> EP1 & EP2 & EP3 & EP4 & EP5 & EP6
```

## Épicas y prioridad

Prioridad por **MoSCoW**: no hay datos de alcance ni de esfuerzo para RICE o WSJF. El orden de construcción lo
decidió Jeremi el 2026-12-25.

| ID | Épica | Objetivos | MoSCoW | Release |
|---|---|---|---|---|
| EP-000 | Plataforma del nodo: workspace de Cargo, compilación cruzada a aarch64, despliegue en el Pi, usuarios, integración con Yggdrasil y presupuesto de RAM y CPU | OBJ-001 a OBJ-004 | Must | R1 |
| EP-001 | Vör de solo lectura: cuatro bloques, detalle, frescura, sondeo local, consola y ssh | OBJ-001 | Must | R1 |
| EP-002 | Acciones con PIN: lista cerrada por host, PIN en la consola, llave por ssh, auditoría | OBJ-003, OBJ-002 | Must | R2 |
| EP-003 | Urd en Vanaheim: el PRD v0.1.0 sigue vigente; cambian el destino (el Pi), el lenguaje (Rust) y el enlace (ADR) | OBJ-004 | Should | R3 |
| EP-004 | Energía por GPIO: encender, apagado forzado, reset y LED de encendido de midgard y nidavellir | OBJ-002 | Must | R4 |
| EP-005 | Sensores de 433 MHz: rtl_433, alta por modelo e ID, clima, puertas y PIR | OBJ-004 | Should | R5 |
| EP-006 | Evaluación de RF: inventario, barrido y ADS-B, con turnos o un segundo dongle | OBJ-005 | Could | R6 |

**Corte del MVP:** R1, «ver». Da valor sin comprar hardware y resuelve el primer problema. R2 a R6 siguen el orden
decidido.

## Contexto (C4)

```mermaid
C4Context
  title Vanaheim en la casa
  Person(jeremi, "Jeremi", "Administrador: ve y actúa")
  Person(familia, "Familia", "Mira la consola física")
  System(vanaheim, "Vanaheim", "Raspberry Pi 3B: Vör, captura de sensores, energía por GPIO")
  System_Ext(yggdrasil, "Yggdrasil en midgard", "Mimir, Gjallarhorn, Nornas y Hlidskjalf, Loki")
  System_Ext(hosts, "midgard y nidavellir", "Hosts de la casa: router y servidor")
  System_Ext(tanque, "Tanque de agua", "Arduino Mega con HC-SR04 y DHT11")
  System_Ext(radio, "Emisores de radio", "Sensores de 433 MHz, aviones, cualquier emisor de la zona")
  Rel(jeremi, vanaheim, "Vör por ssh o en la consola")
  Rel(familia, vanaheim, "Vör en la consola física")
  Rel(vanaheim, yggdrasil, "Lee el resumen y Mimir; publica métricas y eventos", "HTTP en la LAN")
  Rel(vanaheim, hosts, "Acciones de la lista cerrada; botones y LED", "ssh y GPIO")
  Rel(tanque, vanaheim, "Tramas URD1", "USB serie")
  Rel(radio, vanaheim, "Señales", "RF 24-1766 MHz")
  UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")
```

Los niveles Container y Component se dibujan en 02-design.

## PRD por épica

| PRD | Épicas | Release |
|---|---|---|
| [`vor.md`](vor.md) | EP-000, EP-001 | R1 (MVP) |
| [`acciones.md`](acciones.md) | EP-002 | R2 |
| [`urd-anexo.md`](urd-anexo.md) | EP-003 | R3 |
| [`energia.md`](energia.md) | EP-004 | R4 |
| EP-005 y EP-006 | Sensores de 433 MHz y evaluación de RF: quedan como épicas hasta un incremento 0.1.x del Gate 0 (CP-0.2) | R5 y R6 |


## Evaluación inicial de amenazas

El threat model completo (STRIDE y DREAD por componente) se hace en 02-design. Esta es la evaluación inicial del
Gate 0, con las fronteras de confianza del flujo de datos.

```mermaid
flowchart LR
  subgraph F1[Frontera física: delante del rack]
    persona[Persona en la consola]
  end
  subgraph LAN[Frontera de red: LAN de la casa]
    jer[Jeremi por ssh]
    nornas[(Nornas y Mimir en midgard)]
    loki[(Loki)]
    subgraph HOSTS[Frontera de privilegio: hosts]
      fc{{Comando forzado}}
      docker[contenedores y servicios]
    end
  end
  subgraph PI[Vanaheim]
    vorc[Vör de la consola, sin privilegios]
    vors[Vör de la sesión ssh]
    pin[[Servicio de PIN]]
    acc[[Servicio de acciones con las llaves]]
    ener[[Servicio de energía, GPIO]]
    sondeo[Sondeo local]
  end
  subgraph FIS[Frontera eléctrica: optoacopladores]
    placas[Botones y LED de las placas]
  end
  subgraph RF[Frontera de radio: el aire]
    emisores[Sensores y cualquier emisor]
  end
  persona -- teclas y PIN --> vorc
  jer -- ssh con llave --> vors
  vorc -- PIN --> pin
  pin -- acción autorizada --> acc
  vors -- acción con identidad ssh --> acc
  acc -- ssh con llave propia --> fc
  fc -- orden de la lista --> docker
  acc -- energía autorizada --> ener
  ener -- pulsos --> placas
  placas -- LED --> ener
  nornas -- resumen con token --> vorc & vors
  sondeo -- ping, DNS, TCP --> nornas
  acc -- auditoría --> loki
  emisores -. RF sin autenticar .-> PI
```

<!-- generado:inicio -->
_Sección generada desde `vanaheim.yaml` con `python tools/prd.py`: no editar a mano._

**ASVS objetivo: L2.** Vanaheim guarda llaves que reinician y apagan el router de la casa, y datos de ocupación confidenciales. Hay acceso físico (consola) y de red (ssh).

### Escenarios de abuso

| ID | Quién | Abuso | Impacto | Historia | OWASP |
|---|---|---|---|---|---|
| MU-001 | Visita o persona con acceso físico | Usa la consola física para reiniciar midgard o apagar un host | Casa sin red; servicios caídos | US-021 | A01 |
| MU-002 | Persona que mira por encima del hombro | Ve el PIN al teclearlo y actúa después | Igual que MU-001 | US-021 | A07 |
| MU-003 | Atacante con acceso a la consola | Prueba PIN hasta acertar | Igual que MU-001 | US-021 | A07 |
| MU-004 | Atacante que compromete el Pi | Usa las llaves de acciones para ejecutar comandos arbitrarios en midgard | Toma del router | US-020 | A01 |
| MU-005 | Atacante que compromete el Pi | Inyecta argumentos en el comando forzado (; && $()) para salir de la lista | Ejecución arbitraria en el host | US-020 | A05 |
| MU-006 | Fallo, no persona | Un pulso espurio del GPIO al arrancar el Pi apaga midgard | Casa sin red en bucle | US-044 | A10 |
| MU-007 | Persona con acceso a la consola | Sale de Vör a una shell con Ctrl+C o cambiando de consola | Shell en el Pi | US-014 | A01 |
| MU-008 | Atacante en la LAN | Lee la auditoría o los eventos en Loki para saber cuándo la casa está vacía | Robo | US-023 | A01 |
| MU-009 | Quien manipula la cadena de suministro | Un artefacto o una crate alterados se instalan en el Pi | Compromiso del Pi y de las llaves | US-001 | A03 |
| MU-010 | Atacante en la LAN | Se hace pasar por Nornas y entrega a Vör un resumen falso «todo NORMAL» | Un fallo real pasa inadvertido | US-010 | A08 |

### Evaluación inicial (DREAD)

Probabilidad = (Reproducibilidad + Explotabilidad + Descubribilidad) / 30; impacto = (Daño + Usuarios afectados) / 20.

| ID | Activo | Escenario | D | R | E | A | Di | Media | Requisito |
|---|---|---|---|---|---|---|---|---|---|
| THR-003 | Consola física | MU-001, MU-003 | 7 | 8 | 7 | 6 | 9 | 7.4 | RNF-100 |
| THR-002 | Comando forzado de los hosts | MU-005 | 9 | 6 | 5 | 9 | 5 | 6.8 | RNF-103 |
| THR-006 | Consola física | MU-007 | 7 | 6 | 6 | 7 | 8 | 6.8 | RNF-107 |
| THR-001 | Llaves ssh de acciones | MU-004 | 9 | 5 | 4 | 9 | 5 | 6.4 | RNF-102 |
| THR-004 | Hash del PIN | MU-002 | 7 | 5 | 6 | 6 | 6 | 6.0 | RNF-101 |
| THR-007 | Eventos y auditoría | MU-008 | 6 | 6 | 5 | 5 | 5 | 5.4 | RNF-104 |
| THR-008 | Artefactos de despliegue | MU-009 | 9 | 3 | 3 | 9 | 3 | 5.4 | RNF-105 |
| THR-005 | Pines de energía | MU-006 | 8 | 3 | 2 | 9 | 2 | 4.8 | RNF-106 |
| THR-009 | Resumen de Hlidskjalf | MU-010 | 5 | 4 | 4 | 7 | 4 | 4.8 | RNF-108 |

```mermaid
quadrantChart
  title DREAD inicial de Vanaheim
  x-axis Poco probable --> Muy probable
  y-axis Poco impacto --> Mucho impacto
  quadrant-1 Mitigar ya
  quadrant-2 Mitigar en el diseño
  quadrant-3 Aceptar y vigilar
  quadrant-4 Detectar pronto
  THR003: [0.80, 0.65]
  THR002: [0.53, 0.90]
  THR006: [0.67, 0.70]
  THR001: [0.47, 0.90]
  THR004: [0.57, 0.65]
  THR007: [0.53, 0.55]
  THR008: [0.30, 0.90]
  THR005: [0.23, 0.85]
  THR009: [0.40, 0.60]
```

### Requisitos de seguridad

| ID | Requisito | ASVS | Nivel | OWASP |
|---|---|---|---|---|
| RNF-100 | Las acciones desde la consola física exigen un PIN por acción, con bloqueo exponencial tras 3 fallos (AC-210 a AC-216) | V2.2.1 | L2 | A07 |
| RNF-101 | El PIN se guarda solo como hash argon2id, legible únicamente por el servicio de PIN; se rechazan PIN triviales (AC-241, AC-243) | V2.4.1 | L2 | A04 |
| RNF-102 | Cada host acepta las llaves de Vanaheim solo con comando forzado, sin pty, sin reenvío y desde la IP del Pi (from=) | V4.1.3 | L2 | A01 |
| RNF-103 | El comando forzado valida la orden contra una lista blanca exacta (acción y destino) y nunca la pasa a una shell | V5.1.3 | L2 | A05 |
| RNF-104 | La auditoría registra decisiones de autorización aceptadas y rechazadas, sin secretos; los eventos confidenciales van a Loki con acceso restringido (AC-230 a AC-234) | V7.2.1 | L2 | A09 |
| RNF-105 | Los artefactos se verifican por SHA-256 al instalar; cargo audit y cargo deny en el CI; Cargo.lock versionado (AC-001, AC-004) | V14.2.1 | L2 | A03 |
| RNF-106 | Los pines de energía arrancan y caen en estado abierto (pull-down) y solo el servicio de energía puede manejarlos (AC-440 a AC-445) | V4.1.5 | L2 | A10 |
| RNF-107 | Vör en la consola corre con un usuario sin shell ni privilegios y se relanza al terminar; ninguna tecla da una shell (AC-142, AC-143) | V4.1.3 | L2 | A01 |
| RNF-108 | Vör pide el resumen con el token de Hlidskjalf y, si Nornas no responde, lo dice; el sondeo local confirma de forma independiente si midgard vive (AC-112, AC-121) | V9.2.1 | L2 | A08 |
| RNF-109 | Ningún secreto (PIN, hash, llaves, token) aparece en logs, en Loki, en el repo ni en la salida de un comando (AC-232) | V7.1.1 | L2 | A02 |

### Excepciones

- **ASVS V2.1.1 (contraseñas de 12 caracteres o más)**: El PIN de 6 a 12 dígitos solo sirve en la consola física, junto al rack, con bloqueo exponencial y aviso; no es una credencial de red. Aprobada por: Jeremi (CP-0.3, 2026-12-25).

<!-- generado:fin -->

## Pendiente del Gate 0

- **CP-0.3:** Jeremi valida:
  - los AC, el DoD y las fronteras críticas de las obligaciones de prueba;
  - la lista cerrada de acciones;
  - el encendido automático tras un apagón (US-045);
  - la excepción del PIN a ASVS V2.1.1.
- **P7:** DoR de las historias y checklist del Gate 0, que cierra con la versión 0.1.0.
