/**
 * Settings → Analysis → Model check: a Claude model tried on hats with
 * confirmed receipts. Every hat is a paid call, so the card must ask before
 * it starts one, and say what each finished run found and cost.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderWithProviders } from '../../test/utils';
import { apiFetch } from '../../api/client';
import { ModelCheckCard } from './ModelCheckCard';
import type { ModelCheckRunRead, ModelCheckStatus } from '../../types';

vi.mock('../../api/client', async (importOriginal) => {
  const { stubAll } = await import('../../test/stubModule');
  return { ...stubAll(await importOriginal<object>()), apiFetch: vi.fn() };
});

const fetchMock = vi.mocked(apiFetch);

/** First needle that "METHOD path" contains wins — list the longer paths first. */
function route(handlers: [string, unknown][]) {
  fetchMock.mockImplementation((path: string, init?: RequestInit) => {
    const call = `${init?.method ?? 'GET'} ${path}`;
    for (const [needle, value] of handlers) {
      if (call.includes(needle)) return Promise.resolve(value) as never;
    }
    return Promise.resolve([]) as never;
  });
}

const callsTo = (needle: string, method?: string) => fetchMock.mock.calls.filter(([p, init]) =>
  String(p).includes(needle) && (method === undefined || (init as RequestInit | undefined)?.method === method));

const MODELS = {
  default_model_id: 'claude-sonnet-5-5', live: false, checked_at: null, live_error: null,
  models: [
    { id: 'claude-sonnet-5-5', name: 'Claude Sonnet 5.5', status: 'current', available: null },
    { id: 'claude-haiku-5-5', name: 'Claude Haiku 5.5', status: 'current', available: null },
    { id: 'claude-sonnet-4-5', name: 'Claude Sonnet 4.5', status: 'retired', available: null },
  ],
};
const MODEL = { model_id: 'claude-sonnet-5-5', source: 'default', default_model_id: 'claude-sonnet-5-5' };
const KEY = { configured: true, masked: 'sk-…abcd', source: 'database' };

const RUN: ModelCheckRunRead = {
  id: 7, model_id: 'claude-haiku-5-5', model_name: 'Claude Haiku 5.5', status: 'done',
  started_at: '2026-12-06T18:00:00Z', finished_at: '2026-12-06T18:01:00Z', sample_size: 10,
  done: 10, errors: 0, model_right: 9, colorway_right: 6, colorway_named: 8,
  avg_seconds: 3.24, cost_total: 0.0071, cost_per_hat: 0.00071, error: null,
};

function status(over: Partial<ModelCheckStatus> = {}): ModelCheckStatus {
  return { running: false, eligible: 98, sample_sizes: [5, 10, 20], prices_as_of: '2026-11-03', runs: [RUN], ...over };
}

function standard(st: ModelCheckStatus = status(), extra: [string, unknown][] = []) {
  route([
    ...extra,
    ['/api/admin/model-check/7', {
      ...RUN,
      hats: [
        { hat_id: 12, purchase_id: 40, thumb_path: 'hats/thumbs/a.webp', receipt_title: 'Trenches Icon Hydro - Primaries',
          receipt_model: 'Trenches Icon Hydro', receipt_colorway: 'Primaries', answer_model: 'Trenches Icon Hydro',
          answer_colorway: 'Primaries', model_right: true, colorway_right: true, seconds: 3.1, cost: 0.0007,
          input_tokens: 900, output_tokens: 400, cache_read_tokens: 3000, cache_write_tokens: 0, error: null },
        { hat_id: 13, purchase_id: 41, thumb_path: null, receipt_title: 'Odysea Hydro - Navy',
          receipt_model: 'Odysea Hydro', receipt_colorway: 'Navy', answer_model: 'Coronado Hydro',
          answer_colorway: null, model_right: false, colorway_right: null, seconds: 3.4, cost: 0.0007,
          input_tokens: 900, output_tokens: 400, cache_read_tokens: 3000, cache_write_tokens: 0, error: null },
      ],
    }],
    ['/api/admin/model-check', st],
    ['/api/settings/models', MODELS],
    ['/api/settings/model', MODEL],
    ['/api/settings/api-key', KEY],
  ]);
}

