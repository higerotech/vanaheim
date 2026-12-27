# Pruebas de aceptación protegidas de US-010

`prueba_t010_estado.py` cubre **AC-101** en T-010 (HIG-283): el estado global tiene el mismo valor que
`estado_global.estado` del resumen, y lo que falta o no se reconoce es SIN DATOS, nunca NORMAL.

Se ejecuta con el resto de T-010, desde la raíz del repositorio:

```sh
python tests/aceptacion/US-011/ejecutar_t010.py -v
```

El apoyo, los ejemplos, la tabla de casos y las decisiones del evaluador están en
[`../US-011/README.md`](../US-011/README.md).
