// H-bridge, centre aligned: leg A is high for (1 + v) / 2 of the period, leg B for (1 - v) / 2, v = voltage x scale.
// New values start with a period. Each leg waits DEAD_TIME clocks between switching one transistor off and the other on.
`default_nettype none
module bridge_pwm #(parameter DEAD_TIME = 40) (
    input  wire clk, input wire rst, input wire [11:0] count, input wire period,
    input  wire signed [15:0] voltage, input wire [15:0] scale, input wire enable,
    output wire ah, output wire al, output wire bh, output wire bl);
    localparam signed [12:0] MIDDLE = 1000;                          // half of the 2000 steps of `count`
    localparam signed [12:0] LIMIT = MIDDLE - 2 * DEAD_TIME;           // both transistors of a leg switch in every period
    // a register before, in and after the multiplier: a DSP slice without them needs two periods of clk
    reg signed [15:0] v = 0;
    reg signed [15:0] s = 0;
    reg signed [31:0] product_m = 0, product = 0;
    reg signed [16:0] part = 0;
    reg signed [28:0] swing_m = 0, swing = 0, limited = 0;
    reg [11:0] level_a = MIDDLE, level_b = MIDDLE;
    always @(posedge clk) begin
        v <= voltage; s <= {1'b0, scale[14:0]};
        product_m <= v * s; product <= product_m;
        part <= product[31:15];
        // times MIDDLE: 1000 = 1024 - 16 - 8. As `part * MIDDLE` Yosys 0.71 drops the sign here (docs of fpga_emulator)
        swing_m <= (part <<< 10) - (part <<< 4) - (part <<< 3); swing <= swing_m;
        limited <= (swing >>> 15) > LIMIT ? LIMIT : (swing >>> 15) < -LIMIT ? -LIMIT : swing >>> 15;
        if (rst) begin level_a <= MIDDLE; level_b <= MIDDLE; end
        else if (period) begin level_a <= MIDDLE + limited; level_b <= MIDDLE - limited; end
    end
    half_bridge #(.DEAD_TIME(DEAD_TIME)) a (.clk(clk), .enable(enable && !rst), .high(count < level_a), .hi(ah), .lo(al));
    half_bridge #(.DEAD_TIME(DEAD_TIME)) b (.clk(clk), .enable(enable && !rst), .high(count < level_b), .hi(bh), .lo(bl));
endmodule

module half_bridge #(parameter DEAD_TIME = 40) (input wire clk, input wire enable, input wire high, output reg hi, output reg lo);
    reg [6:0] wait_count = 0;
    reg side = 0;
    initial begin hi = 0; lo = 0; end
    always @(posedge clk) begin
        side <= high;
        if (!enable) begin hi <= 0; lo <= 0; wait_count <= DEAD_TIME; end
        else if (high != side) begin hi <= 0; lo <= 0; wait_count <= DEAD_TIME - 1; end
        else if (wait_count != 0) wait_count <= wait_count - 1;
        else begin hi <= side; lo <= !side; end
    end
endmodule
`default_nettype wire
