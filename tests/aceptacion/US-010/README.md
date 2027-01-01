# Pruebas de aceptación protegidas de US-010

## T-010 (HIG-283): el estado global

`prueba_t010_estado.py` cubre **AC-101** en T-010 (HIG-283): el estado global tiene el mismo valor que
`estado_global.estado` del resumen, y lo que falta o no se reconoce es SIN DATOS, nunca NORMAL.

Se ejecuta con el resto de T-010, desde la raíz del repositorio:

```sh
python tests/aceptacion/US-011/ejecutar_t010.py -v
```

El apoyo, los ejemplos, la tabla de casos y las decisiones del evaluador están en
[`../US-011/README.md`](../US-011/README.md).

## T-020 (HIG-291): el armazón de Vör

El programa `vor` en una terminal: qué enseña, con quién habla y cómo deja la terminal. Cubren **AC-100**, **AC-101**, **AC-106**, **AC-107**,
**AC-114**, **AC-007**, **THR-027** y las diez reglas de la X1 de T-020 (Jeremi, 2026-12-28).

Las escribió un agente evaluador independiente antes de que existiera ninguna implementación. **El implementador no las
edita.** Si un oráculo está mal, lo corrige el evaluador y lo valida Jeremi en CP-2.1.

### Cómo se ejecutan

Desde la raíz del repositorio, con Python 3.11 o posterior y Docker:

```sh
python tests/aceptacion/US-010/ejecutar_t020.py -v
```

Devuelve 0 solo si pasan todas. Los casos tardan menos de un minuto, más la compilación, que necesita red para bajar los crates; las pruebas, no.

| Variable | Efecto |
|---|---|
| `VANAHEIM_RAIZ` | Raíz del árbol que se comprueba. Por defecto, la del repositorio. |
| `VANAHEIM_SIN_DOCKER=1` | Omite, con un skip explícito, las que necesitan Docker. **Sin ella, si Docker falta, fallan.** |
| `VANAHEIM_DOCKER` | Ejecutable de Docker. Por defecto, `docker`. |
| `VANAHEIM_IMAGEN_RUST` | Imagen con la que se compila y se ejecuta. Por defecto, `rust:1-bookworm`. |
| `VANAHEIM_CACHE_CARGO` | Opcional: nombre de un volumen de Docker donde guardar lo compilado entre ejecuciones. No lo borra nadie. |

### Interfaz que se comprueba

Lo que X1 no concretaba y las pruebas necesitan para leer la pantalla. Todo lo demás (colores, marcos, símbolos, redacción, reparto del
espacio) queda libre.

- **Crate** `crates/vor`, binario `vor`, miembro del workspace, con `ratatui` 0.30.2 y la conexión del crate `ipc`.
- **Títulos:** `RED`, `NODOS Y SERVICIOS`, `ALERTAS` y `SENSORES`, en mayúsculas y una sola vez cada uno en toda la pantalla. Lo que hay entre
  un título y el siguiente de su columna es su contenido.
- **Cabecera:** todo lo que hay por encima de `RED`. Lleva exactamente uno de los textos de estado: `NORMAL`, `DEGRADADA`, `CRITICA`,
  `SIN DATOS` o `sin autorización`. `NORMAL` no sale en ningún otro sitio si no es el estado vigente.
- **Antigüedad:** `hace N s` en la cabecera, hasta el minuto. Son los segundos desde el último mensaje que se pudo leer.
- **Atenuado:** los nombres de las WAN y los títulos siguen en su bloque con otro estilo (color o atributo), y recuperan el suyo al volver los datos.
- **Mensaje ilegible:** la palabra `ilegible` en cualquier sitio de la pantalla, hasta el siguiente que se entienda.
- **Bloques vacíos:** ninguno dice `sin contenido` desde T-022. `SENSORES` dice `sin sensores dados de alta`.
- **Incidente:** su título, en la línea de su WAN o debajo, antes de la WAN siguiente. Con el mismo título, el texto del bloque no es el mismo
  para `critical` que para `warning`. Lo que no cabe se cuenta con `+N`.
- **Pie:** las dos últimas filas como mucho. Lleva `q`, `Ctrl+C`, la versión y al menos 7 cifras del commit de Vör y, si es otra, la versión
  de `vanaheimd`.
- **`vor --version`:** una línea en la salida, `vor <versión> (<commit>)`, código 0, sin terminal ni socket. Sin `.git`, el commit es un texto con
  la palabra `desconocido`.

### Cómo funcionan

- `apoyo_t020.py` tiene el oráculo, los mensajes, los casos y el entorno de Docker. `Vista` es la pantalla en un instante. Los ejemplos de
  resumen son los de T-010, y el validador del contrato, el de T-012.
- `banco_t020.py` corre dentro del contenedor: cada caso tiene su red, su `/run/vanaheim`, sus cuentas, un `vanaheimd` falso que hace lo que
  dice su guion y uno o varios Vör en su pseudoterminal. Graba cada byte con su hora. Todos los casos van a la vez, menos los que miden la
  primera pantalla, que van antes y de uno en uno.
- `terminal_t020.py` es una terminal mínima en Python. Entiende lo que ratatui y crossterm escriben y **falla con cualquier otra secuencia**,
  carácter de control, de dirección o invisible, y al salir de la pantalla alternativa sin haber entrado. Al crecer o
  encoger se llena de `▒`: lo que Vör no repinta se ve. Si una versión nueva de ratatui usa otra secuencia legítima, se añade ahí.
- `reloj_t020.c` cambia el reloj de pared de un proceso, y solo ese reloj.
- Para AC-007 se hace en el contenedor un repositorio git con un commit conocido, después otro commit, y después se quita. Para los fallos
  internos se compila una copia con un pánico añadido en `ratatui-core` y otro en `ipc`: el código de `crates/vor` no se toca.
- Para t22 y t23 el banco escribe hasta que no cabe ni un byte, y lo comprueba. En las detenidas, además, para la salida con `TCOOFF`, que es lo
  que hace Bloq Despl en la consola. Para t24 lanza una shell de sesión, otra dentro y Vör dentro de esta.
- El caso `real` usa el `vanaheimd` del árbol, con un Nornas falso.

En **todos** los casos se comprueba además que: Vör envía a `estado.sock` una suscripción o nada; no se conecta a los otros sockets, no abre
red, no lanza procesos y no deja ficheros; no se para; usa menos de 30 MB y, en los casos de más de 8 s, menos del 10 % de un núcleo; no sale
ninguna secuencia desconocida; `q` lo cierra en 2 s con código 0; y los modos de la terminal, el cursor, la pantalla normal y su contenido
quedan como estaban.

### Casos

