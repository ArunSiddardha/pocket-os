/* Host check of certificate rules with the reader's own wolfSSL sources. tlstest host port name ca.pem */
#include <wolfssl/wolfcrypt/settings.h>
#include <wolfssl/ssl.h>
#include <arpa/inet.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>
void wolfSSL_Arduino_Serial_Print(const char* const m) { (void)m; }
int main(int c, char** v) {
  static char ca[8192];
  FILE* f = fopen(v[4], "r");
  fread(ca, 1, sizeof ca - 1, f);
  struct sockaddr_in a = {.sin_family = AF_INET, .sin_port = htons(atoi(v[2]))};
  inet_pton(AF_INET, v[1], &a.sin_addr);
  int s = socket(AF_INET, SOCK_STREAM, 0);
  if (connect(s, (void*)&a, sizeof a)) return puts("tcp failed"), 2;
  wolfSSL_Init();
  WOLFSSL_CTX* x = wolfSSL_CTX_new(wolfSSLv23_client_method());
  printf("load ca %d; ", wolfSSL_CTX_load_verify_buffer(x, (unsigned char*)ca, strlen(ca), WOLFSSL_FILETYPE_PEM));
  WOLFSSL* l = wolfSSL_new(x);
  wolfSSL_set_fd(l, s);
  wolfSSL_UseSNI(l, WOLFSSL_SNI_HOST_NAME, v[3], strlen(v[3]));
  wolfSSL_check_domain_name(l, v[3]);
  wolfSSL_UseKeyShare(l, WOLFSSL_ECC_X25519);
  wolfSSL_UseMaxFragment(l, WOLFSSL_MFL_2_11);
  int r = wolfSSL_connect(l);
  if (r != WOLFSSL_SUCCESS) return printf("REFUSED error %d\n", wolfSSL_get_error(l, r)), 1;
  printf("ACCEPTED %s %s; ", wolfSSL_get_version(l), wolfSSL_get_cipher(l));
  const char* q = "GET /v1/snapshot HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n";
  wolfSSL_write(l, q, strlen(q));
  char b[64] = {0};
  wolfSSL_read(l, b, 15);
  puts(b);
  return 0;
}
