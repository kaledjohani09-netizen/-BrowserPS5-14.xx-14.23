/*
 * BrowserPS5-14.23-Study — payload/boot.c
 *
 * Automatic first-run boot for the self-contained BrowserPS5 exFAT on
 * firmware 14.23. Built with the open ps5-payload-sdk (prospero-clang).
 *
 * Why this exists (the two 14.23 blockers):
 *   1. The stock title pushes browser.elf (14.9 MB) to elfldr over TCP
 *      9021; on 14.23 that connection dies after ~130-147 KB
 *      (BreadJS/elnino#53), so the title shows the splash and exits.
 *   2. browser.elf / WebKit hard-code /user/homebrew paths (WebProcess,
 *      NetworkProcess, libWebKitFull, fonts, SSL, data). tools/
 *      patch_runtime_paths.py rewrites that prefix in place to
 *      /data/homebrew (same length, no re-signing).
 *
 * This payload runs BEFORE the title (sent once over 9021, ~100 KB, well
 * under the 14.23 transfer limit) and does, with no manual step:
 *   1. Drops the payload jail root (kernel_set_proc_rootdir to the real
 *      root vnode) so /data/... paths resolve on the real filesystem —
 *      the same trick the SDK's list_files sample uses.
 *   2. Copies the runtime bundled in the mounted app image
 *      (/app0/runtime/homebrew/...) to /data/homebrew/... (skip-if-same-
 *      size), creating directories as needed. Runs once; later boots
 *      only verify sizes.
 *   3. Sends elfldr a one-line "file:/data/homebrew/browserps5-rn/
 *      browser.elf" URI over 127.0.0.1:9021 — elfldr reads the file from
 *      disk itself; nothing large crosses the socket.
 *   4. browser.elf (UIProcess) then listens on 9050 and opens the title
 *      itself, exactly like the stock flow. The title finds the waiting
 *      UIProcess and never calls its own start_browser().
 *
 * Log: /data/homebrew/browserps5-rn/boot-payload.log
 * On-screen notification reports progress/failure.
 *
 * Usage (once per boot, before opening the title):
 *   send payload/boot.elf to elfldr:9021 (any sender), then open
 *   BrowserPS5 RN from the home screen. tools/start-all.sh does both.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdarg.h>
#include <errno.h>
#include <fcntl.h>
#include <unistd.h>
#include <dirent.h>
#include <limits.h>
#include <netinet/in.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>

#include <ps5/kernel.h>

typedef struct notify_request {
    char useless1[45];
    char message[3075];
} notify_request_t;

extern int sceKernelSendNotificationRequest(int, notify_request_t *, size_t, int);

#define APP_ROOT    "/app0/runtime/homebrew"
#define DEST_ROOT   "/data/homebrew"
#define BROWSER_ELF "/data/homebrew/browserps5-rn/browser.elf"
#define LOG_FILE    "/data/homebrew/browserps5-rn/boot-payload.log"
#define ELFLDR_PORT 9021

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

static int copy_file(const char *src, const char *dst, off_t src_size) {
    struct stat st;
    if (stat(dst, &st) == 0 && st.st_size == src_size)
        return 0; /* already installed (same size) */
    int in = open(src, O_RDONLY);
    if (in < 0) { log_line("open %s: %s", src, strerror(errno)); return -1; }
    /* write to .part then rename, so an interrupted copy never looks done */
    char tmp[PATH_MAX];
    snprintf(tmp, sizeof(tmp), "%s.part", dst);
    int out = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0755);
    if (out < 0) { log_line("create %s: %s", tmp, strerror(errno)); close(in); return -1; }
    char buf[65536];
    ssize_t n;
    off_t total = 0;
    int ok = 1;
    while ((n = read(in, buf, sizeof(buf))) > 0) {
        ssize_t done = 0;
        while (done < n) {
            ssize_t w = write(out, buf + done, (size_t)(n - done));
            if (w <= 0) { ok = 0; break; }
            done += w;
        }
        if (!ok) break;
        total += n;
    }
    close(in);
    if (close(out) != 0) ok = 0;
    if (!ok || total != src_size) {
        log_line("copy %s -> %s: %lld of %lld bytes", src, dst,
                 (long long)total, (long long)src_size);
        unlink(tmp);
        return -1;
    }
    if (rename(tmp, dst) != 0) {
        log_line("rename %s -> %s: %s", tmp, dst, strerror(errno));
        unlink(tmp);
        return -1;
    }
    return 0;
}

