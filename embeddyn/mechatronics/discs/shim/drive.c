/* Gives one program an optical drive that is not there: the drive of embeddyn's Disc workspace. Loaded with LD_PRELOAD by with-drive.sh.
 *
 * What the program opens as /dev/sr*, /dev/scd*, /dev/cd*, /dev/dvd*, /dev/bd* becomes a connection to the drive; its SCSI commands (SG_IO),
 * the questions of <linux/cdrom.h>, and reading go over it. The computer's real drives and /dev/sg* cannot be opened by the program at all:
 * if the emulated drive does not answer, opening fails. The program needs no rights, and nothing on the computer is changed.
 * Programs that are linked statically or run as another user (setuid) do not load this; for them there is iSCSI.
 *
 * With -DFLOPPY it is the drive of the Floppy workspace instead: /dev/fd0 and its like, which can be written and formatted too. */
#define _GNU_SOURCE
#include <arpa/inet.h>
#include <dlfcn.h>
#include <errno.h>
#include <fcntl.h>
#include <linux/cdrom.h>
#include <linux/fd.h>
#include <linux/fs.h>
#include <netinet/tcp.h>
#include <pthread.h>
#include <scsi/sg.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/sysmacros.h>
#include <sys/uio.h>
#include <unistd.h>

#define MOST 1024
#ifdef FLOPPY
#define BLOCK 512
#define MAJOR 2
#else
#define BLOCK 2048
#define MAJOR 11
#endif
#define REAL(ret, name, ...) static ret (*real)(__VA_ARGS__); if (!real) real = (ret (*)(__VA_ARGS__))dlsym(RTLD_NEXT, name)

static struct { int on; off64_t at; } files[MOST];
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;

static int port(void) { const char *p = getenv("EMBEDDYN_DRIVE_PORT"); return p ? atoi(p) : 0; }
static int mine(int fd) { return fd >= 0 && fd < MOST && files[fd].on; }

/* 1: the emulated drive. 2: a real device that must stay out of reach. */
static int which(const char *path)
{
    if (!path || !strncmp(path, "/proc/self/fd/", 14)) return path && mine(atoi(path + 14));
    if (strncmp(path, "/dev/", 5)) return 0;
    const char *p = path + 5;
    if (!strncmp(p, "fd/", 3)) return mine(atoi(p + 3));       /* an open file, given on by its number */
#ifdef FLOPPY
    if (!strncmp(p, "floppy", 6) || (!strncmp(p, "fd", 2) && p[2] >= '0' && p[2] <= '9')) return 1;
    return 0;
#endif
    if (!strncmp(p, "sg", 2) && p[2] >= '0' && p[2] <= '9') return 2;
    if (!strncmp(p, "sr", 2) && p[2] >= '0' && p[2] <= '9') return 1;
    if (!strncmp(p, "scd", 3) && p[3] >= '0' && p[3] <= '9') return 1;
    if (!strncmp(p, "cdrom", 5) || !strncmp(p, "cdrw", 4) || !strncmp(p, "dvd", 3) || !strcmp(p, "bd") || !strncmp(p, "bdrom", 5)) return 1;
    if (!strncmp(p, "disk/by-", 8)) {                            /* these names lead to real devices */
        char to[4096]; ssize_t n = readlink(path, to, sizeof to - 1);
        if (n > 0) { to[n] = 0; const char *last = strrchr(to, '/'); if (last && !strncmp(last, "/sr", 3)) return 2; }
    }
    return 0;
}

static int link_up(void)
{
    struct sockaddr_in to = {.sin_family = AF_INET, .sin_port = htons((uint16_t)port()), .sin_addr.s_addr = htonl(INADDR_LOOPBACK)};
    int fd = port() ? socket(AF_INET, SOCK_STREAM, 0) : -1, one = 1;
    if (fd < 0 || fd >= MOST || connect(fd, (struct sockaddr *)&to, sizeof to)) { if (fd >= 0) close(fd); errno = ENXIO; return -1; }
    setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof one);
    return fd;
}

static int all(int fd, void *data, size_t size, int out)
{
    for (char *p = data; size;) {
        ssize_t n = out ? send(fd, p, size, MSG_NOSIGNAL) : recv(fd, p, size, 0);
        if (n < 0 && errno == EINTR) continue;
        if (n < 0 && (errno == EAGAIN || errno == EWOULDBLOCK)) { usleep(500); continue; }
        if (n <= 0) return -1;
        p += n; size -= (size_t)n;
    }
    return 0;
}

