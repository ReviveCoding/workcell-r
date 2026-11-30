"""Bounded RGB-D scheduling, independent of ORB tracking internals.

The simulator reuses observed service times as exogenous inputs. It does not
predict new poses, tracking state, map changes, or tracking recovery.
"""
from __future__ import annotations
from dataclasses import dataclass
import math
import numpy as np


@dataclass(frozen=True)
class QueueConfig:
    policy: str = 'fresh_gap'
    decoded_capacity: int = 3
    freshness_s: float = .2
    max_capture_gap_s: float = .10
    unstable_capture_gap_s: float = .05
    overlap_decode: bool = True

    def __post_init__(self):
        if self.policy not in ('fifo', 'latest', 'fresh_gap'):
            raise ValueError('Unknown queue policy')
        if self.decoded_capacity < 1:
            raise ValueError('Positive decoded capacity required')
        if any(not math.isfinite(x) or x <= 0 for x in
               (self.freshness_s, self.max_capture_gap_s, self.unstable_capture_gap_s)):
            raise ValueError('Positive timing limits required')


def choose_index(captures, available, now, last_capture, *, config, unstable=False):
    """Return a ready-list offset. Only already available decoded frames enter.

    Fresh-gap tries to preserve the largest useful step no larger than the
    declared capture gap. If that frame is stale it explicitly chooses freshness
    and records the unavoidable gap; it never pretends both targets were met.
    No future tracking result is used by this function.
    """
    captures = np.asarray(captures, float)
    available = np.asarray(available, float)
    if len(captures) == 0 or len(captures) != len(available):
        raise ValueError('A nonempty matched ready list is required')
    if not np.isfinite(captures).all() or not np.isfinite(available).all():
        raise ValueError('Nonfinite queue time')
    if np.any(np.diff(captures) <= 0) or np.any(available > now + 1e-12):
        raise ValueError('Future or unordered ready input')
    if last_capture is not None and captures[0] <= last_capture:
        raise ValueError('Old frame reinsertion')
    if config.policy == 'fifo' or len(captures) == 1:
        return 0, 'fifo' if config.policy == 'fifo' else 'only_ready'
    if config.policy == 'latest' or last_capture is None:
        return len(captures)-1, 'latest' if config.policy == 'latest' else 'initial_latest'
    gap = config.unstable_capture_gap_s if unstable else config.max_capture_gap_s
    within = np.flatnonzero(captures-last_capture <= gap+1e-12)
    if len(within):
        idx = int(within[-1])
        if now-captures[idx] <= config.freshness_s:
            return idx, 'fresh_within_capture_gap'
    return len(captures)-1, 'freshness_fallback_gap_unavoidable'


