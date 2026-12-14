#pragma once
#include <array>
#include <cstdint>
#include <cstddef>

namespace bridge {
// A concurrent receive can update "last" after the serial task sampled "now".
inline bool sessionExpired(uint64_t now, uint64_t last) {
  return now >= last && now - last > 18000;
}
// Only the HTTP server task touches this table. Track preconnects until a
// handler owns the request. File transfers and WebSockets never enter a purge.
template <size_t Capacity> class PendingHttp {
  struct Entry { int fd = -1; uint64_t since = 0; };
  std::array<Entry, Capacity> entries_{};
public:
  bool opened(int fd, uint64_t now) {
    if (fd < 0) return false;
    taken(fd);
    for (auto &entry : entries_)
      if (entry.fd < 0) { entry = {fd, now}; return true; }
    return false;
  }
  void taken(int fd) {
    for (auto &entry : entries_)
      if (entry.fd == fd) entry.fd = -1;
  }
  template <typename Close> void expire(uint64_t now, Close close) {
    for (auto &entry : entries_) {
      if (entry.fd < 0 || now < entry.since || now - entry.since < 5000) continue;
      const int fd = entry.fd;
      entry.fd = -1;
      close(fd);
    }
  }
};
} // namespace bridge
