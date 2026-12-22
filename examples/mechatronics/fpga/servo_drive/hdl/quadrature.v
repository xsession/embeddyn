// Quadrature decoder, 4 counts a line. An input counts as changed after 4 equal samples (50 ns at 80 MHz).
`default_nettype none
module quadrature (input wire clk, input wire rst, input wire a, input wire b, input wire z,
                   output reg signed [31:0] position, output reg [15:0] index);
    reg [3:0] line_a = 0, line_b = 0, line_z = 0;
    reg now_a = 0, now_b = 0, now_z = 0, old_a = 0, old_b = 0, old_z = 0, ready = 0;
    reg [3:0] settle = 0;
    always @(posedge clk) begin
        line_a <= {line_a[2:0], a}; line_b <= {line_b[2:0], b}; line_z <= {line_z[2:0], z};
        if (&line_a) now_a <= 1; else if (~|line_a) now_a <= 0;
        if (&line_b) now_b <= 1; else if (~|line_b) now_b <= 0;
        if (&line_z) now_z <= 1; else if (~|line_z) now_z <= 0;
        old_a <= now_a; old_b <= now_b; old_z <= now_z;
        if (rst) begin position <= 0; index <= 0; settle <= 0; ready <= 0; end
        else if (!ready) begin settle <= settle + 1; ready <= &settle; end     // the levels at power-up are no movement
        else begin
            if ((now_a ^ old_a) != (now_b ^ old_b))                            // exactly one of them: A leads B forwards
                position <= (now_a ^ old_b) ? position + 1 : position - 1;
            if (now_z && !old_z) index <= position[15:0];
        end
    end
    initial begin position = 0; index = 0; end
endmodule
`default_nettype wire
