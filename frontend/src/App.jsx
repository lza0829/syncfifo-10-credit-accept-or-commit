import React, { useCallback, useEffect, useState } from "react";
import { NavLink, Route, Routes } from "react-router-dom";

async function api(path, opts) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.summary || data.detail || res.statusText);
  return data;
}

const NAV = [
  ["/", "器件一览"],
  ["/wave", "波形节选"],
  ["/scoreboard", "读写对拍"],
  ["/flags", "满空灯位"],
  ["/levels", "水位刻度"],
  ["/gap", "间隙权威"],
  ["/synth", "综合体检"],
  ["/suite", "合取总评"],
  ["/contrast", "对照说明"],
];

function Board({ title, data, err, busy, onRefresh, extra }) {
  return (
    <section className="board">
      <div className="toolbar">
        {onRefresh && (
          <button type="button" disabled={busy} onClick={onRefresh}>
            {busy ? "处理中…" : "刷新"}
          </button>
        )}
        {extra}
      </div>
      {err && <p className="err">{err}</p>}
      {data?.ok === true && <span className="badge ok">通过</span>}
      {data?.ok === false && <span className="badge bad">未通过</span>}
      <h2 style={{ fontFamily: "var(--font-display)", margin: "0.55rem 0 0.35rem" }}>
        {data?.title || title}
      </h2>
      <p className="summary">{data?.summary || (busy ? "读取中…" : "暂无数据")}</p>
      {!!data?.lines?.length && (
        <ul className="lines">
          {data.lines.map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ul>
      )}
      {data?.report && <div className="report">{data.report}</div>}
      {data?.table?.headers && (
        <table>
          <thead>
            <tr>
              {data.table.headers.map((h) => (
                <th key={h}>{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {(data.table.rows || []).map((row, i) => (
              <tr key={i}>
                {row.map((cell, j) => (
                  <td key={j}>{cell}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {(data?.tables || []).map((t, ti) => (
        <div className="extra-table" key={ti}>
          {t?.title && <h3 className="extra-table-title">{t.title}</h3>}
          {t?.headers && (
            <table>
              <thead>
                <tr>
                  {t.headers.map((h) => (
                    <th key={h}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {(t.rows || []).map((row, i) => (
                  <tr key={i}>
                    {row.map((cell, j) => (
                      <td key={j}>{cell}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      ))}
    </section>
  );
}

function useUi(path, deps = [], method = "GET") {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => {
    setBusy(true);
    setErr("");
    try {
      const d = await api(path, method === "POST" ? { method: "POST", body: "{}" } : undefined);
      setData(d);
    } catch (e) {
      setErr(String(e.message || e));
    } finally {
      setBusy(false);
    }
  }, [path, method]);
  useEffect(() => {
    if (method === "GET") load();
  }, [load, method, ...deps]);
  return { data, err, busy, load };
}

function CatalogPage() {
  const { data, err, busy, load } = useUi("/api/catalog");
  return <Board title="器件一览" data={data} err={err} busy={busy} onRefresh={load} />;
}

function WavePage() {
  const { data, err, busy, load } = useUi("/api/wave", [], "POST");
  return (
    <Board
      title="波形节选"
      data={data}
      err={err}
      busy={busy}
      onRefresh={load}
      extra={
        <button type="button" disabled={busy} onClick={load}>
          跑波形
        </button>
      }
    />
  );
}

function ScorePage() {
  const { data, err, busy, load } = useUi("/api/scoreboard");
  return <Board title="读写对拍" data={data} err={err} busy={busy} onRefresh={load} />;
}

function FlagsPage() {
  const { data, err, busy, load } = useUi("/api/flags");
  return <Board title="满空灯位" data={data} err={err} busy={busy} onRefresh={load} />;
}

function LevelsPage() {
  const { data, err, busy, load } = useUi("/api/levels");
  return <Board title="水位刻度" data={data} err={err} busy={busy} onRefresh={load} />;
}

function AuthoritySwitch({ onChanged }) {
  const [active, setActive] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  useEffect(() => {
    fetch("/api/policy")
      .then((r) => r.json())
      .then((d) => setActive(d.active_policy || "credit_commit"))
      .catch(() => {});
  }, []);

  async function flip(p) {
    if (busy || p === active) return;
    setBusy(true);
    setMsg("");
    try {
      const d = await api("/api/policy", {
        method: "POST",
        body: JSON.stringify({ policy: p }),
      });
      setActive(d.active_policy || p);
      setMsg(
        p === "credit_accept"
          ? "已翻面为认接受；重跑间隙写后，间隙水位将对调到接受档"
          : "已翻面为认入体（原水位规则）；重跑间隙写后间隙读数保持旧值",
      );
      if (onChanged) onChanged();
    } catch (e) {
      setMsg(String(e.message || e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <span className="policy-switch" title="间隙写入水位权威翻面（写 harness/policies/active）">
      <span className="policy-label">水位权威</span>
      <button
        type="button"
        className={active === "credit_commit" ? "seg active" : "seg"}
        disabled={busy}
        onClick={() => flip("credit_commit")}
      >
        认入体
      </button>
      <button
        type="button"
        className={active === "credit_accept" ? "seg active" : "seg"}
        disabled={busy}
        onClick={() => flip("credit_accept")}
      >
        认接受
      </button>
      {msg && <span className="policy-msg">{msg}</span>}
    </span>
  );
}

function GapPage() {
  const { data, err, busy, load } = useUi("/api/gap");
  return (
    <Board
      title="间隙水位权威"
      data={data}
      err={err}
      busy={busy}
      onRefresh={load}
      extra={<AuthoritySwitch onChanged={load} />}
    />
  );
}

function SynthPage() {
  const { data, err, busy, load } = useUi("/api/synth", [], "POST");
  return (
    <Board
      title="综合体检"
      data={data}
      err={err}
      busy={busy}
      onRefresh={load}
      extra={
        <button type="button" disabled={busy} onClick={load}>
          跑综合
        </button>
      }
    />
  );
}

function SuitePage() {
  const { data, err, busy, load } = useUi("/api/suite", [], "POST");
  return (
    <Board
      title="合取总评"
      data={data}
      err={err}
      busy={busy}
      onRefresh={load}
      extra={
        <button type="button" disabled={busy} onClick={load}>
          跑合取
        </button>
      }
    />
  );
}

function ContrastPage() {
  const { data, err, busy, load } = useUi("/api/contrast");
  return <Board title="对照说明" data={data} err={err} busy={busy} onRefresh={load} />;
}

function Shell({ children }) {
  return (
    <div className="shell">
      <aside className="rail">
        <div className="brand">
          纹深
          <small>把同步队列的读写节拍、满空灯位和综合结果放在一张可核对的工作台上。</small>
        </div>
        <nav>
          {NAV.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => (isActive ? "active" : "")}>
              {label}
            </NavLink>
          ))}
        </nav>
      </aside>
      <main className="work">
        <div className="topbar">
          <h1>队列器件工作台</h1>
          <p>页面只展示摘要、条目和表格，不展示原始结构包。</p>
        </div>
        {children}
      </main>
    </div>
  );
}

export default function App() {
  return (
    <Shell>
      <Routes>
        <Route path="/" element={<CatalogPage />} />
        <Route path="/wave" element={<WavePage />} />
        <Route path="/scoreboard" element={<ScorePage />} />
        <Route path="/flags" element={<FlagsPage />} />
        <Route path="/levels" element={<LevelsPage />} />
        <Route path="/gap" element={<GapPage />} />
        <Route path="/synth" element={<SynthPage />} />
        <Route path="/suite" element={<SuitePage />} />
        <Route path="/contrast" element={<ContrastPage />} />
      </Routes>
    </Shell>
  );
}
