// X-rays only while everything agrees. This is hardware: no program can hold the line up.
//
// The line goes up at the beginning of a view, when the scan controller asks for it (arm and start) and all conditions hold. If one is
// lost while the line is up, the line falls with the next clock, the reason is kept, and nothing comes back before the controller
// has taken its request away and somebody has reset. The scan ends by itself after the wanted number of views. A timer of its own
// ends it if that does not happen.
module xray_enable (
    input  wire clk, rst,
    input  wire tick,
    input  wire arm, start, reset,
    input  wire [5:0] fine,          // 0 rotor at speed, 1 encoder valid, 2 table as planned, 3 chain closed, 4 data link, 5 generator ready
    input  wire miscount,
    input  wire [15:0] views,        // how many the scan has
    input  wire [31:0] longest,      // clocks: 110 % of the time that the scan takes
    input  wire [7:0] guards,        // which of the conditions count: bits as in `trip`
    output reg  xray,
    output reg  done,
    output reg  [15:0] taken,        // views of this scan
    output reg  [7:0] trip           // 0-5 as in `fine`, 6 the timer, 7 a miscounted turn
);
    reg [31:0] elapsed;
    wire [7:0] lost = {miscount, elapsed >= longest, ~fine} & guards;
    always @(posedge clk) begin
        if (rst) begin
            {xray, done, taken, trip, elapsed} <= 0;
        end else begin
            if (xray) begin
                elapsed <= elapsed + 1'b1;
            end
            if (xray && lost != 0) begin
                xray <= 1'b0;
                trip <= lost;
            end else if (!arm) begin
                xray <= 1'b0;
                if (reset) begin
                    trip <= 0;
                end
                if (!xray) begin
                    {done, elapsed, taken} <= 0;
                end
            end else if (tick) begin
                if (xray) begin
                    taken <= taken + 1'b1;
                    if (taken + 1'b1 == views) begin
                        xray <= 1'b0;
                        done <= 1'b1;
                    end
                end else if (start && !done && trip == 0 && lost[5:0] == 0 && taken == 0) begin
                    xray <= 1'b1;
                end
            end
        end
    end
endmodule
