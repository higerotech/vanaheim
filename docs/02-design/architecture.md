# Arquitectura — Vanaheim

* **Estado:** approved
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 02-design
* **Versión:** 0.2.3
* **Gate:** 1
* **Entrada:** `docs/01-requirements/vanaheim.yaml` (Gate 0, v0.1.0), `docs/00-project/data-classification.md`
* **Decisiones:** [ADR-0001](adr/ADR-0001-placement-edge-y-despliegue.md) a [ADR-0008](adr/ADR-0008-radio-sdr-preliminar.md)

## Alcance y principios

Las IPs de este directorio son de documentación (RFC 5737, `192.0.2.0/24`). Las reales viven en la configuración
de la instalación, fuera del repo: midgard es `192.0.2.1`, nidavellir `192.0.2.2` y el Pi `192.0.2.171`.

Este diseño cubre las releases R1 a R4: plataforma y Vör de solo lectura, acciones con PIN, Urd y energía por GPIO. La
radio (EP-005 y EP-006) solo tiene un ADR preliminar, [ADR-0008](adr/ADR-0008-radio-sdr-preliminar.md), y una reserva
de recursos. Su diseño se cierra cuando tenga historias.

Principios que guían el diseño:

1. **Separación de privilegios.** Cada capacidad sensible vive en su propio proceso, con su propio usuario: el PIN y las
   llaves ssh en `acciones`, los pines GPIO en `energia`. Vör no tiene ninguna. Es la base de AC-006, AC-142 y AC-215
   ([ADR-0002](adr/ADR-0002-procesos-y-separacion-de-privilegios.md)).
2. **Dominio puro y adaptadores.** Todas las reglas viven en el crate `dominio`, sin E/S, y se prueban sin hardware:
   la lista cerrada, la política de bloqueo del PIN, la máquina de estados de la energía, el parser de URD1 y la
   detección de llegadas de agua. La E/S queda en adaptadores en el borde (Clean Architecture): GPIO, ssh, HTTP, SQLite,
   serie y journald.
3. **Edge-First.** Nada depende de internet. Si midgard cae, Vör sigue informando con el sondeo local y la energía sigue
   funcionando, porque es local (RNF-004 y RNF-007).
4. **Solo lo necesario hacia Yggdrasil.** El Pi lee Mimir por una puerta que solo admite consultas, escribe en Loki por
   una puerta que solo admite envíos y actúa en los hosts solo a través de su comando forzado
   ([ADR-0004](adr/ADR-0004-acciones-remotas.md) y [ADR-0006](adr/ADR-0006-datos-y-observabilidad.md)).

## Contenedores (C4 Container)

*Eje estructura. Pregunta: ¿qué procesos corren en el Pi, con qué privilegios y con quién hablan? Audiencia: Jeremi,
para revisar la superficie de seguridad.*

