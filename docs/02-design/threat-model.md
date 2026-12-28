# Threat Model — Vanaheim

* **Estado:** approved
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 02-design
* **Versión:** 0.2.3
* **Gate:** 1
* **Alcance:** sistema completo (R1 a R4). La radio (ADR-0008) entra con un análisis preliminar
* **Metodología:** STRIDE por elemento del DFD y priorización DREAD
* **Clasificación de datos (ref):** `docs/00-project/data-classification.md`
* **Entrada:** threat assessment inicial del Gate 0 (THR-001 a THR-009, MU-001 a MU-010) en
  `docs/01-requirements/vanaheim.md`

## Diagrama de flujo de datos (DFD)

*Eje comportamiento. Pregunta: ¿qué cruza cada frontera de confianza? Es el insumo del STRIDE.*

```mermaid
flowchart LR
    persona([Persona en la consola])
    jeremi([Jeremi por ssh])
    subgraph FISICA [Frontera física: rack junto a midgard]
        teclado[Teclado y monitor HDMI]
        sd[(SD del Pi)]
    end
    subgraph PI [Frontera de privilegio: un usuario por proceso en el Pi]
        vor[Vör]
        nucleo[vanaheimd]
        acc[acciones]
        ene[energia]
        urd[urd]
        gna[gná]
        radio[radio]
        pin[(hash del PIN y llaves ssh)]
        jrn[(journald)]
    end
    subgraph LAN [Frontera de red: LAN 192.0.2.0/24]
        puerta[Puerta de Vanaheim en midgard]
        nornas[Nornas: resumen v2]
        orden[vanaheim-orden en midgard y nidavellir]
    end
    subgraph YGG [Yggdrasil en midgard]
        mimir[(Mimir)]
        loki[(Loki)]
        am[Gjallarhorn y Sleipnir]
    end
    subgraph ELEC [Frontera eléctrica]
        opto[Optoacopladores y placas ATX]
        aisl[Aislador USB, cable de 10 m y Mega en el tanque]
    end
    rf([Cualquiera que transmita en 433 MHz])

    persona --> teclado --> vor
    jeremi -->|ssh con llave| vor
    vor -->|socket estado| nucleo
    vor -->|socket acciones: PIN y confirmación| acc
    acc --> pin
    acc -->|socket energía| ene
    ene -->|GPIO| opto
    acc -->|ssh, JSON por stdin| orden
    orden -->|argv fijo| am
    nucleo -->|token| nornas
    nucleo -->|GET query| puerta --> mimir
    gna -->|POST push| puerta --> loki
    acc --> jrn
    urd --> jrn
    jrn --> gna
    aisl -->|URD1| urd
    urd --> sd
    rf -.->|tramas no confiables| radio
    radio --> jrn
```

## Análisis STRIDE

| Elemento | Spoofing | Tampering | Repudiation | Info Disclosure | DoS | Elevation |
|---|---|---|---|---|---|---|
| Consola física (teclado, Vör como `vor`) | Alguien teclea sin ser Jeremi: PIN por acción (THR-003) | Ctrl+Alt+Del y SysRq (THR-011) | Acción sin rastro: auditoría con origen consola (AC-230) | Ve el estado de la casa: aceptado, es su propósito | Reiniciar el Pi con el teclado (THR-011) | Shell desde la consola (THR-006) |
| Socket de acciones | Proceso local que se hace pasar por Vör (THR-010) o por `acciones` (THR-027) | Mensaje malformado: esquema y 8 KiB máx. | Solicitud negada sin rastro: se audita | — | Inundación del socket (THR-020) | Escalar a ssh sin PIN: origen decidido por `acciones` (THR-010) |
| `acciones` (PIN, llaves) | Huella falsa en la auditoría (THR-017) | Cambiar el estado del bloqueo: fichero 600 del servicio | — | Hash del PIN o llaves (THR-004, THR-021) | — | Fuerza bruta del PIN (THR-003, THR-004) |
| ssh a los hosts y `vanaheim-orden` | Llave robada desde otro equipo (THR-001, THR-026) | Inyección en la orden (THR-002) | Orden sin rastro en el host (THR-018) | Salida del comando con secretos: recortada y sin entorno | Host que no responde: plazo de 15 s | `vanaheim-orden` corre como root (THR-019) |
| `energia` y GPIO | Otro proceso maneja los pines (THR-005) | Contacto atascado (THR-012) | Pulso sin rastro: se audita cada pulso | — | Pulso que apaga midgard: confirmación reforzada y enfriamiento | — |
| Puerta de Vanaheim (Mimir y Loki) | Suplantar la IP del Pi (THR-026) | Eventos falsos en Loki (THR-026) | — | Leer la auditoría (THR-014) | Apagar Mimir con la API de ciclo de vida (THR-013) | — |
| Resumen de Hlidskjalf | Nornas falso o caído (THR-009) | — | — | Token en la SD (THR-021) | Nornas caído: sondeo local (RNF-004) | — |
| Artefactos e instalador | Release falsa (THR-008) | Dependencia maliciosa (THR-016) | — | — | — | Versión vieja y vulnerable (THR-023) |
| Cable del tanque y Mega | — | Tramas basura: URD1 con suma y rangos (Urd RS03) | — | — | Corte del cable: Urd lo cuenta y avisa (RS07) | Sobretensión hasta el Pi y midgard (THR-015) |
| Radio de 433 MHz | Sensor falsificado (THR-024) | Trama malformada hacia rtl_433 (THR-024) | — | Eventos de puertas: confidenciales en Loki | Interferencia: sin sensores, se ve en Vör | Fallo de rtl_433: usuario propio y sin red |
| Cuentas del Pi | Contraseña local de `jalcala` o `scpserver` (THR-025) | — | — | — | — | — |

