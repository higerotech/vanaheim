# Gate 1 — Design

La evidencia está en `docs/02-design/` (PR del Gate 1). La entrada es el Gate 0 aprobado (v0.1.0). El alcance cubre
R1 a R4; la radio entra con un ADR preliminar, por decisión de Jeremi del 2026-12-25.

- [x] Arquitectura C4 Container (procesos del Pi, usuarios, sockets y puertos) y Component (`acciones`)
      (`architecture.md`)
- [x] Threat model STRIDE por elemento del DFD, 25 amenazas priorizadas por DREAD, cada una con su control trazable a
      un RNF o ADR (`threat-model.md`)
- [x] ADRs en `docs/02-design/adr/`:
  - ADR-0001: placement edge y despliegue manual firmado, con el destino y el requisito que lo fuerza;
  - ADR-0002: procesos y separación de privilegios;
  - ADR-0003: plataforma del nodo;
  - ADR-0004: acciones remotas;
  - ADR-0005: energía por GPIO;
  - ADR-0006: datos y observabilidad;
  - ADR-0007: enlace al tanque, que reemplaza el ADR-0001 de Urd;
  - ADR-0008: radio, preliminar.
- [x] Contratos: protocolo local, orden remota, lista cerrada, auditoría y métricas (`contratos/`), más el consumo del
      resumen v2 de Hlidskjalf. Sin API HTTP propia, así que no aplica OpenAPI
- [x] Patrones de seguridad por amenaza (`threat-model.md`)
- [x] Evidencia de comportamiento: secuencia del flujo crítico (acción con PIN), estados de la entidad núcleo
      (energía de un host), DFD con fronteras de confianza
- [x] Evidencia de estructura: C4, ER de los datos persistentes y clases del dominio
- [x] Placement: un único candidato por requisito, documentado sin matriz (guía de placement, sección 9.2). No hay
      `quadrant` PxD porque no hay candidatos que comparar
- [x] Mermaid validado con `validate_mermaid.py`; esquemas JSON validados con `check_schema`
- [x] **HITL: Jeremi acepta los riesgos residuales RR-01 (pulso alargado por un cuelgue del kernel) y RR-02 (robo de
      la SD)** (2026-12-25)
- [x] **HITL: Jeremi aprueba el Gate 1** (2026-12-25)

**Dependencias en otros repos**, cada una con su issue en yggdrasil antes de construir lo que las necesita:

- puerta de Vanaheim (nginx);
- retención por flujo de Loki;
- objetivos y alertas de Prometheus;
- `SIGUSR1` en Sleipnir;
- vecino ARP estático del Pi;
- tarjeta VANAHEIM en Hlidskjalf.

**Abierto, sin bloquear:**

- hardware por comprar: fuente de 5,1 V, disipador, hub USB alimentado, aislador USB de 300 mA o más, cable USB activo
  de 10 m con alimentación de 24 AWG, 6 PC817 con resistencias y cables en Y;
- consumo eléctrico del Pi, que se mide en el primer Bolt;
- PA-001 (modelo del UPS) y PA-003 (sensores de 433 MHz).

**Aprobado por Jeremi el 2026-12-25.** `[Unreleased]` pasó a `0.2.0`, los artefactos están en `approved` y los ADR-0001 a
ADR-0007 en `accepted`; ADR-0008 sigue `proposed`. Siguiente etapa: plan de construcción con `dimensionamiento-linear`
(CP-1.1 y CP-1.2).