```mermaid
C4Container
    title Vanaheim: contenedores en la Raspberry Pi 3B

    Person(jeremi, "Jeremi", "Administrador, por ssh desde la LAN")
    Person(familia, "Familia y Jeremi frente al rack", "Consola física: monitor HDMI y teclado")

    System_Boundary(pi, "Vanaheim (Pi 3B, junto a midgard, en el UPS)") {
        Container(vor, "Vör", "Rust, ratatui", "TUI. En tty1 corre como el usuario vor; por ssh, como jalcala. Sin privilegios ni secretos")
        Container(nucleo, "vanaheimd", "Rust, tokio", "Lee el resumen de Hlidskjalf y Mimir, hace el sondeo local y sirve el estado a Vör. Guarda el token de Hlidskjalf")
        Container(acciones, "acciones", "Rust", "Autoriza (PIN en la consola, sesión ssh), confirma, ejecuta y audita. Guarda el hash del PIN y las llaves ssh")
        Container(energia, "energia", "Rust, gpiocdev", "Único dueño de los pines GPIO: pulsos de encendido y reset, lectura del LED y encendido automático tras un apagón")
        Container(urd, "urd", "Rust, rusqlite", "Lee URD1 del Mega, calcula nivel, consumo y llegadas y publica /metrics")
        ContainerDb(sqlite, "urd.sqlite", "SQLite en modo WAL, en la SD", "Muestras por minuto, llegadas y consumos diarios (400 días)")
        Container(gna, "gná", "Rust", "Lleva el journald de Vanaheim a Loki con un cursor: si Loki cae, reanuda sin perder nada")
        Container(radio, "radio (preliminar)", "rtl_433 y un puente en Rust", "ADR-0008: sensores de 433 MHz, inventario, barrido y ADS-B")
    }

    System_Ext(ygg, "Yggdrasil en midgard", "Nornas y Hlidskjalf, Mimir, Loki, Gjallarhorn y Sleipnir")
    System_Ext(hosts, "midgard y nidavellir", "Comando forzado vanaheim-orden, con la lista cerrada de cada host")
    System_Ext(atx, "Placas ATX de midgard y nidavellir", "PWR_SW, RESET_SW y PWR_LED, a través de optoacopladores")
    System_Ext(mega, "Arduino Mega en el tanque", "URD1 por USB activo de unos 10 m con aislador")

    Rel(familia, vor, "Mira y actúa con PIN", "tty1")
    Rel(jeremi, vor, "Mira y actúa", "ssh")
    Rel(vor, nucleo, "Pide el estado", "socket Unix, JSON por líneas")
    Rel(vor, acciones, "Pide acciones y manda el PIN", "socket Unix, JSON por líneas")
    Rel(acciones, energia, "Ordena pulsos ya autorizados", "socket Unix, solo su uid")
    Rel(acciones, hosts, "Ejecuta la orden de la lista", "ssh con llave propia y comando forzado")
    Rel(energia, atx, "Pulsa y lee el LED", "GPIO a optoacopladores")
    Rel(nucleo, ygg, "Lee el resumen v2 y consulta Mimir", "HTTP en la LAN")
    Rel(gna, ygg, "Envía eventos y auditoría a Loki", "HTTP en la LAN")
    Rel(ygg, nucleo, "Mimir lee /metrics de cada servicio", "HTTP 9472-9476")
    Rel(mega, urd, "Tramas URD1", "USB CDC a 115200")
    Rel(urd, sqlite, "Una escritura por minuto", "rusqlite")

    UpdateLayoutConfig($c4ShapeInRow="4", $c4BoundaryInRow="1")
```

| Contenedor | Usuario de systemd | Lo que puede tocar | Interfaz | `MemoryMax` | Historias |
|---|---|---|---|---|---|
| Vör (consola) | `vor`, sin shell interactiva ni sudo: su shell de login es Vör (`/opt/vanaheim/actual/bin/vor`) | Solo los sockets de estado y de acciones | tty1 (getty con autologin) | 35 MB, en `user-<uid de vor>.slice` | US-010 a US-015, US-021 |
| Vör (ssh) | `jalcala`, la sesión del usuario | Igual que en la consola | Terminal ssh | — (proceso de la sesión) | US-015, US-020 |
| vanaheimd | `vanaheim` | Token de Hlidskjalf, `/run/vanaheim/estado.sock` | Socket de estado y `:9472/metrics` | 30 MB | US-010 a US-013, US-003 |
| acciones | `vanaheim-acciones` | Hash del PIN, llaves ssh, estado del bloqueo, `/run/vanaheim/acciones.sock` | Socket de acciones y `:9473/metrics` | 32 MB (argon2id con m = 19 MiB, ADR-0002) | US-020 a US-024 |
| energia | `vanaheim-energia`, único miembro de `vanaheim-gpio` (una regla udev le da ese grupo a `gpiochip0`) | `/dev/gpiochip0`, `/run/vanaheim/energia.sock` | Socket de energía (grupo `vanaheim-energia-cliente` y solo el uid de `acciones`) y `:9474/metrics` | 15 MB | US-040 a US-045 |
| urd | `urd`, en el grupo `dialout` | `/dev/urd` y `/var/lib/urd` | `:9475/metrics` | 30 MB | EP-003 (Urd RF01 a RF09) |
| gná | `vanaheim-gna`, en el grupo `systemd-journal` | Lectura del journal y su cursor | `:9476/metrics` | 15 MB | US-003 (AC-024), AC-234 |
| radio | `vanaheim-radio` | El dongle RTL2832 | ADR-0008 | Fuera del presupuesto (AC-011) | EP-005 y EP-006 |

