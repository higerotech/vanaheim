# AGENTS.md: reglas para agentes en Vanaheim

Este repositorio sigue el AI-DLC de Higerotech. Las reglas valen para cualquier agente de IA que escriba código,
pruebas o documentación aquí, y para las personas que lo supervisan. Responsable humano: Jeremi Alcalá.

## Antes de tocar nada

- Cada cambio pertenece a una tarea del plan de construcción (`docs/02-design/plan-construccion.yaml`), con su issue
  de Linear. Sin tarea con contrato, no se empieza.
- La fuente de verdad de los requisitos es `docs/01-requirements/vanaheim.yaml`. Los PRD y la RTM se regeneran con
  `python tools/prd.py`; no se editan a mano las secciones generadas.
- El diseño vive en `docs/02-design/` (arquitectura, threat model y ADR). Si el código se aparta de un ADR, primero se
  corrige el ADR.

## Alcance cerrado

- Cada tarea solo toca los ficheros de su `alcance_permitido`. Lo que quede fuera va a otra tarea, aunque parezca
  una mejora.
- `.github/**`, `AGENTS.md` y la infraestructura solo se tocan en tareas de carril Rojo que los incluyan.

## Pruebas protegidas

- Las pruebas de aceptación de `tests/aceptacion/` son protegidas: las escribe una fuente distinta de quien
  implementa (una persona o un agente evaluador independiente) y las valida Jeremi en CP-2.1.
- Quien implementa no toca, no borra, no salta y no debilita esas pruebas. Si una prueba parece equivocada, se dice
  en el PR. La corrige el evaluador, con un commit `test(...)` propio, y Jeremi valida el cambio en CP-2.1 antes de
  fusionar. Ese commit lo dice en su cuerpo («Cambio del evaluador independiente»).
- "Terminado" solo cuenta con evidencia ejecutada después del último commit.

## Commits y PR

- Conventional Commits, una intención por commit, en español y sin acentos (`feat(deploy): ...`).
- Trailers obligatorios:
  - `Refs: HIG-NNN` en todos los commits;
  - `Spec: docs/01-requirements/vanaheim.md#AC-NNN` cuando hay lógica de negocio;
  - `Assisted-by: <herramienta>:<modelo>` cuando la IA escribió o reescribió lógica sustancial, y
    `Co-Authored-By` para la herramienta que lo hizo.
- Un PR por tarea contra `develop`. Lo fusiona una persona. Carril Rojo: dos revisiones y plan de vuelta atrás en el
  PR. La issue de Linear pasa a In Review al fusionar, no a Done.

## Datos reales de la casa: nunca en el repo

El repositorio es público.

- Nunca direcciones de la red real: ninguna dirección privada (nada que empiece por `192.168.`, ni de los rangos
  10/8 y 172.16/12) ni la IP pública de la casa. Los ejemplos usan direcciones de documentación (RFC 5737:
  `192.0.2.0/24`, `198.51.100.0/24`, `203.0.113.0/24`).
- Nunca MAC, SSID, teléfonos, números de serie (tampoco el número de serie del Mega del tanque), tokens ni
  contraseñas.
- Los secretos no se imprimen: ni en el código, ni en los logs, ni en la salida de un comando.

## Código

- Todo en Rust, en el workspace de Cargo de la raíz. El crate `dominio` es puro: sin E/S, sin `unsafe` y sin
  dependencias de E/S (tokio, red, SQLite, GPIO, serie). La E/S vive en los adaptadores del borde.
- Sin `unsafe` en ningún crate (`unsafe_code = "forbid"` en el workspace). Los lints del workspace solo se aplican
  a un crate que declare `[lints] workspace = true` en su `Cargo.toml`: todo crate nuevo lo declara.
- `crates/dominio/clippy.toml` hace que clippy rechace en `dominio` las entradas habituales de E/S de `std` (una
  lista, no todas): si hace falta otra, se añade ahí.
- Sin supresiones de lint ni de seguridad sin justificar: cada `#[allow]` o `#[expect]` lleva `reason = "..."`.
- Una dependencia nueva se comprueba en crates.io (existencia, licencia y avisos) y pasa `cargo deny`. Las
  dependencias solo pueden tener licencias permisivas (`deny.toml`).

## Comandos de verificación

Antes de pedir revisión, todo esto en verde:

```sh
cargo fmt --all --check
cargo clippy --workspace --all-targets --locked -- -D warnings
cargo test --workspace --locked
cargo deny --locked check
cargo audit --deny warnings
python tests/aceptacion/US-001/ejecutar_t001.py -v
python tests/aceptacion/US-001/ejecutar_t004.py -v
```

Las pruebas de aceptación necesitan Docker. Con `VANAHEIM_SIN_DOCKER=1` se ejecuta solo su nivel estático.

La toolchain es la del CI: `rustup toolchain install 1.100.1 --component rustfmt,clippy` y `RUSTUP_TOOLCHAIN=1.100.1`.
cargo-deny 0.22.3 y cargo-audit 0.23.0 se instalan desde sus binarios oficiales, con la suma que fija
`.github/workflows/ci.yml`. La imagen `rust:1-bookworm` no trae rustfmt, clippy, cargo-deny ni cargo-audit, y su
versión no es la fijada.
