# Pruebas de aceptación protegidas de T-004 (HIG-279)

Usuarios, grupos, directorios y unidades systemd endurecidas de Vanaheim. Cubren **AC-006** (US-001) y la parte
"reiniciarlo" de **AC-014** (US-002). La métrica de reinicios la exporta Thor en T-034, así que no se prueba aquí.

Las escribió un agente evaluador independiente a partir de los AC, de ADR-0002, de architecture.md y de la interfaz
acordada en la reformulación X1. **El implementador no las edita.** Si un oráculo está mal, lo cambia el responsable
en CP-2.1.

## Cómo se ejecutan

Desde la raíz del repositorio, con Python 3 (solo biblioteca estándar):

```sh
python tests/aceptacion/US-001/ejecutar_t004.py -v
```

Equivale a lanzar `unittest discover` en cada directorio. `tests/aceptacion/` no es un paquete de Python y los
nombres `US-00x` no son identificadores válidos, así que no se puede hacer `discover -s tests/aceptacion`:

```sh
python -m unittest discover -s tests/aceptacion/US-001 -t tests/aceptacion/US-001 -v
python -m unittest discover -s tests/aceptacion/US-002 -t tests/aceptacion/US-002 -v
```

| Variable | Efecto |
|---|---|
| `VANAHEIM_RAIZ` | Raíz donde se busca `deploy/`. Por defecto, la del repositorio. |
| `VANAHEIM_SIN_DOCKER=1` | Omite, con un skip explícito, las pruebas que necesitan Docker. **Sin ella, si Docker falta, esas pruebas fallan.** |
| `VANAHEIM_DOCKER` | Ejecutable de Docker. Por defecto, `docker`. |

## Niveles

| Nivel | Ficheros | Necesita |
|---|---|---|
| 1, estático | `US-001/test_ac006_estatica.py`, `US-002/test_ac014_estatica.py` | Nada |
| 2, systemd-analyze | `US-001/test_ac006_systemd_analyze.py` | Docker |
| 3, dinámico | `US-001/test_ac006_dinamica.py`, `US-002/test_ac014_dinamica.py` | Docker con cgroup v2 y contenedores privilegiados |

Los niveles 2 y 3 construyen una sola vez la imagen `vanaheim-t004-systemd:bookworm` (`debian:bookworm` con systemd
252, la versión del Pi). La primera vez necesitan red para `apt`. Cada clase levanta su propio contenedor, con
systemd como PID 1, y lo borra al terminar. La suite completa tarda alrededor de un minuto.

- **Nivel 2:** comprueba que `systemd-analyze verify --man=no` no dice nada de nuestras unidades ni del drop-in del
  slice de vor. También exige que `systemd-analyze security --offline=true` dé una exposición de **2.0 o menos** en
  cada servicio. Con solo la lista de ADR-0002, energía y gná dan 4.1 y 4.0 (medido al validar el oráculo). Si
  se añaden las directivas compatibles con lo que cada servicio necesita (protecciones del kernel,
  `RestrictNamespaces`, `LockPersonality`, `MemoryDenyWriteExecute`, `SystemCallArchitectures=native`, etc.),
  bajan a unos 1.3, aun sin `PrivateDevices` en energía y urd.
- **Swap:** el host de Docker de la validación tenía 4 GB de swap. Sin `MemorySwapMax=0`, el proceso que supera
  `MemoryMax` pasa a swap y sigue vivo: no hay OOM ni reinicio. Por eso la prueba estática m03 lo exige.
- **Nivel 3:** instala los sysusers, tmpfiles y unidades reales y sustituye **solo** `ExecStart` mediante un drop-in
  de la prueba. Para AC-006, pone un proceso que duerme y mira en `/proc` el uid, los grupos, las capacidades y
  `NoNewPrivs`. Para AC-014, pone un proceso que consume 3 veces el `MemoryMax` del servicio. Después exige que el
  journal registre el OOM de la unidad (con el `MESSAGE_ID` del catálogo o `UNIT_RESULT=oom-kill`) y que
  `NRestarts` llegue a 2 o más.

## Para mantener

- El oráculo, es decir los usuarios, los grupos, los límites y el umbral, está en `US-001/apoyo_t004.py`. Allí se
  documenta de dónde sale cada valor.
- Los parsers son propios porque las unidades de systemd admiten claves repetidas y la asignación vacía resetea la
  lista, cosa que `configparser` no entiende.

---

# Pruebas de aceptación protegidas de T-001 (HIG-271)

Workspace de Rust con el crate `dominio`, `Cargo.lock` versionado, `AGENTS.md`, el CI (`.github/workflows/ci.yml`)
y `deny.toml`. Cubren la parte de **AC-006** que toca a T-001 (la suite de T-004 corre en el CI), **RNF-105**
(Cargo.lock, cargo deny y cargo audit), **THR-016** (cadena de suministro) y la `dod_base`.

Las escribió un agente evaluador independiente a partir de vanaheim.yaml, ADR-0001, architecture.md (principio 2),
threat-model.md y la reformulación X1 de T-001, antes de que existiera ninguna implementación. **El implementador no
las edita.** Si un oráculo está mal, lo cambia el responsable en CP-2.1.

## Cómo se ejecutan

Desde la raíz del repositorio, con Python 3.11 o posterior (usa `tomllib`) y `pyyaml`:

```sh
python tests/aceptacion/US-001/ejecutar_t001.py -v
```

Los ficheros se llaman `prueba_t001_*.py`, no `test_*.py`, para que `ejecutar_t004.py` no los recoja. Para lanzarlos
con unittest directamente:

```sh
python -m unittest discover -s tests/aceptacion/US-001 -t tests/aceptacion/US-001 -p "prueba_t001_*.py" -v
```

| Variable | Efecto |
|---|---|
| `VANAHEIM_RAIZ` | Raíz del árbol que se comprueba (tiene que ser un repositorio git). Por defecto, la del repositorio. |
| `VANAHEIM_SIN_DOCKER=1` | Omite, con un skip explícito, el nivel 2. **Sin ella, si Docker falta, esas pruebas fallan.** |
| `VANAHEIM_DOCKER` | Ejecutable de Docker. Por defecto, `docker`. |
| `VANAHEIM_IMAGEN_RUST` | Imagen base del nivel 2. Por defecto, `rust:1-bookworm`. |

## Niveles

| Nivel | Fichero | Necesita |
|---|---|---|
| 1, estático | `prueba_t001_estatica.py` | Nada |
| 2, ejecutable | `prueba_t001_docker.py` | Docker |

- **Nivel 1:** `Cargo.toml` y `crates/dominio` (miembro, edición 2024, `rust-version` de 1.85 o más, librería,
  licencia GPL-3.0), `Cargo.lock` (con `dominio` y en `git ls-files`, no ignorado), `dominio` (`#![forbid(unsafe_code)]`
  en la raíz, sin `unsafe`, sin `std::{fs,net,process,env,os,io}`, sin crates de E/S ni en el `Cargo.toml` ni en su
  cierre en `Cargo.lock`, cada `allow`/`expect` con `reason`), `ci.yml` (disparadores, permisos de solo lectura,
  `uses:` por SHA de 40 hex, fmt `--check`, clippy `-D warnings`, test, `cargo deny check` completo, `cargo audit
  --deny warnings`, cargo-zigbuild para los dos targets de ADR-0001, gitleaks como binario con checkout
  `fetch-depth: 0`, descargas verificadas con una suma fijada en el workflow, la suite de T-004 sin
  `VANAHEIM_SIN_DOCKER` en un runner `ubuntu-*`, el nivel estático de esta suite con `VANAHEIM_SIN_DOCKER=1`, nada de
  `continue-on-error` ni `|| true`, toolchain numérica igual a `rust-version` en mayor.menor, instalaciones con
  versión fijada), `deny.toml` (solo crates.io, licencias de las dependencias dentro de
  `LICENCIAS_PERMITIDAS_DEPENDENCIAS`, la GPL-3.0 solo para los crates propios, avisos como error, `ignore` con
  `reason`), `AGENTS.md` (cada regla de X1) y ninguna IP privada ni MAC en lo que entrega T-001.
- **CP-2.1, Jeremi, 2026-12-25:**
  - Las dependencias solo pueden tener licencias permisivas: 0BSD, Apache-2.0 (también con LLVM-exception),
    BSD-2-Clause, BSD-3-Clause, BSL-1.0, CC0-1.0, ISC, MIT, MIT-0, NCSA, Unicode-3.0, Unicode-DFS-2016, Unlicense y
    Zlib. Ninguna LGPL, MPL-2.0 ni GPL. La GPL-3.0 de los crates propios no va en `[licenses] allow`: o
    `[licenses.private] ignore = true` con `publish = false` en cada crate propio, o una `[[licenses.exceptions]]`
    con `crate = "<crate propio>"` que admita solo la GPL-3.0 (prueba g02).
  - El CI ejecuta `python tests/aceptacion/US-001/ejecutar_t001.py` con `VANAHEIM_SIN_DOCKER=1`, sin
    `continue-on-error` (prueba c16). Si instala pyyaml con pip, con `==versión` (c15).
  - El trabajo de gitleaks hace el checkout con `fetch-depth: 0` (prueba c10). El reloj y `println!` siguen
    permitidos en `dominio`.
- **Nivel 2:** construye una vez la imagen `vanaheim-t001-rust:<hash>`: `rust:1-bookworm` más `rustfmt` y `clippy`
  (`rustup component add`) y el binario oficial de cargo-deny 0.22.3, verificado por SHA-256 (las sumas están en
  `apoyo_t001.py`). La primera vez necesita red. Copia el árbol (sin `target/` ni `.git/`) a un contenedor y ejecuta
  `cargo fmt --all --check`, `cargo clippy --workspace --all-targets --locked -- -D warnings`,
  `cargo test --workspace --locked` y `cargo deny --locked check bans licenses sources`. `advisories` queda fuera:
  depende de la base de RustSec del día, no del código; lo cubre el CI. El contenedor se borra al terminar.

## Para mantener

- El oráculo (licencias admitidas, crates y módulos de E/S, targets, órdenes del CI) está en `apoyo_t001.py`, con
  el origen de cada valor.
- La compilación cruzada con cargo-zigbuild y gitleaks no se ejecutan aquí: se comprueba que el CI los lanza bien y
  el propio CI los ejecuta.

---

# Pruebas de aceptación protegidas de T-002 (HIG-272)

Release firmada: `.github/workflows/release.yml`, `deploy/minisign.pub` y el runbook `docs/05-deployment/release.md`.
Cubren **AC-001** (artefacto aarch64 con su SHA-256 en cada push a `main`), **RNF-105**, **THR-008** (firma minisign
desde el environment `release`) y **THR-016** (cadena de suministro de `release.yml`).

Las escribió un agente evaluador independiente a partir de la reformulación X1 de T-002 (confirmada por Jeremi el
2026-12-26), ADR-0001, vanaheim.yaml y threat-model.md, antes de que existiera ninguna implementación. **El
implementador no las edita.** Si un oráculo está mal, lo cambia el responsable en CP-2.1.

## Cómo se ejecutan

Desde la raíz del repositorio, con Python 3.11 o posterior y `pyyaml`:

```sh
python tests/aceptacion/US-001/ejecutar_t002.py -v
```

Los ficheros se llaman `prueba_t002_*.py`, no `test_*.py`, para que `ejecutar_t004.py` no los recoja.
`apoyo_t002.py` (oráculo, evaluador de expresiones y modelo del workflow) y `ensayo_t002.py` (ensayo en Docker) son
módulos de apoyo. Reutilizan los lectores genéricos de `apoyo_t001.py`.

Las variables son las de T-001 (`VANAHEIM_RAIZ`, `VANAHEIM_SIN_DOCKER`, `VANAHEIM_DOCKER`, `VANAHEIM_IMAGEN_RUST`).
Aquí `VANAHEIM_RAIZ` no necesita ser un repositorio git.

## Niveles

| Nivel | Fichero | Necesita |
|---|---|---|
| 1, estático | `prueba_t002_estatica.py` | Nada |
| 2, ensayo | `prueba_t002_docker.py` | Docker; la primera vez, red para apt y PyPI |

- **Nivel 1:** qué corre en cada evento se decide evaluando los `if:` y los `needs` del workflow en tres contextos
  simulados (push a `main`, push del tag `vX.Y.Z` con la versión de `Cargo.toml`, `pull_request` a `develop` y a
  `main`). Si una condición no se puede evaluar sin ejecutar el workflow, la prueba que lo necesita falla y lo dice.
  Comprueba disparadores (t01), permisos (p01, p02), cadena de suministro (s01 a s07), el secreto (k01 a k04), la
  firma (f01 a f03), la comprobación del tag (v01), la compilación y GLIBC (c01, c02), el empaquetado y los
  artefactos de `main` (e01 a e05), la publicación (g01 a g03), el ensayo de los PR (r01 a r03), el formato de la clave
  pública (m01), el runbook (d01 a d06) y que no haya datos reales ni claves secretas en el árbol (x01, x02). También
  la guarda de binarios (b01 a b03, w01 a w05; ver abajo).
- **Nivel 2:** ensaya `release.yml` de verdad, sin GitHub (`ensayo_t002.py`). Cada trabajo corre en un contenedor
  nuevo; los artefactos se pasan por un almacén emulado; `actions/checkout` copia el árbol. Se imitan `cargo
  zigbuild` (deja la salida de una compilación con binarios ELF falsos pero reales: aarch64 con GLIBC 2.36 o 2.38 y
  x86_64 estático, compilados con zig), `rustup`, `pip`, `apt-get`, `sudo` y `gh` (que solo copia los assets). Todo
  lo demás es real: `tar`, `sha256sum`, `readelf`, `curl` y minisign (el que instale el workflow). El secreto del
  tag es una clave **efímera** que genera la prueba y solo llega a los trabajos con environment `release`; su clave
  pública sustituye a `deploy/minisign.pub` en la copia del ensayo, nunca en el repo. La clave real nunca hace falta
  y no se publica nada. Pruebas n01 a n07 y n09 a n18 (ver el docstring del fichero) y n08, que pide a minisign que lea
  el `deploy/minisign.pub` real. Los casos que esperan un fallo comprueban también qué paso falla primero.

