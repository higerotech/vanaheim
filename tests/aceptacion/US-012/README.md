# Pruebas de aceptación protegidas de T-011 (HIG-284)

El sondeo local de `vanaheimd` y sus métricas en `:9472/metrics`. Cubren **AC-120**, **AC-123** y **AC-124**, las reglas del
sondeo local (ADR-0006, punto 6, X1 de T-011) y la definición de hecho de T-011.

Las escribió un agente evaluador independiente antes de que existiera ninguna implementación. **El implementador no las
edita.** Si un oráculo está mal, lo corrige el evaluador y lo valida Jeremi en CP-2.1.

Cómo enseña Vör el sondeo (**AC-121** y **AC-122**) se prueba en [`../US-010/README.md`](../US-010/README.md), «T-023 (HIG-297)».

## Cómo se ejecutan

Desde la raíz del repositorio, con Python 3.11 o posterior y Docker:

```sh
python tests/aceptacion/US-012/ejecutar_t011.py -v
```

Devuelve 0 solo si pasan todas. Tarda unos 90 s más la compilación, porque los guiones más largos duran nueve sondeos de
verdad. La compilación necesita red para bajar los crates; las pruebas, no.

| Variable | Efecto |
|---|---|
| `VANAHEIM_RAIZ` | Raíz del árbol que se comprueba. Por defecto, la del repositorio. |
| `VANAHEIM_SIN_DOCKER=1` | Omite, con un skip explícito, las que necesitan Docker. **Sin ella, si Docker falta, fallan.** |
| `VANAHEIM_DOCKER` | Ejecutable de Docker. Por defecto, `docker`. |
| `VANAHEIM_IMAGEN_RUST` | Imagen con la que se compila y se ejecuta. Por defecto, `rust:1-bookworm`. |

## Interfaz que se comprueba

- **Configuración:** `/etc/vanaheim/vanaheimd.conf`, con `midgard`, `nidavellir`, `internet_1` e `internet_2` (IPv4) y
  `dns_nombre`. `nornas` es el servidor y el puerto de `resumen`; `dns_midgard`, el puerto 53 de la dirección de `midgard`.
- **Registro (stderr), solo al cambiar:** `sondeo: destino=<destino> estado=<arriba|caido|desconocido|sin_configurar>` y
  `metricas: estado=<escuchando|sin_puerto>`, con texto libre opcional detrás.
- **Métricas:** `GET /metrics` en el 9472, por todas las interfaces, en el formato de texto 0.0.4. Otra ruta, 404.
- **Desde T-012** (US-015) se admiten también la línea `socket:` del registro y la métrica `vanaheim_sesiones_vor`. Aquí no se
  exigen.
- **Dominio:** `dominio::sondeo` con `Estado { Desconocido, Arriba, Caido }` e `Histeresis` (`nueva`, `anotar(ahora, bueno)`,
  `estado`, `ultimo_contacto`).

## Cómo funcionan

- `apoyo_t011.py` tiene el oráculo y los guiones: qué contesta cada destino en cada ciclo. Compila una vez, en Docker, el
  binario y la sonda del dominio (`sonda_t011.rs`), y **desconecta la red** del contenedor.
- `banco_t011.py` corre dentro y ejecuta todos los casos a la vez. Cada uno tiene su propia red, que solo es loopback, y su
  chroot: por eso todos usan el 9472 y las mismas direcciones. Un capturador ve cada ping, consulta y conexión que sale,
  y el banco contesta según el guion: en silencio, tarde, desde otra dirección o con basura. Mientras, lee `/metrics` cada
  segundo.
- `vanaheimd` corre como 990:990, sin grupos, sin capacidades y con `no_new_privs`.
- En **todos** los casos del servicio se comprueba además: que sigue vivo, que stdout está vacío, que stderr solo lleva
  líneas de las clases conocidas y ninguna repetida, que no sale nada hacia una dirección que no esté en la configuración, que
  cada lectura de `/metrics` está bien formada y no lleva direcciones, y que el token no aparece.
- A la vez, otro contenedor con systemd 252 ejecuta el mismo binario con `deploy/systemd/vanaheimd.service` **sin tocarla**.
  Ahí los pings los contesta el kernel.
- Los contenedores necesitan privilegios para hacer redes y chroots. El binario que se prueba no tiene ninguno.

