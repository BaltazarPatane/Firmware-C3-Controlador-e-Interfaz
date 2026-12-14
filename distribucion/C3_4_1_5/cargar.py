#!/usr/bin/env python3
"""Carga local de C3 4.1.5 para la impresora cartesiana. No usa la red de Debian."""
import argparse
from datetime import datetime
import getpass
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import struct
import sys
import zlib

ROOT = Path(__file__).resolve().parent
IMAGES = (
    (0x000000, "bootloader.bin", 0x8000),
    (0x008000, "partition-table.bin", 0x1000),
    (0x010000, "esp32c3_marlin_wifi.bin", 0x1ef000),
    (0x200000, "web.bin", 0x200000),
)
WIFI_OFFSET = 0x1ff000
FLASH = 4 * 1024 * 1024
DEFAULT_NETWORK = ("192.168.0.254", "255.255.255.0", "192.168.0.1", "ARS_CAJA1")
KEYS = ("ROUTER_SSID", "ROUTER_PASSWORD", "STATIC_IP", "NETMASK", "GATEWAY", "PAIR_GROUP")
SETTINGS = dict(flash_mode="dio", flash_freq="80m", flash_size="4MB")


def checked_images(root=ROOT):
    folder = root / "binarios"
    manifest = json.loads((folder / "sha256.json").read_text(encoding="utf-8"))
    images = []
    for addr, name, limit in IMAGES:
        data = (folder / name).read_bytes()
        if not data or len(data) > limit or hashlib.sha256(data).hexdigest() != manifest.get(name):
            raise ValueError(f"Archivo incompleto o alterado ({name}). Volvé a extraer el ZIP.")
        if addr in (0, 0x10000) and (data[0] != 0xe9 or data[12:14] != b"\x05\x00"):
            raise ValueError("La imagen no corresponde a una ESP32-C3.")
        if addr == 0x10000 and data[48:80].split(b'\0',1)[0] != b'4.1.5':
            raise ValueError("La versión del firmware no coincide con la del cargador.")
        if addr == 0x8000:
            entries = []
            for e in range(0, len(data)-31, 32):
                magic, typ, sub, start, size, label, flags = struct.unpack_from('<HBBII16sI',data,e)
                if magic != 0x50aa: break
                entries.append((label.rstrip(b'\0'),typ,sub,start,size))
            expected = [(b'nvs',1,2,0x9000,0x6000),(b'phy_init',1,1,0xf000,0x1000),
                        (b'factory',0,0,0x10000,0x1ef000),(b'wifi_cfg',0x40,0,WIFI_OFFSET,4096),
                        (b'web',1,0x82,0x200000,0x200000)]
            if entries != expected: raise ValueError("Tabla de particiones incorrecta.")
        if addr == 0x200000 and len(data) != limit:
            raise ValueError("La imagen de la interfaz no tiene el tamaño previsto.")
        images.append((addr, data))
    return images


def read_config(path):
    path = Path(path.strip().strip('"')).expanduser()
    if path.is_dir():
        dirs = [path / 'c3/firmware', path / 'firmware', path]
        path = next((d/f for d in dirs for f in ('sdkconfig','sdkconfig.defaults') if (d/f).is_file()), None)
    if not path or not path.is_file():
        raise ValueError("No encontré sdkconfig ni sdkconfig.defaults. Indicá el archivo o cargá la red manualmente.")
    found = {}
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.startswith('CONFIG_BRIDGE_') or '=' not in line: continue
        name, value = line[len('CONFIG_BRIDGE_'):].split('=', 1)
        if name in KEYS:
            try: found[name] = json.loads(value)
            except ValueError: raise ValueError("No pude interpretar la configuración de red anterior.") from None
    if not all(isinstance(found.get(k),str) and found[k] for k in KEYS):
        raise ValueError("El archivo no contiene la red completa. Indicá el de la última compilación o usá la carga manual.")
    return tuple(found[k] for k in KEYS)


def wifi_record(ssid, password, address, mask, gateway, group):
    if not 1 <= len(ssid.encode('utf-8')) <= 32 or any(ord(c) < 32 for c in ssid):
        raise ValueError("El SSID debe ocupar entre 1 y 32 bytes.")
    if not (re.fullmatch(r'[ -~]{8,63}', password) or re.fullmatch(r'[0-9a-fA-F]{64}', password)):
        raise ValueError("Clave Wi-Fi inválida. Se admiten 8 a 63 caracteres ASCII o 64 hexadecimales.")
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,31}',group):
        raise ValueError("Grupo de cámara inválido.")
    ip, gw = map(ipaddress.IPv4Address, (address,gateway))
    net = ipaddress.IPv4Network((address,mask), strict=False)
    forbidden = (net.broadcast_address, net.network_address)
    if (str(net.netmask) != mask or gw not in net or ip == gw or ip in forbidden or gw in forbidden
            or ip.is_multicast or ip.is_loopback or ip.is_unspecified):
        raise ValueError("IP de la C3, máscara o puerta de enlace incompatibles.")
    fields = (ssid,password,address,mask,gateway,group)
    data = struct.pack("<8s33s65s16s16s16s32s", b"ARSC3V1", *(s.encode('utf-8') for s in fields))
    return (data + struct.pack('<I', zlib.crc32(data))).ljust(4096, b'\xff')


