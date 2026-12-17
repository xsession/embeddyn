/*
 * The master (node 1): it boots the pump the CiA 302 way (device type and identity, configuration, start), sends SYNC
 * every 50 ms and the speed set point by PDO, takes speed, temperature and pressure from the pump's PDO and listens
 * to emergencies. The set point steps between 0, 1500 and -800 rpm.
 */
#include <string.h>
#include "board.h"
#include "co_master.h"
#include "co_pdo.h"
#include "co_sync.h"
#include "co_emcy.h"

static const cevent_tst*    queue_apst[8];
static uint8_t              pool_au8[32 * 32];
static cpool_tst            pool_st;
static chsm_tst*            none_apst[] = {NULL};
crf_tst                     crf;

static co_node_tst          node_st;
static co_sdo_client_tst    client_st;
static co_remote_tst        pump_st;
static co_sync_tst          sync_st;
static co_emcy_tst          emcy_st;
static co_pdo_tst           rpdo_st, tpdo_st;

/* what the master knows of the pump */
static struct {int16_t speed_s16, temperature_s16; float pressure_f32; uint8_t outputs_u8; int16_t set_s16;} plant_st;

static const od_entry_tst   entries_cast[] = {
    OD_NUMBER(OD_MLX(0x2000, 1), plant_st.speed_s16, OD_ATTR_RW | OD_ATTR_MAPPABLE),
    OD_NUMBER(OD_MLX(0x2000, 2), plant_st.temperature_s16, OD_ATTR_RW | OD_ATTR_MAPPABLE),
    OD_NUMBER(OD_MLX(0x2000, 3), plant_st.pressure_f32, OD_ATTR_RW | OD_ATTR_MAPPABLE),
    OD_NUMBER(OD_MLX(0x2001, 1), plant_st.outputs_u8, OD_ATTR_RW | OD_ATTR_MAPPABLE),
    OD_NUMBER(OD_MLX(0x2001, 2), plant_st.set_s16, OD_ATTR_RW | OD_ATTR_MAPPABLE),
    OD_ENTRY_TERMINATOR
};
static object_dictionary_tst od_st = {.objects_ast = entries_cast};

static const co_comm_tst        comm_cst = {.error_behaviour_u8 = 1};
static const sdo_par_tst        no_sdo_cst = {CO_COB_INVALID, CO_COB_INVALID, 0};
static const co_sync_par_tst    sync_cst = {CO_COB_FLAG30 | CO_SYNC_BROADCAST_ID, 50000, 0, 0};
static const co_emcy_par_tst    emcy_cst = {CO_COB(CO_EMCY), 0, NULL, 0, true};
/* the pump's TPDO 2 (speed, temperature, pressure) and RPDO 1 (outputs, speed set point) */
static const co_pdo_par_tst     rpdo_cst = {.number_u16 = 1, .cob_id_u32 = CO_PDO2_TX + 5, .type_u8 = 255, .event_ms_u16 = 500,
                                            .map_count_u8 = 3, .map_au32 = {0x20000110, 0x20000210, 0x20000320}};
static const co_pdo_par_tst     tpdo_cst = {.number_u16 = 1, .cob_id_u32 = CO_PDO1_RX + 5, .type_u8 = 255, .event_ms_u16 = 100,
                                            .map_count_u8 = 2, .map_au32 = {0x20010108, 0x20010210}};

static const co_remote_write_tst writes_cast[] = {
    {OD_MLX(0x2100, 2), 0x40400000, 4},     /* pressure set point 3.0 */
    {OD_MLX(0x1801, 2), 1, 1},              /* TPDO 2 with every SYNC */
};
static const co_remote_cfg_tst  pump_cst = {.node_id_u8 = 5, .device_type_u32 = 0x00020191, .identity_au32 = {0, 0x501, 0, 0},
                                            .writes_ast = writes_cast, .write_count_u8 = 2, .heartbeat_ms_u16 = 100, .retry_ms_u16 = 500};

static void tell(const cevent_tst *e_pst)
{
    static const char *const names_cap[] = {"absent", "identifying", "configuring", "running", "lost", "wrong", "refused"};

    switch (e_pst->sig)
    {
        case SIG_CANOPEN_REMOTE:
        {
            const co_remote_event_tst *r_pst = (const co_remote_event_tst *)e_pst;

            board_put("master: node ");
            board_number(r_pst->node_id_u8);
            board_put(" ");
            board_put(names_cap[r_pst->state_en]);
            if (r_pst->state_en >= CO_REMOTE_WRONG)
            {
                board_put(" at ");
                board_hex(r_pst->mlx_u32, 6);
                board_put(" ");
                board_hex(r_pst->value_u32, 8);
            }
            board_put("\r\n");
            break;
        }
        case SIG_CANOPEN_EMCY:
        {
            const co_emcy_event_tst *m_pst = (const co_emcy_event_tst *)e_pst;

            board_put("master: emcy from ");
            board_number(m_pst->node_id_u8);
            board_put(" code ");
            board_hex(m_pst->code_u16, 4);
            board_put(" register ");
            board_hex(m_pst->register_u8, 2);
            board_put("\r\n");
            break;
        }
        case SIG_CANOPEN_RPDO_LATE:
            board_put("master: pump data late\r\n");
            break;
        default:
            break;
    }
}

static void every_ms(void)
{
    static const int16_t    steps_cas16[] = {0, 1500, 1500, -800, 0};
    static uint32_t         ms_u32;

    ms_u32++;
    if (0 == ms_u32 % 2000)
    {
        plant_st.set_s16 = steps_cas16[(ms_u32 / 2000) % 5];
        co_tpdo_request(&tpdo_st);
    }
    if (0 == ms_u32 % 500)
    {
        board_put("master: speed ");
        board_number(plant_st.speed_s16);
        board_put(" temperature ");
        board_number(plant_st.temperature_s16);
        board_put(" pressure ");
        board_number((int32_t)(plant_st.pressure_f32 * 100.0f));
        board_put("\r\n");
    }
}

int main(void)
{
    board_init();
    cpool_init(&pool_st, pool_au8, 32, 32);
    crf_init(&crf, none_apst, &pool_st, 1);
    chsm_ctor(&node_st.super, co_node_top, queue_apst, 4, 4);
    board_attach(&node_st, tell);
    node_st.config_st = (co_node_cfg_tst){.node_id_u8 = 1, .sdo_timeout_ms_u32 = 1000, .od_pst = &od_st, .defaults_pst = &comm_cst,
                                          .start_by_itself_b = true};
    co_sdo_client_add(&node_st, &client_st, &no_sdo_cst, 300);
    co_sync_add(&node_st, &sync_st, &sync_cst);
    co_emcy_add(&node_st, &emcy_st, &emcy_cst);
    co_rpdo_add(&node_st, &rpdo_st, &rpdo_cst);
    co_tpdo_add(&node_st, &tpdo_st, &tpdo_cst);
    co_remote_add(&node_st, &pump_st, &pump_cst, &client_st);
    board_put("master: node 1\r\n");
    chsm_init(&node_st.super);
    board_run(&node_st, every_ms);
}