## Amenazas priorizadas (DREAD)

*Eje trazabilidad. x = probabilidad, (R + E + Di) / 30; y = impacto, (D + A) / 20.*

```mermaid
quadrantChart
    title Amenazas de Vanaheim por DREAD
    x-axis Baja probabilidad --> Alta probabilidad
    y-axis Bajo impacto --> Alto impacto
    quadrant-1 Mitigar primero
    quadrant-2 Controles fuertes
    quadrant-3 Aceptar y vigilar
    quadrant-4 Reducir exposición
    THR-001: [0.47, 0.90]
    THR-002: [0.53, 0.88]
    THR-003: [0.80, 0.65]
    THR-004: [0.57, 0.63]
    THR-005: [0.23, 0.85]
    THR-006: [0.67, 0.70]
    THR-007: [0.53, 0.55]
    THR-008: [0.30, 0.92]
    THR-009: [0.40, 0.60]
    THR-010: [0.37, 0.65]
    THR-011: [0.90, 0.45]
    THR-012: [0.23, 0.90]
    THR-013: [0.63, 0.72]
    THR-014: [0.55, 0.53]
    THR-015: [0.20, 0.80]
    THR-016: [0.33, 0.90]
    THR-017: [0.63, 0.35]
    THR-018: [0.50, 0.48]
    THR-019: [0.30, 0.88]
    THR-020: [0.73, 0.40]
    THR-021: [0.53, 0.80]
    THR-023: [0.40, 0.78]
    THR-024: [0.80, 0.55]
    THR-025: [0.53, 0.75]
    THR-026: [0.52, 0.52]
    THR-027: [0.37, 0.75]
```

Algunos puntos con coordenadas idénticas se desplazan 0,02 para que sus etiquetas no se monten. Los valores exactos
están en la tabla.

