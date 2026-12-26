/* Diag 2: notify + change rootdir + write ONE small test file to
 * /data/homebrew/browserps5-rn/diag-write.txt, then restore rootdir.
 * Does NOT copy the runtime, does NOT ask elfldr for anything.
 * If this powers off -> writing under the changed rootdir kills 14.23.
 * If it completes -> small writes are safe, killer is the big copy or
 * the file: request. */
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <sys/stat.h>
#include <fcntl.h>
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
    notify("DIAG2: started");
    pid_t pid = getpid();
    intptr_t rootdir = kernel_get_proc_rootdir(pid);
    kernel_set_proc_rootdir(pid, kernel_get_root_vnode());

    mkdir("/data/homebrew", 0755);
    mkdir("/data/homebrew/browserps5-rn", 0755);
    int fd = open("/data/homebrew/browserps5-rn/diag-write.txt",
                  O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd >= 0) {
        const char *s = "diag2 write ok\n";
        write(fd, s, strlen(s));
        close(fd);
        notify("DIAG2: small write OK");
    } else {
        notify("DIAG2: small write FAILED (see log)");
    }

    kernel_set_proc_rootdir(pid, rootdir);
    notify("DIAG2: done");
    return 0;
}