| Pruebas | Qué comprueban | Fuente |
|---|---|---|
| p11 | La WAN con su incidente, en la consola a 80×24, por ssh y sin variables de entorno | AC-100, regla 5 |
| p12 | El estado es el de la cabecera, con WAN caídas, por debajo de su mínimo o con un resumen que dice otra cosa | AC-101, regla 2 |
| p13, p14 | La gravedad se lee sin color, solo en su WAN; un incidente resuelto desaparece | Regla 5 |
| p15 | Varios incidentes en una WAN, uno de una WAN que no está en la lista, y los que no son de una WAN | Regla 5 |
| p16 | Sin resumen, resumen omitido y partes a null: no son ilegibles y no queda nada del anterior | Regla 5, contrato |
| p17 | Dos columnas desde 120×30 y apilados por debajo, en nueve tamaños | Regla 4 |
| p18, p19 | Ningún bloque está vacío, y SENSORES dice que no hay ninguno; el pie, con versión, commit y las dos versiones | Reglas 5, 7 y 10, AC-007 |
| p20 | Primera pantalla en 2 s: con datos, sin socket, con la cola llena y con un servidor mudo | AC-106, regla 6 |
| p21, p22 | Cada mensaje se ve en 1,5 s; en 10 s sin cambios salen menos de 2000 bytes, y ningún borrado de pantalla | Regla 6 |
| p23 | Una lista de WAN que no cabe lo dice | Evaluador |
| f11 a f13 | Más de 10 s sin mensajes: SIN DATOS, antigüedad que crece, lo último atenuado, reconexión y vuelta | Regla 3 |
| f14 | Con un mensaje cada 8 s nunca es viejo, ni se corta la conexión | Regla 3 |
| f15, f16 | Arranca sin `vanaheimd` y se recupera; un reinicio corto o un corte a mitad de mensaje no se notan | Regla 3 |
| f17 | Un intento cada 5 s, también si el servidor cierra según llega o después de contestar | Regla 3 |
| f18 | Un socket de otro usuario, de root o sin cuenta `vanaheim`: ni un byte, y nada suyo en pantalla | THR-027, regla 1 |
| f19 | Diez segundos de mensajes ilegibles son SIN DATOS | Evaluador |
| f20 | El reloj de pared salta una hora, dos y un día: nada cambia | Regla 3 |
| f21 | Dos Vör a la vez; cerrar uno no afecta al otro | AC-153 |
| f22 | Con teclas cada 0,4 s, SIN DATOS llega igual a los 10 s y la antigüedad no se reinicia | Reglas 3 y 7 |
| f23 | La cabecera es SIN DATOS y el resumen, de hace más de 60 s: las WAN van atenuadas | ADR-0002, punto 5 |
| m11 | 18 mensajes ilegibles, uno por caso: sigue el anterior y se dice; con el siguiente bueno deja de decirse | Regla 9 |
| m12, m13 | Campos desconocidos en todos los niveles; cada parte y campo del resumen a null | Regla 9, contrato |
| m14, m20 | Doce textos con órdenes para la terminal o caracteres invisibles, en todos los campos que son texto y en dos tamaños | AC-114, regla 9 |
| m15 | Títulos larguísimos, de doble ancho, con acentos sueltos, de derecha a izquierda, vacíos: nada se sale de su bloque | Regla 5 |
| m16, m17 | Casi 512 KiB; a 300 trozos; 151 mensajes de golpe; mensajes sin parar mientras se pulsa `q` | Reglas 7 y 9 |
| m19 | Un título que cabe se ve entero, en cuatro tamaños | Regla 5 |
| t11 | `q`, Ctrl+C, SIGTERM, SIGHUP y SIGINT en cuatro situaciones | AC-107, regla 8 |
| t13 | SIGTERM y SIGHUP en 17 arranques, seis de ellos justo al cambiar los modos | Regla 8 |
| t14 | La sesión se corta, también con la terminal atascada: termina en 3 s | Regla 8 |
| t15 | Un pánico en el hilo que dibuja y en el que lee el socket | Regla 8 |
| t16, t17 | Las demás teclas no hacen nada; una secuencia a medias no congela la pantalla | Regla 7 |
| t18 | Tamaños raros (0×0, 1×1, 500×200), en ráfaga y de partida: al final, la misma pantalla que nacida así | Regla 8 |
| t19 | Una terminal que deja de leer 4 s | Regla 8 |
| t20, t21 | Sin terminal, y con argumentos (`vor -c orden`): error y nada más | Evaluador, ADR-0003 |
| t22 | `q`, Ctrl+C y las tres señales con la terminal llena: en reposo, con algo que pintar y con la salida detenida | Regla 8 |
| t23 | Los dos pánicos con la terminal llena, y con la salida detenida | Regla 8 |
| t24 | Muere la shell que lanzó a Vör y la de fuera recupera la terminal: termina solo, sin gastar CPU | Regla 8 |
| t25 | SIGSTOP, otros modos y texto ajeno en la pantalla, y SIGCONT: vuelve al modo raw y repinta | Reglas 7 y 8 |
| t26 | El tamaño cambia y vuelve al de antes, sin pausa: se repinta igual | Regla 8 |
| r11 | El `vanaheimd` de verdad, dos sesiones, `kill -9` y vuelta | Reglas 1 y 3 |
| r12 | `vor --version`: el commit del que se compiló, tras otro commit y sin `.git` | AC-007, regla 10 |
| e11 a e16, m18 | El crate, sin `unsafe`, red ni procesos, sin direcciones reales; el propio oráculo y la terminal de prueba | AGENTS.md |

### Lo que decidió el evaluador

X1 no lo decía, o admitía dos lecturas. **Validadas por Jeremi en CP-2.1 el 2026-12-28:**

1. **Los 10 s se cuentan desde el último mensaje que se pudo leer** (f19). Si solo llegan mensajes ilegibles, a los 10 s es SIN DATOS.
2. **Son ilegibles** (m11) un `v` que no es 1, otro `tipo`, un estado de cabecera desconocido, un mensaje sin cabecera, un resumen que no es un
   objeto y uno de más de 512 KiB. **No lo son** los null ni los campos de más (m12, m13).
3. **Cuando la cabecera dice SIN DATOS, el estado anterior no se escribe,** ni atenuado (f11). Las WAN y sus incidentes sí siguen.
4. **Un corte no se anuncia antes de los 10 s** (f16): lo último sigue siendo reciente.
5. **Si el mensaje llega sin resumen, no se conservan las WAN del anterior** (p16).
6. **Se enseñan todos los incidentes de una WAN, y también los de una WAN que no está en la lista** (p15).
7. **Lo que no cabe en el bloque de red se dice con `+N`** (p23).
8. **Antes del primer mensaje, la cabecera dice SIN DATOS** (p20, f15).
9. **Entre dos intentos de conexión pasan de 4 a 7 s,** contados de un intento al siguiente (f17). Con un servidor que acepta y calla, hasta 11,5 s (f13).
10. **`Q`, Alt+q y Ctrl+Q no salen** (t16). `q` y Ctrl+C dan código 0; con una señal el código no se fija.
11. **Vör termina en 2 s** con una tecla o una señal (t11), y en 3 s si la terminal desaparece (t14).
12. **Un pánico en cualquier hilo termina el programa,** con la terminal restaurada, la causa a la vista y código distinto de 0 (t15).
13. **Sin terminal en la entrada o en la salida:** un error en stderr, código distinto de 0 y nada en la salida (t20).
14. **Cualquier argumento que no sea `--version` es un error** (t21). `vor` es la shell de una cuenta: `vor -c orden` no ejecuta nada.
15. **Control barato de recursos:** menos de 30 MB (AC-010) y del 10 % de un núcleo, en el contenedor. No sustituye a la medida en el Pi (T-006).
16. **«Solo se redibuja lo que cambia»** son menos de 2000 bytes en 10 s sin nada nuevo, a 240×67, y otro tanto para cambiar un título (p22).

Añadidas tras la revisión independiente del código (a848e9c). **Validadas por Jeremi en CP-2.1 el 2026-12-28:**

17. **«Invisibles» son los `Default_Ignorable_Code_Point` de Unicode,** no solo los de formato (m14, m20): también el relleno del hangul
    (U+3164, U+115F, U+1160, U+FFA0), los selectores del mongol y U+034F. Se quitan sin dejar hueco. Con ellos se va el que une los emojis
    compuestos, que se ven separados.
