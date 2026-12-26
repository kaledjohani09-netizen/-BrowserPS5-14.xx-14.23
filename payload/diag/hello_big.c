#include <string.h>
typedef struct notify_request { char useless1[45]; char message[3075]; } notify_request_t;
extern int sceKernelSendNotificationRequest(int, notify_request_t *, size_t, int);
/* Force the array to stay in the binary: used section + referenced from main. */
__attribute__((used, section(".rodata.pad")))
static const unsigned char pad[256*1024] = {0x41,0x42,0x43,0x44};
extern const unsigned char pad_start_marker;
int main(void) {
    notify_request_t req;
    memset(&req, 0, sizeof(req));
    volatile unsigned int sink = pad[0] + pad[100000] + pad[sizeof(pad)-1];
    (void)sink;
    strncpy(req.message, "HELLO_BIG: I am alive (256KB pad)", sizeof(req.message) - 1);
    return sceKernelSendNotificationRequest(0, &req, sizeof(req), 0);
}