def simulate_service_trace(captures, releases, decode_times, tracking_times, config=QueueConfig()):
    """Two-worker discrete-event replay with a finite decoded queue.

    Metadata can be known ahead of time; image decode cannot start before the
    max(RGB, depth) release. Decoder backpressure keeps at most capacity decoded
    frames plus one in-flight decode and one in-flight tracking frame. Tracking
    never runs concurrently with another tracking call.
    """
    capture, release, decode, track = [np.asarray(x, float) for x in
                                      (captures, releases, decode_times, tracking_times)]
    n = len(capture)
    if not n or any(len(x) != n for x in (release, decode, track)):
        raise ValueError('Matched nonempty service arrays required')
    if not all(np.isfinite(x).all() for x in (capture, release, decode, track)):
        raise ValueError('Nonfinite service input')
    if np.any(np.diff(capture) <= 0) or np.any(np.diff(release) < 0):
        raise ValueError('Sensor times must increase')
    if np.any(release < capture-1e-9) or np.any(decode < 0) or np.any(track < 0):
        raise ValueError('Invalid release/service time')
    now = max(0., float(release[0])); next_input = 0; last_capture = None
    decoding = None; tracking = None; ready = []; rows = []; drops = []
    decode_events = []; maximum_ready = 0

    while next_input < n or decoding is not None or tracking is not None or ready:
        # Finish work first so same-time availability is usable.
        if decoding is not None and decoding['end'] <= now+1e-12:
            ready.append(decoding)
            decoding = None
            maximum_ready = max(maximum_ready, len(ready))
        if tracking is not None and tracking['end'] <= now+1e-12:
            rows.append(tracking)
            tracking = None

        if tracking is None and ready:
            j, reason = choose_index([capture[x['i']] for x in ready],
                [x['end'] for x in ready], now, last_capture, config=config)
            for dropped in ready[:j]:
                drops.append({'input_index': dropped['i'], 'at': now, 'reason': 'superseded_decoded'})
            item = ready[j]; ready = ready[j+1:]; i = item['i']
            gap = None if last_capture is None else float(capture[i]-last_capture)
            last_capture = float(capture[i])
            tracking = {'input_index':i, 'captured_at':float(capture[i]), 'release_at':float(release[i]),
                'decode_start':item['start'], 'decode_end':item['end'], 'track_start':now,
                'end':float(now+track[i]), 'availability_s':float(now+track[i]),
                'age_s':float(now+track[i]-capture[i]), 'capture_gap_s':gap, 'queue_reason':reason}

        # Bounded non-dropping decoded FIFO with input selection before decode.
        # latest/fresh-gap may skip released inputs only; no future file is read.
        can_decode = config.overlap_decode or tracking is None
        if decoding is None and next_input < n and len(ready) < config.decoded_capacity and can_decode:
            if release[next_input] <= now+1e-12:
                end_index = int(np.searchsorted(release, now+1e-12, side='right'))
                j, reason = choose_index(capture[next_input:end_index], release[next_input:end_index],
                    now, last_capture, config=config)
                selected = next_input+j
                for k in range(next_input, selected):
                    drops.append({'input_index':k, 'at':now, 'reason':'superseded_released_input'})
                decoding = {'i':selected, 'start':now, 'end':float(now+decode[selected])}
                decode_events.append({'input_index':selected,'release_at':float(release[selected]),
                                      'decode_start':now,'decode_end':decoding['end']})
                next_input = selected+1
        events = []
        if decoding is not None: events.append(decoding['end'])
        if tracking is not None: events.append(tracking['end'])
        if (next_input<n and decoding is None and len(ready)<config.decoded_capacity
                and (config.overlap_decode or tracking is None)):
            events.append(max(now, float(release[next_input])))
        if not events:
            if ready: continue
            break
        nxt = min(events)
        if nxt < now-1e-10: raise AssertionError('Event clock reversal')
        now = max(now, nxt)

    tracked = [r['input_index'] for r in rows]
    dropped = [r['input_index'] for r in drops]
    if sorted(tracked+dropped) != list(range(n)) or len(set(tracked+dropped)) != n:
        raise AssertionError('Input accounting error')
    if any(a>=b for a,b in zip(tracked,tracked[1:])): raise AssertionError('Nonmonotone tracking')
    if maximum_ready>config.decoded_capacity: raise AssertionError('Queue capacity violated')
    ages=np.array([r['age_s'] for r in rows]); gaps=np.array([r['capture_gap_s'] for r in rows[1:]])
    start = float(capture[0]); end = float(capture[-1]); grid = np.arange(start,end+1e-12,.05)
    fresh=0; cursor=0; latest=None
    for t in grid:
        while cursor<len(rows) and rows[cursor]['availability_s']<=t+1e-12:
            latest=rows[cursor];cursor+=1
        fresh+=int(latest is not None and t-latest['captured_at']<=config.freshness_s+1e-12)
    metrics={'input_frames':n,'processed_frames':len(rows),'dropped_frames':len(drops),
        'publication_age_p50_s':float(np.quantile(ages,.5)), 'publication_age_p95_s':float(np.quantile(ages,.95)),
        'publication_age_p99_s':float(np.quantile(ages,.99)), 'fresh_publications':int((ages<=config.freshness_s).sum()),
        'freshness_decision_numerator':fresh,'freshness_decision_denominator':len(grid),
        'freshness_decision_fraction':fresh/len(grid),'capture_gap_p95_s':float(np.quantile(gaps,.95)) if len(gaps) else None,
        'capture_gap_max_s':float(gaps.max()) if len(gaps) else None,
        'capture_gap_limit_exceedances':int((gaps>config.max_capture_gap_s+1e-12).sum()),
        'decoded_queue_high_water':maximum_ready,'max_decoded_or_inflight_bound':config.decoded_capacity+2,
        'until_last_publication_s':float(rows[-1]['availability_s']),
        'tracking_quality_recomputed':False,'tracking_state_used':False,
        'scope':'counterfactual_queue_timing_with_exogenous_observed_service_times_not_native_SLAM'}
    return {'metrics':metrics,'publications':rows,'drops':drops,'decode_events':decode_events}
