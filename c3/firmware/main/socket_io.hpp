#pragma once
#include <cerrno>
#include <chrono>
#include <cstddef>
#include <sys/select.h>
#include <sys/socket.h>

namespace bridge {
// IDF does not retry partial WebSocket writes. Bound wait per frame part so
// that a congested browser cannot monopolize the shared server task.
inline int sendNonblockingFramePart(int fd, const char *data, size_t length,
                                    int flags) {
  using namespace std::chrono;
  if (fd < 0) return -1;
  const auto deadline = steady_clock::now() + milliseconds(16);
  size_t offset = 0;
  while (offset < length) {
    const int n = ::send(fd, data + offset, length - offset, flags | MSG_DONTWAIT);
    if (n > 0) {
      offset += static_cast<size_t>(n);
      if (offset == length) break;
    } else if (n == 0 || (errno != EAGAIN && errno != EWOULDBLOCK && errno != EINTR)) {
      return -1;
    }
    const auto remaining = duration_cast<microseconds>(deadline - steady_clock::now()).count();
    if (remaining <= 0) return -1;
    timeval wait{};
    wait.tv_usec = static_cast<decltype(wait.tv_usec)>(remaining);
    fd_set writable;
    FD_ZERO(&writable);
    FD_SET(fd, &writable);
    if (::select(fd + 1, nullptr, &writable, nullptr, &wait) <= 0) return -1;
  }
  return static_cast<int>(offset);
}
} // namespace bridge
