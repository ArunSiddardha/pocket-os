// image_check_test FILE [offset:value | -length]  -> prints "valid boardtag pocketos size"
#include <CommonCrypto/CommonDigest.h>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <iterator>
#include <vector>
#include "../../firmware/src/pocketos/core/ImageCheck.h"
struct Sha {
  CC_SHA256_CTX c;
  void begin() { CC_SHA256_Init(&c); }
  void add(const uint8_t* d, size_t n) { CC_SHA256_Update(&c, d, (CC_LONG)n); }
  void finish(uint8_t* o) { CC_SHA256_Final(o, &c); }
};
int main(int argc, char** argv) {
  std::ifstream f(argv[1], std::ios::binary);
  std::vector<uint8_t> v((std::istreambuf_iterator<char>(f)), {});
  if (argc > 2) {
    if (argv[2][0] == '-') v.resize(v.size() - atoi(argv[2] + 1));
    else { char* e; size_t at = strtoul(argv[2], &e, 0); v.at(at) ^= (uint8_t)strtoul(e + 1, nullptr, 0); }
  }
  for (size_t chunk : {64u, 4097u, 8192u}) {
    std::vector<uint8_t> buf(chunk);
    Sha s;
    auto i = pocketos::checkImage(v.size(), [&](size_t at, uint8_t* o, size_t n) {
      if (at + n > v.size()) return false;
      memcpy(o, v.data() + at, n);
      return true; }, s, buf.data(), chunk);
    printf("%d %d %d %zu%s", i.valid, i.crosspointX4Pro, i.pocketOs, i.size, chunk == 8192 ? "\n" : " | ");
  }
}
