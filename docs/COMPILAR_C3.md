# Compilar la C3 desde fuentes

Para instalar la versión ya compilada, usá el ZIP del [README](../README.md). Las siguientes instrucciones corresponden al desarrollo del firmware.

Se requiere Python 3.10 o posterior y ESP-IDF 6.1 activo. La interfaz preparada está incluida en `c3/firmware/web/`.

```bash
python configurar_red.py --ssid "NOMBRE_DE_TU_WIFI"
python configurar_red.py --comprobar
python compilar.py c3
```

El configurador solicita la contraseña sin mostrarla. Conservá la IP y el grupo que usa el servidor Debian existente. La configuración predeterminada usa C3 `192.168.0.254`, router `192.168.0.1`, máscara `255.255.255.0` y grupo `ARS_CAJA1`.

Para grabar la compilación local, usá el puerto real de la placa.

```bash
python compilar.py c3 --grabar COM5
```

En Linux, el puerto suele ser `/dev/ttyACM0` o `/dev/ttyUSB0` y puede usarse `python3`.

Si modificás la interfaz, instalá Node.js 22 y reconstruí la web antes de grabar.

```bash
python compilar.py c3 --reconstruir-web --grabar COM5
```

En Windows, abrí la terminal de ESP-IDF 6.1. En Linux, activá el SDK con `source /ruta/esp-idf/export.sh`. Comprobá el entorno con `idf.py --version`.

El firmware compilado con credenciales locales usa los parámetros de `sdkconfig`. Los binarios distribuidos sin credenciales leen el sector `wifi_cfg` que prepara el cargador. El cargador también escribe la tabla de particiones y la web.

La configuración generada y los respaldos son privados y están excluidos de Git. Para actualizar únicamente la C3, no ejecutes instaladores ni copies archivos a Debian.

```bash
python3 verificar.py
```

Las pruebas portables requieren compiladores C y C++. Las de interfaz se ejecutan desde `c3/aplicacion/` con `npm test`, `npm run build` y `npm run typecheck`. Las pruebas adicionales del cargador se describen en [VALIDACION.md](../VALIDACION.md).
