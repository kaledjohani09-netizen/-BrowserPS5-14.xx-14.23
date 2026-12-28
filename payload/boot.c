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
 * NexHEN / kstuff stack support (firmware 14.xx, added 2026-12-28):
 *   - NexHEN v1.50 (ItsJokerZz/nexHEN) replaces etaHEN: it bundles
 *     elfldr-nxg on 9021 plus kstuff-ng. elfldr-nxg accepts the same
 *     "file:/path" URI on 9021 as the old elfldr (verified in
 *     ps-payload-dev/elfldr-nxg README), and unlike old elfldr it runs
 *     payloads in separate processes, so a crashed payload does not kill
 *     the loader. This payload therefore works unchanged on both loaders.
 *   - A custom kstuff build (e.g. kstuff-ng-p2k v1.05.2 by Pharaoh2k) is
 *     NOT sent over 9021 alongside NexHEN; per NexHEN docs it goes to
 *     /data/nexHEN/assets/services/kstuff.elf and NexHEN loads it instead
 *     of the bundled kstuff-ng. This payload only detects and logs which
 *     kstuff is in place; it never loads kstuff itself.
 *   - ask_elfldr() retries for up to ~15 s: while NexHEN is still booting
 *     (or right after elfldr-nxg replaces the old loader on 9021) a single
 *     connect can fail or be refused even though the loader comes up.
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
#define RUNTIME_MARKER "/data/homebrew/browserps5-rn/.runtime-revision"
#define RUNTIME_REVISION "BrowserPS5-rc17-14.23-runtime-sync1"
#define ELFLDR_PORT 9021
#define NEXHEN_DIR   "/data/nexHEN"
#define NEXHEN_KSTUFF "/data/nexHEN/assets/services/kstuff.elf"
#define NEXHEN_ELFLDR "/data/nexHEN/assets/services/elfldr-nxg.elf"

static FILE *logf;

/* Keep writes and loader-visible paths in the real root; use the title root
 * only while looking up sources mounted under /app0. */
static unsigned long g_title_root;
static void use_title_root(void) {
    kernel_set_proc_rootdir(getpid(), g_title_root);
}
static void use_real_root(void) {
    kernel_set_proc_rootdir(getpid(), kernel_get_root_vnode());
}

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

/* --- Title rootdir borrow (proven on console 2026-12-28, diag_app0b) ---
 * /app0 (the ShadowMount exFAT) is NEVER visible to an external payload:
 * not in the payload jail root (diag_app0: 240s poll, title open, ENOENT
 * throughout) and not in the real root (boot.elf's old 180s poll:
 * MISSING throughout). /app0 exists ONLY as the rootdir of the title
 * process itself. So: scan procs, find the one whose rootdir is
 * non-standard AND exposes /app0/browser.elf, borrow that rootdir for
 * the copy, then restore ours. Read-only proc walks (SDK list_files
 * style); only OUR rootdir is ever changed, and it is restored. */
#define MAX_PID_SCAN 4096

static int borrow_title_rootdir(pid_t self_pid, unsigned long self_root,
                                unsigned long *title_root_out, int *title_pid_out) {
    unsigned long real_root = kernel_get_root_vnode();
    unsigned long pid1_root = kernel_get_proc_rootdir(1);
    for (int pid = 2; pid <= MAX_PID_SCAN; pid++) {
        if (pid == self_pid) continue;
        if (!kernel_get_proc(pid)) continue; /* dead/nonexistent */
        unsigned long rd = kernel_get_proc_rootdir(pid);
        if (!rd) continue;
        if (rd == self_root || rd == real_root || rd == pid1_root) continue;
        if (kernel_set_proc_rootdir(self_pid, rd) != 0) continue;
        struct stat st;
        int ok = (stat("/app0/browser.elf", &st) == 0 && st.st_size > 0 &&
                  stat(APP_ROOT, &st) == 0);
        kernel_set_proc_rootdir(self_pid, self_root);
        if (ok) {
            *title_root_out = rd;
            *title_pid_out = pid;
            return 0;
        }
    }
    return -1;
}

