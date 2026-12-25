# PRD — Urd en Vanaheim (anexo de cambios, R3)

* **Estado:** approved
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 01-requirements
* **Versión:** 0.1.0
* **Gate:** 0
* **Feature ID:** EP-003
* **Base:** [`urd/docs/01-requirements/monitor-tanque.md`](../../urd/docs/01-requirements/monitor-tanque.md) (URD-001,
  aprobado en el Gate 0 de Urd, v0.1.0, el 2026-10-18)

El PRD de Urd sigue vigente: sus objetivos, umbrales (aceptados por Jeremi el 2026-10-18), escenarios de abuso y
requisitos se heredan tal cual. Este anexo recoge solo lo que cambia al fusionar Urd en Vanaheim (decisiones de
Jeremi del 2026-12-25). Cuando un requisito de la base cita midgard, se lee «Vanaheim» salvo que aquí se diga otra
cosa.

## Qué cambia

| Requisito base | Antes | En Vanaheim | Por qué |
|---|---|---|---|
| RF09 | SQLite consultable desde midgard | SQLite en el Pi, consultable desde Vanaheim | El servicio corre en el Pi |
| RNF02 | Todo arranca solo tras un apagón; midgard sin UPS | Igual, y además el Pi está en el UPS: Urd sigue midiendo durante un apagón corto | El Pi va junto a midgard en el UPS |
| RNF03 | Una escritura por minuto en WAL y respaldo nocturno al NAS, por el disco de midgard | Igual, por la SD del Pi. Una muestra por minuto son unos pocos KB y cabe en el presupuesto de 50 MB al día de RNF-002 | La SD se desgasta y no tiene redundancia |
| RNF04 | 0,25 CPU y 128 MiB, porque midgard es el router | 0,25 de un núcleo y 30 MiB de RSS, dentro del presupuesto de Vanaheim (RNF-002) | Pi 3B con 1 GB, en Rust |
| RNF08 y AB09 | El enlace de 9 m no puede llevar una sobretensión a midgard | El enlace de 9 m no puede llevar una sobretensión al Pi ni, a través de él, a midgard. El ADR del Gate 1 compara: Arduino junto al Pi y Cat6 hasta los sensores, frente a Arduino en el tanque y USB activo con aislador | El Pi está junto a midgard, en el mismo UPS |
| RS01 y RS02 | Contenedor en la red Docker de Heimdall, sin root y con `cap_drop: ALL` | Servicio systemd en el Pi con su propio usuario sin privilegios, solo el dispositivo `/dev/urd` (grupo `dialout`) y `/metrics` solo en la LAN, para Mimir | En el Pi no hay Docker (decisión del 2026-12-25: binarios de Rust) |
| Visualización | Hlidskjalf | Hlidskjalf y el bloque de sensores de Vör | Vör es la segunda interfaz |
| Lenguaje | Python | Rust, en el workspace de Vanaheim | Decisión del 2026-12-25: todo en Rust |

## Qué no cambia

- El hardware: Arduino Mega 2560 (2341:0010), HC-SR04 y DHT11.
- El contrato serie URD1 (`urd/docs/02-design/contrato-serie.md`): el servicio en Rust lo implementa tal cual.
- Los umbrales: error de 3 % o menos tras calibrar; llegada de 3 L/min o más durante 3 min, reflejada en 5 min o
  menos; tanque bajo por debajo del 20 %; fuga de 0,5 L/min o más durante 60 min entre las 02:00 y las 05:00;
  retención de 400 días.
- Solo mide: no hay actuadores.

## Pendiente

- **Gate 1:** ADR del enlace al tanque, que reemplaza al ADR-0001 de Urd.
- **ModemManager:** comprobar si está activo en el Pi. En midgard sondeaba el puerto del Mega, y la regla udev
  `ID_MM_DEVICE_IGNORE` se hereda.
