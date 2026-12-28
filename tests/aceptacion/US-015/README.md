# Pruebas de aceptación protegidas de T-012 (HIG-287)

El socket de estado de `vanaheimd` (`/run/vanaheim/estado.sock`) y la conexión de cliente del crate `ipc`. Cubren **AC-153**, la parte de
**AC-110** y **AC-112** que ve quien se conecta, **THR-027** y las reglas de los puntos 2 y 5 de ADR-0002. `detalle` y `serie` son de T-013.

Las escribió un agente evaluador independiente antes de que existiera ninguna implementación. **El implementador no las
edita.** Si un oráculo está mal, lo corrige el evaluador y lo valida Jeremi en CP-2.1.

## Cómo se ejecutan

Desde la raíz del repositorio, con Python 3.11 o posterior y Docker:

```sh
python tests/aceptacion/US-015/ejecutar_t012.py -v
```

Devuelve 0 solo si pasan todas. Tarda unos 85 s más la compilación: hay que esperar a que un resumen pase de 60 s. La
compilación necesita red para bajar los crates; las pruebas, no. Las variables son las de T-010 y T-011:

| Variable | Efecto |
|---|---|
| `VANAHEIM_RAIZ` | Raíz del árbol que se comprueba. Por defecto, la del repositorio. |
| `VANAHEIM_SIN_DOCKER=1` | Omite, con un skip explícito, las que necesitan Docker. **Sin ella, si Docker falta, fallan.** |
| `VANAHEIM_DOCKER` | Ejecutable de Docker. Por defecto, `docker`. |
| `VANAHEIM_IMAGEN_RUST` | Imagen con la que se compila y se ejecuta. Por defecto, `rust:1-bookworm`. |

## Interfaz que se comprueba

- **Mensajes:** los de `docs/02-design/contratos/ipc-v1.schema.json`, uno por línea. El fichero se lee en cada ejecución.
- **Registro (stderr), solo al cambiar:** `socket: estado=<escuchando|sin_socket>`, con texto libre opcional detrás.
- **Métrica:** `vanaheim_sesiones_vor{origen="consola"|"ssh"}`, de tipo `gauge`. `consola` es el usuario `vor`; `ssh`, los demás.

### Crate `ipc`

`crates/ipc`, biblioteca `ipc`. Lo mínimo que se necesita para `estado.sock`, `acciones.sock` y `energia.sock`; puede tener más cosas:

```rust
pub struct Conexion;

impl Conexion {
    pub fn abrir(ruta: &Path, usuario: &str) -> io::Result<Conexion>;
    pub fn enviar(&mut self, mensaje: &[u8]) -> io::Result<()>;
    pub fn recibir(&mut self, plazo: Duration) -> io::Result<Vec<u8>>;
}
```

- **`abrir`** conecta y exige, con `SO_PEERCRED`, que el servidor corra con el uid que `usuario` tiene en `/etc/passwd`. No
  envía nada. Con otro uid, `PermissionDenied`, y la conexión queda cortada. Si el usuario no existe, un error. Si no hay socket,
  el del sistema (`NotFound`).
- **`enviar`** manda el mensaje y su salto de línea. Si lleva un salto dentro, o con él pasa de 8 KiB, `InvalidInput`; no
  sale nada y la conexión sigue sirviendo.
- **`recibir`** da el siguiente mensaje, sin el salto. `plazo` es para el mensaje entero, y con cero no espera. Si se agota,
  `TimedOut`: lo que llegó a medias se conserva y se puede volver a llamar. Con más de 512 KiB, `InvalidData` y corta. Si el
  servidor cierra, `UnexpectedEof`, también a mitad de un mensaje o si cierra sin leer lo que se le envió. Con plazo cero sale entero lo
  que ya haya llegado, con `Duration::MAX` se espera sin límite, y después de cortar no se entrega nada más.

## Cómo funcionan

- `apoyo_t012.py` tiene el oráculo, los casos y un validador de JSON Schema con lo que usa el contrato. Falla si el contrato usa algo que el
  validador no conoce. El resto lo toma de `../US-011/` y `../US-012/`.
- `banco_t012.py` corre dentro del contenedor, sobre el banco de T-011: todos los casos a la vez, cada uno con su red y su chroot. Añade el
  `/etc/passwd`, el `/etc/group` y la carpeta `/run/vanaheim` de cada caso, y clientes con el uid y los grupos de verdad.
- `sonda_t012.rs` es un programa mínimo sobre el crate `ipc`. Habla con servidores falsos de otros uid y, en la unidad, con
  `vanaheimd`.
