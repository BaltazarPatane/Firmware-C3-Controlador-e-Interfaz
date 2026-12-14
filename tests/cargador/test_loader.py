"""Run the real esptool writer against simulated flash and the C3 record reader."""
import unittest,hashlib,zlib,sys,tempfile,json,subprocess,shutil,os
from pathlib import Path
from unittest.mock import patch
from contextlib import ExitStack
import esptool
from esptool.targets.esp32c3 import ESP32C3ROM
ROOT = Path(__file__).resolve().parents[2]
RELEASE = ROOT / 'distribucion/C3_4_1_5'
sys.path.insert(0, str(RELEASE))
import cargar as c

class Stub(ESP32C3ROM):
    IS_STUB=True
    secure_download_mode=False
    FLASH_WRITE_SIZE=0x4000
    def __init__(self):
        self.mem=bytearray(b'\xd3'*c.FLASH)
        self.log=[]
        self.reset=False
        self.broken=False
    def __exit__(self,*args):pass
    def get_chip_revision(self):return 4
    def get_minor_chip_version(self):return 4
    def get_major_chip_version(self):return 0
    def get_secure_boot_enabled(self):return False
    def get_flash_encryption_enabled(self):return False
    def get_encrypted_download_disabled(self):return False
    def get_secure_boot_v1_enabled(self):return False
    def change_baud(self,b):self.b=b
    def flash_set_parameters(self,s):assert s==len(self.mem)
    def flash_md5sum(self,a,n):return hashlib.md5(self.mem[a:a+n]).hexdigest() if not self.broken else 'unreadable'
    def read_flash(self,a,n,progress):return bytes(self.mem[a:a+n])
    def flash_defl_begin(self,u,n,a,**kw):
        self.offset=a; self.algo=zlib.decompressobj(); self.log.append((a,u))
    def flash_defl_block(self,block,seq,**kw):
        data=self.algo.decompress(block)
        self.mem[self.offset:self.offset+len(data)]=data
        self.offset+=len(data)
    def flash_defl_finish(self,*args,**kwargs):
        assert self.algo.eof
    def hard_reset(self,*a,**k):self.reset=True

class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reader_dir = tempfile.TemporaryDirectory(prefix='c3-record-reader-')
        cls.addClassCleanup(cls.reader_dir.cleanup)
        cls.reader = Path(cls.reader_dir.name) / ('reader.exe' if os.name == 'nt' else 'reader')
        subprocess.run(['g++', '-std=c++17', '-Werror', '-Wall', '-Wextra',
                        '-I', ROOT / 'c3/firmware/main',
                        Path(__file__).with_name('wifi_record_reader.cpp'),
                        '-o', cls.reader], check=True)
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name)
        self.img=c.checked_images()
        self.old=('WiFi de pruebas','test\\pwd"123',*c.DEFAULT_NETWORK)
        self.rec=c.wifi_record(*self.old)
    def run_loader(self,esp,size='4MB'):
        with ExitStack() as ctx:
            for name, val in [('detect_chip',esp),('run_stub',esp),('attach_flash',None),('detect_flash_size',size)]:
                ctx.enter_context(patch.object(esptool,name,return_value=val))
            ctx.enter_context(patch.object(esptool.cmds,'detect_flash_size',return_value=size))
            c.program(esptool,'SIMULATED',460800,self.img,self.rec,self.folder)
    def test_01_actual_esptool_software_flash(self):
        esp=Stub()
        self.run_loader(esp)
        self.assertEqual([a for a,b in esp.log],[0,0x8000,0x10000,0x1ff000,0x200000])
        self.assertEqual(len(esp.mem),c.FLASH)
        self.assertEqual(esp.mem[0x9000:0x10000],b'\xd3'*0x7000)
        self.assertEqual(esp.mem[c.WIFI_OFFSET:0x200000],self.rec)
        self.assertEqual(esp.mem[0x200000:],self.img[-1][1])
        self.assertEqual(esp.mem[0x10000:0x10000+len(self.img[2][1])],self.img[2][1])
        self.assertEqual(next(self.folder.glob('*.bin')).read_bytes(),b'\xd3'*c.FLASH)
        self.assertTrue(esp.reset)
    def test_02_unsupported_part_does_not_write(self):
        e=Stub(); e.CHIP_NAME='ESP32-S3'
        with self.assertRaises(ValueError): self.run_loader(e)
        self.assertFalse(e.log)
    def test_03_protected_device_does_not_write(self):
        e=Stub(); e.secure_download_mode=True
        with self.assertRaises(ValueError):self.run_loader(e)
        self.assertFalse(e.log)
    def test_04_small_part_does_not_write(self):
        e=Stub()
        with self.assertRaises(ValueError):self.run_loader(e,'2MB')
        self.assertFalse(e.log)
    def test_05_bad_readback_does_not_write(self):
        e=Stub(); e.broken=True
        with self.assertRaisesRegex(ValueError,"respaldo"):self.run_loader(e)
        self.assertFalse(e.log)
    def test_06_old_idf_project(self):
        p=self.folder/'C3-Huawei/c3/firmware'
        p.mkdir(parents=True)
        for name,fs in [('sdkconfig.defaults',self.old),('sdkconfig',('otra Wi-Fi','3xample wifi','192.168.1.254','255.255.255.0','192.168.1.1','TEST'))]:
            f=p/name
            f.write_text(''.join('CONFIG_BRIDGE_'+key+'='+json.dumps(value)+'\r\n' for key,value in zip(c.KEYS,fs)), encoding='utf-8')
            self.assertEqual(c.read_config(str(p.parents[1])),fs)
            self.assertEqual(c.read_config(str(f)),fs)
    def test_07_record_read_by_actual_firmware_code(self):
        for vals in [self.old,('Á'*16, 'a'*64, *c.DEFAULT_NETWORK), ('W'*32, 'w'*63, '192.168.1.254','255.255.255.0','192.168.1.1','A'*31)]:
            rec=c.wifi_record(*vals)
            self.assertEqual(len(rec),4096)
            self.assertEqual(tuple(subprocess.check_output([self.reader],input=rec).decode().splitlines()),vals)
    def test_08_record_corruption(self):
        for i in (0,8,61,120,180,189):
            raw=bytearray(self.rec);raw[i]^=1
            self.assertNotEqual(subprocess.run([self.reader],input=raw,capture_output=True).returncode,0)
    def test_09_invalid_settings(self):
        for i,value in enumerate(['a'*33,'short','192.168.0.0','255.0.255.0','192.168.1.1','bad group!']):
            vals=list(self.old);vals[i]=value
            with self.assertRaises(ValueError):c.wifi_record(*vals)
    def test_10_modified_binary(self):
        shutil.copytree(c.ROOT/'binarios',self.folder/'binarios')
        f=self.folder/'binarios/web.bin'
        f.write_bytes(b'?'+f.read_bytes()[1:])
        with self.assertRaises(ValueError): c.checked_images(self.folder)

    def test_11_zip_matches_published_files(self):
        import zipfile
        with zipfile.ZipFile(RELEASE.with_suffix('.zip')) as archive:
            self.assertIsNone(archive.testzip())
            for member in archive.infolist():
                if member.is_dir():
                    continue
                relative = Path(member.filename).relative_to('C3_4_1_5')
                self.assertEqual(archive.read(member), (RELEASE / relative).read_bytes())

if __name__=='__main__':unittest.main(verbosity=2)