static int copy_tree(const char *src_dir, const char *dst_dir) {
    struct stat st;
    if (stat(dst_dir, &st) != 0)
        mkdir(dst_dir, 0755);
    DIR *d = opendir(src_dir);
    if (!d) { log_line("opendir %s: %s", src_dir, strerror(errno)); return -1; }
    int rc = 0;
    struct dirent *dp;
    while ((dp = readdir(d)) != NULL) {
        if (!strcmp(dp->d_name, ".") || !strcmp(dp->d_name, ".."))
            continue;
        char s[PATH_MAX], t[PATH_MAX];
        snprintf(s, sizeof(s), "%s/%s", src_dir, dp->d_name);
        snprintf(t, sizeof(t), "%s/%s", dst_dir, dp->d_name);
        struct stat sb;
        if (stat(s, &sb) != 0) continue;
        if (S_ISDIR(sb.st_mode)) {
            if (copy_tree(s, t) != 0) rc = -1;
        } else if (S_ISREG(sb.st_mode)) {
            if (copy_file(s, t, sb.st_size) != 0) rc = -1;
        }
    }
    closedir(d);
    return rc;
}

static int ask_elfldr(void) {
    int sock = socket(AF_INET, SOCK_STREAM, 0);
    if (sock < 0) { log_line("socket: %s", strerror(errno)); return -1; }
    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_port = htons(ELFLDR_PORT);
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (connect(sock, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        log_line("connect 127.0.0.1:%d: %s", ELFLDR_PORT, strerror(errno));
        close(sock);
        return -1;
    }
    char req[512];
    int len = snprintf(req, sizeof(req), "file:%s\n", BROWSER_ELF);
    ssize_t sent = send(sock, req, (size_t)len, 0);
    close(sock);
    if (sent != len) { log_line("elfldr request: %zd of %d bytes", sent, len); return -1; }
    log_line("asked elfldr for file:%s", BROWSER_ELF);
    return 0;
}

/* browser.elf ships in the TITLE folder (/app0/browser.elf), not inside
 * the runtime tree — copy it next to the installed runtime so the
 * file: URI below points at a real file. Skip-if-same-size like the rest. */
static int install_browser_elf(void) {
    struct stat st;
    if (stat("/app0/browser.elf", &st) != 0) {
        log_line("stat /app0/browser.elf: %s", strerror(errno));
        return -1;
    }
    if (copy_file("/app0/browser.elf", BROWSER_ELF, st.st_size) != 0)
        return -1;
    if (stat(BROWSER_ELF, &st) != 0 || st.st_size == 0) {
        log_line("FAIL %s missing/empty after copy (%s)", BROWSER_ELF, strerror(errno));
        return -1;
    }
    log_line("browser.elf ready at %s (%lld bytes)", BROWSER_ELF, (long long)st.st_size);
    return 0;
}

int main(void) {
    /* First line, before anything else: proves the payload was received,
     * loaded and entered — if this notification never appears, the
     * problem is delivery/loading, not the copy logic below. */
    notify("BrowserPS5 boot payload started");

    /* 1. Real filesystem root (payloads start jailed to their own root). */
    pid_t pid = getpid();
    intptr_t rootdir = kernel_get_proc_rootdir(pid);
    kernel_set_proc_rootdir(pid, kernel_get_root_vnode());

    mkdir("/data/homebrew", 0755);
    mkdir("/data/homebrew/browserps5-rn", 0755);
    logf = fopen(LOG_FILE, "a");
    log_line("BrowserPS5 boot payload starting (pid %d)", pid);
    notify("BrowserPS5: preparing runtime (first boot copies ~230 MB)...");

    /* 2. Install the bundled runtime to /data/homebrew. */
    int rc = copy_tree(APP_ROOT, DEST_ROOT);
    if (rc != 0) {
        log_line("FAIL runtime copy incomplete — see lines above");
        notify("BrowserPS5: runtime copy FAILED — check boot-payload.log");
        if (logf) fclose(logf);
        kernel_set_proc_rootdir(pid, rootdir);
        return EXIT_FAILURE;
    }
    log_line("runtime ready at %s", DEST_ROOT);

    /* 2b. browser.elf lives in the title folder, not the runtime tree. */
    if (install_browser_elf() != 0) {
        log_line("FAIL browser.elf install incomplete — see lines above");
        notify("BrowserPS5: browser.elf copy FAILED — check boot-payload.log");
        if (logf) fclose(logf);
        kernel_set_proc_rootdir(pid, rootdir);
        return EXIT_FAILURE;
    }

    /* 3. Ask elfldr to load browser.elf from disk (short file: URI). */
    if (ask_elfldr() != 0) {
        notify("BrowserPS5: elfldr did not answer on 9021");
        if (logf) fclose(logf);
        kernel_set_proc_rootdir(pid, rootdir);
        return EXIT_FAILURE;
    }
    notify("BrowserPS5: browser starting — open BrowserPS5 RN");
    log_line("done; UIProcess will listen on 9050 and open the title");

    if (logf) fclose(logf);
    kernel_set_proc_rootdir(pid, rootdir);
    return EXIT_SUCCESS;
}
