# ADR-0001: Placement en el edge (el Pi) y despliegue manual de artefactos firmados

* **Estado:** accepted (Gate 1, Jeremi, 2026-12-25)
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 02-design
* **Versión:** 1.0.1
* **ID:** ADR-0001
* **Supersede / Superseded-by:** —
* **Controles OWASP afectados:** A03 (cadena de suministro), A08 (integridad del software)
* **Destino:** edge
* **Requisito que fuerza el destino:** RNF-004, RNF-007, AC-444 y Urd RNF08: GPIO y USB físicos junto a los hosts,
  operación sin internet y en el UPS
* **Requisitos:** US-001 (AC-001 a AC-007), RNF-002, RNF-105, THR-008

## Contexto

Vanaheim maneja pines GPIO cableados a las placas de midgard y nidavellir, lee un Arduino por USB y tiene que seguir
funcionando con midgard caído y sin internet. Cada componente desplegable tiene por tanto un único destino posible: la
Raspberry Pi 3B junto a midgard. La única excepción es `vanaheim-orden`, que por definición corre en cada host
destino.

Según la guía de placement (sección 9.2), con un solo candidato viable por requisito el ADR se documenta sin matriz.

| Componente | Clase | Destino | Requisito que lo fuerza |
|---|---|---|---|
| Vör, vanaheimd, acciones, energia, urd, gná | E (hardware local) | edge: Pi 3B, aarch64, Raspberry Pi OS 12 | GPIO, USB, consola física, sin internet |
| radio (ADR-0008) | E | edge: Pi 3B | Dongle USB |
| vanaheim-orden | E | on-prem: midgard y nidavellir, x86_64 | Ejecuta la lista cerrada en el propio host |

**Costo:** el hardware ya es de Jeremi. Faltan una fuente de 5,1 V y 2,5 A, un disipador, un hub USB alimentado y los
optoacopladores de ADR-0005. Se cotizan al comprarlos; esta decisión no compra nada. El consumo eléctrico del Pi queda
`<TODO: medir en el primer Bolt de R1>` y se registra en el manifiesto de despliegue del Gate 4.

En la pregunta del Gate 1, Jeremi eligió el **despliegue manual con un comando**, en lugar de la actualización
automática por sondeo.

## Decisión

1. **Compilación en el CI de GitHub Actions** (repo público: minutos sin costo) con `cargo-zigbuild`:
   - `aarch64-unknown-linux-gnu.2.36`, la glibc de Debian 12, para el Pi;
   - `x86_64-unknown-linux-musl`, estático, para `vanaheim-orden`. Así no depende de la glibc de cada host.

   `Cargo.lock` va versionado y el CI ejecuta `cargo deny check` y `cargo audit` (RNF-105). Cada push a `main` deja los
   artefactos del workflow con su `SHA256SUMS` (AC-001).
2. **Cada tag `vX.Y.Z` publica una release de GitHub** con:
   - `vanaheim-X.Y.Z-aarch64.tar.gz`, que lleva los binarios, las unidades de systemd y `lista-cerrada.yaml` de
     ejemplo;
   - `vanaheim-orden-X.Y.Z-x86_64.tar.gz`;
   - `SHA256SUMS`;
   - `SHA256SUMS.minisig`.

   La firma minisign se hace con una clave secreta guardada en el environment `release` del repo, que solo pueden usar
   los tags. La clave pública se fija en el Pi y en los hosts al instalar por primera vez: `/etc/vanaheim/minisign.pub`.