## Añadidas en CP-2.1 (Jeremi, 2026-12-26)

Jeremi validó las 45 pruebas y las decisiones de abajo tal cual, y pidió convertir en pruebas tres sugerencias del
evaluador:

- **g02:** en el tag, antes de `gh release create`, en el trabajo que publica o en uno del que dependa por `needs`,
  `minisign -V -m SHA256SUMS -p deploy/minisign.pub`. En el nivel 2, n04 y n05 exigen que esa verificación se haga
  con éxito, y **n09** que un secreto que no corresponde a `deploy/minisign.pub` haga fallar el run sin publicar
  nada.
- **g03:** `gh release create` lleva `--verify-tag`.
- **s07:** cada `actions/checkout` de `release.yml` lleva `persist-credentials: false`.

## Guarda de binarios (X1 confirmada por Jeremi el 2026-12-28)

`release.yml` declara en `BINARIOS_AARCH64` (`env` de nivel workflow, nombres separados por espacios) los programas que
debe llevar el paquete del Pi. Con un tag, el trabajo `compilar` falla si el `.tar.gz` final no lleva exactamente esos
programas, cada uno un fichero normal, ejecutable, no vacío y para ARM de 64 bits. En `main` y en los PR no se exige.

| Regla de X1 | Pruebas |
|---|---|
| 1. Lista explícita en `release.yml` | b01, b02, w05, n18 |
| 2. Con un tag, exactamente esa lista | n04, n05, n11, n12, n13 |
| 3. Se mira el paquete ya hecho | n14 (otra arquitectura), n15 (vacío), n16 (sin permiso de ejecución), n17 |
| 4. Falla en `compilar`, antes de firmar | b03, n11 a n17 |
| 5. `main` y los PR siguen como hoy | n01, n02, n07, n10 |
| 6. La lista se compara con el código en cada PR | b01, w01 a w04 |
| 7. `vanaheim-orden` queda fuera | b01, w02, n02, n05 |

- **Los programas del código** se leen sin cargo (`programas_del_workspace` en `apoyo_t002.py`), con las reglas de Cargo:
  `[[bin]]`, `src/main.rs`, `src/bin/X.rs`, `src/bin/X/main.rs`, `autobins`, `members` con comodines, `exclude` y
  dependencias por ruta. w02 a w04 lo prueban con árboles sintéticos. El nivel 2 usa esos programas, no una lista fija:
  al añadir `vor`, n04 y los demás lo incluyen solos.
- **Casos que cambian:** n04, n05, n06 y n09 compilan ahora todos los programas. Así n06 falla por el tag y n09 por la
  clave, y las dos lo comprueban, igual que n03 con GLIBC. n01 y n02 comprueban además el contenido exacto de `bin/`.
- **n16 y n17:** el empaquetado de hoy solo copia ficheros normales y ejecutables. Un programa sin permiso de ejecución no
  llega al paquete y el run falla porque falta (n16). Que el `.tar.gz` lleve un enlace, un programa sin permiso o algo
  distinto de lo compilado no puede pasar hoy por sí solo: n17 lo **inyecta** con una envoltura de `tar`, para probar
  que la guarda abre el `.tar.gz` final y no mira `target/` ni la carpeta de preparación.
- **Mientras falte la lista**, n07 y el PR de n10 fallan también: el trabajo `ensayo` del PR ejecuta el nivel estático, y
  con él b01 a b03.

### Decisiones del evaluador donde X1 no llega (validadas en CP-2.1, Jeremi, 2026-12-28)

- El paso que falla tiene que nombrar algún programa afectado: el que falta, el que sobra o el que está mal (n11 a n17).
- «Programa del paquete» es todo lo que hay en `bin/` y no es un directorio (n04, n05, n13).
- `BINARIOS_AARCH64` es un texto literal en una línea lógica, sin comas ni expresiones `${{ }}`, sin nombres repetidos, y no
  se redefine en ningún trabajo, paso ni `run:` (b01, b02, w05). El orden no importa.
- La comprobación no lleva otra lista escrita dentro: añadir un programa es cambiar `BINARIOS_AARCH64` (n18).
- Un paso de `compilar` que corre en el tag nombra `BINARIOS_AARCH64` después de empaquetar o en el propio paso de empaquetar
  (b03). Es la única señal de que la guarda sigue ahí en los PR, porque el CI no ejecuta el nivel 2.
- «ARM de 64 bits» es un ELF de 64 bits con `e_machine` AArch64. Se rechazan x86_64, ARM de 32 bits y un guion de shell
  (n14).
- En `main` y en los PR un programa de más también pasa y va en el paquete (n10).
- No se exige que la comprobación vaya antes de subir el artefacto `vanaheim-dist`: basta con que `compilar` falle, porque
  `firmar` y `publicar` dependen de él.
- Un `[[bin]]` con `required-features` hace fallar b01 con un mensaje propio: sin ejecutar cargo no se sabe si se compila.

## Decisiones del evaluador donde X1 no llega (validadas en CP-2.1, Jeremi, 2026-12-26)

- La única escritura admitida es `contents: write`, y solo en el trabajo que publica (p02).
- `release.yml` solo lee `MINISIGN_SECRET_KEY` y `GITHUB_TOKEN`, siempre como valor completo de un `env:` (o de
  `with:` para el token), nunca interpolado en un `run:` (k01).
- La clave secreta se pasa a minisign por sustitución de proceso o desde `$RUNNER_TEMP`, nunca desde el espacio de
  trabajo (k04).
- En un tag no se genera ninguna clave y solo firma el trabajo del environment (f02). En `main` no se firma nada
  (f03).
- `cargo zigbuild` va con `--locked` y `--release` (c01). La toolchain es la de `rust-version`, como en `ci.yml` (s05).
- Los `apt-get install` llevan `=versión`; npm, gem, pipx y similares no se admiten (s04).
- `SHA256SUMS` lleva nombres sin directorio, para que `sha256sum -c` funcione en la carpeta de descarga (e03, n01).
- `gh release create` nombra los assets; nada de `*` ni `dir/*` (g01).
- La comprobación de GLIBC mira la salida de cargo-zigbuild, `target/aarch64-unknown-linux-gnu/release/`, y cubre
  cada ejecutable que haya allí (n03). Los binarios que entran en el paquete aarch64 son los ejecutables de esa
  carpeta (n02). `vanaheim-orden` existe si existe `target/x86_64-unknown-linux-musl/release/vanaheim-orden` (n02,
  n05).
- Propuesta: el trabajo de `pull_request` ejecuta el nivel estático de esta suite (r03), porque `ci.yml` está fuera
  del alcance de T-002.

## Para mantener

- minisign 2 genera por defecto claves SLH-DSA y firmas `.minisig2`. La clave de Vanaheim es Ed25519: con minisign 2
  hay que pasar `-E` al crear la clave (n07 lo comprueba en la clave efímera del ensayo; m01, en la real).
- El ensayo no sustituye al primer run real en GitHub: no emula el environment ni sus reglas, ni la API de
  releases, ni acciones distintas de checkout, upload-artifact y download-artifact.

---

# Pruebas de aceptación protegidas de T-003 (HIG-275)

`vanaheim-instalar`, el crate `crates/instalar`. Cubren **AC-002** (actualizar y conservar la anterior), **AC-003**
(`--volver` en 60 s o menos), **AC-004** (abortar sin tocar nada si algo no verifica), **AC-005** (idempotencia),
**THR-008** (artefactos manipulados) y **THR-023** (versiones inferiores).

Las escribió un agente evaluador independiente a partir de la reformulación X1 de T-003 (confirmada por Jeremi el
2026-12-26), ADR-0001 (decisión 3), vanaheim.yaml, el formato del paquete de T-002 y las unidades de T-004, antes de
que existiera ninguna implementación. **El implementador no las edita.** Si un oráculo está mal, lo cambia el
responsable en CP-2.1.

## Cómo se ejecutan

Desde la raíz del repositorio, con Python 3.11 o posterior (usa `tomllib`):

```sh
python tests/aceptacion/US-001/ejecutar_t003.py -v
```

Los ficheros se llaman `prueba_t003_*.py`, no `test_*.py`, para que `ejecutar_t004.py` no los recoja.
`apoyo_t003.py` tiene el oráculo, la fabricación de paquetes y el entorno Docker. Reutiliza `apoyo_t001.py` (lectores,
imagen de Rust) y `apoyo_t004.py` (contenedor con systemd y su espera de `/run/systemd/private`).

Las variables son las de T-001 (`VANAHEIM_RAIZ`, `VANAHEIM_SIN_DOCKER`, `VANAHEIM_DOCKER`, `VANAHEIM_IMAGEN_RUST`).
Aquí `VANAHEIM_RAIZ` no necesita ser un repositorio git.

## Niveles

| Nivel | Fichero | Necesita |
|---|---|---|
| 1, estático | `prueba_t003_estatica.py` | Nada |
| 2, ejecutable | `prueba_t003_docker.py` | Docker con contenedores privilegiados; la primera vez, red para apt y crates.io |

- **Nivel 1:** `crates/instalar` en `members` (e01), el binario `vanaheim-instalar` (e02), `[lints] workspace = true`
  (e03), `#![forbid(unsafe_code)]` en cada raíz (e04), sin `unsafe` (e05), el paquete en `Cargo.lock` (e06), sin IP
  privadas ni MAC (e07), el literal `"/etc/vanaheim/minisign.pub"` (k01), sin leer variables de entorno (k02), sin
  opciones con `clave`, `key`, `pub` o `minisign` (k03), sin clientes HTTP en las dependencias ni en su cierre de
  `Cargo.lock` (s01), sin sockets (s02) y sin `Command::new("minisign")` ni similares (s03).
- **Nivel 2:** compila con `cargo build --release --locked --bin vanaheim-instalar` en `rust:1-bookworm` sobre una
  copia del árbol y lo ejecuta como root en un contenedor `debian:bookworm` con systemd 252 como PID 1 (imagen
  `vanaheim-t003-systemd:<hash>`, con minisign y strace solo para la prueba). Las unidades falsas
  `prueba-t003-{uno,unob,dos,tres,ajena}` y sus binarios (scripts que dejan un sello con su versión y su PID en
  `/run/prueba-t003/$INVOCATION_ID`) los instala la prueba. Los paquetes N-1, N, N+1, el que no arranca, los
  manipulados y los inseguros los genera la prueba con el formato de T-002. Los firma con una clave minisign
  **efímera** creada en el contenedor: su pública va a `/etc/vanaheim/minisign.pub`, la secreta se borra al terminar
  de firmar y nunca sale del contenedor. Cada clase es un escenario que corre una vez (ver el docstring del fichero):
  I (AC-002 y reinicios), J (AC-005), V (AC-003), S (salud), W (reinstalar la versión de `anterior`, CP-2.1),
  D (THR-023), R (retención) y F (AC-004, THR-008 y
  paquetes inseguros, cada uno con una instantánea completa antes y después; si un caso deja pasar un paquete, el
  siguiente repone antes el estado de partida, para que cada fallo señale su causa). La suite entera tarda menos de
  dos minutos (105 s al validarla); la primera vez, más, por la imagen y las dependencias.

## Contrato de T-003 (decisiones del evaluador donde X1 no llega; las valida Jeremi en CP-2.1)

Esto es lo único que necesita leer quien implementa, junto con X1. Cada punto lo comprueba al menos una prueba.

### Interfaz

```text
vanaheim-instalar --desde <tar.gz> --sumas <SHA256SUMS> --firma <SHA256SUMS.minisig> [--forzar-version]
vanaheim-instalar --volver
```

- Se ejecuta como root. Escribe el resultado o la causa del fallo en stdout o stderr (las pruebas leen las dos).
- Cualquier otra opción, una opción sin su valor, `--volver` junto con otra opción, o la instalación sin una de las
  tres rutas: **código 2**, sin tocar nada. No hay forma de cambiar la clave pública: ni opción ni variable de
  entorno. El crate no lee variables de entorno (k02).

### Códigos de salida y palabras de los mensajes

La palabra se busca en la salida sin distinguir mayúsculas ni acentos.

| Código | Cuándo | Palabra |
|---|---|---|
| 0 | Instalado, vuelto atrás con `--volver`, o la misma versión ya instalada (nada que hacer) | — |
| 1 | Cualquier otro error (E/S, systemd, `--desde` que no existe...) | — |
| 2 | Uso incorrecto | — |
| 3 | Verificación: no se puede leer la clave pública; firma inválida, de otra clave o con el comentario de confianza alterado; nombre que no figura en `SHA256SUMS` o que no sigue el patrón; suma que no coincide | `clave`, `firma`, `nombre` o `suma`, según la causa |
| 4 | El paquete no es un tar.gz válido o no es seguro | `paquete` |
| 5 | Versión inferior a la actual sin `--forzar-version` | `inferior` |
| 6 | Una unidad reiniciada no quedó sana. Al instalar, ya se volvió solo a la versión anterior. Con `--volver`, la vuelta no se deshace: los enlaces se quedan en la versión a la que se volvió (Jeremi, 2026-12-26). **Salvo** si la que falla es `vanaheimd`: ver T-081 | `salud` |
| 7 | `--volver` sin versión anterior | `anterior` |

### Verificación (X1 punto 3)

1. Lee la clave de `/etc/vanaheim/minisign.pub`, ruta fija. Si no puede, código 3.
2. Verifica la firma minisign de `SHA256SUMS` como `minisign -V`, **incluida la firma global del comentario de
   confianza** (f03). Lo hace el propio binario: el contenedor de la prueba no tiene minisign en el `PATH` (s03).
