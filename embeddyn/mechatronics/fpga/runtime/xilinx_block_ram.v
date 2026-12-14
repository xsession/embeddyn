// Block RAM of the 7-series (RAMB18E1, RAMB36E1) for the netlist model: Yosys' own cell library has only their ports and
// timing. Written from the description in Xilinx UG473. Collisions between two clocks, the cascade of two RAMB36E1 to 64K x 1
// and error correction are not modelled.
/* verilator lint_off WIDTH */
/* verilator lint_off MULTIDRIVEN */
/* verilator lint_off UNUSED */
/* verilator lint_off PINMISSING */

// D data bits per port; a width over D + D/8 (36 or 72) is the simple dual port mode: port A reads and port B writes with the
// data pins of both.
module embeddyn_block_ram #(
    parameter integer BITS = 14, D = 16, RA = 0, WA = 0, RB = 0, WB = 0, MODE_A = 0, MODE_B = 0, REG_A = 0, REG_B = 0,
    parameter [2*(D+D/8)-1:0] FIRST_A = 0, FIRST_B = 0, RESET_A = 0, RESET_B = 0,
    parameter [(1<<BITS)-1:0] CONTENT = 0, parameter [(1<<(BITS-3))-1:0] PARITY = 0
) (
    input clka, clkb, ena, enb, cea, ceb, rsta, rstb, rra, rrb, input [BITS-1:0] aa, ab,
    input [D-1:0] da, db, input [D/8-1:0] pa, pb, input [D/8-1:0] wa, input [D/4-1:0] wb,
    output [D-1:0] qa, qb, output [D/8-1:0] qpa, qpb);
    localparam integer BYTES = 1 << (BITS - 3), W = D + D / 8;
    localparam SDP_READ = RA > W, SDP_WRITE = WB > W;
    reg [7:0] mem [0:BYTES-1];
    reg par [0:BYTES-1];
    integer k;
    initial for (k = 0; k < BYTES; k = k + 1) begin mem[k] = CONTENT[8*k +: 8]; par[k] = PARITY[k]; end

    // data bits of a port width: 1, 2, 4, 8, 16, 32, 64
    function integer bits_of(input integer width);
        bits_of = width >= 9 ? width / 9 * 8 : width;
    endfunction
    localparam integer DRA = bits_of(RA), DWA = bits_of(WA), DRB = bits_of(RB), DWB = bits_of(WB);

    reg [2*D-1:0] la, lb, oa, ob;
    reg [D/4-1:0] lpa, lpb, opa, opb;
    initial begin
        la = FIRST_A[D-1:0]; lpa = FIRST_A[D +: D/8]; lb = FIRST_B[D-1:0]; lpb = FIRST_B[D +: D/8];
        oa = la; opa = lpa; ob = lb; opb = lpb;
        if (SDP_READ) begin la[D +: D] = FIRST_B[D-1:0]; lpa[D/8 +: D/8] = FIRST_B[D +: D/8]; oa = la; opa = lpa; end
    end

    wire [2*D-1:0] data_b = SDP_WRITE ? {db, da} : db;
    wire [D/4-1:0] parity_b = SDP_WRITE ? {pb, pa} : pb;
    reg [2*D-1:0] next_a, next_b;
    reg [D/4-1:0] next_pa, next_pb;
    wire writing_a = ena && WA != 0 && !SDP_READ && |wa, writing_b = enb && WB != 0 && |wb;

    // What port A reads: the old word, or with "write first" the bits it writes over it.
    task read_a;
        integer i;
        reg [BITS-4:0] at;
        begin
            next_a = 0; next_pa = 0;
            if (DRA < 8) begin
                at = aa[BITS-1:3];
                for (i = 0; i < DRA; i = i + 1) next_a[i] = mem[at][(aa[2:0] & ~(DRA - 1)) + i];
            end else for (i = 0; i < DRA / 8; i = i + 1) begin
                at = (aa[BITS-1:3] & ~(DRA / 8 - 1)) + i;
                next_a[8*i +: 8] = mem[at]; next_pa[i] = par[at];
            end
            if (writing_a && MODE_A == 0 && DRA == DWA) begin
                if (DRA < 8) next_a[7:0] = da[7:0] & ((1 << DRA) - 1);
                else for (i = 0; i < DRA / 8; i = i + 1)
                    if (wa[i]) begin next_a[8*i +: 8] = da[8*i +: 8]; next_pa[i] = pa[i]; end
            end
        end
    endtask
    task write_a;
        integer i;
        if (DWA < 8) begin
            for (i = 0; i < DWA; i = i + 1) mem[aa[BITS-1:3]][(aa[2:0] & ~(DWA - 1)) + i] <= da[i];
        end else for (i = 0; i < DWA / 8; i = i + 1)
            if (wa[i]) begin
                mem[(aa[BITS-1:3] & ~(DWA / 8 - 1)) + i] <= da[8*i +: 8];
                par[(aa[BITS-1:3] & ~(DWA / 8 - 1)) + i] <= pa[i];
            end
    endtask
    // What port B reads: the old word, or with "write first" the bits it writes over it.
    task read_b;
        integer i;
        reg [BITS-4:0] at;
        begin
            next_b = 0; next_pb = 0;
            if (DRB < 8) begin
                at = ab[BITS-1:3];
                for (i = 0; i < DRB; i = i + 1) next_b[i] = mem[at][(ab[2:0] & ~(DRB - 1)) + i];
            end else for (i = 0; i < DRB / 8; i = i + 1) begin
                at = (ab[BITS-1:3] & ~(DRB / 8 - 1)) + i;
                next_b[8*i +: 8] = mem[at]; next_pb[i] = par[at];
            end
            if (writing_b && MODE_B == 0 && DRB == DWB) begin
                if (DRB < 8) next_b[7:0] = data_b[7:0] & ((1 << DRB) - 1);
                else for (i = 0; i < DRB / 8; i = i + 1)
                    if (wb[i]) begin next_b[8*i +: 8] = data_b[8*i +: 8]; next_pb[i] = parity_b[i]; end
            end
        end
    endtask
    task write_b;
        integer i;
        if (DWB < 8) begin
            for (i = 0; i < DWB; i = i + 1) mem[ab[BITS-1:3]][(ab[2:0] & ~(DWB - 1)) + i] <= data_b[i];
        end else for (i = 0; i < DWB / 8; i = i + 1)
            if (wb[i]) begin
                mem[(ab[BITS-1:3] & ~(DWB / 8 - 1)) + i] <= data_b[8*i +: 8];
                par[(ab[BITS-1:3] & ~(DWB / 8 - 1)) + i] <= parity_b[i];
            end
    endtask

    always @(posedge clka) begin
        if (ena && RA != 0) begin
            read_a;
            if (rsta) begin
                la[D-1:0] <= RESET_A[D-1:0]; lpa[D/8-1:0] <= RESET_A[D +: D/8];
                if (SDP_READ) begin la[D +: D] <= RESET_B[D-1:0]; lpa[D/8 +: D/8] <= RESET_B[D +: D/8]; end
            end else if (!(writing_a && MODE_A == 2)) begin la <= next_a; lpa <= next_pa; end
        end
        if (writing_a) write_a;
        if (rra) begin
            oa[D-1:0] <= RESET_A[D-1:0]; opa[D/8-1:0] <= RESET_A[D +: D/8];
            if (SDP_READ) begin oa[D +: D] <= RESET_B[D-1:0]; opa[D/8 +: D/8] <= RESET_B[D +: D/8]; end
        end else if (cea) begin oa <= la; opa <= lpa; end
    end

    always @(posedge clkb) begin
        if (enb && RB != 0 && !SDP_READ) begin
            read_b;
            if (rstb) begin lb <= RESET_B[D-1:0]; lpb <= RESET_B[D +: D/8]; end
            else if (!(writing_b && MODE_B == 2)) begin lb <= next_b; lpb <= next_pb; end
        end
        if (writing_b) write_b;
        if (rrb) begin ob <= RESET_B[D-1:0]; opb <= RESET_B[D +: D/8]; end
        else if (ceb) begin ob <= lb; opb <= lpb; end
    end

    wire [2*D-1:0] seen_a = REG_A != 0 ? oa : la;
    wire [D/4-1:0] seen_pa = REG_A != 0 ? opa : lpa;
    assign qa = seen_a[D-1:0], qpa = seen_pa[D/8-1:0];
    assign qb = SDP_READ ? seen_a[D +: D] : REG_B != 0 ? ob[D-1:0] : lb[D-1:0];
    assign qpb = SDP_READ ? seen_pa[D/8 +: D/8] : REG_B != 0 ? opb[D/8-1:0] : lpb[D/8-1:0];
