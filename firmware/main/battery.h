// Battery level and charging state, from an optional INA219 in the battery's + lead.
// The board itself has no way to measure its battery.
#pragma once

#include <stdbool.h>

typedef enum {
    BATTERY_EXTERNAL,      // running from USB/DC: no sensor, no battery, or battery not in use
    BATTERY_DISCHARGING,
    BATTERY_CHARGING,
    BATTERY_FULL,
} battery_state_t;

typedef struct {
    battery_state_t state;
    int percent;           // 0-100; meaningless for BATTERY_EXTERNAL
    bool sensor;           // the INA219 answers
    int mv;                // battery voltage
    int ma;                // positive = out of the battery
} battery_t;

// Call once a second.
void battery_tick(void);
battery_t battery_get(void);
// Use these readings instead of the sensor's for the next `seconds` (for testing the display).
void battery_simulate(int mv, int ma, int seconds);