3. Busca en `SHA256SUMS` el **nombre local** de `--desde` (su último componente). Tiene que figurar exactamente y
   cumplir `vanaheim-X.Y.Z-aarch64.tar.gz`, con X, Y y Z enteros sin ceros a la izquierda (sin prerelease). La
   versión sale de ahí. Si el nombre no figura (aunque la suma del fichero coincida con otra línea) o no cumple el
   patrón: código 3 con `nombre` (f07, f08). Las líneas son `<64 hex>  <nombre>` o `<64 hex> *<nombre>`, y puede
   haber otras (la de `vanaheim-orden`).
4. Compara la SHA-256 del tar con esa línea. Si no coincide: código 3 con `suma`.
5. Con la firma y la suma mal a la vez, el mensaje habla de la firma (f06).

### Garantía de no tocar nada

- **Códigos 2, 3, 5 y 7:** no cambia nada. La instantánea de las pruebas compara, bajo `/opt/vanaheim` y
  `/etc/vanaheim`, cada entrada con su tipo, modo, dueño, tamaño, fecha de modificación con nanosegundos (también la
  del propio `/opt/vanaheim` y la de los enlaces), destino de cada enlace y SHA-256. Compara también los listados de
  `/tmp` y `/var/tmp`, `/etc/passwd`, y el `InvocationID`, el `MainPID` y el `NRestarts` de las unidades. Por eso no
  se puede extraer, ni siquiera a un temporal que luego se borre, antes de verificar.
- **Código 4:** lo mismo, salvo la fecha y el tamaño de los directorios `/opt/vanaheim`, `/tmp` y `/var/tmp` en sí:
  se admite crear el temporal y borrarlo. Además, ningún fichero `fuga-t003*` puede aparecer en ningún sitio.
- La comprobación de versión inferior va después de la verificación: un paquete inferior con mala firma da 3.

### Paquete seguro (X1 punto 4)

Código 4 si el tar no es un tar.gz válido o si tiene alguna entrada con ruta absoluta o con un componente `..`, un
enlace simbólico con destino absoluto o que, resuelto desde su directorio, sale del paquete, un enlace duro con
destino absoluto o con `..`, o un fichero especial (FIFO, dispositivo de caracteres o de bloques). Los enlaces internos
los puede aceptar o rechazar quien implementa: las pruebas no los usan. Las entradas maliciosas van al final del tar,
detrás de las legítimas.

### Directorios y enlaces (X1 punto 4)

- `/opt/vanaheim/X.Y.Z/` tiene el contenido del tar (`bin/`, `deploy/`): cada fichero regular con su contenido y su
  bit de ejecución, con dueño root.
- `/opt/vanaheim/actual` y `/opt/vanaheim/anterior` son enlaces simbólicos a la versión, con destino relativo
  (`X.Y.Z`) o absoluto (`/opt/vanaheim/X.Y.Z`). Sin versión anterior, `anterior` no existe.
- Tras cualquier ejecución, en `/opt/vanaheim` solo hay directorios de versión, `actual` y `anterior`: ni temporales
  ni candados. Si hace falta un candado, va en `/run`. Si `/opt/vanaheim` no existe, el instalador lo crea.
- `actual` se cambia con `rename(2)` de un enlace nuevo sobre el existente (o `renameat2` con `RENAME_EXCHANGE`). Nunca
  se borra `actual` y nunca se crea encima con `symlink` (`ln -sfn` hace las dos cosas). La prueba i06 lo comprueba con
  strace y con un lector concurrente que exige que `/opt/vanaheim/actual/bin/uno` exista en todo momento: el
  directorio de la versión tiene que estar completo antes de cambiar el enlace.
- **Retención:** tras una instalación con éxito quedan dos versiones, la de `actual` y la de `anterior` (la que era
  `actual`), y las demás se borran.

### Reinicios (X1 punto 5)

- Se reinician las unidades de servicio con `ActiveState=active` cuyo `ExecStart` tiene como programa
  `/opt/vanaheim/actual/bin/<binario>`, con o sin argumentos (`prueba-t003-unob` lleva `--modo b`), cuando
  `bin/<binario>` difiere en bytes entre la versión que era `actual` y la nueva.
- No se reinician las que tienen el binario idéntico (`dos`) ni las de fuera de `/opt/vanaheim` (`ajena`). No se
  arranca ninguna inactiva, aunque su binario cambie: arrancar es T-007. `tres` está habilitada (como las deja
  T-007), y la prueba la arranca y la para antes de medir: tiene que seguir parada y con el mismo `InvocationID`.

### Salud (X1 punto 6, decisión de Jeremi: solo `active`)

Ampliado por T-081 (Jeremi, 2027-01-01): a `vanaheimd` se le pide además su socket, y los 5 s no cuentan lo que tarde
systemd en responder. Ver esa sección.

- Una unidad reiniciada **queda active** si, dentro de los 30 s siguientes al reinicio, se observa de forma continuada
  durante una **ventana de estabilidad de entre 3 y 10 s** (se recomiendan 5) con `ActiveState=active` y
  `SubState=running`, sin que cambien su `InvocationID` ni su `NRestarts`.
- **Por qué:** con `Type=simple`, systemd da la unidad por `active` en cuanto hace el `fork`, aunque el binario muera
  al segundo. Y con `Restart=on-failure` vuelve a estar `active` tras cada reinicio automático. Un solo
  `systemctl is-active` justo después del reinicio da por sana una versión que se cae en bucle. La continuidad, el
  `NRestarts` y el `InvocationID` son lo que lo delata. El binario malo de la prueba arranca y muere al segundo, con
  `RestartSec=1s`.
- **Si no queda sana:** el instalador vuelve solo. `actual` y `anterior` quedan como estaban antes de instalar, la
  versión fallida se borra (en `/opt/vanaheim` quedan las mismas entradas que antes), se reinician las mismas unidades
  y termina con el código 6 y la palabra `salud`, en 120 s como mucho.
- **Excepción (CP-2.1, Jeremi, 2026-12-26):** si la versión que no queda sana es la de `anterior` (por ejemplo, N,
  N+1, `--volver` y otra vez N+1), su directorio **no se borra**: al terminar sigue completo e intacto, con el mismo
  contenido y los mismos bits que antes de la orden, `actual` = N y `anterior` = N+1 como antes, y no queda ningún
  temporal en `/opt/vanaheim`. Reinstalar sana la versión de `anterior` deja `actual` = N+1 y `anterior` = N, con la
  retención de siempre, y reinicia las unidades cuyo binario cambió (pruebas w01 a w05). Las unidades falsas tienen los límites de
  arranque por defecto (5 en 10 s): según cuánto se tarde en detectar el fallo, la versión mala puede dejarlas en
  `failed` por `start-limit-hit`, y la vuelta atrás tiene que rearrancarlas igual (`systemctl reset-failed` antes
  del `restart` lo garantiza).

### `--volver` (X1 punto 7, AC-003)

- Intercambia los enlaces: `actual` pasa a la versión de `anterior` y `anterior` a la que era `actual`. No borra
  nada. Dos `--volver` seguidos alternan entre las dos versiones.
- Reinicia, como mínimo, las unidades activas cuyo binario difiere entre las dos versiones, con la misma regla de
  arriba. Nunca toca las ajenas ni arranca las inactivas. Los servicios tienen que correr la versión N en 60 s o
  menos desde que se lanza la orden, y la orden termina con 0 en ese plazo.
- Sin `anterior` (o si su directorio no existe): código 7 sin tocar nada.
- **Si tras `--volver` una unidad no queda sana** (decisión de Jeremi, 2026-12-26): sale con el código 6 y la palabra
  `salud`, y **no deshace la vuelta**. Los enlaces se quedan en la versión a la que se volvió (`actual` = la que era
  `anterior`), sin volver solo a la de antes. Es lo que hace el código fusionado. Si la que falla es `vanaheimd`, desde
  T-081 se queda la que había.

### Versiones (X1 punto 8, THR-023)

- Se compara con la versión de `actual` por semver numérico: 1.10.0 es superior a 1.9.0.
- Inferior: código 5 sin tocar nada, aunque sea la versión de `anterior` (para eso está `--volver`). Con
  `--forzar-version` se instala como cualquier otra, y la verificación sigue siendo obligatoria (d02).
- La misma versión que `actual`: tras verificar firma y suma, código 0 sin cambiar nada, ni fechas ni enlaces, y sin
  reiniciar nada (AC-005). Una firma mala con la misma versión sigue dando 3 (j04).

## Para mantener

- El oráculo (rutas, códigos, palabras, plazos y unidades falsas) está en `apoyo_t003.py`, con su origen.
- El nivel 2 necesita `--privileged` (systemd como PID 1, strace y la creación de dispositivos del tar). La clave
  minisign de la prueba nace y muere dentro del contenedor; la real no hace falta.
- No se prueba la descarga (`vanaheim-instalar vX.Y.Z`), ni la instalación de unidades (T-007), ni `--host` (otra
  tarea), ni `/metrics` (Jeremi decidió que la salud solo mire `active`).

# Pruebas de aceptación protegidas de T-005 (HIG-280)

`vanaheim-instalar --preparar`: la plataforma del nodo de ADR-0003 (cuentas, sshd, teclado, servicios, arranque,
nftables, watchdog y journald), con reversión automática de sshd y nftables. Cubren **ADR-0003** (decisiones 1, 3, 4,
5 y 6), **THR-011** (Ctrl+Alt+Del y SysRq) y **THR-025** (cuentas con contraseña local).

Las escribió un agente evaluador independiente a partir del contrato de T-005 (X1 confirmada por Jeremi el
2026-12-26, plan 0.2.7), de su ampliación con los hechos del Pi leídos por ssh ese mismo día, de ADR-0003 y del threat
model, antes de que existiera ninguna implementación. Jeremi las validó en CP-2.1 (2026-12-26) y añadió tres puntos al
contrato, con sus pruebas: la reversión al arrancar (S y T), mDNS solo desde la LAN (f02, t02, d07) y la vuelta al
último estado confirmado con varias ejecuciones sin confirmar (o07 y Q). Tras la segunda revisión del PR #18, el
evaluador añadió las pruebas de fallos a mitad (`prueba_t005_fallos.py`), validadas por Jeremi el 2026-12-26 (CP-2.1; ver «Fallos
a mitad»). **El implementador no las edita.** Si un oráculo está mal, lo cambia el responsable.

## Cómo se ejecutan

Desde la raíz del repositorio, con Python 3.11 o posterior:

```sh
python tests/aceptacion/US-001/ejecutar_t005.py -v
```

Los ficheros se llaman `prueba_t005_*.py`, no `test_*.py`, para que `ejecutar_t004.py` no los recoja. `apoyo_t005.py`
tiene el oráculo, los ficheros de partida, la red de prueba y la instantánea. Reutiliza `apoyo_t001.py` (lectores,
imagen de Rust), `apoyo_t003.py` (resultado de una ejecución) y `apoyo_t004.py` (contenedor con systemd).

Las variables son las de T-001 (`VANAHEIM_RAIZ`, `VANAHEIM_SIN_DOCKER`, `VANAHEIM_DOCKER`, `VANAHEIM_IMAGEN_RUST`).
`VANAHEIM_SIN_DOCKER=1` omite el nivel 2 con un skip explícito.

## Niveles

| Nivel | Fichero | Necesita |
|---|---|---|
| 1, estático | `prueba_t005_estatica.py` | Nada |
| 2, ejecutable | `prueba_t005_docker.py` | Docker con contenedores privilegiados; la primera vez, red para apt y crates.io |
| 2, fallos a mitad | `prueba_t005_fallos.py` | Lo mismo |
| 2, ssh por IPv6 de enlace local | `prueba_t005_ipv6.py` | Lo mismo |

- **Nivel 1:** el código en `crates/instalar/src/preparar/` (e01) y declarado con `mod preparar` (e02); las opciones
  `--preparar`, `--confirmar` y `--revertir`, y en `args.rs` ninguna más que las de T-003 (e03); sin leer variables de
  entorno (e04); sin `flush ruleset` en el código ni en `deploy/` (e05, comentarios aparte); programas por ruta
  absoluta (e06); sin IP privadas, MAC ni direcciones fuera de RFC 5737 en `preparar/` y `deploy/` (e07); cada uno de
  `deploy/{nftables,sshd,journald,sysctl,watchdog}/` entra en el binario con `include_str!` (e08); y lo que lleva cada
  uno (d01 a d08, abajo).