Los sockets viven en `/run/vanaheim/` y su acceso se decide con permisos de grupo y con `SO_PEERCRED`, el uid del
proceso que llama según el kernel ([ADR-0002](adr/ADR-0002-procesos-y-separacion-de-privilegios.md)):

- **Socket de estado:** grupo `vanaheim-lectura` (`vor` y `jalcala`).
- **Socket de acciones:** grupo `vanaheim-actores` (`vor` y `jalcala`).
- **Socket de energía:** solo el uid de `acciones`.

## Componentes de `acciones` (C4 Component)

*Eje estructura. Pregunta: ¿por dónde pasa una acción desde que Vör la pide hasta que se ejecuta? Es el contenedor con
más superficie de seguridad.*

```mermaid
C4Component
    title Componentes del servicio acciones

    Container_Ext(vor, "Vör", "Rust", "Pide la acción")
    Container_Ext(energia, "energia", "Rust", "Pulsos GPIO")
    System_Ext(hosts, "midgard y nidavellir", "vanaheim-orden")
    System_Ext(journald, "journald del Pi", "Lo lleva gná a Loki")

    Container_Boundary(acc, "acciones") {
        Component(socket, "Servidor del socket", "tokio UnixListener", "Lee el uid con SO_PEERCRED; tamaño máximo por mensaje y una petición en curso por cliente")
        Component(origen, "Resolución del origen", "logind y journal de sshd", "uid vor en tty1 = consola; uid jalcala con sesión remota = ssh, con la huella de la llave sacada del journal de sshd")
        Component(lista, "Lista cerrada", "dominio", "Valida la acción y el destino contra lista-cerrada.yaml")
        Component(pin, "Verificador del PIN", "argon2id", "Compara con el hash y aplica la política de bloqueo (15 min, se duplica hasta 24 h)")
        Component(confirma, "Confirmaciones", "dominio", "Normal o reforzada (escribir el nombre del host), caduca a los 30 s, enfriamiento de 1 min por host")
        Component(ejecutor, "Ejecutor", "openssh", "ssh -i llave vanaheim@host, con la petición en JSON por stdin y 15 s de plazo")
        Component(auditor, "Auditor", "journald nativo", "Un evento por decisión, aceptada o rechazada, sin secretos")
    }

    Rel(vor, socket, "Solicitud, PIN y confirmación", "JSON por líneas")
    Rel(socket, origen, "uid y pid del cliente")
    Rel(socket, lista, "Acción y destino")
    Rel(socket, pin, "PIN (solo consola)")
    Rel(socket, confirma, "Texto de confirmación")
    Rel(confirma, ejecutor, "Acción remota autorizada")
    Rel(confirma, energia, "Pulso autorizado", "socket Unix")
    Rel(ejecutor, hosts, "Orden", "ssh")
    Rel(origen, auditor, "Origen")
    Rel(ejecutor, auditor, "Resultado y duración")
    Rel(auditor, journald, "Eventos con campos", "sd_journal")

    UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")
```

## Flujo crítico: acción con PIN desde la consola

*Eje comportamiento. Pregunta: ¿qué pasa, y en qué orden, cuando alguien frente al rack reinicia un contenedor de
midgard? Lo verifican AC-200, AC-204, AC-210 a AC-213, AC-220 a AC-223, AC-230 y AC-233.*

