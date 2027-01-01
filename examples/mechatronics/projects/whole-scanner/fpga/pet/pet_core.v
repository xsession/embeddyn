// The coincidence processor of the PET ring: which photons count (gate, module, energy), their time by the common clock, pairs, and the
// counters from which the scan controller sees whether every module is well. The settings are registers that the controller writes.
module pet_core (
    input  wire clk, rst,
    // a photon from a module's electronics
    input  wire valid,
    output wire ready,
    input  wire [4:0]  module_in,
    input  wire [10:0] crystal_in,
    input  wire [31:0] time_in,            // 10 ps, by the module's own clock
    input  wire [9:0]  energy_in,          // keV
    // registers
    input  wire arm, table_ok, chain,      // photons count only while all three are 1
    input  wire [9:0]  low, high,
    input  wire [15:0] window, delay,
    input  wire [4:0]  apart,
    input  wire [23:0] use_module,
    input  wire clock_write,
    input  wire [4:0]  clock_module,
    input  wire signed [15:0] clock_value, // what a module's clock is ahead, 10 ps
    input  wire clear,                     // the counters begin at 0
    output wire gate,
    // pairs
    output wire pair, pair_delayed, missed,
    output wire [4:0]  first_module, second_module,
    output wire [10:0] first_crystal, second_crystal,
    output wire signed [15:0] difference,
    // counters
    input  wire [4:0]  show,
    output wire [31:0] singles,            // of module `show`, in the energy window
    output wire signed [31:0] lead,        // sum of its time differences in pairs, 10 ps
    output wire [31:0] led,                // in so many pairs
    output reg  [31:0] prompts, delayeds, misses
);
    assign gate = arm && table_ok && chain;
    reg signed [15:0] clocks [0:31];
    reg [31:0] count [0:31];
    reg signed [31:0] sum [0:31];
    reg [31:0] times [0:31];
    assign singles = count[show];
    assign lead = sum[show];
    assign led = times[show];

    wire good = gate && use_module[module_in] && energy_in >= low && energy_in < high;
    wire free;
    assign ready = free;
    wire signed [31:0] right = $signed(time_in) - {{16{clocks[module_in][15]}}, clocks[module_in]};
    pair_finder finder (.clk(clk), .rst(rst), .valid(valid && good), .ready(free), .module_in(module_in), .crystal_in(crystal_in), .time_in(right), .window(window), .delay(delay), .apart(apart),
                        .pair(pair), .pair_delayed(pair_delayed), .first_module(first_module), .second_module(second_module), .first_crystal(first_crystal), .second_crystal(second_crystal),
                        .difference(difference), .missed(missed));
    wire signed [31:0] wide = {{16{difference[15]}}, difference};
    integer k;
    always @(posedge clk) begin
        if (rst) begin
            for (k = 0; k < 32; k = k + 1) begin
                clocks[k] <= 0;
            end
        end else if (clock_write) begin
            clocks[clock_module] <= clock_value;
        end
        if (rst || clear) begin
            {prompts, delayeds, misses} <= 0;
            for (k = 0; k < 32; k = k + 1) begin
                count[k] <= 0;
                sum[k] <= 0;
                times[k] <= 0;
            end
        end else begin
            if (valid && good && free) begin
                count[module_in] <= count[module_in] + 1'b1;
            end
            if (pair) begin                // the two modules are never the same
                prompts <= prompts + 1'b1;
                sum[first_module] <= sum[first_module] + wide;
                sum[second_module] <= sum[second_module] - wide;
                times[first_module] <= times[first_module] + 1'b1;
                times[second_module] <= times[second_module] + 1'b1;
            end
            if (pair_delayed) begin
                delayeds <= delayeds + 1'b1;
            end
            if (missed) begin
                misses <= misses + 1'b1;
            end
        end
    end
endmodule
