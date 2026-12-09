`timescale 1ns/1ps
`include "../rtl/fifo_params.vh"

// tb_gap_level.v —— 接受沿(acc)与入体沿(cmt)分离的间隙水位权威核对（本题核心）。
//
// 同一条带间隙写入轨迹，同一编译产物，仅用 plusarg 翻面记账权威：
//   +AUTH=credit_commit (或 +AUTH=0) -> 认入体：对外 level=body，间隙保持旧值
//   +AUTH=credit_accept (或 +AUTH=1)  -> 认接受：对外 level=body+pending，接受当拍即加
//   +GAP=N（默认 4，钳到 1..8）        -> sc=5 拉长间隙的间隙拍数
//   +VCD=<path>                        -> 导出波形（acc_edge/cmt_edge 可分开看）
//
// 轨迹（ord 编号与 harness/gap_engine.py、harness/policy.py 严格对应）：
//   乙队 B：先灌 8 停在 8（ord100..108），甲队整个轨迹期间作为隔离对照
//           （甲每个节拍附带 q=B sc=90 ord=1000+<Aord> 保持行），
//           末尾乙自己走一条间隙写（ord200..202）。
//   甲队 A：
//     sc=1  ord 1..6   无间隙同拍写 3 笔并排空（原水位规则，两权威一致）
//     sc=2  ord 10..13 从空起单笔 GAP=2 间隙写（10 接受 / 11 间隙 / 12 入体 / 13 弹出）
//     sc=3  ord 20..27 灌 2 笔预备，ord22 间隙写、ord23 中途弹出、25 入体，再排空
//     sc=4  ord 30..41 灌到 AE=4 边界，ord34/35 间隙（阈值两侧灯位相反），36 入体，排空
//     sc=5  ord 50..    拉长 GAP 间隙写（50 接受，51.. 空闲，50+G 入体，ord60 弹出收尾）
//
// 机器可读行 GAP_BEAT / GAP_POLICY / GAP_PASS 由 harness/gap_check.py 重放对账。
module tb_gap_level;
    localparam integer DATA_W = `FIFO_DATA_W;
    localparam integer DEPTH  = `FIFO_DEPTH;
    localparam integer ADDR_W = `FIFO_ADDR_W;
    localparam integer AF_LVL = `FIFO_AF_LEVEL;
    localparam integer AE_LVL = `FIFO_AE_LEVEL;

    reg                  clk;
    reg                  rst_n;

    // 权威翻面（同时接甲乙两个 gap_water；各自内部 ledger/灯组独立）
    integer              auth_id;   // 0=credit_commit 1=credit_accept
    integer              gap_n;
    reg                  pol_sel;
    reg  [1023:0]        vcd_path;

    // 甲队事件激励
    reg                  a_acc;
    reg                  a_cmt;
    reg                  a_pop;
    reg  [DATA_W-1:0]    a_wdata;
    wire [DATA_W-1:0]    a_rd_data;
    wire [ADDR_W:0]      a_level;
    wire [ADDR_W:0]      a_body;
    wire [ADDR_W:0]      a_credit;
    wire [ADDR_W:0]      a_pending;
    wire                 a_acc_edge, a_cmt_edge;
    wire                 a_full, a_empty, a_af, a_ae;
    wire                 a_cmt_full, a_cmt_empty, a_cmt_af, a_cmt_ae;
    wire                 a_acc_full, a_acc_empty, a_acc_af, a_acc_ae;

    // 乙队事件激励
    reg                  b_acc;
    reg                  b_cmt;
    reg                  b_pop;
    reg  [DATA_W-1:0]    b_wdata;
    wire [DATA_W-1:0]    b_rd_data;
    wire [ADDR_W:0]      b_level;
    wire [ADDR_W:0]      b_body;
    wire [ADDR_W:0]      b_credit;
    wire [ADDR_W:0]      b_pending;
    wire                 b_acc_edge, b_cmt_edge;
    wire                 b_full, b_empty, b_af, b_ae;
    wire                 b_cmt_full, b_cmt_empty, b_cmt_af, b_cmt_ae;
    wire                 b_acc_full, b_acc_empty, b_acc_af, b_acc_ae;

    integer              errors;
    integer              beat_n;
    integer              i;
    // TB 独立参考记账（与 RTL ledger/内层指针同事件推进）
    integer              ra_body, ra_pend;
    integer              rb_body, rb_pend;
    // 甲队在体字节评分板（只登记 cmt 入体的数据，弹出按在体顺序对拍）
    reg  [DATA_W-1:0]    a_expq [0:255];
    integer              a_qh, a_qt;
    reg  [DATA_W-1:0]    pop_saw;
    integer              pop_chk;

    gap_water #(
        .DATA_W(DATA_W), .DEPTH(DEPTH), .ADDR_W(ADDR_W),
        .AF_LEVEL(AF_LVL), .AE_LEVEL(AE_LVL)
    ) dut_a (
        .clk(clk), .rst_n(rst_n),
        .acc(a_acc), .cmt(a_cmt), .cmt_data(a_wdata), .pop(a_pop),
        .auth_sel(pol_sel), .rd_data(a_rd_data),
        .level(a_level), .body_level(a_body), .credit_level(a_credit),
        .pending(a_pending), .acc_edge(a_acc_edge), .cmt_edge(a_cmt_edge),
        .full(a_full), .empty(a_empty), .almost_full(a_af), .almost_empty(a_ae),
        .cmt_full(a_cmt_full), .cmt_empty(a_cmt_empty), .cmt_af(a_cmt_af), .cmt_ae(a_cmt_ae),
        .acc_full(a_acc_full), .acc_empty(a_acc_empty), .acc_af(a_acc_af), .acc_ae(a_acc_ae)
    );

    gap_water #(
        .DATA_W(DATA_W), .DEPTH(DEPTH), .ADDR_W(ADDR_W),
        .AF_LEVEL(AF_LVL), .AE_LEVEL(AE_LVL)
    ) dut_b (
        .clk(clk), .rst_n(rst_n),
        .acc(b_acc), .cmt(b_cmt), .cmt_data(b_wdata), .pop(b_pop),
        .auth_sel(pol_sel), .rd_data(b_rd_data),
        .level(b_level), .body_level(b_body), .credit_level(b_credit),
        .pending(b_pending), .acc_edge(b_acc_edge), .cmt_edge(b_cmt_edge),
        .full(b_full), .empty(b_empty), .almost_full(b_af), .almost_empty(b_ae),
        .cmt_full(b_cmt_full), .cmt_empty(b_cmt_empty), .cmt_af(b_cmt_af), .cmt_ae(b_cmt_ae),
        .acc_full(b_acc_full), .acc_empty(b_acc_empty), .acc_af(b_acc_af), .acc_ae(b_acc_ae)
    );

    initial clk = 1'b0;
    always #5 clk = ~clk;

    initial begin
        if ($value$plusargs("VCD=%s", vcd_path)) begin
            $dumpfile(vcd_path);
            $dumpvars(0, tb_gap_level);
        end
    end

    task automatic chk(input integer cond, input integer ord_id, input [511:0] tag);
        begin
            if (!cond) begin
                $display("FAIL GAP_CHK ord=%0d tag=%0s", ord_id, tag);
                errors = errors + 1;
            end
        end
    endtask

    // 统一行输出：qid 0=A 1=B；所有字段都是机器可解析的 KV。
    task automatic emit_row(
        input integer qid, input integer scid, input integer ordid,
        input integer accv, input integer cmtv, input integer popv,
        input integer bodyv, input integer pendv,
        input integer laccv, input integer lcmtv, input integer lvlv,
        input integer le, input integer lae, input integer laf, input integer lf,
        input integer eacc, input integer aeacc, input integer afacc, input integer facc,
        input integer ecmt, input integer aecmt, input integer afcmt, input integer fcmt,
        input integer explvl, input integer expe, input integer expae,
        input integer expaf, input integer expf, input integer popchk_v
    );
        begin
            if (qid == 0)
                $display("GAP_BEAT auth=%0d q=A sc=%0d ord=%0d cyc=%0d gap=%0d acc=%0d cmt=%0d pop=%0d body=%0d pend=%0d lacc=%0d lcmt=%0d lvl=%0d e=%0d ae=%0d af=%0d full=%0d eacc=%0d aeacc=%0d afacc=%0d facc=%0d ecmt=%0d aecmt=%0d afcmt=%0d fcmt=%0d exp_lvl=%0d exp_e=%0d exp_ae=%0d exp_af=%0d exp_f=%0d popchk=%0d",
                    auth_id, scid, ordid, beat_n, gap_n,
                    accv, cmtv, popv, bodyv, pendv, laccv, lcmtv, lvlv,
                    le, lae, laf, lf,
                    eacc, aeacc, afacc, facc,
                    ecmt, aecmt, afcmt, fcmt,
                    explvl, expe, expae, expaf, expf, popchk_v);
            else
                $display("GAP_BEAT auth=%0d q=B sc=%0d ord=%0d cyc=%0d gap=%0d acc=%0d cmt=%0d pop=%0d body=%0d pend=%0d lacc=%0d lcmt=%0d lvl=%0d e=%0d ae=%0d af=%0d full=%0d eacc=%0d aeacc=%0d afacc=%0d facc=%0d ecmt=%0d aecmt=%0d afcmt=%0d fcmt=%0d exp_lvl=%0d exp_e=%0d exp_ae=%0d exp_af=%0d exp_f=%0d popchk=%0d",
                    auth_id, scid, ordid, beat_n, gap_n,
                    accv, cmtv, popv, bodyv, pendv, laccv, lcmtv, lvlv,
                    le, lae, laf, lf,
                    eacc, aeacc, afacc, facc,
                    ecmt, aecmt, afcmt, fcmt,
                    explvl, expe, expae, expaf, expf, popchk_v);
        end
    endtask

    // 甲队一个节拍：驱动事件 -> 等采样沿 -> #1 稳定 -> 参考记账/灯位/数据对拍 -> 出行。
    task automatic a_beat(
        input integer scid, input integer ordid,
        input integer accv, input integer cmtv, input integer popv,
        input [DATA_W-1:0] d
    );
        integer explvl, expe, expae, expaf, expf;
        integer ref_lacc, ref_lcmt;
        begin
            beat_n = beat_n + 1;
            a_acc = accv[0];
            a_cmt = cmtv[0];
            a_pop = popv[0];
            a_wdata = d;
            pop_chk = 1;
            if (popv)
                pop_saw = a_rd_data;  // 沿前 rptr 稳定，rd_data 即本拍弹出字节
            @(posedge clk);
            #1;

            // TB 独立参考推进
            ra_body = ra_body + cmtv - popv;
            ra_pend = ra_pend + accv - cmtv;
            if (cmtv) begin
                a_expq[a_qt] = d;
                a_qt = a_qt + 1;
            end
            if (popv) begin
                if (pop_saw !== a_expq[a_qh]) begin
                    $display("FAIL GAP_POPDATA ord=%0d got=%h exp=%h qh=%0d",
                             ordid, pop_saw, a_expq[a_qh], a_qh);
                    errors = errors + 1;
                    pop_chk = 0;
                end
                a_qh = a_qh + 1;
            end

            ref_lcmt = ra_body;
            ref_lacc = ra_body + ra_pend;
            explvl = auth_id ? ref_lacc : ref_lcmt;
            expe   = (explvl == 0);
            expae  = (explvl <= AE_LVL);
            expaf  = (explvl >= AF_LVL);
            expf   = (explvl == DEPTH);

            // RTL 水位/在途与独立参考一致（在体解释逐拍对拍）
            chk(a_body == ra_body, ordid, "A body_level vs ref");
            chk(a_pending == ra_pend, ordid, "A pending vs ref");
            chk(a_credit == ref_lacc, ordid, "A credit_level vs ref");
            chk(a_level == explvl, ordid, "A selected level vs authority ref");
            // 所选主灯组与该权威水位的刻度真值一致
            chk(a_empty == expe, ordid, "A selected empty lamp");
            chk(a_ae == expae, ordid, "A selected almost_empty lamp");
            chk(a_af == expaf, ordid, "A selected almost_full lamp");
            chk(a_full == expf, ordid, "A selected full lamp");
            // 两档权威灯组各自与自己的水位刻度一致
            chk(a_cmt_empty == (ref_lcmt == 0), ordid, "A cmt empty bank");
            chk(a_cmt_ae == (ref_lcmt <= AE_LVL), ordid, "A cmt ae bank");
            chk(a_cmt_af == (ref_lcmt >= AF_LVL), ordid, "A cmt af bank");
            chk(a_cmt_full == (ref_lcmt == DEPTH), ordid, "A cmt full bank");
            chk(a_acc_empty == (ref_lacc == 0), ordid, "A acc empty bank");
            chk(a_acc_ae == (ref_lacc <= AE_LVL), ordid, "A acc ae bank");
            chk(a_acc_af == (ref_lacc >= AF_LVL), ordid, "A acc af bank");
            chk(a_acc_full == (ref_lacc == DEPTH), ordid, "A acc full bank");
            // 沿观测点与激励一致（波形上 acc/cmt 分开）
            chk(a_acc_edge == accv[0], ordid, "A acc_edge observe");
            chk(a_cmt_edge == cmtv[0], ordid, "A cmt_edge observe");

            emit_row(0, scid, ordid, accv, cmtv, popv,
                     a_body, a_pending, a_credit, a_body, a_level,
                     a_empty, a_ae, a_af, a_full,
                     a_acc_empty, a_acc_ae, a_acc_af, a_acc_full,
                     a_cmt_empty, a_cmt_ae, a_cmt_af, a_cmt_full,
                     explvl, expe, expae, expaf, expf, pop_chk);

            // 甲队每拍附带乙队并行保持核对（乙无事件，应恒在 body=8）。
            emit_b_hold(ordid);

            a_acc = 1'b0; a_cmt = 1'b0; a_pop = 1'b0;
        end
    endtask

    // 乙队一个节拍（自己的轨迹）。
    task automatic b_beat(
        input integer scid, input integer ordid,
        input integer accv, input integer cmtv, input integer popv,
        input [DATA_W-1:0] d
    );
        integer explvl, expe, expae, expaf, expf;
        integer ref_lacc, ref_lcmt;
        begin
            beat_n = beat_n + 1;
            b_acc = accv[0];
            b_cmt = cmtv[0];
            b_pop = popv[0];
            b_wdata = d;
            @(posedge clk);
            #1;

            rb_body = rb_body + cmtv - popv;
            rb_pend = rb_pend + accv - cmtv;

            ref_lcmt = rb_body;
            ref_lacc = rb_body + rb_pend;
            explvl = auth_id ? ref_lacc : ref_lcmt;
            expe   = (explvl == 0);
            expae  = (explvl <= AE_LVL);
            expaf  = (explvl >= AF_LVL);
            expf   = (explvl == DEPTH);

            chk(b_body == rb_body, ordid, "B body_level vs ref");
            chk(b_pending == rb_pend, ordid, "B pending vs ref");
            chk(b_level == explvl, ordid, "B selected level vs authority ref");
            chk(b_empty == expe, ordid, "B selected empty lamp");
            chk(b_ae == expae, ordid, "B selected almost_empty lamp");
            chk(b_af == expaf, ordid, "B selected almost_full lamp");
            chk(b_full == expf, ordid, "B selected full lamp");
            chk(b_cmt_ae == (ref_lcmt <= AE_LVL), ordid, "B cmt ae bank");
            chk(b_acc_ae == (ref_lacc <= AE_LVL), ordid, "B acc ae bank");

            emit_row(1, scid, ordid, accv, cmtv, popv,
                     b_body, b_pending, b_credit, b_body, b_level,
                     b_empty, b_ae, b_af, b_full,
                     b_acc_empty, b_acc_ae, b_acc_af, b_acc_full,
                     b_cmt_empty, b_cmt_ae, b_cmt_af, b_cmt_full,
                     explvl, expe, expae, expaf, expf, 1);

            b_acc = 1'b0; b_cmt = 1'b0; b_pop = 1'b0;
        end
    endtask

    // 乙队在甲队节拍上的保持核对行（sc=90，ord=1000+Aord）。
    task automatic emit_b_hold(input integer a_ord);
        integer ordb;
        integer explvl, expe, expae, expaf, expf;
        begin
            ordb = 1000 + a_ord;
            // 乙在甲整个主轨迹期间无任何事件，参考态恒为 body=8/pend=0。
            chk(rb_body == 8, ordb, "B hold body must stay 8");
            chk(rb_pend == 0, ordb, "B hold pending must stay 0");
            chk(b_body == 8, ordb, "B RTL body drifted during A gap discipline");
            chk(b_pending == 0, ordb, "B RTL pending drifted");
            explvl = auth_id ? (rb_body + rb_pend) : rb_body;
            expe  = (explvl == 0);
            expae = (explvl <= AE_LVL);
            expaf = (explvl >= AF_LVL);
            expf  = (explvl == DEPTH);
            chk(b_level == explvl, ordb, "B hold selected level");
            chk(b_af == expaf, ordb, "B hold af lamp");
            chk(b_ae == expae, ordb, "B hold ae lamp");
            emit_row(1, 90, ordb, 0, 0, 0,
                     b_body, b_pending, b_credit, b_body, b_level,
                     b_empty, b_ae, b_af, b_full,
                     b_acc_empty, b_acc_ae, b_acc_af, b_acc_full,
                     b_cmt_empty, b_cmt_ae, b_cmt_af, b_cmt_full,
                     explvl, expe, expae, expaf, expf, 1);
        end
    endtask

    initial begin
        errors = 0;
        beat_n = 0;
        ra_body = 0; ra_pend = 0;
        rb_body = 0; rb_pend = 0;
        a_qh = 0; a_qt = 0;
        pop_saw = 8'h00; pop_chk = 1;
        a_acc = 0; a_cmt = 0; a_pop = 0; a_wdata = 8'h00;
        b_acc = 0; b_cmt = 0; b_pop = 0; b_wdata = 8'h00;
        pol_sel = 1'b0;

        // 权威翻面 plusarg（多种写法都认；缺省认入体）。
        auth_id = 0;
        if ($test$plusargs("AUTH=credit_accept") ||
            $test$plusargs("AUTH=accept") ||
            $test$plusargs("AUTH=1"))
            auth_id = 1;
        gap_n = 4;
        if ($value$plusargs("GAP=%d", gap_n)) ;
        if (gap_n < 1) gap_n = 1;
        if (gap_n > 8) gap_n = 8;
        pol_sel = auth_id[0];
        if (auth_id == 1)
            $display("GAP_POLICY name=credit_accept auth=1 gap=%0d", gap_n);
        else
            $display("GAP_POLICY name=credit_commit auth=0 gap=%0d", gap_n);

        // 复位
        rst_n = 1'b0;
        repeat (3) @(posedge clk);
        #1;
        rst_n = 1'b1;
        repeat (2) @(posedge clk);
        #2;

        // ---- 乙队先灌到 8，作为甲队间隙纪律的隔离对照 ----
        for (i = 0; i < 8; i = i + 1)
            b_beat(8, 100 + i, 1, 1, 0, 8'hB0 + i[7:0]);
        b_beat(8, 108, 0, 0, 0, 8'h00);
        chk(rb_body == 8 && b_body == 8, 108, "B prefill to 8");

        // ---- 甲 sc=1：无间隙同拍写 3 笔，再逐笔排空（原规则不动）----
        a_beat(1, 1, 1, 1, 0, 8'hA0);
        a_beat(1, 2, 1, 1, 0, 8'hA1);
        a_beat(1, 3, 1, 1, 0, 8'hA2);
        a_beat(1, 4, 0, 0, 1, 8'h00);
        a_beat(1, 5, 0, 0, 1, 8'h00);
        a_beat(1, 6, 0, 0, 1, 8'h00);
        chk(ra_body == 0 && a_body == 0, 6, "A sc1 drain back to 0");

        // ---- 甲 sc=2：从空起单笔 GAP=2 间隙写 ----
        a_beat(2, 10, 1, 0, 0, 8'hD1);  // 接受沿：commit=0 / accept=1
        a_beat(2, 11, 0, 0, 0, 8'h00);  // 间隙空闲拍：仍两档相反
        a_beat(2, 12, 0, 1, 0, 8'hD1); // 入体沿：两权威汇合到 1
        a_beat(2, 13, 0, 0, 1, 8'h00); // 弹出该笔，回到 0

        // ---- 甲 sc=3：间隙中途插入弹出 ----
        a_beat(3, 20, 1, 1, 0, 8'hB1); // 预备在体字节 1
        a_beat(3, 21, 1, 1, 0, 8'hB2); // 预备在体字节 2
        a_beat(3, 22, 1, 0, 0, 8'hB3); // 间隙写接受：commit=2 / accept=3
        a_beat(3, 23, 0, 0, 1, 8'h00); // 间隙中途弹出（弹 B1）：body=1
        a_beat(3, 24, 0, 0, 0, 8'h00); // 间隙空闲：commit=1 / accept=2
        a_beat(3, 25, 0, 1, 0, 8'hB3); // B3 入体：body=2，汇合
        a_beat(3, 26, 0, 0, 1, 8'h00); // 弹 B2
        a_beat(3, 27, 0, 0, 1, 8'h00); // 弹 B3，回到 0

        // ---- 甲 sc=4：AE=4 阈值边界两侧灯位相反 ----
        a_beat(4, 30, 1, 1, 0, 8'hC0);
        a_beat(4, 31, 1, 1, 0, 8'hC1);
        a_beat(4, 32, 1, 1, 0, 8'hC2);
        a_beat(4, 33, 1, 1, 0, 8'hC3); // body=4（将空灯亮）
        a_beat(4, 34, 1, 0, 0, 8'hC4); // 接受：commit L=4(ae=1) / accept L=5(ae=0)
        a_beat(4, 35, 0, 0, 0, 8'h00); // 间隙拍：灯位仍相反
        a_beat(4, 36, 0, 1, 0, 8'hC4); // 入体：body=5，汇合（ae 同灭）
        a_beat(4, 37, 0, 0, 1, 8'h00);
        a_beat(4, 38, 0, 0, 1, 8'h00);
        a_beat(4, 39, 0, 0, 1, 8'h00);
        a_beat(4, 40, 0, 0, 1, 8'h00);
        a_beat(4, 41, 0, 0, 1, 8'h00); // 排空回 0

        // ---- 甲 sc=5：拉长间隙 G=gap_n ----
        a_beat(5, 50, 1, 0, 0, 8'hD0); // 接受当拍（间隙第 1 拍）
        for (i = 1; i < gap_n; i = i + 1)
            a_beat(5, 50 + i, 0, 0, 0, 8'h00); // 其余间隙空闲拍 ord51..49+G
        a_beat(5, 50 + gap_n, 0, 1, 0, 8'hD0); // 入体沿 ord=50+G
        a_beat(5, 60, 0, 0, 1, 8'h00);         // 收尾弹出，A 回 0

        // ---- 乙自己的间隙轨迹（独立实例，证明记账按队列各自独立）----
        b_beat(9, 200, 1, 0, 0, 8'hE1); // B body=8：commit=8 / accept=9
        b_beat(9, 201, 0, 0, 0, 8'h00);
        b_beat(9, 202, 0, 1, 0, 8'hE1); // B body=9 汇合

        // 收尾总检查
        chk(ra_body == 0 && a_body == 0, 999, "A final empty");
        chk(rb_body == 9 && b_body == 9, 998, "B final level 9");
        chk(a_qh == a_qt, 997, "A scoreboard fully consumed");

        if (errors == 0)
            $display("GAP_PASS auth=%0d errors=0", auth_id);
        else
            $display("GAP_FAIL auth=%0d errors=%0d", auth_id, errors);
        $finish;
    end
endmodule
