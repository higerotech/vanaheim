/* Desplaza el reloj de pared de un proceso, sin tocar el del equipo ni el reloj monótono (T-020, HIG-291).
 * Se carga con LD_PRELOAD. $RELOJ_T020 es un fichero de 8 bytes: los segundos que se suman, que el banco cambia en marcha. */
#include <fcntl.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

static volatile int64_t *segundos;

__attribute__((constructor)) static void abrir(void) {
    const char *ruta = getenv("RELOJ_T020");
    int fd = ruta ? open(ruta, O_RDONLY | O_CLOEXEC) : -1;
    void *p = fd < 0 ? MAP_FAILED : mmap(0, 8, PROT_READ, MAP_SHARED, fd, 0);
    if (fd >= 0) close(fd);
    if (p != MAP_FAILED) segundos = p;
}

int clock_gettime(clockid_t reloj, struct timespec *t) {
    int r = (int)syscall(SYS_clock_gettime, reloj, t);
    if (r == 0 && segundos && (reloj == CLOCK_REALTIME || reloj == CLOCK_REALTIME_COARSE)) t->tv_sec += *segundos;
    return r;
}

int gettimeofday(struct timeval *restrict t, void *restrict zona) {
    struct timespec x;
    (void)zona;
    if (clock_gettime(CLOCK_REALTIME, &x)) return -1;
    t->tv_sec = x.tv_sec;
    t->tv_usec = x.tv_nsec / 1000;
    return 0;
}