static int copy_file(const char *src, const char *dst, off_t src_size, int force) {
    struct stat st;
    if (!force && stat(dst, &st) == 0 && st.st_size == src_size)
        return 0; /* already installed (same size) */
    if (force)
        log_line("force-copy: refreshing %s (%lld bytes)", src, (long long)src_size);
    use_title_root();
    int in = open(src, O_RDONLY);
    int open_err = errno;
    use_real_root();
    errno = open_err;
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

static int copy_tree(const char *src_dir, const char *dst_dir, int force) {
    struct stat st;
    if (stat(dst_dir, &st) != 0)
        mkdir(dst_dir, 0755);
    use_title_root();
    DIR *d = opendir(src_dir);
    int open_err = errno;
    use_real_root();
    errno = open_err;
    if (!d) {
        /* Keep errno: the caller surfaces it on-screen. Most common cause
         * on a real console: /app0 does not exist yet because the title
         * (ShadowMount exFAT) has not been opened — the payload was sent
         * before the game was launched. */
        int e = errno;
        log_line("opendir %s FAILED errno=%d (%s)", src_dir, e, strerror(e));
        errno = e;
        return -1;
    }
    int rc = 0;
    struct dirent *dp;
    while ((dp = readdir(d)) != NULL) {
        if (!strcmp(dp->d_name, ".") || !strcmp(dp->d_name, ".."))
            continue;
        char s[PATH_MAX], t[PATH_MAX];
        snprintf(s, sizeof(s), "%s/%s", src_dir, dp->d_name);
        snprintf(t, sizeof(t), "%s/%s", dst_dir, dp->d_name);
        struct stat sb;
        use_title_root();
        int have = stat(s, &sb);
        int stat_err = errno;
        use_real_root();
        errno = stat_err;
        if (have != 0) continue;
        if (S_ISDIR(sb.st_mode)) {
            if (copy_tree(s, t, force) != 0) rc = -1;
        } else if (S_ISREG(sb.st_mode)) {
            if (copy_file(s, t, sb.st_size, force) != 0) rc = -1;
        }
    }
    closedir(d);
    return rc;
}

/* Size-only checks can leave stale runtime files in place. Force one full
 * refresh if the marker is missing/outdated, then skip same-size files later. */
static int runtime_needs_refresh(void) {
    char version[128] = { 0 };
    FILE *f = fopen(RUNTIME_MARKER, "r");
    if (!f) return 1;
    if (!fgets(version, sizeof(version), f)) {
        fclose(f);
        return 1;
    }
    fclose(f);
    version[strcspn(version, "\r\n")] = '\0';
    return strcmp(version, RUNTIME_REVISION) != 0;
}

static int write_runtime_marker(void) {
    FILE *f = fopen(RUNTIME_MARKER, "w");
    if (!f) return -1;
    int ok = fprintf(f, "%s\n", RUNTIME_REVISION) >= 0;
    if (fclose(f) != 0) ok = 0;
    return ok ? 0 : -1;
}

/* Report which HEN/kstuff stack is resident, without touching it.
 * NexHEN v1.50 on 14.xx: elfldr-nxg serves 9021 and kstuff-ng is bundled.
 * A custom kstuff.elf in the services dir (e.g. kstuff-ng-p2k) replaces
 * the bundled one. Old etaHEN leaves /data/etaHEN behind but is replaced
 * by NexHEN with no reboot. Detection is log-only: the file: URI below
 * works on both the old elfldr and elfldr-nxg. */
static void detect_stack(void) {
    struct stat st;
    if (stat(NEXHEN_DIR, &st) == 0) {
        log_line("stack: NexHEN dir present (%s)", NEXHEN_DIR);
        if (stat(NEXHEN_KSTUFF, &st) == 0)
            log_line("stack: custom kstuff at %s (%lld bytes) — NexHEN loads this instead of bundled kstuff-ng",
                     NEXHEN_KSTUFF, (long long)st.st_size);
        else
            log_line("stack: no custom kstuff.elf — NexHEN bundled kstuff-ng in use");
        if (stat(NEXHEN_ELFLDR, &st) == 0)
            log_line("stack: elfldr-nxg asset present (%lld bytes) — loader on 9021 is elfldr-nxg",
                     (long long)st.st_size);
        else
            log_line("stack: elfldr-nxg asset not found by that name (loader may be built-in)");
    } else if (stat("/data/etaHEN", &st) == 0) {
        log_line("stack: etaHEN dir present, no NexHEN dir — old loader/kstuff may be resident");
    } else {
        log_line("stack: neither NexHEN nor etaHEN dir found");
    }
}

static int ask_elfldr_once(void) {
    int sock = socket(AF_INET, SOCK_STREAM, 0);
    if (sock < 0) { log_line("socket: %s", strerror(errno)); return -1; }
    struct timeval tv; tv.tv_sec = 3; tv.tv_usec = 0;
    setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
    setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_port = htons(ELFLDR_PORT);
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (connect(sock, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        int e = errno;
        close(sock);
        errno = e;
        return -1;
    }
    char req[512];
    int len = snprintf(req, sizeof(req), "file:%s\n", BROWSER_ELF);
    ssize_t sent = send(sock, req, (size_t)len, 0);
    if (sent != len) {
        log_line("elfldr request: %zd of %d bytes", sent, len);
        close(sock);
        return -1;
    }
    shutdown(sock, SHUT_WR);
    log_line("asked loader (elfldr/elfldr-nxg) for file:%s", BROWSER_ELF);
    char response[256];
    ssize_t received = recv(sock, response, sizeof(response) - 1, 0);
    if (received > 0) {
        response[received] = '\0';
        log_line("loader response (%zd bytes): %s", received, response);
    } else if (received == 0) {
        log_line("loader closed request with no text response");
    } else if (errno == EAGAIN || errno == EWOULDBLOCK) {
        log_line("loader gave no response within 3s (request may have launched)");
    } else {
        log_line("loader response read failed: %s", strerror(errno));
    }
    close(sock);
    return 0;
}

/* Retry: right after NexHEN boots, elfldr-nxg replaces the old loader on
 * 9021; a single-shot connect can be refused during that handover.
 * elfldr-nxg runs payloads in separate processes, so asking again is safe
 * (a duplicate browser.elf spawn is harmless — the title finds the
 * already-listening UIProcess on 9050). */
static int ask_elfldr(void) {
    for (int attempt = 1; attempt <= 15; attempt++) {
        if (ask_elfldr_once() == 0) return 0;
        log_line("loader connect attempt %d/15 failed (%s) — retrying in 1s",
                 attempt, strerror(errno));
        sleep(1);
    }
    return -1;
}

/* browser.elf ships in the TITLE folder (/app0/browser.elf), not inside
 * the runtime tree. Always refresh it: a same-sized stale/corrupt copy in
 * /data must not survive merely because its length matches the source. */
static int install_browser_elf(void) {
    struct stat st;
    use_title_root();
    int have = stat("/app0/browser.elf", &st);
    int stat_err = errno;
    use_real_root();
    errno = stat_err;
    if (have != 0) {
        log_line("stat /app0/browser.elf: %s", strerror(errno));
        return -1;
    }
    if (copy_file("/app0/browser.elf", BROWSER_ELF, st.st_size, 1) != 0)
        return -1;
    if (stat(BROWSER_ELF, &st) != 0 || st.st_size == 0) {
        log_line("FAIL %s missing/empty after copy (%s)", BROWSER_ELF, strerror(errno));
        return -1;
    }
    log_line("browser.elf refreshed at %s (%lld bytes)", BROWSER_ELF, (long long)st.st_size);
    return 0;
}

/* Probe elfldr's file: reader. A non-ELF file should be read successfully
 * and then rejected by the ELF parser, producing "Error spawning payload". */
static int probe_elfldr_file_read(const char *probe_path, const char *label) {
    int sock = socket(AF_INET, SOCK_STREAM, 0);
    if (sock < 0) {
        log_line("%s probe: socket failed: %s", label, strerror(errno));
        return -1;
    }
    struct timeval tv; tv.tv_sec = 3; tv.tv_usec = 0;
    setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));
    setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_port = htons(ELFLDR_PORT);
    addr.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (connect(sock, (struct sockaddr *)&addr, sizeof(addr)) != 0) {
        int e = errno;
        close(sock);
        log_line("%s probe: connect failed: %s", label, strerror(e));
        return -1;
    }

    char req[512];
    int len = snprintf(req, sizeof(req), "file:%s\n", probe_path);
    ssize_t sent = 0;
    while (len > 0 && sent < len) {
        ssize_t n = send(sock, req + sent, (size_t)(len - sent), 0);
        if (n <= 0) {
            int e = errno;
            close(sock);
            log_line("%s probe: sent %zd of %d bytes: %s", label, sent, len, strerror(e));
            return -1;
        }
        sent += n;
    }
    shutdown(sock, SHUT_WR);

    char response[256];
    size_t used = 0;
    while (used < sizeof(response) - 1) {
        ssize_t n = recv(sock, response + used, sizeof(response) - 1 - used, 0);
        if (n < 0) {
            if (errno == EAGAIN || errno == EWOULDBLOCK) break;
            int e = errno;
            close(sock);
            log_line("%s probe: recv failed: %s", label, strerror(e));
            return -1;
        }
        if (n == 0) break;
        used += (size_t)n;
    }
    close(sock);
    response[used] = '\0';

    if (strstr(response, "Error spawning payload")) {
        log_line("%s probe PASS: loader read file; non-ELF rejection is expected", label);
        return 0;
    }
    if (strstr(response, "Error reading URI payload")) {
        log_line("%s probe FAIL: loader could not read %s (response: %s)", label, probe_path, response);
        return -1;
    }
    log_line("%s probe inconclusive: response bytes=%zu (%s)", label, used,
             used ? response : "no text response");
    return -1;
}

