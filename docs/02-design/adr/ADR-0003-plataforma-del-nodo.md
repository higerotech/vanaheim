# ADR-0003: Plataforma del nodo: cuentas, consola física y endurecimiento del Pi

* **Estado:** accepted (Gate 1, Jeremi, 2026-12-25)
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 02-design
* **Versión:** 1.0.4
* **ID:** ADR-0003
* **Supersede / Superseded-by:** —
* **Controles OWASP afectados:** A01 (control de acceso), A02 (configuración insegura), A07 (autenticación)
* **Requisitos:** US-014 (AC-140 a AC-145), AC-142, AC-143, RNF-003, RNF-107, THR-003, THR-006

## Contexto

Estado del Pi observado el 2026-12-25 (solo lectura):

- **Cuentas:** `jalcala` y `scpserver` tienen contraseña local. `scpserver` existe desde septiembre de 2024, nunca ha
  iniciado sesión, no tiene llaves ssh y su shell es bash.
- **sshd:** `PasswordAuthentication no`, pero `PermitRootLogin without-password`.
- **Consola:** `getty@tty1` activo; las demás consolas virtuales se crean al pulsar Ctrl+Alt+Fn.
- **Servicios:** activos ModemManager, bluetooth, avahi-daemon, triggerhappy, rtkit y wpa_supplicant, aunque el wifi
  está apagado. `pigpiod` está instalado y parado.
- **Puertos:** escuchan `22` y `9471` (Thor) en todas las interfaces. No hay cortafuegos.
- **GPIO:** `libgpiod` 1.6.3 y kernel 6.12.

La consola física es la frontera más débil: AC-143 pide que ninguna tecla dé una shell, y con tty2 a tty6 activas
alguien con el teclado podría iniciar sesión como `jalcala` y saltarse el PIN.

En la pregunta del Gate 1, Jeremi eligió **borrar `scpserver` y bloquear la contraseña de `jalcala`**.

## Decisión

1. **Cuentas:**
   - se borra `scpserver` con su home;
   - se bloquea la contraseña de `jalcala` (`passwd -l`), que sigue entrando con su llave y usando sudo sin
     contraseña. Si se pierde la llave, se recupera montando la SD en otro equipo;
   - root no tiene contraseña utilizable y sshd pasa a `PermitRootLogin no` y `AllowUsers jalcala`;
   - el usuario `vanaheim` de los hosts no entra en el Pi: es al revés, el Pi entra en los hosts.
2. **Consola física:**
   - `getty@tty1` lleva un override con autologin del usuario `vor`, cuya shell es `/opt/vanaheim/actual/bin/vor`,
     no una shell interactiva (passwd no admite argumentos: Vör sabe que está en la consola porque su entrada es
     una tty; corrección del 2026-12-25, CP-2.1 de T-004). Si Vör termina, getty la relanza (AC-141), con `RestartSec=2s`;
   - `NAutoVTs=0` y `ReserveVT=0` en logind: no hay tty2 a tty6, así que Ctrl+Alt+F2 no lleva a ninguna parte
     (AC-143);
   - en la consola, `q` y Ctrl+C terminan Vör y getty la relanza; Ctrl+Z no hace nada (modo raw de la terminal), y
     ninguna tecla lanza un proceso (AC-143; corrección del 2026-12-28, X1 de T-020: antes decía que ignoraba Ctrl+C);
   - `ctrl-alt-del.target` enmascarado y `kernel.sysrq=0`: el teclado no reinicia el Pi ni manda órdenes al kernel;
   - `consoleblank=0` en `cmdline.txt` para que el monitor no se apague (AC-145), y fuente Terminus del tamaño que
     encaje los cuatro bloques en el monitor HDMI (AC-144), fijada en `/etc/default/console-setup`;
   - sin PIN fijado, la consola queda en solo lectura (AC-242).
3. **Servicios que sobran:**
   - se enmascaran ModemManager, bluetooth, triggerhappy (también su socket, que sin el servicio deja dos errores en cada
     arranque; corrección del 2026-12-26), wpa_supplicant y pigpiod. ModemManager sondea con comandos
     AT el puerto del Mega, como se vio en midgard (anexo de Urd), y pigpiod tocaría los mismos pines que
     `energia`;
   - en `config.txt`: `dtoverlay=disable-wifi`, `dtoverlay=disable-bt` y `dtparam=audio=off`;
   - avahi se queda: sirve `nodepi.local` si falla el DNS de midgard, lo que ayuda a diagnosticar justo cuando midgard
     cae.
