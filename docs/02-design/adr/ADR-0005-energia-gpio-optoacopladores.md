# ADR-0005: Energía de los hosts por GPIO con optoacopladores y estado seguro por capas

* **Estado:** accepted (Gate 1, Jeremi, 2026-12-25)
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 02-design
* **Versión:** 1.0.0
* **ID:** ADR-0005
* **Supersede / Superseded-by:** —
* **Controles OWASP afectados:** A01 (control de acceso), A06 (diseño inseguro), A10 (condiciones excepcionales)
* **Requisitos:** US-040, US-041, US-043, US-044, US-045 (AC-400 a AC-454), RNF-106, THR-005, THR-012

## Contexto

midgard y nidavellir tienen placas ATX con los conectores PWR_SW, RESET_SW y PWR_LED accesibles, y **no arrancan solos
al volver la corriente** (Gate 0). El Pi está junto a ellos, en el mismo UPS.

El peor fallo posible es que un reinicio o un cuelgue del Pi deje un contacto cerrado. Una pulsación de más de 4 s en
PWR_SW apaga a la fuerza el host, y si ese host es midgard, la casa se queda sin red (AC-441).

## Decisión

1. **Seis líneas GPIO, todas en el rango 9 a 27**, que el SoC deja con **pull-down al arrancar**. Las GPIO 0 a 8
   arrancan con pull-up, así que un contacto cableado a ellas se cerraría durante el arranque del Pi: se evitan.

   | Línea (BCM) | Pin físico | Función | Sentido | Activa |
   |---|---|---|---|---|
   | GPIO17 | 11 | midgard PWR_SW | salida | alta: cierra el contacto |
   | GPIO27 | 13 | midgard RESET_SW | salida | alta |
   | GPIO22 | 15 | nidavellir PWR_SW | salida | alta |
   | GPIO23 | 16 | nidavellir RESET_SW | salida | alta |
   | GPIO24 | 18 | midgard PWR_LED | entrada, pull-up de 10 kΩ externo | baja: LED encendido |
   | GPIO25 | 22 | nidavellir PWR_LED | entrada, pull-up de 10 kΩ externo | baja |

   Para la masa se usan los pines 6, 9, 14, 20 y 25. Quedan libres UART (14 y 15), I2C (2 y 3) y SPI (7 a 11).
2. **Circuito por contacto: un optoacoplador PC817**, sin conexión eléctrica entre el Pi y el host (AC-444):
   - **Lado del Pi:** GPIO, 330 Ω y el ánodo del LED del PC817, con el cátodo a masa. Son unos 6 mA, por debajo de los
     16 mA por pin. Además, 10 kΩ de la GPIO a masa (AC-440).
   - **Lado del host:** el colector al pin «+» del conector y el emisor al «−», en paralelo con el botón de la caja
     mediante un cable en Y. El botón físico sigue funcionando igual (AC-443).
   - **LED de encendido:** el LED del PC817 va en serie con el LED de la caja en PWR_LED. El transistor lleva la GPIO
     de entrada a masa cuando el LED del host está encendido. Si en banco la caída de tensión apaga el LED de la caja,
     el PC817 se pone solo, sin el LED de la caja.
3. **Estado seguro por capas.** Cada capa cubre una ventana de tiempo distinta:

   | Ventana | Capa | Efecto |
   |---|---|---|
   | Pi sin corriente | El PC817 no recibe corriente | Contacto abierto |
   | Arranque del firmware | `gpio=17,22,23,27=op,dl` en `config.txt` | Salidas a nivel bajo desde el primer segundo |
   | Arranque del kernel y el resto | Pull-down interno del SoC y los 10 kΩ externos | Nivel bajo aunque la línea quede como entrada |
   | Servicio vivo | `energia` pide las líneas con `gpiocdev` y valor inicial 0, y solo las sube durante un pulso con duración acotada en el propio proceso | Contacto cerrado como mucho la duración del pulso |
   | El servicio muere a mitad de un pulso | `ExecStopPost=` de systemd vuelve a pedir las líneas como entradas con pull-down (`gpioget --bias=pull-down`), y el pull-down las baja | Contacto abierto en menos de 1 s (AC-445); se prueba con `kill -9` en banco |
   | Cuelgue del kernel | Watchdog hardware a 15 s (ADR-0003) | **Riesgo residual RR-01**, más abajo |

4. **Pulsos con tiempo monotónico y tolerancias de los AC:**
   - encender: 500 ms, admisible de 400 a 600 ms (AC-404);
   - apagado forzado: 6500 ms, admisible de 6000 a 7000 ms (AC-410);
   - reset: 200 ms, admisible de 100 a 300 ms (AC-421).

   El tope de un pulso es un parámetro del binario, no de la configuración: ninguna configuración puede pedir una
   pulsación más larga. El jitter real se mide en banco con un analizador lógico.
