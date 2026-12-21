/*
 * sleep-hal: the night recorder's sensor helper. It owns the Android sensors
 * HAL (through libhybris) while sensorfwd is stopped, so the sensor hub can
 * keep accelerometer samples in its FIFO while the watch sleeps.
 *
 *   sleep-hal PERIOD_MS LATENCY_MS WAKE_MS
 *
 * The accelerometer (BMI160, FIFO 3000 events) is batched: one sample per
 * PERIOD_MS, delivered at the latest after LATENCY_MS. Its events are
 * non-wake-up, so a CLOCK_BOOTTIME_ALARM wakes the watch every WAKE_MS and
 * flushes the FIFO (sensorfw-batching in the watch repo: 99 % of seconds
 * kept, 93 % of the time suspended, at 1000/60000/20000). The hub hands the
 * samples over in chunks of LATENCY_MS whatever the flush (2026-12-21: 60
 * samples per chunk at 60000, 20 at 20000), so the recorder uses 20000: at
 * most ~20 s are still in the FIFO when it stops. Heart rate (no FIFO) is
 * switched on and off by the parent through stdin.
 *
 * stdout, one line each, line-buffered:
 *   a TS_NS X Y Z        accelerometer, CLOCK_BOOTTIME ns, m/s^2
 *   h TS_NS BPM STATUS   heart rate, Android status (-1 no contact .. 3 high)
 *   tick BOOT_NS         after each alarm and flush
 * stdin: `hr 1`, `hr 0`. At EOF it flushes the FIFO, waits 2 s for the
 * samples, switches every sensor off and exits.
 *
 * Root is needed: the HAL's device nodes and CAP_WAKE_ALARM.
 * The Android structs are declared here (32-bit ARM ABI, sensors HAL 1.3/1.4),
 * as in the watch repo's sensorfw-batching/hal-probe.c.
 */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <inttypes.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/timerfd.h>
#include <time.h>
#include <unistd.h>

struct hw_module_t;
struct hw_device_t;
struct hw_module_methods_t {
    int (*open)(const struct hw_module_t *module, const char *id, struct hw_device_t **device);
};
struct hw_module_t {
    uint32_t tag;
    uint16_t module_api_version;
    uint16_t hal_api_version;
    const char *id;
    const char *name;
    const char *author;
    struct hw_module_methods_t *methods;
    void *dso;
    uint32_t reserved[32 - 7];
};
struct hw_device_t {
    uint32_t tag;
    uint32_t version;
    struct hw_module_t *module;
    uint32_t reserved[12];
    int (*close)(struct hw_device_t *device);
};
struct sensor_t {
    const char *name;
    const char *vendor;
    int version;
    int handle;
    int type;
    float maxRange;
    float resolution;
    float power;
    int32_t minDelay;
    uint32_t fifoReservedEventCount;
    uint32_t fifoMaxEventCount;
    const char *stringType;
    const char *requiredPermission;
    int32_t maxDelay; /* int64_t only on LP64 */
    uint32_t flags;
    void *reserved[2];
};
struct sensors_module_t {
    struct hw_module_t common;
    int (*get_sensors_list)(struct sensors_module_t *module, const struct sensor_t **list);
};
typedef struct {
    int32_t version;
    int32_t sensor;
    int32_t type;
    int32_t reserved0;
    int64_t timestamp;
    float data[16];
    uint32_t flags;
    uint32_t reserved1[3];
} sensors_event_t;
struct sensors_poll_device_1 {
    struct hw_device_t common;
    int (*activate)(struct sensors_poll_device_1 *dev, int handle, int enabled);
    int (*setDelay)(struct sensors_poll_device_1 *dev, int handle, int64_t period_ns);
    int (*poll)(struct sensors_poll_device_1 *dev, sensors_event_t *data, int count);
    int (*batch)(struct sensors_poll_device_1 *dev, int handle, int flags,
                 int64_t sampling_period_ns, int64_t max_report_latency_ns);
    int (*flush)(struct sensors_poll_device_1 *dev, int handle);
    void (*reserved_procs[8])(void);
};

_Static_assert(sizeof(struct hw_module_t) == 128, "hw_module_t ABI");
_Static_assert(sizeof(struct hw_device_t) == 64, "hw_device_t ABI");
_Static_assert(sizeof(sensors_event_t) == 104, "sensors_event_t ABI");
_Static_assert(sizeof(struct sensor_t) == 68, "sensor_t ABI");


#define ACCELEROMETER 0  /* handle: BMI160 3-axis Accelerometer */
#define HEART_RATE 21    /* handle: ADPD153GGRI, android.sensor.heart_rate */
#define META_DATA_TYPE 0 /* flush-complete events carry type 0 */

static struct sensors_poll_device_1 *dev;
static pthread_mutex_t out = PTHREAD_MUTEX_INITIALIZER;

