// gap_water.v —— 带“接受 / 入体间隙”的水位权威观测队列（本题核心仪器）。
//
// 结构：
//   * 内层 u_body 是原封不动的 sync_fifo（存储体 + 指针 + 原灯位）。
//     它的 wr_en 接 cmt（入体沿），所以它的 level/灯位就是“认入体”权威：
//     只有字节写进存储体、当拍可见后水位才加。原有六组激励与刻度激励
//     直接例化 sync_fifo，规则一行未改。
//   * u_led 是 water_ledger：在体水位 + 接受未入体笔数 pending，
//     给出“认接受”水位 credit_level；auth_sel 选择对外 level 与主灯组。
//   * u_lamp_sel 把所选权威水位翻译成对外四灯（页面/总评对外结论）。
//   * u_lamp_acc 把认接受水位翻译成独立灯组 acc_*；内层 sync_fifo 自带的
//     灯组直接引出为 cmt_*。两组权威灯位在同一波形/日志里同时可见，
//     acc 沿与 cmt 沿也各自有独立输出，波形上可分开看。
//
// 本模块全部时序逻辑只在 water_ledger / 内层 sync_fifo 内且均为同步 DFF；
// 灯位为纯组合比较，综合不会产生锁存器。
`include "fifo_params.vh"

module gap_water #(
    parameter integer DATA_W   = `FIFO_DATA_W,
    parameter integer DEPTH    = `FIFO_DEPTH,
    parameter integer ADDR_W   = `FIFO_ADDR_W,
    parameter integer AF_LEVEL = `FIFO_AF_LEVEL,
    parameter integer AE_LEVEL = `FIFO_AE_LEVEL
) (
    input  wire                 clk,
    input  wire                 rst_n,
    // 间隙事件接口（由 tb_gap_level 的节拍调度器驱动）
    input  wire                 acc,        // 接受沿：侧口握手接受一笔写
    input  wire                 cmt,        // 入体沿：字节在体可见（= 体内写使能）
    input  wire [DATA_W-1:0]   cmt_data,   // 入体当拍写入存储体的数据
    input  wire                 pop,        // 弹出沿：接内层读使能
    input  wire                 auth_sel,    // 0=认入体(缺省/原规则) 1=认接受
    output wire [DATA_W-1:0]    rd_data,
    // 水位与在途
    output wire [ADDR_W:0]      level,         // 所选权威的对外水位
    output wire [ADDR_W:0]      body_level,    // 在体可见水位（认入体）
    output wire [ADDR_W:0]      credit_level,  // 接受信用水位（认接受）
    output wire [ADDR_W:0]      pending,        // 已接受未入体笔数
    // 两条沿的独立观测点（波形分开看）
    output wire                 acc_edge,
    output wire                 cmt_edge,
    // 所选权威的对外四灯
    output wire                 full,
    output wire                 empty,
    output wire                 almost_full,
    output wire                 almost_empty,
    // 认入体权威灯组（= 内层原灯位）
    output wire                 cmt_full,
    output wire                 cmt_empty,
    output wire                 cmt_af,
    output wire                 cmt_ae,
    // 认接受权威灯组
    output wire                 acc_full,
    output wire                 acc_empty,
    output wire                 acc_af,
    output wire                 acc_ae
);
    wire [ADDR_W:0] inner_level;

    assign body_level = inner_level;
    assign acc_edge   = acc;
    assign cmt_edge   = cmt;

    // 体内原队列：只在 cmt 入体沿写入；pop 弹出。水位/灯位即认入体解释。
    sync_fifo #(
        .DATA_W  (DATA_W),
        .DEPTH   (DEPTH),
        .ADDR_W  (ADDR_W),
        .AF_LEVEL(AF_LEVEL),
        .AE_LEVEL(AE_LEVEL)
    ) u_body (
        .clk          (clk),
        .rst_n        (rst_n),
        .wr_en        (cmt),
        .wr_data      (cmt_data),
        .rd_en        (pop),
        .rd_data      (rd_data),
        .full         (cmt_full),
        .empty        (cmt_empty),
        .almost_full  (cmt_af),
        .almost_empty (cmt_ae),
        .level        (inner_level)
    );

    water_ledger #(
        .ADDR_W(ADDR_W)
    ) u_led (
        .clk         (clk),
        .rst_n       (rst_n),
        .acc         (acc),
        .cmt         (cmt),
        .auth_sel    (auth_sel),
        .body_level  (inner_level),
        .pending     (pending),
        .credit_level(credit_level),
        .level       (level)
    );

    // 对外主灯组：随所选权威水位走同一份刻度真值（AF=12 / AE=4 / DEPTH=16 不改）。
    fifo_flags #(
        .ADDR_W  (ADDR_W),
        .DEPTH   (DEPTH),
        .AF_LEVEL(AF_LEVEL),
        .AE_LEVEL(AE_LEVEL)
    ) u_lamp_sel (
        .level        (level),
        .full         (full),
        .empty        (empty),
        .almost_full  (almost_full),
        .almost_empty (almost_empty)
    );

    // 认接受权威灯组：间隙期间它与认入体灯组可能处于相邻两档（甚至阈值两侧）。
    fifo_flags #(
        .ADDR_W  (ADDR_W),
        .DEPTH   (DEPTH),
        .AF_LEVEL(AF_LEVEL),
        .AE_LEVEL(AE_LEVEL)
    ) u_lamp_acc (
        .level        (credit_level),
        .full         (acc_full),
        .empty        (acc_empty),
        .almost_full  (acc_af),
        .almost_empty (acc_ae)
    );
endmodule
