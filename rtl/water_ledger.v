// water_ledger.v —— 带“接受 / 入体间隙”的水位记账权威。
//
// 背景：上游侧口握手接受（acc 沿）与字节真正写进存储体、在体可见（cmt 沿）
// 可能相差若干拍。两条记账权威：
//   * credit_commit（认入体，缺省）：对外水位 = body_level，
//     体写入可见之前水位保持旧值，入体当拍才加一。与原 sync_fifo 的
//     count 规则、data/fixtures/level_truth.txt 刻度真值完全同源；
//   * credit_accept（认接受）：对外水位 = body_level + pending，
//     侧口一接受（acc 当拍）水位就加一，哪怕字节还没落进存储体；
//     到 cmt 入体时 pending 减一、body 加一，信用水位不变（两权威汇合）。
//
// pending 是本模块内的同步计数器（带异步复位的 DFF，综合为触发器，不是锁存器）：
//   acc 单拍脉冲 +1；cmt 单拍脉冲 -1；同拍 acc&cmt（无间隙样本）净变化 0。
// body_level 由内层 sync_fifo 的指针计数直接给出（在体可见字节数），
// 弹出 pop 对 body_level 的影响已在内层指针里完成，本模块不重复记账。
module water_ledger #(
    parameter integer ADDR_W = 4
) (
    input  wire              clk,
    input  wire              rst_n,
    // 接受沿：侧口握手接受一笔写（单拍脉冲，clk 上升沿采样）
    input  wire              acc,
    // 入体沿：该笔字节在存储体可见（单拍脉冲；同时作为内层体写使能）
    input  wire              cmt,
    // 权威翻面：0 = credit_commit 认入体（缺省/原规则）；1 = credit_accept 认接受
    input  wire              auth_sel,
    // 内层队列给出的在体水位（= credit_commit 权威水位）
    input  wire [ADDR_W:0]   body_level,
    // 已接受未入体的笔数
    output reg  [ADDR_W:0]   pending,
    // credit_accept 权威水位：在体 + 在途信用
    output wire [ADDR_W:0]   credit_level,
    // 当前所选权威的对外水位
    output wire [ADDR_W:0]   level
);
    localparam [ADDR_W:0] ONE = {{ADDR_W{1'b0}}, 1'b1};
    localparam [ADDR_W:0] ZERO = {(ADDR_W + 1) {1'b0}};

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            pending <= ZERO;
        end else begin
            case ({acc, cmt})
                2'b10:   pending <= pending + ONE;  // 仅接受：在途 +1
                2'b01:   pending <= pending - ONE;  // 仅入体：在途 -1
                default: pending <= pending;         // 同拍接受+入体（无间隙）或空闲
            endcase
        end
    end

    assign credit_level = body_level + pending;
    assign level        = auth_sel ? credit_level : body_level;
endmodule
