// The rotating part's logic: when a view begins, whether there may be X-rays, and what is written at the head of each view.
// Clock 4 MHz. The settings are registers that the scan controller writes.
module ct_core (
    input  wire clk, rst,
    input  wire enc_a, enc_b, enc_z,
    input  wire arm, start, reset,
    input  wire table_ok, chain, link_ok, generator_ready,
    input  wire kv_ok,               // the comparator at the high voltage: above three quarters of what it should be
    input  wire [31:0] speed_wanted, speed_window,
    input  wire [15:0] views,
    input  wire [31:0] longest,
    input  wire [9:0] guards,        // 0-7 as in xray_enable; 8 mark the views without voltage; 9 correct the counts at the index
    output wire xray,
    output wire conv,                // to the converters: changes at each new view
    output wire done,
    output wire [15:0] taken,
    output wire [7:0] trip,
    output wire [16:0] position,
    output wire homed, locked, speed_ok,
    output wire [31:0] speed,
    // the head of the view that has just ended
    output reg  head,
    output reg  [9:0] head_view,     // its place in the turn
    output reg  [15:0] head_number,  // its number in the scan
    output reg  [31:0] head_time,    // when it began, clocks
    output reg  [2:0] head_marks     // 0 there were X-rays, 1 not all the time, 2 the voltage broke down
);
    wire tick, miscount;
    wire [9:0] view;
    view_trigger trigger (.clk(clk), .rst(rst), .enc_a(enc_a), .enc_b(enc_b), .enc_z(enc_z), .check_index(guards[9]), .tick(tick), .view(view),
                          .position(position), .homed(homed), .locked(locked), .miscount(miscount), .speed(speed));
    wire [31:0] off = speed > speed_wanted ? speed - speed_wanted : speed_wanted - speed;
    assign speed_ok = homed && speed_wanted != 0 && off < speed_window;
    xray_enable enable (.clk(clk), .rst(rst), .tick(tick), .arm(arm), .start(start), .reset(reset),
                        .fine({generator_ready, link_ok, chain, table_ok, locked, speed_ok}), .miscount(miscount), .views(views), .longest(longest),
                        .guards(guards[7:0]), .xray(xray), .done(done), .taken(taken), .trip(trip));

    reg toggle, on, off_too, broke;
    reg [31:0] now, began;
    reg [9:0] its_view;
    reg [15:0] its_number;
    reg [10:0] settle;               // the voltage needs time to come up at the very beginning: 0.5 ms
    assign conv = toggle;
    always @(posedge clk) begin
        head <= 1'b0;
        if (rst) begin
            {toggle, on, off_too, broke, now, began, its_view, its_number, settle} <= 0;
        end else begin
            now <= now + 1'b1;
            settle <= !xray ? 11'd2000 : settle != 0 ? settle - 1'b1 : 11'd0;
            if (tick) begin
                head <= on;
                head_view <= its_view;
                head_number <= its_number;
                head_time <= began;
                head_marks <= {broke & guards[8], off_too, on};
                toggle <= ~toggle;
                its_view <= view;
                its_number <= xray ? taken + 1'b1 : 16'd0;
                began <= now;
                on <= 1'b0;
                off_too <= 1'b0;
                broke <= 1'b0;
            end else begin
                if (xray) begin
                    on <= 1'b1;
                end else begin
                    off_too <= 1'b1;
                end
                if (xray && settle == 0 && !kv_ok) begin
                    broke <= 1'b1;
                end
            end
        end
    end
endmodule