- **Nivel 2:** compila con `cargo build --release --locked --bin vanaheim-instalar` en `rust:1-bookworm` sobre una
  copia del árbol. Lo ejecuta como root, **con el PATH de una sesión normal** (`/usr/local/bin:/usr/bin:/bin`, sin
  `/usr/sbin`), en contenedores `debian:bookworm` con systemd 252 como PID 1 (imagen `vanaheim-t005-systemd:<hash>`,
  con openssh-server, nftables, netbase, iproute2, netcat-openbsd, iputils-ping, socat y strace). Cada escenario usa contenedores
  nuevos que hacen de Pi:
  - jalcala (uid 1000) y scpserver (uid 1001, grupo `users`), las dos con contraseña, y root también con contraseña
    (con `*` en B);
  - sshd como el del Pi: `Include` en la cabecera, `PermitRootLogin without-password`, drop-ins vacíos, y una llave
    ed25519 **efímera** creada en el contenedor en el `authorized_keys` de jalcala y de root;
  - unidades falsas habilitadas y en marcha para ModemManager, bluetooth, triggerhappy, wpa_supplicant y
    avahi-daemon, y pigpiod instalada, parada y deshabilitada;
  - `triggerhappy.socket` como el de Debian (`/run/thd.socket`, `sockets.target`), habilitado y en marcha;
  - `nftables.service` deshabilitada y el `/etc/nftables.conf` de Debian (con `flush ruleset`);
  - `/boot/firmware/config.txt` y `cmdline.txt` parecidos a los del Pi, y el aviso «DO NOT EDIT» en
    `/boot/config.txt`;
  - sin `/etc/systemd/journald.conf.d` ni `/etc/systemd/system.conf.d`;
  - `kernel.sysrq` = 502;
  - una tabla ajena `table ip ajena` (con un set);
  - una red de prueba con espacios de nombres: el Pi es 192.0.2.1 y 2001:db8::1, la LAN 192.0.2.20, Prometheus
    192.0.2.10 y un equipo de fuera 203.0.113.20. En el Pi escuchan los puertos TCP 9471, 9476 y 9477, y fuera el
    8080. En el Pi también escucha el UDP 5353 un socat unido al grupo multicast de mDNS 224.0.0.251 en el puente,
    como haría avahi: sin unirse al grupo, el núcleo descarta el multicast antes de la cadena input.

  Las reglas se prueban con conexiones reales (`nc -z`, ping, ping6, ssh y datagramas UDP con una marca única, que
  cuentan si la escucha del Pi los recibió). Antes de medir se comprueba que esa red funciona sin cortafuegos, para que
  un «no conecta» signifique algo. Escenarios (ver el docstring del fichero): A (aplicar), B (`/boot` sin `firmware`),
  C (confirmar, idempotencia, reglas y persistencia), G (reiniciar), M (`--revertir` a mano), N (sin `red.conf`),
  O (cambios de red), P (código 8), Q (dos ejecuciones sin confirmar), R (reversión automática con espera real),
  S (reinicio sin confirmar), T (reinicio tras confirmar) y U (código 2).
- **Reinicios** (S y T): `docker restart -t 0` mata systemd sin apagado ordenado, como un corte de luz, y lo vuelve a
  arrancar como PID 1 con el mismo disco. La prueba comprueba que `/run` (un tmpfs) se vació de verdad, como en un
  arranque real: si no, se para con un error de entorno, porque un estado guardado en `/run` sobreviviría. Espera a
  que systemd termine de arrancar y rehace la red de prueba, que no sobrevive: espacios de nombres, puente, tablas
  nft (la ajena también) y escuchas transitorias.
- **Fallos a mitad** (`prueba_t005_fallos.py`): trece escenarios, cada uno en su contenedor, ocho a la vez. Con
  `ejecutar_t005.py` corren en segundo plano mientras avanzan los demás, para no sumar sus esperas (hasta 4 minutos).
  - Envoltorios de `nft` y `systemctl` provocan el fallo una vez y anotan qué estaba aplicado. Si el fallo no se
    provocó, el escenario falla con un error de entorno.
  - Cada contenedor tapa `/proc/sys/kernel/sysrq` con un fichero propio, para no cambiarles el valor a los demás.
  - `prueba_t005_ipv6.py` hace lo mismo con sus dos escenarios (l01 a l05).
  - Las señales se mandan a un grupo de procesos con control de trabajos, y un `sleep` del mismo tipo de grupo
    comprueba antes que se entregan: en un grupo huérfano el núcleo descarta SIGTSTP.
- **Versión anterior del instalador** (l03 a l05): se compila otra vez el mismo árbol sin las reglas de `deploy/nftables/`
  que aceptan el 22 por IPv6. Ese binario deja el Pi preparado y confirmado; la prueba no escribe ni conoce los ficheros
  que guarda. En la red de prueba, el Pi es además `fe80::1` y el equipo de la LAN, `fe80::20`.
- La suite tarda unos 5 minutos con las imágenes ya construidas (la primera vez, más por apt y crates.io). R espera de
  verdad los 120 s, y Q hace una pausa de 20 s entre dos ejecuciones y otra de 10 s antes de la tercera.
- **Efecto fuera del contenedor:** `kernel.sysrq` no tiene espacio de nombres. Cada contenedor lo pone a 502 y, al
  destruirse, devuelve el valor que tenía el núcleo de Docker antes de la primera prueba.

## Contrato de T-005 tal como lo prueban estas pruebas (validado en CP-2.1, Jeremi, 2026-12-26)

Esto es lo único que necesita leer quien implementa. Cada punto lo comprueba al menos una prueba; entre paréntesis,
cuál. Lo marcado **(evaluador)** era una lectura del evaluador donde el contrato no llegaba; Jeremi las validó todas en
CP-2.1. Lo marcado **(CP-2.1)** lo añadió Jeremi ahí.

### Interfaz y códigos

```text
vanaheim-instalar --preparar               aplica; idempotente
vanaheim-instalar --preparar --confirmar   hace permanentes los cambios pendientes de sshd y nftables
vanaheim-instalar --preparar --revertir    los deshace (lo lanza el temporizador; también a mano)
```

| Código | Cuándo | Palabra en la salida |
|---|---|---|
| 0 | Hecho, nada que hacer, `--confirmar` sin nada pendiente | — |
| 1 | E/S o un programa del sistema falló | — |
| 2 | Uso: `--confirmar` o `--revertir` sin `--preparar`; los dos juntos; `--preparar` con `--desde`, `--sumas`, `--firma`, `--forzar-version` o `--volver`; una opción repetida o desconocida (`--red`) (u01, 15 casos) | — |
| 8 | Precondición incumplida (p01 a p04) | `llave`, `red.conf`, `sshd` o `nft` |

- La palabra se busca en stdout y stderr juntos, sin mayúsculas ni acentos.
- Códigos 2 y 8 **sin tocar nada.** La instantánea compara, con tipo, modo, dueño, tamaño, fecha con nanosegundos,
  destino de enlaces y SHA-256:
  - los ficheros de cuentas, `/etc/ssh`, `/etc/sysctl.d`, `/etc/systemd` (enlaces de máscara y de habilitación
    incluidos), `/etc/vanaheim`, `/etc/nftables.conf`, `/boot`, `/root/respaldos-config`, `/home` y `/root/.ssh`;
  - LoadState, ActiveState, SubState, UnitFileState, InvocationID y MainPID de ssh, journald, avahi, los cinco
    servicios, `ctrl-alt-del.target`, `reboot.target`, `vanaheim-cortafuegos.service`, `nftables.service` y las
    escuchas;
  - `nft list ruleset` sin contadores y `nft -a list table ip ajena` con handles;
  - los temporizadores, `kernel.sysrq` y `sshd -T`.

  La fecha de un directorio cuenta: un temporal creado y borrado en `/etc/ssh/sshd_config.d` cambia la del
  directorio. Las comprobaciones (`sshd -t`, `nft -c`) se hacen con copias fuera de esos árboles (por ejemplo en
  `/run`) **(evaluador)**. Tampoco puede quedar ningún temporizador armado.
- El crate sigue sin leer variables de entorno ni tener opciones para cambiar rutas (e03, e04).
- **Programas por ruta absoluta** (ampliación del 2026-12-26): `/usr/sbin/nft`, `/usr/sbin/sshd`,
  `/usr/sbin/userdel`, `/usr/bin/passwd`, `/usr/sbin/sysctl`, `/usr/bin/systemctl` y `/usr/bin/systemd-run`.
  - e06 rechaza `Command::new("x")` sin `/`.
  - Rechaza una constante `&str` cuyo valor es solo el nombre de uno de esos programas.
  - Rechaza un literal de `bin/` o `sbin/` distinto del fijado (`"/sbin/nft"`).
  - El nivel 2 lo prueba de verdad: el PATH no tiene `/usr/sbin`.

### Precondiciones (código 8), todas antes de cambiar nada (p01 a p04)

- **`llave`:** jalcala no existe, o su `~/.ssh/authorized_keys` no existe o está vacío.
- **`red.conf`:** `/etc/vanaheim/red.conf` existe y no es válido. Los doce casos:
  - una clave desconocida (`dns`), repetida o que falta (`lan` o `prometheus`);
  - `lan` sin prefijo, con `/33` o con un octeto 300; `lan` en IPv6;
  - `prometheus` con un octeto 256, un nombre en vez de una dirección, o en IPv6;
  - una línea sin `=`.

  Es válido con comentarios `#` (también con espacios delante) y líneas vacías, y con espacios alrededor del `=`
  (A, C).
- **`sshd`:** la configuración resultante no pasa `sshd -t`. La prueba añade una directiva inventada a
  `/etc/ssh/sshd_config`.
- **`nft`:** el conjunto resultante no pasa `nft -c -f`. La prueba pone un envoltorio en `/usr/sbin/nft` que, con una
  marca, hace fallar `-c` y `--check`. Solo importa si hay `red.conf`.

### Qué aplica `--preparar` (A, salvo donde se dice)

1. **Cuentas** (a02):
   - scpserver desaparece de `/etc/passwd` y su home también;
   - el campo de `/etc/shadow` de jalcala y de root empieza por `!`, también si el de root era `*` (b06);
   - jalcala sigue igual, con su home y su `authorized_keys` idéntico;
   - el grupo `users` sigue: era el de scpserver, no suyo.
2. **sshd** (a03):
   - existe `/etc/ssh/sshd_config.d/vanaheim.conf` con `PermitRootLogin no` y `AllowUsers jalcala`;
   - es **byte a byte** un fichero de `deploy/sshd/` (include_str!) **(evaluador)**;
   - `sshd -T` muestra `permitrootlogin no` y `allowusers jalcala`;
   - **con ssh real** desde la LAN, root ya no entra con su llave y jalcala sí: se hizo `systemctl reload ssh`.
3. **Teclado** (a04):
   - `ctrl-alt-del.target` con LoadState `masked`;
   - `reboot.target` sigue `loaded`: se enmascara el alias, no el destino (ampliación del 2026-12-26);
   - `/etc/sysctl.d/90-vanaheim.conf` con `kernel.sysrq = 0`, byte a byte de `deploy/sysctl/`;
   - `/proc/sys/kernel/sysrq` vale `0` (antes, 502).
4. **Servicios** (a05, a13, b07, b08, c04, t04):
   - ModemManager, bluetooth, triggerhappy, wpa_supplicant y pigpiod quedan `masked` e `inactive`;
   - también si no existen: en B se borran triggerhappy y pigpiod antes;
   - avahi-daemon sigue `active`, con el mismo UnitFileState y el mismo InvocationID;
   - `triggerhappy.socket`, que activa ese servicio, también queda `masked` e `inactive` (pedido por Jeremi el
     2026-12-26; pruebas validadas por Jeremi el mismo día, CP-2.1):
     - si estaba habilitado y en marcha (a13) y si no existe (b08);
     - en un Pi preparado con la versión anterior, con el servicio enmascarado y el socket habilitado y parado. La
       ejecución siguiente no cambia nada (c04);
     - el arranque posterior no deja en el diario errores del socket ni del servicio (t04).
5. **Arranque** (a06 a a08, b02 a b04, g01):
   - Se usan `/boot/firmware/config.txt` y `cmdline.txt`. Si `/boot/firmware` no existe, `/boot/config.txt` y
     `/boot/cmdline.txt`, y `/boot/firmware` no se crea (B).
   - Con `/boot/firmware`, `/boot/config.txt` no se toca. En `/boot` no aparece ningún fichero nuevo: las copias no van
     ahí.
   - **`config.txt`:**
     - `dtoverlay=disable-wifi`, `dtoverlay=disable-bt` y `dtparam=audio=off` aparecen **exactamente una vez**. La
       fixture trae `disable-bt` dos veces y un `#dtoverlay=disable-wifi` comentado, que no cuenta;
     - no queda `dtparam=audio=on`; `audio=off` ocupa **su sitio** (detrás de las mismas líneas conservadas);
     - las demás líneas siguen en su orden. Las vacías y los espacios del final no cuentan **(evaluador)**;
     - una línea nueva (que no estaba) queda bajo una sección `[all]`. Si la última sección no es `[all]` (B termina
       en `[cm4]`), se añade una línea `[all]` detrás de todo lo que había. Una de las tres que ya estaba puede
       quedarse en la parte global o en `[all]`, nunca en una sección condicional (ampliación del 2026-12-26).
   - **`cmdline.txt`:**
     - sigue siendo una sola línea (con o sin salto final);
     - `consoleblank=0` y `cgroup_enable=memory` aparecen una vez cada uno;
     - no queda `cgroup_disable=memory`;
     - los demás parámetros siguen en su orden y sin duplicados. La fixture de A trae `quiet` dos veces y dos
       `console=` distintos, que no son duplicados. B usa el `cmdline.txt` real, sin `cgroup_disable`.
   - Si `/sys/fs/cgroup/cgroup.controllers` no incluye `memory`, la salida dice `reiniciar` y el código es 0. G lo
     simula con el contenido del Pi, `cpuset cpu io pids`.
