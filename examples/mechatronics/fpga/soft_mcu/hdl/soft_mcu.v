// The processor of riscv_soc.v at 12 MHz: 12 MHz / 104 is 115385 baud, 0.2 % from 115200.
module soft_mcu(input clk, input rx, output tx, output [3:0] led);
    riscv_soc #(.DIV(104)) soc(.clk(clk), .rx(rx), .tx(tx), .led(led));
endmodule
