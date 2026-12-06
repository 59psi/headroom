import { useState } from 'react';
import { Link } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  getApiKeyStatus, getModel, getModelCheck, getModelCheckRun, getModelOptions, startModelCheck,
} from '../../api/settings';
import type { ModelCheckHat, ModelCheckRunRead, ModelCheckStatus } from '../../types';
import { qk } from '../../lib/queryKeys';
import { uploadUrl } from '../../lib/photo';
import { formatDateOnly } from '../../lib/dates';
import { plural } from '../../lib/format';
import { ErrorNote } from '../common/ErrorNote';
import { useConfirm } from '../ui/Dialogs';
import { Panel } from '../ui/Panel';
import { Segmented } from '../ui/Segmented';
import { Skeleton } from '../ui/Skeleton';
import { StatusPill } from '../ui/StatusPill';
import { useToast } from '../ui/Toast';

/**
 * "Is this model any good on MY hats?" — answered with the owner's own
 * receipts. Every purchase they confirmed is a photo whose true model and
 * colorway are known; a run sends a sample of those photos to the chosen
 * model and scores the answers (`services/model_check`). The Claude model
 * card can only repeat what Anthropic says about a model; this measures it.
 *
 * Every hat is a paid call on the owner's key, so a run is asked for, never
 * started by a tap alone, and the cost of each finished run is shown.
 */

/** Cents and fractions of a cent both read: $0.0073, $0.14, $2.80. */
const COST = new Intl.NumberFormat('en-US', {
  style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumSignificantDigits: 2,
});

function cost(value: number | null): string | null {
  return value == null ? null : COST.format(value);
}

function statusPill(s: ModelCheckStatus, keyMissing: boolean) {
  if (s.running) return <StatusPill tone="busy">Running</StatusPill>;
  if (keyMissing) return <StatusPill tone="off">Needs key</StatusPill>;
  if (s.eligible === 0) return <StatusPill tone="off">No receipts</StatusPill>;
  return <StatusPill tone="ok">Ready</StatusPill>;
}

/** One run's headline: "model right on 9 of 10 · colorway 7 of 10". */
function scoreLine(run: ModelCheckRunRead): string {
  const answered = run.done - run.errors;
  if (answered === 0) return run.done === 0 ? 'No hats tried yet' : 'No answers';
  return [
    `model right on ${run.model_right} of ${answered}`,
    `colorway ${run.colorway_right} of ${answered}`
      + (run.colorway_named < answered ? ` (${run.colorway_named} named)` : ''),
  ].join(' · ');
}

function runFacts(run: ModelCheckRunRead): string {
  return [
    run.avg_seconds != null && `${run.avg_seconds.toFixed(1)} s a hat`,
    run.cost_per_hat != null && `${cost(run.cost_per_hat)} a hat`,
    run.cost_total != null && `${cost(run.cost_total)} in all`,
    run.errors > 0 && plural(run.errors, 'error'),
    formatDateOnly(run.started_at),
  ].filter(Boolean).join(' · ');
}

function runState(run: ModelCheckRunRead) {
  if (run.status === 'running') {
    return <StatusPill tone="busy">{run.done} of {run.sample_size}</StatusPill>;
  }
  if (run.status === 'failed') return <StatusPill tone="error">Stopped</StatusPill>;
  if (run.status === 'interrupted') return <StatusPill tone="warn">Interrupted</StatusPill>;
  return null;
}

function verdict(right: boolean | null, what: string): string {
  if (right == null) return `no ${what} named`;
  return `${what} ${right ? 'right' : 'wrong'}`;
}

function HatRow({ hat }: { hat: ModelCheckHat }) {
  const answer = hat.error
    ? hat.error
    : `Said ${hat.answer_model ?? 'no model'}${hat.answer_colorway ? ` — ${hat.answer_colorway}` : ''}`;
  const miss = !hat.error && (hat.model_right === false || hat.colorway_right === false);
  return (
    <li>
      {hat.thumb_path && <img className="hr-an-mc-thumb" src={uploadUrl(hat.thumb_path)} alt="" />}
      <span className="hr-row-text">
        <Link to={`/hats/${hat.hat_id}`}>{hat.receipt_title}</Link>
        <span className={`hr-row-sub${miss || hat.error ? ' hr-an-mc-miss' : ''}`}>{answer}</span>
        {!hat.error && (
          <span className="hr-row-sub">
            {verdict(hat.model_right, 'model')} · {verdict(hat.colorway_right, 'colorway')}
          </span>
        )}
      </span>
    </li>
  );
}

function RunDetail({ runId }: { runId: number }) {
  const run = useQuery({ queryKey: qk.admin.modelCheck(runId), queryFn: () => getModelCheckRun(runId) });
  if (run.isLoading) return <Skeleton height={80} />;
  return (
    <>
      <ErrorNote of={run} what="Could not load this run" className="mb-0" />
      {run.data && (run.data.hats.length > 0
        ? <ul className="hr-rows is-stacked">{run.data.hats.map(h => <HatRow key={h.hat_id} hat={h} />)}</ul>
        : <p className="hr-an-note">No hats tried yet.</p>)}
    </>
  );
}

