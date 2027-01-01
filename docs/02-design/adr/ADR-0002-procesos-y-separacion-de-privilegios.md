# ADR-0002: Procesos separados por privilegio y sockets Unix con SO_PEERCRED

* **Estado:** accepted (Gate 1, Jeremi, 2026-12-25)
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 02-design
* **Versión:** 1.5.0
* **ID:** ADR-0002
* **Supersede / Superseded-by:** —
* **Controles OWASP afectados:** A01 (control de acceso), A04 (fallos criptográficos), A06 (diseño inseguro)
* **Requisitos:** AC-006, AC-142, AC-153, AC-205, AC-215, AC-442, RNF-101, RNF-106, RNF-107, THR-003, THR-004, THR-005

## Contexto

Vör corre a la vez en la consola física, donde cualquiera con el teclado la usa, y en sesiones ssh de Jeremi. Los
requisitos exigen varias cosas:

- que el proceso de Vör de la consola no pueda leer el hash del PIN (AC-215);
- que solo el servicio de energía toque los pines (AC-006 y AC-442);
- que solo el de acciones tenga las llaves ssh (AC-006);
- que varias sesiones de Vör convivan sin estorbarse (AC-153).

Con un solo binario que lo haga todo, Vör tendría los privilegios de lo más sensible.

## Decisión

1. **Un proceso por capacidad sensible, cada uno con su usuario de sistema** (ver la tabla de contenedores en
   [architecture.md](../architecture.md)):
   - `vor`: la TUI;
   - `vanaheim`: el núcleo, con el token de Hlidskjalf;
   - `vanaheim-acciones`: el PIN, las llaves y la auditoría;
   - `vanaheim-energia`: los pines GPIO;
   - `urd`: el puerto serie;
   - `vanaheim-gna`: la lectura del journal.
2. **Comunicación local por sockets Unix** en `/run/vanaheim/`, con JSON por líneas
   y un tamaño máximo de 8 KiB por mensaje, o 512 KiB en los que envía `vanaheimd`
   ([contrato IPC](../contratos/ipc-v1.schema.json)). Cada servidor:
   - lee el uid y el pid del cliente con `SO_PEERCRED`, que da el kernel y el cliente no puede falsificar;
   - decide con permisos de grupo y una lista de uids:

     | Socket | Modo | Grupo | uids admitidos |
     |---|---|---|---|
     | `estado.sock` | 0660 | `vanaheim-lectura` | `vor` y `jalcala` |
     | `acciones.sock` | 0660 | `vanaheim-actores` | `vor` y `jalcala` |
     | `energia.sock` | 0660 | `vanaheim-energia-cliente` (solo `vanaheim-acciones` y el propio servidor) | además, solo el uid de `vanaheim-acciones` (doble comprobación) |

     **Corrección del 2026-12-25** (CP-2.1 de T-004, decidida por Jeremi): con modo 0600 y dueño `vanaheim-energia`,
     `acciones` no podía ni conectarse. El grupo dedicado `vanaheim-energia-cliente` le da el permiso de conexión
     solo a `acciones`, y `SO_PEERCRED` sigue comprobando su uid. Por la misma revisión: `/dev/gpiochip0` llega al Pi
     como `root:gpio`, y una regla udev (T-071) lo pasa a `vanaheim-gpio` para que solo `energia` lo abra.

   - **El directorio** lo crea tmpfiles, no `RuntimeDirectory=`: es de root, con modo 1755 y una ACL que deja crear
     sockets solo a los tres servidores. El bit sticky impide que un servidor borre el socket de otro. Cada servidor
     pone a su socket el modo y el grupo de la tabla, y por eso su filtro de llamadas al sistema admite `@chown`.
   - **El cliente también comprueba al servidor:** antes de enviar nada, lee con `SO_PEERCRED` el uid del otro
     extremo y corta si no es el esperado (`estado.sock` de `vanaheim`, `acciones.sock` de `vanaheim-acciones`,
     `energia.sock` de `vanaheim-energia`). El bit sticky no basta: si `acciones` está caído, otro servicio puede
     crear antes un `acciones.sock` falso y recibir el PIN que teclea Vör (THR-027). Revisión del PR #8 de T-004,
     decidida por Jeremi el 2026-12-25.