struct done { uint8_t status, sense_size; uint32_t size; uint8_t sense[64]; };

/* One command. "E", way (1 in, 2 out, 0 none), length of the command, 16 bytes of it, size; then the data, all numbers with the high byte first. */
static int command(int fd, const uint8_t *cdb, int long_, int way, void *data, uint32_t size, struct done *d)
{
    uint8_t head[23] = {'E', (uint8_t)way, (uint8_t)long_}, back[6];
    memcpy(head + 3, cdb, long_ > 16 ? 16 : (size_t)long_);
    uint32_t wire = htonl(size);
    memcpy(head + 19, &wire, 4);
    memset(d, 0, sizeof *d);
    pthread_mutex_lock(&lock);
    int bad = all(fd, head, sizeof head, 1) || (way == 2 && all(fd, data, size, 1)) || all(fd, back, 6, 0);
    if (!bad) {
        d->status = back[0]; d->sense_size = back[1];
        memcpy(&wire, back + 2, 4); d->size = ntohl(wire);
        bad = d->sense_size > sizeof d->sense || d->size > (way == 1 ? size : 0) || all(fd, d->sense, d->sense_size, 0) || all(fd, data, d->size, 0);
    }
    pthread_mutex_unlock(&lock);
    if (bad) { errno = EIO; return -1; }
    return 0;
}

static int simple(int fd, const uint8_t *cdb, int long_, int way, void *data, uint32_t size)
{
    struct done d;
    for (int turn = 0; turn < 3; turn++) {
        if (command(fd, cdb, long_, way, data, size, &d)) return -1;
        if (!d.status) return (int)d.size;
        if ((d.sense[2] & 15) != 6) break;                      /* a new disc is told once; then it goes on */
    }
    errno = (d.sense[2] & 15) == 2 ? ENOMEDIUM : (d.sense[2] & 15) == 7 ? EROFS : EIO;
    return -1;
}

static off64_t length(int fd)
{
    uint8_t cdb[10] = {0x25}, back[8];
    if (simple(fd, cdb, 10, 1, back, 8) != 8) return 0;
    uint32_t last = (uint32_t)back[0] << 24 | (uint32_t)back[1] << 16 | (uint32_t)back[2] << 8 | back[3];
    return last ? ((off64_t)last + 1) * BLOCK : 0;
}

/* -- opening -- */
static int opened(int flags)
{
    int fd = link_up();
    if (fd < 0) return -1;
    uint8_t ready[6] = {0};
    if (!(flags & O_NONBLOCK) && simple(fd, ready, 6, 0, NULL, 0) < 0) { int e = errno; REAL(int, "close", int); real(fd); errno = e; return -1; }
#ifdef FLOPPY
    uint8_t mode[6] = {0x1A, 0, 0x3F, 0, 4}, back[4];
    if ((flags & O_ACCMODE) != O_RDONLY && simple(fd, mode, 6, 1, back, 4) == 4 && back[2] & 0x80) { REAL(int, "close", int); real(fd); errno = EROFS; return -1; }
#endif
    if (flags & O_CLOEXEC) fcntl(fd, F_SETFD, FD_CLOEXEC);
    files[fd].on = 1; files[fd].at = 0;
    return fd;
}
#define MODE mode_t mode = 0; if (flags & (O_CREAT | O_TMPFILE)) { va_list a; va_start(a, flags); mode = va_arg(a, mode_t); va_end(a); }
#define KIND(path) { int w = which(path); if (w == 1) return opened(flags); if (w == 2) { errno = ENXIO; return -1; } }
int open(const char *path, int flags, ...) { MODE KIND(path) REAL(int, "open", const char *, int, ...); return real(path, flags, mode); }
int open64(const char *path, int flags, ...) { MODE KIND(path) REAL(int, "open64", const char *, int, ...); return real(path, flags, mode); }
int openat(int dir, const char *path, int flags, ...) { MODE KIND(path) REAL(int, "openat", int, const char *, int, ...); return real(dir, path, flags, mode); }
int openat64(int dir, const char *path, int flags, ...) { MODE KIND(path) REAL(int, "openat64", int, const char *, int, ...); return real(dir, path, flags, mode); }
int __open_2(const char *path, int flags) { KIND(path) REAL(int, "__open_2", const char *, int); return real(path, flags); }
int __open64_2(const char *path, int flags) { KIND(path) REAL(int, "__open64_2", const char *, int); return real(path, flags); }
int __openat_2(int dir, const char *path, int flags) { KIND(path) REAL(int, "__openat_2", int, const char *, int); return real(dir, path, flags); }
int __openat64_2(int dir, const char *path, int flags) { KIND(path) REAL(int, "__openat64_2", int, const char *, int); return real(dir, path, flags); }

