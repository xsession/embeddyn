// Two-axis servo I/O without its clock generator: clk is 80 MHz.
//
// Every 50 us TICK rises. The microcontroller answers with one SPI transfer of 16 words (mode 1, MSB first): it gets the
// positions, inputs and faults as they were when chip select fell, and gives the bridge voltages of the next period.
//
//   word  from the microcontroller                         from the FPGA
//    0    A55A                                             5AA5
//    1    sequence number                                  sequence number of the last good transfer
//    2    5C in 15:8; 3 trace, 2 clear faults, 1:0 enable  faults 7:0, enabled 9:8, trace full 10, ESTOP_N 11
//    3    axis 1 voltage, signed, 7FFF = full              TICKs since reset
//    4    axis 2 voltage                                   4, 5: axis 1 position
//    5    scale of both voltages, 7FFF = 1                 6, 7: axis 2 position
//    6    trace address                                    8, 9: position at the last index pulse, axis 1 and 2 (low word)
//    7    outputs (LED3)                                  10: inputs, 11: transfers with a wrong checksum
//   8-14  0                                               12, 13: the trace entry asked for before, 14: version
//   15    checksum of 0-14 (CRC-16, 1021, start FFFF)     the same
`default_nettype none
module servo_core #(parameter DEAD_TIME = 40, parameter WATCHDOG = 160000) (
    input  wire clk, input wire RST_N,
    input  wire SPI_SCLK, input wire SPI_MOSI, input wire SPI_CS_N, output wire SPI_MISO,
    output wire TICK, output wire FAULT_N, input wire WD0, input wire WD1, input wire ESTOP_N,
    input  wire ENC1_A, input wire ENC1_B, input wire ENC1_Z, input wire ENC2_A, input wire ENC2_B, input wire ENC2_Z,
    output wire M1_AH, output wire M1_AL, output wire M1_BH, output wire M1_BL,
    output wire M2_AH, output wire M2_AL, output wire M2_BH, output wire M2_BL,
    input  wire DIN0, input wire DIN1, input wire DIN2, input wire DIN3,
    output wire LED0, output wire LED1, output wire LED2, output wire LED3
);
    localparam HALF_PERIOD = 2000;
    localparam VERSION = 16'h0100;

    reg [2:0] reset_line = 0;
    always @(posedge clk) reset_line <= {reset_line[1:0], RST_N};
    wire rst = !reset_line[2];

    // ---- the PWM counter: up and down once in 50 us; TICK is high in the first eighth of the period
    reg [11:0] count = 0;
    reg down = 0;
    reg period = 0;
    reg [15:0] ticks = 0;
    reg tick = 0;
    always @(posedge clk) begin
        period <= 0;
        if (rst) begin count <= 0; down <= 0; ticks <= 0; tick <= 0; end
        else if (!down) begin
            if (count == HALF_PERIOD - 1) down <= 1; else count <= count + 1;
        end else if (count == 0) begin
            down <= 0; period <= 1; ticks <= ticks + 1;
        end else count <= count - 1;
        if (!rst) tick <= !down && count < HALF_PERIOD / 4;
    end
    assign TICK = tick;

    // ---- encoders
    wire [31:0] position1, position2;
    wire [15:0] index1, index2;
    quadrature encoder1 (.clk(clk), .rst(rst), .a(ENC1_A), .b(ENC1_B), .z(ENC1_Z), .position(position1), .index(index1));
    quadrature encoder2 (.clk(clk), .rst(rst), .a(ENC2_A), .b(ENC2_B), .z(ENC2_Z), .position(position2), .index(index2));

    // ---- SPI
    wire frame_start, word_valid, frame_good, frame_bad;
    wire [3:0] word_index, answer_index;
    wire [15:0] word;
    reg [15:0] answer;
    spi_frame spi (.clk(clk), .rst(rst), .sclk(SPI_SCLK), .mosi(SPI_MOSI), .cs_n(SPI_CS_N), .miso(SPI_MISO),
        .start(frame_start), .word_valid(word_valid), .word_index(word_index), .word(word),
        .answer_index(answer_index), .answer(answer), .good(frame_good), .bad(frame_bad));

    // Words wait in `next_*` and count only when the whole transfer was right.
    reg [15:0] next_serial, next_control, next_voltage1, next_voltage2, next_scale, next_address, next_outputs;
    reg [15:0] serial = 0, voltage1 = 0, voltage2 = 0, scale = 0, bad_frames = 0, trace_address = 0;
    reg [1:0] request = 0;
    reg trace_run = 0, clear = 0, led = 0;
    wire good = frame_good && next_control[15:8] == 8'h5C;
    always @(posedge clk) begin
        clear <= 0;
        if (word_valid) case (word_index)
            1: next_serial <= word;
            2: next_control <= word;
            3: next_voltage1 <= word;
            4: next_voltage2 <= word;
            5: next_scale <= word;
            6: next_address <= word;
            7: next_outputs <= word;
        endcase
        if (rst) begin
            serial <= 0; voltage1 <= 0; voltage2 <= 0; scale <= 0; request <= 0; trace_run <= 0; bad_frames <= 0; led <= 0;
        end else if (good) begin
            serial <= next_serial; voltage1 <= next_voltage1; voltage2 <= next_voltage2; scale <= next_scale;
            request <= next_control[1:0]; clear <= next_control[2]; trace_run <= next_control[3];
            trace_address <= next_address; led <= next_outputs[0];
        end else if (frame_bad || frame_good) bad_frames <= bad_frames + 1;
    end

    // ---- faults
    wire [7:0] faults;
    wire [1:0] enabled;
    wire estop_n;
    supervisor #(.LIMIT(WATCHDOG)) guard (.clk(clk), .rst(rst), .wd0(WD0), .wd1(WD1), .estop_n(ESTOP_N), .good(good),
        .clear(clear), .request(request), .faults(faults), .enabled(enabled), .estop_level(estop_n));
    assign FAULT_N = faults == 0;

    // ---- power stages
    bridge_pwm #(.DEAD_TIME(DEAD_TIME)) bridge1 (.clk(clk), .rst(rst), .count(count), .period(period),
        .voltage(voltage1), .scale(scale), .enable(enabled[0]), .ah(M1_AH), .al(M1_AL), .bh(M1_BH), .bl(M1_BL));
    bridge_pwm #(.DEAD_TIME(DEAD_TIME)) bridge2 (.clk(clk), .rst(rst), .count(count), .period(period),
        .voltage(voltage2), .scale(scale), .enable(enabled[1]), .ah(M2_AH), .al(M2_AL), .bh(M2_BH), .bl(M2_BL));

    // ---- a trace of position and voltage of axis 1, one entry a period, 1024 deep
    reg [9:0] trace_fill = 0;
    reg trace_full = 0;
    wire trace_write = period && trace_run && !trace_full;
    always @(posedge clk) begin
        if (rst || !trace_run) begin trace_fill <= 0; if (rst || next_control[2]) trace_full <= 0; end
        else if (trace_write) begin trace_fill <= trace_fill + 1; if (&trace_fill) trace_full <= 1; end
    end
    wire [31:0] trace_data;
    trace_ram trace (.clk(clk), .write(trace_write), .write_address(trace_fill), .data({position1[15:0], voltage1}),
        .read_address(trace_address[9:0]), .q(trace_data));

    // ---- what the microcontroller reads, taken all at once when chip select falls
    reg [3:0] din_meta = 0, din = 0;
    reg [15:0] shot_status, shot_ticks, shot_index1, shot_index2;
    reg [31:0] shot1, shot2;
    always @(posedge clk) begin
        din_meta <= {DIN3, DIN2, DIN1, DIN0};
        din <= din_meta;
        if (frame_start) begin
            shot_status <= {4'd0, estop_n, trace_full, enabled, faults};
            shot_ticks <= ticks; shot1 <= position1; shot2 <= position2; shot_index1 <= index1; shot_index2 <= index2;
        end
    end
    always @(posedge clk) case (answer_index)
        0: answer <= 16'h5AA5;
        1: answer <= serial;
        2: answer <= shot_status;
        3: answer <= shot_ticks;
        4: answer <= shot1[31:16];
        5: answer <= shot1[15:0];
        6: answer <= shot2[31:16];
        7: answer <= shot2[15:0];
        8: answer <= shot_index1;
        9: answer <= shot_index2;
        10: answer <= {12'd0, din};
        11: answer <= bad_frames;
        12: answer <= trace_data[31:16];
        13: answer <= trace_data[15:0];
        14: answer <= VERSION;
        default: answer <= 0;
    endcase

    assign {LED3, LED2, LED1, LED0} = {led, faults != 0, |enabled, ticks[13]};
endmodule
`default_nettype wire