def backup(tool, esp, folder):
    print("Leyendo los 4 MiB que usa la C3 antes de escribir. Puede tardar varios minutos.")
    data = tool.read_flash(esp, 0, FLASH, flash_size='4MB')
    if not data or len(data) != FLASH or hashlib.md5(data).hexdigest() != esp.flash_md5sum(0, FLASH).lower():
        raise ValueError("No se verificó el respaldo. No se inició la escritura.")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = folder / ('C3_' + datetime.now().strftime('%Y%m%d_%H%M%S_%f') + '.bin')
    with os.fdopen(os.open(target, os.O_CREAT|os.O_EXCL|os.O_WRONLY, 0o600), 'wb') as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    if target.read_bytes() != data:
        raise ValueError("El respaldo en disco no coincide. No se inició la escritura.")
    print(f"Respaldo verificado en {target}. Puede contener la clave Wi-Fi. Guardalo en privado.")
    return target


def program(tool, port, baud, images, record, folder):
    with tool.detect_chip(port=port, baud=115200) as rom:
        if rom.CHIP_NAME != 'ESP32-C3':
            raise ValueError("El puerto no corresponde a una ESP32-C3. No se grabó nada.")
        if rom.secure_download_mode or rom.get_secure_boot_enabled() or rom.get_flash_encryption_enabled():
            raise ValueError("La placa usa protecciones incompatibles con esta carga. Se canceló sin escribir.")
        esp = tool.run_stub(rom)
        if baud != 115200: esp.change_baud(baud)
        tool.attach_flash(esp)
        size = tool.detect_flash_size(esp)
        if not size or tool.flash_size_bytes(size) < FLASH:
            raise ValueError("No se detectaron al menos 4 MiB de flash. No se grabó nada.")
        backup(tool, esp, folder)
        parts = sorted([*images,(WIFI_OFFSET, record)])
        print("Grabando firmware, red e interfaz. No desconectes la placa.")
        tool.write_flash(esp, parts, compress=True, **SETTINGS)
        tool.verify_flash(esp, parts, **SETTINGS)
        tool.reset_chip(esp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('puerto',nargs='?',help='COM de Windows o /dev/ttyACM0 en Linux')
    parser.add_argument('--config',help='carpeta del proyecto anterior o su sdkconfig')
    parser.add_argument('--baud',type=int,choices=(115200,230400,460800),default=460800)
    parser.add_argument('--comprobar',action='store_true',help='solo validar archivos sin conectar la placa')
    parser.add_argument('--puertos',action='store_true',help='solo listar puertos serie')
    args = parser.parse_args()
    print("Impresora cartesiana | ESP32-C3 4.1.5")
    images = checked_images()
    if args.comprobar:
        if args.config: wifi_record(*read_config(args.config))
        print("Archivos verificados. No se accedió al puerto serie.")
        return
    import esptool
    from serial.tools import list_ports
    if esptool.__version__ != '5.7.0':
        raise ValueError("Usá la versión de esptool indicada en requirements.txt.")
    if args.puertos or not args.puerto:
        ports = list(list_ports.comports())
        for dev in ports: print(f"  {dev.device}   {dev.description}")
        if not ports: print("No se encontraron puertos serie. Revisá el cable USB y el controlador de la placa.")
        if args.puertos: return
    port = args.puerto or input("Puerto de la C3 (ej. COM5 o /dev/ttyACM0): ").strip()
    if not port or '://' in port: raise ValueError("Se necesita un puerto USB local.")
    old = args.config or input("Carpeta de la versión anterior (C3-Huawei) o Enter para ingresar el Wi-Fi: ").strip()
    if old:
        values = read_config(old)
    else:
        ssid = input("Nombre exacto del Wi-Fi de 2,4 GHz: ")
        if not sys.stdin.isatty(): raise ValueError("Usá una terminal interactiva para ingresar la clave.")
        password = getpass.getpass("Clave Wi-Fi (oculta): ")
        if getpass.getpass("Repetí la clave: ") != password:
            raise ValueError("Las claves no coinciden.")
        values = (ssid, password, *DEFAULT_NETWORK)
    record = wifi_record(*values)
    ssid, _, address, mask, gateway, group = values
    print(f"Puerto {port} | Wi-Fi {ssid} | C3 {address} | Máscara {mask} | Router {gateway} | Grupo {group}")
    print("Comprobá la red y el puerto. La máquina debe estar fuera de servicio y sin posibilidad de movimiento.")
    if input("Escribí GRABAR para continuar o Enter para cancelar: ").strip() != "GRABAR":
        print("Cancelado sin acceder a la placa.")
        return
    program(esptool, port, args.baud, images, record, ROOT/'respaldos')
    print(f"Carga verificada. Conectate al Wi-Fi de la impresora y abrí http://{address}/api/network")
    print(f"Interfaz en http://{address}/")


if __name__ == '__main__':
    try: main()
    except (KeyboardInterrupt, EOFError):
        sys.exit("Proceso interrumpido. Si ya empezó a grabar, repetí la carga completa antes de usar la placa.")
    except ModuleNotFoundError:
        sys.exit("Instalá las dependencias con python -m pip install -r requirements.txt")
    except Exception as e:
        sys.exit(f"No se completó la operación. {e}")
