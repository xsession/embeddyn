// 1024 x 32, one write and one registered read port: a block RAM.
module trace_ram (input wire clk, input wire write, input wire [9:0] write_address, input wire [31:0] data,
                  input wire [9:0] read_address, output reg [31:0] q);
    (* ram_style = "block" *) reg [31:0] memory [0:1023];
    integer i;
    initial begin q = 0; for (i = 0; i < 1024; i = i + 1) memory[i] = 0; end
    always @(posedge clk) begin
        if (write) memory[write_address] <= data;
        q <= memory[read_address];
    end
endmodule
