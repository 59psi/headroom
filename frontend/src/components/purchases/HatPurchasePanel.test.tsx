/**
 * The hat page's Purchase panel: which order the hat came from, and the
 * place to choose it when the matcher could not — from the hat's side.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { renderWithProviders } from '../../test/utils';
import { hatFixture } from '../../test/fixtures';
import { apiFetch } from '../../api/client';
import { HatPurchasePanel } from './HatPurchasePanel';
import type { PurchaseRead } from '../../types';

vi.mock('../../api/client', async (importOriginal) => {
  const { stubAll } = await import('../../test/stubModule');
  return { ...stubAll(await importOriginal<object>()), apiFetch: vi.fn() };
});

const fetchMock = vi.mocked(apiFetch);

function route(handlers: Record<string, unknown>) {
  fetchMock.mockImplementation((path: string) => {
    for (const [needle, value] of Object.entries(handlers)) {
      if (path.includes(needle)) return Promise.resolve(value) as never;
    }
    return Promise.resolve([]) as never;
  });
}

const callsTo = (needle: string) => fetchMock.mock.calls.filter(([p]) => String(p).includes(needle));

const BASE = {
  link_confirmed_at: null, suspect: false, suspect_reason: null, accessory: false, hat: null,
  model_name: null, size: 'classic', quantity: 1, source: 'email',
};
const HAT_76 = {
  id: 76, display_id: 'A-030-02', model_name: 'Trenches Icon Hydro', artist_series: 'Have More Fun',
  colorway: 'Misty Trails', size: 'small', construction: 'HYDRO', created_at: null,
  photo_path: null, thumb_path: null,
};
const RECEIPT: PurchaseRead = {
  ...BASE, id: 21, order_ref: '2124958', order_date: '2026-09-09T00:00:00Z',
  item_title: 'Trenches Icon Hydro - Misty Trails', colorway: 'Misty Trails', price: 89, hat_id: null,
};
const ELSEWHERE: PurchaseRead = {
  ...BASE, id: 22, order_ref: '2117554', order_date: '2026-09-03T00:00:00Z',
  item_title: 'Trenches Icon Hydro - Watercolor Camo', colorway: 'Watercolor Camo', price: 89, hat_id: 30,
};
const OPTION = (p: PurchaseRead, extra: object = {}) => ({
  ...p, linked_hat_id: p.hat_id, linked_hat_display_id: p.hat_id ? 'D-023-03' : null,
  fits: true, score: 22, agrees: ['model', 'series', 'size'], ...extra,
});

describe('HatPurchasePanel', () => {
  beforeEach(() => vi.clearAllMocks());

  it('with nothing linked, says how many purchases on record fit', async () => {
    route({ '/purchases/for-hat/5': { linked: [], options: [OPTION(RECEIPT)] } });
    renderWithProviders(<HatPurchasePanel hat={hatFixture({ id: 5 })} />);
    expect(await screen.findByText(/No purchase linked/)).toHaveTextContent('one on record fits');
    expect(screen.getByRole('button', { name: 'Link a purchase…' })).toBeInTheDocument();
  });

  it('shows the linked purchase, and unlinks it', async () => {
    const user = userEvent.setup();
    route({ '/purchases/for-hat/5': { linked: [{ ...RECEIPT, hat_id: 5 }], options: [] } });
    renderWithProviders(<HatPurchasePanel hat={hatFixture({ id: 5 })} />);
    expect(await screen.findByText('Trenches Icon Hydro - Misty Trails')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /^Unlink Trenches Icon Hydro - Misty Trails/ }));
    await waitFor(() => expect(callsTo('/purchases/21/unmatch')).toHaveLength(1));
  });

  it('flags a suspect link, and its Unlink asks, then clears what it copied', async () => {
    const user = userEvent.setup();
    route({
      '/purchases/for-hat/76': {
        linked: [{ ...RECEIPT, hat_id: 76, hat: HAT_76, suspect: true, suspect_reason: 'series' }], options: [],
      },
    });
    renderWithProviders(<HatPurchasePanel hat={hatFixture({ id: 76, artist_series: 'Have More Fun' })} />);
    expect(await screen.findByText(/“Have More Fun” is nowhere on the receipt/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /^Unlink Trenches Icon Hydro - Misty Trails/ }));
    const dialog = await screen.findByRole('alertdialog');
    expect(dialog).toHaveTextContent(/colorway, price and purchase date .* are cleared too/);
    expect(callsTo('/purchases/21/unmatch')).toHaveLength(0);
    await user.click(within(dialog).getByRole('button', { name: 'Unlink' }));
    await waitFor(() => expect(callsTo('/purchases/21/unmatch?clear_copied=true')).toHaveLength(1));
  });

  it('a canceled rejection leaves the link alone', async () => {
    const user = userEvent.setup();
    route({
      '/purchases/for-hat/76': {
        linked: [{ ...RECEIPT, hat_id: 76, hat: HAT_76, suspect: true, suspect_reason: 'series' }], options: [],
      },
    });
    renderWithProviders(<HatPurchasePanel hat={hatFixture({ id: 76 })} />);
    await user.click(await screen.findByRole('button', { name: /^Unlink Trenches Icon Hydro - Misty Trails/ }));
    await user.click(within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull());
    expect(callsTo('/purchases/21/unmatch')).toHaveLength(0);
  });

  it('names the field that rules the link out — not always the series', async () => {
    route({
      '/purchases/for-hat/76': {
        linked: [{ ...RECEIPT, hat_id: 76, hat: HAT_76, suspect: true, suspect_reason: 'size' }], options: [],
      },
    });
    renderWithProviders(<HatPurchasePanel hat={hatFixture({ id: 76, artist_series: 'Have More Fun' })} />);
    expect(await screen.findByText(/The receipt says .*classic.*, and the hat says .*small/i)).toBeInTheDocument();
    expect(screen.queryByText(/nowhere on the receipt/)).toBeNull();
  });

  it('says so when the receipt is dated after the hat was added', async () => {
    // 2026-12-05: November receipts had been proposed for hats added in
    // August. Both dates are named, so the owner can see the rule's reason.
    route({
      '/purchases/for-hat/76': {
        linked: [{
          ...RECEIPT, order_date: '2026-11-16T00:00:00Z', hat_id: 76,
          hat: { ...HAT_76, created_at: '2026-08-17T04:48:11Z' }, suspect: true, suspect_reason: 'date',
        }],
        options: [],
      },
    });
    renderWithProviders(<HatPurchasePanel hat={hatFixture({ id: 76 })} />);
    const day = new Date(2026, 10, 16).toLocaleDateString();
    expect(await screen.findByText(
      new RegExp(`The receipt is dated ${day.replace(/[.*+?^${}()|[\]\\/]/g, '\\$&')}, after this hat was added on `),
    )).toBeInTheDocument();
  });

  it('keeps a suspect link you vouch for', async () => {
    const user = userEvent.setup();
    route({
      '/purchases/for-hat/76': {
        linked: [{ ...RECEIPT, hat_id: 76, hat: HAT_76, suspect: true, suspect_reason: 'series' }], options: [],
      },
    });
    renderWithProviders(<HatPurchasePanel hat={hatFixture({ id: 76 })} />);
    await user.click(await screen.findByRole('button', { name: /^Keep Trenches Icon Hydro - Misty Trails/ }));
    await waitFor(() => expect(callsTo('/purchases/21/confirm')).toHaveLength(1));
  });

  it('links the purchase you pick to this hat', async () => {
    const user = userEvent.setup();
    route({
      '/purchases/for-hat/5': { linked: [], options: [OPTION(RECEIPT)] },
      '/purchases/21/link': { hat_id: 5, wrote: ['colorway'], moved_from_hat_id: null, replaced_purchase_id: null },
    });
    renderWithProviders(<HatPurchasePanel hat={hatFixture({ id: 5, colorway: null })} />);
    await user.click(await screen.findByRole('button', { name: 'Link a purchase…' }));
    const dialog = await screen.findByRole('dialog', { name: 'Which purchase was this hat?' });
    await user.click(await within(dialog).findByRole('button', { name: /Misty Trails/ }));
    // The hat has no colorway, so there is nothing to choose between.
    expect(within(dialog).queryByRole('checkbox')).toBeNull();
    await user.click(within(dialog).getByRole('button', { name: 'Link this purchase' }));

    await waitFor(() => expect(callsTo('/purchases/21/link')).toHaveLength(1));
    const [, init] = callsTo('/purchases/21/link')[0];
    expect(JSON.parse(String((init as RequestInit).body))).toEqual({
      hat_id: 5, replace: false, receipt_colorway: false,
    });
  });

  it('offers the receipt the server suggests, and one tap links it', async () => {
    const user = userEvent.setup();
    route({
      '/purchases/for-hat/5': { linked: [], options: [OPTION(RECEIPT)], suggested_purchase_id: 21 },
      '/purchases/21/link': { hat_id: 5, wrote: ['colorway'], moved_from_hat_id: null, replaced_purchase_id: null },
    });
    renderWithProviders(<HatPurchasePanel hat={hatFixture({ id: 5, analysis_status: 'ok' })} />);
    expect(await screen.findByText('This may be the hat from:')).toBeInTheDocument();
    // The offer replaces the count line rather than sitting beside it.
    expect(screen.queryByText(/No purchase linked/)).toBeNull();
    await user.click(screen.getByRole('button', { name: 'Link Trenches Icon Hydro - Misty Trails to this hat' }));

    await waitFor(() => expect(callsTo('/purchases/21/link')).toHaveLength(1));
    const [, init] = callsTo('/purchases/21/link')[0];
    expect(JSON.parse(String((init as RequestInit).body))).toEqual({ hat_id: 5 });
  });

  it('“Not this one” puts the offer away, writes nothing, and leaves the full list', async () => {
    const user = userEvent.setup();
    route({ '/purchases/for-hat/5': { linked: [], options: [OPTION(RECEIPT)], suggested_purchase_id: 21 } });
    renderWithProviders(<HatPurchasePanel hat={hatFixture({ id: 5, analysis_status: 'ok' })} />);
    await user.click(await screen.findByRole('button', { name: 'Trenches Icon Hydro - Misty Trails is not this hat' }));
    expect(screen.queryByText('This may be the hat from:')).toBeNull();
    expect(screen.getByText(/No purchase linked/)).toHaveTextContent('one on record fits');
    expect(screen.getByRole('button', { name: 'Link a purchase…' })).toBeInTheDocument();
    expect(callsTo('/link')).toHaveLength(0);
  });

  it('waits for the analysis before asking — the offer is judged on its answer', async () => {
    route({ '/purchases/for-hat/5': { linked: [], options: [OPTION(RECEIPT)], suggested_purchase_id: 21 } });
    renderWithProviders(<HatPurchasePanel hat={hatFixture({ id: 5, analysis_status: 'pending' })} />);
    expect(await screen.findByText(/checked once the analysis finishes/)).toBeInTheDocument();
    expect(callsTo('/purchases/for-hat/')).toHaveLength(0);
  });

  it('asks again when an analysis lands, rather than keeping the answer from before it', async () => {
    route({ '/purchases/for-hat/5': { linked: [], options: [OPTION(RECEIPT)] } });
    const before = hatFixture({ id: 5, analysis_status: 'ok', analyzed_at: '2026-12-06T10:00:00Z' });
    const { rerender } = renderWithProviders(<HatPurchasePanel hat={before} />);
    await screen.findByText(/No purchase linked/);
    expect(callsTo('/purchases/for-hat/5')).toHaveLength(1);

    rerender(<HatPurchasePanel hat={{ ...before, colorway: 'Misty Trails', analyzed_at: '2026-12-06T10:01:00Z' }} />);
    await waitFor(() => expect(callsTo('/purchases/for-hat/5')).toHaveLength(2));
    // A re-render with nothing new asks nothing.
    rerender(<HatPurchasePanel hat={{ ...before, colorway: 'Misty Trails', analyzed_at: '2026-12-06T10:01:00Z' }} />);
    await new Promise(r => setTimeout(r, 20));
    expect(callsTo('/purchases/for-hat/5')).toHaveLength(2);
  });

  it('a purchase on another hat is offered, and choosing it says it moves', async () => {
    const user = userEvent.setup();
    route({ '/purchases/for-hat/5': { linked: [], options: [OPTION(ELSEWHERE)] } });
    renderWithProviders(<HatPurchasePanel hat={hatFixture({ id: 5 })} />);
    await user.click(await screen.findByRole('button', { name: 'Link a purchase…' }));
    const dialog = await screen.findByRole('dialog', { name: 'Which purchase was this hat?' });
    const row = await within(dialog).findByRole('button', { name: /Watercolor Camo/ });
    expect(row).toHaveTextContent(/On D-023-03 now/);
    await user.click(row);
    expect(dialog).toHaveTextContent(/Moves it off D-023-03/);
  });
});
