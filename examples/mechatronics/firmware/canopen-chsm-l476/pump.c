/*
 * The pump of pump.eds (node 5) as firmware: its dictionary is made from the EDS by tools/co_od.py when it is built.
 * The motor follows the speed set point the master sends by PDO; speed, temperature and pressure go out with every
 * SYNC. Above 26.0 degrees it reports an emergency, and takes it back when it is cool again.
 */
#include <string.h>
#include "board.h"
#include "pump_od.h"

static const cevent_tst*    queue_apst[8];
static uint8_t              pool_au8[32 * 32];
static cpool_tst            pool_st;
static chsm_tst*            none_apst[] = {NULL};
crf_tst                     crf;

/* the pump keeps nothing; LSS may not store either */
co_storage_tst pump_storage_st;
bool pump_lss_store(co_lss_slave_tst *self, uint8_t node_id_u8, uint16_t kbit_u16) { (void)self; (void)node_id_u8; (void)kbit_u16; return false; }
uint32_t pump_on_clear(od_access_tst *access_pst) { (void)access_pst; return 0; }
uint32_t pump_program(od_access_tst *access_pst) { (void)access_pst; return CO_SDO_ABORT_UNSUPPORTED_ACCESS; }

static void tell(const cevent_tst *e_pst)
{
    switch (e_pst->sig)
    {
        case SIG_CANOPEN_NMT_STATE:
            board_put("pump: state ");
            board_hex(((const co_nmt_event_tst *)e_pst)->state_u8, 2);
            board_put("\r\n");
            break;
        case SIG_CANOPEN_RPDO:
            if (1 == ((const co_pdo_event_tst *)e_pst)->number_u16)
            {
                static int16_t told_s16 = 0x7FFF;

                if (told_s16 != pump_od_st.set_points_speed_s16)
                {
                    told_s16 = pump_od_st.set_points_speed_s16;
                    board_put("pump: set ");
                    board_number(told_s16);
                    board_put("\r\n");
                }
            }
            break;
        default:
            break;
    }
}

static void every_ms(void)
{
    static uint32_t ms_u32;
    static bool     hot_b;
    int16_t         speed_s16 = pump_od_st.actual_values_speed_s16;
    int16_t         want_s16 = co_is_operational(&pump_node_st) ? pump_od_st.set_points_speed_s16 : 0;

    if (++ms_u32 % 2) return;
    speed_s16 += (want_s16 > speed_s16) ? 1 : (want_s16 < speed_s16) ? -1 : 0;     /* 500 rpm/s */
    pump_od_st.actual_values_speed_s16 = speed_s16;
    pump_od_st.actual_values_temperature_s16 = (int16_t)(250 + (speed_s16 < 0 ? -speed_s16 : speed_s16) / 100);
    pump_od_st.actual_values_pressure_f32 = pump_od_st.set_points_pressure_f32 * (float)speed_s16 / 3000.0f;
    pump_od_st.read_input_8_bit_inputs_u8 = (uint8_t)(speed_s16 >= 1000);

    if (!hot_b && (pump_od_st.actual_values_temperature_s16 > 260))
    {
        const uint8_t info_au8[5] = {0, (uint8_t)pump_od_st.actual_values_temperature_s16};

        hot_b = true;
        co_error_set(&pump_node_st, 0x4210, CO_ERR_REG_TEMPERATURE, info_au8);
        board_put("pump: hot\r\n");
    }
    else if (hot_b && (pump_od_st.actual_values_temperature_s16 < 258))
    {
        hot_b = false;
        co_error_clear(&pump_node_st, 0x4210, 0);
        board_put("pump: cool\r\n");
    }
    if (0 == ms_u32 % 1000)
    {
        board_put("pump: speed ");
        board_number(speed_s16);
        board_put("\r\n");
    }
}

int main(void)
{
    board_init();
    cpool_init(&pool_st, pool_au8, 32, 32);
    crf_init(&crf, none_apst, &pool_st, 1);
    chsm_ctor(&pump_node_st.super, co_node_top, queue_apst, 4, 4);
    board_attach(&pump_node_st, tell);
    pump_node_setup(5);
    board_put("pump: node 5\r\n");
    chsm_init(&pump_node_st.super);
    board_run(&pump_node_st, every_ms);
}
