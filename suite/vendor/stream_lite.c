/*
 * stream_lite.c - a small STREAM-style memory bandwidth test for sysbench-suite.
 *
 * Implements the four classic kernels popularised by John D. McCalpin's STREAM
 * benchmark (Copy, Scale, Add, Triad) with OpenMP. This is an independent
 * re-implementation, not the official STREAM code, so results should be reported
 * as "STREAM-style", not as official STREAM results.
 *
 * Usage: stream_lite <elements_per_array> <repetitions>
 * Prints:  Copy: <MB/s>\nScale: <MB/s>\nAdd: <MB/s>\nTriad: <MB/s>
 * (best of N repetitions, MB = 10^6 bytes, as in STREAM)
 */
#include <stdio.h>
#include <stdlib.h>
#include <float.h>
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
    double best[4] = {DBL_MAX, DBL_MAX, DBL_MAX, DBL_MAX};
    for (int k = 0; k < reps; k++) {
        double t;
        t = now();
        #pragma omp parallel for schedule(static)
        for (long j = 0; j < n; j++) c[j] = a[j];
        t = now() - t; if (k && t < best[0]) best[0] = t;

        t = now();
        #pragma omp parallel for schedule(static)
        for (long j = 0; j < n; j++) b[j] = scalar * c[j];
        t = now() - t; if (k && t < best[1]) best[1] = t;

        t = now();
        #pragma omp parallel for schedule(static)
        for (long j = 0; j < n; j++) c[j] = a[j] + b[j];
        t = now() - t; if (k && t < best[2]) best[2] = t;

        t = now();
        #pragma omp parallel for schedule(static)
        for (long j = 0; j < n; j++) a[j] = b[j] + scalar * c[j];
        t = now() - t; if (k && t < best[3]) best[3] = t;
    }

    /* checksum so the compiler cannot drop the work */
    double sum = 0;
    for (long j = 0; j < n; j += 4096) sum += a[j] + b[j] + c[j];

    const double bytes[4] = {2.0 * sizeof(double) * n, 2.0 * sizeof(double) * n,
                             3.0 * sizeof(double) * n, 3.0 * sizeof(double) * n};
    const char *names[4] = {"Copy", "Scale", "Add", "Triad"};
    for (int i = 0; i < 4; i++) printf("%s: %.1f\n", names[i], bytes[i] / best[i] / 1e6);
    printf("Threads: %d\nChecksum: %g\n", omp_get_max_threads(), sum);
    free(a); free(b); free(c);
    return 0;
}