18. **Un título solo se corta si no cabe** (m19). Se exigen enteros 90 caracteres con 119 y 240 columnas, 40 con 120×40 y 50 con 80×24, en
    una línea o en varias.
19. **Con la terminal llena o detenida, Vör termina en los mismos 2 s** y deja los modos (termios) como estaban (t22, t23). Lo que se quede a
    medias en la pantalla no se fija: no hay forma de escribir en ella.
20. **Si la terminal pasa a ser de otro programa, Vör termina solo** en 3 s y puede decir por qué (t24).
21. **Con la cabecera en SIN DATOS y el resumen de hace más de 60 s, las WAN y sus incidentes van atenuados** (f23), aunque `vanaheimd` conteste.
    Con un resumen de menos de 60 s y Nornas fallando, no se fija. Lo fija la decisión 19 de T-021.

### Sin fijar y sin prueba

- **Sin fijar:** cómo se escribe la antigüedad a partir del minuto, si se enseña el motivo de la cabecera, qué dice el bloque de red cuando no
  hay WAN, y el código de salida con una señal.
- **AC-110** (la antigüedad del resumen de Nornas cuando `vanaheimd` sí contesta): X1 solo habla de la del último mensaje. Queda para T-023.
- **Parar Vör y seguir con `bg`,** o que la shell deje la pantalla normal mientras está parado.
- **La consola de verdad** (tty1, su tipo de letra y sus 16 colores), una sesión de ssh real y el tiempo de arranque en el Pi: a mano, T-026 y T-006.
- **`kill -9`** deja la terminal como esté: lo excluye la regla 8.

## T-021 (HIG-295): los bloques RED y NODOS Y SERVICIOS

Qué dice Vör de cada WAN, del túnel PIA y de cada nodo. Cubren **AC-102**, **AC-103** y las once reglas de la X1 de T-021 (Jeremi,
2026-12-28), y repasan **AC-114** con los datos nuevos. Las escribió el evaluador antes de que existiera el código. **El implementador no las edita.**

```sh
python tests/aceptacion/US-010/ejecutar_t021.py -v
```

Las variables son las de T-020. Tarda alrededor de un minuto con `VANAHEIM_CACHE_CARGO`; la primera vez se suma la compilación.

T-021 son tres piezas. Las de `vanaheimd` están en [`../US-011/`](../US-011/README.md) (`prueba_t010_nodos.py` y las que recorren el esquema), y
las del resumen de Nornas, en yggdrasil, `deploy/nornas/tests/hlidskjalf.test.mjs`.

### Interfaz que se comprueba

Solo lo que hace falta para leer la pantalla. Los símbolos, los colores exactos, las cabeceras de columna, los separadores, cuántas líneas ocupa un nodo y el
reparto del espacio quedan libres.

- **Una WAN** ocupa una línea que empieza por su nombre, con una marca delante o sin ella. Detrás, en este orden: ruta, pérdida,
  latencia, bajada, subida, mínimo y antigüedad de la medida. Las cifras pueden llevar decimales, con punto o con coma.
- **PIA** ocupa otra línea que empieza por `PIA` y dice `arriba` o `caído`, y cuántos equipos.
- **Un nodo** empieza en la línea que empieza por su nombre y llega hasta el nodo siguiente. En este orden: CPU, RAM, temperatura, disco, servicios, respaldo y
  actualización. El punto de montaje va delante o detrás del dato del disco.
- **Antigüedades:** número y unidad (`s`, `min`, `h`, `d` o `días`), redondeadas como sea: `62 min` y `1 h` valen para 3720 s.
- **Palabras fijas,** de las reglas: `N de M`, `sin montar`, `sin respaldo`, `no responde` y `—` (solo para lo que falta).
- **El color de una WAN o de PIA** es el que hay desde el principio de su línea hasta el final de su nombre: vale colorear la marca, el nombre o los dos.
  **El de una cifra** es el de la cifra. Rojo, ámbar y verde se reconocen por el tono, en 16 colores, en 256 o en RGB. Lo sano va en verde o sin color.
- **Sin color** también se distingue cada nivel: quitando las cifras, el texto no es el mismo. En un nodo vale marcar la cifra o el nodo entero; en una
  WAN, una velocidad lenta tiene que llevar su propia marca, porque la WAN sigue sana (regla 3).

### Casos

| Pruebas | Qué comprueban | Regla |
|---|---|---|
| w11 | La fila entera y en orden, con sus incidentes debajo, en cuatro tamaños | 1, AC-102 |
| w12 | En ruta, fuera de ruta y sin saberlo | 1, 10 |
| w13 | Pérdida de 0,9, 1 y 1,1 %; latencia de 199, 199,9, 200 y 201 ms; fuera de ruta | 2 |
| w14 | Mientras mide, y a los 0, 329, 330 y 331 s; caída y fuera de ruta, aunque mida | 2 |
| w15 | Caída: en rojo y sin las cifras que traiga el resumen | 2 |
| w16, w17 | Una unidad por debajo, igual y por encima del mínimo; solo esa cifra; sin mínimo; mínimos distintos | 1, 3 |
| w18 | Cada nivel de una WAN y de sus cifras se lee sin color | X1 de T-020, 5 |
| w19, w21 | Cada campo sin dato, todos, ninguna WAN y Mimir caído | 10 |
| w20, w22 | PIA en diez situaciones, y sin `pia` en el resumen | 4, 10 |
| n12 | El orden, los hosts de más, delante o detrás, y los que faltan | 5 |
| n13 | 79, 79,9, 80, 81, 89, 89,9, 90 y 91 °C, y 0 | 6 |
| n14 | CPU y RAM al 100 y al 0 %, sin color | 6 |
| n15 | Libre: 10,1, 10, 9,9, 3,1, 3, 2,9 y 0 %. El más lleno por porcentaje, uno sin montar, sin tamaño, con tamaño 0 y ninguno | 6, 10 |
| n16 | Servicios: todos, uno caído, dos, todos caídos, uno sin dato y ninguno | 7, 10 |
| n17 | Respaldo de 0, 25, 26 y 27 h, el más atrasado de varios, ninguno, uno sin fecha, y vanaheim | 8 |
| n18 | Actualización de 15 días y un segundo antes y después; fallida; sin ninguna correcta | 9 |
| n19 | Cada dato que falta, un nodo sin ninguno, con Mimir y sin él; Thor callado; cada parte a null y un `vanaheimd` sin los campos nuevos | 10 |
| n22, n16, n19 | A un nodo le falta un dato, o todos sus servicios están sin dato: ni verde ni aviso; `sin respaldo` en vanaheim no cuenta | 10 |
| n20, n21 | `no responde`; datos de 299, 300 y 301 s, y de horas, en los tres nodos | 10 |
| s11, s13 | En ocho tamaños cabe todo, sin `+N` ni ningún color de aviso; con dos fallos, también en 80×24 | 11 |
| s12 | Cuarenta servicios caídos, dieciséis equipos o veintiuna WAN: lo que falla se ve, y `+N`. También por debajo de 80×24 y tras pasar por tamaños diminutos | 11 |
| s14, s15 | Nombres con órdenes, invisibles, de 300 caracteres, de doble ancho y vacíos, en WAN, servicios, hosts y puntos de montaje, sin tapar las cifras de su fila; cifras negativas o enormes | AC-114 |
| s16 | SIN DATOS, porque lo dice la cabecera y por 11 s de silencio: todo atenuado y sin color de nivel | X1 de T-020, 3 |
| s19 | SIN DATOS porque calla Gjallarhorn, con el resumen de hace 0, 59, 60 y 61 s, y sin edad | ADR-0002, 5 |
| s20 | El color de `+N`: con algo rojo, ámbar, sano o sin dato escondido, y con SIN DATOS | 11 |
| s21 | En 80×17, 80×19 y 100×17, las dos WAN, el túnel y los tres nodos, todos fallando | 11 |
| s17 | Con tres estados y todo caído, la cabecera dice lo mismo. Se comprueba además en todas las series | 11 |
| s18 | Con el `vanaheimd` del árbol: los campos nuevos llegan de Nornas a la pantalla | AC-102, AC-103 |
| e21 a e24 | Sin direcciones reales; los resúmenes cumplen el esquema; el lector de colores y de filas lee bien | AGENTS.md |

