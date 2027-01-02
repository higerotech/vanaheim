# Changelog

Todos los cambios notables de este proyecto se documentan en este fichero.

El formato sigue [Keep a Changelog 1.1.0](https://keepachangelog.com/es-ES/1.1.0/) y el proyecto usa
[Versionado Semántico 2.0.0](https://semver.org/lang/es/).
El cierre de cada gate AI-DLC corta versión (Gate 0 → 0.1.0, Gate 1 → 0.2.0, …).

## [Unreleased]

## [0.2.5] - 2027-01-01

Vör distingue midgard apagado de un fallo de Yggdrasil. Es otra versión intermedia del Gate 2, que sigue abierto y cortará la
0.3.0. El instalador no cambia: sirve el de la 0.2.4.

### Añadido

- **Vör, la cabecera con el sondeo local** (T-023, HIG-297): si se apaga midgard dice «midgard no responde» en rojo, y si solo
  falla Yggdrasil, «midgard vivo, Yggdrasil sin responder» en ámbar, con la hora del último contacto. Antes solo decía SIN DATOS.
  La segunda línea avisa si tampoco responden nidavellir, el DNS de midgard o internet. Un resumen viejo dice de cuándo es y por
  qué. Para la hora local se compila `time` 0.3.55, que ya estaba en `Cargo.lock`. Otra zona horaria se ve al volver a abrir Vör.

## [0.2.4] - 2027-01-01

El instalador comprueba que `vanaheimd` sirva su socket antes de darlo por sano. Es otra versión intermedia del Gate 2, que sigue
abierto y cortará la 0.3.0.

### Corregido

- **El instalador ya no da por buena una versión que deja a Vör sin datos (HIG-369).** Si `vanaheimd` no abre su socket en 30 s,
  se vuelve a la versión anterior con código 6. `--volver` hace lo mismo, así que volver a la 0.2.1 o a la 0.2.2 se rechaza.
  Tampoco da por sano un servicio ya caído cuando systemd tarda en contestar. **Hay que copiar el instalador al Pi a mano**
  antes de instalar esta versión: los pasos están en `docs/05-deployment/release.md`.

## [0.2.3] - 2027-01-01

Corrige la pérdida de permisos al actualizar, que dejó a Vör sin datos al instalar la 0.2.2. Es otra versión intermedia del
Gate 2, que sigue abierto y cortará la 0.3.0.

### Cambiado

- **Vör, alertas en pantallas estrechas** (T-022, HIG-296): si el mismo fallo está en dos equipos y el nombre del equipo no cabe, se
  corta la primera palabra del título para enseñarlo, por ejemplo «Conte… en mid…». Con un nombre de servicio largo y un
  «(+N)» puede seguir sin caber.

### Corregido

- **Vör sin datos después de actualizar** (HIG-321): al instalar una versión sobre otra, `/run/vanaheim` perdía el permiso de
  escritura de los servidores, y `vanaheimd` no podía abrir `estado.sock`. Pasó en el Pi al instalar la 0.2.2. Volver a la
  0.2.1 o a la 0.2.2 lo repite: el arreglo a mano está en `docs/05-deployment/release.md`.

## [0.2.2] - 2026-12-29

Primera versión con Vör, la pantalla del Pi, de solo lectura. `vanaheimd` le pasa los datos nuevos del resumen: CPU, RAM,
túnel PIA, respaldos y actualizaciones. Es otra versión intermedia del Gate 2, que sigue abierto y cortará la 0.3.0.

### Añadido

- **Vör, el armazón** (T-020, HIG-291): `vor` enseña en la terminal el estado de la casa, las WAN con sus incidentes y la
  versión instalada con su commit. Solo lee. Si `vanaheimd` calla más de 10 s dice SIN DATOS y se reconecta, y al salir
  deja la terminal como estaba. Si la sesión es anterior al permiso para leer, dice que hay que volver a entrar. SENSORES
  dice que no hay ninguno dado de alta, hasta T-065. Usa `ratatui` 0.30.2 y `nix` 0.32, y `vor` entra en el paquete del Pi.

- **Vör, la red y los nodos** (T-021, HIG-295): cada WAN con su ruta, pérdida, latencia, velocidades y mínimo; el túnel PIA; y
  de cada nodo la CPU, la RAM, la temperatura, el disco más lleno, los servicios, el respaldo más atrasado y la última
  actualización. Lo que falla lleva marca y color, y si falta sitio se ve antes que lo sano. Necesita la versión de yggdrasil que
  añade esos datos al resumen; con una anterior, lo que falta sale como «—».

- **Vör, las alertas** (T-022, HIG-296): los incidentes por gravedad y antigüedad, con a qué afectan, cuántas alertas agrupan y
  desde hace cuánto; detrás los avisos y, aparte, las silenciadas y los discos en observación. Dice «sin incidentes» en verde
  solo si Gjallarhorn respondió, y avisa de que puede haber más si parte de la lista llegó mal. Con datos viejos, la cabecera
  pasa a SIN DATOS, los bloques se atenúan y su título dice de hace cuánto son.

### Cambiado

- Plan 0.2.28, X1 y CP-2.1 de T-022 (Jeremi, 2026-12-29): diez reglas para los bloques de alertas y de sensores. El dibujo de cada sensor pasa a
  T-065, que sube a 3 puntos.
- Plan 0.2.25, X1 y CP-2.1 de T-021 (Jeremi, 2026-12-28 y 29): once reglas y veinticinco decisiones para los bloques de red y de nodos. El resumen de Hlidskjalf gana los
  datos que faltaban, y `vanaheimd` los deja pasar.
- ADR-0002 1.4.0, con las reglas de Vör, y ADR-0003 1.0.4: en la consola, Ctrl+C termina Vör y getty la relanza.
- Plan 0.2.23, X1 y CP-2.1 de T-020 (Jeremi, 2026-12-28): diez reglas para el armazón de Vör, y los umbrales de la tablet para T-021.
  En `ipc-v1`, Vör ignora los campos que no conoce del mensaje de estado, y el commit instalado lo pone Vör.
- Plan 0.2.20 y contrato de métricas 0.2.4, X1 y CP-2.1 de T-030 (Jeremi, 2026-12-28): siete reglas y seis decisiones para
  que Mimir lea `vanaheimd` y avise si cae. Los demás puertos se leen cuando exista su servicio.

## [0.2.1] - 2026-12-28

Primera versión con programas para el Pi: `vanaheim-instalar` y `vanaheimd`. Es una versión intermedia del Gate 2, que
sigue abierto y cortará la 0.3.0. También es la primera release firmada. Vör todavía no existe.

### Añadido

- **Plan de construcción** (`docs/02-design/plan-construccion.yaml`, dimensionamiento-linear): 50 tareas y
  170 puntos en la escala Fibonacci de HIG (1, 2, 3, 5), con carril de riesgo, contrato de tarea y dependencias.
  Los 111 AC quedan cubiertos. CP-1.1 y CP-1.2 los aprobó Jeremi el 2026-12-25.
- Issues de Linear HIG-271 a HIG-320: 43 en el proyecto VANAHEIM, con los hitos R1 a R4, y 7 en YGGDRASIL,
  sin hito, que bloquean su tarea de VANAHEIM. T-001 a T-005 y T-031 entran en el Cycle 7. Label nuevo
  `Componente › Vanaheim`.
- T-007 (HIG-321): `vanaheim-instalar` instala sysusers, tmpfiles y unidades. Sale de T-004, que queda con los
  ficheros de deploy y sin dependencias.
- T-034 (HIG-322, YGGDRASIL): Thor publica los reinicios (NRestarts) de cada unidad. Es la mitad de AC-014 que
  ninguna tarea cubría.
- T-010 (HIG-283): `vanaheimd` lee cada 5 s el resumen de Hlidskjalf y registra los cambios de estado. Con más de 60 s sin
  un resumen nuevo, SIN DATOS; con un 401, «sin autorización». El token no sale en ningún mensaje. `vanaheimd --resumen`
  hace una sola petición y enseña el resultado. Necesita en el Pi `/etc/vanaheim/vanaheimd.conf` (ejemplo en
  `deploy/vanaheimd/`) y `/etc/vanaheim/hlidskjalf.token`.
- T-011 (HIG-284): `vanaheimd` sondea cada 10 s desde el Pi midgard, nidavellir, el DNS de midgard, Nornas y dos
  direcciones de internet: caído tras 3 fallos seguidos, arriba con uno bueno. Publica el resultado, la antigüedad del
  resumen, la memoria y la CPU en `:9472/metrics`. Las direcciones van en `vanaheimd.conf`: `midgard`, `nidavellir`,
  `internet_1`, `internet_2` y `dns_nombre`.
- T-012 (HIG-287): `vanaheimd` envía cada 5 s a cada sesión de Vör, por `/run/vanaheim/estado.sock`, el último resumen y el
  estado de los seis destinos. Solo entran los miembros de `vanaheim-lectura`, con 8 sesiones por usuario como máximo.
  `vanaheim_sesiones_vor` cuenta las abiertas. El crate `ipc` trae la conexión de cliente, que comprueba quién es el
  servidor antes de enviar nada. Vör todavía no existe (T-020).
- Guarda de binarios en `release.yml` (T-002, HIG-272): un tag `v*` ya no puede firmar ni publicar un paquete del Pi
  incompleto. El run falla antes de firmar si el `.tar.gz` no lleva exactamente los programas de `BINARIOS_AARCH64`, hoy
  `vanaheim-instalar` y `vanaheimd`. Una prueba compara la lista con el código en cada PR.

### Cambiado

- ADR-0002 1.3.0 y contrato `ipc-v1` (T-012, HIG-287): reglas del socket de estado. El mensaje de `vanaheimd` a Vör lleva
  el resumen completo y puede llegar a 512 KiB. Sigue siendo la versión 1, porque aún no lo usa ningún programa.
- Plan 0.2.14, ADR-0006 1.3.0, ADR-0002 1.2.1 y contrato de métricas 0.2.1, X1 de T-011 (Jeremi, 2026-12-27): nueve
  reglas del sondeo local desde el Pi, que abre `:9472/metrics`.
- La RTM de `vanaheim.yaml` lleva por AC sus tareas (`task`), sus issues (`linear`) y el carril más estricto de
  ellas (`carril`). `tools/prd.py` los toma del plan y falla si un AC no tiene tarea, si el plan cita un AC que
  no existe o si una tarea no tiene issue.
- El CI de requisitos también corre cuando cambia el plan de construcción.
- Plan 0.2.2, corrección tras CP-1.2 que decidió Jeremi el 2026-12-25: 52 tareas y 176 puntos. Toda tarea con AC
  tiene pruebas protegidas (`tests/aceptacion/<US>/**` en vanaheim, las pruebas de su árbol en yggdrasil); las
  tareas Rust que dependían de T-004 dependen también de T-001; las rutas de yggdrasil se corrigen contra su árbol
  real (`rules`, `docker-compose.yml`, `nornas/hlidskjalf`, `sleipnir`). Linear actualizado y verificado.
- CP-2.1 de T-004 (Jeremi, 2026-12-25), plan 0.2.3:
  - `energia.sock` pasa a 0660 con el grupo `vanaheim-energia-cliente`; con 0600, `acciones` no podía conectarse
    (ADR-0002 1.1.0);
  - la regla udev que pasa `/dev/gpiochip0` (en el Pi, `root:gpio`) a `vanaheim-gpio` entra en el alcance de T-071
    (HIG-310), y THR-005 la cita como control;
  - la shell de login de `vor` es `/opt/vanaheim/actual/bin/vor`, sin `--consola`, porque passwd no admite
    argumentos (ADR-0003 1.0.1, architecture.md 0.2.1).
- Revisión independiente del PR #8 de T-004 (Jeremi, 2026-12-25), plan 0.2.4:
  - cada cliente comprueba con `SO_PEERCRED` el uid del servidor antes de enviar, y `/run/vanaheim` lleva bit
    sticky: amenaza nueva THR-027, servidor falso en un socket (ADR-0002 1.2.0, threat-model 0.2.2). Lo implementan
    T-012 (crate `ipc`), T-020 y T-057 (Vör) y T-052 (`acciones` hacia energía);
  - el `MemoryMax` de `acciones` sube a 32 MB para argon2id con m = 19 MiB. AC-011 se demuestra con el RSS medido
    (T-006), no con la suma de los topes (architecture.md 0.2.2);
  - el Pi arranca con `cgroup_disable=memory` y sin él se ignoran todos los `MemoryMax`: T-005 (HIG-280) añade
    `cgroup_enable=memory` a `cmdline.txt`, y T-007 (HIG-321) se niega a arrancar los servicios sin el
    controlador `memory` y comprueba el UID 470 de `vor` y que `jalcala` existe.
- Plan 0.2.5, X1 de T-001 (Jeremi, 2026-12-25): `Cargo.lock` entra en el alcance de T-001 (HIG-271), porque
  RNF-105 exige versionarlo.
- Plan 0.2.6, X1 de T-003 (Jeremi, 2026-12-26): `Cargo.toml` y `Cargo.lock` entran en el alcance de T-003 (HIG-275)
  para añadir el crate `instalar`. T-003 instala solo con `--desde`; la descarga de la release queda como deuda de
  ADR-0001, y la comprobación de salud es solo `active` en 30 s, con vuelta atrás sola.
- Plan 0.2.7, X1 de T-005 (Jeremi, 2026-12-26): `--preparar` amplía el alcance de T-005 (HIG-280) a `main.rs`,
  `args.rs`, `fallo.rs`, `deploy/sysctl/**`, `deploy/watchdog/**` y sus pruebas protegidas. La red real sale de
  `/etc/vanaheim/red.conf` en el Pi, y sshd y nftables se aplican con reversión automática a los 120 s salvo
  confirmación desde una sesión ssh nueva.
- Plan 0.2.8 y ADR-0003 1.0.2, CP-2.1 de T-005 (Jeremi, 2026-12-26): lo no confirmado de sshd y nftables se deshace
  también al arrancar, se vuelve al último estado confirmado y el cortafuegos acepta mDNS desde la LAN. Corrige el plan
  0.2.7: Prometheus está en midgard, no en nidavellir.
- Plan 0.2.9 y ADR-0003 1.0.3 (Jeremi, 2026-12-26): el cortafuegos del Pi acepta ssh desde las direcciones IPv6 de
  enlace local, para que `nodepi.local` no tarde 20 s en conectar. `--preparar` enmascara también
  `triggerhappy.socket`, que dejaba dos errores en cada arranque.
- Plan 0.2.10 y ADR-0001 1.0.1, X1 de T-007 (Jeremi, 2026-12-26): instalar una versión crea también usuarios y directorios,
  instala las unidades cuyo binario trae el paquete y las arranca. Amplía el alcance de la tarea y aplaza sus pruebas en
  el Pi y en una VM a la primera versión con servicios.
- Plan 0.2.11 y ADR-0006 1.0.1, X1 de T-031 (Jeremi, 2026-12-26): la puerta de Vanaheim en midgard va en su propia red,
  está cerrada mientras no se le dé la IP del Pi y limita las consultas a Mimir. La tarea pasa a tener pruebas
  protegidas y puede tocar el CI de yggdrasil que las ejecuta.
- ADR-0006 1.1.0, lo que cambió al construir la puerta (T-031, yggdrasil #204, validado por Jeremi el 2026-12-26 y el
  2026-12-27): a Mimir solo pasan consultas sencillas; a Loki, JSON sin comprimir; y un temporizador repone el vecino
  fijo del Pi. Obliga a T-013 (`vanaheimd`) y a T-040 (Gná). Los límites en Loki van en HIG-328, antes que Gná.
- Plan 0.2.12, ADR-0006 1.2.0 y contratos 0.2.2, X1 de T-010 (Jeremi, 2026-12-27): reglas con las que `vanaheimd` lee el
  resumen de Hlidskjalf. Un campo desconocido u otra versión ya no descartan el resumen (AC-113), y sin un estado global
  válido la cabecera es SIN DATOS. La dirección de Nornas se escribe en el Pi. La tarea (HIG-283) puede crear el crate
  `vanaheimd`.
- Plan 0.2.13, ADR-0006 1.2.1 y contratos 0.2.3, CP-2.1 de T-010 (Jeremi, 2026-12-27): los textos del resumen pierden
  también los caracteres invisibles, un fallo del token o de la configuración no queda tapado por un 401 anterior, y un
  campo desconocido en la versión 2 se ignora sin aviso.

## [0.2.0] - 2026-12-25

**Gate 1 aprobado por Jeremi**, que acepta los riesgos residuales RR-01 (pulso alargado por un cuelgue del kernel del Pi) y RR-02
(robo de la SD). El diseño de R1 a R4 separa los procesos por privilegio, actúa en los hosts con un comando forzado
sin shell, protege los contactos de energía con varias capas y lleva el Mega al tanque por USB activo con aislador.
La radio queda con un ADR preliminar.

### Añadido

- **Gate 1, diseño** (`docs/02-design/`):
  - `architecture.md`: C4 Container y Component, la secuencia de una acción con PIN, los estados de energía de un
    host, el ER de los datos persistentes, las clases del dominio y el presupuesto de recursos;
  - `threat-model.md`: DFD con fronteras de confianza, STRIDE por elemento, 25 amenazas DREAD con su control,
    patrones por amenaza y los riesgos residuales RR-01 y RR-02;
  - ocho ADR:
    - ADR-0001: placement edge y despliegue manual firmado;
    - ADR-0002: procesos separados por privilegio;
    - ADR-0003: plataforma del nodo;
    - ADR-0004: acciones por ssh con `vanaheim-orden`;
    - ADR-0005: energía por GPIO con optoacopladores;
    - ADR-0006: datos y observabilidad;
    - ADR-0007: enlace al tanque por USB activo;
    - ADR-0008: radio, preliminar;
  - contratos en `contratos/`: protocolo local, orden remota, lista cerrada, auditoría y métricas.
- `.ai-dlc/state.yaml`, con el Gate 0 aprobado y el Gate 1 en revisión.

### Cambiado

- El ADR-0001 de Urd (Mega junto a midgard y sensores por Cat6) queda reemplazado por el ADR-0007 de Vanaheim, por
  decisión de Jeremi del 2026-12-25.

## [0.1.0] - 2026-12-25

**Gate 0 aprobado por Jeremi.** Vanaheim nace como centro de control y captura de la casa en una Raspberry Pi 3B, con
Urd fusionado. Tiene requisitos completos para el MVP (Vör de solo lectura), las acciones con PIN y la energía por
GPIO: 19 historias, 111 criterios de aceptación y ASVS L2. Sensores de 433 MHz y evaluación de RF quedan como épicas
hasta un incremento 0.1.x.

### Añadido

- Repositorio creado el 2026-12-25: licencia GPL-3.0, GitFlow con `develop` por defecto y guardia de origen
  hacia `main`.
- **Urd entra con su historia** bajo `urd/` (git subtree de `higerotech/urd` en `develop`, 5129e7c). Trae su
  Gate 0 cerrado (v0.1.0), el ADR-0001 del enlace y el contrato serie URD1. El repo `urd` se archiva.
- **Gate 0, P0 y P1**: charter con la visión confirmada por Jeremi el 2026-12-25, glosario,
  clasificación de datos (PIN y llaves como secretos; puertas y movimiento confidenciales, 400 días) y definición
  del problema en `docs/01-requirements/vanaheim.yaml`.
- **Gate 0, CP-0.1 aprobado** por Jeremi el 2026-12-25. **P2 y P3**: 5 objetivos, 7 épicas con MoSCoW,
  corte del MVP en R1 (ver), mapa de impacto y C4 Context en `docs/01-requirements/vanaheim.md`.
- **Gate 0, CP-0.2 aprobado** por Jeremi el 2026-12-25 (MVP = R1, profundidad escalonada, medición del proceso).
  **P4 a P6**: 19 historias y 111 criterios de aceptación para la plataforma, Vör, las acciones con PIN
  y la energía por GPIO. También:
  - DoD base;
  - 10 escenarios de abuso y evaluación DREAD inicial con DFD y fronteras de confianza;
  - 10 requisitos de seguridad mapeados a ASVS L2 y OWASP Top 10:2025;
  - 7 requisitos no funcionales y 11 obligaciones de prueba con sus fronteras críticas.

  Los PRD son `vor.md`, `acciones.md`, `energia.md` y `urd-anexo.md`.
- `tools/prd.py` deriva del YAML las secciones de historias, la trazabilidad (`requirementDiagram`), el cuadrante
  DREAD y la RTM; el CI comprueba que están al día.

[Unreleased]: https://github.com/higerotech/vanaheim/compare/v0.2.5...HEAD
[0.2.5]: https://github.com/higerotech/vanaheim/compare/v0.2.4...v0.2.5
[0.2.4]: https://github.com/higerotech/vanaheim/compare/v0.2.3...v0.2.4
[0.2.3]: https://github.com/higerotech/vanaheim/compare/v0.2.2...v0.2.3
[0.2.2]: https://github.com/higerotech/vanaheim/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/higerotech/vanaheim/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/higerotech/vanaheim/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/higerotech/vanaheim/releases/tag/v0.1.0
