// SPI register bridge for a Spartan-6 next to a microcontroller.
//
// The microcontroller is the SPI master (mode 0, most significant bit first). One frame is 16 bits while
// spi_cs_n is low:
//
//   MOSI   15      14..8      7..0
//          write   address    data (ignored on a read)
//   MISO   15..8              7..0
//          0xA6               the register at the address, as it was before this frame
//
// Registers
//   0x00  ID       read only   0xA6
//   0x01  VERSION  read only   0x10
//   0x02  LED      read/write  the eight LEDs
//   0x03  BTN      read only   the four buttons; reading it clears irq
//   0x04  SCRATCH  read/write
//   0x05  FRAMES   read only   complete frames received, modulo 256
//   0x06  TICKS    read only   a free-running counter, one step every 2^16 clock periods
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
    output reg  [7:0] led,
    output reg        irq
);
    localparam [7:0] ID = 8'hA6, VERSION = 8'h10;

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
    reg [7:0]  scratch, frames;
    reg [23:0] ticks;

    reg [7:0] value;                        // the register addressed by the seven bits just received
    wire [6:0] address = shift_in[6:0];
    always @* begin
        case (address)
            7'h00:   value = ID;
            7'h01:   value = VERSION;
            7'h02:   value = led;
            7'h03:   value = {4'b0000, btn_s};
            7'h04:   value = scratch;
            7'h05:   value = frames;
            7'h06:   value = ticks[23:16];
            default: value = 8'h00;
        endcase
    end

    assign spi_miso = shift_out[15];

    always @(posedge clk) begin
        if (!rst_n) begin
            led <= 8'h00; scratch <= 8'h00; frames <= 8'h00; ticks <= 24'd0;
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
                    if (address == 7'h03)
                        irq <= 1'b0;
                end else
                    shift_out <= {shift_out[14:0], 1'b0};
            end
            if (cs_rise && bits == 5'd16) begin
                frames <= frames + 8'd1;
                if (shift_in[15])
                    case (shift_in[14:8])
                        7'h02: led <= shift_in[7:0];
                        7'h04: scratch <= shift_in[7:0];
                        default: ;
                    endcase
            end
        end
    end
endmodule
