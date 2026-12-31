// A small mesh for boards with different radios. Every node tells its value and who it hears; every node repeats each packet once, on all
// the radios it has. So a packet crosses from Bluetooth to Wi-Fi wherever a node has both, and finds a way round a node that is gone.
//
// The packet fits into one Bluetooth LE advertisement (27 bytes behind the company number) and into one ESP-NOW frame:
//   0 0xE7   1 hops still allowed   2 origin   3 who sent this copy   4 number of the packet   5 hops so far
//   6 kind of board   7..8 value, 0.01 degrees   9 number of neighbours   10.. for each: its number, its strength in dBm
//
// Not a product: nothing is encrypted or signed, so anybody near can listen and join in.
#pragma once
#include <stdint.h>
#include <string.h>

#define MESH_MAGIC 0xE7
#define MESH_HOPS 5              // a packet may be repeated this often
#define MESH_NODES 12            // that one node keeps track of
#define MESH_HEARD 8             // neighbours in one packet
#define MESH_SIZE (10 + 2 * MESH_HEARD)
#define MESH_QUEUE 12
#define MESH_PERIOD_MS 1000      // own value
#define MESH_FORGET_MS 6000      // a neighbour not heard for so long is gone

enum mesh_kind { MESH_ESP32 = 1, MESH_ESP8266 = 2, MESH_NRF52840 = 3 };

typedef struct {
    uint8_t length;
    uint8_t data[MESH_SIZE];
} mesh_packet;

typedef struct {
    uint8_t id;                  // 0: this place is free
    uint8_t kind, hops, via;     // of the newest packet: its first copy came over `via`
    int16_t value;
    uint8_t last;                // newest packet number
    uint32_t window;             // which of the 32 before it have come
    uint32_t received, missed;
    uint32_t at;                 // when the newest came
    int8_t strength;             // as a neighbour: mean dBm, 0 if it is none
    uint32_t heard;              // as a neighbour: when
    uint8_t neighbours;
    uint8_t hears[2 * MESH_HEARD];
} mesh_node;

typedef struct {
    uint8_t id, kind, number;
    int16_t value;
    uint32_t next, random;
    uint32_t forwarded;
    mesh_node nodes[MESH_NODES];
    struct { uint32_t due; mesh_packet packet; } queue[MESH_QUEUE];
} mesh;

static inline void mesh_start(mesh *m, uint8_t id, enum mesh_kind kind, uint32_t now)
{
    memset(m, 0, sizeof *m);
    m->id = id ? id : 255;
    m->kind = (uint8_t)kind;
    m->random = 0x9E3779B9u * (m->id + 1u);
    m->next = now + 200 + m->id * 37 % 400;
}

static inline uint32_t mesh_random(mesh *m, uint32_t below)
{
    m->random ^= m->random << 13;
    m->random ^= m->random >> 17;
    m->random ^= m->random << 5;
    return m->random % below;
}

static inline mesh_node *mesh_find(mesh *m, uint8_t id, uint32_t now)
{
    mesh_node *oldest = 0;
    for (int i = 0; i < MESH_NODES; i++) {
        mesh_node *n = &m->nodes[i];
        if (n->id == id) {
            return n;
        }
        if (!oldest || (oldest->id && (!n->id || (int32_t)(n->at - oldest->at) < 0))) {
            oldest = n;
        }
    }
    memset(oldest, 0, sizeof *oldest);
    oldest->id = id;
    oldest->at = now;
    return oldest;
}

static inline void mesh_queue(mesh *m, const mesh_packet *packet, uint32_t due)
{
    for (int i = 0; i < MESH_QUEUE; i++) {
        if (!m->queue[i].packet.length) {
            m->queue[i].due = due;
            m->queue[i].packet = *packet;
            return;
        }
    }
}

