import { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

const names = {
  ucf101: 'UCF101 · VideoMAE',
  dcsass: 'DCSASS · VideoMAE',
  kinetics400: 'Kinetics-400 · VideoMAE',
  skeleton: 'UTD-MHAD · ST-Transformer',
  clip: 'CLIP',
  blip: 'BLIP',
  yolos: 'YOLOS',
  qwen: 'Qwen 2.5',
};

const modules = [
  ['ucf101', 'U', 'UCF101', 'Human action recognition'],
  ['dcsass', 'D', 'DCSASS', 'Surveillance event classification'],
  ['kinetics400', 'K', 'Kinetics-400', 'Pretrained VideoMAE'],
  ['clip', 'C', 'CLIP', 'Scene tags, continuity, retrieval'],
  ['blip', 'B', 'BLIP', 'Keyframe captions'],
  ['yolos', 'Y', 'YOLOS', 'Object detection'],
  ['qwen', 'Q', 'Qwen 2.5', 'Evidence-based summary · high RAM'],
];

const active = (s) => ['queued', 'running'].includes(s);
const date = (x) => new Date(x).toLocaleString();
const pct = (x) => Math.round(Math.max(0, Math.min(1, Number(x) || 0)) * 100);
const fmt = (x) => String(x ?? '').replaceAll('_', ' ');
const img = (x) =>
  typeof x === 'string' && x.startsWith('data:image/jpeg;base64,')
    ? x
    : undefined;

const API_BASE = (
  import.meta.env.VITE_API_BASE_URL ?? 'https://api.visionmind-ai.online'
).replace(/\/+$/, '');

const TURNSTILE_SITE_KEY = import.meta.env.VITE_TURNSTILE_SITE_KEY;

const cookie = (name) =>
  document.cookie
    .split('; ')
    .find((x) => x.startsWith(name + '='))
    ?.split('=')
    .slice(1)
    .join('=');

async function api(path, opts = {}) {
  const headers = { ...opts.headers };
  if (opts.method && opts.method !== 'GET') {
    headers['X-CSRFToken'] = decodeURIComponent(cookie('csrftoken') || '');
  }
  if (opts.body && !(opts.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }
  const r = await fetch(API_BASE + '/api/' + path, {
    credentials: 'include',
    ...opts,
    headers,
  });
  if (r.status === 204) return null;
  let x;
  try {
    x = await r.json();
  } catch {
    throw new Error(
      'Server returned an unexpected response. Check the Django terminal.'
    );
  }
  if (!r.ok) {
    throw new Error(x.error || x.detail || 'Request failed.');
  }
  return x;
}

function Logo() {
  return (
    <div className="brand">
      <span className="logo">
        <svg viewBox="0 0 36 36" width="30" height="30">
          <path
            d="M4 18S10 7 18 7s14 11 14 11-6 11-14 11S4 18 4 18Z"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.3"
          />
          <circle cx="18" cy="18" r="5" fill="currentColor" />
          <path
            d="M18 3v4M18 29v4M3 18h3M30 18h3"
            stroke="currentColor"
            strokeWidth="2"
          />
        </svg>
      </span>
      <div>
        VisionMind <b>AI</b>
        <small>VISUAL INTELLIGENCE</small>
      </div>
    </div>
  );
}

function Panel({ title, sub, action, children, className = '' }) {
  return (
    <section className={'panel ' + className}>
      {title && (
        <div className="panel-head">
          <div>
            <h2>{title}</h2>
            {sub && <p>{sub}</p>}
          </div>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

function Alert({ children }) {
  return children ? <div className="alert">{children}</div> : null;
}

function Auth({ onUser }) {
  const [mode, setMode] = useState('login');
  const [name, setName] = useState('');
  const [pw, setPw] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const [turnstileToken, setTurnstileToken] = useState('');
  const turnstileContainer = useRef(null);
  const turnstileWidget = useRef(null);

  useEffect(() => {
    if (!TURNSTILE_SITE_KEY) {
      setErr('Turnstile Site Key is not configured.');
      return;
    }

    const renderWidget = () => {
      if (!window.turnstile || !turnstileContainer.current) return;
      if (turnstileWidget.current !== null) return;

      turnstileWidget.current = window.turnstile.render(
        turnstileContainer.current,
        {
          sitekey: TURNSTILE_SITE_KEY,
          callback: (token) => setTurnstileToken(token),
          'expired-callback': () => setTurnstileToken(''),
          'error-callback': () => setTurnstileToken(''),
          theme: 'auto',
        }
      );
    };

    let script = document.getElementById('cloudflare-turnstile-script');

    if (!script) {
      script = document.createElement('script');
      script.id = 'cloudflare-turnstile-script';
      script.src =
        'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
      script.async = true;
      script.defer = true;
      script.onload = renderWidget;
      document.head.appendChild(script);
    } else if (window.turnstile) {
      renderWidget();
    } else {
      script.addEventListener('load', renderWidget);
    }

    return () => {
      if (turnstileWidget.current !== null && window.turnstile) {
        window.turnstile.remove(turnstileWidget.current);
        turnstileWidget.current = null;
      }
      script?.removeEventListener('load', renderWidget);
    };
  }, []);

    async function submit(e) {
    e.preventDefault();
    setErr('');

    if (!turnstileToken) {
      setErr('Please complete the security verification.');
      return;
    }

    setBusy(true);
    try {
      const r = await api('auth/' + mode + '/', {
        method: 'POST',
        body: JSON.stringify({
          username: name,
          password: pw,
          turnstileToken,
        }),
      });
      onUser(r.user);
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(false);
      setTurnstileToken('');
      if (window.turnstile && turnstileWidget.current !== null) {
        window.turnstile.reset(turnstileWidget.current);
      }
    }
  }

  return (
    <div className="auth-shell">
      <div className="auth-hero">
        <img
          className="hero-bg"
          src="/hero.svg"
          alt=""
          aria-hidden="true"
          loading="eager"
          fetchPriority="high"
        />
        <Logo />
        <div>
          <div className="eyebrow">LOCAL MULTIMODAL RESEARCH SYSTEM</div>
          <h1>
            Video intelligence,
            <br />
            <span>grounded in evidence.</span>
          </h1>
          <p>
            Analyze video actions, scenes and objects. Explore visual evidence
            and keep your research in one private workspace.
          </p>
          <div className="mt-8 flex flex-wrap gap-2">
            {['VideoMAE', 'CLIP', 'BLIP', 'YOLOS', 'Qwen', 'ST-Transformer'].map(
              (x) => (
                <span className="chip" key={x}>
                  {x}
                </span>
              )
            )}
          </div>
        </div>
        <div className="muted">Local processing · PostgreSQL persistence</div>
      </div>
      <div className="auth-form">
        <Panel
          title={mode === 'login' ? 'Welcome back' : 'Create your account'}
          sub={
            mode === 'login'
              ? 'Sign in to access your analysis history.'
              : 'Create a private local workspace.'
          }
        >
          <form onSubmit={submit} className="space-y-4">
            <label>
              Username
              <input
                autoComplete="username"
                required
                maxLength={150}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <label>
              Password
              <input
                type="password"
                autoComplete={
                  mode === 'login' ? 'current-password' : 'new-password'
                }
                required
                value={pw}
                onChange={(e) => setPw(e.target.value)}
              />
            </label>
            <div
              ref={turnstileContainer}
              className="turnstile-container"
            />
            <Alert>{err}</Alert>
            <button className="primary w-full" disabled={busy}>
              {busy
                ? 'Please wait…'
                : mode === 'login'
                  ? 'Sign in'
                  : 'Create account'}
            </button>
          </form>
         <button
            className="text-mint mt-5 text-sm"
            onClick={() => {
              setMode(mode === 'login' ? 'register' : 'login');
              setErr('');

              setTurnstileToken('');

              if (window.turnstile && turnstileWidget.current !== null) {
                window.turnstile.reset(turnstileWidget.current);
              }
            }}
          >
            {mode === 'login'
              ? 'New here? Create an account'
              : 'Already registered? Sign in'}
          </button>
        </Panel>
      </div>
    </div>
  );
}

function Progress({ job }) {
  return (
    <div className="space-y-2">
      <div className="flex justify-between gap-2">
        <span>{job.stage}</span>
        <strong>{job.progress}%</strong>
      </div>
      <div className="track">
        <div style={{ width: job.progress + '%' }} />
      </div>
      <Alert>{job.error}</Alert>
    </div>
  );
}

function ScoreList({ scores = [] }) {
  return (
    <div>
      {scores.map((s, i) => (
        <div className="score" key={i}>
          <span>{fmt(s.label)}</span>
          <div className="track">
            <div style={{ width: pct(s.score) + '%' }} />
          </div>
          <b>{pct(s.score)}%</b>
        </div>
      ))}
    </div>
  );
}

function Frames({ frames = [] }) {
  return (
    <div className="frame-grid">
      {frames.map((f, i) => (
        <article className="frame" key={i}>
          <img
            src={img(f.image)}
            alt={'Sampled frame at ' + Number(f.time).toFixed(1) + ' seconds'}
          />
          <div className="p-3">
            <span className="text-mint text-xs font-semibold">
              {Number(f.time).toFixed(1)}s
            </span>
            <p className="mt-1 text-sm">
              {f.caption || 'No caption generated'}
            </p>
            <div className="flex flex-wrap gap-1 mt-2">
              {Object.entries(f.objects || {}).map(([k, v]) => (
                <span className="token" key={k}>
                  {k} × {v}
                </span>
              ))}
            </div>
          </div>
        </article>
      ))}
    </div>
  );
}

function Chart({ c, changes = [], duration }) {
  if (!c) return null;
  const min = Math.min(0, ...c.scores);
  const x = (t) =>
    42 + Math.min(1, Math.max(0, t / Math.max(duration, 0.001))) * 740;
  const y = (v) => 155 - ((v - min) / (1 - min)) * 130;

  return (
    <svg
      className="w-full h-auto"
      viewBox="0 0 800 190"
      aria-label="Continuity over time"
      role="img"
    >
      {[min, (1 + min) / 2, 1].map((v) => (
        <g key={v}>
          <line
            x1="42"
            x2="782"
            y1={y(v)}
            y2={y(v)}
            stroke="#2e4058"
            strokeDasharray="4 5"
          />
          <text x="34" y={y(v) + 4} fill="#95a4bd" fontSize="11" textAnchor="end">
            {v.toFixed(1)}
          </text>
        </g>
      ))}
      {[0, 0.25, 0.5, 0.75, 1].map((v) => (
        <text
          key={v}
          x={x(v * duration)}
          y="177"
          fill="#95a4bd"
          fontSize="11"
          textAnchor="middle"
        >
          {(v * duration).toFixed(1)}s
        </text>
      ))}
      {changes.map((t, i) => (
        <line
          key={i}
          x1={x(t)}
          x2={x(t)}
          y1="20"
          y2="155"
          stroke="#e8ae7a"
          strokeDasharray="5 4"
        />
      ))}
      {c.threshold != null && (
        <line
          x1="42"
          x2="782"
          y1={y(c.threshold)}
          y2={y(c.threshold)}
          stroke="#e8ae7a"
          strokeDasharray="4 4"
        />
      )}
      <polyline
        points={c.times.map((t, i) => x(t) + ',' + y(c.scores[i])).join(' ')}
        stroke="#62dfc5"
        strokeWidth="2.5"
        fill="none"
      />
      {c.times.map((t, i) => (
        <circle key={i} cx={x(t)} cy={y(c.scores[i])} r="3.2" fill="#62dfc5" />
      ))}
    </svg>
  );
}

function Warnings({ list = [] }) {
  return (
    list.length > 0 && (
      <details className="alert">
        <summary>{list.length} stage warning(s)</summary>
        <ul className="list-disc ml-5 mt-2">
          {list.map((x, i) => (
            <li key={i}>{x}</li>
          ))}
        </ul>
      </details>
    )
  );
}

function Stats({ items }) {
  return (
    <div className="stats">
      {items.map(([k, v]) => (
        <div className="stat" key={k}>
          <small>{k}</small>
          <strong>{v}</strong>
        </div>
      ))}
    </div>
  );
}

function Result({ job, refresh }) {
  const r = job.report;
  const [q, setQ] = useState('');
  const [verify, setVerify] = useState(true);
  const [error, setError] = useState('');
  const [sending, setSending] = useState(false);
  const pending = job.questions?.some((a) => active(a.state));

  async function ask(e) {
    e.preventDefault();
    setSending(true);
    setError('');
    try {
      await api('jobs/' + job.id + '/ask/', {
        method: 'POST',
        body: JSON.stringify({ question: q, verify }),
      });
      setQ('');
      await refresh();
    } catch (e) {
      setError(e.message);
    } finally {
      setSending(false);
    }
  }

  async function download() {
    try {
      const x = await api('jobs/' + job.id + '/report/');
      const url = URL.createObjectURL(
        new Blob([JSON.stringify(x, null, 2)], { type: 'application/json' })
      );
      const a = document.createElement('a');
      a.href = url;
      a.download = 'visionmind-' + job.id + '.json';
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) {
      setError(e.message);
    }
  }

  if (!r) {
    return (
      <Panel title="Analysis status" sub={job.filename}>
        <Progress job={job} />
      </Panel>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <div className="eyebrow">ANALYSIS REPORT</div>
          <h2 className="text-2xl font-bold break-all">{job.filename}</h2>
          <p className="muted">{date(job.created)}</p>
        </div>
        <button className="secondary" onClick={download}>
          ↓ Export JSON
        </button>
      </div>
      {r.kind === 'skeleton' ? (
        <>
          <Stats
            items={[
              ['Frames', r.info.frames],
              ['Joints', r.info.joints],
              ['Resampled', r.info.resampled_frames],
              ['Elapsed', r.analysis_seconds + ' s'],
            ]}
          />
          <Panel title="Skeleton recognition" sub={r.summary}>
            <ScoreList scores={r.top} />
          </Panel>
        </>
      ) : (
        <>
          <Stats
            items={[
              ['Duration', r.info.duration.toFixed(1) + ' s'],
              ['Resolution', r.info.width + ' × ' + r.info.height],
              ['Sampled frames', r.sampled_frames],
              ['Elapsed', r.analysis_seconds + ' s'],
            ]}
          />
          <Panel title="Evidence summary" sub={r.summary_method}>
            <p className="leading-relaxed text-slate-200">{r.summary}</p>
            <div className="flex flex-wrap gap-2 mt-4">
              {r.models_run.map((x) => (
                <span className="token" key={x}>
                  {x}
                </span>
              ))}
            </div>
            <Warnings list={r.warnings} />
          </Panel>
          {!!r.scene.length && (
            <Panel
              title="Scene classification"
              sub="Relative scores across the notebook scene prompts"
            >
              <ScoreList scores={r.scene} />
            </Panel>
          )}
          <Panel
            title="Temporal continuity"
            sub={
              r.continuity.method +
              ' · ' +
              r.scene_changes_sec.length +
              ' estimated transitions'
            }
          >
            <Chart
              c={r.continuity}
              changes={r.scene_changes_sec}
              duration={r.info.duration}
            />
            <p className="muted text-xs">
              Amber dashed markers indicate candidate transitions and adaptive
              threshold.
            </p>
          </Panel>
          <Panel
            title="Representative keyframes"
            sub="Selected from sampled frames by clustering"
          >
            <Frames frames={r.keyframes} />
          </Panel>
          {Object.entries(r.models).map(([k, segs]) => (
            <Panel
              key={k}
              title={names[k] || k}
              sub="Top model predictions per sampled segment"
            >
              <div className="segment-grid">
                {segs.map((s, i) => (
                  <div className="segment" key={i}>
                    <h3>
                      {s.start.toFixed(1)} – {s.end.toFixed(1)}s
                    </h3>
                    <ScoreList scores={s.top} />
                    {s.anomaly != null && (
                      <div className="text-amber-300 text-xs">
                        Non-normal class score: {pct(s.anomaly)}%
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </Panel>
          ))}
          <Panel
            title="Ask VisionMind"
            sub={
              job.context_ready
                ? 'Retrieve frames and reason against visual evidence.'
                : 'Successful CLIP analysis is required for Q&A.'
            }
          >
            <form onSubmit={ask}>
              <textarea
                value={q}
                onChange={(e) => setQ(e.target.value)}
                placeholder="What objects are visible in the video?"
                required
                maxLength={500}
                disabled={!job.context_ready}
              />
              <div className="flex flex-wrap items-center justify-between gap-3 mt-3">
                <label className="check">
                  <input
                    type="checkbox"
                    checked={verify}
                    onChange={(e) => setVerify(e.target.checked)}
                  />{' '}
                  Verify against evidence
                </label>
                <button
                  className="primary"
                  disabled={!job.context_ready || pending || sending}
                >
                  Ask question
                </button>
              </div>
            </form>
            <p className="muted text-xs mt-2">
              Qwen runs on demand. Self-verification is not independent fact
              checking.
            </p>
            <Alert>{error}</Alert>
            {job.questions?.map((a) => (
              <div className="answer" key={a.id}>
                <h3>{a.question}</h3>
                {a.result ? (
                  <>
                    <p className="whitespace-pre-wrap mt-2">
                      {a.result.answer}
                    </p>
                    {a.result.verification && (
                      <p className="muted mt-3">
                        Model verification: {a.result.verification}
                      </p>
                    )}
                    <div className="mt-3">
                      <Frames frames={a.result.retrieved} />
                    </div>
                    <Warnings list={a.result.warnings} />
                  </>
                ) : (
                  <Progress job={a} />
                )}
              </div>
            ))}
          </Panel>
        </>
      )}
    </div>
  );
}

function Config({ status, kind, config, setConfig, onRun, disabled }) {
  const [profile, setProfile] = useState('balanced');

  function apply(v) {
    setProfile(v);
    if (v === 'custom') return;
    const avail = (k) =>
      !['ucf101', 'dcsass'].includes(k) || !!status?.checkpoints?.[k];
    setConfig({
      models:
        v === 'basic'
          ? []
          : (v === 'full'
              ? ['ucf101', 'dcsass', 'kinetics400']
              : ['ucf101', 'dcsass']
            ).filter(avail),
      clip: v !== 'basic',
      blip: v !== 'basic',
      yolos: v !== 'basic',
      qwen: v === 'full',
      frames: v === 'full' ? 32 : v === 'basic' ? 8 : 16,
      clips: v === 'full' ? 4 : v === 'basic' ? 1 : 2,
      keyframes: v === 'full' ? 6 : v === 'basic' ? 2 : 4,
    });
  }

  useEffect(() => {
    if (status) apply('balanced');
  }, [status]);

  function toggle(k) {
    setProfile('custom');
    setConfig((old) =>
      ['ucf101', 'dcsass', 'kinetics400'].includes(k)
        ? {
            ...old,
            models: old.models.includes(k)
              ? old.models.filter((x) => x !== k)
              : [...old.models, k],
          }
        : { ...old, [k]: !old[k] }
    );
  }

  if (kind === 'skeleton') {
    return (
      <Panel title="Skeleton model" sub="UTD-MHAD · 27 actions">
        <div className="modelrow">
          <span className="model-icon">S</span>
          <div>
            <b>Spatiotemporal Transformer</b>
            <p
              className={
                status?.checkpoints?.skeleton ? 'text-mint' : 'text-amber-300'
              }
            >
              {status?.checkpoints?.skeleton
                ? 'Checkpoint detected'
                : 'Checkpoint missing'}
            </p>
          </div>
        </div>
        <div className="spec">
          {[
            ['Input joints', 20],
            ['Coordinates', '3D'],
            ['Resampled frames', 64],
            ['Embedding dimension', 128],
            ['Transformer blocks', 4],
          ].map(([k, v]) => (
            <div key={k}>
              <span>{k}</span>
              <b>{v}</b>
            </div>
          ))}
        </div>
        <button
          className="primary w-full mt-5"
          disabled={disabled || !status?.checkpoints?.skeleton}
          onClick={onRun}
        >
          Recognize action
        </button>
      </Panel>
    );
  }

  return (
    <Panel title="Analysis configuration" sub="Choose the inference models">
      <label>
        Profile
        <select value={profile} onChange={(e) => apply(e.target.value)}>
          <option value="balanced">Balanced — recommended</option>
          <option value="basic">Basic — visual only</option>
          <option value="full">Full notebook pipeline</option>
          <option value="custom">Custom</option>
        </select>
      </label>
      <div className="mt-4">
        {modules.map(([k, s, title, sub]) => {
          const trained = ['ucf101', 'dcsass'].includes(k);
          const missing = trained && !status?.checkpoints?.[k];
          return (
            <label className="modelrow" key={k}>
              <span className={'model-icon model-' + k}>{s}</span>
              <span className="flex-1">
                <strong>{title}</strong>
                <small>{sub}</small>
                {trained && (
                  <small className={missing ? 'text-amber-300' : 'text-mint'}>
                    {missing ? 'Checkpoint missing' : 'Checkpoint detected'}
                  </small>
                )}
              </span>
              <input
                type="checkbox"
                checked={
                  ['ucf101', 'dcsass', 'kinetics400'].includes(k)
                    ? config.models.includes(k)
                    : config[k]
                }
                onChange={() => toggle(k)}
                disabled={missing}
              />
            </label>
          );
        })}
      </div>
      <details className="mt-4">
        <summary className="muted">Advanced sampling</summary>
        <div className="grid grid-cols-3 gap-2 mt-2">
          {[
            ['frames', [8, 16, 24, 32]],
            ['clips', [1, 2, 3, 4]],
            ['keyframes', [2, 4, 6]],
          ].map(([k, values]) => (
            <label key={k}>
              {k}
              <select
                value={config[k]}
                onChange={(e) => {
                  setProfile('custom');
                  setConfig({ ...config, [k]: +e.target.value });
                }}
              >
                {values.map((v) => (
                  <option key={v}>{v}</option>
                ))}
              </select>
            </label>
          ))}
        </div>
      </details>
      <button className="primary w-full mt-5" disabled={disabled} onClick={onRun}>
        ▶ Analyze video
      </button>
      <p className="muted text-xs mt-3">
        One inference task at a time. Public models download on first use.
      </p>
    </Panel>
  );
}

function Upload({ kind, status, onCreated }) {
  const [file, setFile] = useState(null);
  const [url, setUrl] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [config, setConfig] = useState({
    models: [],
    clip: true,
    blip: true,
    yolos: true,
    qwen: false,
    frames: 16,
    clips: 2,
    keyframes: 4,
  });
  const input = useRef();

  useEffect(() => {
    if (!file || kind !== 'video') {
      setUrl('');
      return;
    }
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file, kind]);

  function select(f) {
    if (f) {
      setFile(f);
      setError('');
    }
  }

  async function submit() {
    if (!file) return;
    setBusy(true);
    setError('');
    try {
      const body = new FormData();
      body.append('file', file);
      body.append('kind', kind);
      body.append('config', JSON.stringify(config));
      const job = await api('jobs/', { method: 'POST', body });
      onCreated(job.id);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <header className="hero">
        <div>
          <div className="eyebrow">
            {kind === 'video'
              ? 'MULTIMODAL UNDERSTANDING'
              : 'SPATIOTEMPORAL RECOGNITION'}
          </div>
          <h1>
            {kind === 'video' ? 'Video intelligence' : 'Skeleton intelligence'}
            <span>.</span>
          </h1>
          <p>
            {kind === 'video'
              ? 'Analyze actions, visual scenes and objects from your video.'
              : 'Classify 20-joint 3D Kinect sequences using your trained transformer.'}
          </p>
        </div>
        <span className="chip">CPU-first inference</span>
      </header>
      <div className="upload-grid">
        <Panel
          title={kind === 'video' ? 'Input video' : 'Skeleton sequence'}
          sub="Files are stored locally on your computer."
        >
          <input
            className="hidden"
            type="file"
            ref={input}
            accept={
              kind === 'video'
                ? 'video/*,.avi,.mkv,.mpg,.mpeg,.m4v,.flv'
                : '.mat,.npy'
            }
            onChange={(e) => select(e.target.files[0])}
          />
          {!file ? (
            <button
              className="dropzone"
              onClick={() => input.current.click()}
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault();
                select(e.dataTransfer.files[0]);
              }}
            >
              <div className="upload-icon">↑</div>
              <strong>
                Drag and drop{' '}
                {kind === 'video' ? 'your video' : 'a skeleton sequence'}
              </strong>
              <span>
                or <b>browse files</b>
              </span>
              <small>
                {kind === 'video'
                  ? 'MP4, AVI, MOV, MKV, WebM · up to 500 MB'
                  : '.MAT (20 × 3 × T) or .NPY (T × 20 × 3)'}
              </small>
            </button>
          ) : (
            <>
              {url && (
                <video
                  controls
                  src={url}
                  className="w-full max-h-96 bg-black rounded-lg"
                />
              )}
              <div className="fileline">
                <div className="min-w-0">
                  <b className="break-all">{file.name}</b>
                  <p className="muted">{(file.size / 1048576).toFixed(2)} MB</p>
                </div>
                <button
                  className="secondary"
                  onClick={() => setFile(null)}
                  disabled={busy}
                >
                  Remove
                </button>
              </div>
            </>
          )}
          <Alert>{error}</Alert>
        </Panel>
        <Config
          status={status}
          kind={kind}
          config={config}
          setConfig={setConfig}
          onRun={submit}
          disabled={!file || busy}
        />
      </div>
    </>
  );
}

function History({ jobs, select, remove }) {
  return (
    <>
      <header className="hero">
        <div>
          <div className="eyebrow">POSTGRESQL WORKSPACE</div>
          <h1>
            Analysis history<span>.</span>
          </h1>
          <p>Open saved reports, review processing status or remove files.</p>
        </div>
      </header>
      <Panel title="Saved analyses" sub="The most recent 100 jobs for your account">
        {jobs.length === 0 ? (
          <div className="empty">
            No analyses yet. Upload a video or skeleton sequence to get started.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table>
              <thead>
                <tr>
                  <th>File</th>
                  <th>Status</th>
                  <th>Created</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((j) => (
                  <tr key={j.id}>
                    <td>
                      <b>{j.filename}</b>
                      <small>{j.kind}</small>
                    </td>
                    <td>
                      <span className={'pill ' + j.state}>{j.state}</span>
                      {active(j.state) && <small>{j.progress}%</small>}
                    </td>
                    <td>{date(j.created)}</td>
                    <td>
                      <div className="flex gap-2">
                        <button
                          className="secondary"
                          onClick={() => select(j.id)}
                        >
                          Open
                        </button>
                        <button
                          className="secondary"
                          disabled={j.state === 'running'}
                          onClick={() => remove(j.id)}
                        >
                          Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </>
  );
}

function System({ status, refresh }) {
  return (
    <>
      <header className="hero">
        <div>
          <h1>
            Model library<span>.</span>
          </h1>
          <p>Checkpoint and runtime readiness.</p>
        </div>
        <button className="secondary" onClick={refresh}>
          Refresh status
        </button>
      </header>
      <Panel title="Runtime dependencies">
        <div className="flex flex-wrap gap-2">
          {Object.entries(status?.dependencies || {}).map(([k, v]) => (
            <span key={k} className={'pill ' + (v ? 'complete' : 'error')}>
              {v ? '✓' : '!'} {k}
            </span>
          ))}
        </div>
      </Panel>
      <div className="mt-4">
        <Panel title="Local checkpoints" sub={status?.checkpoint_dir}>
          {Object.entries(status?.checkpoints || {}).map(([k, v]) => (
            <div className="library-row" key={k}>
              <div>
                <b>{names[k]}</b>
                <small>{v || 'Expected checkpoint not found'}</small>
              </div>
              <span className={'pill ' + (v ? 'complete' : 'error')}>
                {v ? 'Detected' : 'Missing'}
              </span>
            </div>
          ))}
        </Panel>
      </div>
      <div className="mt-4">
        <Panel
          title="Public models"
          sub="Loaded on demand from the local Hugging Face cache or downloaded on first use"
        >
          {Object.entries(status?.hf_models || {}).map(([k, v]) => (
            <div className="library-row" key={k}>
              <div>
                <b>{names[k] || k}</b>
                <small>{v}</small>
              </div>
              <span className="chip">On demand</span>
            </div>
          ))}
        </Panel>
      </div>
    </>
  );
}

function Workspace({ user, logout }) {
  const [page, setPage] = useState('video');
  const [status, setStatus] = useState(null);
  const [jobs, setJobs] = useState([]);
  const [selected, setSelected] = useState(null);
  const [job, setJob] = useState(null);
  const [error, setError] = useState('');
  const [pollVersion, setPollVersion] = useState(0);

  const refreshStatus = () =>
    api('status/')
      .then(setStatus)
      .catch((e) => setError(e.message));

  const refreshJobs = () =>
    api('jobs/')
      .then(setJobs)
      .catch((e) => setError(e.message));

  const refreshDetail = () => {
    setPollVersion((v) => v + 1);
    return Promise.resolve();
  };

  useEffect(() => {
    refreshStatus();
    refreshJobs();
    const h = setInterval(refreshJobs, 2500);
    return () => clearInterval(h);
  }, []);

  useEffect(() => {
    setJob(null);
  }, [selected]);

  useEffect(() => {
    if (!selected) return;
    let cancelled = false;
    let h;

    async function poll() {
      try {
        const x = await api('jobs/' + selected + '/');
        if (!cancelled) {
          setJob(x);
          if (active(x.state) || x.questions?.some((q) => active(q.state))) {
            h = setTimeout(poll, 1800);
          }
        }
      } catch (e) {
        if (!cancelled) setError(e.message);
      }
    }

    poll();
    return () => {
      cancelled = true;
      clearTimeout(h);
    };
  }, [selected, pollVersion]);

  function open(id) {
    setSelected(id);
    setPage('detail');
    refreshJobs();
  }

  async function remove(id) {
    if (!confirm('Delete this analysis, its source file and saved evidence?')) {
      return;
    }
    try {
      await api('jobs/' + id + '/', { method: 'DELETE' });
      if (selected === id) {
        setSelected(null);
        setPage('history');
      }
      await refreshJobs();
    } catch (e) {
      setError(e.message);
    }
  }

  const nav = [
    ['video', '▣', 'Video analysis'],
    ['skeleton', '♧', 'Skeleton recognition'],
    ['history', '◷', 'Analysis history'],
    ['models', '◈', 'Model library'],
  ];

  return (
    <div className="workspace">
      <aside className="sidebar">
        <Logo />
        <div className="nav-label">WORKSPACE</div>
        {nav.map(([k, i, t]) => (
          <button
            onClick={() => {
              setPage(k);
              setSelected(null);
              setError('');
            }}
            className={
              'nav ' +
              (page === k || (page === 'detail' && k === 'history')
                ? 'selected'
                : '')
            }
            key={k}
          >
            <span>{i}</span>
            {t}
          </button>
        ))}
        <div className="sidebar-foot">
          <div>
            <span className="inline-block w-2 h-2 rounded-full bg-mint mr-2" />
            Local workspace
          </div>
          <small>PostgreSQL · private storage</small>
        </div>
      </aside>
      <main>
        <div className="topbar">
          <span>
            Workspace <span className="muted">/</span>{' '}
            {page === 'detail'
              ? 'Analysis report'
              : nav.find((x) => x[0] === page)?.[2]}
          </span>
          <div className="flex items-center gap-3">
            <span className="muted hidden sm:inline">{user.username}</span>
            <button className="secondary" onClick={logout}>
              Sign out
            </button>
          </div>
        </div>
        <div className="content">
          <Alert>{error}</Alert>
          {page === 'video' || page === 'skeleton' ? (
            <Upload key={page} kind={page} status={status} onCreated={open} />
          ) : page === 'history' ? (
            <History jobs={jobs} select={open} remove={remove} />
          ) : page === 'models' ? (
            <System status={status} refresh={refreshStatus} />
          ) : job ? (
            <>
              <button
                className="secondary mb-4"
                onClick={() => {
                  setPage('history');
                  setSelected(null);
                }}
              >
                ← Back to history
              </button>
              <Result key={job.id} job={job} refresh={refreshDetail} />
            </>
          ) : (
            <Panel title="Loading analysis…" />
          )}
        </div>
        <footer>
          VisionMind AI · Research inference workspace · Classifier outputs are
          estimates.
        </footer>
      </main>
    </div>
  );
}

function App() {
  const [user, setUser] = useState(undefined);
  const [error, setError] = useState('');

  useEffect(() => {
    api('auth/me/')
      .then((x) => setUser(x.user))
      .catch((e) => {
        setError(e.message);
        setUser(null);
      });
  }, []);

  async function logout() {
    try {
      await api('auth/logout/', { method: 'POST', body: '{}' });
      setUser(null);
    } catch (e) {
      setError(e.message);
    }
  }

  if (user === undefined) {
    return (
      <div className="loading">
        <Logo />
        <p>Connecting to VisionMind…</p>
      </div>
    );
  }

  return (
    <>
      <Alert>{error}</Alert>
      {user ? (
        <Workspace user={user} logout={logout} />
      ) : (
        <Auth onUser={setUser} />
      )}
    </>
  );
}

createRoot(document.getElementById('root')).render(<App />);
