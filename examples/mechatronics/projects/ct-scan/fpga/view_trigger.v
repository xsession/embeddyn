// From the rotor's encoder to the moments at which the detector starts a new view.
//
// The encoder gives 106,496 counts in a turn and an index pulse; the scanner takes 984 views in a turn, so a view is 108.2 counts.
// A phase-locked loop follows the counts: its oscillator goes on evenly when some counts are missing or come late, and its phase
// says where in a view the rotor is, also between two counts. Phases are in views, with 22 (reference) or 38 (oscillator) bits
// behind the point. The gains suit 2 turns a second and a 4 MHz clock: about 100 Hz.
module view_trigger #(
    parameter COUNTS = 106496,
    parameter VIEWS = 984
) (
    input  wire clk, rst,
    input  wire enc_a, enc_b, enc_z,
    input  wire check_index,        // 1: compare the counts of a turn with what they must be, and correct them
    output reg  tick,               // a new view begins
    output wire [9:0] view,         // which of the 984, 0 at the index
    output reg  [16:0] position,    // counts from the index
    output reg  homed,              // the index has been seen
    output wire locked,             // the loop is within 1 % of a view
    output reg  miscount,           // a turn had a wrong number of counts
    output wire [31:0] speed        // views per clock, 38 bits behind the point
);
    localparam [47:0] TURN = VIEWS * 48'd274877906944;           // 984 << 38
    localparam signed [33:0] HALF = VIEWS * 34'sd2097152;       // half a turn, 22 bits behind the point
    localparam signed [33:0] WHOLE = VIEWS * 34'sd4194304;

    // two flip-flops for each line, then the four edges of a period
    reg [2:0] a, b, z;
    always @(posedge clk) begin
        a <= {a[1:0], enc_a};
        b <= {b[1:0], enc_b};
        z <= {z[1:0], enc_z};
    end
    wire count = (a[2] ^ a[1]) ^ (b[2] ^ b[1]);
    wire up = a[1] ^ b[2];
    wire index = z[1] & ~z[2];

    // the reference: views and a rest, in counts x 984 / 106496, without any rounding
    reg [16:0] rest;
    reg [9:0] whole;
    wire [17:0] more = {1'b0, rest} + VIEWS;
    always @(posedge clk) begin
        miscount <= 1'b0;
        if (rst) begin
            position <= 0;
            rest <= 0;
            whole <= 0;
            homed <= 0;
        end else if (index && (!homed || check_index)) begin
            miscount <= homed && position != 0 && position != 1 && position != COUNTS - 1;
            homed <= 1;
            position <= 0;
            rest <= 0;
            whole <= 0;
        end else if (count && up) begin
            position <= position == COUNTS - 1 ? 17'd0 : position + 1'b1;
            if (more >= COUNTS) begin
                rest <= more - COUNTS;
                whole <= whole == VIEWS - 1 ? 10'd0 : whole + 1'b1;
            end else begin
                rest <= more[16:0];
            end
        end else if (count) begin
            position <= position == 0 ? COUNTS - 1 : position - 1'b1;
            if (rest < VIEWS) begin
                rest <= rest + COUNTS - VIEWS;
                whole <= whole == 0 ? VIEWS - 1 : whole - 1'b1;
            end else begin
                rest <= rest - VIEWS;
            end
        end
    end

    // rest / 106496 with 22 bits: x 40329.85 / 1024
    wire [32:0] scaled = rest * 16'd40330;
    wire [31:0] wanted = {whole, scaled[31:10]};

    reg [47:0] phase;
    reg signed [40:0] rate;
    reg counted;
    wire signed [33:0] apart = $signed({2'b0, wanted}) - $signed({2'b0, phase[47:16]});
    wire signed [33:0] error = apart >= HALF ? apart - WHOLE : apart < -HALF ? apart + WHOLE : apart;
    wire signed [49:0] pull = counted && homed ? {{8{error[33]}}, error, 8'b0} : 50'sd0;                 // x 2^-8
    wire signed [49:0] next = $signed({2'b0, phase}) + rate + pull;
    // a new view only forwards, and never the same one twice
    reg [9:0] last;
    wire [9:0] ahead = phase[47:38] >= last ? phase[47:38] - last : phase[47:38] + VIEWS - last;
    wire forward = ahead < 10'd492;
    always @(posedge clk) begin
        counted <= count;
        tick <= 1'b0;
        if (rst || !homed) begin
            phase <= 0;
            rate <= 0;
        end else begin
            if (counted) begin
                rate <= rate + (error >>> 5);                    // x 2^-21
            end
            if (next < 0) begin
                phase <= next + $signed({2'b0, TURN});
            end else if (next >= $signed({2'b0, TURN})) begin
                phase <= next - $signed({2'b0, TURN});
            end else begin
                phase <= next[47:0];
            end
            tick <= last != phase[47:38] && forward;
        end
    end
    always @(posedge clk) begin
        if (rst || !homed) begin
            last <= 0;
        end else if (forward) begin
            last <= phase[47:38];
        end
    end
    assign view = last;
    assign speed = rate[40] ? 32'd0 : rate[31:0];

    // locked: 1024 counts in a row within 1 % of a view, and none is overdue (100 us)
    reg [10:0] good;
    reg [8:0] silent;
    wire near = error < 34'sd41943 && error > -34'sd41943;
    always @(posedge clk) begin
        silent <= count ? 9'd0 : silent == 9'd400 ? silent : silent + 1'b1;
        if (rst || !homed || silent == 9'd400 || (counted && !near)) begin
            good <= 0;
        end else if (counted && !good[10]) begin
            good <= good + 1'b1;
        end
    end
    assign locked = good[10];
endmodule
