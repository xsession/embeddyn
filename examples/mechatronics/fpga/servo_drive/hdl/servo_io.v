// Two-axis servo I/O: the top for the device. Only the clock generator is in here, so that everything else (servo_core)
// can also run from its HDL in a simulator that has no PLL.
`default_nettype none
module servo_io (
    input  wire CLK, input wire RST_N,
    input  wire SPI_SCLK, input wire SPI_MOSI, input wire SPI_CS_N, output wire SPI_MISO,
    output wire TICK, output wire FAULT_N, input wire WD0, input wire WD1, input wire ESTOP_N,
    input  wire ENC1_A, input wire ENC1_B, input wire ENC1_Z, input wire ENC2_A, input wire ENC2_B, input wire ENC2_Z,
    output wire M1_AH, output wire M1_AL, output wire M1_BH, output wire M1_BL,
    output wire M2_AH, output wire M2_AL, output wire M2_BH, output wire M2_BL,
    input  wire DIN0, input wire DIN1, input wire DIN2, input wire DIN3,
    output wire LED0, output wire LED1, output wire LED2, output wire LED3
);
    wire feedback, raw, clk, locked;
    // 100 MHz x 8 = 800 MHz, / 10 = 80 MHz
    PLLE2_BASE #(.CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT(8), .DIVCLK_DIVIDE(1), .CLKOUT0_DIVIDE(10)) pll (
        .CLKIN1(CLK), .CLKFBIN(feedback), .CLKFBOUT(feedback), .CLKOUT0(raw), .LOCKED(locked), .RST(1'b0), .PWRDWN(1'b0));
    BUFG buffer (.I(raw), .O(clk));

    servo_core core (.clk(clk), .RST_N(RST_N & locked),
        .SPI_SCLK(SPI_SCLK), .SPI_MOSI(SPI_MOSI), .SPI_CS_N(SPI_CS_N), .SPI_MISO(SPI_MISO),
        .TICK(TICK), .FAULT_N(FAULT_N), .WD0(WD0), .WD1(WD1), .ESTOP_N(ESTOP_N),
        .ENC1_A(ENC1_A), .ENC1_B(ENC1_B), .ENC1_Z(ENC1_Z), .ENC2_A(ENC2_A), .ENC2_B(ENC2_B), .ENC2_Z(ENC2_Z),
        .M1_AH(M1_AH), .M1_AL(M1_AL), .M1_BH(M1_BH), .M1_BL(M1_BL), .M2_AH(M2_AH), .M2_AL(M2_AL), .M2_BH(M2_BH), .M2_BL(M2_BL),
        .DIN0(DIN0), .DIN1(DIN1), .DIN2(DIN2), .DIN3(DIN3), .LED0(LED0), .LED1(LED1), .LED2(LED2), .LED3(LED3));
endmodule
`default_nettype wire