- En **todos** los casos del servicio se comprueba además lo de T-011, y que: el socket es `0660 vanaheim:vanaheim-lectura` y no hay
  nada más en la carpeta; cada mensaje cumple el contrato y cabe en 512 KiB; ninguno lleva el token; y el
  registro no repite líneas ni lleva otras.
- `atendida` es la comprobación de una sesión a la que nadie debe molestar: primer mensaje en 1 s, uno cada 5 s y abierta hasta el final.
- A la vez, un contenedor con systemd 252 ejecuta `deploy/systemd/vanaheimd.service` **sin tocarla**, con los ficheros de sysusers y
  tmpfiles del repositorio.

## Casos

| Pruebas | Qué comprueban | Fuente |
|---|---|---|
| m11, m12 | El resumen entero y la versión; `hlidskjalf` es lo mismo que da `--resumen` a la vez, en cuatro situaciones | «Contenido», AC-153 |
| m13 a m16 | Los seis destinos, su latencia y su último contacto; `sin_configurar`; sin nada que contar todavía; más de 30 s sin acabar un sondeo | «Contenido», ADR-0006 punto 6 |
| m21 | Un 503, una respuesta ilegible y una colgada: sigue el último resumen, con su fallo | «Datos viejos» |
| m22, m24 | La antigüedad crece; por encima de 60 s, SIN DATOS con el resumen presente. También con Nornas contestando siempre lo mismo | «Datos viejos», AC-112 |
| m23 | Tras un 401 no queda nada del resumen, tampoco cuando el fallo pasa a ser otro | «Datos viejos» |
| m31 | Justo por debajo de 512 KiB, entero; por encima, `resumen: null` y `resumen_omitido`; el siguiente, normal | «Tamaño» |
| m32 | El token no sale aunque Nornas lo ponga en el resumen | «Límites», T-010 |
| s11 a s13 | 16 sesiones con un resumen de casi 256 KiB: ritmo, una sola consulta a Nornas, menos de 30 MB, el resumen entero | «Ritmo», AC-014 |
| s14 | El proceso se para 17 s: al volver, un mensaje y luego uno cada 5 s, no los atrasados de golpe | «Ritmo» |
| s21 a s23 | Ocho por usuario, la novena se cierra, las de uno no quitan sitio a otro, la plaza se libera | «Sesiones independientes» |
| s31, s32 | Callada, a medias, sin salto y a goteo: fuera a los 2 s. Con 200 mudas, los demás entran | «Sesiones independientes» |
| s33 a s35 | 30 entradas que cierran, 4 escritas de otra forma que valen, y 4 después de suscribirse | «Tamaño», contrato |
| s36 | Una que no lee se cierra, y ni las demás, ni el sondeo, ni el resumen, ni `/metrics` se retrasan | «Sesiones independientes» |
| s41, s42 | La métrica por origen, solo las suscritas, y baja en 1 s | contratos/metricas.md |
| s51 | 60 entradas y salidas y 1000 rechazos: ni una línea en el registro | «Registro» |
| a11 a a15 | Los miembros declarados, por nombre; ni root, ni `vanaheim`, ni quien solo tiene el grupo; un cambio en `/etc/group` | «Quién entra», punto 2 |
| a16 | Mientras se abre no pasa por permisos de más | Punto 2 |
| a17 | Un byte que no es UTF-8 en `/etc/passwd` o en `/etc/group` no deja fuera a los miembros declarados | «Quién entra» |
| a21 a a25 | Socket abandonado, vivo, de otro, algo que no es un socket, sin carpeta, sin permiso, sin grupo | «Si el socket no se puede abrir» |
| a26 | `--resumen` no lo abre ni lo toca | «Si el socket no se puede abrir» |
| i11 a i15 | El cliente exige el uid; con otro (incluido root) corta sin enviar ni un byte; cuentas que no son UTF-8 | THR-027, punto 2 |
| i21 a i30 | 512 KiB justos y por encima, varios mensajes juntos, partidos, plazos, cierres; nada después de cortar | «Tamaño», interfaz |
| u11 a u16 | La unidad real: permisos, quién entra, 16 sesiones y la novena de un usuario, `kill -9` y vuelta, journal | Punto 2, AC-014 |
| e11 a e14 | Sin `unsafe`, la ruta del socket en su sitio, sin direcciones reales; el propio oráculo | AGENTS.md, DoD |

## Lo que decidió el evaluador

Las fuentes no lo decían, o admitían dos lecturas. **Validadas por Jeremi en CP-2.1 el 2026-12-27:**

