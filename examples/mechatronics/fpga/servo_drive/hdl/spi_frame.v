// SPI slave, mode 1, transfers of 16 words of 16 bits with a CRC-16 in the last word of both directions.
// The bus is sampled with clk: SCLK may be up to clk / 8 (MISO follows a rising edge after 3 to 4 clocks).
`default_nettype none
module spi_frame (
    input  wire clk, input wire rst, input wire sclk, input wire mosi, input wire cs_n, output reg miso,
    output reg start,                                   // chip select fell
    output reg word_valid, output reg [3:0] word_index, output reg [15:0] word,
    output wire [3:0] answer_index, input wire [15:0] answer,   // two clocks from the index to its word
    output reg good, output reg bad                     // chip select rose after a right or a wrong transfer
);
    function [15:0] crc_step(input [15:0] crc, input data);
        crc_step = {crc[14:0], 1'b0} ^ ((crc[15] ^ data) ? 16'h1021 : 16'h0000);
    endfunction

    reg [2:0] sclk_line = 0, cs_line = 3'b111;
    reg [1:0] mosi_line = 0;
    always @(posedge clk) begin
        sclk_line <= {sclk_line[1:0], sclk};
        cs_line <= {cs_line[1:0], cs_n};
        mosi_line <= {mosi_line[0], mosi};
    end
    wire rise = sclk_line[2:1] == 2'b01, fall = sclk_line[2:1] == 2'b10, active = !cs_line[1];

    reg [8:0] sent = 0, received = 0;                   // bits, 256 in a transfer
    reg [15:0] shift_in = 0, shift_out = 0, crc_in = 16'hFFFF, crc_out = 16'hFFFF;
    assign answer_index = sent[7:4];
    wire next_out = sent[3:0] == 0 ? (sent[7:4] == 15 ? crc_out[15] : answer[15]) : shift_out[15];

    always @(posedge clk) begin
        start <= 0; word_valid <= 0; good <= 0; bad <= 0;
        if (rst) begin sent <= 0; received <= 0; miso <= 0; end
        else if (cs_line[2:1] == 2'b10) begin
            start <= 1; sent <= 0; received <= 0; crc_in <= 16'hFFFF; crc_out <= 16'hFFFF; miso <= 0;
        end else if (cs_line[2:1] == 2'b01) begin
            good <= received == 256 && crc_in == 0;     // the CRC over data and its own CRC is 0
            bad <= received != 256 || crc_in != 0;
        end else if (active) begin
            if (rise && !sent[8]) begin
                miso <= next_out;
                shift_out <= sent[3:0] == 0 ? {(sent[7:4] == 15 ? crc_out[14:0] : answer[14:0]), 1'b0} : {shift_out[14:0], 1'b0};
                if (sent[7:4] != 15) crc_out <= crc_step(crc_out, next_out);
                sent <= sent + 1;
            end
            if (fall && !received[8]) begin
                shift_in <= {shift_in[14:0], mosi_line[1]};
                crc_in <= crc_step(crc_in, mosi_line[1]);
                received <= received + 1;
                if (&received[3:0]) begin
                    word_valid <= 1; word_index <= received[7:4]; word <= {shift_in[14:0], mosi_line[1]};
                end
            end
        end
    end
endmodule
`default_nettype wire
