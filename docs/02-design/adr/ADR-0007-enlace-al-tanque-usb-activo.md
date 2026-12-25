# ADR-0007: Enlace al tanque: Mega en el tanque, USB activo de unos 10 m y aislador junto al Pi

* **Estado:** accepted (Gate 1, Jeremi, 2026-12-25)
* **Fecha:** 2026-12-25
* **Decisores:** Jeremi
* **Fase AI-DLC:** 02-design
* **Versión:** 1.0.0
* **ID:** ADR-0007
* **Supersede / Superseded-by:** supersede a [ADR-0001 de Urd](../../../urd/docs/00-project/adr/ADR-0001-enlace-al-tanque-por-cat6.md) (Mega junto a midgard y sensores por Cat6)
* **Controles OWASP afectados:** A06 (diseño inseguro: un cable exterior que llega al nodo de control)
* **Requisitos:** Urd RNF01, RNF02, RNF07, RNF08, AB09; anexo de Urd (`docs/01-requirements/urd-anexo.md`); THR-015

## Contexto

- Urd pasa de midgard al Pi, que está junto a midgard y en el mismo UPS. El tanque sigue a **unos 9 m**, con el cable
  bajo techo por el perímetro exterior de la casa. Junto al tanque hay un enchufe, que no está en el UPS.
- No cambia el hardware: **Arduino Mega 2560 de primera generación** (`2341:0010`, chip USB ATmega8U2, full speed),
  HC-SR04 y DHT11, ni el contrato serie URD1.
- El ADR-0001 de Urd (proposed, nunca aceptado) dejaba el Mega junto a midgard y llevaba al tanque solo las señales de
  los sensores por Cat6, con una prueba en banco pendiente y RS-485 como plan B.
- En la pregunta del Gate 1, **Jeremi eligió el Mega en el tanque con un USB activo.** Así los sensores quedan a
  centímetros del Mega y el pulso del HC-SR04 no viaja 9 m.
- **Corrección** a la pregunta del Gate 1 y al ADR-0001 de Urd: con el USB llegando hasta el Mega, **el firmware se
  reprograma desde el Pi** con `avrdude` por el mismo cable. No hace falta ir al tanque.

## Decisión

1. **Cadena física:** Pi (puerto del hub alimentado), **aislador USB ADuM3160** junto al Pi, **cable USB 2.0 activo de
   10 m** con un repetidor, y el Mega en una caja estanca junto al tanque, con el HC-SR04 y el DHT11 a menos de 30 cm.
   - El aislador va **en el extremo del Pi**, para que todo lo que está fuera de la casa (cable, Mega y sensores) quede
     en un dominio eléctrico separado del Pi y de midgard (RNF08 y AB09). Es la misma lógica del ADR-0001, desplazada.
   - El ADuM3160 trabaja a full speed (12 Mbit/s), que es la velocidad del 8U2. El repetidor del cable negocia full
     speed hacia arriba: se comprueba en banco.
2. **Alimentación desde el bus**, a través del aislador:
   - consumo previsto: Mega de 70 a 100 mA, HC-SR04 unos 15 mA, DHT11 unos 3 mA y el repetidor de 30 a 50 mA. Unos
     170 mA en el peor caso;
   - el aislador debe dar **300 mA o más en su salida aislada**, porque los módulos baratos con un B0505S de 1 W se
     quedan en unos 200 mA;
   - el cable debe tener conductores de alimentación de 24 AWG o más gruesos, para que la caída en 10 m no baje del
     mínimo del Mega.

   Así **Urd sigue midiendo durante un apagón corto**, porque todo cuelga del Pi, que está en el UPS (anexo de Urd,
   RNF02).
3. **Plan B de alimentación**, si el banco no da 4,75 V en el Mega con carga: un adaptador de 9 V aislado (SELV) en
   el jack del Mega, enchufado junto al tanque. El Mega deja de tomar corriente del USB y el aislamiento se mantiene,
   porque la salida del adaptador flota. **Consecuencia:** Urd deja de medir durante un apagón, aunque el Pi siga vivo,
   y Vör lo muestra como «sin datos del tanque».