describe('ModelCheckCard', () => {
  beforeEach(() => vi.clearAllMocks());

  it('says what each run found, how long it took and what it cost', async () => {
    standard();
    renderWithProviders(<ModelCheckCard />);
    expect(await screen.findByText('Claude Haiku 5.5 · 10 hats')).toBeInTheDocument();
    expect(screen.getByText('model right on 9 of 10 · colorway 6 of 10 (8 named)')).toBeInTheDocument();
    expect(screen.getByText(/3\.2 s a hat · \$0\.00071 a hat · \$0\.0071 in all/)).toBeInTheDocument();
    expect(screen.getByText('Ready')).toBeInTheDocument();
  });

  it('opens a run hat by hat: the receipt, the answer, and which half was wrong', async () => {
    const user = userEvent.setup();
    standard();
    renderWithProviders(<ModelCheckCard />);
    await user.click(await screen.findByRole('button', { name: 'Show each hat of the Claude Haiku 5.5 check' }));
    expect(await screen.findByRole('link', { name: 'Odysea Hydro - Navy' })).toHaveAttribute('href', '/hats/13');
    expect(screen.getByText('Said Coronado Hydro')).toBeInTheDocument();
    expect(screen.getByText('model wrong · no colorway named')).toBeInTheDocument();
    expect(screen.getByText('model right · colorway right')).toBeInTheDocument();
  });

  it('asks before spending, and a no starts nothing', async () => {
    const user = userEvent.setup();
    standard();
    renderWithProviders(<ModelCheckCard />);
    await user.click(await screen.findByRole('button', { name: 'Run check' }));
    const dialog = await screen.findByRole('dialog', { name: 'Check Claude Sonnet 5.5 on 10 hats?' });
    expect(dialog).toHaveTextContent(/each is a paid analysis/);
    expect(dialog).toHaveTextContent(/nothing on the hats changes/);
    await user.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(callsTo('/api/admin/model-check', 'POST')).toHaveLength(0);
  });

  it('runs the model and size you pick once you say yes', async () => {
    const user = userEvent.setup();
    standard();
    renderWithProviders(<ModelCheckCard />);
    await screen.findByText('Claude Haiku 5.5 · 10 hats');
    // Retired models are not offered: Anthropic answers them with a 404.
    const select = screen.getByRole('combobox', { name: 'Model to check' });
    expect(within(select).queryByRole('option', { name: 'Claude Sonnet 4.5' })).toBeNull();
    await user.selectOptions(select, 'claude-haiku-5-5');
    await user.click(screen.getByRole('button', { name: '5' }));
    standard(status(), [['POST /api/admin/model-check', { run_id: 8, sample_size: 5 }]]);
    await user.click(screen.getByRole('button', { name: 'Run check' }));
    await user.click(within(await screen.findByRole('dialog', { name: 'Check Claude Haiku 5.5 on 5 hats?' }))
      .getByRole('button', { name: 'Run check' }));
    await waitFor(() => expect(callsTo('/api/admin/model-check', 'POST')).toHaveLength(1));
    const [, init] = callsTo('/api/admin/model-check', 'POST')[0];
    expect(JSON.parse(String((init as RequestInit).body))).toEqual({ model_id: 'claude-haiku-5-5', sample_size: 5 });
  });

  it('cannot start without a key, or with no confirmed purchases to score against', async () => {
    standard(status({ eligible: 0, runs: [] }));
    renderWithProviders(<ModelCheckCard />);
    expect(await screen.findByText(/No hat has a confirmed purchase yet/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Run check' })).toBeDisabled();
    expect(screen.getByText('No receipts')).toBeInTheDocument();
  });

  it('shows a run in progress, and one the app restarted during', async () => {
    standard(status({
      running: true,
      runs: [
        { ...RUN, id: 9, status: 'running', done: 4, sample_size: 20 },
        { ...RUN, id: 7, status: 'interrupted' },
      ],
    }));
    renderWithProviders(<ModelCheckCard />);
    expect(await screen.findByText('4 of 20')).toBeInTheDocument();
    expect(screen.getByText('Interrupted')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Checking…' })).toBeDisabled();
  });
});