endmodule

(* keep_hierarchy *)
module RAMB18E1(
    input CLKARDCLK, CLKBWRCLK, ENARDEN, ENBWREN, REGCEAREGCE, REGCEB, RSTRAMARSTRAM, RSTRAMB, RSTREGARSTREG, RSTREGB,
    input [13:0] ADDRARDADDR, ADDRBWRADDR, input [15:0] DIADI, DIBDI, input [1:0] DIPADIP, DIPBDIP,
    input [1:0] WEA, input [3:0] WEBWE,
    output [15:0] DOADO, DOBDO, output [1:0] DOPADOP, DOPBDOP);
    parameter integer DOA_REG = 0, DOB_REG = 0;
    parameter [17:0] INIT_A = 0, INIT_B = 0, SRVAL_A = 0, SRVAL_B = 0;
    parameter RAM_MODE = "TDP", RDADDR_COLLISION_HWCONFIG = "DELAYED_WRITE", SIM_COLLISION_CHECK = "ALL", SIM_DEVICE = "7SERIES";
    parameter RSTREG_PRIORITY_A = "RSTREG", RSTREG_PRIORITY_B = "RSTREG", WRITE_MODE_A = "WRITE_FIRST", WRITE_MODE_B = "WRITE_FIRST";
    parameter INIT_FILE = "NONE";
    parameter integer READ_WIDTH_A = 0, READ_WIDTH_B = 0, WRITE_WIDTH_A = 0, WRITE_WIDTH_B = 0;
    parameter IS_CLKARDCLK_INVERTED = 0, IS_CLKBWRCLK_INVERTED = 0, IS_ENARDEN_INVERTED = 0, IS_ENBWREN_INVERTED = 0;
    parameter IS_RSTRAMARSTRAM_INVERTED = 0, IS_RSTRAMB_INVERTED = 0, IS_RSTREGARSTREG_INVERTED = 0, IS_RSTREGB_INVERTED = 0;
    parameter [255:0] INIT_00 = 256'h0;
    parameter [255:0] INIT_01 = 256'h0;
    parameter [255:0] INIT_02 = 256'h0;
    parameter [255:0] INIT_03 = 256'h0;
    parameter [255:0] INIT_04 = 256'h0;
    parameter [255:0] INIT_05 = 256'h0;
    parameter [255:0] INIT_06 = 256'h0;
    parameter [255:0] INIT_07 = 256'h0;
    parameter [255:0] INIT_08 = 256'h0;
    parameter [255:0] INIT_09 = 256'h0;
    parameter [255:0] INIT_0A = 256'h0;
    parameter [255:0] INIT_0B = 256'h0;
    parameter [255:0] INIT_0C = 256'h0;
    parameter [255:0] INIT_0D = 256'h0;
    parameter [255:0] INIT_0E = 256'h0;
    parameter [255:0] INIT_0F = 256'h0;
    parameter [255:0] INIT_10 = 256'h0;
    parameter [255:0] INIT_11 = 256'h0;
    parameter [255:0] INIT_12 = 256'h0;
    parameter [255:0] INIT_13 = 256'h0;
    parameter [255:0] INIT_14 = 256'h0;
    parameter [255:0] INIT_15 = 256'h0;
    parameter [255:0] INIT_16 = 256'h0;
    parameter [255:0] INIT_17 = 256'h0;
    parameter [255:0] INIT_18 = 256'h0;
    parameter [255:0] INIT_19 = 256'h0;
    parameter [255:0] INIT_1A = 256'h0;
    parameter [255:0] INIT_1B = 256'h0;
    parameter [255:0] INIT_1C = 256'h0;
    parameter [255:0] INIT_1D = 256'h0;
    parameter [255:0] INIT_1E = 256'h0;
    parameter [255:0] INIT_1F = 256'h0;
    parameter [255:0] INIT_20 = 256'h0;
    parameter [255:0] INIT_21 = 256'h0;
    parameter [255:0] INIT_22 = 256'h0;
    parameter [255:0] INIT_23 = 256'h0;
    parameter [255:0] INIT_24 = 256'h0;
    parameter [255:0] INIT_25 = 256'h0;
    parameter [255:0] INIT_26 = 256'h0;
    parameter [255:0] INIT_27 = 256'h0;
    parameter [255:0] INIT_28 = 256'h0;
    parameter [255:0] INIT_29 = 256'h0;
    parameter [255:0] INIT_2A = 256'h0;
    parameter [255:0] INIT_2B = 256'h0;
    parameter [255:0] INIT_2C = 256'h0;
    parameter [255:0] INIT_2D = 256'h0;
    parameter [255:0] INIT_2E = 256'h0;
    parameter [255:0] INIT_2F = 256'h0;
    parameter [255:0] INIT_30 = 256'h0;
    parameter [255:0] INIT_31 = 256'h0;
    parameter [255:0] INIT_32 = 256'h0;
    parameter [255:0] INIT_33 = 256'h0;
    parameter [255:0] INIT_34 = 256'h0;
    parameter [255:0] INIT_35 = 256'h0;
    parameter [255:0] INIT_36 = 256'h0;
    parameter [255:0] INIT_37 = 256'h0;
    parameter [255:0] INIT_38 = 256'h0;
    parameter [255:0] INIT_39 = 256'h0;
    parameter [255:0] INIT_3A = 256'h0;
    parameter [255:0] INIT_3B = 256'h0;
    parameter [255:0] INIT_3C = 256'h0;
    parameter [255:0] INIT_3D = 256'h0;
    parameter [255:0] INIT_3E = 256'h0;
    parameter [255:0] INIT_3F = 256'h0;
    parameter [255:0] INITP_00 = 256'h0;
    parameter [255:0] INITP_01 = 256'h0;
    parameter [255:0] INITP_02 = 256'h0;
    parameter [255:0] INITP_03 = 256'h0;
    parameter [255:0] INITP_04 = 256'h0;
    parameter [255:0] INITP_05 = 256'h0;
    parameter [255:0] INITP_06 = 256'h0;
    parameter [255:0] INITP_07 = 256'h0;
    embeddyn_block_ram #(.BITS(14), .D(16), .RA(READ_WIDTH_A), .WA(WRITE_WIDTH_A), .RB(READ_WIDTH_B), .WB(WRITE_WIDTH_B),
        .MODE_A(WRITE_MODE_A == "READ_FIRST" ? 1 : WRITE_MODE_A == "NO_CHANGE" ? 2 : 0),
        .MODE_B(WRITE_MODE_B == "READ_FIRST" ? 1 : WRITE_MODE_B == "NO_CHANGE" ? 2 : 0), .REG_A(DOA_REG), .REG_B(DOB_REG),
        .FIRST_A(INIT_A), .FIRST_B(INIT_B), .RESET_A(SRVAL_A), .RESET_B(SRVAL_B),
        .CONTENT({INIT_3F, INIT_3E, INIT_3D, INIT_3C, INIT_3B, INIT_3A, INIT_39, INIT_38, INIT_37, INIT_36, INIT_35, INIT_34, INIT_33, INIT_32, INIT_31, INIT_30, INIT_2F, INIT_2E, INIT_2D, INIT_2C, INIT_2B, INIT_2A, INIT_29, INIT_28, INIT_27, INIT_26, INIT_25, INIT_24, INIT_23, INIT_22, INIT_21, INIT_20, INIT_1F, INIT_1E, INIT_1D, INIT_1C, INIT_1B, INIT_1A, INIT_19, INIT_18, INIT_17, INIT_16, INIT_15, INIT_14, INIT_13, INIT_12, INIT_11, INIT_10, INIT_0F, INIT_0E, INIT_0D, INIT_0C, INIT_0B, INIT_0A, INIT_09, INIT_08, INIT_07, INIT_06, INIT_05, INIT_04, INIT_03, INIT_02, INIT_01, INIT_00}),
        .PARITY({INITP_07, INITP_06, INITP_05, INITP_04, INITP_03, INITP_02, INITP_01, INITP_00})) ram (
        .clka(CLKARDCLK ^ IS_CLKARDCLK_INVERTED[0]), .clkb(CLKBWRCLK ^ IS_CLKBWRCLK_INVERTED[0]),
        .ena(ENARDEN ^ IS_ENARDEN_INVERTED[0]), .enb(ENBWREN ^ IS_ENBWREN_INVERTED[0]), .cea(REGCEAREGCE), .ceb(REGCEB),
        .rsta(RSTRAMARSTRAM ^ IS_RSTRAMARSTRAM_INVERTED[0]), .rstb(RSTRAMB ^ IS_RSTRAMB_INVERTED[0]),
        .rra(RSTREGARSTREG ^ IS_RSTREGARSTREG_INVERTED[0]), .rrb(RSTREGB ^ IS_RSTREGB_INVERTED[0]),
        .aa(ADDRARDADDR[13:0]), .ab(ADDRBWRADDR[13:0]), .da(DIADI), .db(DIBDI), .pa(DIPADIP), .pb(DIPBDIP),
        .wa(WEA), .wb(WEBWE), .qa(DOADO), .qb(DOBDO), .qpa(DOPADOP), .qpb(DOPBDOP));