int close(int fd) { REAL(int, "close", int); if (mine(fd)) files[fd].on = 0; return real(fd); }
static int copied(int from, int to) { if (to >= 0 && to < MOST) { files[to].on = mine(from); files[to].at = mine(from) ? files[from].at : 0; } return to; }
int dup(int fd) { REAL(int, "dup", int); return copied(fd, real(fd)); }
int dup2(int fd, int to) { REAL(int, "dup2", int, int); return copied(fd, real(fd, to)); }
int dup3(int fd, int to, int flags) { REAL(int, "dup3", int, int, int); return copied(fd, real(fd, to, flags)); }

/* A program that is started by another one gets its open files, but not the table above: they are known by the port they lead to. */
__attribute__((constructor)) static void inherited(void)
{
    for (int fd = 0; port() && fd < 256; fd++) {
        struct sockaddr_in to; socklen_t n = sizeof to;
        if (!getpeername(fd, (struct sockaddr *)&to, &n) && to.sin_family == AF_INET && ntohs(to.sin_port) == port()) files[fd].on = 1;
    }
}

/* -- what it is -- */
static void block_device(mode_t *mode, dev_t *rdev) { *mode = S_IFBLK | 0660; *rdev = makedev(MAJOR, 0); }
#define BY_PATH(name, type) int name(const char *path, struct type *s) { \
    int w = which(path); if (w == 2) { errno = ENOENT; return -1; } \
    if (w == 1) { REAL(int, #name, const char *, struct type *); int r = real("/dev/null", s); block_device(&s->st_mode, &s->st_rdev); s->st_uid = getuid(); s->st_gid = getgid(); return r; } \
    REAL(int, #name, const char *, struct type *); return real(path, s); }
#define BY_FILE(name, type) int name(int fd, struct type *s) { REAL(int, #name, int, struct type *); int r = real(fd, s); if (!r && mine(fd)) { block_device(&s->st_mode, &s->st_rdev); s->st_blksize = 4096; } return r; }
BY_PATH(stat, stat) BY_PATH(stat64, stat64) BY_PATH(lstat, stat) BY_PATH(lstat64, stat64) BY_FILE(fstat, stat) BY_FILE(fstat64, stat64)
int __xstat(int v, const char *path, struct stat *s) { (void)v; return stat(path, s); }
int __xstat64(int v, const char *path, struct stat64 *s) { (void)v; return stat64(path, s); }
int __lxstat(int v, const char *path, struct stat *s) { (void)v; return lstat(path, s); }
int __lxstat64(int v, const char *path, struct stat64 *s) { (void)v; return lstat64(path, s); }
int __fxstat(int v, int fd, struct stat *s) { (void)v; return fstat(fd, s); }
int __fxstat64(int v, int fd, struct stat64 *s) { (void)v; return fstat64(fd, s); }
int access(const char *path, int mode) { int w = which(path); if (w == 1) return 0; if (w == 2) { errno = ENOENT; return -1; } REAL(int, "access", const char *, int); return real(path, mode); }
int statx(int dir, const char *restrict path, int flags, unsigned mask, struct statx *restrict s)
{
    REAL(int, "statx", int, const char *, int, unsigned, struct statx *);
    int w = which(path);
    if (w == 2) { errno = ENOENT; return -1; }
    int r = real(dir, w == 1 ? "/dev/null" : path, flags, mask, s);
    if (!r && (w == 1 || (!*path && mine(dir)))) { s->stx_mode = S_IFBLK | 0660; s->stx_rdev_major = MAJOR; s->stx_rdev_minor = 0; }
    return r;
}

/* -- reading as from a file -- */
static ssize_t bytes(int fd, void *to, size_t size, off64_t at)
{
    off64_t end = length(fd);
    if (at >= end) return 0;
    if ((off64_t)size > end - at) size = (size_t)(end - at);
    size_t got = 0;
    uint8_t *room = malloc(32 * BLOCK);
    if (!room) return -1;
    while (got < size) {
        uint32_t first = (uint32_t)((at + (off64_t)got) / BLOCK), skip = (uint32_t)((at + (off64_t)got) % BLOCK), many = (uint32_t)((skip + (size - got) + BLOCK - 1) / BLOCK);
        if (many > 32) many = 32;
        uint8_t cdb[10] = {0x28, 0, (uint8_t)(first >> 24), (uint8_t)(first >> 16), (uint8_t)(first >> 8), (uint8_t)first, 0, 0, (uint8_t)many};
        int n = simple(fd, cdb, 10, 1, room, many * BLOCK);
        if (n <= (int)skip) break;
        size_t part = (size_t)n - skip < size - got ? (size_t)n - skip : size - got;
        memcpy((char *)to + got, room + skip, part);
        got += part;
    }
    free(room);
    return got || !size ? (ssize_t)got : -1;
}
ssize_t read(int fd, void *to, size_t size)
{
    if (!mine(fd)) { REAL(ssize_t, "read", int, void *, size_t); return real(fd, to, size); }
    ssize_t n = bytes(fd, to, size, files[fd].at);
    if (n > 0) files[fd].at += n;
    return n;
}
ssize_t __read_chk(int fd, void *to, size_t size, size_t room) { if (size > room) abort(); return read(fd, to, size); }
ssize_t pread(int fd, void *to, size_t size, off_t at) { if (mine(fd)) return bytes(fd, to, size, at); REAL(ssize_t, "pread", int, void *, size_t, off_t); return real(fd, to, size, at); }
ssize_t pread64(int fd, void *to, size_t size, off64_t at) { if (mine(fd)) return bytes(fd, to, size, at); REAL(ssize_t, "pread64", int, void *, size_t, off64_t); return real(fd, to, size, at); }
ssize_t readv(int fd, const struct iovec *v, int n)
{
    if (!mine(fd)) { REAL(ssize_t, "readv", int, const struct iovec *, int); return real(fd, v, n); }
    ssize_t sum = 0;
    for (int k = 0; k < n; k++) { ssize_t got = read(fd, v[k].iov_base, v[k].iov_len); if (got < 0) return sum ? sum : -1; sum += got; if ((size_t)got < v[k].iov_len) break; }
    return sum;
}
#ifdef FLOPPY
static ssize_t put(int fd, const void *from, size_t size, off64_t at)
{
    off64_t end = length(fd);
    if (size && at >= end) { errno = ENOSPC; return -1; }
    if ((off64_t)size > end - at) size = (size_t)(end - at);
    size_t gone = 0;
    uint8_t room[36 * BLOCK];
    while (gone < size) {
        uint32_t first = (uint32_t)((at + (off64_t)gone) / BLOCK), skip = (uint32_t)((at + (off64_t)gone) % BLOCK), many = (uint32_t)((skip + (size - gone) + BLOCK - 1) / BLOCK);
        if (many > 36 - first % 36) many = 36 - first % 36;
        size_t part = many * BLOCK - skip < size - gone ? many * BLOCK - skip : size - gone;
        if (part < many * BLOCK && bytes(fd, room, many * BLOCK, (off64_t)first * BLOCK) != (ssize_t)(many * BLOCK)) { errno = EIO; break; }
        memcpy(room + skip, (const char *)from + gone, part);
        uint8_t cdb[10] = {0x2A, 0, (uint8_t)(first >> 24), (uint8_t)(first >> 16), (uint8_t)(first >> 8), (uint8_t)first, 0, 0, (uint8_t)many};
        if (simple(fd, cdb, 10, 2, room, many * BLOCK) < 0) break;
        gone += part;
    }
    return gone || !size ? (ssize_t)gone : -1;
}
#else
static ssize_t put(int fd, const void *from, size_t size, off64_t at) { (void)fd; (void)from; (void)size; (void)at; errno = EROFS; return -1; }
#endif
ssize_t write(int fd, const void *from, size_t size)
{
    if (!mine(fd)) { REAL(ssize_t, "write", int, const void *, size_t); return real(fd, from, size); }
    ssize_t n = put(fd, from, size, files[fd].at);
    if (n > 0) files[fd].at += n;
    return n;
}
ssize_t pwrite(int fd, const void *from, size_t size, off_t at) { if (mine(fd)) return put(fd, from, size, at); REAL(ssize_t, "pwrite", int, const void *, size_t, off_t); return real(fd, from, size, at); }
ssize_t pwrite64(int fd, const void *from, size_t size, off64_t at) { if (mine(fd)) return put(fd, from, size, at); REAL(ssize_t, "pwrite64", int, const void *, size_t, off64_t); return real(fd, from, size, at); }
ssize_t writev(int fd, const struct iovec *v, int n)
{
    if (!mine(fd)) { REAL(ssize_t, "writev", int, const struct iovec *, int); return real(fd, v, n); }
    ssize_t sum = 0;
    for (int k = 0; k < n; k++) { ssize_t gone = write(fd, v[k].iov_base, v[k].iov_len); if (gone < 0) return sum ? sum : -1; sum += gone; if ((size_t)gone < v[k].iov_len) break; }
    return sum;
}
int fsync(int fd) { if (mine(fd)) return 0; REAL(int, "fsync", int); return real(fd); }
int fdatasync(int fd) { if (mine(fd)) return 0; REAL(int, "fdatasync", int); return real(fd); }
off64_t lseek64(int fd, off64_t at, int from)
{
    if (!mine(fd)) { REAL(off64_t, "lseek64", int, off64_t, int); return real(fd, at, from); }
    off64_t to = from == SEEK_SET ? at : from == SEEK_CUR ? files[fd].at + at : from == SEEK_END ? length(fd) + at : -1;
    if (to < 0) { errno = EINVAL; return -1; }
    return files[fd].at = to;
}
off_t lseek(int fd, off_t at, int from) { return lseek64(fd, at, from); }

static ssize_t cookie_write(void *c, const char *from, size_t size) { ssize_t n = write((int)(intptr_t)c, from, size); return n < 0 ? 0 : n; }
static ssize_t cookie_read(void *c, char *to, size_t size) { return read((int)(intptr_t)c, to, size); }
static int cookie_seek(void *c, off64_t *at, int from) { off64_t to = lseek64((int)(intptr_t)c, *at, from); if (to < 0) return -1; *at = to; return 0; }
static struct { FILE *file; int fd; } streams[64];
static int cookie_close(void *c) { for (int k = 0; k < 64; k++) if (streams[k].file && streams[k].fd == (int)(intptr_t)c) streams[k].file = NULL; return close((int)(intptr_t)c); }
static FILE *stream(const char *mode)
{
    int writes = mode[0] != 'r' || strchr(mode, '+');
#ifndef FLOPPY
    if (writes) { errno = EROFS; return NULL; }
#endif
    int fd = opened(writes ? O_RDWR : 0);
    FILE *f = fd < 0 ? NULL : fopencookie((void *)(intptr_t)fd, writes ? "r+" : "r", (cookie_io_functions_t){cookie_read, cookie_write, cookie_seek, cookie_close});
    for (int k = 0; f && k < 64; k++) if (!streams[k].file) { streams[k].fd = fd; streams[k].file = f; break; }
    return f;
}
int fileno(FILE *f) { for (int k = 0; k < 64; k++) if (streams[k].file == f) return streams[k].fd; REAL(int, "fileno", FILE *); return real(f); }
int fileno_unlocked(FILE *f) { return fileno(f); }
#define FOPEN(name) FILE *name(const char *restrict path, const char *restrict mode) { int w = which(path); if (w == 1) return stream(mode); if (w == 2) { errno = ENXIO; return NULL; } REAL(FILE *, #name, const char *, const char *); return real(path, mode); }
FOPEN(fopen) FOPEN(fopen64)

/* -- commands and questions -- */
static int sg_io(int fd, sg_io_hdr_t *h)
{
    if (h->interface_id != 'S' || h->cmd_len > 16) { errno = EINVAL; return -1; }
    int way = h->dxfer_direction == SG_DXFER_TO_DEV ? 2 : h->dxfer_direction == SG_DXFER_FROM_DEV || h->dxfer_direction == SG_DXFER_TO_FROM_DEV ? 1 : 0;
    uint8_t *room = h->dxferp;
    if (h->iovec_count && way) {
        size_t at = 0;
        if (!(room = malloc(h->dxfer_len + 1))) return -1;
        for (int k = 0; way == 2 && k < h->iovec_count; k++) { sg_iovec_t *v = (sg_iovec_t *)h->dxferp + k; size_t n = v->iov_len < h->dxfer_len - at ? v->iov_len : h->dxfer_len - at; memcpy(room + at, v->iov_base, n); at += n; }
    }
    struct done d;
    int bad = command(fd, h->cmdp, h->cmd_len, way, room, way ? h->dxfer_len : 0, &d);
    if (h->iovec_count && way) {
        size_t at = 0;
        for (int k = 0; !bad && way == 1 && k < h->iovec_count && at < d.size; k++) { sg_iovec_t *v = (sg_iovec_t *)h->dxferp + k; size_t n = v->iov_len < d.size - at ? v->iov_len : d.size - at; memcpy(v->iov_base, room + at, n); at += n; }
        free(room);
    }
    if (bad) return -1;
    h->status = d.status; h->masked_status = (d.status >> 1) & 0x1F; h->msg_status = 0; h->host_status = 0; h->driver_status = d.status ? 8 : 0;
    h->resid = way ? (int)(h->dxfer_len - (way == 1 ? d.size : h->dxfer_len)) : 0; h->duration = 1; h->info = d.status ? SG_INFO_CHECK : SG_INFO_OK;
    h->sb_len_wr = d.sense_size < h->mx_sb_len ? d.sense_size : h->mx_sb_len;
    if (h->sbp && h->sb_len_wr) memcpy(h->sbp, d.sense, h->sb_len_wr);
    return 0;
}

#ifdef FLOPPY
/* A command of the floppy controller (765): its bytes in the block, its answer where else the sense data come. */
static int controller(int fd, const uint8_t *order, int long_, int way, void *data, uint32_t size, struct done *d)
{
    uint8_t cdb[16] = {0xC0, (uint8_t)long_};
    memcpy(cdb + 2, order, long_ > 14 ? 14 : (size_t)long_);
    return command(fd, cdb, 16, way, data, size, d);
}

static int raw(int fd, struct floppy_raw_cmd *r)
{
    for (int first = 1; r; first = 0) {
        struct done d;
        int more = r->flags & FD_RAW_MORE, way = r->flags & FD_RAW_READ ? 1 : r->flags & FD_RAW_WRITE ? 2 : 0;
        long size = r->length < 0 || r->length > 1 << 20 ? 0 : r->length;
        if (r->flags & FD_RAW_NEED_SEEK) { uint8_t seek[3] = {0x0F, r->cmd_count > 1 ? r->cmd[1] & 7 : 0, (uint8_t)r->track}; if (controller(fd, seek, 3, 0, NULL, 0, &d)) return -1; }
        if (controller(fd, r->cmd, r->cmd_count, way, r->data, way ? (uint32_t)size : 0, &d)) return -1;
        if (d.status) { errno = ENXIO; return -1; }
        r->reply_count = d.sense_size > FD_RAW_REPLY_SIZE ? FD_RAW_REPLY_SIZE : d.sense_size;
        memcpy(r->reply, d.sense, r->reply_count);
        if (way == 1) r->length = size - (long)d.size; else r->length = 0;
        int failed = r->reply_count >= 3 && (r->reply[0] & 0xC0);
        r->flags &= ~(unsigned)(FD_RAW_FAILURE | FD_RAW_HARDFAILURE | FD_RAW_DISK_CHANGE);
        if (failed) r->flags |= FD_RAW_FAILURE;
        (void)first;
        if (!more || (failed && r->flags & FD_RAW_STOP_IF_FAILURE) || (!failed && r->flags & FD_RAW_STOP_IF_SUCCESS)) break;
        r++;                                                     /* as the kernel does: the next record lies behind this one */
    }
    return 0;
}

static int question(int fd, unsigned long what, void *p)
{
    uint8_t back[32] = {0}, ask[6] = {0xC1}, mode[6] = {0x1A, 0, 0x3F, 0, 4}, ready[6] = {0}, eject[6] = {0x1B, 0, 0, 0, 2};
    struct done d;
    static int filling;
    switch (what) {
    case FDGETPRM: {                                              /* sectors, sides, tracks, gap, rate, step, gap for formatting, name */
        static char names[8][16]; static int turn;
        if (simple(fd, ask, 6, 1, back, 24) != 24) { errno = ENODEV; return -1; }
        struct floppy_struct *f = p; char *name = names[turn++ & 7];
        memset(f, 0, sizeof *f); memcpy(name, back + 8, 15);
        f->sect = back[0]; f->head = back[1]; f->track = back[2]; f->size = f->sect * f->head * f->track; f->gap = back[3]; f->rate = back[4]; f->spec1 = back[5]; f->fmt_gap = back[6]; f->name = name;
        return 0; }
    case FDGETDRVTYP: if (simple(fd, ask, 6, 1, back, 24) != 24) memcpy(back + 8, "(null)", 7); memcpy(p, back + 8, 16); return 0;
    case FDGETDRVSTAT: case FDPOLLDRVSTAT: {
        struct floppy_drive_struct *s = p; memset(s, 0, sizeof *s);
        int none = command(fd, ready, 6, 0, NULL, 0, &d) || (d.status && (d.sense[2] & 15) == 2);
        if (none) s->flags |= FD_DISK_NEWCHANGE; else if (simple(fd, mode, 6, 1, back, 4) == 4 && !(back[2] & 0x80)) s->flags |= FD_DISK_WRITABLE;
        s->flags |= FD_VERIFY; s->fd_ref = 1; return 0; }
    case FDGETDRVPRM: {
        struct floppy_drive_params *s = p; memset(s, 0, sizeof *s);
        if (simple(fd, ask, 6, 1, back, 24) != 24) return 0;
        s->cmos = (signed char)back[7]; s->tracks = back[2]; s->rps = 5; s->max_dtr = 500000; return 0; }
    case FDFMTBEG: filling = 1; return simple(fd, ready, 6, 0, NULL, 0) < 0 ? -1 : 0;
    case FDFMTTRK: {
        struct format_descr *f = p; uint8_t c[6] = {0xC2, (uint8_t)f->track, (uint8_t)f->head};
        if (!filling) { errno = EINVAL; return -1; }
        return simple(fd, c, 6, 0, NULL, 0) < 0 ? -1 : 0; }
    case FDFMTEND: filling = 0; return 0;
    case FDRAWCMD: return raw(fd, p);
    case FDSETPRM: case FDDEFPRM: case FDCLRPRM: case FDFLUSH: case FDRESET: case FDTWADDLE: case FDMSGON: case FDMSGOFF: case FDSETEMSGTRESH: case FDSETDRVPRM: case FDSETMAXERRS: case FDWERRORCLR: return 0;
    case FDEJECT: case CDROMEJECT: return simple(fd, eject, 6, 0, NULL, 0) < 0 ? -1 : 0;
    case SG_IO: return sg_io(fd, p);
    case BLKGETSIZE64: *(uint64_t *)p = (uint64_t)length(fd); return 0;
    case BLKGETSIZE: *(unsigned long *)p = (unsigned long)(length(fd) / 512); return 0;
    case BLKSSZGET: case BLKBSZGET: *(int *)p = BLOCK; return 0;
    case BLKPBSZGET: *(unsigned *)p = BLOCK; return 0;
    case BLKROGET: *(int *)p = simple(fd, mode, 6, 1, back, 4) == 4 && back[2] & 0x80; return 0;
    case BLKFLSBUF: case BLKRRPART: case FIONBIO: return 0;
    default: errno = ENOTTY; return -1;
    }
}
#else
static int question(int fd, unsigned long what, void *p)
{
    uint8_t back[32], ready[6] = {0};
    struct done d;
    switch (what) {
    case SG_IO: return sg_io(fd, p);
    case SG_GET_VERSION_NUM: *(int *)p = 30536; return 0;
    case SG_SET_TIMEOUT: case SG_SET_RESERVED_SIZE: case CDROM_LOCKDOOR: case CDROM_CLEAR_OPTIONS: case BLKFLSBUF: case BLKRRPART: case CDROM_SELECT_SPEED: return 0;
    case CDROM_SET_OPTIONS: return 0;
    case SG_GET_TIMEOUT: return 60 * 100;
    case SG_GET_RESERVED_SIZE: *(int *)p = 262144; return 0;
    case SG_EMULATED_HOST: *(int *)p = 0; return 0;
    case 0x5382: ((int *)p)[0] = 0; ((int *)p)[1] = 0; return 0;           /* SCSI_IOCTL_GET_IDLUN */
    case 0x5386: *(int *)p = 0; return 0;                                   /* SCSI_IOCTL_GET_BUS_NUMBER */
    case CDROM_GET_CAPABILITY: return CDC_CLOSE_TRAY | CDC_OPEN_TRAY | CDC_LOCK | CDC_SELECT_SPEED | CDC_MULTI_SESSION | CDC_MEDIA_CHANGED | CDC_CD_R | CDC_CD_RW | CDC_DVD | CDC_DVD_R | CDC_GENERIC_PACKET | CDC_DRIVE_STATUS;
    case CDROM_DRIVE_STATUS:
        for (int turn = 0; turn < 3; turn++) { if (command(fd, ready, 6, 0, NULL, 0, &d)) return CDS_NO_INFO; if (!d.status) return CDS_DISC_OK; if ((d.sense[2] & 15) == 2) return d.sense[13] == 2 ? CDS_TRAY_OPEN : CDS_NO_DISC; }
        return CDS_DRIVE_NOT_READY;
    case CDROM_DISC_STATUS: return length(fd) ? CDS_DATA_1 : CDS_NO_INFO;
    case CDROM_MEDIA_CHANGED: return 0;
    case CDROMEJECT: { uint8_t c[6] = {0x1B, 0, 0, 0, 2}; return simple(fd, c, 6, 0, NULL, 0) < 0 ? -1 : 0; }
    case CDROMCLOSETRAY: { uint8_t c[6] = {0x1B, 0, 0, 0, 3}; return simple(fd, c, 6, 0, NULL, 0) < 0 ? -1 : 0; }
    case CDROMREADTOCHDR: { uint8_t c[10] = {0x43, 0, 0, 0, 0, 0, 1, 0, 12}; if (simple(fd, c, 10, 1, back, 12) < 4) return -1; ((struct cdrom_tochdr *)p)->cdth_trk0 = back[2]; ((struct cdrom_tochdr *)p)->cdth_trk1 = back[3]; return 0; }
    case CDROMREADTOCENTRY: {
        struct cdrom_tocentry *e = p; uint8_t c[10] = {0x43, e->cdte_format == CDROM_MSF ? 2 : 0, 0, 0, 0, 0, e->cdte_track, 0, 12};
        if (simple(fd, c, 10, 1, back, 12) < 12) return -1;
        e->cdte_adr = back[5] >> 4; e->cdte_ctrl = back[5] & 15; e->cdte_datamode = 1;
        if (e->cdte_format == CDROM_MSF) { e->cdte_addr.msf.minute = back[9]; e->cdte_addr.msf.second = back[10]; e->cdte_addr.msf.frame = back[11]; }
        else e->cdte_addr.lba = back[8] << 24 | back[9] << 16 | back[10] << 8 | back[11];
        return 0; }
    case CDROMMULTISESSION: {
        struct cdrom_multisession *m = p; uint8_t c[10] = {0x43, m->addr_format == CDROM_MSF ? 2 : 0, 1, 0, 0, 0, 0, 0, 12};
        if (simple(fd, c, 10, 1, back, 12) < 12) return -1;
        m->xa_flag = back[3] > 1;
        if (m->addr_format == CDROM_MSF) { m->addr.msf.minute = back[9]; m->addr.msf.second = back[10]; m->addr.msf.frame = back[11]; }
        else m->addr.lba = back[8] << 24 | back[9] << 16 | back[10] << 8 | back[11];
        return 0; }
    case BLKGETSIZE64: *(uint64_t *)p = (uint64_t)length(fd); return 0;
    case BLKGETSIZE: *(unsigned long *)p = (unsigned long)(length(fd) / 512); return 0;
    case BLKSSZGET: *(int *)p = BLOCK; return 0;
    case BLKBSZGET: *(int *)p = 4096; return 0;
    case BLKROGET: *(int *)p = 1; return 0;
    case FIONBIO: return 0;
    default: errno = ENOTTY; return -1;
    }
}
#endif
int ioctl(int fd, unsigned long what, ...)
{
    va_list a; va_start(a, what); void *p = va_arg(a, void *); va_end(a);
    if (mine(fd)) return question(fd, what, p);
    REAL(int, "ioctl", int, unsigned long, ...);
    return real(fd, what, p);
}
