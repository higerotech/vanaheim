# PRD — Vanaheim (visión general del Gate 0)

* **Estado:** draft
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 01-requirements
* **Versión:** 0.0.2
* **Gate:** 0
* **Feature ID:** VAN (épicas EP-000 a EP-006)
* **ASVS objetivo:** L2 `[SUPUESTO]`, por las acciones sobre el router y los datos de ocupación (se fija en P5)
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

## Pendiente en este PRD

- **CP-0.2:** aprobar objetivos, épicas, MoSCoW, el corte del MVP (R1) y la profundidad del Gate 0. La propuesta:
  - historias completas para EP-000, EP-001, EP-002 y EP-004;
  - EP-003 hereda el PRD de Urd, con un anexo;
  - EP-005 y EP-006 quedan a nivel de épica hasta un incremento 0.1.x.
- **P4 a P7:** journey, historias, AC, DoD, escenarios de abuso, requisitos de seguridad (ASVS), DFD y DREAD,
  `requirementDiagram` y obligaciones de prueba. Van en un PRD por épica.