3. **El origen de una acción lo decide `acciones`, nunca Vör.** El uid `vor` es la consola: pide PIN. Un uid de
   `vanaheim-actores` con una sesión de logind de tipo remoto, cuyo líder es `sshd`, es ssh: no pide PIN (AC-205). La
   huella de la llave se saca del evento `Accepted publickey` de sshd en el journal, por el pid del líder de la sesión.
   No se lee de una variable de entorno, que el cliente podría fijar. Cualquier otro caso se rechaza y se audita.
   Para leer la sesión del pid del cliente (`/proc/<pid>/cgroup`), `acciones` no lleva `ProtectProc=invisible`.
4. **Endurecimiento de systemd en cada servicio:**
   - `NoNewPrivileges=yes`, `ProtectSystem=strict`, `ProtectHome=yes` y `PrivateTmp=yes`;
   - `CapabilityBoundingSet=` vacío. El sondeo no necesita `CAP_NET_RAW`: el Pi ya permite el ping sin privilegios a
     todos los grupos (`net.ipv4.ping_group_range`, visto el 2026-12-27);
   - `RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6`, `SystemCallFilter=@system-service`;
   - `ReadWritePaths=` limitado a su directorio de `/var/lib`, `MemoryMax=` según la tabla y `Restart=on-failure`;
   - `DevicePolicy=closed` con `DeviceAllow=`: `/dev/gpiochip0` solo para energía y `/dev/urd` solo para urd.
5. **Vör es un cliente fino:** no abre conexiones de red ni lee ficheros de configuración sensibles. Recibe el estado
   por el socket cada 5 s (el núcleo empuja) y dibuja. Así, varias sesiones no multiplican las consultas a Yggdrasil:
   el núcleo consulta una vez para todas (AC-153).

   Reglas del socket de estado (X1 de T-012, Jeremi, 2026-12-27):
   - **Contenido:** la versión de Vanaheim, el resumen completo ya validado (con su estado, su antigüedad, el fallo si lo
     hay y las partes incompletas) y los seis destinos del sondeo, con su latencia y el tiempo desde su último contacto.
     Nunca el token.
   - **Datos viejos:** si Nornas deja de responder, se sigue enviando el último resumen con su antigüedad, para que Vör
     lo atenúe. Por encima de 60 s, el estado global es SIN DATOS. Tras un 401 no se envía ningún resumen.
   - **Tamaño:** 8 KiB de Vör a `vanaheimd` y 512 KiB en sentido contrario, porque se aceptan resúmenes de hasta 256 KiB.
     Si aun así no cabe, el mensaje sale sin el resumen y lo dice.
   - **Ritmo:** el primer mensaje, al suscribirse; después, uno cada 5 s.
   - **Quién entra:** los miembros declarados de `vanaheim-lectura` en `/etc/group`, por el uid que da el kernel. Los
     demás no entran aunque los permisos del socket se lo permitan, tampoco root.
   - **Sesiones independientes:** 8 por usuario como máximo, para que las de ssh no dejen sin sitio a la consola. Si una
     no se suscribe en 2 s, envía algo no previsto o deja de leer, se cierra solo esa.
   - **Si el socket no se puede abrir:** el sondeo y las métricas siguen, el registro lo dice y se reintenta. Un socket
     abandonado se sustituye; uno que contesta es de otro proceso y no se toca.
   - **Métrica:** `vanaheim_sesiones_vor`, por origen: `consola` es el usuario `vor` y `ssh`, los demás.
   - **Lo que le toca a Vör:** si pasan más de 10 s sin un mensaje, el dato ya no es actual aunque el socket siga
     abierto. Lo enseña como tal y se reconecta (T-020).

   Reglas de Vör (X1 y CP-2.1 de T-020, Jeremi, 2026-12-28):
   - **Qué envía:** la suscripción, y nada más. Antes comprueba que el servidor corre como `vanaheim`.
   - **Reconexión:** un intento cada 5 s, contados de uno a otro. Un corte no se anuncia mientras lo último que se supo
     tenga 10 s o menos.
   - **Mensaje ilegible:** el que está mal formado o lleva otro `v`, otro `tipo` o un estado que no se conoce. Se
     conserva el anterior y se dice. Los campos de más se ignoran, para que una sesión abierta aguante una actualización de `vanaheimd`.
   - **Texto recibido:** antes de dibujarlo se le quitan los caracteres de control, los de dirección y los invisibles.
   - **Como shell de la cuenta `vor`:** sin terminal, o con cualquier argumento que no sea `--version`, termina con un
     error. `vor -c orden` no ejecuta nada.

   La cabecera de Vör con el sondeo local (X1 y CP-2.1 de T-023, Jeremi, 2027-01-01):
   - **Quién manda:** con Nornas caída, el sondeo sustituye al estado del resumen: «midgard no responde» si tampoco
     contestan su ping ni su DNS, y «midgard vivo, Yggdrasil sin responder» si contesta alguno. Si la última petición a
     Nornas salió bien, manda el resumen, que es más reciente.
   - **Último contacto:** la hora local del Pi y cuánto hace. «Cuánto hace» no depende del reloj.
   - **Resumen de más de 60 s:** SIN DATOS, con su antigüedad y la causa.
   - **Sondeo ilegible:** se descarta la entrada que no se entiende; el mensaje sigue valiendo.