4. **Cortafuegos nftables en el Pi**, en su propia tabla `inet vanaheim`, sin `flush ruleset`:
   - entrada: `22/tcp` desde `192.0.2.0/24` y desde las direcciones IPv6 de enlace local (`fe80::/10`), que solo
     existen dentro de la LAN: `nodepi.local` se resuelve también a una de ellas y, sin la regla, ssh tardaba unos
     20 s en pasar a IPv4 (corrección del 2026-12-26, medida en el Pi); `9471` a `9476/tcp` solo desde `192.0.2.1` (Prometheus);
     `5353/udp` (mDNS) desde `192.0.2.0/24`, porque sin él avahi no serviría `nodepi.local` (corrección del
     2026-12-26, CP-2.1 de T-005); ICMP; tráfico ya establecido;
   - el resto se descarta. La salida no se filtra;
   - la subred y la IP reales salen de `/etc/vanaheim/red.conf`, que escribe Jeremi en el Pi. Sin ese fichero no se
     toca el cortafuegos (X1 de T-005).
5. **Arranque y fiabilidad:**
   - `RuntimeWatchdogSec=15s` en systemd, con el watchdog hardware del BCM2835, para que un cuelgue del kernel
     reinicie el Pi;
   - journald con `Storage=persistent` y `SystemMaxUse=64M`, para que la auditoría pendiente de Loki sobreviva a un
     reinicio (AC-234);
   - `/tmp` en tmpfs. Vör aparece en tty1 en 90 s o menos tras el arranque (AC-140), y se mide.
6. **La aplicación de esta decisión es parte de US-001:**
   - `vanaheim-instalar --preparar` lo hace la primera vez y es idempotente;
   - cada cambio en `/etc` deja su copia en `/root/respaldos-config/`, nunca dentro de un directorio `*.d`;
   - las cuentas, sshd y el cortafuegos se aplican con una sesión ssh de respaldo abierta y con una prueba de acceso
     antes de cerrarla;
   - los cambios de sshd y nftables se deshacen solos a los 120 s, o en el siguiente arranque, si no se confirman con
     `--preparar --confirmar` desde una sesión ssh nueva, abierta por IPv4: por IPv6 de enlace local entraría aunque la
     `lan` de `red.conf` estuviera mal. Se vuelve al último estado confirmado (X1 y CP-2.1 de T-005,
     2026-12-26).

## Alternativas consideradas

| Opción | Pros | Contras | Riesgo de seguridad |
|---|---|---|---|
| **Autologin de un usuario sin shell, sin otras consolas** (elegida) | El teclado solo llega a Vör | Para mantenimiento local hay que entrar por ssh o con la SD | Bajo |
| Kiosco gráfico (cage o weston) | Fuentes más bonitas | Más memoria y más superficie; el escritorio se quitó a propósito | Medio |
| Consola con login y PIN | Familiar | Cualquiera con la contraseña tendría una shell; incumple AC-143 | Alto |
| Mantener `scpserver` con la contraseña bloqueada | Reversible | Una cuenta sin dueño ni uso conocido que alguien tendría que vigilar | Bajo |

## Consecuencias

- **Positivas:**
  - Desde el teclado del rack solo se puede usar Vör.
  - Un acceso al Pi por la red exige la llave de Jeremi.
  - El Pi expone solo ssh a la LAN y las métricas a midgard.
- **Negativas / deuda asumida:**
  - Sin contraseña local no hay recuperación sin la llave o sin la SD. Se acepta porque ya era así en la práctica:
    ssh no admite contraseñas.
  - Enmascarar bluetooth y wifi impide usarlos en el futuro sin revertir este ADR.
- **Impacto en el threat model:** cubre THR-003 y THR-006 (shell desde la consola), THR-011 (Ctrl+Alt+Del y SysRq) y
  THR-025 (cuentas sin dueño).