### Decisiones de T-021

Las reglas no lo decían o admitían dos lecturas. **Validadas por Jeremi en CP-2.1 el 2026-12-28,** con el color de la 8 y la 18, que añadió él:

1. **Fuera de ruta es ámbar también mientras Sleipnir mide** (w14). La excepción de la regla 2 solo tapa la pérdida y la latencia, como en la tablet.
2. **A los 330 s justos la medición ya no tapa nada** (w14): 329 sí, 330 no, como en la tablet.
3. **Si el mínimo de bajada y el de subida no son iguales, se ven los dos** (w17). La regla 1 habla de «mínimo», en singular, y hoy coinciden.
4. **PIA con el desvío parado y cero equipos no es ámbar** (w20): nadie sale sin pasar por el túnel. Sin dato del desvío, no va en verde.
5. **El disco enseña lo ocupado,** como el boceto, y los umbrales miran lo que queda libre (n15). Con el 10 % justo libre no hay aviso, y con el 3 % justo es ámbar.
6. **Un servicio sin dato** no cuenta como bueno ni como caído: `7 de 8`, sin rojo y sin nombre (n16).
7. **Sin ningún respaldo,** midgard y nidavellir dicen `—` y vanaheim `sin respaldo` (n17). Si vanaheim trae uno, se enseña, sin esperar a T-064.
8. **Un respaldo que nunca salió bien es el más atrasado** (n17): `—` en ámbar, como en la tablet, aunque haya otro reciente.
9. **«Los de Bragi y Zitadel no entran»** no lleva filtro ni prueba: publican otra métrica y no llegan al resumen.
10. **A los 15 días justos no hay aviso** (n18), y un segundo después sí, como la alerta `ActualizacionAtrasada`.
11. **Si la última actualización falló y no se sabe de ninguna correcta,** `—` en ámbar (n18).
12. **Un host de la casa que no viene en el resumen conserva su línea,** con `—` (n12). Los demás hosts salen detrás, en cualquier orden.
13. **`no responde` va en rojo,** como en la tablet, y solo con `up` a 0 (n20). Midgard no tiene `up`: si Thor calla, dice `—` y vale la 18.
14. **Un nodo con datos viejos pierde los colores de nivel,** aunque tenga servicios caídos (n21): es lo que pide «atenuado». Sus nombres siguen. La antigüedad puede ir en ámbar.
15. **Entre lo que falla, lo rojo va antes que lo ámbar** (s12). La regla 11 solo separa lo que falla de lo sano. Muchos servicios caídos en un nodo no esconden a otro nodo que falla.
16. **`+N` también en NODOS Y SERVICIOS** cuando no cabe todo (s12).
17. **`pia` o `actualizacion` a `null`** son una parte mal formada y quedan incompletas (US-011, p27 y p56). Un Nornas anterior no las manda, y eso no lo es.
18. **Un nodo sin la hora de Thor** (`thor_hace_s` a `null`) **va marcado en rojo si Mimir funciona** (`fuentes.mimir` a `true`), como en la tablet: es
    el caso de midgard callado, que no tiene `up` (n19, n20, s12). No dice `no responde`, y lo que falta sigue siendo `—`. Se lee también sin color. Con Mimir
    caído, o sin saberse cómo está, no se marca (n19). Un host que no viene en el resumen, tampoco: conserva su línea con `—` (n12).

Añadidas tras la revisión independiente del código. **Validadas por Jeremi en CP-2.1 el 2026-12-29:**

19. **Con la cabecera en SIN DATOS manda la edad del resumen** (s19): de 0 a 60 s los bloques conservan sus colores; con más de 60, o sin edad, van
    atenuados. Pasa cuando cae Gjallarhorn y Mimir sigue. Cierra lo que la decisión 21 de T-020 dejó sin fijar.
20. **Un respaldo que nunca salió bien llega en `hosts[].respaldos`** con sus fechas a `null`, porque Thor publica su resultado a 0 aunque no tenga fecha
    (yggdrasil, `hlidskjalf.test.mjs`). Los de midgard no cambian: los pinta la tablet. Por eso, uno de midgard que nunca salió bien sigue sin verse en Vör.
21. **Una WAN por debajo de su mínimo cuenta como fallo cuando falta sitio** (s12): va antes que las sanas, y `+N` en ámbar si la esconde. Su nombre sigue sin
    ir en ámbar (regla 3).
22. **Un nodo al que le falta un dato no lleva la marca de sano** (n16, n19, n22), ni la de aviso si no le falla nada. Un solo servicio sin dato ya cuenta. Si falta
    sitio, va después de lo que falla y antes que lo sano (s12). El `sin respaldo` de vanaheim no es un dato que falte.
23. **`+N` lleva el color de lo peor que esconde** (s20), también si son incidentes. Con SIN DATOS atenuado, ninguno.
24. **Con poco alto, los títulos de columna ceden su línea** a lo que falla (s21): en 80×17 caben las dos WAN, el túnel y los tres nodos.
25. **La antigüedad de un respaldo va en horas o en días** (n17), que es lo que se sabe. Con `hace_h` a 0 valen `0 h`, `<1 h` y `menos de 1 h`; ni segundos ni minutos.

### Cambios en las pruebas de T-020

- **p18:** decía que `NODOS Y SERVICIOS` está sin contenido. Ahora solo lo exige en `ALERTAS` y `SENSORES`, hasta T-022 (más abajo).
- **m15:** exigía que los otros tres bloques no cambiaran con un título larguísimo. NODOS tiene ahora datos y puede ceder líneas, así que en él se comprueba que
  no aparece el título. En los otros dos sigue igual.

### Sin fijar y sin prueba

- **Sin fijar:** el color del nombre de un nodo, si `host` a `null` marca a midgard, si un nodo que no responde enseña lo último que se supo, qué se recorta por debajo de 80×24, y cómo se escriben cifras imposibles.
- **La tablet** tiene además un aviso los 15 minutos siguientes a un arranque. Las reglas no lo mencionan y no se comprueba.
- **La consola de verdad,** con sus 16 colores y su tipo de letra: que los símbolos elegidos existan en ella se mira a mano (T-026).

## T-022 (HIG-296): los bloques ALERTAS y SENSORES, y los datos viejos

Qué dice Vör de cada incidente, aviso y silenciada, qué se queda cuando no cabe todo y cómo se ve un resumen viejo. Cubren **AC-104**, **AC-105** (solo «sin
sensores, el bloque lo dice»), **AC-111** y las diez reglas de la X1 de T-022 (Jeremi, 2026-12-29), y repasan **AC-114** con los textos nuevos. Las escribió el
evaluador antes de que existiera el código. **El implementador no las edita.**

