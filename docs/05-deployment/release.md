# Release firmada de Vanaheim

* **Estado:** draft
* **Fecha:** 2026-12-28
* **Decisores:** Jeremi Alcalá
* **Fase AI-DLC:** 05-deployment
* **Versión:** 0.2.0
* **Tarea:** T-002 (HIG-272) · **Diseño:** ADR-0001 · **Amenazas:** THR-008, THR-016

Cómo se construye, se firma, se publica y se verifica una release de Vanaheim, y cómo se crea y se rota la clave de
firma. El workflow es `.github/workflows/release.yml`; el instalador que verifica en el Pi es T-003.

## Qué hace el workflow

| Evento | Qué hace |
|---|---|
| push a `main` | Compila con cargo-zigbuild para `aarch64-unknown-linux-gnu.2.36` y `x86_64-unknown-linux-musl`, comprueba que ningún binario aarch64 pide una GLIBC posterior a 2.36, empaqueta y deja el artefacto `vanaheim-dist` con los `.tar.gz` y `SHA256SUMS`. Sin firma (AC-001). |
| tag `vX.Y.Z` | Lo mismo; comprueba que el tag es la versión de `Cargo.toml` y que el paquete del Pi lleva exactamente los programas de `BINARIOS_AARCH64`; el trabajo `firmar` (environment `release`) firma `SHA256SUMS` y verifica la firma contra `deploy/minisign.pub`; el trabajo `publicar` crea la release con `gh release create --verify-tag`. |
| pull_request | Lo mismo que en `main`, más el ensayo: genera una clave efímera en el run, firma, verifica y ejecuta el nivel estático de las pruebas de T-002. No publica nada. |

Assets de cada release:

- `vanaheim-X.Y.Z-aarch64.tar.gz`: `bin/` con los binarios y `deploy/` con las unidades de systemd, `sysusers.d` y
  `tmpfiles.d`;
- `vanaheim-orden-X.Y.Z-x86_64.tar.gz`, cuando exista el binario `vanaheim-orden`;
- `SHA256SUMS`, con los nombres sin directorio;
- `SHA256SUMS.minisig`, la firma Ed25519 de `SHA256SUMS`.

## Los programas del paquete del Pi

`BINARIOS_AARCH64`, al principio de `release.yml`, dice qué programas lleva `bin/`. Con un tag, el trabajo `compilar` abre
el `.tar.gz` ya hecho y falla, antes de firmar, si falta un programa, si sobra uno, o si alguno no es un fichero normal,
ejecutable, no vacío y para ARM de 64 bits. El error dice cuál. En `main` y en los PR no se exige: se empaquetan los que
haya.

Un programa nuevo se añade a esa lista en el mismo PR que su crate. Si se olvida, falla la prueba b01 de ese PR.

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

**Requisito antes del primer tag:** el environment solo mira el nombre del tag, no el commit. Cualquiera que pueda
crear un tag `v*` recibe el secreto, aunque el tag apunte a un commit fuera de `main` con un `release.yml` cambiado
(THR-008). Por eso los tags `v*` se protegen con un ruleset que solo deja crearlos, moverlos y borrarlos al
administrador:

```sh
gh api -X POST repos/higerotech/vanaheim/rulesets --input - <<'FIN'
{"name": "Protect-tags-v", "target": "tag", "enforcement": "active",
 "conditions": {"ref_name": {"include": ["refs/tags/v*"], "exclude": []}},
 "rules": [{"type": "creation"}, {"type": "update"}, {"type": "deletion"}],
 "bypass_actors": [{"actor_id": 5, "actor_type": "RepositoryRole", "bypass_mode": "always"}]}
FIN
```

Con más de un colaborador, añade también un revisor obligatorio al environment (Settings > Environments > release >
Required reviewers): cada firma espera entonces a una aprobación humana.

### Crear la clave sin que la vea nadie

La clave secreta nace en un contenedor desechable y va por tubería directa a `gh secret set`: no pasa por la pantalla
ni queda en el disco. La pública queda en `deploy/minisign.pub`:

```sh
export MSYS_NO_PATHCONV=1   # solo en Git Bash de Windows
set -o pipefail             # si falla el contenedor, que falle la tubería entera
docker run --rm -v "$PWD/deploy:/out" debian:bookworm-slim sh -c 'set -e; apt-get -qq update >/dev/null; apt-get -qq install -y minisign >/dev/null; minisign -G -W -p /out/minisign.pub -s /tmp/k >/dev/null; cat /tmp/k' | gh secret set MINISIGN_SECRET_KEY --env release --repo higerotech/vanaheim
```

Sin Docker, con minisign instalado (con minisign 2 hay que añadir `-E` para que la clave sea Ed25519):

```sh
umask 077
minisign -G -W -p deploy/minisign.pub -s /tmp/vanaheim.key
gh secret set MINISIGN_SECRET_KEY --env release --repo higerotech/vanaheim < /tmp/vanaheim.key
shred -u /tmp/vanaheim.key
```

Si la tubería no termina con estado 0, el secreto puede haber quedado vacío o a medias: repite la creación. Después,
comprobaciones sin leer el secreto (la fecha del secreto tiene que ser la de ahora):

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

