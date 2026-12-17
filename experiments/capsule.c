/* Trusted Darwin worker. Native-endian fixed-width data, never source text. */
#include <errno.h>
#include <fcntl.h>
#include <float.h>
#include <math.h>
#include <stdint.h>
#include <string.h>
#include <sys/resource.h>
#include <unistd.h>

#ifndef __APPLE__
#error Darwin sandbox required
#endif
#if DBL_MANT_DIG != 53 || DBL_MAX_EXP != 1024 || defined(__FAST_MATH__)
#error Strict binary64 required
#endif

/* libSystem policy query, filter 0 = no argument. No sockets or traffic. */
extern int sandbox_check(pid_t, const char *, int, ...);

enum { N = 256, TOKENS = 63, DEPTH = 32, MIB = 1024 * 1024 };
static unsigned char input[4 + N * (8 + 1 + DEPTH * 9 + (DEPTH - 1)) + 1];
static double xs[N], stack[DEPTH][N], results[N * N];
typedef char storage_check[(sizeof(double) == 8 && sizeof input + sizeof xs +
                           sizeof stack + sizeof results < MIB) ? 1 : -1];
static size_t used, cursor;

static int limit(int id, rlim_t value) {
    struct rlimit r = {value, value};
    return setrlimit(id, &r) == 0 && getrlimit(id, &r) == 0 &&
           r.rlim_cur == value && r.rlim_max == value;
}

static int blocked(int flags) {
    int fd = open("canary", flags | O_NOFOLLOW);
    if (fd < 0) return errno == EPERM || errno == EACCES;
    close(fd);
    return 0;
}

/* Darwin rejects AS/DATA limits. Bound storage structurally and check
 * actual high-water RSS (bytes on Darwin), including the system runtime. */
static int memory_ok(void) {
    struct rusage usage;
    return getrusage(RUSAGE_SELF, &usage) == 0 &&
           usage.ru_maxrss > 0 && usage.ru_maxrss <= 64 * MIB;
}

static int guard(unsigned char *checks) {
    struct rlimit stack_limit;
    if (!limit(RLIMIT_CORE, 0)) return 10;
    if (!limit(RLIMIT_FSIZE, 0)) return 11;
    if (!limit(RLIMIT_CPU, 1)) return 12;
    if (!memory_ok()) return 13;
    if (!limit(RLIMIT_MEMLOCK, 0)) return 14;
    if (getrlimit(RLIMIT_STACK, &stack_limit) != 0 ||
        !stack_limit.rlim_cur || stack_limit.rlim_cur > 16 * MIB) return 15;
    if (!limit(RLIMIT_NOFILE, 8)) return 16;
    if (!limit(RLIMIT_NPROC, 0)) return 17;
    *checks |= 1;  /* resource limits */
    if (!blocked(O_RDONLY)) return 18;
    *checks |= 2;
    if (!blocked(O_WRONLY)) return 19;
    *checks |= 4;
    if (sandbox_check(getpid(), "network-outbound", 0) != 1) return 20;
    if (sandbox_check(getpid(), "network-inbound", 0) != 1) return 21;
    if (sandbox_check(getpid(), "network-bind", 0) != 1) return 22;
    *checks |= 8;  /* network */
    if (sandbox_check(getpid(), "process-fork", 0) != 1) return 23;
    *checks |= 16;
    return 0;
}

static int receive(void) {
    while (used < sizeof input) {
        ssize_t n = read(STDIN_FILENO, input + used, sizeof input - used);
        if (n == 0) return 1;
        if (n < 0) {
            if (errno == EINTR) continue;
            return 0;
        }
        used += (size_t)n;
    }
    return 0; /* one byte beyond the largest legal request */
}

static int take(void *out, size_t n) {
    if (n > used - cursor) return 0;
    memcpy(out, input + cursor, n);
    cursor += n;
    return 1;
}

static int number(double *out) {
    return take(out, sizeof *out) && isfinite(*out) && fabs(*out) <= 1e5;
}

static int evaluate(unsigned row, unsigned width) {
    unsigned char count;
    unsigned depth = 0;
    if (!take(&count, 1) || count == 0 || count > TOKENS) return 0;
    for (unsigned t = 0; t < count; ++t) {
        unsigned char op;
        if (!take(&op, 1)) return 0;
        if (op == 'x' || op == '#') {
            if (depth == DEPTH) return 0;
            double *dst = stack[depth++];
            if (op == 'x') {
                memcpy(dst, xs, width * sizeof(double));
            } else {
                double v;
                if (!number(&v)) return 0;
                for (unsigned i = 0; i < width; ++i) dst[i] = v;
            }
            continue;
        }
        if (depth < 2) return 0;
        --depth;
        double *a = stack[depth - 1];
        const double *b = stack[depth];
        switch (op) {
            case '+': for (unsigned i = 0; i < width; ++i) a[i] += b[i]; break;
            case '-': for (unsigned i = 0; i < width; ++i) a[i] -= b[i]; break;
            case '*': for (unsigned i = 0; i < width; ++i) a[i] *= b[i]; break;
            case '/':
                for (unsigned i = 0; i < width; ++i) {
                    if (b[i] == 0) return 0;
                    a[i] /= b[i];
                }
                break;
            default: return 0;
        }
        for (unsigned i = 0; i < width; ++i)
            if (!isfinite(a[i])) return 0;
    }
    if (depth != 1) return 0;
    memcpy(results + row * width, stack[0], width * sizeof(double));
    return 1;
}

static int send_bytes(const void *data, size_t size) {
    const unsigned char *p = data;
    while (size) {
        ssize_t n = write(STDOUT_FILENO, p, size);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) return 0;
        size -= (size_t)n;
        p += n;
    }
    return 1;
}

int main(void) {
    unsigned char header[4] = {'L', 'C', '1', 0};
    int status = guard(&header[3]);
    if (status) return status;
    uint16_t rows, width;
    if (!receive() || !take(&rows, 2) || !take(&width, 2) ||
        !rows || rows > N || !width || width > N) return 2;
    for (unsigned i = 0; i < width; ++i)
        if (!number(xs + i)) return 2;
    for (unsigned r = 0; r < rows; ++r) {
        if (!evaluate(r, width)) return 2;
        if (!memory_ok()) return 13;
    }
    if (cursor != used) return 2;
    if (!send_bytes(header, sizeof header)) return 3;
    return send_bytes(results, rows * width * sizeof(double)) ? 0 : 3;
}
