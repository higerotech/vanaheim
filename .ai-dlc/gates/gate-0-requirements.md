# Gate 0 — Requirements

Evidencia en `docs/00-project/` y `docs/01-requirements/` (PR #1). Los checkpoints CP-0.1, CP-0.2 y CP-0.3 los aprobó
Jeremi el 2026-12-25.

- [x] Charter con visión confirmada, alcance, no-scope, mapa mental, stakeholders, criterios de éxito y riesgos
      (`docs/00-project/charter.md`)
- [x] Glosario, con el lenguaje ubicuo de Vanaheim, Vör, energía y radio (`docs/00-project/glossary.md`)
- [x] Clasificación de datos: PIN y llaves como secretos; puertas, movimiento y auditoría como confidenciales, con
      400 días de retención (`docs/00-project/data-classification.md`)
- [x] Problema con evidencia de Mimir y journald, causa raíz, JTBD, métrica de éxito y alcance negativo
      (**CP-0.1**)
- [x] 5 objetivos con KR; las líneas base de diagnóstico y recuperación se miden en el primer Bolt de F1 y F4
      (decisión de Jeremi)
- [x] 7 épicas con objetivo, priorizadas con MoSCoW; MVP = R1 (plataforma + Vör de solo lectura) (**CP-0.2**)
- [x] C4 Context, mapa de impacto y journeys (`vanaheim.md`, `vor.md`, `acciones.md`, `energia.md`)
- [x] 19 historias INVEST con 111 AC observables (5 a 10 por historia) y DoD base y por historia
- [x] Escenarios positivos y negativos por PRD, y 10 escenarios de abuso (MU-001 a MU-010)
- [x] Requisitos de seguridad mapeados a OWASP ASVS **L2** y OWASP Top 10:2025 (RNF-100 a RNF-109), con una
      excepción aprobada: el PIN de la consola frente a V2.1.1
- [x] Threat assessment inicial: DFD con fronteras de confianza física, de red, de privilegio, eléctrica y de radio,
      más cuadrante DREAD (THR-001 a THR-009)
- [x] 7 RNF medibles: rendimiento, recursos del Pi, disponibilidad, edge-first, observabilidad, accesibilidad y
      despliegue
- [x] 11 obligaciones de prueba con BVA de tres valores, PBT y tabla de decisión; oráculos validados por Jeremi
      (**CP-0.3**)
- [x] `requirementDiagram` y RTM derivados del YAML (`tools/prd.py`): cero huérfanos, IDs únicos, sin referencias
      rotas; el CI lo comprueba
- [x] DoR: las 19 historias están listas; ningún supuesto ni pregunta abierta bloqueante
- [x] EP-003 (Urd) hereda su Gate 0 (v0.1.0) con un anexo de cambios (`urd-anexo.md`)
- [x] **HITL: Jeremi aprueba el Gate 0** (2026-12-25)

**Fuera de este gate, por decisión del CP-0.2:** EP-005 (sensores de 433 MHz) y EP-006 (evaluación de RF) quedan como
épicas. Sus historias se escriben en un incremento 0.1.x del Gate 0 antes de diseñarlas.

**Abierto, sin bloquear:**

- PA-001: marca y modelo del UPS, para NUT.
- PA-003: modelos de sensores de 433 MHz.
- SUP-002 y SUP-003: retención de la auditoría (400 días) y del inventario y los barridos (30 días).

**Aprobado por Jeremi el 2026-12-25.** `[Unreleased]` pasó a `0.1.0`, los artefactos están en `approved` y se hace el handoff a
02-design (Gate 1) con los PRD, el YAML y la clasificación de datos.