4. El workflow publica la release. Si falla en «El paquete del tag lleva exactamente los programas…», no se ha firmado ni
   publicado nada: el error nombra el programa. Falle donde falle, corrige en una rama nueva, borra la release si llegó a
   crearse a medias (`gh release delete vX.Y.Z --yes --repo higerotech/vanaheim`; si no existe, avisa y no pasa nada),
   borra el tag (`git push origin :refs/tags/vX.Y.Z` y `git tag -d vX.Y.Z`) y vuelve al paso 3.

Los tags de cierre de gate (`v0.3.0` al cerrar el Gate 2) también son releases.

## Verificar una release a mano

Con la clave pública de un clon del repo que ya tengas (aquí en `~/vanaheim`), no de la misma descarga:

```sh
mkdir vanaheim-X.Y.Z && cd vanaheim-X.Y.Z
gh release download vX.Y.Z --repo higerotech/vanaheim
minisign -Vm SHA256SUMS -p ~/vanaheim/deploy/minisign.pub
sha256sum -c SHA256SUMS
```

`minisign -Vm` comprueba que `SHA256SUMS` lo firmó la clave del repo; `sha256sum -c` comprueba cada paquete contra
`SHA256SUMS`. Las dos tienen que terminar bien. En el Pi la clave pública es `/etc/vanaheim/minisign.pub`, y quien
verifica antes de instalar es `vanaheim-instalar` (T-003).

## Volver a la 0.2.1 o a la 0.2.2 en el Pi

Esas dos versiones llevan un `tmpfiles.d` que, al aplicarse por segunda vez, deja a `vanaheimd` sin poder abrir
`estado.sock`.

Con el instalador de la 0.2.4 o posterior, `--volver` e instalar una de ellas **se rechazan**: código 6, el mensaje nombra
`estado.sock` y el Pi se queda con la versión que tenía.

Vör puede quedarse en SIN DATOS en dos casos, con `socket: estado=sin_socket` en el registro:

- con un instalador anterior, que da la orden por buena;
- **si la versión que tenía el Pi era la 0.2.1 o la 0.2.2** y la nueva se rechaza por lo que sea: al reponerla pasa lo mismo, y
  el mensaje dice que «tampoco» queda sana.

Se arregla sin reiniciar nada:

```sh
sudo setfacl -m m::rwx /run/vanaheim
```

`vanaheimd` lo reintenta cada 5 s. Reiniciar el Pi también lo arregla. Las versiones posteriores no lo necesitan.

Si hay que volver a una de ellas de verdad, lanza `--volver` y, en otra sesión, esa misma orden mientras dice «comprobando la
salud»: tiene 30 s.

## Si el mensaje dice que en el sitio de `estado.sock` hay algo que no es un socket

`vanaheimd` no quita lo que no es suyo, así que ninguna versión queda sana. Nada del proyecto lo pone ahí: antes de quitarlo,
mira qué es y de quién, porque puede ser señal de que alguien entró en `vanaheimd`.

```sh
sudo ls -la /run/vanaheim
sudo rm /run/vanaheim/estado.sock
```

## Cambiar el instalador del Pi

El que se usa es `/usr/local/sbin/vanaheim-instalar`. **Instalar una versión no lo cambia**, aunque el paquete traiga uno
nuevo: hay que copiarlo a mano cuando una versión lo mejora, y antes de instalarla. La 0.2.4 lo necesita.

Con la firma ya comprobada («Verificar una release a mano»), en el Pi y en la carpeta donde está el paquete. Es una sola orden:
si algo falla, no sigue.

```sh
sha256sum -c SHA256SUMS &&
  test ! -e /usr/local/sbin/vanaheim-instalar.previo &&
  tar -xzf vanaheim-X.Y.Z-aarch64.tar.gz bin/vanaheim-instalar &&
  sudo cp -p /usr/local/sbin/vanaheim-instalar /usr/local/sbin/vanaheim-instalar.previo &&
  sudo install -o root -g root -m 0755 bin/vanaheim-instalar /usr/local/sbin/vanaheim-instalar &&
  echo cambiado
```

Si no dice `cambiado`, no se cambió. Puede ser que quede un `.previo` de otra vez: bórralo si el instalador de ahora funciona.

Para deshacerlo: `sudo mv /usr/local/sbin/vanaheim-instalar.previo /usr/local/sbin/vanaheim-instalar`. Ningún servicio lo usa,
así que no se reinicia nada.

## Rotar la clave

Se rota si la clave se compromete o se pierde, o si sale del environment por error.

1. Crea una clave nueva como en «Crear la clave sin que la vea nadie». `gh secret set` sustituye el secreto anterior.
2. Sube la nueva `deploy/minisign.pub` en un PR y fusiónalo.
3. Copia la nueva clave pública a `/etc/vanaheim/minisign.pub` en el Pi y en cada host con `vanaheim-orden`.
4. Publica una versión nueva con la clave nueva. Las releases anteriores solo verifican con la clave antigua: si la
   clave se comprometió, no las instales.