## Casos

| Pruebas | Qué comprueban | Fuente |
|---|---|---|
| h01 a h10 | Histéresis en el dominio: 2, 3 y 4 fallos, estando arriba y al arrancar; 1 bueno recupera; fallos no seguidos; último contacto; 70 000 fallos; las 256 secuencias de 8 y 200 de 60 al azar | AC-124 y su obligación de prueba, regla «Último contacto» |
| l11, l12 | Nueve ciclos reales con un guion distinto por destino; Nornas mudo y rechazando la conexión | AC-120, AC-124, regla «Destinos» |
| l13, l14 | Una respuesta a los 1,6 s vale y a los 2,6 s no; la latencia es la del último sondeo, en segundos | Reglas «Ritmo» y «Métricas» |
| l15, l16 | Respuestas de otra máquina, de otro ping o del anterior, «inalcanzable»; una ajena no tapa a la buena | Interfaz (DNS) y decisión 1 |
| l21 a l24 | Con todos caídos, ciclo de 10 s y resumen cada 5 s; todos a la vez; sin red no se acelera | Regla «Ritmo», DoD |
| l31 | El sondeo de Nornas no envía ni un byte; el resumen sigue aparte | Regla «Destinos» |
| l51 | Más de 30 s sin terminar un sondeo: sus series desaparecen, lo demás sigue, y vuelven con él | «Nunca sale arriba por defecto» |
| l41 | Si el kernel no deja hacer ping, nada sale arriba y lo demás sigue | DoD («nunca sale arriba por defecto») |
| n11, n12 | La consulta: tipo A, el nombre configurado, a midgard; nombres que valen y que no | Reglas «DNS» y «Direcciones» |
| n13 a n15 | 25 respuestas que no valen y 7 que sí; NXDOMAIN y el puerto cerrado acaban en caído | Regla «DNS», interfaz |
| c11 a c15, c17 | Valores que no son IPv4, claves ausentes o repetidas, sin fichero, sin token; el ejemplo publicado tal cual | Regla «Direcciones», DoD |
| c18, c19 | Loopback, `0.0.0.0`, difusión y multidifusión no se sondean; el resumen sí admite loopback | «Nunca sale arriba por defecto» |
| c16, c21 a c23 | Cambios sin reiniciar: una dirección nueva vuelve a «desconocido»; reescribir la misma no borra la cuenta | Interfaz |
| m11 a m13 | Formato, tipos, series, interfaces, 404, memoria y CPU contra lo que dice el kernel | AC-123, contratos/metricas.md |
| m14 | `--resumen` ni sondea ni abre el puerto | Interfaz |
| m21 a m24 | Clientes que callan, basura y 64 MB de petición, sin pasar de 30 MB de memoria | Interfaz, AC-014 |
| m31 | Puerto ocupado: sigue sondeando, lo dice una vez y sirve antes de 15 s desde que se libera | Regla «Puerto 9472 ocupado», interfaz |
| m41, m42 | Antigüedad del resumen: ausente, crece, la renueva solo uno nuevo, sigue por encima de 60 s | contratos/metricas.md, reglas del resumen |
| u11 a u14 | La unidad real: ping, DNS, Nornas, `/metrics`, journal, sin capacidades ni reinicios | DoD, AC-006, AC-014 |
| s01 a s05 | Ejemplo de configuración, datos reales, dominio sin dependencias, unidad; el propio oráculo | AGENTS.md, DoD |

## Lo que decidió el evaluador

Las reglas o la interfaz no lo decían, o admitían dos lecturas. **Validadas por Jeremi en CP-2.1 el 2026-12-27:**

1. **Una respuesta al ping desde otra dirección no cuenta,** igual que en el DNS. Tampoco la respuesta tardía al ping de
   hace 10 s (l15).
2. **Una respuesta ajena no estropea el sondeo:** si después llega la buena, dentro de los 2 s, el sondeo es bueno (l16).
3. **Un solo envío por destino y sondeo.** Si se pierde, es un fallo: para eso hacen falta tres (l11, l21).
4. **El primer sondeo sale al arrancar,** no a los 10 s (l24).
5. **`resumen` con un nombre en lugar de una IP:** el resumen funciona, pero `nornas` queda `sin_configurar`, porque
   sondearlo dependería del DNS (c13).
