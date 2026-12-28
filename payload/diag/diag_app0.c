/* Diag app0: does a payload see the title's /app0 mount?
 *
 * Why this exists (2026-12-28, from the user's boot-payload.log):
 * boot.elf polls /app0/runtime/homebrew for 180s AFTER changing its proc
 * rootdir to the real root — and /app0 stayed MISSING the whole time,
 * even while the user had BrowserPS5 RN open (title visible ~1 min).
 * Two hypotheses:
 *   H1: /app0 is only visible inside the title process's own namespace
 *       (payload jail root), so the payload must look BEFORE changing
 *       rootdir — or never change it for the copy step.
 *   H2: the real-root vnode genuinely has no /app0 (it is a per-title
 *       mount), and the payload jail rootdir is the only place it
 *       exists — same conclusion: look in the payload's own root.
 * Either way this probe answers it directly:
 *   Phase 1 (payload's OWN jail, rootdir untouched): poll /app0 for up
 *     to 240s. Log every state change + heartbeat. This is the moment
 *     the user opens BrowserPS5 RN.
 *   Phase 2 (after the same rootdir change boot.elf makes): stat /app0
 *     and open /app0/browser.elf again, log both results, then restore.
 * The user just needs to open the title while this runs and read the
 * on-screen notifications / the log file afterwards.
 *
 * Log: /data/homebrew/browserps5-rn/diag-app0.log
 * NOTE: phase 1 runs in the payload jail root — if /data/... is not
 * reachable there, the log open fails and the probe falls back to
 * on-screen notifications only (still enough to answer the question).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#include <dirent.h>
#include <sys/stat.h>
#include <ps5/kernel.h>

typedef struct notify_request {
    char useless1[45];
    char message[3075];
} notify_request_t;

extern int sceKernelSendNotificationRequest(int, notify_request_t *, size_t, int);

#define LOG_FILE "/data/homebrew/browserps5-rn/diag-app0.log"

static FILE *logf;

static void log_line(const char *fmt, ...) {
    char buf[1024];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);
    if (logf) { fputs(buf, logf); fputc('\n', logf); fflush(logf); }
    printf("%s\n", buf);
}

static void notify(const char *msg) {
    notify_request_t req;
    memset(&req, 0, sizeof(req));
    strncpy(req.message, msg, sizeof(req.message) - 1);
    sceKernelSendNotificationRequest(0, &req, sizeof(req), 0);
}

static int path_exists(const char *p, long long *size_out) {
    struct stat st;
    if (stat(p, &st) != 0) return -errno;
    if (size_out) *size_out = (long long)st.st_size;
    return 0;
}

static void list_app0(void) {
    DIR *d = opendir("/app0");
    if (!d) {
        log_line("  list /app0: opendir FAILED errno=%d (%s)", errno, strerror(errno));
        return;
    }
    char names[512];
    names[0] = 0;
    struct dirent *dp;
    int count = 0;
    while ((dp = readdir(d)) != NULL && count < 12) {
        if (!strcmp(dp->d_name, ".") || !strcmp(dp->d_name, "..")) continue;
        strncat(names, dp->d_name, sizeof(names) - strlen(names) - 2);
        strncat(names, " ", sizeof(names) - strlen(names) - 1);
        count++;
    }
    closedir(d);
    log_line("  /app0 entries (%d shown): %s", count, names);
}

int main(void) {
    notify("DIAG app0: started - NOW open BrowserPS5 RN");

    pid_t pid = getpid();
    intptr_t orig_rootdir = kernel_get_proc_rootdir(pid);

    mkdir("/data/homebrew", 0755);
    mkdir("/data/homebrew/browserps5-rn", 0755);
    logf = fopen(LOG_FILE, "a");
    log_line("DIAG app0 starting (pid %d), logf=%s", pid, logf ? "open" : "FAILED");
    if (!logf) {
        notify("DIAG app0: cannot open log in jail root (expected) - watching screen only");
    }

    /* ---- Phase 1: payload's own jail root, rootdir NOT touched ---- */
    log_line("phase1: polling /app0 in payload jail root (rootdir untouched)...");
    int last_state = -999;
    int waited = 0;
    int found = 0;
    while (waited <= 240) {
        long long sz = 0;
        int rc_app0 = path_exists("/app0", NULL);
        int rc_brow = path_exists("/app0/browser.elf", &sz);
        int rc_rt = path_exists("/app0/runtime/homebrew", NULL);
        int state = (rc_app0 == 0) ? 2 : (rc_app0 == -ENOENT ? 1 : 0);
        if (state != last_state) {
            last_state = state;
            log_line("phase1 t=%ds: /app0 rc=%d (%s) browser.elf rc=%d (%s) size=%lld runtime rc=%d (%s)",
                     waited, rc_app0, rc_app0 == 0 ? "present" : strerror(-rc_app0),
                     rc_brow, rc_brow == 0 ? "present" : strerror(-rc_brow), sz,
                     rc_rt, rc_rt == 0 ? "present" : strerror(-rc_rt));
            if (rc_app0 == 0) {
                found = 1;
                notify("DIAG app0: /app0 VISIBLE in payload jail root!");
                list_app0();
                break;
            }
        }
        if (waited % 30 == 0 && waited > 0)
            log_line("phase1 t=%ds: still waiting for /app0...", waited);
        sleep(3);
        waited += 3;
    }
    if (!found) {
        log_line("phase1 RESULT: /app0 NEVER appeared in payload jail root within 240s");
        notify("DIAG app0: /app0 NOT seen in jail root - title must be opened during probe");
    } else {
        log_line("phase1 RESULT: /app0 VISIBLE in payload jail root (H1 confirmed if phase2 loses it)");
    }

    /* ---- Phase 2: same rootdir change boot.elf makes ---- */
    log_line("phase2: changing proc rootdir to real root (like boot.elf)...");
    int32_t rc = kernel_set_proc_rootdir(pid, kernel_get_root_vnode());
    log_line("phase2: kernel_set_proc_rootdir rc=%d", rc);
    {
        long long sz = 0;
        int rc_app0 = path_exists("/app0", NULL);
        int rc_brow = path_exists("/app0/browser.elf", &sz);
        int rc_rt = path_exists("/app0/runtime/homebrew", NULL);
        log_line("phase2 (real root): /app0 rc=%d (%s) browser.elf rc=%d (%s) size=%lld runtime rc=%d (%s)",
                 rc_app0, rc_app0 == 0 ? "present" : strerror(-rc_app0),
                 rc_brow, rc_brow == 0 ? "present" : strerror(-rc_brow), sz,
                 rc_rt, rc_rt == 0 ? "present" : strerror(-rc_rt));
        if (rc_app0 == 0) {
            notify("DIAG app0: /app0 VISIBLE after rootdir change too");
            list_app0();
        } else {
            notify("DIAG app0: /app0 GONE after rootdir change (this is boot.elf's bug)");
        }
    }
    kernel_set_proc_rootdir(pid, orig_rootdir);
    log_line("phase2: rootdir restored. done.");
    notify("DIAG app0: done - check diag-app0.log");
    if (logf) fclose(logf);
    return 0;
}