5. **Lectura del LED:**
   - se muestrea cada 100 ms y se publica el estado cada segundo (AC-430);
   - un cambio exige 3 s de lectura estable, y el parpadeo de la suspensión se reconoce por las transiciones dentro de
     esa ventana (AC-433). Así se evitan falsos estados por rebotes;
   - una lectura imposible da el estado «sin lectura» y anula las acciones de energía de ese host (AC-434). Ejemplos:
     una línea que no se puede leer, o un LED fijo encendido mientras el pulso de apagado ya terminó y Thor ya no
     publica.
6. **Interfaz:**
   - `energia` solo acepta pulsos ya autorizados, que le llegan de `acciones` por `energia.sock` (uid comprobado con
     `SO_PEERCRED`, AC-442);
   - antes de pulsar comprueba el estado del host (AC-402 y AC-224);
   - aplica el enfriamiento de 1 min por host (AC-222);
   - la máquina de estados es la de [architecture.md](../architecture.md#entidad-núcleo-la-energía-de-un-host);
   - publica su estado cada segundo en `/run/vanaheim/energia-estado.json` (tmpfs, renombrado atómico, 0644), que
     lee `vanaheimd` para Vör. Nadie más que `acciones` habla con `energia`.
7. **Encendido automático tras un apagón (US-045):**
   - al arrancar, `energia` espera 2 min sin que el Pi marque subtensión (bits 0 y 16 de `get_throttled`). Como el Pi
     está en el UPS, solo arranca en frío cuando la corriente vuelve;
   - después enciende midgard si su LED está apagado y, 3 min más tarde, nidavellir;
   - una sola vez por arranque, con una marca en `/run` (AC-451), y nunca apaga ni resetea;
   - se desactiva por host en `/etc/vanaheim/energia.toml` (AC-452);
   - **un host apagado a propósito desde Vör deja una marca persistente** (`/var/lib/vanaheim-energia/apagado-intencional-<host>`),
     y el encendido automático lo respeta hasta que el host vuelva a encenderse (AC-454);
   - se audita con origen `automatico_tras_apagon` (AC-453).
8. **Antes de cablear los hosts reales, prueba en banco** con dos LED que simulen las placas y un analizador lógico,
   contra los criterios de AC-404, AC-410, AC-421, AC-441 y AC-445. Se suman 10 reinicios del Pi, con y sin corte de
   corriente, más `kill -9` a mitad de cada tipo de pulso. Es una prueba de aceptación del Gate 3.

## Riesgo residual RR-01 (aceptado por Jeremi el 2026-12-25, Gate 1)

Si el **kernel del Pi se cuelga justo durante un pulso**, la línea queda alta hasta que el watchdog reinicia el Pi, a
los 15 s. En una pulsación de encendido de 500 ms, eso supera los 4 s y **apaga el host a la fuerza**.

La probabilidad es baja: hace falta un cuelgue del kernel dentro de una ventana de 0,1 a 7 s por acción, y las acciones
son raras.

La mitigación completa sería un limitador por hardware en cada salida, una bomba de carga que solo mantiene el contacto
mientras la GPIO oscila. Añade componentes por canal y no protege el apagado forzado, que necesita 6,5 s. **Propuesta:
aceptar RR-01 y reabrir este ADR si un cuelgue del kernel del Pi aparece en los registros.**

## Alternativas consideradas

| Opción | Pros | Contras | Riesgo de seguridad |
|---|---|---|---|
| **PC817 por contacto, estado seguro por capas** (elegida) | Aislamiento galvánico; pocos componentes; botones físicos intactos | Riesgo residual RR-01 | Bajo |
| Módulo de relés de 5 V | Contacto seco, fácil de comprar | Muchos módulos se activan con nivel bajo, así que el arranque del Pi cerraría el contacto; consumen más | Alto si son activos a nivel bajo |
| Relés con bomba de carga (oscilación obligatoria) | Elimina RR-01 en el encendido y el reset | Más componentes; no cubre el apagado forzado | Bajo |
| Wake-on-LAN para encender | Sin cables | No apaga ni resetea; depende de la configuración de BIOS; no lee el LED | Bajo, cubre menos requisitos |
| Enchufe inteligente | Sin abrir las cajas | Cortar la corriente no es apagar; las placas no arrancan solas; un actuador más en la red | Medio |

## Consecuencias

- **Positivas:**
  - Ningún fallo de software del Pi puede dejar un contacto cerrado más de 1 s.
  - Un fallo eléctrico del lado del host no llega al Pi.
- **Negativas / deuda asumida:**
  - Riesgo residual RR-01.
  - Hay que abrir las dos cajas y tender unos 2 m de cable de 4 hilos por host. Los cables en Y del panel frontal se
    rotulan.
  - El hardware se compra aparte: 6 PC817, resistencias, cables en Y y borneras. Este ADR no compra nada.
- **Impacto en el threat model:** cubre THR-005 (pines manejados por otro proceso) y THR-012 (contacto atascado), y
  deja RR-01 para aceptar.
