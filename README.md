# Firmware C3 · Impresora Cartesiana ARS

**Versión 4.1.5 · 14 de diciembre de 2026.** Control por Wi-Fi de la impresora 3D de viviendas del Astillero Río Santiago. La ESP32-C3 sirve la aplicación de celular y comunica los comandos con Marlin en la Arduino Mega 2560. La PC Debian entrega el video de la webcam directamente a los navegadores.

**[Descargar firmware listo para cargar](https://github.com/BaltazarPatane/Firmware-C3-Controlador-e-Interfaz/raw/refs/heads/main/distribucion/C3_4_1_5.zip)**

- Movimiento manual XYZ con pasos de **1, 10, 100 y 1000 mm** y coordenadas informadas por Marlin.
- Homing por eje o de todos los ejes, pausa y reanudación compartidas.
- Parada de emergencia mediante pulsación continua de **un segundo**. Informa si el envío de `M112` falla. La detención física se verifica en la máquina.
- Consola con envío manual de G-code y modos **Normal** y **Diagnóstico**.
- Seguimiento de impresiones desde SD con porcentaje y tiempo restante estimativos.
- Cámara con descubrimiento automático de Debian, giros de **90°**, ampliación y reconexión automática.
- Hasta **cinco dispositivos**, con dos pestañas por dirección IPv4. La cámara tiene su propio límite de seis transmisiones.
- Cola compartida que espera las confirmaciones reales de Marlin y mantiene juntos los comandos de cada movimiento manual.
- Recuperación del enlace al volver al celular y después de caídas de red, sin repetir movimientos automáticamente.
- Diagnóstico de Wi-Fi, sesiones, memoria y comunicación con Marlin en `/api/network`.

La red local funciona sin Internet. La versión 4.1.5 conserva el protocolo de la cámara y los archivos de Debian. La aplicación de PC por USB y el firmware de la Mega se mantienen en sus repositorios respectivos.

Para cargarla, descomprimí el ZIP y ejecutá `Cargar_Windows.cmd` con Python 3.10 o posterior. El cargador permite recuperar la configuración del proyecto anterior, hace un respaldo antes de escribir y verifica el firmware y la interfaz. En Linux, instalá `requirements.txt` en un entorno virtual y ejecutá `python cargar.py /dev/ttyACM0` desde la carpeta extraída. La primera instalación de dependencias necesita Internet.

La dirección predeterminada es [http://192.168.0.254/](http://192.168.0.254/). Si importás una configuración anterior, se utiliza su IP. Se requiere una ESP32-C3 con al menos 4 MB de flash, Wi-Fi de 2,4 GHz y la grabación completa mediante el cargador incluido.

| Recurso | Ubicación |
| --- | --- |
| Fuentes de firmware y aplicación | [`c3/`](c3/) |
| Cargador, binarios, hashes y parche | [`distribucion/C3_4_1_5/`](distribucion/C3_4_1_5/) |
| Compilación desde fuentes | [Guía de compilación](docs/COMPILAR_C3.md) |
| Pruebas y limitaciones | [Validación](VALIDACION.md) |
| Firmware de la Mega | [Impresora-Cartesiana](https://github.com/BaltazarPatane/Impresora-Cartesiana) |
| Aplicación de escritorio | [Controlador-Impresora-PC](https://github.com/BaltazarPatane/Controlador-Impresora-PC) |

UART1 a **115200 baudios**, TX GPIO5 hacia RX3 de la Mega y RX GPIO4 desde TX3 mediante la adaptación de tensión existente.

La versión fue compilada y probada por software. Está pendiente la validación física con la C3, el router Huawei y los celulares reales.

Desarrollo de **Baltazar Patané**, Astillero Río Santiago.
