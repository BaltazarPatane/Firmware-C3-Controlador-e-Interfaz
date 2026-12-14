#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>

namespace bridge {
// Firmware supplied without credentials reads this private data sector.
// It sits outside SPIFFS, NVS, and the executable. Never serve or log it.
struct WifiRecord {
  char magic[8];
  char ssid[33];
  char password[65];
  char address[16];
  char mask[16];
  char gateway[16];
  char group[32];
  uint8_t checksum[4];

  bool valid() const {
    if (std::memcmp(magic, "ARSC3V1", 8) != 0) return false;
    uint32_t crc = 0xffffffffU;
    auto bytes = reinterpret_cast<const uint8_t *>(this);
    for (size_t i = 0; i < offsetof(WifiRecord, checksum); ++i) {
      crc ^= bytes[i];
      for (unsigned j = 0; j < 8; ++j)
        crc = (crc >> 1) ^ ((crc & 1) ? 0xedb88320U : 0U);
    }
    crc = ~crc;
    for (unsigned i = 0; i < 4; ++i)
      if (checksum[i] != ((crc >> (8 * i)) & 255)) return false;
    return ssid[0] && !ssid[32] && !password[64] && std::strlen(password) >= 8 &&
           address[0] && !address[15] && mask[0] && !mask[15] &&
           gateway[0] && !gateway[15] && group[0] && !group[31];
  }
};
static_assert(sizeof(WifiRecord) == 190, "unexpected Wi-Fi record layout");
} // namespace bridge
