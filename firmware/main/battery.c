#include "battery.h"

#include <stddef.h>
#include "board.h"

// Smaller currents count as none. The board draws several hundred mA and the
// charger stops at about 58 mA, so real ones are well clear of this.
#define IDLE_MA      20
#define MIN_MV       2500   // below this nothing is connected
#define FULL_MV      4050
// Rough resistance of the cell, its protection board and the wiring, used to
// estimate the resting voltage from the voltage under load.
#define CELL_MOHM    150
#define TAPER_MA     150    // a charge that ends from above this was cut off, not finished
#define STEADY       3      // samples in a row before the state changes
#define SETTLE       45     // samples after a state change before the percentage only goes one way
#define DRIFT_PCT    8      // unless it is this far off
#define DETECT_EVERY 30     // seconds between looks for a missing sensor

static battery_t s_bat = {.state = BATTERY_EXTERNAL};
static battery_state_t s_next;
static int s_steady;
static bool s_used;         // current has flowed, so there is a battery
static bool s_tapered;      // the last charging current was small
static bool s_reseed;       // start the percentage over from the next reading
static int s_settle;
static float s_rest_mv;     // smoothed; 0 = start over
static int s_detect_in;
static int s_sim_left, s_sim_mv, s_sim_ma;
static bool s_real_used, s_real_tapered;   // kept while simulating

static int percent_from_rest(float mv)
{
    static const struct { int mv, pct; } curve[] = {
        {3300, 0}, {3600, 5}, {3690, 10}, {3740, 20}, {3770, 30}, {3790, 40}, {3820, 50},
        {3870, 60}, {3920, 70}, {3980, 80}, {4060, 90}, {4170, 100},
    };
    const int n = sizeof(curve) / sizeof(curve[0]);
    if (mv <= curve[0].mv) return 0;
    for (int i = 1; i < n; i++) {
        if (mv < curve[i].mv) {
            float f = (mv - curve[i - 1].mv) / (curve[i].mv - curve[i - 1].mv);
            return curve[i - 1].pct + (int)(f * (curve[i].pct - curve[i - 1].pct));
        }
    }
    return 100;
}

static battery_state_t classify(int mv, int ma)
{
    if (mv < MIN_MV) {
        s_used = false;
        return BATTERY_EXTERNAL;
    }
    if (ma > IDLE_MA || ma < -IDLE_MA) {
        s_used = true;
        s_tapered = ma < 0 && -ma < TAPER_MA;
        return ma > 0 ? BATTERY_DISCHARGING : BATTERY_CHARGING;
    }
    // With no battery the charger still puts about 4.2 V on the lead, so a high
    // voltage only means "full" after a charge has tapered off. If the current
    // stopped any other way, the battery was unplugged or switched off.
    if (!s_tapered) s_used = false;
    return s_used && mv >= FULL_MV ? BATTERY_FULL : BATTERY_EXTERNAL;
}

static void update(int mv, int ma)
{
    s_bat.mv = mv;
    s_bat.ma = ma;

    battery_state_t state = classify(mv, ma);
    if (state != s_next) {
        s_next = state;
        s_steady = 0;
    }
    if (s_steady < STEADY) s_steady++;
    bool changed = s_steady == STEADY && state != s_bat.state;
    if (changed) {
        s_bat.state = state;
        s_reseed = true;
    }
    if (state != s_bat.state) return;   // a blip, or not settled yet

    float rest = mv + ma * (CELL_MOHM / 1000.0f);
    if (s_reseed) {
        s_reseed = false;
        s_rest_mv = 0;
        s_settle = SETTLE;
    }
    bool settling = s_settle > 0;
    if (settling) s_settle--;
    s_rest_mv = s_rest_mv > 0 ? s_rest_mv + (rest - s_rest_mv) * 0.05f : rest;
    int pct = percent_from_rest(s_rest_mv);
    switch (state) {
    case BATTERY_FULL:
        s_bat.percent = 100;
        break;
    case BATTERY_CHARGING:
        if (pct > 99) pct = 99;
        // Only count up while charging and down while discharging, so noise doesn't show.
        if (settling || pct > s_bat.percent || pct <= s_bat.percent - DRIFT_PCT) s_bat.percent = pct;
        break;
    case BATTERY_DISCHARGING:
        if (settling || pct < s_bat.percent || pct >= s_bat.percent + DRIFT_PCT) s_bat.percent = pct;
        break;
    case BATTERY_EXTERNAL:
        break;
    }
}

void battery_tick(void)
{
    if (s_sim_left > 0) {
        s_sim_left--;
        update(s_sim_mv, s_sim_ma);
        if (s_sim_left == 0) {
            s_used = s_real_used;
            s_tapered = s_real_tapered;
            s_reseed = true;
        }
        return;
    }
    if (!s_bat.sensor) {
        if (s_detect_in-- <= 0) {
            s_detect_in = DETECT_EVERY;
            s_bat.sensor = board_battery_detect();
        }
        if (!s_bat.sensor) {
            update(0, 0);
            return;
        }
    }
    int mv, ma;
    if (board_battery_read(&mv, &ma)) {
        update(mv, ma);
    } else {
        s_bat.sensor = false;
        s_detect_in = 0;
    }
}

battery_t battery_get(void)
{
    return s_bat;
}

void battery_simulate(int mv, int ma, int seconds)
{
    if (s_sim_left <= 0) {
        s_real_used = s_used;
        s_real_tapered = s_tapered;
    }
    s_reseed = true;
    s_sim_mv = mv;
    s_sim_ma = ma;
    s_sim_left = seconds;
}
