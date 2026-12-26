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
