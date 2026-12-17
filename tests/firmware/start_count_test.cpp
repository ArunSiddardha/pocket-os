// start_count_test   c++ -std=c++20 start_count_test.cpp -o /tmp/t && /tmp/t
#include <cstdio>
#include <cstdlib>
#include "../../firmware/src/pocketos/core/StartCount.h"
#define CHECK(x) do { if (!(x)) { printf("FAIL line %d: %s\n", __LINE__, #x); exit(1); } } while (0)
using C = pocketos::StartCount;
int main() {
  C c{0xdeadbeef, 200, 1, 1, 1};               // random memory after power loss
  CHECK(!c.start(true) && c.failures == 0);
  // Crash 10 s after every start, past the crash report screen: third crash hands over.
  for (int i = 1; i <= 2; i++) { c.uptime(10000); CHECK(!c.start(true)); CHECK(c.failures == i); }
  c.uptime(10000); CHECK(c.start(true)); CHECK(c.failures == 0);
  // A good run clears the count, and a later crash starts again from 1.
  c = {C::MAGIC, 0, 0, 0, 0};
  c.start(false); c.start(true); CHECK(c.failures == 1);
  c.uptime(C::STABLE_MS); CHECK(c.failures == 1);          // crash report may still be showing
  c.uptime(C::STABLE_AFTER_CRASH_MS); CHECK(c.failures == 0);
  CHECK(!c.start(true)); CHECK(c.failures == 0);           // crash after a long good run is not a failed start
  // Ordinary restarts and sleeps never count.
  for (int i = 0; i < 10; i++) { CHECK(!c.start(false)); CHECK(c.failures == 0); }
  // Sleep does not clear earlier crashes.
  c.start(true); CHECK(c.failures == 1); c.stop(); CHECK(!c.start(false)); CHECK(c.failures == 1);
  // A hang counts through the timer, although the reset itself is ordinary.
  c = {C::MAGIC, 0, 0, 0, 0};
  bool over = c.start(false);
  for (int i = 0; i < 3; i++) { CHECK(!over); c.timedOut = 1; over = c.start(false); }
  CHECK(over);
  puts("PASS start count");
}
