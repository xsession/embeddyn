// The power stages run only while both processors toggle their watchdog line, good transfers arrive and ESTOP_N is high.
// A fault stays until it is cleared with its cause gone. Bits: 0 watchdog of core 0, 1 of core 1, 2 no good transfer,
// 3 emergency stop.
`default_nettype none
module supervisor #(parameter LIMIT = 160000) (
    input  wire clk, input wire rst, input wire wd0, input wire wd1, input wire estop_n, input wire good,
    input  wire clear, input wire [1:0] request, output reg [7:0] faults, output reg [1:0] enabled, output wire estop_level);
    reg [2:0] line0 = 0, line1 = 0;
    reg [1:0] stop_line = 0;
    reg [17:0] age0 = 0, age1 = 0, age2 = 0;
    wire [7:0] cause = {4'd0, !stop_line[1], age2 == LIMIT, age1 == LIMIT, age0 == LIMIT};
    assign estop_level = stop_line[1];
    initial begin faults = 0; enabled = 0; end
    always @(posedge clk) begin
        line0 <= {line0[1:0], wd0}; line1 <= {line1[1:0], wd1}; stop_line <= {stop_line[0], estop_n};
        if (rst || line0[2] != line0[1]) age0 <= 0; else if (age0 != LIMIT) age0 <= age0 + 1;
        if (rst || line1[2] != line1[1]) age1 <= 0; else if (age1 != LIMIT) age1 <= age1 + 1;
        if (rst || good) age2 <= 0; else if (age2 != LIMIT) age2 <= age2 + 1;
        if (rst) begin faults <= 0; enabled <= 0; end
        else begin
            faults <= (clear ? 8'd0 : faults) | cause;
            enabled <= faults == 0 && cause == 0 ? request : 2'b00;
        end
    end
endmodule
`default_nettype wire