static int64_t ns_now(clockid_t clock)
{
    struct timespec ts;
    clock_gettime(clock, &ts);
    return (int64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
}

static void shutdown_sensors(int rc)
{
    dev->activate(dev, HEART_RATE, 0);
    dev->activate(dev, ACCELEROMETER, 0);
    fflush(stdout);
    /* The vendor poll can block forever: leave HAL teardown to process exit. */
    _Exit(rc);
}

static void *poll_events(void *unused)
{
    (void)unused;
    sensors_event_t events[256];
    for (;;) {
        int n = dev->poll(dev, events, 256);
        if (n < 0) {
            fprintf(stderr, "sleep-hal: poll = %d\n", n);
            shutdown_sensors(2);
        }
        pthread_mutex_lock(&out);
        for (int i = 0; i < n; i++) {
            const sensors_event_t *e = &events[i];
            if (e->type == META_DATA_TYPE)
                continue;
            if (e->sensor == ACCELEROMETER) {
                printf("a %" PRId64 " %.5f %.5f %.5f\n", e->timestamp, e->data[0], e->data[1], e->data[2]);
            } else if (e->sensor == HEART_RATE) {
                int8_t status;
                memcpy(&status, &e->data[1], 1);
                printf("h %" PRId64 " %.1f %d\n", e->timestamp, e->data[0], status);
            }
        }
        fflush(stdout);
        pthread_mutex_unlock(&out);
    }
    return NULL;
}

static void *alarm_flush(void *arg)
{
    int64_t period = (int64_t)(intptr_t)arg * 1000000;
    int fd = timerfd_create(CLOCK_BOOTTIME_ALARM, TFD_CLOEXEC);
    if (fd < 0) {
        perror("sleep-hal: timerfd_create(CLOCK_BOOTTIME_ALARM)");
        shutdown_sensors(2);
    }
    struct itimerspec timer = {
        .it_interval = { period / 1000000000, period % 1000000000 },
        .it_value = { period / 1000000000, period % 1000000000 },
    };
    if (timerfd_settime(fd, 0, &timer, NULL)) {
        perror("sleep-hal: timerfd_settime");
        shutdown_sensors(2);
    }
    for (;;) {
        uint64_t expirations;
        if (read(fd, &expirations, sizeof(expirations)) != sizeof(expirations)) {
            perror("sleep-hal: timerfd read");
            shutdown_sensors(2);
        }
        int rc = dev->flush(dev, ACCELEROMETER);
        if (rc)
            fprintf(stderr, "sleep-hal: flush = %d\n", rc);
        pthread_mutex_lock(&out);
        printf("tick %" PRId64 "\n", ns_now(CLOCK_BOOTTIME));
        fflush(stdout);
        pthread_mutex_unlock(&out);
    }
    return NULL;
}

int main(int argc, char **argv)
{
    if (argc != 4 || atoi(argv[1]) <= 0 || atoi(argv[2]) < 0 || atoi(argv[3]) <= 0) {
        fprintf(stderr, "usage: sleep-hal PERIOD_MS LATENCY_MS WAKE_MS\n");
        return 1;
    }
    int period_ms = atoi(argv[1]), latency_ms = atoi(argv[2]), wake_ms = atoi(argv[3]);

    static const char *libs[] = {"libhardware.so.2", "libhardware.so", NULL};
    int (*hw_get_module)(const char *, const struct hw_module_t **) = NULL;
    for (int i = 0; libs[i] && !hw_get_module; i++) {
        void *h = dlopen(libs[i], RTLD_NOW | RTLD_GLOBAL);
        if (h)
            hw_get_module = (int (*)(const char *, const struct hw_module_t **))dlsym(h, "hw_get_module");
    }
    const struct hw_module_t *m = NULL;
    if (!hw_get_module || hw_get_module("sensors", &m) || !m) {
        fprintf(stderr, "sleep-hal: no sensors HAL\n");
        return 2;
    }
    struct sensors_module_t *mod = (struct sensors_module_t *)m;
    struct hw_device_t *d = NULL;
    if (mod->common.methods->open(&mod->common, "poll", &d) || !d) {
        fprintf(stderr, "sleep-hal: cannot open the HAL's poll device\n");
        return 2;
    }
    dev = (struct sensors_poll_device_1 *)d;
    int rc = dev->batch(dev, ACCELEROMETER, 0, (int64_t)period_ms * 1000000, (int64_t)latency_ms * 1000000);
    if (rc || (rc = dev->activate(dev, ACCELEROMETER, 1))) {
        fprintf(stderr, "sleep-hal: accelerometer batch/activate = %d\n", rc);
        return 2;
    }
    /* Heart rate reports on change, about every 1-2 s; it has no FIFO. */
    dev->batch(dev, HEART_RATE, 0, 1000000000, 0);

    pthread_t poller, alarm;
    if (pthread_create(&poller, NULL, poll_events, NULL) ||
        pthread_create(&alarm, NULL, alarm_flush, (void *)(intptr_t)wake_ms)) {
        fprintf(stderr, "sleep-hal: pthread_create failed\n");
        shutdown_sensors(2);
    }

    char line[64];
    while (fgets(line, sizeof(line), stdin)) {
        if (!strncmp(line, "hr 1", 4)) {
            rc = dev->activate(dev, HEART_RATE, 1);
        } else if (!strncmp(line, "hr 0", 4)) {
            rc = dev->activate(dev, HEART_RATE, 0);
        } else {
            continue;
        }
        if (rc)
            fprintf(stderr, "sleep-hal: heart-rate activate = %d\n", rc);
    }
    /* Deliver what the FIFO holds since the last alarm before switching off. */
    dev->flush(dev, ACCELEROMETER);
    sleep(2);
    pthread_mutex_lock(&out);
    shutdown_sensors(0);
}