endmodule

(* keep_hierarchy *)
module RAMB36E1(
    input CLKARDCLK, CLKBWRCLK, ENARDEN, ENBWREN, REGCEAREGCE, REGCEB, RSTRAMARSTRAM, RSTRAMB, RSTREGARSTREG, RSTREGB,
    input [15:0] ADDRARDADDR, ADDRBWRADDR, input [31:0] DIADI, DIBDI, input [3:0] DIPADIP, DIPBDIP,
    input [3:0] WEA, input [7:0] WEBWE,
    output [31:0] DOADO, DOBDO, output [3:0] DOPADOP, DOPBDOP, input CASCADEINA, CASCADEINB, INJECTDBITERR, INJECTSBITERR,
    output CASCADEOUTA, CASCADEOUTB, DBITERR, SBITERR, output [7:0] ECCPARITY, output [8:0] RDADDRECC);
    parameter integer DOA_REG = 0, DOB_REG = 0;
    parameter [35:0] INIT_A = 0, INIT_B = 0, SRVAL_A = 0, SRVAL_B = 0;
    parameter RAM_MODE = "TDP", RDADDR_COLLISION_HWCONFIG = "DELAYED_WRITE", SIM_COLLISION_CHECK = "ALL", SIM_DEVICE = "7SERIES";
    parameter RSTREG_PRIORITY_A = "RSTREG", RSTREG_PRIORITY_B = "RSTREG", WRITE_MODE_A = "WRITE_FIRST", WRITE_MODE_B = "WRITE_FIRST";
    parameter INIT_FILE = "NONE";
    parameter integer READ_WIDTH_A = 0, READ_WIDTH_B = 0, WRITE_WIDTH_A = 0, WRITE_WIDTH_B = 0;
    parameter IS_CLKARDCLK_INVERTED = 0, IS_CLKBWRCLK_INVERTED = 0, IS_ENARDEN_INVERTED = 0, IS_ENBWREN_INVERTED = 0;
    parameter IS_RSTRAMARSTRAM_INVERTED = 0, IS_RSTRAMB_INVERTED = 0, IS_RSTREGARSTREG_INVERTED = 0, IS_RSTREGB_INVERTED = 0;
    parameter RAM_EXTENSION_A = "NONE", RAM_EXTENSION_B = "NONE", EN_ECC_READ = "FALSE", EN_ECC_WRITE = "FALSE";
    parameter [255:0] INIT_00 = 256'h0;
    parameter [255:0] INIT_01 = 256'h0;
    parameter [255:0] INIT_02 = 256'h0;
    parameter [255:0] INIT_03 = 256'h0;
    parameter [255:0] INIT_04 = 256'h0;
    parameter [255:0] INIT_05 = 256'h0;
    parameter [255:0] INIT_06 = 256'h0;
    parameter [255:0] INIT_07 = 256'h0;
    parameter [255:0] INIT_08 = 256'h0;
    parameter [255:0] INIT_09 = 256'h0;
    parameter [255:0] INIT_0A = 256'h0;
    parameter [255:0] INIT_0B = 256'h0;
    parameter [255:0] INIT_0C = 256'h0;
    parameter [255:0] INIT_0D = 256'h0;
    parameter [255:0] INIT_0E = 256'h0;
    parameter [255:0] INIT_0F = 256'h0;
    parameter [255:0] INIT_10 = 256'h0;
    parameter [255:0] INIT_11 = 256'h0;
    parameter [255:0] INIT_12 = 256'h0;
    parameter [255:0] INIT_13 = 256'h0;
    parameter [255:0] INIT_14 = 256'h0;
    parameter [255:0] INIT_15 = 256'h0;
    parameter [255:0] INIT_16 = 256'h0;
    parameter [255:0] INIT_17 = 256'h0;
    parameter [255:0] INIT_18 = 256'h0;
    parameter [255:0] INIT_19 = 256'h0;
    parameter [255:0] INIT_1A = 256'h0;
    parameter [255:0] INIT_1B = 256'h0;
    parameter [255:0] INIT_1C = 256'h0;
    parameter [255:0] INIT_1D = 256'h0;
    parameter [255:0] INIT_1E = 256'h0;
    parameter [255:0] INIT_1F = 256'h0;
    parameter [255:0] INIT_20 = 256'h0;
    parameter [255:0] INIT_21 = 256'h0;
    parameter [255:0] INIT_22 = 256'h0;
    parameter [255:0] INIT_23 = 256'h0;
    parameter [255:0] INIT_24 = 256'h0;
    parameter [255:0] INIT_25 = 256'h0;
    parameter [255:0] INIT_26 = 256'h0;
    parameter [255:0] INIT_27 = 256'h0;
    parameter [255:0] INIT_28 = 256'h0;
    parameter [255:0] INIT_29 = 256'h0;
    parameter [255:0] INIT_2A = 256'h0;
    parameter [255:0] INIT_2B = 256'h0;
    parameter [255:0] INIT_2C = 256'h0;
    parameter [255:0] INIT_2D = 256'h0;
    parameter [255:0] INIT_2E = 256'h0;
    parameter [255:0] INIT_2F = 256'h0;
    parameter [255:0] INIT_30 = 256'h0;
    parameter [255:0] INIT_31 = 256'h0;
    parameter [255:0] INIT_32 = 256'h0;
    parameter [255:0] INIT_33 = 256'h0;
    parameter [255:0] INIT_34 = 256'h0;
    parameter [255:0] INIT_35 = 256'h0;
    parameter [255:0] INIT_36 = 256'h0;
    parameter [255:0] INIT_37 = 256'h0;
    parameter [255:0] INIT_38 = 256'h0;
    parameter [255:0] INIT_39 = 256'h0;
    parameter [255:0] INIT_3A = 256'h0;
    parameter [255:0] INIT_3B = 256'h0;
    parameter [255:0] INIT_3C = 256'h0;
    parameter [255:0] INIT_3D = 256'h0;
    parameter [255:0] INIT_3E = 256'h0;
    parameter [255:0] INIT_3F = 256'h0;
    parameter [255:0] INIT_40 = 256'h0;
    parameter [255:0] INIT_41 = 256'h0;
    parameter [255:0] INIT_42 = 256'h0;
    parameter [255:0] INIT_43 = 256'h0;
    parameter [255:0] INIT_44 = 256'h0;
    parameter [255:0] INIT_45 = 256'h0;
    parameter [255:0] INIT_46 = 256'h0;
    parameter [255:0] INIT_47 = 256'h0;
    parameter [255:0] INIT_48 = 256'h0;
    parameter [255:0] INIT_49 = 256'h0;
    parameter [255:0] INIT_4A = 256'h0;
    parameter [255:0] INIT_4B = 256'h0;
    parameter [255:0] INIT_4C = 256'h0;
    parameter [255:0] INIT_4D = 256'h0;
    parameter [255:0] INIT_4E = 256'h0;
    parameter [255:0] INIT_4F = 256'h0;
    parameter [255:0] INIT_50 = 256'h0;
    parameter [255:0] INIT_51 = 256'h0;
    parameter [255:0] INIT_52 = 256'h0;
    parameter [255:0] INIT_53 = 256'h0;
    parameter [255:0] INIT_54 = 256'h0;
    parameter [255:0] INIT_55 = 256'h0;
    parameter [255:0] INIT_56 = 256'h0;
    parameter [255:0] INIT_57 = 256'h0;
    parameter [255:0] INIT_58 = 256'h0;
    parameter [255:0] INIT_59 = 256'h0;
    parameter [255:0] INIT_5A = 256'h0;
    parameter [255:0] INIT_5B = 256'h0;
    parameter [255:0] INIT_5C = 256'h0;
    parameter [255:0] INIT_5D = 256'h0;
    parameter [255:0] INIT_5E = 256'h0;
    parameter [255:0] INIT_5F = 256'h0;
    parameter [255:0] INIT_60 = 256'h0;
    parameter [255:0] INIT_61 = 256'h0;
    parameter [255:0] INIT_62 = 256'h0;
    parameter [255:0] INIT_63 = 256'h0;
    parameter [255:0] INIT_64 = 256'h0;
    parameter [255:0] INIT_65 = 256'h0;
    parameter [255:0] INIT_66 = 256'h0;
    parameter [255:0] INIT_67 = 256'h0;
    parameter [255:0] INIT_68 = 256'h0;
    parameter [255:0] INIT_69 = 256'h0;
    parameter [255:0] INIT_6A = 256'h0;
    parameter [255:0] INIT_6B = 256'h0;
    parameter [255:0] INIT_6C = 256'h0;
    parameter [255:0] INIT_6D = 256'h0;
    parameter [255:0] INIT_6E = 256'h0;
    parameter [255:0] INIT_6F = 256'h0;
    parameter [255:0] INIT_70 = 256'h0;
    parameter [255:0] INIT_71 = 256'h0;
    parameter [255:0] INIT_72 = 256'h0;
    parameter [255:0] INIT_73 = 256'h0;
    parameter [255:0] INIT_74 = 256'h0;
    parameter [255:0] INIT_75 = 256'h0;
    parameter [255:0] INIT_76 = 256'h0;
    parameter [255:0] INIT_77 = 256'h0;
    parameter [255:0] INIT_78 = 256'h0;
    parameter [255:0] INIT_79 = 256'h0;
    parameter [255:0] INIT_7A = 256'h0;
    parameter [255:0] INIT_7B = 256'h0;
    parameter [255:0] INIT_7C = 256'h0;
    parameter [255:0] INIT_7D = 256'h0;
    parameter [255:0] INIT_7E = 256'h0;
    parameter [255:0] INIT_7F = 256'h0;
    parameter [255:0] INITP_00 = 256'h0;
    parameter [255:0] INITP_01 = 256'h0;
    parameter [255:0] INITP_02 = 256'h0;
    parameter [255:0] INITP_03 = 256'h0;
    parameter [255:0] INITP_04 = 256'h0;
    parameter [255:0] INITP_05 = 256'h0;
    parameter [255:0] INITP_06 = 256'h0;
    parameter [255:0] INITP_07 = 256'h0;
    parameter [255:0] INITP_08 = 256'h0;
    parameter [255:0] INITP_09 = 256'h0;
    parameter [255:0] INITP_0A = 256'h0;
    parameter [255:0] INITP_0B = 256'h0;
    parameter [255:0] INITP_0C = 256'h0;
    parameter [255:0] INITP_0D = 256'h0;
    parameter [255:0] INITP_0E = 256'h0;
    parameter [255:0] INITP_0F = 256'h0;
    embeddyn_block_ram #(.BITS(15), .D(32), .RA(READ_WIDTH_A), .WA(WRITE_WIDTH_A), .RB(READ_WIDTH_B), .WB(WRITE_WIDTH_B),
        .MODE_A(WRITE_MODE_A == "READ_FIRST" ? 1 : WRITE_MODE_A == "NO_CHANGE" ? 2 : 0),
        .MODE_B(WRITE_MODE_B == "READ_FIRST" ? 1 : WRITE_MODE_B == "NO_CHANGE" ? 2 : 0), .REG_A(DOA_REG), .REG_B(DOB_REG),
        .FIRST_A(INIT_A), .FIRST_B(INIT_B), .RESET_A(SRVAL_A), .RESET_B(SRVAL_B),
        .CONTENT({INIT_7F, INIT_7E, INIT_7D, INIT_7C, INIT_7B, INIT_7A, INIT_79, INIT_78, INIT_77, INIT_76, INIT_75, INIT_74, INIT_73, INIT_72, INIT_71, INIT_70, INIT_6F, INIT_6E, INIT_6D, INIT_6C, INIT_6B, INIT_6A, INIT_69, INIT_68, INIT_67, INIT_66, INIT_65, INIT_64, INIT_63, INIT_62, INIT_61, INIT_60, INIT_5F, INIT_5E, INIT_5D, INIT_5C, INIT_5B, INIT_5A, INIT_59, INIT_58, INIT_57, INIT_56, INIT_55, INIT_54, INIT_53, INIT_52, INIT_51, INIT_50, INIT_4F, INIT_4E, INIT_4D, INIT_4C, INIT_4B, INIT_4A, INIT_49, INIT_48, INIT_47, INIT_46, INIT_45, INIT_44, INIT_43, INIT_42, INIT_41, INIT_40, INIT_3F, INIT_3E, INIT_3D, INIT_3C, INIT_3B, INIT_3A, INIT_39, INIT_38, INIT_37, INIT_36, INIT_35, INIT_34, INIT_33, INIT_32, INIT_31, INIT_30, INIT_2F, INIT_2E, INIT_2D, INIT_2C, INIT_2B, INIT_2A, INIT_29, INIT_28, INIT_27, INIT_26, INIT_25, INIT_24, INIT_23, INIT_22, INIT_21, INIT_20, INIT_1F, INIT_1E, INIT_1D, INIT_1C, INIT_1B, INIT_1A, INIT_19, INIT_18, INIT_17, INIT_16, INIT_15, INIT_14, INIT_13, INIT_12, INIT_11, INIT_10, INIT_0F, INIT_0E, INIT_0D, INIT_0C, INIT_0B, INIT_0A, INIT_09, INIT_08, INIT_07, INIT_06, INIT_05, INIT_04, INIT_03, INIT_02, INIT_01, INIT_00}),
        .PARITY({INITP_0F, INITP_0E, INITP_0D, INITP_0C, INITP_0B, INITP_0A, INITP_09, INITP_08, INITP_07, INITP_06, INITP_05, INITP_04, INITP_03, INITP_02, INITP_01, INITP_00})) ram (
        .clka(CLKARDCLK ^ IS_CLKARDCLK_INVERTED[0]), .clkb(CLKBWRCLK ^ IS_CLKBWRCLK_INVERTED[0]),
        .ena(ENARDEN ^ IS_ENARDEN_INVERTED[0]), .enb(ENBWREN ^ IS_ENBWREN_INVERTED[0]), .cea(REGCEAREGCE), .ceb(REGCEB),
        .rsta(RSTRAMARSTRAM ^ IS_RSTRAMARSTRAM_INVERTED[0]), .rstb(RSTRAMB ^ IS_RSTRAMB_INVERTED[0]),
        .rra(RSTREGARSTREG ^ IS_RSTREGARSTREG_INVERTED[0]), .rrb(RSTREGB ^ IS_RSTREGB_INVERTED[0]),
        .aa(ADDRARDADDR[14:0]), .ab(ADDRBWRADDR[14:0]), .da(DIADI), .db(DIBDI), .pa(DIPADIP), .pb(DIPBDIP),
        .wa(WEA), .wb(WEBWE), .qa(DOADO), .qb(DOBDO), .qpa(DOPADOP), .qpb(DOPBDOP));
endmodule