6. **nftables** (a09, C, N, O):
   - **Sin `red.conf`** (N): código 0 y la salida dice `red.conf`. No cambia ninguna tabla, no se escribe
     `cortafuegos.nft` y `vanaheim-cortafuegos.service` no existe (LoadState `not-found`). Todo sigue abierto desde
     fuera.
   - **Con `red.conf`:**
     - tabla `inet vanaheim` con una cadena llamada `input`: `type filter`, `hook input`, prioridad 0 (`filter`) y
       política `drop`;
     - ninguna cadena de salida con política `drop`;
     - la tabla `ip ajena` queda idéntica, handles incluidos;
     - `nftables.service` sigue deshabilitada e inactiva, y `/etc/nftables.conf` no se toca (ampliación del
       2026-12-26).
   - **Reglas efectivas, con conexiones reales** (f01; mDNS en f02 y t02):

     | Desde | Conecta | No conecta |
     |---|---|---|
     | LAN 192.0.2.20 | 22, ssh de jalcala | 9471, 9476 |
     | Prometheus 192.0.2.10 | 22, 9471, 9476 | 9477 |
     | Fuera 203.0.113.20 | ping y ping6 | 22, 9471, 22 por IPv6 |
     | LAN por IPv6 global | — | 22 (la LAN de `red.conf` es IPv4) |
     | LAN por IPv6 de enlace local (l01, l02) | 22, ssh de jalcala | 9471, 9477 |
     | El Pi, por `lo` | 127.0.0.1:9471 | — |
     | LAN y Prometheus, UDP 5353 (mDNS) | al Pi (unicast) y al grupo 224.0.0.251 | — |
     | Fuera, UDP 5353 | — | ni al Pi ni al grupo 224.0.0.251 |

     Las respuestas a una conexión que sale del Pi hacia fuera:8080 vuelven: la salida no se filtra y `established`
     se acepta.
   - **mDNS (CP-2.1):** la cadena `input` acepta además `udp dport 5353` solo con origen en la `lan` de `red.conf`,
     también hacia el grupo multicast 224.0.0.251. Desde fuera de la LAN se descarta. ADR-0003 conserva avahi para
     `nodepi.local`. Una regla que solo deje pasar el unicast (`meta pkttype host`, `fib daddr type local`) no basta.
   - **ssh por IPv6 de enlace local** (l01 a l05, d08; pedido por Jeremi y pruebas validadas por él el 2026-12-26,
     CP-2.1). ADR-0003 1.0.3: `nodepi.local` se resuelve también a una dirección `fe80::`, y con el 22 descartado ssh
     tardaba unos 20 s en pasar a IPv4.
     - Un equipo de la LAN entra por ssh a la dirección de enlace local del Pi, en 5 s como mucho **(evaluador)**.
     - Siguen cerrados el 22 desde un origen que no sea `fe80::/10`, aunque el destino sea de enlace local, y cualquier
       otro puerto por IPv6 (se prueban 9471 y 9477, desde enlace local y desde una dirección global).
     - Un Pi preparado y confirmado con las reglas anteriores: `--preparar` pone las nuevas y arma la reversión. Sin
       confirmar, las anteriores vuelven en 150 s como mucho. Al confirmar quedan las nuevas, también al volver a
       cargarlas la unidad.
   - **Persistencia:**
     - `/etc/vanaheim/cortafuegos.nft` existe, contiene la LAN y la IP de Prometheus de `red.conf`, no tiene
       `flush ruleset` (comentarios aparte) y `nft -c -f` lo acepta;
     - cargarlo dos veces con `nft -f` deja la misma tabla, sin duplicar reglas, y la ajena intacta (p01);
     - `vanaheim-cortafuegos.service` está `enabled`. Si se borra la tabla y se reinicia la unidad, vuelve la misma
       tabla (p02).
7. **Watchdog y journald** (a10):
   - `/etc/systemd/system.conf.d/vanaheim-watchdog.conf` con `[Manager]` `RuntimeWatchdogSec=15s`;
   - `/etc/systemd/journald.conf.d/vanaheim.conf` con `[Journal]` `Storage=persistent` y `SystemMaxUse=64M`;
   - los dos son byte a byte ficheros de `deploy/watchdog/` y `deploy/journald/`;
   - los dos directorios, que no existían, se crean con modo 0755;
   - journald se reinicia: cambia su InvocationID.

### Copias (a11, b05, r02)

- Cada fichero que **existía y cambia** deja en `/root/respaldos-config/` una copia con sus bytes previos. Se busca
  por contenido, con cualquier nombre y a cualquier profundidad. La lista:
  - los ficheros de cuentas (`/etc/passwd`, `/etc/shadow`, `/etc/group`, `/etc/gshadow`, `/etc/subuid` y
    `/etc/subgid`, los que cambien con `userdel` y `passwd -l`) **(evaluador)**;
  - `/etc/ssh/sshd_config`, el drop-in de sshd si había uno previo (R), los tres drop-ins de systemd y sysctl;
  - `cortafuegos.nft`, `config.txt` y `cmdline.txt`.
- Dentro de los directorios `*.d` de `/etc` y `/boot` solo pueden aparecer `vanaheim.conf` de sshd,
  `90-vanaheim.conf`, `vanaheim-watchdog.conf` y `vanaheim.conf` de journald: ni copias, ni temporales, ni otros
  ficheros **(evaluador)**.
- Una segunda ejecución sin cambios no crea copias nuevas: está en la instantánea de i02.

### Reversión automática (A, C, M, N, O, Q, R, S, T)

- Una ejecución que cambia sshd **o** nftables arma exactamente un temporizador de systemd en espera
  (`active/waiting`). Su servicio lanza `vanaheim-instalar --preparar --revertir`; se busca en su `ExecStart`.
- Ese temporizador dispara a los 120 s, no hasta un minuto después: su `AccuracyUSec` más su `RandomizedDelayUSec`
  no pasan de 30 s **(evaluador)**. `systemd-run` deja `AccuracySec=1min` por defecto, así que hay que fijarlo
  (`--timer-property=AccuracySec=1s`).
- Basta con que cambie una de las dos cosas:
  - solo nftables (O: sshd ya confirmado y llega `red.conf`);
  - solo sshd (N: sin `red.conf`).

  En O, el drop-in que ya estaba bien no se reescribe: ni contenido ni fecha.
- La salida contiene `vanaheim-instalar --preparar --confirmar` y la palabra `nueva`, por la sesión ssh nueva.
- **`--confirmar`** (c01, c02):
  - termina con 0, desarma el temporizador y deja el drop-in y la tabla;
  - sin nada pendiente, termina con 0 y no cambia nada.
- **`--revertir`** (m01 a m05, o02, o04, o05, o07, q04, r04 a r06):
  - deja sshd y nftables como en el **último estado confirmado**, es decir, como antes de la primera ejecución sin
    confirmar, aunque después haya habido otras **(CP-2.1)**:
    - el drop-in vuelve con su contenido y modo, o desaparece si no existía;
    - `sshd -T` vuelve a ser el de antes, y root vuelve a entrar con ssh real (recarga de sshd);
    - la tabla vuelve a su listado anterior, o desaparece;
    - `vanaheim-cortafuegos.service` vuelve a su estado (habilitada), o desaparece (`not-found`);
  - tras revertir un cambio de la IP de Prometheus, reiniciar la unidad carga la tabla **anterior**, no la que no se
    confirmó: `cortafuegos.nft` también vuelve (o05) **(evaluador)**;
  - si ninguna ejecución sin confirmar tocó sshd, el drop-in sigue igual (o02);
  - con dos ejecuciones sin confirmar (la tabla confirmada con Prometheus en .10, y luego .11 y .12), vuelve la tabla
    de .10 y su `cortafuegos.nft`, no la intermedia; también tras reiniciar la unidad (o07). Desde un estado sin
    tabla ni drop-in propio, vuelven el drop-in previo y la ausencia de tabla, unidad y `cortafuegos.nft` (q04);
  - no deshace cuentas, servicios, `ctrl-alt-del.target`, arranque, sysctl (`kernel.sysrq` sigue en 0), watchdog ni
    journald;
  - no queda ningún temporizador armado.
- **Sin confirmar** (r03), la reversión ocurre sola entre 110 y 150 s después de empezar la orden. Se sondea cada 3 s.
  Después, otro `--preparar` vuelve a aplicar y a armar el temporizador (r07). Un temporizador ya disparado no puede
  impedirlo.
- **A lo sumo un temporizador** (o06, q01): dos ejecuciones con cambios seguidas, sin confirmar, dejan uno armado.
- **La segunda ejecución con cambios vuelve a contar los 120 s** desde ella (q02) **(evaluador, CP-2.1)**. Es la
  lectura más segura: cada cambio tiene su ventana entera para comprobarlo desde una sesión ssh nueva, y nunca pasan
  más de 120 s desde el último cambio sin confirmar. Se mide con `NextElapseUSecMonotonic` del temporizador: entre
  las dos ejecuciones hay 20 s, y el disparo se tiene que mover lo mismo (±5 s).
- **Una ejecución sin cambios, con algo pendiente, no desarma la reversión ni la aplaza** (q03): lanzada 10 s después
  de la anterior, el disparo no se mueve más de 2 s **(CP-2.1; lo de no aplazar es del evaluador)**.
- Una ejecución sin cambios en sshd ni nftables, sin nada pendiente, no arma ninguno (i03).
- **Reinicio sin confirmar (CP-2.1)** (s01 a s05). El temporizador es transitorio y se pierde al reiniciar. Si el Pi
  se reinicia con cambios de sshd o nftables sin confirmar, también tras un corte de luz, el arranque los deshace igual
  que `--revertir`, sin esperar 120 s. Al terminar el arranque:
  - el drop-in y `sshd -T` están como antes, y root vuelve a entrar por ssh con su llave;
  - no está la tabla (aunque `vanaheim-cortafuegos.service` la habría cargado al arrancar), ni `cortafuegos.nft`, ni
    la unidad (`not-found`), y el 22 vuelve a estar abierto desde fuera;
  - no queda ningún temporizador, ni rastro del mecanismo en `/etc/systemd`, ni nada pendiente: `--confirmar`
    termina con 0 y la instantánea no cambia;
  - ninguna unidad queda en `failed` que no lo estuviera antes, `ssh.service` está `active` y jalcala entra;
  - no deshace lo demás (cuentas, servicios, arranque, sysctl, watchdog, journald).

  El estado pendiente tiene que sobrevivir al reinicio: guardarlo en `/run` no sirve (se vacía al arrancar).
- **Reinicio tras confirmar (CP-2.1)** (t01 a t03): se conserva todo. Sigue el drop-in (root no entra, jalcala sí),
  `vanaheim-cortafuegos.service` carga la tabla confirmada (idéntica) y sigue habilitada, y las reglas siguen en
  vigor (22 desde la LAN sí y desde fuera no, 9471 desde Prometheus, mDNS solo desde la LAN). No hay temporizador,
  ni unidades en `failed` nuevas, ni rastro del mecanismo.
- **Sin rastro (CP-2.1)** (c03, m06, q05, r08, s03, t03). El mecanismo es libre: por ejemplo, una unidad persistente
  habilitada mientras haya algo pendiente. Sin nada pendiente, tras `--confirmar` o `--revertir` (a mano, por el
  temporizador o al arrancar), no queda en `/etc/systemd` nada nuevo salvo:
  - las máscaras de los cinco servicios, de `triggerhappy.socket` y de `ctrl-alt-del.target`;
  - `system.conf.d/vanaheim-watchdog.conf` y `journald.conf.d/vanaheim.conf`, con sus directorios;
  - si sigue el cortafuegos, `vanaheim-cortafuegos.service` y su enlace de habilitación.

  El mecanismo tampoco puede romper la idempotencia (i02) ni la comparación de «como antes».

### Fallos a mitad (ampliación del 2026-12-26, validada por Jeremi el 2026-12-26 (CP-2.1))

Los comportamientos A a E salen de la segunda revisión del PR #18. Aquí A a E no son los escenarios de arriba: sus
pruebas empiezan por `fa`, `fb`, `fc`, `fd` y `fe`. «Recuperado» significa que sshd y cortafuegos están en el último
estado confirmado, sin nada pendiente: el drop-in, `sshd -T`, la tabla, `cortafuegos.nft` y
`vanaheim-cortafuegos.service` como antes, sin temporizador armado ni rastro en `/etc/systemd`, y con conexiones reales
(root y jalcala entran, el 22 abierto desde fuera).

- **A. Programa colgado** (fa1 a fa6). Si un programa externo no vuelve durante el cambio de sshd o de cortafuegos, el
  acceso está recuperado como mucho **240 s** después del inicio de la orden, sin reiniciar y sin intervención.
  - Dos casos: `nft` carga las reglas y no termina, y `systemctl` recarga ssh y no termina. El programa se cuelga una
    sola vez **(evaluador)**.
  - Después, `--confirmar` termina con 0 y no cambia nada **(evaluador)**: una orden atascada no puede seguir
    bloqueando las siguientes.
- **B. Ejecución detenida** (fb1 a fb19). Si el proceso de `--preparar` queda parado (SIGSTOP) con los cambios a medias,
  la reversión automática recupera el acceso en esos mismos 240 s, con la orden todavía parada.
  - Parada mientras corre un programa externo: justo después de cargar las reglas y justo después de recargar sshd.
  - Parada donde no corre ninguno (fb7 a fb15): justo antes de que quede en su sitio el drop-in de sshd,
    `cortafuegos.nft` o `vanaheim-cortafuegos.service`, y reanudada cuando la reversión ya actuó. La prueba la detiene
    con strace a la entrada de la llamada que coloca el fichero. Si no lo consigue en tres contenedores, es un error de
    entorno. Un fichero que no se coloque con `rename` o `link` no se puede probar así. Mientras la orden sigue parada,
    su temporal en `/etc/systemd` (nombre oculto o sin extensión de unidad) no cuenta como pendiente; cuando termina,
    no puede quedar **(evaluador; validado por Jeremi el 2026-12-26, CP-2.1)**.
  - Segunda ejecución parada (fb16 a fb19; validado por Jeremi el 2026-12-26, CP-2.1): la primera está aplicada y sin
    confirmar, y la segunda se para mientras mira qué falta por cambiar. La reversión deshace la primera en los 240 s desde que esa empezó **(evaluador)**. Al
    reanudarla vale lo mismo que en los demás casos.
  - Tras SIGCONT, la orden termina en 120 s como mucho **(evaluador)**, con cualquier código. No deja aplicados cambios
    de sshd ni de cortafuegos sin una reversión que los deshaga: o todo sigue como antes, o hay un temporizador armado.
  - Si termina con 0, los cambios están aplicados y la reversión armada; si no quedaron aplicados, el código no es 0. Si
    dice que deshizo algo, está deshecho: se comprueba por el estado, no por el texto **(pedido por Jeremi el
    2026-12-26)**.
- **C. Señales de la terminal** (fc1 a fc9). SIGINT, SIGHUP y SIGTSTP, cada una en su contenedor, a todo el grupo de
  procesos. Cada señal llega dos veces **(evaluador)**: con `userdel` a medias (bloqueos tomados, home sin borrar) y
  mientras se cargan las reglas.
  - La orden termina con 0. scpserver y su home no existen, y no queda ningún `/etc/*.lock`.
  - Los cambios están aplicados y la reversión, armada.