export function ModelCheckCard() {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const status = useQuery({
    queryKey: qk.admin.modelCheck(),
    queryFn: getModelCheck,
    // Progress comes from the server, so a run started on the phone shows
    // here too — and an open run's hats refresh with it (the run keys sit
    // under this one).
    refetchInterval: q => (q.state.data?.running ? 2000 : false),
  });
  const model = useQuery({ queryKey: qk.settings.model(), queryFn: getModel });
  const options = useQuery({ queryKey: qk.settings.models(), queryFn: () => getModelOptions() });
  const apiKey = useQuery({ queryKey: qk.settings.apiKey(), queryFn: getApiKeyStatus });
  const [chosen, setChosen] = useState<string | null>(null);
  const [size, setSize] = useState('10');
  const [openRun, setOpenRun] = useState<number | null>(null);

  const s = status.data;
  const keyMissing = apiKey.data?.configured === false;
  // What can be tried: anything not retired that the key can reach. Not
  // ordered here — the server's list is already in the picker's order.
  const choices = (options.data?.models ?? []).filter(m => m.status !== 'retired' && m.available !== false);
  const modelId = chosen ?? model.data?.model_id ?? options.data?.default_model_id ?? '';
  const modelName = choices.find(m => m.id === modelId)?.name ?? modelId;
  const sizes = (s?.sample_sizes ?? [5, 10, 20]).map(n => ({ value: String(n), label: String(n) }));
  const hats = Math.min(Number(size), s?.eligible ?? 0);

  const start = useMutation({
    mutationFn: () => startModelCheck({ model_id: modelId, sample_size: Number(size) }),
    onSuccess: res => {
      toast.success('Model check started');
      setOpenRun(res.run_id);
      void qc.invalidateQueries({ queryKey: qk.admin.modelCheck() });
    },
  });

  async function run() {
    // A plain-string body: outside a DialogProvider `confirm` falls back to
    // `window.confirm`, which would drop markup and with it the cost warning.
    const ok = await confirm({
      title: `Check ${modelName} on ${plural(hats, 'hat')}?`,
      body:
        `Sends ${plural(hats, 'photo')} of hats with a confirmed purchase to ${modelName}, `
        + 'one at a time, on your Claude key — each is a paid analysis. Its answers are '
        + 'compared with the receipts; nothing on the hats changes.',
      confirmLabel: 'Run check',
    });
    if (ok) start.mutate();
  }

  return (
    <Panel
      title="Model check"
      status={s && statusPill(s, keyMissing)}
      description="Try a Claude model on hats whose purchase you confirmed, and see how often it names them right."
      help={
        <>
          <p>
            Each purchase you linked or kept is a photo whose model and colorway are on a
            receipt. A check sends some of those photos to the model you pick — the same request
            a real analysis sends — and counts how often its answer agrees: the model by the
            rule purchase matching uses, the colorway by name. &ldquo;Named&rdquo; counts the
            hats it gave any colorway for; naming none is better than naming a wrong one, since
            the app keeps no colorway rather than a wrong one.
          </p>
          <p>
            Every model is tried on the same hats, so runs compare like for like. Each hat is a
            paid analysis on your key; the cost shown uses Anthropic&rsquo;s list prices
            {s ? ` as of ${formatDateOnly(s.prices_as_of)}` : ''}. Nothing on any hat changes.
          </p>
        </>
      }
      footer={
        <>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => void run()}
            disabled={!s || s.running || start.isPending || keyMissing || hats === 0 || !modelId}
          >
            {s?.running ? 'Checking…' : start.isPending ? 'Starting…' : 'Run check'}
          </button>
          <ErrorNote of={start} className="w-100" />
        </>
      }
    >
      {status.isLoading && <Skeleton height={96} />}
      <ErrorNote of={status} what="Could not load model checks" className="mb-0" />
      {s && (
        <>
          <label className="form-label" htmlFor="model-check-model">Model to check</label>
          <select
            id="model-check-model"
            className="form-select mb-3"
            value={modelId}
            onChange={e => setChosen(e.target.value)}
            disabled={s.running}
          >
            {/* The current pick may be a model no longer listed (a custom
                id); it stays choosable rather than silently replaced. */}
            {!choices.some(m => m.id === modelId) && modelId && <option value={modelId}>{modelId}</option>}
            {choices.map(m => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
          <div className="form-label" id="model-check-size">Hats to try</div>
          <Segmented options={sizes} value={size} onChange={setSize} labelledBy="model-check-size" />
          <p className="hr-an-note mt-2">
            {s.eligible === 0
              ? 'No hat has a confirmed purchase yet. Link or keep one in Settings → Data → Purchase history.'
              : `${plural(s.eligible, 'hat')} with a confirmed purchase to choose from.`}
          </p>
          {s.runs.length > 0 && (
            <ul className="hr-rows is-stacked mt-3">
              {s.runs.map(r => (
                <li key={r.id}>
                  <span className="hr-row-text">
                    {r.model_name} · {plural(r.sample_size, 'hat')}
                    <span className="hr-row-sub">{scoreLine(r)}</span>
                    <span className="hr-row-sub">{runFacts(r)}</span>
                    {r.error && <span className="hr-row-sub hr-an-mc-miss">{r.error}</span>}
                    {openRun === r.id && <RunDetail runId={r.id} />}
                  </span>
                  <span className="hr-row-aside">
                    {runState(r)}
                    <button
                      type="button"
                      className="btn btn-outline-secondary btn-sm"
                      aria-expanded={openRun === r.id}
                      aria-label={`${openRun === r.id ? 'Hide' : 'Show'} each hat of the ${r.model_name} check`}
                      onClick={() => setOpenRun(openRun === r.id ? null : r.id)}
                    >
                      {openRun === r.id ? 'Hide' : 'Hats'}
                    </button>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </Panel>
  );
}
