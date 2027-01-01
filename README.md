# Vanaheim

Centro de control y captura de sensores de la casa, en una Raspberry Pi 3 Model B. Es un mundo nuevo de
[Yggdrasil](https://github.com/higerotech/yggdrasil): el de los Vanir, los dioses de la naturaleza, el clima y la
cosecha. Aquí entra lo que se mide del mundo físico: agua, clima, puertas, consumo y radio.

## Piezas

| Pieza | Qué hace | Estado |
|---|---|---|
| **Vör** | Terminal tipo Glances con el estado de la casa: internet y red, nodos y servicios, alertas y sensores. Muestra datos por ssh y en la consola física, y permitirá acciones con PIN | Solo lectura desde la 0.2.2; faltan los sensores y las acciones |
| **Urd** | Monitor del tanque de agua: Arduino Mega 2560 con HC-SR04 y DHT11 | Gate 0 cerrado (v0.1.0 en su repo), Gate 1 en curso |
| **Energía** | Encendido, apagado forzado y reset de los hosts de la casa por GPIO, con optoacopladores | Gate 1 aprobado (0.2.0) |
| **Radio** | Sensores de 433 MHz (clima, puertas, PIR) y evaluación de RF (inventario, barrido de espectro, ADS-B) con un SDR RTL2832 | Épica; requisitos en un incremento 0.1.x |

Vör, sus servicios de captura y el control del GPIO se escriben en Rust, en un solo workspace de Cargo.

## Metodología

AI-DLC: cada fase cierra un gate con evidencia y aprobación humana. Los checklists están en `.ai-dlc/gates/`.
La documentación de cada fase está en `docs/`.

| Fase | Carpeta |
|---|---|
| 00 Proyecto | `docs/00-project/` (charter, glosario, clasificación de datos, ADR) |
| 01 Requisitos | `docs/01-requirements/` (un PRD por funcionalidad) |
| 02 Diseño | `docs/02-design/` |

`urd/` conserva el repo de Urd tal como estaba, con su historia. Sus documentos se irán integrando en las fases
de Vanaheim.

**Versión publicada:** `0.2.4` (2027-01-01), con `vanaheimd`, Vör y `vanaheim-instalar` para el Pi. El Gate 2 está en curso.
Cómo verificar una release: `docs/05-deployment/release.md`. Requisitos en `docs/01-requirements/`, que se derivan de
`vanaheim.yaml` con `python tools/prd.py`; diseño, ADR y contratos en `docs/02-design/`.

## Ramas

GitFlow, con `develop` por defecto. Hacia `main` solo pueden ir PR desde `develop`, `release/*` y `hotfix/*`; lo
comprueba la guardia `GitFlow: origen permitido hacia main`, que el ruleset `Protect-MAIN` exige.

## Anonimización

El repo es público. No contiene IPs, MACs, números de serie, SSIDs ni credenciales reales de la casa. Los ejemplos
usan el rango de documentación RFC 5737 (`192.0.2.0/24`). Los PIN, las llaves y la configuración de una instalación
real viven fuera del repo, en el Pi.

## Licencia

GPL-3.0, como Urd.