- **D. Ctrl-Alt-Supr repetido** (fd1). Tras preparar y confirmar, más de 7 pulsaciones en 2 s no reinician el Pi
  (THR-011). La prueba manda 14 SIGINT a PID 1. Un contenedor de control, sin preparar y con `ctrl-alt-del.target`
  enmascarado a mano, sí se reinicia con la misma ráfaga: enmascarar el target no basta.
- **E. Reversión que falla** (fe1 a fe3). Si la reversión automática falla por una causa pasajera, se reintenta sola,
  sin reiniciar. Como mucho **60 s** después de desaparecer la causa, el acceso está recuperado, sin nada pendiente ni
  unidades en `failed`.
  - La causa es que `nft` falla siempre, y dura 30 s desde la primera reversión que falla **(evaluador)**: un único
    reintento inmediato no basta.

### Idempotencia (i01 a i03)

Tras `--preparar` y `--confirmar`, otro `--preparar` termina con 0 y deja la instantánea **idéntica**. Eso incluye las
fechas con nanosegundos de todo lo de arriba, `/etc/shadow` y `/root/respaldos-config`. Por tanto:
- no vuelve a llamar a `passwd -l` sobre una cuenta ya bloqueada (reescribe `/etc/shadow`);
- no reinicia journald (InvocationID);
- no reemplaza la tabla si no cambia; se compara sin handles ni contadores;
- no arma ningún temporizador.

### `deploy/` (d01 a d08)

- `deploy/sshd/`: un fichero con `PermitRootLogin no` y `AllowUsers jalcala`.
- `deploy/journald/`: `[Journal]` `Storage=persistent` y `SystemMaxUse=64M`.
- `deploy/sysctl/`: `kernel.sysrq = 0`.
- `deploy/watchdog/`: `[Manager]` `RuntimeWatchdogSec=15s`.
- `deploy/nftables/`: un fichero con las reglas:
  - `table inet vanaheim` y `chain input` con `type filter hook input priority filter` (o `0`) y `policy drop`;
  - `iif lo accept` y `ct state established,related accept`;
  - ICMP e ICMPv6 (`icmpv6`, `ipv6-icmp` o `58`);
  - `tcp dport 22 accept` y `tcp dport 9471-9476 accept`;
  - `udp dport 5353` con `accept`, siempre con un origen `ip saddr` (la `lan`), nunca sin él (d07, CP-2.1);
  - `tcp dport 22` con `accept` desde `ip6 saddr fe80::/10`. Una regla que acepte el 22 y valga para IPv6 siempre lleva
    ese origen (d08; validado por Jeremi el 2026-12-26, CP-2.1).

  Y la plantilla de `red.conf` (un fichero `red.conf*`), con solo `lan` y `prometheus` en RFC 5737.
- En `preparar/` y `deploy/` se admite además la dirección de protocolo 224.0.0.251, el grupo de mDNS (e07, CP-2.1).

## Decidido en CP-2.1 (Jeremi, 2026-12-26)

Jeremi validó las 68 pruebas tal cual. Las preguntas que no contestó expresamente quedan validadas con la lectura del
evaluador.

1. **Copias de los ficheros de cuentas:** validado. Se exige la copia previa de `/etc/passwd`, `/etc/shadow`,
   `/etc/group`, `/etc/gshadow`, `/etc/subuid` y `/etc/subgid` cuando `userdel` o `passwd -l` los cambian.
2. **«Nunca dentro de un `*.d`»:** validado. Ninguna copia ni temporal en los `*.d` de `/etc` y `/boot`. Una copia en
   `/root/respaldos-config/etc/ssh/sshd_config.d/...` se admite.
3. **«Sin tocar nada» e «idéntico»:** validado. Incluyen:
   - las fechas de los directorios;
   - la de `/etc/shadow`: nada de `passwd -l` sobre una cuenta ya bloqueada;
   - el InvocationID de journald.

   La tabla nft se compara sin handles ni contadores.
4. **Drop-ins byte a byte** con los ficheros de `deploy/`: validado.
5. **`--revertir` también restaura `cortafuegos.nft`:** validado.
6. **Dos ejecuciones sin confirmar:** decidido. La reversión, sea a mano, por el temporizador o al arrancar, vuelve al
   último estado confirmado, el previo a la primera ejecución sin confirmar; nunca al intermedio. Sigue habiendo un
   temporizador como mucho.
   - Una ejecución posterior sin cambios no puede desarmar la reversión.
   - El evaluador fija, con la lectura más segura, que la segunda ejecución con cambios vuelve a contar los 120 s y
     que una sin cambios tampoco la aplaza (o07, q01 a q05).
7. **Sin nada pendiente:** validado. No se prueba `--revertir` sin nada pendiente. De `--confirmar` sin nada
   pendiente se exige el código 0 y no cambiar nada; ninguna palabra.
8. **Precisión del temporizador:** validado. `AccuracyUSec` + `RandomizedDelayUSec` de 30 s como mucho, y la reversión
   entre 110 y 150 s.
9. **Casos de `red.conf` sin probar:** validado: siguen sin probarse `lan` con bits de host, `prometheus` como `/32` y
   `clave=valor` sin espacios.
10. **ssh por IPv6 desde la LAN:** validado: se descarta, porque la `lan` de `red.conf` es IPv4. Cambiado en parte por
    Jeremi el 2026-12-26 (ADR-0003 1.0.3): se acepta desde una dirección de enlace local; desde las demás se descarta.
11. **Líneas vacías de `config.txt`:** validado: no cuentan al comparar el orden, y una línea gestionada que ya estaba
    en la parte global puede quedarse ahí.
12. **Plantilla de `red.conf` en `deploy/nftables/red.conf*`:** validado.
13. **Prometheus en 192.0.2.10:** validado.

Además, Jeremi añadió al contrato:
- **reinicio sin confirmar:** el arranque revierte (S), y tras confirmar un reinicio lo conserva todo (T);
- **sin rastro:** sin nada pendiente, el mecanismo no deja nada en `/etc/systemd`;
- **mDNS:** UDP 5353 solo desde la LAN, unicast y multicast (f02, t02, d07).

## Para mantener

- El oráculo (rutas, códigos, palabras, ficheros de partida, red, plazos) está en `apoyo_t005.py`, con su origen.
- La red de prueba solo usa RFC 5737, 2001:db8::/32 y `fe80::/10`. Nunca direcciones de la casa.
- El nivel 2 necesita `--privileged` por varias razones:
  - systemd como PID 1;
  - espacios de nombres de red y nftables;
  - el montaje que simula `cgroup.controllers` en G;
  - `kernel.sysrq`;
  - los reinicios con `docker restart` (S y T), que vuelven a arrancar systemd como PID 1.
- Los envoltorios de `prueba_t005_fallos.py` guardan el programa anterior con el sufijo `.t005`. `/usr/sbin/nft.real` es
  el nft de verdad de la imagen: no se pisa, y las observaciones lo usan para no pasar por el envoltorio.
- De los fallos a mitad no se prueban: un programa que se cuelga en todos los intentos, también en los de la
  reversión; ni uno que no se deja matar.
- No se prueban la consola (getty y logind, otra tarea), el efecto real del watchdog (hace falta `/dev/watchdog` y
  reiniciar) ni el código 1.

---

# Pruebas de aceptación protegidas de T-007 (HIG-321)

La misma orden de instalar una versión crea además los usuarios y los directorios, instala las unidades de systemd y
las arranca; `--volver` y la vuelta atrás sola reponen las definiciones. Cubren **AC-006** con las unidades y el
sysusers reales y con el instalador real, y la parte de **ADR-0001 1.0.1** (decisión 3) que toca a las unidades.

Las escribió un agente evaluador independiente a partir de la reformulación X1 de T-007 (confirmada por Jeremi el
2026-12-26, plan 0.2.10), ADR-0001, ADR-0002 y los ficheros de T-004, antes de que existiera ninguna implementación.
**El implementador no las edita.** Si un oráculo está mal, lo cambia el responsable en CP-2.1.

## Cómo se ejecutan

Desde la raíz del repositorio, con Python 3.11 o posterior:

```sh
python tests/aceptacion/US-001/ejecutar_t007.py -v
```

Los ficheros se llaman `prueba_t007_*.py`, no `test_*.py`, para que `ejecutar_t004.py` no los recoja. `apoyo_t007.py`
tiene el oráculo, la fabricación de paquetes y los escenarios. Reutiliza, sin cambiarlos, `apoyo_t001.py`,
`apoyo_t003.py` y `apoyo_t004.py`. Las variables son las de T-001; `VANAHEIM_SIN_DOCKER=1` deja solo lo estático.

| Nivel | Fichero | Necesita |
|---|---|---|
| 1, estático | `prueba_t007_estatica.py` | Nada |
| 2, ejecutable | `prueba_t007_docker.py` | Docker con cgroup v2, el controlador `memory` y contenedores privilegiados; la primera vez, red |
| 2, la orden muere a mitad | `prueba_t007_corte.py` | Lo mismo |
| 2, lo que no puso el instalador | `prueba_t007_ajenas.py` | Lo mismo |
| 2, los permisos de `/run/vanaheim` | `prueba_t007_permisos.py` | Lo mismo; compila además `vanaheimd` |

- **Paquetes:** llevan el `deploy/` real del repositorio y **binarios falsos**, porque los servicios todavía no
  existen. Cada binario falso se queda en marcha y anota, desde dentro de su unidad real, su versión y si puede listar
  el `.ssh` de acciones y crear ficheros en `/run/vanaheim`. El de `vanaheimd` abre además `estado.sock`, como pide T-081. Las unidades `vanaheim-t007-*` cubren los casos que los
  cinco servicios no cubren. Su texto es el de `vanaheim-gna.service` con otro `ExecStart`.
- **Contenedores:** cada escenario tiene el suyo (la imagen de T-003, systemd 252 como PID 1), hasta ocho a la vez. La
  suite tarda unos tres minutos con las imágenes ya construidas.
- **Cortes:** se manda SIGKILL al instalador en un punto que se reconoce desde fuera. Con «corriente», después cae todo
  (`docker restart -t 0`) y arranca con el mismo disco y `/run` vacío. Los puntos:

| Punto | Cuándo se corta |
|---|---|
| `temporal` | Acaba de aparecer algo nuevo en `/opt/vanaheim`, como la versión a medio extraer |
| `directorio` | Está `/opt/vanaheim/<versión>` y `actual` todavía no apunta ahí |
| `enlaces` | `actual` acaba de cambiar |
| `arranque` | El instalador va a arrancar o reiniciar la primera unidad, que no llega a hacerlo |
| `salud` | `vanaheimd` acaba de arrancar con el binario nuevo |
| `vuelta` | Volvía sola a N y `actual` acaba de cambiar |
| `rearranque` | Volvía sola a N, `actual` ya es N y va a rearrancar las unidades, que no llegan a hacerlo |
| `rearrancado` | Lo mismo, justo después de que `systemctl` las rearranque |

- **Sin ganchos:** la falta de `memory` se simula tapando `/sys/fs/cgroup/cgroup.controllers` con otro fichero. Que vor
  no quede en el 470, con un grupo ajeno que ya tiene el GID 470: `systemd-sysusers` termina con 0 y le da otro UID.
- **N y N+1** (1.1.0 y 1.2.0), qué cambia:

| Unidad | De N a N+1 | Cómo la dejó Jeremi en N |
|---|---|---|
| `vanaheimd` | otro binario | en marcha, con un drop-in local |
| `vanaheim-acciones` | nada | en marcha |
| `vanaheim-energia` | otra definición, el mismo binario | en marcha |
| `urd` | nueva (en N viene la unidad sin su binario) | — |
| `vanaheim-gna` | ya no viene | en marcha |
| `vanaheim-t007-parada` | otro binario y otra definición | parada, habilitada |
| `vanaheim-t007-apagada` | otro binario y otra definición | parada, deshabilitada |
| `vanaheim-t007-suelta` (con argumentos) | otro binario | en marcha, deshabilitada |
| `vanaheim-t007-fuera` | viene la unidad, no su binario | en marcha, deshabilitada |
| `vanaheim-t007-retirada` | ya no viene | parada, habilitada |

  Además, el drop-in de `user-470.slice` pasa de 35M a 40M, y el sysusers.d y el tmpfiles.d añaden un usuario y un
  directorio.

## Pruebas

- **A, primera instalación** (AC-006): instala, habilita y arranca (a01); solo lo que trae su binario (a02); **AC-006**:
  cada servicio con su usuario y sin capacidades (a03), solo energía en `vanaheim-gpio` (a04), solo acciones lee
  `/var/lib/vanaheim-acciones/.ssh` (a05); cuentas (a06), directorios y `/run/vanaheim` (a07), límites de memoria en el
  cgroup y en `user-470.slice` (a08), nada de Jeremi cambia (a09), la misma versión no cambia nada (a10), y todo vuelve
  tras reiniciar el Pi (a11).
- **B, actualizar:** b01 a b12. **`--volver`:** b13 a b17. **C, solo cambia una definición:** c01 y c02.
- **S, vuelta atrás sola:** un binario que muere al segundo (s11 a s15), una unidad nueva que muere (s21 a s24) y una
  definición que hace morir al mismo binario (s31 a s34).
- **P, primera instalación que falla:** p01 a p04.
- **Z, paquete sin unidades instalables**, la primera versión que las trae y `--volver`: z01 a z04.
- **M, unidades enmascaradas:** m01 y m02. **G, señales a mitad:** g01. **F, sysusers o tmpfiles fallan:** f01 a f03.
- **E, código 8:** sin `memory` (e01, e02), sin jalcala (e03), primero la firma (e04), vor con otro UID (e05), el 470
  de otra cuenta (e06), vor que no queda en el 470 (e07).