/* Create a sparse non-ELF file exactly as large as browser.elf. If this fails
 * with "Error reading URI payload", the loader has a large-file/resource
 * problem independent of BrowserPS5's ELF contents. */
static int probe_elfldr_large_file_read(void) {
    static const char *probe_path = "/data/homebrew/browserps5-rn/large-read-probe.bin";
    struct stat browser_st;
    if (stat(BROWSER_ELF, &browser_st) != 0 || browser_st.st_size <= 0) {
        log_line("large-file probe: cannot stat browser.elf (%s)", strerror(errno));
        return -1;
    }
    int fd = open(probe_path, O_WRONLY | O_CREAT | O_TRUNC, 0644);
    if (fd < 0) {
        log_line("large-file probe: create failed: %s", strerror(errno));
        return -1;
    }
    if (ftruncate(fd, browser_st.st_size) != 0) {
        int e = errno;
        close(fd);
        unlink(probe_path);
        log_line("large-file probe: ftruncate to %lld failed: %s",
                 (long long)browser_st.st_size, strerror(e));
        return -1;
    }
    if (close(fd) != 0) {
        int e = errno;
        unlink(probe_path);
        log_line("large-file probe: close failed: %s", strerror(e));
        return -1;
    }
    log_line("large-file probe: sparse test file is %lld bytes (same as browser.elf)",
             (long long)browser_st.st_size);
    int rc = probe_elfldr_file_read(probe_path, "same-size sparse");
    unlink(probe_path);
    return rc;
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
    detect_stack();

    /* /app0 (ShadowMount exFAT) is invisible to this payload in BOTH
     * roots — it exists only as the title process's own rootdir
     * (proven by diag_app0/diag_app0b, 2026-12-28). So instead of
     * polling a path we can never see, scan for the title proc and
     * borrow its rootdir for the copy, then restore ours. The title
     * must be OPEN (it mounts /app0 at launch); poll up to 180s
     * rescanning, telling the user on-screen to open it. */
    unsigned long title_root = 0;
    int title_pid = 0;
    {
        int waited = 0;
        while (borrow_title_rootdir(pid, (unsigned long)rootdir,
                                    &title_root, &title_pid) != 0) {
            if (waited == 0) {
                log_line("preflight: title proc not found yet — waiting for BrowserPS5 RN to open");
                notify("BrowserPS5: waiting... open BrowserPS5 RN now (boot.elf is waiting for it)");
            }
            if (waited >= 180) {
                log_line("preflight TIMEOUT after %ds: no proc rootdir exposes /app0", waited);
                notify("BrowserPS5: timed out waiting for the title - open BrowserPS5 RN, then send boot.elf again");
                if (logf) fclose(logf);
                kernel_set_proc_rootdir(pid, rootdir);
                return EXIT_FAILURE;
            }
            sleep(3);
            waited += 3;
        }
        log_line("preflight OK after waiting %ds: title pid=%d rootdir=0x%lx",
                 waited, title_pid, title_root);
    }
    notify("BrowserPS5: preparing runtime (first boot copies ~230 MB)...");

    /* Read /app0 sources through the title root, but keep the active root
     * real so all /data destinations match the namespace used by elfldr. */
    g_title_root = title_root;
    use_real_root();
    log_line("copy: read from title root (pid %d), write to real /data", title_pid);

    /* 2. browser.elf first (14.9 MB, seconds): it lives in the title
     *    folder, not the runtime tree. Installing it BEFORE the big
     *    runtime copy means the title's own fallback (patched
     *    start_browser() sends the file: URI) can succeed even while
     *    the runtime copy below is still running — no race where the
     *    title times out waiting for the UIProcess and exits. */
    int copy_rc = 0;
    if (install_browser_elf() != 0) {
        log_line("FAIL browser.elf install incomplete — see lines above");
        notify("BrowserPS5: browser.elf copy FAILED — check boot-payload.log");
        copy_rc = -1;
    }

    /* 3. Install the bundled runtime to /data/homebrew. */
    if (copy_rc == 0) {
        int force_runtime = runtime_needs_refresh();
        if (force_runtime)
            log_line("runtime revision missing/outdated; forcing one full runtime refresh");
        else
            log_line("runtime revision current; skipping same-size runtime files");
        int rc = copy_tree(APP_ROOT, DEST_ROOT, force_runtime);
        if (rc != 0) {
            int e = errno;
            char msg[256];
            snprintf(msg, sizeof(msg),
                     "BrowserPS5: runtime copy FAILED errno=%d %s - see boot-payload.log",
                     e, strerror(e));
            log_line("FAIL runtime copy incomplete errno=%d (%s) — see lines above", e, strerror(e));
            notify(msg);
            copy_rc = -1;
        } else {
            log_line("runtime ready at %s", DEST_ROOT);
            if (force_runtime) {
                if (write_runtime_marker() == 0)
                    log_line("runtime marker saved: %s", RUNTIME_REVISION);
                else
                    log_line("runtime marker not saved (%s); next boot will refresh again",
                             strerror(errno));
            }
        }
    }

    /* Restore OUR rootdir before anything else (loader ask, exit). */
    kernel_set_proc_rootdir(pid, rootdir);
    log_line("restored own rootdir after copy");
    if (copy_rc != 0) {
        if (logf) fclose(logf);
        return EXIT_FAILURE;
    }

    /* Check file: access independently of the large ELF. This only asks
     * elfldr to read our non-executable text log; it cannot run the log. */
    probe_elfldr_file_read(LOG_FILE, "small-file");
    probe_elfldr_large_file_read();

    /* 4. Ask the loader on 9021 (old elfldr or NexHEN's elfldr-nxg) to
     *    load browser.elf from disk (short file: URI). */
    if (ask_elfldr() != 0) {
        notify("BrowserPS5: loader did not answer on 9021 (check NexHEN is loaded)");
        if (logf) fclose(logf);
        return EXIT_FAILURE;
    }
    notify("BrowserPS5: browser starting — open BrowserPS5 RN");
    notify("BrowserPS5 APP READY - browser is up, open BrowserPS5 RN now");
    log_line("done; UIProcess will listen on 9050 and open the title");

    if (logf) fclose(logf);
    return EXIT_SUCCESS;
}
