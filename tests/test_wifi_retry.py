"""Run the actual C3 Wi-Fi retry code against a simulated ESP-IDF driver."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(shutil.which('g++'), 'g++ is required for the router retry test')
class RouterRetry(unittest.TestCase):
    def test_retry_after_synchronous_failure_only(self):
        source = (Path(__file__).resolve().parents[1] / 'c3/firmware/main/main.cpp').read_text()
        functions = source[source.index('static void connect_router()'):source.index('static void network_task(')]
        main = r'''
#include <atomic>
#include <cassert>
#include <cstdint>
using esp_err_t = int;
const int ESP_OK = 0;
static int calls = 0, result = 1;
static std::atomic<bool> wifi_ready{false}, connect_retry{false};
static std::atomic<uint32_t> connect_errors{0};
static int esp_wifi_connect() { ++calls; return result; }
#define ESP_LOGW(...) ((void)0)
''' + functions + r'''
int main() {
  uint64_t next = 0;
  connect_router();
  retry_router(100,next);
  retry_router(3099,next);
  assert(calls == 1);
  retry_router(3100,next);
  assert(calls == 2 && connect_errors.load() == 2);
  result = ESP_OK;
  retry_router(3102,next);
  retry_router(6102,next);
  retry_router(50000,next);
  assert(calls == 3 && !connect_retry.load());
  result = 1;
  connect_router();
  retry_router(60000,next);
  wifi_ready.store(true);
  retry_router(64000,next);
  assert(calls == 4 && next == 0);
}
'''
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'retry.cpp'
            path.write_text(main)
            target = path.with_suffix('')
            subprocess.run(['g++','-std=c++17','-Werror','-Wall',path,'-o',target],check=True)
            subprocess.run([target],check=True)