```mermaid
sequenceDiagram
    autonumber
    actor P as Persona en la consola
    participant V as Vör (usuario vor)
    participant A as acciones
    participant J as journald del Pi
    participant O as vanaheim-orden (midgard)
    participant D as docker (midgard)

    P->>V: Elige «reiniciar yggdrasil-loki» en midgard
    V->>A: solicitud {accion: reiniciar, destino: midgard/yggdrasil-loki}
    A->>A: SO_PEERCRED: uid vor, tty1, origen consola
    A->>A: ¿Está en la lista cerrada? ¿Bloqueo de PIN activo? ¿Enfriamiento del host?
    alt Fuera de lista, bloqueado o en enfriamiento
        A->>J: rechazada (motivo)
        A-->>V: rechazo con motivo
    else Admisible
        A-->>V: pide PIN
        P->>V: PIN (oculto, sin longitud visible)
        V->>A: pin
        A->>A: argon2id contra el hash
        alt PIN incorrecto
            A->>J: pin_incorrecto (fallos = n)
            A-->>V: incorrecto. Al tercero, bloqueo de 15 min y aviso a Gjallarhorn
        else PIN correcto
            A-->>V: pide confirmación reforzada (midgard es el router)
            P->>V: escribe «midgard» antes de 30 s
            V->>A: confirmacion "midgard"
            A->>J: aceptada (origen, acción, destino)
            A->>O: ssh vanaheim@midgard, petición en JSON por stdin
            O->>O: Valida contra /etc/vanaheim/lista-cerrada.yaml, sin shell
            O->>D: docker restart yggdrasil-loki (argv fijo)
            D-->>O: código de salida
            O-->>A: resultado en JSON (y lo registra en el journal de midgard)
            A->>J: resultado (ok o error, duración)
            A-->>V: resultado en 30 s o menos
        end
    end
```

Por ssh, el paso del PIN desaparece: `acciones` resuelve el origen como `ssh`, con la huella de la llave, y autoriza
por la sesión (AC-205). La confirmación se mantiene.

## Entidad núcleo: la energía de un host

*Eje comportamiento. Pregunta: ¿en qué estados puede estar un host según su LED y qué pulsos admite cada uno?
Fundamenta AC-400 a AC-454 y es el oráculo de las pruebas de transición del Gate 3.*

```mermaid
stateDiagram-v2
    [*] --> Desconocido: arranca energia
    Desconocido --> Encendido: LED fijo encendido 3 s
    Desconocido --> Apagado: LED fijo apagado 3 s
    Desconocido --> Suspendido: LED parpadea
    Encendido --> Apagado: LED se apaga (apagado ordenado o externo)
    Apagado --> Encendido: LED se enciende (botón físico)
    Encendido --> Suspendido: LED parpadea
    Suspendido --> Encendido: LED fijo encendido
    Apagado --> PulsandoEncendido: encender autorizado o automático tras apagón
    PulsandoEncendido --> EsperandoLED: contacto cerrado entre 400 y 600 ms
    EsperandoLED --> Encendido: LED encendido en 10 s o menos
    EsperandoLED --> FalloEncendido: 10 s sin LED
    FalloEncendido --> Apagado: se registra; no repite
    Encendido --> PulsandoApagado: apagado forzado con confirmación reforzada
    PulsandoApagado --> EsperandoApagado: contacto cerrado entre 6 y 7 s
    EsperandoApagado --> Apagado: LED apagado en 10 s o menos
    EsperandoApagado --> FalloApagado: LED sigue encendido a los 10 s
    FalloApagado --> Encendido: se registra; no repite
    Encendido --> PulsandoReset: reset con confirmación reforzada
    PulsandoReset --> Encendido: contacto cerrado entre 100 y 300 ms
    Desconocido --> SinLectura: lectura incoherente
    SinLectura --> Desconocido: lectura coherente otra vez
    note right of SinLectura
        Sin acciones de energía (AC-434)
    end note
    note right of Encendido
        «encender» rechazado (AC-402)
    end note
    note right of Apagado
        apagado forzado y reset rechazados (AC-224)
    end note
```

El LED se muestrea cada 100 ms. Un cambio de estado exige 3 s de lectura estable; el parpadeo se reconoce por las
transiciones dentro de esa ventana (AC-433). El estado se publica cada segundo (AC-430). La vista combinada de Vör cruza
este estado con el sondeo local y con Thor: «encendido, sin respuesta (¿colgado?)» y «LED apagado, host vivo: revisar
el cableado» (AC-431 y AC-435).

