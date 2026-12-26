/* Tiny test payload: placed at /data/hello_test.elf on the console and
 * loaded by elfldr via file: URI (see diag3). Only sends a notification.
 * This is the smallest possible file: load test — if even this kills the
 * console, elfldr file: loading on 14.23 is broken, full stop. */
#include <string.h>

typedef struct notify_request {
    char useless1[45];
    char message[3075];
} notify_request_t;

extern int sceKernelSendNotificationRequest(int, notify_request_t *, size_t, int);

int main(void) {
    notify_request_t req;
    memset(&req, 0, sizeof(req));
    strncpy(req.message, "HELLO_TEST: I am alive (file: load works)",
            sizeof(req.message) - 1);
    return sceKernelSendNotificationRequest(0, &req, sizeof(req), 0);
}
