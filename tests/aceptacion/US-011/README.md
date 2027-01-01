# Pruebas de aceptación protegidas de T-010 (HIG-283)

El cliente del resumen v2 de Hlidskjalf: el binario `vanaheimd` y el módulo `dominio::estado`. Cubren **AC-101**
(US-010, en `../US-010/`), **AC-110**, **AC-112**, **AC-113**, las nueve reglas del X1 y la definición de hecho de T-010.

Las escribió un agente evaluador independiente antes de que existiera ninguna implementación. **El implementador no las
edita.** Si un oráculo está mal, lo corrige el evaluador y lo valida Jeremi en CP-2.1.

Cómo enseña Vör **AC-110** y **AC-112** en su cabecera se prueba en [`../US-010/README.md`](../US-010/README.md), «T-023 (HIG-297)».

## Cómo se ejecutan

Desde la raíz del repositorio, con Python 3.11 o posterior y Docker:

```sh
python tests/aceptacion/US-011/ejecutar_t010.py -v
```

Ejecuta las de US-010 y las de US-011, y devuelve 0 solo si pasan todas. Tarda unos 90 s más la compilación, porque
algunas esperan de verdad a que un resumen cumpla 60 s. La compilación necesita red para bajar los crates.

| Variable | Efecto |
|---|---|
| `VANAHEIM_RAIZ` | Raíz del árbol que se comprueba. Por defecto, la del repositorio. |
| `VANAHEIM_SIN_DOCKER=1` | Omite, con un skip explícito, las que necesitan Docker. **Sin ella, si Docker falta, fallan.** |
| `VANAHEIM_DOCKER` | Ejecutable de Docker. Por defecto, `docker`. |
| `VANAHEIM_IMAGEN_RUST` | Imagen con la que se compila y se ejecuta. Por defecto, `rust:1-bookworm`. |

## Cómo funcionan

- `apoyo_t010.py` compila una vez, en un contenedor, `vanaheimd` (release) y la sonda del dominio (`sonda_t010.rs`, un
  crate temporal fuera del workspace). Después **desconecta la red** del contenedor.
- `banco_t010.py` corre dentro y ejecuta a la vez los más de 500 casos. Cada uno tiene su chroot, con sus dos ficheros de
  `/etc/vanaheim`, su Nornas falso, otro servidor al que no se debe llamar y un proxy. El binario corre con el uid 990,
  sin privilegios, y el token es de `root:990` con 0640, como en el Pi. Solo devuelve lo que vio; lo que se espera está
  en las pruebas.
- El contenedor lleva `NET_ADMIN` solo para poner 192.0.2.1 en su propio `lo`. Con una dirección de loopback, un
  cliente que use el proxy del entorno podría saltárselo y la prueba no lo vería.
- **El token** se genera al azar en cada ejecución, y ningún mensaje de fallo lo enseña: se cambia por «secreto» o por
  bloques. Cuenta como fuga cualquier trozo de 8 caracteres seguidos o más.

## Casos

