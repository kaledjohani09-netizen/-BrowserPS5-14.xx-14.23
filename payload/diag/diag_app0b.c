/* Diag app0b: steal the title's rootdir to read /app0.
 *
 * Why this exists (2026-12-28, proven by diag_app0 + boot-payload.log):
 * /app0 (the ShadowMount exFAT) is NEVER visible to an external payload
 * — not in the payload jail root (diag_app0 phase 1, 240s poll, title
 * open the whole time: ENOENT throughout) and not in the real root
 * (boot.elf polls there for 180s: MISSING throughout). /app0 exists only
 * as the ROOTDIR of the title process itself. So a payload that wants
 * the runtime files must borrow the title's rootdir vnode:
 *
 *   kernel_get_proc_rootdir(title_pid) -> set as OUR rootdir -> /app0
 *   resolves through the title's mount -> copy files out -> restore.
 *
 * This probe:
 *   1. Scans PIDs 1..4096 (kernel_get_proc walks allproc, read-only).
 *      For each live proc it reads the rootdir vnode. Candidates =
 *      procs whose rootdir differs from (a) the payload's own jail
 *      rootdir, (b) the real root vnode, and (c) pid 1's rootdir.
 *      (kernel_get_proc(0) with the <=0 quirk = SELF — never use 0.)
 *   2. For each candidate, briefly sets OUR rootdir to it and stats
 *      /app0 and /app0/browser.elf, then restores. The first candidate
 *      that sees /app0/browser.elf is almost certainly the title.
 *   3. Lists /app0 through that rootdir and logs the entries.
 *   4. Restores our original rootdir, logs, exits.
 *
 * The user just opens BrowserPS5 RN and keeps it open while this runs.
 * The scan takes seconds; a 4-minute retry window covers the case
 * where the probe was sent before the title was opened.
 *
 * Log: /data/homebrew/browserps5-rn/diag-app0b.log
 * Safety: only READS proc structures (same as SDK list_files sample),
 * only changes OUR OWN rootdir, restores it before exit. No writes to
 * the title, no signals, no threads touched.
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

#define LOG_FILE "/data/homebrew/browserps5-rn/diag-app0b.log"
#define MAX_PID 4096
#define RETRY_WINDOW_S 240
#define RETRY_STEP_S 10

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

/* Stat through the CURRENT rootdir. Returns 0 or -errno. */
static int probe_app0(long long *browser_size, int *entries) {
    struct stat st;
    if (stat("/app0", &st) != 0) return -errno;
    if (entries) {
        *entries = 0;
        DIR *d = opendir("/app0");
        if (d) {
            struct dirent *dp;
            while ((dp = readdir(d)) != NULL) {
                if (!strcmp(dp->d_name, ".") || !strcmp(dp->d_name, "..")) continue;
                (*entries)++;
            }
            closedir(d);
        }
    }
    if (stat("/app0/browser.elf", &st) != 0) return -errno;
    if (browser_size) *browser_size = (long long)st.st_size;
    return 0;
}

static void list_app0_short(void) {
    DIR *d = opendir("/app0");
    if (!d) {
        log_line("  list /app0: FAILED errno=%d (%s)", errno, strerror(errno));
        return;
    }
    char names[640];
    names[0] = 0;
    struct dirent *dp;
    int count = 0;
    while ((dp = readdir(d)) != NULL && count < 14) {
        if (!strcmp(dp->d_name, ".") || !strcmp(dp->d_name, "..")) continue;
        strncat(names, dp->d_name, sizeof(names) - strlen(names) - 2);
        strncat(names, " ", sizeof(names) - strlen(names) - 1);
        count++;
    }
    closedir(d);
    log_line("  /app0 entries: %s", names);
}

/* One scan pass. Returns title pid if found (and leaves rootdir
 * RESTORED to ours), 0 if no candidate saw /app0 this pass. */
static int scan_once(int self_pid, unsigned long self_root, unsigned long real_root,
                     unsigned long pid1_root, int *candidates_out) {
    int candidates = 0;
    for (int pid = 2; pid <= MAX_PID; pid++) {
        if (pid == self_pid) continue;
        if (!kernel_get_proc(pid)) continue; /* dead/nonexistent */
        unsigned long rd = kernel_get_proc_rootdir(pid);
        if (!rd) continue;
        if (rd == self_root || rd == real_root || rd == pid1_root) continue;
        candidates++;
        /* Borrow this proc's rootdir briefly, probe, restore. */
        if (kernel_set_proc_rootdir(self_pid, rd) != 0) continue;
        long long bsz = 0;
        int entries = 0;
        int rc = probe_app0(&bsz, &entries);
        if (rc == 0) {
            log_line("FOUND title pid=%d rootdir=0x%lx browser.elf=%lld bytes, /app0 entries=%d",
                     pid, rd, bsz, entries);
            list_app0_short();
            kernel_set_proc_rootdir(self_pid, self_root);
            *candidates_out = candidates;
            return pid;
        }
        kernel_set_proc_rootdir(self_pid, self_root);
    }
    *candidates_out = candidates;
    return 0;
}

int main(void) {
    notify("DIAG app0b: started - NOW open BrowserPS5 RN");

    pid_t self_pid = getpid();
    unsigned long self_root = kernel_get_proc_rootdir(self_pid);
    unsigned long real_root = kernel_get_root_vnode();
    unsigned long pid1_root = kernel_get_proc_rootdir(1);

    mkdir("/data/homebrew", 0755);
    mkdir("/data/homebrew/browserps5-rn", 0755);
    logf = fopen(LOG_FILE, "a");
    log_line("DIAG app0b starting (pid %d) self_root=0x%lx real_root=0x%lx pid1_root=0x%lx logf=%s",
             self_pid, self_root, real_root, pid1_root, logf ? "open" : "FAILED");

    int found_pid = 0;
    int waited = 0;
    while (waited <= RETRY_WINDOW_S) {
        int candidates = 0;
        found_pid = scan_once(self_pid, self_root, real_root, pid1_root, &candidates);
        log_line("scan pass at t=%ds: %d candidate proc(s) with non-standard rootdir, found=%d",
                 waited, candidates, found_pid);
        if (found_pid) break;
        if (waited == 0)
            notify("DIAG app0b: title not open yet - open BrowserPS5 RN now");
        sleep(RETRY_STEP_S);
        waited += RETRY_STEP_S;
    }

    /* Always end with OUR rootdir restored. */
    kernel_set_proc_rootdir(self_pid, self_root);

    if (found_pid) {
        log_line("RESULT: title pid=%d — its rootdir exposes /app0. boot.elf fix: borrow it for the copy.",
                 found_pid);
        notify("DIAG app0b: FOUND title - /app0 readable via its rootdir!");
    } else {
        log_line("RESULT: no proc rootdir exposed /app0 within %ds (title never opened during probe?)",
                 RETRY_WINDOW_S);
        notify("DIAG app0b: title rootdir not found - was BrowserPS5 RN open?");
    }
    if (logf) fclose(logf);
    return 0;
}
