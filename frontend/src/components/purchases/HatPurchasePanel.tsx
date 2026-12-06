import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { purchasesForHat } from '../../api/purchases';
import { Panel } from '../ui/Panel';
import { ErrorNote } from '../common/ErrorNote';
import { qk } from '../../lib/queryKeys';
import { useHatLabels } from '../../lib/labels';
import type { HatRead } from '../../types';
import { LinkPurchaseDialog } from './LinkPurchaseDialog';
import { receiptLine, suspectWhy } from './receipt';
import { useKeepLink, useLinkPurchase, useUnlinkPurchase } from './usePurchaseLinks';

/**
 * The order this hat came from, on the hat's own page — and the place to
 * say which one it was when the matcher could not. Linking fills in what you
 * paid, when, and the colorway, but only where the hat has none.
 *
 * A hat with no purchase may be OFFERED one: the server names a single free
 * receipt with evidence beyond the model (`suggested_purchase_id`), and one
 * tap links it — the same owner's link the full list makes. Nothing links
 * on its own; the matcher's record on this shelf (84 of 108 series links
 * wrong once) is why a person confirms.
 */
export function HatPurchasePanel({ hat }: { hat: HatRead }) {
  const labels = useHatLabels();
  const qc = useQueryClient();
  const [picking, setPicking] = useState(false);
  // "Not this one" hides the offer until the page is left — the full list
  // stays one tap away, and nothing is written for a no.
  const [declined, setDeclined] = useState<number | null>(null);
  const purchases = useQuery({
    queryKey: qk.admin.hatPurchases(hat.id),
    queryFn: () => purchasesForHat(hat.id),
    // The offer is judged against the hat's ANALYZED model and colorway, so
    // it waits for the analysis: asked while a new hat is still pending, the
    // server would answer for a hat with neither.
    enabled: hat.analysis_status !== 'pending',
  });
  // …and asks again when an analysis lands. Re-enabling alone is not enough:
  // a re-analysis takes ~15 s, inside the 30 s staleTime, so the answer from
  // before it would stand. The first run is the mount, which already fetches.
  const analyzedAt = useRef(hat.analyzed_at);
  useEffect(() => {
    if (analyzedAt.current === hat.analyzed_at) return;
    analyzedAt.current = hat.analyzed_at;
    void qc.invalidateQueries({ queryKey: qk.admin.hatPurchases(hat.id) });
  }, [hat.analyzed_at, hat.id, qc]);
  // A suspect link's Unlink is the review list's: it asks, then clears what
  // the link copied onto this hat (see `useUnlinkPurchase`).
  const { unlink, mutation: unlinking } = useUnlinkPurchase();
  const keep = useKeepLink();
  const link = useLinkPurchase(() => {});

  const linked = purchases.data?.linked ?? [];
  const likely = (purchases.data?.options ?? []).filter(o => o.fits).length;
  const suggestedId = purchases.data?.suggested_purchase_id ?? null;
  const offer = linked.length === 0 && suggestedId != null && suggestedId !== declined
    ? purchases.data?.options.find(o => o.id === suggestedId) ?? null
    : null;

  return (
    <Panel
      title="Purchase"
      actions={purchases.isSuccess && (
        <button type="button" className="btn btn-outline-secondary btn-sm" onClick={() => setPicking(true)}>
          {linked.length > 0 ? 'Change…' : 'Link a purchase…'}
        </button>
      )}
    >
      <ErrorNote of={[purchases, unlinking, keep, link]} className="mb-2" />
      {hat.analysis_status === 'pending' && !purchases.isSuccess && (
        <p className="text-secondary small mb-0">Your purchases are checked once the analysis finishes.</p>
      )}
      {purchases.isSuccess && offer && (
        <div className="hr-purchase-offer">
          <p className="small mb-1">This may be the hat from:</p>
          <ul className="hr-rows is-stacked">
            <li>
              <span className="hr-row-text">
                {offer.item_title}
                <span className="hr-row-sub">{receiptLine(offer, labels.size)}</span>
              </span>
              <span className="hr-row-aside">
                <button
                  type="button"
                  className="btn btn-primary btn-sm"
                  aria-label={`Link ${offer.item_title} to this hat`}
                  disabled={link.isPending}
                  onClick={() => link.mutate({
                    purchaseId: offer.id,
                    link: { hat_id: hat.id },
                    done: 'Purchase linked',
                  })}
                >
                  {link.isPending ? 'Linking…' : 'Link it'}
                </button>
                <button
                  type="button"
                  className="btn btn-outline-secondary btn-sm"
                  aria-label={`${offer.item_title} is not this hat`}
                  disabled={link.isPending}
                  onClick={() => setDeclined(offer.id)}
                >
                  Not this one
                </button>
              </span>
            </li>
          </ul>
        </div>
      )}
      {purchases.isSuccess && !offer && (linked.length === 0 ? (
        <p className="text-secondary small mb-0">
          No purchase linked
          {likely > 0 && <> — {likely === 1 ? 'one on record fits' : `${likely} on record fit`} this hat</>}.
        </p>
      ) : (
        <ul className="hr-rows is-stacked">
          {linked.map(p => (
            <li key={p.id}>
              <span className="hr-row-text">
                {p.item_title}
                <span className="hr-row-sub">{receiptLine(p, labels.size)}</span>
                {p.suspect && (
                  <span className="hr-row-sub hr-pick-warn small">
                    Earlier matching linked this, and the current rules disagree.{' '}
                    {suspectWhy(p, labels.size)} Check it.
                  </span>
                )}
              </span>
              <span className="hr-row-aside">
                {p.suspect && (
                  <button
                    type="button"
                    className="btn btn-outline-secondary btn-sm"
                    aria-label={`Keep ${p.item_title} on this hat`}
                    disabled={keep.isPending}
                    onClick={() => keep.mutate(p.id)}
                  >
                    Keep
                  </button>
                )}
                <button
                  type="button"
                  className={`btn btn-sm ${p.suspect ? 'btn-outline-danger' : 'btn-outline-secondary'}`}
                  aria-label={`Unlink ${p.item_title} from this hat`}
                  disabled={unlinking.isPending}
                  onClick={() => void unlink(p)}
                >
                  Unlink
                </button>
              </span>
            </li>
          ))}
        </ul>
      ))}
      {picking && <LinkPurchaseDialog hat={hat} onClose={() => setPicking(false)} />}
    </Panel>
  );
}
