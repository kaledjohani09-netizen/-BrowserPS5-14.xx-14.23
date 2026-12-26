#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <unistd.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <dirent.h>
#include <errno.h>
typedef struct notify_request { char useless1[45]; char message[3075]; } notify_request_t;
extern int sceKernelSendNotificationRequest(int, notify_request_t *, size_t, int);
/* Reference many libc functions so the binary imports like ftpsrv (86 imports).
 * The loader on 14.23 may reject tiny-import payloads; this tests that. */
int main(void) {
    notify_request_t req;
    memset(&req, 0, sizeof(req));
    /* touch many imports (results unused except notify) */
    char buf[64];
    snprintf(buf, sizeof buf, "%d %s %p", (int)getpid(), strerror(EINVAL), (void*)malloc(16));
    struct stat st; stat("/data", &st);
    DIR *d = opendir("/data"); if (d) closedir(d);
    int fd = open("/data", O_RDONLY); if (fd >= 0) close(fd);
    (void)atoi("42"); (void)strlen(buf); (void)strcmp(buf,"x"); (void)strstr(buf,"x");
    strncpy(req.message, "HELLO_MANY: alive (many imports)", sizeof(req.message) - 1);
    return sceKernelSendNotificationRequest(0, &req, sizeof(req), 0);
}