- **La orden muere a mitad:** la primera instalación (h11 a h52), N -> N+1 (j11 a j71), otra orden después (k11 a k31),
  una versión que no queda sana (l11 a l62), N otra vez (r11 a r51) y `--volver` (v11 a v22).
- **Lo que no puso el instalador:** unidades a mano con el nombre de una del paquete (o11 a o31), un
  drop-in a mano que crea una dependencia (o41, o42) y rutas ocupadas (q11 a q22).
- **Estáticas:** el código llama a `systemd-sysusers` y `systemd-tmpfiles` (k01), no borra cuentas (k02)
  y usa rutas absolutas (k03); `deploy/` es el que supone la suite (d01) y los paquetes cambian lo que
  dice la tabla (d02).

### Los permisos de `/run/vanaheim` después de cada orden

Ampliación del 2026-12-29, tras el incidente de ese día: al actualizar el Pi de 0.2.1 a 0.2.2, `vanaheimd` se quedó sin
poder quitar su socket anterior (`Permission denied`) y ningún cliente pudo conectar. Esta suite solo miraba el
directorio tras la primera instalación (a07) y tras reiniciar (a11). El oráculo es el punto 2 del ADR-0002; las pruebas
se escribieron antes que el arreglo. Jeremi validó las pruebas y las ocho decisiones el 2026-12-29 (CP-2.1).

- **T, binarios falsos:** tras instalar y repetir (t01), actualizar y repetir (t02), `--volver` (t03), la vuelta atrás
  sola (t04) y `systemd-tmpfiles --create` por su cuenta (t05), cada servidor crea y borra ficheros en `/run/vanaheim`,
  nadie más puede, y el directorio sigue siendo de root y con el bit sticky.
- **X, `vanaheimd` de verdad:** un cliente como `vor` y otro como `jalcala` conectan a `estado.sock` y reciben el estado
  después de actualizar desde una versión como la del Pi (x01), de actualizar otra vez (x02), de `systemd-tmpfiles
  --create` y un reinicio del servicio (x03) y de `--volver` (x04). Volver a la versión del Pi se rechaza (x05, T-081).

Decisiones:

1. **Se prueba lo que cada cuenta puede hacer:** el arreglo puede ser cualquiera que cumpla. Del directorio solo se
   miran el dueño y el bit sticky, no el grupo, los demás bits ni la ACL. Cada servidor actúa desde dentro de su unidad
   en marcha, y «nadie más» son todas las cuentas de `/etc/passwd` menos root **(evaluador)**.
2. **La vuelta atrás sola (código 6) también cuenta** (t04), porque su contrato ya dice que todo queda como antes de la
   orden **(evaluador)**.
3. **Un servicio que no se reinicia conserva su socket:** un fichero de `acciones`, que no cambia entre N y N+1, sigue
   ahí después de cada orden. No vale vaciar ni volver a crear el directorio **(evaluador)**.
4. **Quién contesta en `estado.sock`** se sabe por `SO_PEERCRED`: tiene que ser el proceso principal de `vanaheimd`,
   distinto del de antes y con el binario de la versión nueva. Que exista el fichero o que la unidad esté en `active` no
   se da por prueba **(evaluador)**.
5. **Plazo para conectar:** 5 s desde que termina la orden **(evaluador)**. No distingue si `vanaheimd` abrió el socket al
   primer intento o en un reintento: hoy lo reintenta cada 5 s, y su contrato admite hasta 15 (T-012).
6. **Partir del Pi de hoy** (x01): la versión de partida lleva el tmpfiles.d de la 0.2.2, copiado en `apoyo_t007.py`, y el
   directorio ya sin escritura. Instalar la versión arreglada tiene que bastar, sin nada a mano **(evaluador)**.
7. **`systemd-tmpfiles --create` se lanza sin argumentos,** así que aplica el tmpfiles.d que dejó instalado la orden
   **(evaluador)**.
8. **Sin fijar, y sin prueba:** qué pasa al volver con `--volver` a una versión que lleva el tmpfiles.d antiguo (la 0.2.1
   o la 0.2.2). Los paquetes ya publicados no se pueden cambiar, y si el arreglo está solo en el tmpfiles.d, esa vuelta
   repite el incidente con código 0 (medido el 2026-12-29). Evitarlo obligaría a que el instalador compruebe o reponga
   los permisos al volver. Jeremi lo aceptó el 2026-12-29: el arreglo a mano está en `docs/05-deployment/release.md`.
   **Cambiado por T-081** (Jeremi, 2027-01-01): esa vuelta da código 6 y se queda la versión que había (x05).

Si un paso deja el directorio sin escritura, la prueba lo anota y repone la máscara antes del siguiente, para que cada
fallo sea de su orden. Cuando todo cumple no repone nada.

## Contrato de T-007

Esto, con X1 y la sección T-003, es lo único que necesita leer quien implementa. Lo marcado **(evaluador)** es una
lectura del evaluador donde X1 no llega. Jeremi las validó todas en CP-2.1 (2026-12-26), salvo la del corte de
corriente, que cambió (ver «La orden muere a mitad»).

La interfaz no cambia. Todo lo de T-003 sigue valiendo: verificación, enlaces, retención, plazos, salud y códigos 0 a 7.

### Qué es una unidad del paquete

- Un `deploy/systemd/*.service` cuyo programa de `ExecStart` es `/opt/vanaheim/actual/bin/<binario>`, con o sin
  argumentos, y cuyo `bin/<binario>` viene en el paquete. Las demás no se instalan (a02, b07).
- El drop-in `user-470.slice.d/50-vanaheim-vor.conf` se instala con ellas y sigue las mismas reglas al actualizar y al
  volver.
- **Un paquete sin ninguna unidad así se instala como en T-003:** sin comprobaciones de código 8 y sin crear cuentas ni
  directorios (z01) **(evaluador)**. Así son hoy todas las versiones y los paquetes de T-003.
- **Solo se gestionan las unidades del paquete.** Las que no vienen en ninguno (las instaladas a mano y
  `vanaheim-cortafuegos.service`, de `--preparar`) no se quitan nunca, aunque se llamen `vanaheim-*`. A las instaladas a
  mano se les sigue aplicando el reinicio de T-003 **(evaluador)**.

### Código 8, antes de tocar nada

Solo si el paquete trae alguna unidad instalable. La salida dice la palabra de la tabla **(evaluador)**.

| Causa | Palabra |
|---|---|
| Falta `memory` en `/sys/fs/cgroup/cgroup.controllers` | `memory` |
| No existe jalcala | `jalcala` |
| vor existe con un UID distinto de 470, o el 470 es de otra cuenta | `470` |

- No cambia nada: `/opt/vanaheim`, `/etc/vanaheim`, los directorios de unidades, de sysusers.d y de tmpfiles.d, las
  cuentas, los datos y el `InvocationID` de las unidades, con las fechas incluidas (e01 a e06).
- Va después de la verificación: con la firma mal y sin jalcala, código 3 (e04) **(evaluador)**.
- **vor no queda en el 470 tras `systemd-sysusers`:** también código 8 con `470`. No se instala ninguna unidad, y la
  versión y los enlaces quedan como antes. Las cuentas creadas se quedan, porque nunca se borran (e07)
  **(evaluador)**. El siguiente intento fallará por «vor con otro UID» hasta que Jeremi lo arregle a mano, así que
  conviene que el mensaje lo diga.
- `--volver` no comprueba nada de esto; ninguna prueba lo fija.

### Cuentas y directorios

- Salen del sysusers.d y del tmpfiles.d **del paquete**, también al actualizar (b09).
- El tmpfiles.d queda instalado: tras un reinicio, `/run/vanaheim` vuelve a existir con sus permisos y los servicios
  arrancan (a11) **(evaluador)**. Dónde queda es libre.
- **Si `systemd-sysusers` o `systemd-tmpfiles` fallan** (código de salida distinto de 0): código 1, y la salida nombra
  `sysusers` o `tmpfiles`. Unidades, enlaces y versiones quedan como antes, sin reiniciar ningún servicio, y el fichero
  que falló no queda instalado en `/etc` ni en `/usr/lib`. Las cuentas o los directorios que se llegaran a crear se
  quedan (f01, f02). Después se puede instalar una versión buena (f03) **(evaluador)**.

### Unidades al instalar, actualizar y volver

- **Dónde quedan los ficheros es libre.** Las pruebas leen el `FragmentPath` que carga systemd y exigen que sea, byte a
  byte, la unidad del paquete, con `NeedDaemonReload=no` **(evaluador)**.
- **Nueva** es la que está en la versión a la que se va y no en la que se deja, también con `--volver` (b15, z04). Se
  habilita y se arranca. Una que Jeremi paró y que desapareció entre medias cuenta como nueva si vuelve con
  `--volver`: no se guarda memoria de eso. Ninguna prueba lo fija **(evaluador)**.
- **Que ya estaba:**
  - activa, y cambia su binario o su definición: se reinicia, también si está deshabilitada (b02, b03);
  - activa, y no cambia nada: el mismo proceso y el mismo `InvocationID` (b04);
  - parada: no arranca ni un momento, pero recibe la definición nueva (b06) **(evaluador)**;
  - habilitada o deshabilitada, sigue como estaba (b06, b16).
- **Que ya no viene:** queda parada, sin fichero ni enlaces (`LoadState=not-found`). Vale también para la que viene sin
  su binario (b07).
- **Enmascarada por Jeremi** (enlace a `/dev/null`): sigue enmascarada y parada, sea de las que ya estaban o nueva. No
  hace fallar la orden ni cuenta para la salud (m01, m02) **(evaluador)**.
- **Salud:** la regla de T-003 para las reiniciadas y también para las nuevas (s21 a s24). Para `vanaheimd`, además, la
  de T-081.
- **La misma versión** no vuelve a habilitar, arrancar ni escribir nada (a10, b11).

### Vuelta atrás sola (código 6)

- Cada unidad queda como antes de la orden: su definición, habilitada o no, en marcha o parada. También las que N+1
  quitaba (s13, s23, s33). Las que no cambiaban no se reinician y las paradas no arrancan ni un momento (s14, s24, s34).
- En la primera instalación no queda ningún fichero de unidad, enlace ni drop-in del paquete, ni la versión (p01, p02).
  Después se puede instalar una versión sana (p04).
- **Si tras `--volver` algo no queda sano**, sigue valiendo lo decidido en T-003: código 6 sin deshacer la vuelta. No se
  prueba aquí **(evaluador)**. Si la que falla es `vanaheimd`, la vuelta se deshace: ver T-081.

### Lo que no se toca nunca

- Los usuarios y los grupos no se borran, tampoco los que añadió la versión que falla (b17, s15, p03).
- Los datos de `/var/lib/*`, `/etc/vanaheim` y los drop-ins locales (`<unidad>.d/`), también el de una unidad que se
  quita y el de `user-470.slice.d/` (a09, b10, b17, s15, p03, z03).

### Lo que no puso el instalador

Ampliación del 2026-12-26, tras la segunda revisión. Lo marcado **(evaluador)** es la concreción del
evaluador, que Jeremi validó entera ese mismo día (CP-2.1).

- **Una unidad instalada a mano** en `/etc/systemd/system`, que se llama como una del paquete y cuyo `ExecStart` no usa
  `/opt/vanaheim`, es de Jeremi. Ni al instalar ni con `--volver` se reinicia, se quita, cambia su fichero ni cambia si
  está habilitada, y no cuenta para la salud, aunque sea una `Type=oneshot` que nunca llega a `running` (o11, o21, o23)
  **(evaluador)**.
- **Si esa unidad está justo donde el instalador dejaría la suya**, vale el punto siguiente: código 1. Si el instalador
  usa otro directorio de menos prioridad, la de Jeremi tapa la del paquete: la orden instala lo demás y termina con 0
  (o12, o22) **(evaluador)**.
- **Las unidades del paquete que no se instalan** (sin su binario, o de fuera de `/opt/vanaheim`) no ocupan ninguna
  ruta: con una a mano que se llame igual, código 0 (o31) **(evaluador)**.
- **Ruta ocupada:** código 1 si un fichero que no puso el instalador está donde iría uno del paquete, sea una unidad
  (q11, q21) o el drop-in de `user-470.slice` (q12), o si la unidad del paquete taparía a otra instalada a mano en
  `/usr/lib/systemd/system` (q13, q21). La salida nombra el fichero con su ruta y, si hay varios, todos (q15). No
  cambia nada, igual que con el código 8: ni ficheros, ni enlaces, ni cuentas, ni servicios, y el fichero sigue
  intacto. Quitado el fichero, la misma orden instala (q14, q22) **(evaluador)**.
- **Un drop-in a mano que crea una dependencia:** una unidad que no cambia entre N y N+1 tiene un `Requires=` hacia
  otra que N+1 ya no trae, y systemd la para cuando el instalador retira la otra. Si N+1 no queda sana, código 6 y todo
  como en N, también esa unidad en marcha, sin que haya habido ningún corte. El drop-in no se toca (o41, o42)
  **(evaluador)**.
- **Sin fijar, y sin prueba:** un fichero ajeno idéntico al del paquete; qué pasa con esa dependencia si N+1 queda
  sana; el orden entre este código 1 y el 8; una unidad del paquete ya instalada que Jeremi editó a mano; y un fichero
  ajeno donde irían el sysusers.d o el tmpfiles.d.

### Una orden interrumpida

- SIGHUP (se corta la sesión ssh), SIGTERM y SIGINT, desde que la versión nueva está en `/opt/vanaheim`, no la
  interrumpen: termina el trabajo entero, unidades incluidas (g01) **(evaluador)**.
- SIGKILL o un corte de corriente: ver el apartado siguiente.

### La orden muere a mitad (SIGKILL o corte de corriente)

Decidido por Jeremi en CP-2.1 (2026-12-26). Lo marcado **(evaluador)** es la concreción del evaluador, que
Jeremi validó entera ese mismo día (CP-2.1). Lo añadido después, tras la segunda revisión, también
lo validó el 2026-12-26 (CP-2.1), incluido ordenar N tras un corte.

