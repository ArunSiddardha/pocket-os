// CrossPoint's file server must not reach the Mac's token.   c++ -std=c++20 -DPOCKETOS protected_paths_test.cpp -o /tmp/t && /tmp/t
#include <cstdio>
#include "../../firmware/src/network/ProtectedPaths.h"
int main() {
  int bad = 0;
  for (const char* p : {"/.pocketos/config.json", "/.pocketos", "/.POCKETOS/ca.pem", "//.pocketos//config.json", "/Books/../.pocketos/outbox.jsonl",
                        "/POCKET~1/config.json", "/.pocketos/cache/1.txt", "/.crosspoint/wifi.json"})
    if (!protectedpaths::isSensitivePath(p)) bad++, printf("OPEN %s\n", p);
  for (const char* p : {"/Books/a.epub", "/pocketos-x4pro.bin"})
    if (protectedpaths::isSensitivePath(p)) bad++, printf("BLOCKED %s\n", p);
  puts(bad ? "FAIL protected paths" : "PASS protected paths");
  return bad;
}