| Pruebas | Qué comprueban | Fuente |
|---|---|---|
| e01 a e06 | Los cuatro estados con el mismo valor; lo que no se reconoce es SIN DATOS, nunca NORMAL | AC-101, regla «Estado global» |
| d01 a d14 | Fronteras de 59, 60 y 61 s (y 60 s ± 1 ns), mismo `generado`, fallos, 401 y fallos locales, y 400 secuencias al azar | AC-110, reglas «Antigüedad», «Fallo de red» y «401» |
| b11 a b13 | Una petición cada 5 s de inicio a inicio, aunque Nornas tarde o no conteste; sin cambios, sin registro | Reglas «Petición» y «Registro» |
| b21 a b26 | SIN DATOS entre 60 y 65 s después del último resumen nuevo, con el reloj de verdad | AC-110 |
| b31 a b36 | Cada fallo conserva el estado y se recupera; el 401, desde el primero, y lo que lo sustituye; un motivo hostil no falsifica el registro | Reglas «Fallo de red», «401» y «Textos» |
| b41 a b47 | Token y dirección se cambian sin reiniciar; sin ellos, el servicio sigue y lo dice | Reglas «Token» y «Configuración» |
| f01 a f04 | Petición exacta, configuración, el ejemplo publicado tal cual, argumentos | Interfaz, regla «Configuración» |
| f21 a f25 | Direcciones, puertos y tokens no válidos (31 y 32 caracteres, permisos, tubería): ninguna petición | Reglas «Token» y «Configuración» |
| f31 a f34 | 401, otros códigos, redirecciones y proxies: el token solo llega a Nornas | AC-112, regla «Petición», DoD |
| f41 a f44 | Conexión rechazada, 3 s en total (también con goteo), respuesta cortada | Regla «Petición» |
| f51 a f55 | JSON que no vale, 262144 bytes y uno más, respuesta sin fin, comprimida o muy anidada | Reglas «Petición» y «Fallo de red» |
| p11 a p15 | Campos desconocidos y otras versiones, con su aviso | AC-113 |
| p51 a p56 | Los campos de T-021: un Nornas que no los manda, ceros y null, el nombre de un respaldo, mal puestos a la vez, y null donde va un objeto o una lista | AC-102, AC-103, AC-113 |
| p21 a p31 | Cada campo obligatorio del esquema, que falta o es de otro tipo; partes enteras; listas | AC-113, esquema v2 |
| t11 a t17 | 300 y 301 caracteres, los 65 de control, los que no se ven o invierten el texto y sus vecinos, ANSI | Regla «Textos», DoD |
| t21 a t24 | El token en textos, claves, cabeceras y errores; y en ninguna salida de ningún caso | AC-112, regla «Token», DoD |
| t31 a t36 | Un emoji partido (sustituto UTF-16 sin pareja) sale como U+FFFD y el resumen se lee | AC-113 |
| s01 a s04, p41 | Ejemplo de configuración, datos reales, dominio sin dependencias, cliente sin TLS; el propio oráculo | AGENTS.md, plan 0.2.12 |

`ejemplos/` son copias de `deploy/nornas/tests/fixtures/resumen-v2-*.json` y del esquema de yggdrasil, del 2026-12-28. Lo
único que cambia es el nombre del proveedor de internet, que pasa a «Proveedor».

## Lo que decidió el evaluador

Las reglas o la interfaz no lo decían, o admitían dos lecturas. **Jeremi lo validó en CP-2.1 el 2026-12-27:**

1. **Una parte entera que falta o no se puede leer** sale como `null` (o no sale) y en `incompletas`. Nunca como lista
   vacía: «sin alertas» y «no se sabe si hay alertas» no son lo mismo (p27).
2. **Falta el fichero del token:** `token_invalido`, no `sin_configurar` (f23, b46).
3. **`cabecera.motivo`** es `estado_global.motivo` cuando hay resumen (e01, e02). Con un fallo no se fija.
4. **Sin una versión legible,** `version` es `null` y se dice en `aviso_version` o en `incompletas` (p15).
5. **Un estado se compara tal como llega,** sin limpiarlo antes: `NOR<control>MAL` es SIN DATOS (e04).
6. **Un `generado` distinto pero menor cuenta como nuevo** (d07): la regla solo excluye el mismo.
7. **Los atributos de `hallazgos.contador`** son opcionales en el esquema: que falten no hace incompleta la parte (e02).
8. **El usuario y la clave de una URL rechazada** tampoco salen, igual que el token (t24).
9. **El token se oculta después de limpiar y antes de cortar:** partido por caracteres de control o
   invisibles tampoco sale (t21).
10. **El servicio no escribe en stdout,** y en stderr solo líneas `resumen:` (b11 a b47) y, bien formadas, las `sondeo:` y
    `metricas:` desde T-011 y la `socket:` desde T-012, que se comprueban en [`../US-012/`](../US-012/README.md) y
    [`../US-015/`](../US-015/README.md). Se le admite una primera línea `estado=SIN_DATOS fallo=ninguno` antes de la primera
    respuesta.
11. **Holguras de tiempo:** el plazo de 3 s se acepta entre 2,5 y 5,5 s, la cadencia entre 4,5 y 5,9 s de media, y el
    paso a SIN DATOS hasta 67,5 s.

## Cambios de CP-2.1

Los pidió Jeremi el 2026-12-27, al validar las pruebas:

1. **Los caracteres que no se ven o que invierten el texto** se quitan como los de control, antes de ocultar el token y de
   contar 300 (t16, t17, t21). El conjunto exacto es `INVISIBLES`, en `apoyo_t010.py`: U+00AD, U+034F, U+061C, U+115F,
   U+1160, U+180B a U+180F, U+200B a U+200F, U+2028 a U+202E, U+2060 a U+206F, U+3164, U+FE00 a U+FE0F, U+FEFF, U+FFA0,
   U+FFF9 a U+FFFB y U+E0000 a U+E0FFF. U+2028 y U+2029 pueden pasar a espacio. Un emoji compuesto pierde sus uniones.
2. **Tras un 401, un fallo local** (`sin_configurar` o `token_invalido`) sí sustituye a «sin autorización»: SIN DATOS con
   ese fallo. Un 503, un corte o una respuesta ilegible no lo tapan. El 401 anula el estado anterior hasta el siguiente
   resumen, así que después de un 401 no vuelve el NORMAL de antes (d13, d14, b36).
3. **Un fallo local sin un 401 por medio** conserva el estado hasta los 60 s, como un corte de red (d08, b25, b43).
4. **El mismo `generado` con otro contenido:** manda el nuevo, también si no trae un estado válido, y la antigüedad no se
   renueva (d12, b26).
5. **Un campo desconocido con la versión 2** se ignora: ni aviso ni parte incompleta (p11).

## Añadido tras la revisión independiente

La revisión del 2026-12-27 encontró dos casos sin cubrir. **Jeremi los validó en CP-2.1 el mismo día:**

1. **Un sustituto UTF-16 sin pareja** (`\ud83d` en el cuerpo). Nornas recorta con `slice`, que puede partir un emoji. El
   resumen se lee: lo suelto sale como U+FFFD, uno por sustituto, el resto se conserva y la parte no queda incompleta. En
   una clave o en un campo desconocido se ignora, y en el estado da SIN DATOS (t31 a t36). El token partido así puede
   salir a trozos, pero no entero.
2. **Un puerto que no vale** (más de 65535, letras, vacío o con signo) es `sin_configurar` y no se envía nada, tampoco al
   80. Sin puerto, la dirección vale y va al 80 (f24, f25).

El evaluador añadió por su cuenta 65535 y 65536, `:-1`, `:+80` y `:80abc`; el emoji partido justo en el carácter 300; y que
un escape mal escrito siga siendo ilegible.

## Cambios de T-021 (HIG-295)

El resumen v2 ganó `pia`, y `cpu_pct`, `memoria_pct`, `actualizacion` y los `respaldos` de cada host. El esquema los exige, pero un Nornas anterior no los
manda. **Validadas por Jeremi en CP-2.1 el 2026-12-28:**

1. **Que falten no deja nada incompleto** (`DE_T021`, en `apoyo_t010.py`; p14, p22, p23, p27, p30 y p51). En el resumen que sale pueden no estar o ser `null`.
2. **De otro tipo, o a `null` donde el esquema pide un objeto o una lista,** la parte queda incompleta, como con cualquier otro campo. Lo mismo si dentro de
   `pia` o de `actualizacion` falta uno de sus campos.
3. **Los ejemplos y el esquema** se copiaron otra vez de yggdrasil, con los campos nuevos. Sin el código, por eso, falla casi todo lo que compara un resumen entero.

## Sin fijar, y sin prueba

- El puerto 0.
- Si cuenta como nuevo un `generado` que vuelve tras un resumen sin él.
- La antigüedad que acompaña a un estado anulado por un 401.
- El token partido por un salto de línea, U+2028 o U+2029: si pasan a espacio, sus trozos quedan a la vista.
- Un valor del tipo correcto que el esquema no admite: una severidad desconocida, un contador negativo, un decimal donde
  va un entero.
- Una alerta suelta (la de un aviso o la de un silencio) sin `nombre`: vale poner `null` en el nombre o en la alerta.
- Qué fallo es una respuesta cortada o que no es HTTP (f44).
- Dos saltos de línea, o CRLF, al final del token; una clave repetida en la configuración; un enlace simbólico.
- La unidad systemd (`MemoryMax`, filtros de llamadas), el Pi real, aarch64 y Nornas de verdad.