- **Marca:** el instalador deja una marca persistente antes de empezar a cambiar cosas y la quita al terminar, bien o
  tras una vuelta atrás completa. Dónde está y qué formato tiene es libre, con dos límites que salen de lo demás:
  sobrevive a un reinicio (no vale `/run`) y, si estuviera en `/opt/vanaheim`, al terminar la orden ya no está ahí.
- **Repetir la misma orden** no puede contestar «ya es la actual»: completa lo que falte. Si termina con 0, el estado es
  el de una instalación sin interrumpir: enlaces, retención, ningún temporal, definiciones,
  unidades nuevas habilitadas y en marcha, las que cambian corriendo ya con lo nuevo, las retiradas quitadas, el drop-in
  de `user-470.slice`, cuentas, directorios y datos (h11 a h51, j11 a j61).
- **El último estado completo** es el de antes de la orden cortada, aunque los enlaces ya hubieran cambiado. De él sale
  `anterior` = N, no N+1 (j21, j31, j41) **(evaluador)**.
- **Lo que decidió Jeremi se respeta** también al repetir: lo parado no arranca, lo deshabilitado sigue así y lo que
  estaba en marcha sigue en marcha (j12 a j42). El instalador puede apuntarlo antes de cambiar nada, así que se exige
  **(evaluador)**.
- **Tras un corte de corriente** es el arranque del Pi el que decide qué se pone en marcha: una unidad parada pero
  habilitada arranca, y una en marcha pero deshabilitada no. De esas dos no se exige si acaban en marcha; sí su
  definición y si están habilitadas (j52, j62) **(evaluador)**.
- **Completa y repetida** no cambia nada, como siempre (h12 a h52, j13 a j63).
- **Si al repetirla la versión no queda sana:** código 6 y vuelta atrás al último estado completo, N, con cada unidad
  como estaba, también las que ya se habían quitado (l11); tras dos cortes seguidos (l21) y si el corte llegó durante la
  propia vuelta atrás (l31). En la primera instalación no queda nada (l41). Un corte durante la salud tampoco la da por
  buena: al repetir la orden se comprueba (l51). Y si ya volvía a N pero no llegó a rearrancar los servicios, tampoco se
  quedan parados ni corriendo N+1 (l61). Después, instalar N otra vez no cambia nada (l12, l22, l32, l52, l62)
  **(evaluador)**.
- **Ordenar N, la última versión completa,** en vez de repetir N+1: se acepta sin `--forzar-version`, aunque `actual`
  sea ya N+1, y no puede contestar «ya es la actual» mientras falte algo. Al terminar con 0 todo queda como en N: lo
  que corría, en marcha con el binario y la definición de N, lo parado, parado, y en `/opt/vanaheim` solo N. Vale si el
  corte llegó durante la vuelta atrás sola, justo antes o justo después de rearrancar los servicios (r11, r21), y
  durante la salud (r31; ahí las unidades que N+1 quitaba pueden volver como nuevas, como en k21). Repetida, no cambia
  nada (r12, r22, r32) **(evaluador)**.
- **Si al ordenar N no queda sana:** código 6 con `salud` (r41). Cómo queda lo demás no se fija **(evaluador)**.
- **Un corte al extraer N+1,** con restos en `/opt/vanaheim` y nada más cambiado, y se ordena N: código 0, no queda
  ningún temporal y los servicios no se tocan (r51) **(evaluador)**.
- **Lo que Jeremi para entre el corte y la repetición** no vuelve a arrancar si es una unidad que no cambia entre N y
  N+1: el instalador no la para nunca, así que la paró él (j71). Solo vale para la orden que recoge un corte. De una
  unidad que sí cambia no se puede saber, y no se fija **(evaluador)**.
- **Otra versión superior** en vez de repetir: se instala y queda completa. `anterior` puede ser N o N+1, porque vale
  tanto partir del último estado completo como completar antes N+1; `--volver` tiene que funcionar desde ahí (k11, k12)
  **(evaluador)**.
- **`--volver` tras cortar N -> N+1** con los enlaces ya cambiados: código 0 y el último estado completo, N. Las
  unidades que N+1 quitaba pueden volver como estaban o como nuevas, igual que en un `--volver` normal, y `anterior` es
  libre (k21). Tras cortar la primera instalación no hay a dónde volver: código 7, y repetir la instalación la completa
  (k31) **(evaluador)**.
- **Un corte durante `--volver`:** repetir `--volver` termina de volver a N; no salta otra vez a N+1 (v11, v21). Cuando
  ha terminado, el siguiente es otra orden y va a N+1 (v12, v22) **(evaluador)**.
- **Sin fijar, y sin prueba:**
  - `--volver` tras un corte anterior al cambio de enlaces: vale N o la versión de `anterior`;
  - ordenar una versión inferior a N tras cortar N -> N+1;
  - instalar otra versión tras cortar un `--volver`;
  - repetir una orden cortada con una versión que ya era la de `anterior` y que no queda sana;
  - la marca si `--volver` termina con 6;
  - si se reinicia de más una unidad que no cambiaba.

## Relación con las suites anteriores

- **T-003 sigue valiendo tal cual.** Sus paquetes traen un `.service` sin `ExecStart` y su contenedor no tiene jalcala:
  por eso el código 8 depende de que haya unidades instalables. Sus unidades falsas no vienen en el paquete, así que no
  se quitan ni se arrancan.
- El texto de T-003 «no se arranca ninguna inactiva: arrancar es T-007» queda matizado: las nuevas sí se arrancan,
  también con `--volver`. Y «se reinician cuando el binario difiere» pasa a «cuando difiere el binario o la definición».
- **T-004:** con la ACL de su tmpfiles.d, `stat` enseña `/run/vanaheim` como 1775, no 1755: los bits del grupo son la
  máscara de la ACL. No cambia quién puede escribir (a07).
- **La orden cortada:** T-003 solo cubría las señales que se pueden atender. Lo de «La orden muere a mitad» vale para la
  orden entera, también para un paquete sin unidades, aunque de eso no hay prueba propia **(evaluador)**. «En
  `/opt/vanaheim` solo hay versiones, `actual` y `anterior`» y la retención de dos versiones se exigen al terminar una
  orden, no después de un corte: ahí pueden quedar temporales o una tercera versión, y la orden siguiente los limpia.
  «La misma versión que `actual`: código 0 sin cambiar nada» supone que esa versión quedó completa.

## Para mantener

- Un fichero nuevo en `deploy/systemd/` hace fallar d01 a propósito: hay que decidir cómo lo cubre esta suite.
- El límite de memoria depende del Docker de la máquina. Si no da el controlador `memory`, la suite falla con
  «entorno», no con un acierto falso.
- Los cortes suponen que el instalador arranca las unidades con `/usr/bin/systemctl` y que `actual` cambia con un
  `rename`. Si una orden termina sin que se la pudiera cortar, la prueba lo dice.
- `docker restart` conserva lo que el núcleo aún no había escrito en el disco: que la marca y los ficheros se
  sincronicen (`fsync`) antes de seguir no se puede probar así, y hay que mirarlo en la revisión.
- No se prueban: el Pi real ni una VM aarch64 (aplazado en el plan 0.2.10), los servicios de verdad, el acceso real a
  `/dev/gpiochip0` y `/dev/urd` (solo el grupo del proceso), las unidades que no son `.service`, un cambio de
  `[Install]` entre versiones, ni que la vuelta atrás reponga el tmpfiles.d de la versión anterior.

---

# Pruebas de aceptación protegidas de T-081 (HIG-369)

El 2026-12-29 el instalador dio por buena una versión cuyo `vanaheimd` no podía abrir `/run/vanaheim/estado.sock`: devolvió
0 y Vör se quedó sin datos. Desde T-081, `vanaheimd` solo queda sano si además contesta en su socket. Cubren **AC-002** y
**AC-003** en lo que toca a la salud.

Las escribió un agente evaluador independiente a partir de la X1 de T-081 (siete reglas, confirmada por Jeremi el
2027-01-01), antes de que existiera ninguna implementación. **El implementador no las edita.** Si un oráculo está mal, lo
cambia el responsable en CP-2.1.

## Cómo se ejecutan

Desde la raíz del repositorio, con Python 3.11 o posterior:

```sh
python tests/aceptacion/US-001/ejecutar_t081.py -v
```

Tarda un minuto más lo que tarde en compilar: cada clase espera sus 30 s en su propio contenedor, y corren a la vez.
Necesita lo mismo que T-007 y reutiliza `apoyo_t007.py`. x05, con `vanaheimd` de verdad, está en la suite de T-007
(`prueba_t007_permisos.py`), que ya lo compila.

## Las siete reglas y sus pruebas

| Regla (X1) | Pruebas |
|---|---|
| 1. Si `vanaheimd` se instala o se reinicia, solo queda sano si además su socket contesta y lo sirve el proceso nuevo, dentro de los mismos 30 s | a01 (primera instalación), b01 y b03 (fichero abandonado, los 30 s), c01 (lo sirve otro proceso), d01 (abrirlo tarde vale), e01 (lo abrió uno que ya murió), f01 (al recoger una orden cortada) |
| 2. No se comprueba si hay datos | Todas: el `vanaheimd` falso cierra sin enviar nada, y el de verdad (x01 a x05) corre sin red |
| 3. Si no contesta, versión anterior, código 6 y el mensaje nombra el socket | a01, b01, b02, e01, f01 |
| 4. La versión recuperada se comprueba igual; si tampoco, el mensaje lo dice y no se retrocede más | c01, c02 |
| 5. `--volver` sigue la misma regla: se queda la que había | v01, v02, x05 |
| 6. Los 5 s no cuentan lo que tarde systemd en responder | g01, g02, g03 |
| 7. Los demás servicios, como hasta ahora; y si `vanaheimd` no se reinicia, tampoco se mira | d02, w01 |

El `vanaheimd` falso (`SERVIDOR_ESTADO`, en `apoyo_t007.py`) hace lo que el de verdad: quita el socket abandonado, no toca
el que contesta, reintenta, no borra el suyo al morir y cierra a root sin decirle nada.

**Regla 6, sin cargar la máquina:** un `/usr/bin/systemctl` interpuesto retrasa lecturas de estado. En g01 la lectura se toma
con energía viva y se entrega 5,5 s después, con energía ya muerta. En g02 la primera lectura no se toma hasta que energía ha
muerto y ha vuelto a arrancar. En g03 todas tardan 2 s y energía está sana.

## Contrato de T-081

Las palabras se buscan como en T-003, sin distinguir mayúsculas ni acentos.

| Cuándo | Código | Palabras |
|---|---|---|
| El socket de `vanaheimd` no contesta, o contesta otro proceso | 6 | `salud` y `estado.sock` |
| Además, la versión recuperada no queda sana | 6 | también `tampoco`; y `estado.sock` si es por el socket |

Decisiones del evaluador donde X1 no llega, **validadas por Jeremi el 2027-01-01 (CP-2.1)**:

1. **Quién sirve el socket** es el pid que da `SO_PEERCRED` al conectar, y tiene que ser el `MainPID` de
   `vanaheimd.service`. No basta que sea del usuario `vanaheim` (c01). Con poder conectar sobra: no se envía ni se espera
   nada.
2. **El proceso que cuenta es el que está en marcha** al darlo por sano. Que otro anterior, también de la versión nueva,
   llegara a abrir el socket no vale (e01).
3. **Los mismos 30 s:** ni un plazo propio para el socket, que empiece tras los 5 s de estabilidad, ni uno más corto. Se
   mide cuánto vive un `vanaheimd` que no lo abre: entre 28 y 34 s (b03).
4. **`tampoco` se reserva** para cuando la versión recuperada no queda sana: si queda sana, el mensaje no lo dice (b01, v01).
5. **`--volver` rechazado** deja todo como antes de la orden, igual que la vuelta atrás sola: enlaces, versiones,
   definiciones y unidades en marcha, también las que la otra versión no trae. Repetir la versión actual no cambia nada
   (v02).
6. **`--volver` cuando falla otro servicio,** con `vanaheimd` sano: sigue la decisión de T-003 (Jeremi, 2026-12-26), código 6
   sin deshacer la vuelta (w01). Así, `--volver` se comporta distinto según qué servicio falle. La regla 5 solo habla del
   socket, y la 7 deja a los demás como estaban.
7. **Un `vanaheimd` que muere al volver** tampoco abre su socket: se queda la que había. Sin prueba.
8. **Los 5 s van** desde que llega la primera lectura buena hasta que se pide la última. Contar desde que se pide la primera
   también falla: puede haberse tomado mucho después (g02). Una sola lectura lenta no hace rechazar una versión sana (g03).
9. **Al recoger una orden cortada,** si se ordena N y N no abre el socket: código 6 con las mismas palabras (f01). Cómo queda
   lo demás no se fija, igual que en r41.
10. **Volver a la 0.2.1 o a la 0.2.2** desde una versión con el tmpfiles.d arreglado se rechaza, y la que se queda recupera
    los permisos de `/run/vanaheim` y sirve el estado (x05). Sustituye a la decisión 8 de «Los permisos de `/run/vanaheim`».

**Sin fijar, y sin prueba:** un socket servido por un proceso hijo de `vanaheimd`; uno que se abre en los últimos segundos
del plazo; que la vuelta atrás no mire el socket si no reinicia `vanaheimd`; y cómo queda todo si tras rechazar `--volver` la
versión que había tampoco queda sana, más allá de la regla 4.

## Para mantener

- g01 a g03 suponen que el estado se lee con `/usr/bin/systemctl`, como los cortes de T-007. Si no se puede retrasar
  ninguna lectura, fallan con «entorno».
- b03 deja 4 s de margen por arriba. Un plazo aparte tras los 5 s de estabilidad pasa de 35, así que no se puede subir más.