```sh
python tests/aceptacion/US-010/ejecutar_t022.py -v
```

Las variables son las de T-020. Tarda alrededor de un minuto con `VANAHEIM_CACHE_CARGO`; la primera vez se suma la compilación.

### Interfaz que se comprueba

Solo lo que hace falta para leer la pantalla. Los símbolos, los colores exactos, las columnas, dónde va cada cosa dentro de una entrada y el reparto del espacio
quedan libres.

- **Una entrada** (incidente, aviso, silenciada o contador) empieza en la línea que empieza por a qué afecta, con una marca delante o sin ella, y llega hasta la
  entrada siguiente, el rótulo o el `+N`. A qué afecta es su `id`. Con `host`, se leen los dos en la entrada; si el host va delante, el `id` va en esa misma línea.
- **El color de una entrada** es uno solo en todas sus líneas, rojo o ámbar, o ninguno. Vale colorear una parte y dejar el resto sin color.
- **El título** se lee en orden, con las palabras enteras. En medio puede ir la antigüedad, al final de la primera línea.
- **Las antigüedades y lo que le queda a un silencio:** número y unidad (`s`, `min`, `h`, `d` o `días`), detrás del nombre y redondeadas como sea. Lo que
  le queda a un silencio no lleva `hace` delante.
- **`+N` de un incidente** va dentro de su entrada. **`+N` de lo que no cabe** abre la última línea del bloque y cuenta entradas, no líneas.
- **El rótulo de las silenciadas y los contadores** es una línea con `silenciad…` u `observación`. Lo que va aparte está debajo.
- **Un título cortado** lleva `…` o `...` detrás de la última palabra entera, salvo la excepción de la decisión 28.
- **Un equipo acortado** es su principio con `…` o `...` detrás. Solo se admite en una entrada a la que le puede faltar sitio.
- **Palabras fijas,** en mayúsculas o minúsculas: `sin incidentes` (en verde), `no se sabe`, `Gjallarhorn no responde`, `Mimir no responde` (en el título o dentro de RED
  y de NODOS Y SERVICIOS, y no en ALERTAS), `sin sensores dados de alta` y `—` (solo para lo que falta).
- **`hace N`** de un resumen viejo va en la línea del título de `RED`, `NODOS Y SERVICIOS` y `ALERTAS`. **Atenuado** es con otro estilo que con datos recientes
  y sin ningún color de nivel.

### Casos

| Pruebas | Qué comprueban | Regla |
|---|---|---|
| a11 | Los dos incidentes del boceto, y una entrada de cada clase, en cuatro tamaños | 1, 2, 3 |
| a12 | Diez entradas en tres órdenes de llegada, con horas de otras zonas que como texto se ordenarían mal: siempre se ve lo mismo | 2, AC-104 |
| a13 | La gravedad se lee también sin color; una desconocida, vacía o ausente | 1 |
| a14 | Una alerta, dos, cuatro y doce; los impactos no cuentan; la lista vacía o a null | 1 |
| a15 | Solo avisos, uno de ellos `critical`: `sin incidentes` en verde y los avisos sin color | 2, 4 |
| a16 | Una WAN, un equipo, un servicio con host y sin él, una colección, y el mismo servicio en dos equipos | 1 |
| a17 | La entidad, el título o la alerta a null, ausentes o en blanco: no se pierde ese incidente ni los demás | 1 |
| a18 | Silencios de días, horas y minutos; vencidos; sin final, con uno ilegible o sin el silencio; contadores y un origen desconocido. El comentario no sale | 3 |
| a19, a19b | Diez resúmenes sin incidentes, en dos tamaños: Gjallarhorn responde, calla o no consta; Mimir caído; listas a null. Sin resumen, sin autorización y sin `vanaheimd` | 4 |
| a20 | Los incidentes de una WAN están en los dos bloques; sus avisos y silenciadas, solo en ALERTAS | 6 |
| a21 | Mimir caído, con datos y sin ellos, y sin saberse, en tres tamaños: ALERTAS no cambia | 8 |
| a22 | Textos con órdenes, invisibles, de 300 caracteres y de doble ancho en cada campo, en tres tamaños | AC-114, 10 |
| a23 | Con el `vanaheimd` del árbol, de Nornas a la pantalla | AC-104 |
| h11 | Doce formas de escribir la misma hora, y fin de mes, de año y los febreros de 28 y 29 días | 5 |
| h12 | Trece horas que no se pueden leer: `—`, y detrás de las que sí | 5 |
| h13 | Incidentes que empiezan después de la hora del resumen | 5 |
| h14 | El resumen sin su hora, y con horas imposibles | 5 |
| h15 | Mensajes nuevos con un resumen de hace 0 s a 3 días: la antigüedad suma lo que ha pasado | 5 |
| h16, h17 | El tiempo corre sin mensajes, ni atrasado ni adelantado en ningún fotograma; y el reloj del Pi salta dos horas, tres días atrás y tres meses | 5 |
| h18, h18b, h18c | El resumen de hace 0, 25, 59, 60, 61 y 75 s, 15 min, 1 h, 5 h y 3 días; sin saberse su edad; y uno que cumple los 60 s entre dos mensajes. Al volver, como antes | 7, AC-111 |
| h19 | Más de 10 s sin mensajes, con el resumen reciente y con uno que ya tenía 40 s | 7, AC-111 |
| h20 | Atenuado y sin sitio: `+N` cuenta lo mismo y va sin color | 7, 9 |
| c11 | SENSORES lo dice en siete tamaños y con dos líneas en 80×24, vaya como vaya lo demás | 9, AC-105 |
| c12 | Doce listas, de hasta 42 entradas y con lo más grave llegando el último, en siete tamaños: qué se queda, qué cuenta `+N`, su color, qué título se corta y que no sobren líneas | 9, 10 |
| c13 | 80×24 con todo mal: las dos WAN, el túnel, los tres nodos y de 2 a 40 incidentes | 9 |
| c14 | Un bloque a tope y los demás no, en los dos sentidos | 9 |
| c15 | Títulos de 20 a 120 caracteres enteros en siete tamaños, y palabras más largas que una línea | 10 |
| c16 | Un nombre o un host de 100 caracteres no tapa el título, el `+N` ni la antigüedad | 1 |
| c17 | El color de `+N` en 80×24: rojo, ámbar y ninguno | 9 |
| c18, c19 | Tras pasar por doce tamaños, la pantalla de uno nacido así; por debajo de 80×24, lo más grave sigue ahí | 9 |
| e31 a e36 | Sin direcciones reales; los resúmenes cumplen el esquema; la lectura de ALERTAS acepta lo bueno y rechaza dieciséis defectos | AGENTS.md |

### Decisiones de T-022

Las reglas no lo decían o admitían dos lecturas. **Validadas por Jeremi en CP-2.1 el 2026-12-29:**