## Datos persistentes

*Eje estructura. Pregunta: ¿qué guarda Vanaheim en la SD y dónde? Lo que no está aquí vive en Mimir o en Loki
([ADR-0006](adr/ADR-0006-datos-y-observabilidad.md)).*

```mermaid
erDiagram
    MUESTRA {
        integer minuto PK "época Unix del minuto"
        real altura_mm "mediana de unos 300 ecos, corregida por temperatura"
        real litros
        real nivel_pct "del volumen útil"
        real consumo_lpm "pendiente en una ventana de 5 min"
        real temp_c "aire del tanque, nulo si el DHT11 falla"
        integer humedad_pct
        text estado_entrada "entrando, lleno, sin_entrada o sin_datos"
        integer ecos_validos
    }
    LLEGADA {
        integer id PK
        integer inicio FK "minuto de MUESTRA"
        integer fin "nulo mientras sigue entrando"
        real litros
    }
    CONSUMO_DIARIO {
        text dia PK "YYYY-MM-DD, hora de la casa"
        real litros
    }
    CALIBRACION {
        integer version PK
        text tabla_json "altura en mm y litros; dato de la instalación, no va al repo"
        integer desde
    }
    ESTADO_PIN {
        integer fallos_seguidos
        integer bloqueado_hasta "época Unix, 0 si no hay bloqueo"
        integer nivel_bloqueo "0 = 15 min; cada nivel dobla, con tope de 24 h"
    }
    SILENCIO_CREADO {
        text id PK "id de Gjallarhorn"
        text alerta
        integer hasta
        text origen "consola o ssh con huella"
    }
    MUESTRA ||--o{ LLEGADA : "abre"
    CALIBRACION ||--o{ MUESTRA : "convierte"
```

- `MUESTRA`, `LLEGADA`, `CONSUMO_DIARIO` y `CALIBRACION` viven en `/var/lib/urd/urd.sqlite`, en modo WAL, con una
  escritura por minuto (Urd RNF03). Se guardan 400 días y se respaldan cada noche al NAS (ADR-0006).
- `ESTADO_PIN` y `SILENCIO_CREADO` viven en `/var/lib/vanaheim-acciones/estado.json`, con modo 600. Se reescriben de
  forma atómica (fichero temporal y `rename`). El bloqueo sobrevive a un reinicio del Pi: reiniciar no sirve para
  saltárselo (MU-003).
- El hash del PIN vive en `/var/lib/vanaheim-acciones/pin.argon2`, con modo 600 (AC-241). No forma parte de ninguna
  copia: si se pierde, se vuelve a fijar el PIN con `vanaheim-pin` (AC-240).

## Dominio (clases)

*Eje estructura. Pregunta: ¿qué tipos del crate `dominio` contienen las reglas que se prueban sin hardware?*

```mermaid
classDiagram
    class ListaCerrada {
        +hosts: Map~Host, Vec~Permitida~~
        +admite(Solicitud) Result~Permitida, Rechazo~
    }
    class Solicitud {
        +accion: TipoAccion
        +destino: Destino
        +argumento: Option~Argumento~
    }
    class Permitida {
        +accion: TipoAccion
        +destino: Destino
        +destructiva: bool
        +confirmacion: Confirmacion
    }
    class Origen {
        <<enumeration>>
        Consola
        Ssh(huella)
        AutomaticoTrasApagon
    }
    class PoliticaBloqueo {
        +fallos_seguidos: u8
        +nivel: u8
        +bloqueado_hasta: Instante
        +registrar_fallo(ahora) Estado
        +registrar_acierto()
        +duracion(nivel) Duracion
    }
    class Confirmacion {
        <<enumeration>>
        Simple
        Reforzada(nombre_host)
    }
    class HostEnergia {
        +estado: EstadoEnergia
        +al_muestrear(led, ahora)
        +admite(Pulso) Result
    }
    class Pulso {
        <<enumeration>>
        Encender_500ms
        ApagadoForzado_6500ms
        Reset_200ms
    }
    class Urd1 {
        +parsear(linea) Result~Trama, Descarte~
    }
    class DetectorLlegadas {
        +al_minuto(muestra) Option~Evento~
    }
    ListaCerrada --> Permitida
    Solicitud --> ListaCerrada
    Permitida --> Confirmacion
    HostEnergia --> Pulso
    PoliticaBloqueo ..> Origen : solo aplica a Consola
```