1. **Los cambios en `/etc/group` valen para las conexiones nuevas, sin reiniciar** (a14). Quitar a alguien del grupo tiene que
   notarse. Qué pasa con las sesiones que ya tenía abiertas no se fija. Tener `vanaheim-lectura` como grupo principal no
   es estar declarado (a12).
2. **Con un fallo y el resumen todavía vigente, la cabecera sigue siendo la del resumen,** motivo incluido; el fallo va en `fallo` (m21).
3. **Tras un 401, todo lo que sale del resumen se vacía** como en `--resumen`: `version` y `aviso_version` a null, `incompletas` vacía
   (m23). Qué lleva `edad_s` no se fija.
4. **Un destino con más de 30 s sin sondeo sale `desconocido` y sin latencia,** pero su último contacto se sigue diciendo y sigue creciendo
   (m16). Uno sin dirección no pasa a `desconocido`: se queda en `sin_configurar` (m14).
5. **A quien se echa no se le dice por qué:** se cierra sin enviarle nada, en 1,5 s como mucho (s21, s33, a12).
6. **Los 2 s para suscribirse se cuentan en total,** no desde el último byte (s31). Se acepta el cierre entre 1,5 y 3,3 s.
7. **Quien no lee está fuera antes de 16 s,** es decir, tres mensajes (s36). La regla no daba cifra.
8. **Los 5 s se cuentan para cada sesión,** desde que entró. No hace falta que todas reciban a la vez (s11).
9. **Si el socket no se puede abrir, se reintenta al menos cada 15 s,** como el puerto 9472 (a22). Sin el grupo, o sin poder
   ponérselo, no se abre: `sin_socket` (a22, a25).
10. **Un socket cuyo dueño vive pero no da abasto cuenta como vivo,** y no se toca (a24).
11. **La línea del registro** es `socket: estado=<escuchando|sin_socket>`. Las sesiones y los rechazos no se registran (s51).
12. **`detalle` cierra la sesión hasta T-013,** como cualquier tipo desconocido (s33, s35). T-013 tendrá que ajustar esos dos
    casos.
13. **`version` es la del workspace, sin «v»** (m11).
14. **La interfaz de `ipc`** de arriba. Se pide el nombre del usuario y no el uid, porque los uid los reparte sysusers y no son fijos.

Y una comprobación: **el mensaje de más de 512 KiB sí es alcanzable.** T-010 completa con null lo que falta, así que un resumen de
unos 40 KB con miles de WAN que solo traen su nombre ocupa más de 512 KiB una vez validado (m31).

## Añadido tras la revisión independiente

La revisión del código encontró casos sin cubrir. **Pendiente de que Jeremi los valide (CP-2.1):**

1. **Una suscripción con una clave repetida se rechaza,** aunque los dos valores sean buenos (s33). El contrato no lo menciona: JSON Schema
   no ve las repeticiones. Con una clave repetida, cada lector puede entender una cosa distinta.
2. **Que el servidor cierre sin leer lo enviado es un cierre,** `UnexpectedEof`, y no un error de la conexión (i27). Es lo que ven la
   novena sesión y quien no está declarado, también con el `vanaheimd` real (u13, u14).
3. **Con plazo cero, `recibir` da entero lo que ya llegó,** mida lo que mida (i28).
4. **Con `Duration::MAX`, `recibir` espera sin límite** (i30).
5. **Después de cortar por tamaño no se entrega nada más,** tampoco lo que el kernel ya tuviera en cola (i29). Qué error da no se fija.
6. **Tras una pausa del proceso, cada sesión recibe un mensaje y luego uno cada 5 s,** contados desde ese (s14). Los atrasados no se envían.
7. **Un byte que no sea UTF-8 en las cuentas no deja fuera a nadie declarado** (a17, i15). Tampoco deja entrar a un nombre que solo coincide
   quitando ese byte.

Además, el servidor rechaza una clave interna de `serde_json` con la suscripción dentro (s33, «RawValue»). No es una decisión: para el
contrato es un campo de más.

## Sin fijar, y sin prueba

- El motivo de la cabecera cuando es SIN DATOS por antigüedad.
- Un lector muy lento que sí avanza, y un cliente que cierra solo su mitad de escritura.
- `v` escrito como `1.0` en la suscripción.
- El tamaño exacto en el límite: 8 KiB contando el salto valen y con dos bytes más no; 512 KiB, igual, en el cliente. En el
  servidor se prueba a unos 6 KB por cada lado.
- Que alguien borre el socket con el servicio en marcha.
- Cuánto espera `abrir` con un servidor que no da abasto.
- El Pi real y aarch64.
- Vör de verdad: aquí el cliente es la sonda.
