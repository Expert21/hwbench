/*
 * stream_lite.c - a small STREAM-style memory bandwidth test for sysbench-suite.
 *
 * Implements the four classic kernels popularised by John D. McCalpin's STREAM
 * benchmark (Copy, Scale, Add, Triad) with OpenMP. This is an independent
 * re-implementation, not the official STREAM code, so results should be reported
 * as "STREAM-style", not as official STREAM results.
 *
 * Usage: stream_lite <elements_per_array> <repetitions>
 * Prints:  <Kernel>: <best> <avg> <worst> <sd>   (all MB/s, one line per kernel)
 * best of N repetitions as in STREAM, then the average, slowest and standard deviation of the
 * per-repetition rates; repetition 0 (first touch, warm-up) is left out of all of them.
 * MB = 10^6 bytes. Parsers that read only the first number get "best", as before.
 */
#include <stdio.h>
#include <stdlib.h>
#include <float.h>
#include <math.h>
#include <omp.h>

static double now(void) { return omp_get_wtime(); }

int main(int argc, char **argv) {
    long n = argc > 1 ? atol(argv[1]) : 80000000L;
    int reps = argc > 2 ? atoi(argv[2]) : 10;
    if (n < 1000 || reps < 2) { fprintf(stderr, "bad arguments\n"); return 2; }

    double *a = aligned_alloc(64, sizeof(double) * n);
    double *b = aligned_alloc(64, sizeof(double) * n);
    double *c = aligned_alloc(64, sizeof(double) * n);
    if (!a || !b || !c) { fprintf(stderr, "allocation failed\n"); return 1; }

    #pragma omp parallel for schedule(static)
    for (long j = 0; j < n; j++) { a[j] = 1.0; b[j] = 2.0; c[j] = 0.0; }

    const double scalar = 3.0;
    const double bytes[4] = {2.0 * sizeof(double) * n, 2.0 * sizeof(double) * n,
                             3.0 * sizeof(double) * n, 3.0 * sizeof(double) * n};
    double best[4] = {DBL_MAX, DBL_MAX, DBL_MAX, DBL_MAX}, worst[4] = {0, 0, 0, 0};
    double rsum[4] = {0, 0, 0, 0}, rsq[4] = {0, 0, 0, 0};
#define TALLY(i) do { if (k) { if (t < best[i]) best[i] = t; if (t > worst[i]) worst[i] = t; \
        double r = bytes[i] / t / 1e6; rsum[i] += r; rsq[i] += r * r; } } while (0)
    for (int k = 0; k < reps; k++) {
        double t;
        t = now();
        #pragma omp parallel for schedule(static)
        for (long j = 0; j < n; j++) c[j] = a[j];
        t = now() - t; TALLY(0);

        t = now();
        #pragma omp parallel for schedule(static)
        for (long j = 0; j < n; j++) b[j] = scalar * c[j];
        t = now() - t; TALLY(1);

        t = now();
        #pragma omp parallel for schedule(static)
        for (long j = 0; j < n; j++) c[j] = a[j] + b[j];
        t = now() - t; TALLY(2);

        t = now();
        #pragma omp parallel for schedule(static)
        for (long j = 0; j < n; j++) a[j] = b[j] + scalar * c[j];
        t = now() - t; TALLY(3);
    }

    /* checksum so the compiler cannot drop the work */
    double sum = 0;
    for (long j = 0; j < n; j += 4096) sum += a[j] + b[j] + c[j];

    const char *names[4] = {"Copy", "Scale", "Add", "Triad"};
    const int m = reps - 1;
    for (int i = 0; i < 4; i++) {
        double avg = rsum[i] / m, var = rsq[i] / m - avg * avg;
        printf("%s: %.1f %.1f %.1f %.1f\n", names[i], bytes[i] / best[i] / 1e6, avg,
               bytes[i] / worst[i] / 1e6, var > 0 ? sqrt(var) : 0.0);
    }
    printf("Reps: %d\n", m);
    printf("Threads: %d\nChecksum: %g\n", omp_get_max_threads(), sum);
    free(a); free(b); free(c);
    return 0;
}
