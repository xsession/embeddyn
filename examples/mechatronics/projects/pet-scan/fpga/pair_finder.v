// Finds photons that belong together. Singles come one by one, about in the order of their times; each is compared with the 16 before it.
// A pair is two photons within the window, in modules far enough apart. A photon that comes `delay` later cannot belong to the first
// one: such pairs show how many of the others are there by chance. Of two modules only the one with the higher number is delayed; if both
// were, there would be twice as many.
module pair_finder (
    input  wire clk, rst,
    input  wire valid,
    output wire ready,
    input  wire [4:0]  module_in,
    input  wire [10:0] crystal_in,
    input  wire signed [31:0] time_in,     // 10 ps, with the module's clock already corrected; it runs over
    input  wire [15:0] window,             // half of the window, 10 ps
    input  wire [15:0] delay,              // 10 ps
    input  wire [4:0]  apart,              // modules
    output reg  pair, pair_delayed,        // one pair for each clock
    output reg  [4:0]  first_module, second_module,
    output reg  [10:0] first_crystal, second_crystal,
    output reg  signed [15:0] difference,  // the first one's time less the second one's (less the delay)
    output reg  missed                     // a photon was thrown out of the 16 while it could still have had a partner
);
    localparam MODULES = 24;
    reg [4:0]  old_module [0:15];
    reg [10:0] old_crystal [0:15];
    reg signed [31:0] old_time [0:15];
    reg [15:0] held;                       // which places hold a photon
    reg [3:0]  next;
    // the photon that is looked at
    reg busy;
    reg [15:0] left, left_delayed;
    reg [4:0]  now_module;
    reg [10:0] now_crystal;
    reg signed [31:0] now_time;
    assign ready = !busy;

    wire [15:0] together, later;
    genvar g;
    generate
        for (g = 0; g < 16; g = g + 1) begin : compare
            wire signed [31:0] since = time_in - old_time[g];
            wire signed [31:0] away = since - $signed({16'd0, delay});
            wire [31:0] size = since < 0 ? -since : since;
            wire [31:0] size_later = away < 0 ? -away : away;
            wire [4:0] between = module_in > old_module[g] ? module_in - old_module[g] : old_module[g] - module_in;
            wire [4:0] round = between > MODULES / 2 ? MODULES - between : between;
            wire fine = held[g] && round >= apart;
            assign together[g] = fine && size < window;
            assign later[g] = fine && size_later < window && module_in > old_module[g];
        end
    endgenerate

    // the lowest place that is still to be told
    function [3:0] lowest(input [15:0] bits);
        integer k;
        begin
            lowest = 0;
            for (k = 15; k >= 0; k = k - 1) begin
                if (bits[k]) begin
                    lowest = k[3:0];
                end
            end
        end
    endfunction
    wire [3:0] at = left != 0 ? lowest(left) : lowest(left_delayed);
    wire signed [31:0] gap = old_time[at] - now_time;
    wire signed [31:0] age = time_in - old_time[next];

    always @(posedge clk) begin
        pair <= 1'b0;
        pair_delayed <= 1'b0;
        missed <= 1'b0;
        if (rst) begin
            {held, next, busy, left, left_delayed} <= 0;
        end else if (busy) begin
            first_module <= old_module[at];
            first_crystal <= old_crystal[at];
            second_module <= now_module;
            second_crystal <= now_crystal;
            if (left != 0) begin
                pair <= 1'b1;
                difference <= gap[15:0];
                left[at] <= 1'b0;
            end else if (left_delayed != 0) begin
                pair_delayed <= 1'b1;
                difference <= gap[15:0] + delay;
                left_delayed[at] <= 1'b0;
            end else begin                  // nothing is left: now the photon takes the oldest one's place
                old_module[next] <= now_module;
                old_crystal[next] <= now_crystal;
                old_time[next] <= now_time;
                held[next] <= 1'b1;
                missed <= held[next] && now_time - old_time[next] < $signed({16'd0, delay}) + $signed({16'd0, window});
                next <= next + 1'b1;
                busy <= 1'b0;
            end
        end else if (valid) begin
            now_module <= module_in;
            now_crystal <= crystal_in;
            now_time <= time_in;
            left <= together;
            left_delayed <= later;
            busy <= 1'b1;
        end
    end
endmodule
