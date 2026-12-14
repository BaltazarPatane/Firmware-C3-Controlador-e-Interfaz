# Validación de la versión 4.1.5

Comprobaciones del 14 de diciembre de 2026 sobre el firmware C3, la interfaz y el paquete de carga. El código de Debian conserva sus once archivos originales.

| Comprobación | Resultado |
| --- | --- |
| Pruebas Python portables | 33 aprobadas |
| Escenarios C++ de núcleo, red y sesiones | 74 aprobados |
| Anuncio de Debian hacia el registro C3 | 1 aprobado |
| Aplicación web | 56 pruebas aprobadas |
| Compilación web y TypeScript | Sin errores |
| Firmware ESP32-C3 con ESP-IDF 6.1 | Compilado, versión de imagen 4.1.5 y hashes válidos |
| Cargador con esptool 5.7.0 y memoria simulada | 10 pruebas aprobadas |
| Servidor IDF HTTP/WebSocket en emulación | 22 comprobaciones aprobadas |
| Navegadores Chromium y WebKit | Video, rotación, ampliación, recuperación y cinco navegadores simultáneos |

El firmware ocupa 906.048 bytes y deja un 55 % libre en la partición de programa. Los recursos de la interfaz ocupan 832.611 bytes antes de generar la partición SPIFFS de 2 MB.

Los casos corregidos incluyen apertura de WebSocket que queda pendiente, cierre sin notificación del navegador, respuestas de ping sin estado actualizado, saturación de HTTP, vencimiento de sesiones, error inmediato del controlador Wi-Fi y fallo de UART al enviar `M112`. Las pruebas comprueban que la reconexión no repita movimientos y que el estado de emergencia permanezca bloqueado ante un fallo de envío.

La interfaz se probó también con los recursos comprimidos que sirve la C3 y una impresora simulada. Se verificaron los pasos 1/10/100/1000 mm, el valor inicial de 10 mm, los modos de consola, los avisos de drivers y una única solicitud de emergencia tras una pulsación continua.

En QEMU se ejecutó el binario distribuido con las funciones de arranque de radio simuladas. La UART1 envió `M115`, recibió identificación de Marlin, habilitó `M154 S1`, consultó `M114` y volvió a sincronizarse tras un reinicio simulado de la Mega. Las pruebas HTTP de emulación usaron una variante temporal con un cliente en la interfaz de bucle local, excluida de los binarios distribuidos. El emulador no comprueba la radio Wi-Fi física.

## Repetir las pruebas

Desde la raíz del repositorio, con Python y compiladores C/C++ disponibles.

```bash
python3 verificar.py
```

Para el cargador, instalá sus dependencias en el entorno de pruebas. Se ejecuta el escritor real de esptool contra memoria simulada y se compila el lector de configuración que usa el firmware. Una comprobación adicional verifica que los nueve archivos del ZIP coincidan byte a byte con su carpeta publicada.

```bash
python -m pip install -r distribucion/C3_4_1_5/requirements.txt
python distribucion/C3_4_1_5/cargar.py --comprobar
python -m unittest discover -s tests/cargador -v
```

Desde `c3/aplicacion/`.

```bash
npm ci --no-audit --no-fund
npm test
npm run build
npm run typecheck
```

Para las pruebas móviles opcionales, en una PC de pruebas con Playwright y sus dependencias del sistema.

```bash
python -m pip install aiohttp playwright
python -m playwright install chromium webkit
python tests/browser_mobile.py
```

La prueba de video con el servidor Debian original se encuentra en `tests/browser.test.mjs`. Requiere Node.js, Playwright, FFmpeg y la exportación web en `c3/aplicacion/out/`. No se instala en la PC de cámara.

## Límite de la validación

No se grabó ni se accionó hardware físico. Queda pendiente probar esta versión con la ESP32-C3, el router Huawei, la Mega y los celulares reales. El resultado del software no confirma una detención física ni el alcance de la red.