| ID | Amenaza | D | R | E | A | Di | Score | Control / ADR |
|---|---|---|---|---|---|---|---|---|
| THR-003 | Alguien frente al rack prueba PIN hasta acertar | 7 | 8 | 7 | 6 | 9 | 7,4 | PIN por acción, bloqueo exponencial persistente y aviso (AC-210 a AC-214); ADR-0002 |
| THR-011 | Ctrl+Alt+Del o SysRq reinician el Pi o matan procesos desde el teclado | 4 | 9 | 9 | 5 | 9 | 7,2 | `ctrl-alt-del.target` enmascarado y `kernel.sysrq=0` (ADR-0003); AC-441 garantiza que el reinicio no pulsa nada |
| THR-024 | Tramas de 433 MHz falsificadas o malformadas | 5 | 8 | 8 | 6 | 8 | 7,0 | Sin acciones por radio, alta por id, marca «sin autenticar», validación y rtl_433 aislado (ADR-0008) |
| THR-002 | Inyección en el comando forzado de un host | 9 | 6 | 5 | 9 | 5 | 6,8 | JSON por stdin, `deny_unknown_fields`, argv fijo sin shell, lista en el host (ADR-0004) |
| THR-006 | Escapar de Vör en la consola a una shell | 7 | 6 | 6 | 7 | 8 | 6,8 | Usuario `vor` sin shell, autologin directo a Vör, sin tty2 a tty6, modo raw (ADR-0003) |
| THR-013 | Apagar Mimir con `POST /-/quit` a través de la puerta | 6 | 7 | 6 | 8 | 6 | 6,6 | nginx admite solo `GET` de `query` y `query_range`, con consultas sencillas para que ninguna agote Mimir ni retrase las alertas (ADR-0006) |
| THR-001 | Robo de la llave ssh de acciones | 9 | 5 | 4 | 9 | 5 | 6,4 | `from=`, `restrict`, comando forzado y lista; llave con modo 600 solo de `acciones` (ADR-0004) |
| THR-021 | Robo de la SD con el hash, las llaves y el token | 7 | 3 | 6 | 9 | 7 | 6,4 | La llave solo sirve desde la IP del Pi y para la lista; rotación tras la pérdida. **Riesgo residual RR-02** |
| THR-025 | Contraseña local de `jalcala` o de `scpserver` usada en la consola | 7 | 5 | 5 | 8 | 6 | 6,2 | `scpserver` borrado y contraseña de `jalcala` bloqueada; sin tty2 a tty6 (ADR-0003, decisión de Jeremi) |
| THR-004 | Robo o fuerza bruta del hash del PIN | 7 | 5 | 6 | 6 | 6 | 6,0 | argon2id (m = 19 MiB, t = 2), fichero 600 del servicio, fuera de los respaldos (ADR-0002) |
| THR-020 | Inundar el socket de acciones | 4 | 8 | 7 | 4 | 7 | 6,0 | Una petición en curso por cliente, 8 KiB por mensaje, grupo `vanaheim-actores` (ADR-0002) |
| THR-016 | Dependencia de Rust maliciosa o vulnerable | 9 | 4 | 3 | 9 | 3 | 5,6 | `Cargo.lock`, `cargo deny` y `cargo audit` en el CI (RNF-105, ADR-0001) |
| THR-023 | Instalar una versión firmada pero vieja y vulnerable | 7 | 4 | 4 | 9 | 4 | 5,6 | El instalador rechaza versiones inferiores salvo `--volver` (ADR-0001) |
| THR-007 | Leer la auditoría para saber cuándo la casa está vacía | 6 | 6 | 5 | 5 | 5 | 5,4 | `clase="confidencial"` en Loki, solo legible desde Odín (Grafana con sesión) |
| THR-008 | Artefacto manipulado entre el CI y el Pi | 9 | 3 | 3 | 9 | 3 | 5,4 | Firma minisign y SHA-256 verificadas antes de tocar nada (ADR-0001) |
| THR-014 | Leer Loki desde la LAN | 6 | 6 | 5 | 5 | 5 | 5,4 | La puerta del Pi solo admite envíos; la de nidavellir solo a su IP (ADR-0006). Queda: un envío masivo desde el Pi puede tumbar Loki hasta HIG-328 (aceptado por Jeremi, 2026-12-26) |
| THR-019 | Fallo de `vanaheim-orden`, que corre como root | 9 | 3 | 3 | 9 | 3 | 5,4 | Rust sin `unsafe`, 4 KiB de entrada, 5 s de plazo, argv fijo y fuzzing del parser en el CI (ADR-0004) |
| THR-027 | Un servicio comprometido crea el socket de otro mientras está caído y recibe el PIN u órdenes | 8 | 4 | 3 | 7 | 4 | 5,2 | `/run/vanaheim` con bit sticky (T-004) y el cliente comprueba con `SO_PEERCRED` el uid del servidor antes de enviar (ADR-0002) |
| THR-017 | Falsificar la huella de la llave en la auditoría | 4 | 7 | 6 | 3 | 6 | 5,2 | Huella sacada del journal de sshd por el pid del líder de la sesión, no del entorno (ADR-0002) |
| THR-012 | El contacto de un host queda cerrado por un fallo | 9 | 3 | 2 | 9 | 2 | 5,0 | Estado seguro por capas: `config.txt`, pull-down, `ExecStopPost` (ADR-0005). **Riesgo residual RR-01** |
| THR-018 | Una orden ejecutada en un host sin rastro allí | 5 | 5 | 5 | 5 | 5 | 5,0 | `vanaheim-orden` registra cada orden en el journal del host (AC-233) |
| THR-026 | Suplantar la IP del Pi en la LAN (ARP) para usar la puerta o una llave robada | 5 | 5 | 5 | 5 | 5 | 5,0 | Vecino ARP estático del Pi en midgard, repuesto cada minuto (cambio en yggdrasil); `from=` exige además la llave |
| THR-005 | Otro proceso maneja los pines de energía | 8 | 3 | 2 | 9 | 2 | 4,8 | `DeviceAllow` y grupo `vanaheim-gpio` solo para `energia`, con una regla udev que pasa `gpiochip0` a ese grupo; pigpiod enmascarado (ADR-0002, ADR-0003 y ADR-0005) |
| THR-009 | Resumen de Hlidskjalf falso, viejo o caído | 5 | 4 | 4 | 7 | 4 | 4,8 | Token, validación del esquema v2, antigüedad visible y sondeo local independiente (ADR-0006, RNF-108) |
| THR-010 | Un proceso local se hace pasar por Vör | 7 | 4 | 3 | 6 | 4 | 4,8 | `SO_PEERCRED` y permisos de grupo; origen decidido por `acciones` (ADR-0002) |
| THR-015 | Sobretensión por el cable del tanque hasta el Pi y midgard | 8 | 2 | 1 | 8 | 3 | 4,4 | Aislador ADuM3160 en el extremo del Pi y caja del tanque sin tierra (ADR-0007) |