3. **Instalador manual `vanaheim-instalar`** (binario de Rust del propio workspace), que se ejecuta con sudo:
   - `vanaheim-instalar vX.Y.Z` descarga la release de GitHub. `vanaheim-instalar --desde <tar> --firma <minisig>`
     instala sin internet, con lo que llegue por scp;
   - verifica la firma de `SHA256SUMS` y después la suma de cada fichero. Si algo falla, aborta sin tocar nada
     (AC-004);
   - descomprime en `/opt/vanaheim/X.Y.Z/`, instala las unidades y cambia el enlace `/opt/vanaheim/actual` de forma
     atómica (AC-002);
   - reinicia solo los servicios cuyo binario o cuya definición de systemd cambió. Con la misma versión ya instalada, no
     hace nada (AC-005);
   - instala solo las unidades cuyo binario viene en el paquete, y habilita y arranca solo las nuevas: una que Jeremi
     paró no vuelve a arrancar. Si la versión ya no trae una unidad, la para y la quita. Al volver a la versión
     anterior, sola o con `--volver`, vuelven también sus definiciones; los usuarios y los datos no se borran nunca
     (X1 de T-007, 2026-12-26);
   - comprueba la salud: cada unidad `active` y cada `/metrics` responde en 30 s. Si no, vuelve sola a la versión
     anterior;
   - `--volver` repone el enlace anterior y reinicia, en 60 s o menos (AC-003). Se conservan las dos últimas versiones;
   - **una versión inferior a la instalada se rechaza** salvo con `--volver` o `--forzar-version`, para impedir que
     alguien reinstale una versión firmada pero vulnerable (THR-023).
4. **La configuración y el estado no viajan en el artefacto.** `/etc/vanaheim/` y `/var/lib/*` no se sobrescriben
   nunca. La primera instalación crea los usuarios, los grupos y los directorios, y deja una configuración de ejemplo.
5. **`vanaheim-orden` se instala en cada host** con `vanaheim-instalar --host midgard`, que copia el binario
   verificado por ssh con la cuenta de Jeremi y deja el usuario `vanaheim`, la regla de sudoers y
   `/etc/vanaheim/lista-cerrada.yaml` (ADR-0004).
6. Vör muestra la versión instalada y su commit (AC-007), que se incrustan al compilar.

## Alternativas consideradas

| Opción | Pros | Contras | Riesgo de seguridad |
|---|---|---|---|
| **Manual y firmado** (elegida por Jeremi) | Nada cambia sin pedirlo; sin entrada desde internet; funciona sin internet con `--desde` | Hay que acordarse de instalar | Bajo: firma, suma, rechazo de versiones inferiores |
| Sondeo automático de releases cada 15 min | Igual que el CD de Yggdrasil; nunca se queda atrás | Cambia el software que pulsa botones de los hosts sin que nadie lo vea | Bajo, con la misma verificación |
| Receptor de webhooks (cd-receiver) con túnel | Reutiliza lo de midgard y nidavellir | Abre un camino desde internet hasta el Pi; incumple RNF-007 | Medio |
| Contenedores Docker en el Pi | Mismo modelo que Yggdrasil | Docker cuesta unos 100 MB de RAM y escribe en la SD; incumple RNF-002. Descartado en el Gate 0 | — |
| Compilar en el propio Pi | Sin CI | Lento, con 1 GB de RAM; el artefacto no es reproducible | Medio: toolchain en producción |

## Consecuencias

- **Positivas:**
  - El Pi no tiene ninguna entrada desde internet, y las releases son reproducibles y verificables.
  - La vuelta atrás tarda menos de 60 s y no necesita red.
- **Negativas / deuda asumida:**
  - La clave minisign es un secreto más que rotar. Si se compromete, se rota y se reinstala la clave pública en el
    Pi y en los hosts.
  - Sin despliegue automático, una corrección de seguridad espera a que Jeremi la instale. Vör muestra la versión
    instalada, y `vanaheim-instalar --estado` la compara con la última release cuando hay internet.
- **Impacto en el threat model:** cubre THR-008 (artefactos manipulados) y THR-023 (instalar una versión inferior).
- **Condiciones de revisión:**
  - si Vanaheim llega a otros nodos;
  - si la clave minisign se compromete;
  - si GitHub cambia los artefactos de las releases.