1. **Una gravedad que no se conoce, o que falta, va en ámbar** (a13), mezclada por antigüedad con los `warning`. Un incidente siempre cambia el estado global.
2. **Una hora de inicio que no se puede leer** dice `—` y va la última de su gravedad (h12).
3. **Un incidente que empieza después de la hora del resumen** acaba de empezar: 0 s, y es el más nuevo (h13).
4. **Los avisos se ordenan solo por antigüedad** (a12), sin mirar su gravedad, y enseñan a qué afectan, el título y desde hace cuánto (a15).
5. **Un servicio con host enseña los dos** (a16): el mismo servicio puede estar en dos equipos.
6. **Los impactos no suman en `+N`** (a14): solo las alertas del incidente.
7. **Un silencio vencido** que aún llega en el resumen no dice que le quede tiempo ni un número negativo (a18). Sin su final, `—`.
8. **Un hallazgo de un origen desconocido** va con las silenciadas (a18): se ve, y no alarma.
9. **Si no consta si Gjallarhorn respondió, o la lista de incidentes llega a null,** `no se sabe`, sin verde y sin afirmar que no responde (a19). Igual con
   Mimir: `Mimir no responde` solo con `false` (a21).
10. **Con avisos o silenciadas y ningún incidente,** se dice `sin incidentes` y se enseñan (a15, a18).
11. **`hace N` del título es la edad de los datos** (h18, h19): la que dijo `vanaheimd` más lo que ha pasado, no el tiempo sin mensajes. A los 60 s justos aún no es viejo.
12. **La edad sigue corriendo entre dos mensajes** (h18c): un resumen que llega con 53 s se atenúa a los 8 s, sin esperar a otro mensaje.
13. **Un resumen del que no se sabe la edad** se atenúa y no dice cuánto (h18b).
14. **Primero una línea para cada incidente y luego los títulos largos** (c12): un título se corta antes que esconder otro incidente, aunque el largo sea crítico y el
    otro ámbar. En cambio, un título de incidente se ve entero antes que ningún aviso ni silenciada.
15. **Si ALERTAS esconde algo, ningún bloque tiene líneas sin usar** (c12). Con dos columnas se le pide solo a SENSORES, que está en la misma.
16. **Con los cuatro bloques fallando en 80×24** se ven las dos WAN, el túnel, los tres nodos, el incidente más grave y el `+N` de cada bloque (c13).
    El detalle de una WAN cede antes que el túnel: ese incidente ya está en ALERTAS.
17. **La regla 10 vale en ALERTAS.** RED sigue como en T-021.
18. **Un título cortado termina en `…`, detrás de una palabra entera** (c12). Solo se parte una palabra que no cabe en una línea, y sin perder nada de ella (c15).
    **Excepción** (Jeremi, 2026-12-29): la primera palabra también se parte si solo así se ve en qué equipo es (decisiones 28 a 31).
19. **Un nombre larguísimo se recorta** antes que tapar el título, el `+N` o la antigüedad (c16).

### Cambios en las pruebas de T-020 y T-021

Chocaban con la X1 de T-022. Lo demás sigue igual:

- **p18** (T-020): exigía `sin contenido` en ALERTAS y SENSORES. Ahora ningún bloque lo dice, ALERTAS enseña el incidente del ejemplo y SENSORES dice que no hay ninguno.
- **m15** (T-020): exigía que ALERTAS no cambiara con el título de un incidente. Ahora lo enseña, así que se comprueba que se ve su principio en RED y en ALERTAS.
  SENSORES sigue sin poder cambiar.
- **s11 y s15** (T-021, `otros_bloques`): donde pedían `sin contenido` en los dos bloques, piden `sin incidentes` y `sin sensores dados de alta`.
- **n19** (T-021): `no responde` sigue prohibido en NODOS para un nodo sin datos, pero ya no cuenta el de `Mimir no responde`, que lo pide la regla 8.

### Los dos huecos (2026-12-29)

Dos comportamientos que Jeremi aprobó el 2026-12-29, con los bloques ya escritos. Las pruebas están en `prueba_t022_huecos.py`, van con las demás de T-022
y se escribieron antes que el código.

1. **Incidentes ilegibles.** Si `hlidskjalf.incompletas` lleva `incidentes` y aun así queda alguno en la lista, ALERTAS dice `puede haber más incidentes`.
   No afirma que falten: esa parte también cuenta como incompleta cuando a un incidente solo le falta un campo.
2. **La cabecera** pasa a SIN DATOS a la vez que los bloques se atenúan, cuando el resumen pasa de 60 s entre dos mensajes. Vuelve con un resumen reciente.

**Interfaz.** La frase es `puede haber más incidentes`, en mayúsculas o minúsculas, en el título de ALERTAS o dentro del bloque: en una línea suya, en dos, o al
lado de otra cosa, como el `+N`. Las palabras del detalle de la cabecera no se fijan; solo lo que no puede decir (decisiones 25 y 26).

| Pruebas | Qué comprueban | Fuente |
|---|---|---|
| i11 | Cuándo sale la frase: con la lista incompleta, completa, vacía o a null, con otras partes incompletas, con Gjallarhorn caído y con datos viejos | Hueco 1 |
| i12 | Dieciséis listas en 80×24 y seis en 100×26 y 120×30: lo de c12 se cumple igual con la frase delante, también con los cuatro bloques fallando | Hueco 1, regla 9 |
| i13 | En 50×18, lo más grave sigue ahí | Hueco 1 |
| i14 | Con el `vanaheimd` del árbol, que quita de la lista un incidente sin `id` | Hueco 1 |
| i15 | Los mensajes cumplen el contrato, y la lectura encuentra la frase en cinco sitios | Evaluador |
| k11 | La cabecera con un resumen de 60 y 61 s, sin edad, omitido, sin autorización y cuando ya dice SIN DATOS `vanaheimd` | Hueco 2 |
| k12 | Un resumen que llega con 55 s: cada fotograma, hasta que cambia y cuando vuelve | Hueco 2 |
| k13 | Además, más de 10 s sin mensajes | Regla 3 de T-020 |

**Decisiones 20 a 27, validadas por Jeremi en CP-2.1 el 2026-12-29:**

20. **La frase sale solo si `incompletas` lleva `incidentes` y queda alguno en la lista** (i11). Con otras partes incompletas, no. Con la lista vacía o a null
    sigue diciendo `no se sabe`, sin la frase. También sale si Gjallarhorn no responde y aun así llegan incidentes.
21. **La frase no lleva color de nivel** (i11, i12), como `no se sabe`: no se sabe si hay más, ni de qué gravedad. Con datos viejos sigue ahí, atenuada.
22. **Desde 80×24 la frase se ve siempre** (i12). Le ceden el sitio los títulos largos, los avisos, las silenciadas y, si hace falta, un incidente, que pasa a
    contarse en `+N`. No le ceden el más grave ni el propio `+N`, que cuenta entradas y no la frase. Por debajo de 80×24 la frase puede faltar (i13).
23. **Con más de 60 s, SIN DATOS diga lo que diga el mensaje** (k11, k12), contando como en los bloques: a los 60 s justos aún no. Vale también si el resumen
    no cabía en el mensaje (`resumen_omitido`), porque el estado sale de él.
24. **Un resumen sin `edad_s` se da por viejo también en la cabecera** (k11), como en la decisión 13. Si no llega ni el resumen ni su edad, manda lo que diga
    el mensaje, y `sin autorización` no cambia.
25. **SIN DATOS se ve igual lo diga `vanaheimd` o lo diga Vör** (k11), **y el motivo del estado anterior no se escribe** (k11, k12): «falla wan2» al lado de
    SIN DATOS se leería como actual. Si es `vanaheimd` quien manda SIN DATOS, su motivo sigue a la vista: dice qué falla.
