/* Diag 3: notify + send ONLY a file: URI for a TINY test payload that
 * already exists on the console (/data/hello_test.elf), without touching
 * rootdir, without copying anything.
 * Purpose: prove/disprove that elfldr's file: loading itself is safe on
 * 14.23. The tiny payload must be placed at /data/hello_test.elf first
 * (e.g. via FTP from the PC). If this powers off -> elfldr file: loading
 * (or the tiny payload) kills 14.23. If it completes and shows
 * "HELLO_TEST: I am alive" -> file: loading is safe; killer is the big
 * copy or browser.elf itself. */
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <ps5/kernel.h>

typedef struct notify_request {
    char useless1[45];
    char message[3075];
} notify_request_t;

extern int sceKernelSendNotificationRequest(int, notify_request_t *, size_t, int);

static void notify(const char *msg) {
    notify_request_t req;
    memset(&req, 0, sizeof(req));
    strncpy(req.message, msg, sizeof(req.message) - 1);
    sceKernelSendNotificationRequest(0, &req, sizeof(req), 0);
}

int main(void) {
    notify("DIAG3: started, asking elfldr for file:/data/hello_test.elf");
    int sock = socket(AF_INET, SOCK_STREAM, 0);
    if (sock < 0) { notify("DIAG3: socket FAILED"); return 1; }
    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_port = htons(9021);
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (connect(sock, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        notify("DIAG3: connect to 9021 FAILED");
        close(sock);
        return 1;
    }
    const char *req = "file:/data/hello_test.elf\n";
    send(sock, req, strlen(req), 0);
    close(sock);
    notify("DIAG3: request sent, done (watch for HELLO_TEST)");
    return 0;
}