4. **Plan C del enlace**, si el banco pierde la conexión USB: RS-485 sobre un par trenzado, que ya era la alternativa
   del ADR-0001 de Urd. Necesita la fuente junto al tanque, un adaptador USB a RS-485 aislado en el Pi y un cambio de
   firmware. Se abre un ADR nuevo.
5. **Nombre fijo del puerto:** regla udev en el Pi por `idVendor` 2341 y el número de serie del 8U2, que crea
   `/dev/urd` y lleva `ENV{ID_MM_DEVICE_IGNORE}="1"`, aunque ModemManager quede enmascarado (ADR-0003). El número de
   serie es un dato de la instalación y no va al repositorio. `urd` es el único usuario con acceso al dispositivo
   (ADR-0002).
6. **Caja del tanque:**
   - IP65 con prensaestopas, el Mega sobre separadores y una bolsa desecante;
   - el HC-SR04 apunta al agua desde la tapa;
   - el DHT11 queda dentro de la caja, ventilado y rotulado «aire del tanque»;
   - la caja **no se conecta a tierra**: el aislamiento depende de que el dominio del tanque flote. Se rotula.
7. **Prueba en banco (aceptación del Gate 3)**, con el aislador, el cable de 10 m y el Mega emitiendo URD1:
   - 72 h seguidas sin desconexiones USB;
   - menos del 0,01 % de tramas perdidas, medido por los saltos del contador `n`;
   - 4,75 V o más en el pin de 5 V del Mega con los sensores midiendo;
   - `avrdude` reprograma el Mega 3 veces de 3 a través de la cadena completa;
   - tras desenchufar y volver a enchufar el cable, Urd reanuda solo en 30 s o menos (RNF01).

## Alternativas consideradas

| Opción | Pros | Contras | Riesgo de seguridad |
|---|---|---|---|
| **Mega en el tanque, USB activo y aislador junto al Pi** (elegida por Jeremi) | Sensores a centímetros; se reprograma desde el Pi; con alimentación por bus, Urd mide en el apagón; sin cambio de firmware | El Mega a la intemperie, dentro de una caja; presupuesto de corriente justo; un repetidor y un aislador en serie que validar | Bajo, con el aislador en el extremo del Pi |
| Mega junto al Pi y sensores por Cat6 (ADR-0001 de Urd) | El Mega bajo techo; materiales baratos | El eco del HC-SR04 viaja 9 m, fuera de su hoja de datos | Bajo |
| Mega en el tanque con RS-485 | Muy robusto, hasta 1200 m | Fuente junto al tanque (sin UPS), adaptador aislado y firmware nuevo. Queda como plan C | Bajo |
| Extensor USB sobre Cat6 | Sin cambio de firmware | Suele pedir fuente remota y no aísla | Medio |

## Consecuencias

- **Positivas:**
  - Medidas más fiables, sin señales del sensor por un cable largo.
  - El firmware se actualiza desde el Pi.
  - Con alimentación por bus, el tanque sigue medido durante los apagones.
- **Negativas / deuda asumida:**
  - El Mega queda expuesto a humedad y temperatura. La caja y el desecante se revisan dos veces al año.
  - El aislador de 300 mA y el cable con conductores gruesos son compras específicas. Este ADR no compra nada.
  - Abrir el puerto reinicia el Mega por DTR. El contrato URD1 ya lo cubre: espera la trama `H` y descarta lo
    anterior.
- **Impacto en el threat model:** cubre THR-015 (sobretensión por el cable exterior hasta el Pi y midgard).
- **Condiciones de revisión:**
  - fallo de la prueba en banco: plan B o plan C;
  - desconexiones USB sostenidas en operación, medidas por las reconexiones de RS07;
  - un aislador que se caliente o dé menos tensión de la esperada.