`PoliticaBloqueo`, `ListaCerrada`, `HostEnergia` y `Urd1` son el oráculo de las obligaciones de prueba con BVA y PBT
del Gate 0. Las pruebas de aceptación protegidas se escriben contra estos tipos y contra los binarios.

## Presupuesto de recursos (RNF-002)

| Concepto | Presupuesto | Cómo se garantiza |
|---|---|---|
| RSS de Vör | 30 MB o menos (AC-010) | `MemoryMax=35M` en el slice del usuario `vor`: la sesión de autologin cuelga de él, no de la unidad getty. Más una prueba de RSS con los 4 bloques llenos en el CI de aarch64 |
| RSS de los servicios | 150 MB o menos en total, sin rtl_433 (AC-011) | El RSS medido en el Pi (T-006). Los `MemoryMax` son topes por servicio, no consumo: suman 157 MB (35 + 30 + 32 + 15 + 30 + 15) y no se usan como evidencia de AC-011 (decisión de Jeremi del 2026-12-25). Hacen falta `cgroup_enable=memory` en el Pi, que lo fija T-005, y que T-007 se niegue a arrancar sin el controlador `memory`. Las sesiones ssh de Vör son de `jalcala` y no cuentan |
| CPU de Vör | 10 % de un núcleo o menos (AC-012) | Redibujo incremental; el estado llega cada 5 s por el socket, sin sondear |
| Escrituras en la SD | 50 MB al día o menos (AC-013) | journald con tope de 64 MB y sin depuración; SQLite con una escritura por minuto; `/run` y `/tmp` en RAM. Se mide en el primer Bolt de R1 con `/sys/block/mmcblk0/stat` |
| USB | Ethernet, Arduino y RTL2832 comparten el bus USB 2.0 del Pi 3B | Hub USB alimentado, ya pendiente de compra; Urd va a 12 Mbit/s y el RTL2832 hasta unos 32 Mbit/s en ADS-B |

## Cambios fuera de este repositorio

El diseño necesita cambios en **yggdrasil**. Cada uno va con su issue y su PR en ese repo:

1. **Puerta de Vanaheim en midgard** (ADR-0006): un nginx con dos servidores:
   - `192.0.2.1:9090`, que solo admite `GET /api/v1/query` y `GET /api/v1/query_range` hacia Mimir, con consultas
     sencillas. Mimir arranca con `--web.enable-lifecycle`, así que un socat lo dejaría apagar con `POST /-/quit`;
   - `192.0.2.1:3101`, que solo admite `POST /loki/api/v1/push` hacia Loki, en JSON sin comprimir.

   Los dos aceptan solo a la IP del Pi.
2. **Retención por flujo en Loki:** 9600 h (400 días) para `{host="vanaheim", clase="confidencial"}`. El resto sigue
   en 90 días.
3. **Objetivos de Prometheus** para los puertos 9472 a 9476 del Pi, con `host="vanaheim"`, más alertas de servicio
   caído con sus pruebas de promtool (AC-022).
4. **Medida a demanda de Sleipnir:** `sleipnir.sh` atiende `SIGUSR1` para despertar del `sleep` y medir en el momento.
   Lo manda `vanaheim-orden` con `docker kill --signal=USR1`.
5. **Tarjeta VANAHEIM en Hlidskjalf** (AC-023).
6. **Vecino ARP estático del Pi en midgard,** para que nadie en la LAN suplante su IP ante la puerta (THR-026).
7. **Límites en Loki** (HIG-328), para que un envío masivo de registros desde el Pi no lo tumbe. Va antes que Gná (T-040).

En **midgard y nidavellir** se instala `vanaheim-orden`, el usuario `vanaheim` y la regla de sudoers (ADR-0004), con
el instalador de este repo.
