# Pruebas de aceptación protegidas de T-004 (HIG-279)

Usuarios, grupos, directorios y unidades systemd endurecidas de Vanaheim. Cubren **AC-006** (US-001) y la parte
"reiniciarlo" de **AC-014** (US-002). La métrica de reinicios la exporta Thor en T-034, así que no se prueba aquí.

Las escribió un agente evaluador independiente a partir de los AC, de ADR-0002, de architecture.md y de la interfaz
acordada en la reformulación X1. **El implementador no las edita.** Si un oráculo está mal, lo cambia el responsable
en CP-2.1.

## Cómo se ejecutan

Desde la raíz del repositorio, con Python 3 (solo biblioteca estándar):

```sh
python tests/aceptacion/US-001/ejecutar_t004.py -v
```

Equivale a lanzar `unittest discover` en cada directorio. `tests/aceptacion/` no es un paquete de Python y los
nombres `US-00x` no son identificadores válidos, así que no se puede hacer `discover -s tests/aceptacion`:

```sh
python -m unittest discover -s tests/aceptacion/US-001 -t tests/aceptacion/US-001 -v
python -m unittest discover -s tests/aceptacion/US-002 -t tests/aceptacion/US-002 -v
```

| Variable | Efecto |
|---|---|
| `VANAHEIM_RAIZ` | Raíz donde se busca `deploy/`. Por defecto, la del repositorio. |
| `VANAHEIM_SIN_DOCKER=1` | Omite, con un skip explícito, las pruebas que necesitan Docker. **Sin ella, si Docker falta, esas pruebas fallan.** |
| `VANAHEIM_DOCKER` | Ejecutable de Docker. Por defecto, `docker`. |

## Niveles

| Nivel | Ficheros | Necesita |
|---|---|---|
| 1, estático | `US-001/test_ac006_estatica.py`, `US-002/test_ac014_estatica.py` | Nada |
| 2, systemd-analyze | `US-001/test_ac006_systemd_analyze.py` | Docker |
| 3, dinámico | `US-001/test_ac006_dinamica.py`, `US-002/test_ac014_dinamica.py` | Docker con cgroup v2 y contenedores privilegiados |

Los niveles 2 y 3 construyen una sola vez la imagen `vanaheim-t004-systemd:bookworm` (`debian:bookworm` con systemd
252, la versión del Pi). La primera vez necesitan red para `apt`. Cada clase levanta su propio contenedor, con
systemd como PID 1, y lo borra al terminar. La suite completa tarda alrededor de un minuto.

- **Nivel 2:** comprueba que `systemd-analyze verify --man=no` no dice nada de nuestras unidades ni del drop-in del
  slice de vor. También exige que `systemd-analyze security --offline=true` dé una exposición de **2.0 o menos** en
  cada servicio. Con solo la lista de ADR-0002, energía y gná dan 4.1 y 4.0 (medido al validar el oráculo). Si
  se añaden las directivas compatibles con lo que cada servicio necesita (protecciones del kernel,
  `RestrictNamespaces`, `LockPersonality`, `MemoryDenyWriteExecute`, `SystemCallArchitectures=native`, etc.),
  bajan a unos 1.3, aun sin `PrivateDevices` en energía y urd.
- **Swap:** el host de Docker de la validación tenía 4 GB de swap. Sin `MemorySwapMax=0`, el proceso que supera
  `MemoryMax` pasa a swap y sigue vivo: no hay OOM ni reinicio. Por eso la prueba estática m03 lo exige.
- **Nivel 3:** instala los sysusers, tmpfiles y unidades reales y sustituye **solo** `ExecStart` mediante un drop-in
  de la prueba. Para AC-006, pone un proceso que duerme y mira en `/proc` el uid, los grupos, las capacidades y
  `NoNewPrivs`. Para AC-014, pone un proceso que consume 3 veces el `MemoryMax` del servicio. Después exige que el
  journal registre el OOM de la unidad (con el `MESSAGE_ID` del catálogo o `UNIT_RESULT=oom-kill`) y que
  `NRestarts` llegue a 2 o más.

## Para mantener

- El oráculo, es decir los usuarios, los grupos, los límites y el umbral, está en `US-001/apoyo_t004.py`. Allí se
  documenta de dónde sale cada valor.
- Los parsers son propios porque las unidades de systemd admiten claves repetidas y la asignación vacía resetea la
  lista, cosa que `configparser` no entiende.