6. **`nornas` se sondea aunque falte el token** (c14).
7. **Un nombre DNS no vale** si está vacío, lleva espacios, caracteres de control o no ASCII, una etiqueta vacía o de más de 63
   caracteres, o más de 253 en total. Una sola etiqueta (`midgard`) sí vale (n11, n12).
8. **Una respuesta DNS que anuncia más registros de los que trae** está malformada y no vale, aunque el primero sea una
   dirección (n13).
9. **Cambiar una dirección se registra:** si la nueva no contesta, sale una línea `estado=desconocido`. Si contesta en el
   mismo sondeo, puede salir o no; y al pasar de `sin_configurar` a tener dirección, también (c21).
10. **Solo cuenta un cambio de dirección de ese destino.** Reescribir el fichero, o cambiar otra clave, no borra los fallos
    que lleva (c22).
11. **La antigüedad del resumen se calcula al leer `/metrics`,** con 1 s de error como mucho, y sigue creciendo por encima de los
    60 s (m41, m42).
12. **Con 50 conexiones calladas a la vez** se admite que `/metrics` tarde, pero no más de 15 s (m22). Con una o dos, menos
    de 2 s (m21).
13. **«Sin límite» son los 30 MB** de `MemoryMax`: el proceso no llega a esa cifra con peticiones enormes (m24).
14. **Si el sistema no permite el ping sin privilegios,** el servicio sigue y esos destinos no salen arriba. Vale tanto
    «desconocido» como «caído» (l41).
15. **Holguras de tiempo:** el ciclo se acepta entre 8,7 y 11,3 s (de media, entre 9,5 y 10,5), «a la vez» es dentro de 1 s, y
    un cambio se registra como mucho 3,2 s después de empezar el sondeo.

## Añadido tras la revisión independiente

La revisión del código encontró dos casos sin cubrir. **Validados por Jeremi en CP-2.1 el 2026-12-27:**

1. **Sondeo bloqueado (l51).** Con más de 30 s sin terminar un sondeo de un destino, `/metrics` deja de publicar su estado y su
   latencia, y sigue respondiendo con lo demás. Vuelven con el sondeo. Se comprueba que a los 20 s del último sondeo
   todavía se publican y que a los 45 ya no; entre medias no se mira. El caso bloquea el sondeo dejando de leer el
   registro. Si un cambio hace que eso ya no lo bloquee, la prueba falla y lo dice: hay que buscar otra forma. Lo
   que se registre durante el bloqueo no está fijado.
2. **Un ciclo normal no las hace desaparecer:** l11, l21 y l22 comprueban que, una vez publicado, un destino sale en todas las
   lecturas, también a mitad de ciclo y con todos caídos.
3. **El propio Pi no es un destino (c18, c19).** `127.0.0.0/8`, `0.0.0.0`, `255.255.255.255` y las de multidifusión quedan
   `sin_configurar`, también como servidor de `resumen` para `nornas`. El resumen sí admite `http://127.0.0.1…`.

El evaluador añadió que durante el bloqueo el resumen se sigue pidiendo cada 5 s y su antigüedad se sigue publicando.

## Sin fijar, y sin prueba

- Una respuesta DNS sin la pregunta copiada, o con la dirección a otro nombre. Qué pasa al cambiar solo `dns_nombre` con la
  cuenta de fallos (c23 solo mira qué se pregunta).
- La antigüedad del resumen después de un 401, y a qué código responde un `POST` o una petición que no es HTTP.
- La dirección de difusión de una subred, la propia del Pi en la LAN, ceros a la izquierda y comentarios al final de una línea de la configuración.
- IPv6 en el 9472, varias peticiones por la misma conexión y HTTP comprimido.
- El último contacto, fuera del dominio: hasta T-012 no lo enseña nadie.
- El Pi real, aarch64, la red de la casa y Prometheus de verdad.
- El permiso de ping del Pi. `net.ipv4.ping_group_range` tiene que incluir el grupo `vanaheim`: el kernel lo trae cerrado y
  este repositorio no lo fija. En el Pi ya es `0 2147483647`, por `/etc/sysctl.d/98-rpi.conf` de Raspberry Pi OS (comprobado
  el 2026-12-27).
