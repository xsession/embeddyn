// SPI register bridge, version 1.1 (lecture 11 homework solution): the register map fixed for the unchanged firmware.
//
// The microcontroller is the SPI master (mode 0, most significant bit first). One frame is 16 bits while
// spi_cs_n is low:
//
//   MOSI   15      14..8      7..0
//          write   address    data (ignored on a read)
//   MISO   15..8              7..0
//          0xA6               the register at the address, as it was before this frame
//
// Registers: see the register map below. New in 1.1: BRIGHT, the LEDs' brightness (a PWM duty, 0xFF = fully on).
//
// irq goes high when a button changes and stays high until BTN is read.
// Everything runs on clk; the SPI pins are sampled, so spi_sclk must be slower than clk / 8.
module spi_bridge (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       spi_sclk,
    input  wire       spi_mosi,
    input  wire       spi_cs_n,
    output wire       spi_miso,
    input  wire [3:0] btn,
    output wire [7:0] led,
    output reg        irq
);
    localparam [7:0] ID = 8'hA6, VERSION = 8'h11;

    // the register map
    localparam [6:0] REG_ID      = 7'h00,   // read only   0xA6
                     REG_VERSION = 7'h01,   // read only   0x11
                     REG_BRIGHT  = 7'h07,   // read/write  the LEDs' brightness, 0x00..0xFF (was 0x02)
                     REG_BTN     = 7'h03,   // read only   the four buttons; reading it clears irq
                     REG_SCRATCH = 7'h04,   // read/write
                     REG_FRAMES  = 7'h05,   // read only   complete frames received, modulo 256
                     REG_TICKS   = 7'h06,   // read only   a free-running counter, one step every 2^16 clock periods
                     REG_LED     = 7'h02;   // read/write  the eight LEDs (was 0x08: the firmware writes 0x02)

    // pins into the clock domain
    reg [2:0] sclk_s, cs_s;
    reg [1:0] mosi_s;
    reg [3:0] btn_a, btn_s, btn_seen;
    always @(posedge clk) begin
        sclk_s <= {sclk_s[1:0], spi_sclk};
        cs_s   <= {cs_s[1:0], spi_cs_n};
        mosi_s <= {mosi_s[0], spi_mosi};
        btn_a  <= btn;
        btn_s  <= btn_a;
    end
    wire sclk_rise = sclk_s[2:1] == 2'b01;
    wire sclk_fall = sclk_s[2:1] == 2'b10;
    wire selected  = ~cs_s[1];
    wire cs_fall   = cs_s[2:1] == 2'b10;
    wire cs_rise   = cs_s[2:1] == 2'b01;

    reg [15:0] shift_in, shift_out;
    reg [4:0]  bits;
    reg [7:0]  leds, bright, scratch, frames;
    reg [23:0] ticks;

    // brightness: the LEDs are on while the PWM phase is at or below BRIGHT (47 kHz at 12 MHz)
    wire [7:0] phase = ticks[7:0];
    assign led = phase <= bright ? leds : 8'h00;

    reg [7:0] value;                        // the register addressed by the seven bits just received
    wire [6:0] address = shift_in[6:0];
    always @* begin
        case (address)
            REG_ID:      value = ID;
            REG_VERSION: value = VERSION;
            REG_BRIGHT:  value = bright;
            REG_BTN:     value = {4'b0000, btn_s};
            REG_SCRATCH: value = scratch;
            REG_FRAMES:  value = frames;
            REG_TICKS:   value = ticks[23:16];
            REG_LED:     value = leds;
            default:     value = 8'h00;
        endcase
    end

    assign spi_miso = shift_out[15];

    always @(posedge clk) begin
        if (!rst_n) begin
            leds <= 8'h00; bright <= 8'hFF; scratch <= 8'h00; frames <= 8'h00; ticks <= 24'd0;
            bits <= 5'd0; shift_in <= 16'd0; shift_out <= {ID, 8'h00};
            irq <= 1'b0; btn_seen <= 4'b0000;
        end else begin
            ticks <= ticks + 24'd1;
            if (btn_s != btn_seen) begin
                irq <= 1'b1;
                btn_seen <= btn_s;
            end
            if (cs_fall) begin
                bits <= 5'd0;
                shift_out <= {ID, 8'h00};
            end
            if (selected && sclk_rise && bits != 5'd16) begin
                shift_in <= {shift_in[14:0], mosi_s[1]};
                bits <= bits + 5'd1;
            end
            if (selected && sclk_fall) begin
                if (bits == 5'd8) begin                  // write flag and address are in: answer with the register
                    shift_out <= {value, 8'h00};
                    if (address == REG_BTN)
                        irq <= 1'b0;
                end else
                    shift_out <= {shift_out[14:0], 1'b0};
            end
            if (cs_rise && bits == 5'd16) begin
                frames <= frames + 8'd1;
                if (shift_in[15])
                    case (shift_in[14:8])
                        REG_LED:     leds <= shift_in[7:0];
                        REG_BRIGHT:  bright <= shift_in[7:0];
                        REG_SCRATCH: scratch <= shift_in[7:0];
                        default: ;
                    endcase
            end
        end
    end
endmodule