// A packet came in on any radio.
static inline void mesh_hear(mesh *m, const uint8_t *data, int length, int strength, uint32_t now)
{
    if (length < 10 || length > MESH_SIZE || data[0] != MESH_MAGIC || data[9] > MESH_HEARD || length != 10 + 2 * data[9]
        || !data[2] || !data[3] || data[3] == m->id) {
        return;
    }
    mesh_node *near = mesh_find(m, data[3], now);
    if (strength > -127 && strength < 0) {                           // a stack gives 127 when it could not measure
        near->strength = (int8_t)(near->strength && now - near->heard < MESH_FORGET_MS ? (near->strength * 3 + strength) / 4 : strength);
    }
    near->heard = now;
    if (data[2] == m->id) {
        return;
    }
    mesh_node *n = mesh_find(m, data[2], now);
    const uint8_t ahead = (uint8_t)(data[4] - n->last);
    if (!n->received || (ahead > 0 && ahead < 128)) {
        if (n->received) {
            n->missed += ahead - 1u;
            n->window = ahead > 31 ? 0 : (n->window << ahead) | 1u << (ahead - 1);
        }
        n->last = data[4];
        n->kind = data[6];
        n->value = (int16_t)(data[7] | data[8] << 8);
        n->hops = (uint8_t)(data[5] + 1);
        n->via = data[3];
        n->at = now;
        n->neighbours = data[9];
        memcpy(n->hears, data + 10, 2 * data[9]);
    } else {
        const uint8_t behind = (uint8_t)(n->last - data[4]);
        if (behind == 0 || behind > 32 || (n->window & 1u << (behind - 1))) {
            return;                                                  // had it already
        }
        n->window |= 1u << (behind - 1);                             // a late one, overtaken on the way
        n->missed -= n->missed > 0;
    }
    n->received++;
    if (data[1] > 0) {
        mesh_packet copy = {.length = (uint8_t)length};
        memcpy(copy.data, data, (size_t)length);
        copy.data[1]--;
        copy.data[3] = m->id;
        copy.data[5]++;
        mesh_queue(m, &copy, now + 5 + mesh_random(m, 40));          // not all neighbours at once
        m->forwarded++;
    }
}

// Is there something to send now? Call often; send what it gives on every radio.
static inline int mesh_send(mesh *m, uint32_t now, mesh_packet *out)
{
    if ((int32_t)(now - m->next) >= 0) {
        m->next = now + MESH_PERIOD_MS - 50 + mesh_random(m, 100);
        memset(out, 0, sizeof *out);
        uint8_t *d = out->data;
        d[0] = MESH_MAGIC;
        d[1] = MESH_HOPS;
        d[2] = d[3] = m->id;
        d[4] = ++m->number;
        d[6] = m->kind;
        d[7] = (uint8_t)m->value;
        d[8] = (uint8_t)(m->value >> 8);
        for (int i = 0; i < MESH_NODES && d[9] < MESH_HEARD; i++) {
            const mesh_node *n = &m->nodes[i];
            if (n->id && n->strength && now - n->heard < MESH_FORGET_MS) {
                d[10 + 2 * d[9]] = n->id;
                d[11 + 2 * d[9]] = (uint8_t)n->strength;
                d[9]++;
            }
        }
        out->length = (uint8_t)(10 + 2 * d[9]);
        return 1;
    }
    for (int i = 0; i < MESH_QUEUE; i++) {
        if (m->queue[i].packet.length && (int32_t)(now - m->queue[i].due) >= 0) {
            *out = m->queue[i].packet;
            m->queue[i].packet.length = 0;
            return 1;
        }
    }
    return 0;
}

static inline const char *mesh_kind_name(uint8_t kind)
{
    return kind == MESH_ESP32 ? "ESP32" : kind == MESH_ESP8266 ? "ESP8266" : kind == MESH_NRF52840 ? "nRF52840" : "?";
}

// Everything a node knows, as lines of text. `print` is the board's printf.
static inline void mesh_report(const mesh *m, uint32_t now, int (*print)(const char *format, ...))
{
    print("mesh: node %u (%s), %lu packets passed on\n", m->id, mesh_kind_name(m->kind), (unsigned long)m->forwarded);
    for (int i = 0; i < MESH_NODES; i++) {
        const mesh_node *n = &m->nodes[i];
        if (!n->id || !n->received) {
            continue;
        }
        const unsigned long all = (unsigned long)(n->received + n->missed);
        const int v = n->value < 0 ? -n->value : n->value;
        print("  node %u %s %s%d.%02d C, %u hop%s", n->id, mesh_kind_name(n->kind), n->value < 0 ? "-" : "", v / 100, v % 100, n->hops,
              n->hops == 1 ? "" : "s");
        if (n->hops > 1) {
            print(" over %u", n->via);
        }
        print(", %lu of %lu came", (unsigned long)n->received, all);
        if (now - n->at > MESH_FORGET_MS) {
            print(", SILENT for %lu s", (unsigned long)((now - n->at) / 1000));
        }
        print(", hears");
        for (int k = 0; k < n->neighbours; k++) {
            print(" %u (%d dBm)", n->hears[2 * k], (int8_t)n->hears[2 * k + 1]);
        }
        print("\n");
    }
}
