# Release firmada de Vanaheim

* **Estado:** draft
* **Fecha:** 2026-12-26
* **Decisores:** Jeremi Alcalá
* **Fase AI-DLC:** 05-deployment
* **Versión:** 0.1.0
* **Tarea:** T-002 (HIG-272) · **Diseño:** ADR-0001 · **Amenazas:** THR-008, THR-016

Cómo se construye, se firma, se publica y se verifica una release de Vanaheim, y cómo se crea y se rota la clave de
firma. El workflow es `.github/workflows/release.yml`; el instalador que verifica en el Pi es T-003.

## Qué hace el workflow

| Evento | Qué hace |
|---|---|
| push a `main` | Compila con cargo-zigbuild para `aarch64-unknown-linux-gnu.2.36` y `x86_64-unknown-linux-musl`, comprueba que ningún binario aarch64 pide una GLIBC posterior a 2.36, empaqueta y deja el artefacto `vanaheim-dist` con los `.tar.gz` y `SHA256SUMS`. Sin firma (AC-001). |
| tag `vX.Y.Z` | Lo mismo; comprueba que el tag es la versión de `Cargo.toml`; el trabajo `firmar` (environment `release`) firma `SHA256SUMS` y verifica la firma contra `deploy/minisign.pub`; el trabajo `publicar` crea la release con `gh release create --verify-tag`. |
| pull_request | Lo mismo que en `main`, más el ensayo: genera una clave efímera en el run, firma, verifica y ejecuta el nivel estático de las pruebas de T-002. No publica nada. |

Assets de cada release:

- `vanaheim-X.Y.Z-aarch64.tar.gz`: `bin/` con los binarios y `deploy/` con las unidades de systemd, `sysusers.d` y
  `tmpfiles.d`;
- `vanaheim-orden-X.Y.Z-x86_64.tar.gz`, cuando exista el binario `vanaheim-orden`;
- `SHA256SUMS`, con los nombres sin directorio;
- `SHA256SUMS.minisig`, la firma Ed25519 de `SHA256SUMS`.

## La clave

- Clave minisign **Ed25519 sin contraseña**, decisión de Jeremi del 2026-12-26. Solo existe como secreto
  `MINISIGN_SECRET_KEY` del environment `release`; no hay ninguna copia. Si se pierde o se compromete, se rota.
- La clave pública está en `deploy/minisign.pub` (id de la clave actual: `210B36ABBFF5E096`) y, en el Pi y en los
  hosts, en `/etc/vanaheim/minisign.pub`.
- Antes de publicar, el trabajo `firmar` verifica la firma con `deploy/minisign.pub`. Si el secreto está vacío o no
  corresponde a la clave pública del repo, el run falla y no se publica nada.

### Configurar el environment `release` (una vez)

El environment solo se puede usar desde los tags `v*`:

```sh
gh api -X PUT repos/higerotech/vanaheim/environments/release -F "deployment_branch_policy[protected_branches]=false" -F "deployment_branch_policy[custom_branch_policies]=true"
gh api -X POST repos/higerotech/vanaheim/environments/release/deployment-branch-policies -f name='v*' -f type=tag
```

Se recomienda además un ruleset de tags `v*` que solo permita crearlos al administrador.

### Crear la clave sin que la vea nadie

La clave secreta nace en un contenedor desechable y va por tubería directa a `gh secret set`: no pasa por la pantalla
ni queda en el disco. La pública queda en `deploy/minisign.pub`:

```sh
export MSYS_NO_PATHCONV=1   # solo en Git Bash de Windows
docker run --rm -v "$PWD/deploy:/out" debian:bookworm-slim sh -c 'set -e; apt-get -qq update >/dev/null; apt-get -qq install -y minisign >/dev/null; minisign -G -W -p /out/minisign.pub -s /tmp/k >/dev/null; cat /tmp/k' | gh secret set MINISIGN_SECRET_KEY --env release --repo higerotech/vanaheim
```

Sin Docker, con minisign instalado (con minisign 2 hay que añadir `-E` para que la clave sea Ed25519):

```sh
umask 077
minisign -G -W -p deploy/minisign.pub -s /tmp/vanaheim.key
gh secret set MINISIGN_SECRET_KEY --env release --repo higerotech/vanaheim < /tmp/vanaheim.key
shred -u /tmp/vanaheim.key
```

Comprobaciones, sin leer el secreto:

```sh
gh secret list --env release --repo higerotech/vanaheim   # nombre y fecha de MINISIGN_SECRET_KEY
head -n 1 deploy/minisign.pub                             # «minisign public key <id>»
```

Después, `deploy/minisign.pub` se sube al repo en un PR.

## Publicar una versión

1. En la rama `release/X.Y.Z` (GitFlow), sube la versión en `[workspace.package]` de `Cargo.toml` y regenera el lock
   con `cargo update --workspace`. El tag tiene que coincidir con esa versión o el run falla.
2. Fusiona la rama en `main` por PR.
3. Crea y sube el tag desde `main`:

   ```sh
   git switch main && git pull --ff-only
   git tag -a vX.Y.Z -m "Vanaheim X.Y.Z"
   git push origin vX.Y.Z
   ```

4. El workflow publica la release. Si falla antes de publicar, no queda nada a medias: corrige, borra el tag
   (`git push origin :refs/tags/vX.Y.Z` y `git tag -d vX.Y.Z`) y vuelve al paso 3.

Los tags de cierre de gate (`v0.3.0` al cerrar el Gate 2) también son releases.

## Verificar una release a mano

```sh
mkdir vanaheim-X.Y.Z && cd vanaheim-X.Y.Z
gh release download vX.Y.Z --repo higerotech/vanaheim
minisign -Vm SHA256SUMS -p ../deploy/minisign.pub
sha256sum -c SHA256SUMS
```

`minisign -Vm` comprueba que `SHA256SUMS` lo firmó la clave del repo; `sha256sum -c` comprueba cada paquete contra
`SHA256SUMS`. Las dos tienen que terminar bien. En el Pi la clave pública es `/etc/vanaheim/minisign.pub`, y quien
verifica antes de instalar es `vanaheim-instalar` (T-003).

## Rotar la clave

Se rota si la clave se compromete o se pierde, o si sale del environment por error.

1. Crea una clave nueva como en «Crear la clave sin que la vea nadie». `gh secret set` sustituye el secreto anterior.
2. Sube la nueva `deploy/minisign.pub` en un PR y fusiónalo.
3. Copia la nueva clave pública a `/etc/vanaheim/minisign.pub` en el Pi y en cada host con `vanaheim-orden`.
4. Publica una versión nueva con la clave nueva. Las releases anteriores solo verifican con la clave antigua: si la
   clave se comprometió, no las instales.