6. **Gestión del PIN:** `vanaheim-pin` es un subcomando de `acciones` que se ejecuta con sudo por ssh (AC-240). Escribe
   el hash argon2id (m = 19 MiB, t = 2, p = 1, el mínimo de OWASP) en `/var/lib/vanaheim-acciones/pin.argon2`, con
   modo 600 (AC-241), y rechaza los PIN triviales (AC-243). Por esos 19 MiB, el `MemoryMax` de `acciones` es 32 MB
   (con 20 MB quedaban 144 KB libres al verificar un PIN; decisión de Jeremi del 2026-12-25).

## Alternativas consideradas

| Opción | Pros | Contras | Riesgo de seguridad |
|---|---|---|---|
| **Procesos separados con sockets Unix** (elegida) | Mínimo privilegio verificable por el kernel; cada pieza se reinicia por separado | Más unidades y un protocolo IPC que mantener | Bajo |
| Un solo daemon privilegiado con Vör como cliente | Menos piezas | El PIN, las llaves y el GPIO en el mismo proceso: un fallo en uno da los tres | Medio |
| Un binario Vör con setuid o capacidades | Sin IPC | El proceso de la consola tendría el hash y las llaves; incumple AC-215 | Alto |
| D-Bus con polkit | Estándar de escritorio | Más pesado; polkit añade una política más que auditar | Bajo, con más complejidad |
| HTTP en localhost | Fácil de depurar | Sin uid del cliente: haría falta un token, que sería otro secreto | Medio |

## Consecuencias

- **Positivas:**
  - Si alguien escapa de Vör en la consola, solo obtiene el usuario `vor`: sin hash, sin llaves y sin GPIO.
  - La política de origen es una función pura del uid, la sesión y el tty, fácil de probar con casos de tabla.
- **Negativas / deuda asumida:**
  - El protocolo IPC se versiona (`v: 1`). Un cambio incompatible exige instalar todos los binarios a la vez, y el
    instalador lo hace porque reemplaza la versión completa.
  - La huella de la llave depende del formato del log de sshd. Hay una prueba de contrato contra la versión de
    OpenSSH del Pi, y si el formato cambia, el origen queda como `ssh (huella desconocida)` y se avisa.
- **Impacto en el threat model:** cubre THR-003, THR-004, THR-005, THR-010 (suplantar a Vör en un socket), THR-017
  (huella falsificada en la auditoría) y THR-027 (servidor falso en un socket).
