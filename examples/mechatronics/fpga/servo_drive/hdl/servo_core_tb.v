// iverilog -g2012 -o tb hdl/servo_core_tb.v hdl/{servo_core,spi_frame,quadrature,bridge_pwm,supervisor,trace_ram}.v && ./tb
`timescale 1ns/1ps
module tb;
    reg clk = 0, rst_n = 0, sclk = 0, mosi = 0, cs_n = 1, wd = 0, wd_run = 1, estop_n = 1, a = 0, b = 0, z = 0;
    reg [3:0] din = 4'b1010;
    wire miso, tick, fault_n, ah, al, bh, bl;
    wire [3:0] m2, led;
    integer errors = 0, i, k, n;
    reg [15:0] tx [0:15], rx [0:15], crc;
    always #6.25 clk = ~clk;
    always #100000 if (wd_run) wd = ~wd;
    servo_core dut (clk, rst_n, sclk, mosi, cs_n, miso, tick, fault_n, wd, wd, estop_n, a, b, z, b, a, z, ah, al, bh, bl,
        m2[0], m2[1], m2[2], m2[3], din[0], din[1], din[2], din[3], led[0], led[1], led[2], led[3]);

    always @(posedge clk) if (ah && al || bh && bl) begin errors = errors + 1; $display("shoot-through at %t", $time); end

    function [15:0] step(input [15:0] c, input d); step = {c[14:0], 1'b0} ^ ((c[15] ^ d) ? 16'h1021 : 16'h0); endfunction
    task transfer(input [15:0] spoil);
        begin
            crc = 16'hFFFF;
            for (i = 0; i < 15; i = i + 1) for (k = 15; k >= 0; k = k - 1) crc = step(crc, tx[i][k]);
            tx[15] = crc ^ spoil;
            cs_n = 0; #200;
            for (i = 0; i < 16; i = i + 1) for (k = 15; k >= 0; k = k - 1) begin
                sclk = 1; mosi = tx[i][k]; #53.333; sclk = 0; rx[i][k] = miso; #53.333;
            end
            #200 cs_n = 1; #300;
            crc = 16'hFFFF;
            for (i = 0; i < 16; i = i + 1) for (k = 15; k >= 0; k = k - 1) crc = step(crc, rx[i][k]);
            check(crc, 0, "checksum of the answer"); check(rx[0], 16'h5AA5, "first word");
        end
    endtask
    task check(input [31:0] got, input [31:0] want, input [8*28:1] what);
        if (got !== want) begin errors = errors + 1; $display("%0s: %h, not %h", what, got, want); end
    endtask
    task move(input integer counts);
        for (k = 0; k < (counts < 0 ? -counts : counts); k = k + 1) begin
            if ((a ^ b) ^ (counts < 0)) b = ~b; else a = ~a;
            #1000;
        end
    endtask
    integer high, total;
    always @(posedge clk) begin total = total + 1; if (ah) high = high + 1; end

    initial begin
        for (i = 0; i < 16; i = i + 1) tx[i] = 0;
        tx[0] = 16'hA55A;
        #1000 rst_n = 1; #1000;
        tx[1] = 7; tx[2] = 16'h5C09; tx[3] = 16'h4000; tx[4] = 16'hE000; tx[5] = 16'h7FFF;
        transfer(0);
        move(37); move(-5);
        z = 1; #1000 z = 0;
        #100000 transfer(0);
        check(rx[1], 7, "sequence"); check({rx[4], rx[5]}, 32, "position 1"); check({rx[6], rx[7]}, -32, "position 2");
        check(rx[8], 32, "index 1"); check(rx[10], 10, "inputs"); check(rx[2], 16'h0900, "status"); check(rx[14], 16'h0100, "version");
        @(posedge tick) high = 0; total = 0; repeat (4) @(posedge tick);
        // half the voltage: leg A high for 3/4 of the time less the dead time
        check((high * 1000 / total + 5) / 10, 74, "duty");
        tx[1] = 8; transfer(16'h0001); transfer(0);
        check(rx[11], 1, "bad transfers counted"); check(rx[1], 7, "sequence kept");
        tx[6] = 2; transfer(0); transfer(0);
        check(rx[13], 16'h4000, "trace: voltage"); check(rx[12], 32, "trace: position");
        estop_n = 0; #1000 check({fault_n, ah, al, bh, bl}, 0, "emergency stop");
        estop_n = 1; #1000 transfer(0); check(rx[2] & 16'hFF, 8, "fault stays");
        tx[2] = 16'h5C05; transfer(0); tx[2] = 16'h5C01; transfer(0); check(rx[2], 16'h0900, "fault cleared");
        wd_run = 0; for (n = 0; n < 25; n = n + 1) begin #80000 transfer(0); end
        check(rx[2] & 16'h3FF, 3, "watchdogs");
        if (errors == 0) $display("PASS"); else $display("FAIL: %0d errors", errors);
        $finish;
    end
endmodule
