# Changelog

Todos los cambios notables de este proyecto se documentan en este fichero.

El formato sigue [Keep a Changelog 1.1.0](https://keepachangelog.com/es-ES/1.1.0/) y el proyecto usa
[Versionado Semántico 2.0.0](https://semver.org/lang/es/).
El cierre de cada gate AI-DLC corta versión (Gate 0 → 0.1.0, Gate 1 → 0.2.0, …).

## [Unreleased]

### Añadido

- Repositorio creado el 2026-12-25: licencia GPL-3.0, GitFlow con `develop` por defecto y guardia de origen
  hacia `main`.
- **Urd entra con su historia** bajo `urd/` (git subtree de `higerotech/urd` en `develop`, 5129e7c). Trae su
  Gate 0 cerrado (v0.1.0), el ADR-0001 del enlace y el contrato serie URD1. El repo `urd` se archiva.
- **Gate 0, P0 y P1** (borrador): charter con la visión confirmada por Jeremi el 2026-12-25, glosario,
  clasificación de datos (PIN y llaves como secretos; puertas y movimiento confidenciales, 400 días) y definición
  del problema en `docs/01-requirements/vanaheim.yaml`.
- **Gate 0, CP-0.1 aprobado** por Jeremi el 2026-12-25. **P2 y P3** (borrador): 5 objetivos, 7 épicas con MoSCoW,
  corte del MVP en R1 (ver), mapa de impacto y C4 Context en `docs/01-requirements/vanaheim.md`.
- **Gate 0, CP-0.2 aprobado** por Jeremi el 2026-12-25 (MVP = R1, profundidad escalonada, medición del proceso).
  **P4 a P6** (borrador): 19 historias y 111 criterios de aceptación para la plataforma, Vör, las acciones con PIN
  y la energía por GPIO. También:
  - DoD base;
  - 10 escenarios de abuso y evaluación DREAD inicial con DFD y fronteras de confianza;
  - 10 requisitos de seguridad mapeados a ASVS L2 y OWASP Top 10:2025;
  - 7 requisitos no funcionales y 11 obligaciones de prueba con sus fronteras críticas.

  Los PRD son `vor.md`, `acciones.md`, `energia.md` y `urd-anexo.md`.
- `tools/prd.py` deriva del YAML las secciones de historias, la trazabilidad (`requirementDiagram`), el cuadrante
  DREAD y la RTM; el CI comprueba que están al día.
