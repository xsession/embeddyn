// Self-checking bench: iverilog -g2012 -o tb spi_bridge.v spi_bridge_tb.v && vvp tb
`timescale 1ns/1ps
module spi_bridge_tb;
    reg clk = 0, rst_n = 0, sclk = 0, mosi = 0, cs_n = 1;
    reg [3:0] btn = 0;
    wire miso, irq;
    wire [7:0] led;
    integer errors = 0;
    spi_bridge dut(.clk(clk), .rst_n(rst_n), .spi_sclk(sclk), .spi_mosi(mosi), .spi_cs_n(cs_n),
                   .spi_miso(miso), .btn(btn), .led(led), .irq(irq));
    always #41.667 clk = ~clk;                           // 12 MHz

    task frame(input [15:0] out, output [15:0] in);
        integer i;
        begin
            cs_n = 0; #500;
            for (i = 15; i >= 0; i = i - 1) begin
                mosi = out[i]; #500;
                in[i] = miso; sclk = 1; #500;
                sclk = 0;
            end
            #500; cs_n = 1; #500;
        end
    endtask
    task expect_read(input [6:0] address, input [7:0] wanted);
        reg [15:0] in;
        begin
            frame({1'b0, address, 8'h00}, in);
            if (in !== {8'hA6, wanted}) begin
                errors = errors + 1;
                $display("FAIL read %02x: got %04x, wanted a6%02x", address, in, wanted);
            end
        end
    endtask
    reg [15:0] ignored;
    initial begin
        #105 rst_n = 1; #200;
        expect_read(7'h00, 8'hA6);
        expect_read(7'h01, 8'h10);
        expect_read(7'h02, 8'h00);
        frame(16'h8255, ignored);                        // LED = 0x55
        if (led !== 8'h55) begin errors = errors + 1; $display("FAIL led %02x", led); end
        expect_read(7'h02, 8'h55);
        frame(16'h84C3, ignored);
        expect_read(7'h04, 8'hC3);
        expect_read(7'h05, 8'h07);                       // seven frames before this one
        if (irq !== 1'b0) begin errors = errors + 1; $display("FAIL irq early"); end
        btn = 4'b0101; #500;
        if (irq !== 1'b1) begin errors = errors + 1; $display("FAIL irq not raised"); end
        expect_read(7'h03, 8'h05);
        if (irq !== 1'b0) begin errors = errors + 1; $display("FAIL irq not cleared"); end
        frame(16'h8000, ignored);                        // a write to a read-only register changes nothing
        expect_read(7'h00, 8'hA6);
        if (errors == 0) $display("PASS");
        $finish;
    end
endmodule