26. **Mientras lleguen mensajes, la cabecera no habla del último mensaje ni dice que `vanaheimd` no responda** (k11, k12). Si dice `hace N`, es la edad del
    resumen, y no lo que hace del último mensaje, que es lo que dice la interfaz de T-020 para cuando no llegan.
27. **Con más de 10 s sin mensajes manda la regla 3 de T-020** (k13), aunque además el resumen sea viejo: `hace N s` es lo que hace del último mensaje.

**Sin fijar:** el sitio de la frase, su marca, las palabras del detalle y si con la cabecera ya en SIN DATOS se avisa de un corte de menos de 10 s.

### El equipo antes que una palabra entera (2026-12-29)

Con unas 120×30 y doce incidentes o más, cada uno se queda en una línea estrecha. Si el mismo servicio falla con el mismo título en dos equipos y el equipo no
cabe, las dos líneas se leen igual. Jeremi aprobó el 2026-12-29 una excepción a la decisión 18: cuando el equipo no cabe ni con la primera palabra entera, se
corta también esa palabra, por ejemplo `Conte… en mid…`. Si con palabras enteras el equipo cabe, aunque sea acortado, no se parte ninguna. Las pruebas están
en `prueba_t022_equipos.py` y se escribieron antes que el código.

| Pruebas | Qué comprueban |
|---|---|
| d11 | Siete listas de 12 a 24 entradas en 120×30, 126×31 y 140×30, con los límites justos: el equipo se ve donde cabe, y solo se parte una palabra donde hace falta. Se cumple además todo lo de c12 |
| d12 | Las mismas listas en 80×24, 119×40 y 200×30, donde hay sitio: la primera palabra entera, el equipo a la vista y ninguna palabra partida |
| d13 | La lectura acepta dieciocho líneas buenas y rechaza catorce con un solo defecto |

Lo que cabe se mide en la pantalla: desde donde empieza el título hasta la columna de la antigüedad, sin el `+N`. No se fija cuántas letras más se enseñan de la
palabra o del equipo cuando hay sitio para más de una forma de repartirlo.

**Decisiones 28 a 31, del evaluador, validadas por Jeremi el 2026-12-30 (CP-2.1):**

28. **Solo se parte la primera palabra, y solo si con ella entera el equipo no cabe ni acortado al mínimo** (d11, d12). No se parte para enseñar más letras del
    equipo, ni una segunda palabra detrás de una entera.
29. **De la palabra y del equipo quedan al menos tres letras** y su `…`, o enteros si son más cortos (d11, d13). Con menos no dicen nada. Tres letras bastan
    para distinguir midgard, nidavellir y vanaheim; dos equipos que empezaran igual no se distinguirían.
30. **Si ni así cabe, cede el equipo** y vale la decisión 18, con la palabra entera (d11, d13). El `+N` y la antigüedad no ceden, por la regla 1. Pasa en 120×30 con un
    nombre de catorce letras y `(+10)` o más, o con cualquier `+N` si además alguna antigüedad es como `hace 12 min`: ahí, dos equipos se pueden seguir leyendo igual.
31. **Vale igual para los avisos y las silenciadas que tengan equipo** (d11, con avisos). Jeremi habló de incidentes; el problema es el mismo.

### Las horas con el PC cargado (2026-12-29)

h16, h17, h18, h18c y k11 fallaban a veces sin ningún error de Vör, y h19 y k12 podían fallar por lo mismo. Con parones de alrededor de 1 s pasaban cuatro cosas: la foto
llegaba tarde y el resumen de 60 s ya tenía 61; el silencio podía haber vencido o no; los retrasos se sumaban hasta pasar de los 10 s sin mensajes, que es otra regla;
o la foto se hacía antes de que Vör hubiera podido repintar. Las reglas que se comprueban son las mismas. Cambia cómo se mide:

- **Se juzga la grabación y no la foto.** El banco graba cada byte con su hora: se mira lo que había en la pantalla en el instante que interesa, y todos los fotogramas.
- **Nada puede ir adelantado, haya la carga que haya.** Un equipo lento retrasa las cosas, pero no las adelanta. Se cuenta desde que empezó a mandarse el mensaje, y se
  exige en cada fotograma: ni un silencio vencido antes de tiempo, ni un resumen viejo antes de los 61 s, ni una antigüedad de más.
- **Lo que va atrasado tiene el mismo margen que antes,** más lo que duraron los parones de ese momento. Los mide el banco con un pulso cada 20 ms (`pulso`) y, sin
  carga, son 0. Otras pruebas (c11, c12, c15, c18, i13) aún pueden fallar con el PC muy cargado, si la foto se hace antes de que Vör pinte.
- **Si un fotograma puede estar a los dos lados del límite,** vale cualquiera de los dos, pero entero: con todo lo que va con él.

**Decisión 32, del evaluador, validada por Jeremi el 2026-12-30 (CP-2.1):**

32. **Un silencio que puede haber vencido ya o no** (h16, h17) vale tanto si dice que ha vencido como si dice lo que le queda, sin pasarse. Solo cuando el margen de la
    medida incluye el final. Sin carga eso solo ocurre en algún fotograma suelto: a los 3,5 s se exige que aún le quede, y a los 7,6 s, que ya no.

### Sin fijar y sin prueba

- **Sin fijar:** el orden entre silenciadas y contadores, el de dos incidentes de la misma hora, a qué bloque van las líneas que sobran, una fecha sin zona
  horaria, qué se enseña si Gjallarhorn no responde y aun así llegan incidentes, y las palabras de un resumen sin edad.
- **El tiempo real de silencio** se prueba hasta unos 14 s; las edades mayores las dice el mensaje.
- **La consola de verdad,** con sus símbolos y sus 16 colores, se mira a mano (T-026).

## T-023 (HIG-297): la cabecera con el sondeo local

Qué dice la cabecera de Vör cuando midgard o Yggdrasil no responden, de qué otros caídos avisa y qué causa da de un resumen viejo. Cubren **AC-121**, **AC-122**,
**AC-110**, **AC-112** y las diez reglas de la X1 de T-023 (Jeremi, 2027-01-01), y repasan **AC-114**. Las escribió el evaluador antes de que existiera el código.
**El implementador no las edita.**

```sh
python tests/aceptacion/US-010/ejecutar_t023.py -v
```

Las variables son las de T-020. Tarda alrededor de un minuto con `VANAHEIM_CACHE_CARGO`; la primera vez se suma la compilación. El contenedor está en la zona horaria
`Asia/Kolkata` (+05:30): una hora en UTC no se le parece, y su día cambia a otra hora.

### Interfaz que se comprueba

Solo lo que hace falta para leer la pantalla. Los símbolos, las demás palabras y dónde va cada cosa dentro de la línea quedan libres.

- **La cabecera** es lo que hay encima de `RED`: dos líneas, siempre.
- **Textos literales,** enteros y en cualquiera de las dos líneas: `midgard no responde (sondeo local)`, `midgard vivo, Yggdrasil sin responder`, `sin contacto desde que
  arrancó vanaheimd` y `puede ser la red del Pi`.
- **El color** es el de la frase, en la letra o en el fondo: rojo la primera y ámbar la segunda.
- **El último contacto** se lee `último contacto HH:MM, hace N`, o `último contacto DD/MM HH:MM, hace N` si no fue hoy. `N` lleva número y unidad (`s`, `min`, `h`, `d` o
  `días`), redondeado como sea.
