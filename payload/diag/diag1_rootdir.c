/* Diag 1: notify + change proc rootdir to real root, then RESTORE it.
 * Does NOT copy files, does NOT ask elfldr for anything.
 * If this powers off the console -> kernel_set_proc_rootdir on 14.23 is
 * the killer. If it completes -> rootdir is safe, killer is later. */
#include <stdio.h>
#include <string.h>
#include <unistd.h>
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
    notify("DIAG1: started (notify only)");
    pid_t pid = getpid();
    intptr_t rootdir = kernel_get_proc_rootdir(pid);
    notify("DIAG1: got old rootdir");
    int32_t rc = kernel_set_proc_rootdir(pid, kernel_get_root_vnode());
    notify(rc == 0 ? "DIAG1: rootdir changed OK" : "DIAG1: rootdir change FAILED");
    /* restore immediately — leave process exactly as found */
    kernel_set_proc_rootdir(pid, rootdir);
    notify("DIAG1: rootdir restored, done");
    return 0;
}