## Patrones de seguridad por amenaza

| Patrón | Amenazas |
|---|---|
| Mínimo privilegio por proceso y autenticación del par por el kernel (`SO_PEERCRED`) | THR-004, THR-005, THR-010, THR-017, THR-020, THR-027 |
| Lista blanca exacta y argv fijo, sin intérprete | THR-002, THR-019 |
| Defensa en profundidad: validación en el Pi y en el host; `from=`, `restrict` y forzado | THR-001, THR-002, THR-026 |
| Fail-safe: el estado por defecto es el contacto abierto | THR-012 |
| Puertas de propósito único (solo lectura, solo escritura) | THR-013, THR-014 |
| Integridad de la cadena de suministro: lockfile, auditoría y firma | THR-008, THR-016, THR-023 |
| Superficie mínima en la consola (kiosco sin shell) | THR-003, THR-006, THR-011, THR-025 |
| Entradas no confiables aisladas y sin efectos (sin actuadores) | THR-024, THR-015 |

## Riesgos residuales (aceptados por Jeremi el 2026-12-25, Gate 1)

| ID | Riesgo | Por qué queda | Decisión |
|---|---|---|---|
| RR-01 | Un cuelgue del kernel del Pi durante un pulso lo alarga hasta 15 s y apaga el host | Solo un limitador por hardware lo evita, y no cubre el apagado forzado (ADR-0005) | **Aceptado.** Se reabre ADR-0005 si aparece un cuelgue del kernel en los registros |
| RR-02 | Quien se lleva la SD tiene el hash del PIN, las llaves de acciones y el token de Hlidskjalf | El Pi 3B no tiene TPM: cifrar la SD con la clave en la misma SD no protege nada | **Aceptado:** la frontera física es el rack. Si la SD se pierde, se rotan llaves, PIN y token (`vanaheim-instalar --rotar-llaves`) |

## Controles y trazabilidad

- Cada amenaza termina en un RNF del Gate 0 (RNF-100 a RNF-109) o en un ADR de este gate (ADR-0001 a ADR-0008).
- Los controles nuevos que no tenían requisito (THR-010 a THR-027) se añaden como DoD de las historias afectadas al
  dimensionar, con `dimensionamiento-linear`. No cambian los AC aprobados.
- Los cambios en yggdrasil que exige este modelo están en
  [architecture.md](architecture.md#cambios-fuera-de-este-repositorio):
  - la puerta de Vanaheim;
  - la retención por flujo;
  - los objetivos y alertas;
  - el `SIGUSR1` de Sleipnir;
  - el vecino ARP estático del Pi.