- **Los avisos** van en la segunda línea. Nombran `nidavellir`, `DNS` o `internet`, en mayúsculas o minúsculas, con alguna palabra como `responde`, `responden` o `caído`.
  Cuando no toca avisar de uno, su nombre no sale en la cabecera.
- **Un resumen viejo** dice `hace N`, que es su edad. **Una causa cortada** es su principio con `…` o `...` detrás.

### Casos

| Pruebas | Qué comprueban | Regla |
|---|---|---|
| q11 | Las 64 combinaciones de ping, DNS y Nornas, con un resumen bueno, fallando, viejo, ausente y con 401. Nidavellir e internet pasan también por todos sus estados. Los bloques no cambian ni en el color | 1, 2, 3, 5, 6, 9, 10 |
| q12 | Con Nornas caído, otras tres situaciones: repite un resumen viejo, aún no hubo ninguna petición, y el resumen no cabía en el mensaje | 5 |
| q13 | Dieciocho combinaciones de avisos, escritas a mano. Un aviso no cambia la primera línea | 6 |
| q14, q15 | Doce cabeceras en 80×24, 100×26, 119×40, 120×30 y 240×67: nada fijo se corta | 10 |
| o11 | Diez horas escritas a mano: hoy, ayer por poco, el cambio de año, fin de febrero y hace una semana | 4 |
| o12 | De quién es el último contacto, con los tres en todos los órdenes, sin alguno y sin ninguno | 4 |
| o13 | Sin mensajes nuevos la hora no se mueve y `hace` sigue contando, ni atrasado ni adelantado | 4 |
| o14, o15 | El reloj del Pi salta dos horas, tres días atrás y tres meses; y arranca en 1970 | 4 |
| y11 | 59, 60 y 61 s con seis sondeos, también si el mensaje aún dice NORMAL | 1, 7, AC-110 |
| y12 | Un resumen que llega con 60 s y envejece a la vista, con cada fallo: edad y causa, distinta en cada uno | 7 |
| y13 | Las nueve causas de `vanaheimd` con edades de 61 s a 3 días y sin resumen, en 80 y en 120 columnas | 7, 10 |
| y14 | Un 401, con avisos, seguido de la caída de Nornas y de midgard, y la vuelta | 8, AC-112 |
| y15 | Más de 10 s sin mensajes después de midgard caído: nada del sondeo queda a la vista. Tampoco antes del primer mensaje | 1 |
| y16 | Un apagado entero y su vuelta, escritos a mano | 5 |
| x11 | `sondeo` ausente, null, vacío, de otro tipo o sin nada que se entienda: 23 formas | 10 |
| x12, x13 | Entradas rotas, repetidas, en otro orden y a miles; contactos negativos, enormes, con decimales y null | 10 |
| x14 | Un valor de `fallo` que Vör no conoce | 5 |
| x15 | Doce ataques a la terminal en el motivo, y motivos larguísimos, de doble ancho o vacíos | AC-114 |
| x16 | El token y las direcciones, metidos en campos de más, no salen en ningún byte | 8 |
| x17 | Los avisos del sondeo y el de un mensaje ilegible, a la vez en 80 columnas | 6 |
| r21 | Con el `vanaheimd` del árbol: se para Nornas, vuelve y luego responde 401 | 3, 4, 5, 8 |
| r22, r23 | Lo mismo si midgard y nidavellir desaparecen y vuelven, y si midgard no estuvo nunca | 2, 4, 6 |
| e41 a e46 | La tabla de la X1 a mano; los mensajes cumplen el contrato; sin direcciones reales; la lectura de la cabecera acepta nueve buenas y rechaza veintinueve con un defecto | AGENTS.md |

Se mira cada fotograma de cada mensaje, no solo el último. Si un fotograma puede estar a los dos lados de los 60 s, vale cualquiera de los dos, pero entero.

### Decisiones de T-023

Las reglas no lo decían o admitían dos lecturas. **Validadas por Jeremi en CP-2.1 el 2027-01-01:**

1. **Un ping o un DNS sin configurar no cuenta: decide el otro** (q11, e41). Si falta por medir, se espera; en los dos casos, si uno responde, midgard está vivo. Si no
   se sabe nada de ninguno, la cabecera no afirma nada de midgard y manda el resumen.
2. **El último contacto** (o12) es, con midgard caído, el más reciente de su ping, su DNS y Nornas: lo último que se supo de la máquina. Con midgard vivo es el de Nornas.
3. **Un resumen que no cabe en el mensaje** (`resumen_omitido`, con su edad) también es una petición que salió bien (q12).
4. **La hora es la local del Pi,** la que da `date`. Si el contacto no fue hoy, lleva el día delante: `último contacto 09/03 23:53, hace 12 min` (o11).
5. **«Hace» no depende del reloj del Pi** (o14). La hora sí: si el reloj salta, se corrige como tarde con el mensaje siguiente. Vör no puede saber que el reloj está mal;
   tras un corte de luz puede decir una hora falsa hasta que el Pi se ponga en hora (o15).
6. **«Puede ser la red del Pi» sale solo si tampoco responde nidavellir** (q13). Solo con midgard caído no hay motivo para sospechar de la red.
7. **Con midgard caído o Yggdrasil sin responder no se escribe el motivo del resumen** (q11): es de un estado que ya no se enseña.
8. **Un 401 no es una petición que salió bien:** si después cae Nornas, manda el sondeo (y14). A la vuelta puede tardar hasta 10 s en volver a `sin autorización`.
9. **De qué no se avisa** (q13): del ping de midgard caído con Nornas arriba, porque la lista de la regla 6 no lo incluye, ni de internet si solo falla un destino y el otro
   no está configurado o no se ha medido.
10. **Si es Vör quien ve que el resumen es viejo, la causa sale de `fallo`,** distinta en cada valor (y12). Nombra a Nornas, el token o la configuración. Con
    `fallo` a null, Nornas repite el mismo resumen. El motivo del estado anterior no se escribe (decisión 25 de T-022).
11. **Si la causa no cabe en 80 columnas,** se ven la edad y al menos sus 20 primeros caracteres, y termina en `…` (y13). Desde 120, las de `vanaheimd` se leen enteras.
12. **Una entrada del sondeo que no se entiende no se lleva a las demás** (x12), y el mensaje sigue siendo legible.
13. **Un `fallo` que Vör no conoce cuenta como fallo** (x14), para una sesión abierta que aguanta una actualización.
14. **Los avisos del sondeo y los de la conexión caben a la vez en 80 columnas** (x17). Para eso se puede acortar el texto de hoy, mientras diga `ilegible`.

### Cambios en las pruebas anteriores

Ninguna prueba de T-020 a T-022 choca con las reglas nuevas: todas mandan un sondeo con todo arriba. El banco (`banco_t020.py`) gana pasos, sin cambiar
los que había: parar Nornas o hacer que responda otro código, quitar y poner direcciones, responder al ping y al DNS dentro del contenedor, y poner el reloj a una hora.
`apoyo_t020.py` guarda además esa hora en el resultado.

### Sin fijar y sin prueba

- **Sin fijar:** en qué línea va el último contacto, el orden de los avisos, las palabras de cada causa, qué dice el último contacto con una cifra imposible (solo que no sea
  negativa) y qué vale si un destino llega repetido con estados distintos.
- **Un cambio de zona horaria o de hora de verano** con Vör en marcha.
- **La medianoche con Vör abierto:** el día puede aparecer con el mensaje siguiente, 5 s después.
- **Un apagado de verdad** de midgard, con sus tiempos, y la consola del Pi se miran a mano.
