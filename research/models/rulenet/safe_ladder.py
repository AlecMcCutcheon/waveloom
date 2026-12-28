#!/usr/bin/env python3
"""Conservative fallback and small safe candidate ladder (R8-08).

Implements research/experiments/safe-ladder-predeclared-20261228.md.
Validation-only, exploratory, no training. Audio and caches stay outside git.
Run selfcheck before evaluation; evaluate only after protocol and code commit.
"""
import os, sys, json, math, time, argparse, subprocess
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import train_rulenet as TR
import audio_eval as AE

SR, WIN, HOP, NB, BF = TR.SR, TR.WIN, TR.HOP, TR.N_BANDS, TR.BLOCK_FRAMES
F20 = TR.BIN20
SEED = 20261228
BOOT_RESAMPLES = 2000
LOW_CENTER_HZ = 250.0
HIGH_CENTER_HZ = 4000.0
TIER_LOW_DB = 1.0
TIER_HIGH_DB = 3.0
FAIL_TRACK_SNR = -0.50
FAIL_TRACK_LSD = 0.020
FAIL_GROUP_SNR = -0.25
FAIL_GROUP_LSD = 0.010
BOTH_WINS_MIN = 15
DEFAULT_OPEN_RAW = '/tmp/waveloom-open-audio/raw'
DEFAULT_OPEN_CACHE = '/tmp/waveloom-agents/rule-refine/cache/open'
DEFAULT_EXTRA_RAW = '/tmp/waveloom-model/extra-combined'
DEFAULT_EXTRA_CACHE = '/tmp/waveloom-musopen/cache'
PROTOCOL = 'research/experiments/safe-ladder-predeclared-20261228.md'
DEFAULT_RESULTS = os.path.join(TR.REPO, 'research/experiments/safe-ladder-results.json')
DEFAULT_REPORT = os.path.join(TR.REPO, 'research/experiments/safe-ladder.md')
LOG = lambda *a: print(f'[{time.strftime("%H:%M:%S")}]', *a, flush=True)

_CENTERS = np.sqrt(TR.EDGES[:-1] * TR.EDGES[1:])
_LOW_MASK = _CENTERS < LOW_CENTER_HZ
_HIGH_MASK = _CENTERS >= HIGH_CENTER_HZ
assert int(_LOW_MASK.sum()) == 12 and int(_HIGH_MASK.sum()) == 7


def build_profiles():
    """Fixed profiles from fusion_ladder(include_lowband=False), unchanged."""
    ladder = {name: (np.asarray(r, dtype=np.float64), float(beta))
              for name, r, beta in TR.fusion_ladder(include_lowband=False)}
    profiles = {
        'rule': {'r': np.zeros(NB, dtype=np.float64), 'beta': 0.0},
        'fc4000': {'r': ladder['fc4000'][0].copy(), 'beta': 0.0},
        'meta5': {'r': ladder['meta5'][0].copy(), 'beta': 0.0},
        'spectral_average': {'r': np.zeros(NB, dtype=np.float64), 'beta': 1.0},
    }
    for name, p in profiles.items():
        assert p['r'].shape == (NB,), (name, p['r'].shape)
        assert np.isfinite(p['r']).all(), name
        assert float(np.max(np.abs(p['r']))) <= 2.5 + 1e-12, name
        assert 0.0 <= p['beta'] <= 1.0, name
    return profiles


def band_energies_from_spec(sp):
    """Sum STFT power per geometric band over channels/frames, <=20 kHz."""
    p_bin = (sp.real.astype(np.float64) ** 2 + sp.imag.astype(np.float64) ** 2).sum(axis=(0, 1))[:F20]
    return np.bincount(TR.BAND_OF_BIN[:F20], weights=p_bin, minlength=NB).astype(np.float64)


def confidence_from_energies(e_aac, e_opus):
    e_aac = np.asarray(e_aac, dtype=np.float64)
    e_opus = np.asarray(e_opus, dtype=np.float64)
    assert e_aac.shape == (NB,) and e_opus.shape == (NB,)
    emax = max(float(e_aac.max()), float(e_opus.max()), 1e-20)
    eps = max(1e-6 * emax, 1e-20)
    delta = 10.0 * np.log10((e_aac + eps) / (e_opus + eps))
    delta = np.clip(delta, -12.0, 12.0)
    delta_low = float(np.mean(delta[_LOW_MASK]))
    delta_high = float(np.mean(delta[_HIGH_MASK]))
    score = delta_low - delta_high
    return {
        'score_db': float(score),
        'delta_low_db': delta_low,
        'delta_high_db': delta_high,
        'delta_bands_db': [round(float(x), 4) for x in delta],
    }


def confidence_score(td):
    """Reference-free confidence score from aligned copy STFTs only."""
    ea = band_energies_from_spec(td.sp1)
    eo = band_energies_from_spec(td.sp2)
    return confidence_from_energies(ea, eo)


def select_gate_three(score):
    if score < TIER_LOW_DB:
        return 'rule'
    if score < TIER_HIGH_DB:
        return 'fc4000'
    return 'meta5'


def select_gate_fc4000_only(score):
    return 'rule' if score < TIER_LOW_DB else 'fc4000'


def select_gate_meta5_only(score):
    return 'rule' if score < TIER_HIGH_DB else 'meta5'


def _const_r_blocks(r_band, nf):
    K = (nf + BF - 1) // BF
    return np.repeat(np.asarray(r_band, dtype=np.float32)[:, None], K, axis=1)


def _profile_spec(td, profile):
    r_blocks = _const_r_blocks(profile['r'], td.sp1.shape[1])
    beta = np.full_like(r_blocks, float(profile['beta']), dtype=np.float32)
    return AE.fuse_spectral_mode(r_blocks, beta, td.sp1, td.sp2, BF)


def _true_peak_fields(x):
    """4x FFT-upsampled true peak (linear), sample peak and clipped share."""
    x = np.asarray(x, dtype=np.float32)
    if x.size == 0:
        return {'peak_dbfs': -240.0, 'true_peak_dbfs': -240.0, 'clipped_share_gt_099': 0.0}
    peak = float(np.max(np.abs(x)))
    clipped = float(np.mean(np.abs(x) > 0.99))
    M = 4 * x.shape[0]
    tp = peak
    for ch in range(x.shape[1]):
        X = np.fft.rfft(x[:, ch].astype(np.float64))
        Y = np.zeros(M // 2 + 1, dtype=np.complex128)
        Y[:len(X)] = X
        y = np.fft.irfft(Y, n=M) * 4.0
        tp = max(tp, float(np.max(np.abs(y))))
    return {'peak_dbfs': float(20.0 * math.log10(max(peak, 1e-12))),
            'true_peak_dbfs': float(20.0 * math.log10(max(tp, 1e-12))),
            'clipped_share_gt_099': clipped}


def _eval_spec(td, spec):
    snr, lsd = td.evaluate_spec(spec)
    out = np.empty((td.n_out, 2), dtype=np.float32)
    out[:, 0] = td.istft(spec[0])
    out[:, 1] = td.istft(spec[1])
    res = {'snr': float(snr), 'lsd': float(lsd)}
    res.update(_true_peak_fields(out))
    return res


def _weighted_blend_np(s1, s2, w1_bins):
    m1 = np.abs(s1)
    m2 = np.abs(s2)
    W1 = w1_bins[None, None, :].astype(np.float32)
    denom = W1 * m1 + m2
    out_mag = np.where(denom > 1e-12, (W1 * m1 * m1 + m2 * m2) / np.maximum(denom, 1e-12), 0.0).astype(np.float32)
    phase_vec = W1 * s1 + s2
    pm = np.abs(phase_vec)
    fallback = np.where(m1 >= m2, s1, s2)
    fb_unit = fallback / np.maximum(np.abs(fallback), 1e-12)
    unit = np.where(pm > 1e-6, phase_vec / np.maximum(pm, 1e-12), fb_unit)
    return (unit * out_mag).astype(np.complex64)


def check_c7(td):
    nf = td.sp1.shape[2]
    ones = np.ones(nf, np.float32)
    b0 = td.blend_spectral(ones, ones)
    K = (td.sp1.shape[1] + BF - 1) // BF
    z = np.zeros((NB, K), np.float32)
    c7 = td.blend_spectral_multi(z, z, BF)
    return {'snr_abs_diff_db': abs(float(c7[0] - b0[0])),
            'lsd_abs_diff_db': abs(float(c7[1] - b0[1])),
            'passed': bool(abs(c7[0] - b0[0]) <= 1e-6 and abs(c7[1] - b0[1]) <= 1e-6)}


def check_c8(td, profile, max_frames=64, seed=SEED):
    r = np.asarray(profile['r'], np.float32)
    K = (td.sp1.shape[1] + BF - 1) // BF
    r_blocks = np.repeat(r[:, None], K, axis=1)
    beta = np.zeros((NB, K), np.float32)
    spec = AE.fuse_spectral_mode(r_blocks, beta, td.sp1, td.sp2, BF)
    m1 = np.abs(td.sp1); m2 = np.abs(td.sp2); mo = np.abs(spec)
    excess = np.maximum(0.0, np.maximum(mo - np.maximum(m1, m2), np.minimum(m1, m2) - mo))
    max_excess = float(np.max(excess))
    rng = np.random.default_rng(seed)
    nf_frames = td.sp1.shape[1]
    nf_bins = td.sp1.shape[2]
    max_blend_err = 0.0
    for t in rng.choice(nf_frames, size=min(max_frames, nf_frames), replace=False):
        blk = min(int(t) // BF, K - 1)
        w1_band = np.exp(np.clip(r, -2.5, 2.5)).astype(np.float32)
        w1_bins = w1_band[AE.BAND_OF_BIN[:nf_bins]]
        exp = _weighted_blend_np(td.sp1[:, t, :], td.sp2[:, t, :], w1_bins)
        max_blend_err = max(max_blend_err, float(np.max(np.abs(exp - spec[:, t, :]))))
    return {'max_magnitude_excess': max_excess,
            'max_blend_abs_error': float(max_blend_err),
            'passed': bool(max_excess <= 1e-6 and max_blend_err <= 1e-5)}


def synthetic_track(seed=SEED, seconds=1.0):
    rng = np.random.default_rng(seed)
    n = int(round(seconds * SR))
    t = np.arange(n, dtype=np.float64) / SR
    ref = np.stack([
        0.20 * np.sin(2.0 * np.pi * 220.0 * t) + 0.08 * np.sin(2.0 * np.pi * 5200.0 * t) + 0.03 * rng.standard_normal(n),
        0.18 * np.sin(2.0 * np.pi * 330.0 * t) + 0.06 * np.sin(2.0 * np.pi * 9000.0 * t) + 0.03 * rng.standard_normal(n),
    ], axis=1).astype(np.float32)
    aac = (ref + 0.004 * rng.standard_normal(ref.shape)).astype(np.float32)
    # Make Opus weaker in low energy and stronger in high energy for a non-zero score.
    opus = (ref + 0.004 * rng.standard_normal(ref.shape)).astype(np.float32)
    return AE.TrackData('synthetic_selfcheck', ref, aac, opus, {'group': 'synthetic'})


def run_selfcheck():
    t0 = time.time()
    profiles = build_profiles()
    profiles2 = build_profiles()
    profile_deterministic = all(np.array_equal(profiles[k]['r'], profiles2[k]['r'])
                                and profiles[k]['beta'] == profiles2[k]['beta']
                                for k in profiles)
    td = synthetic_track()
    c7 = check_c7(td)
    c8 = {}
    for name in ('rule', 'fc4000', 'meta5'):
        c8[name] = check_c8(td, profiles[name])
    c8_all = all(v['passed'] for v in c8.values())
    score1 = confidence_score(td)
    score2 = confidence_score(td)
    score_deterministic = (score1['score_db'] == score2['score_db']
                           and score1['delta_bands_db'] == score2['delta_bands_db'])
    gate_cases = [
        (-5.0, 'rule'), (0.0, 'rule'), (0.999, 'rule'),
        (1.0, 'fc4000'), (2.999, 'fc4000'),
        (3.0, 'meta5'), (10.0, 'meta5'),
    ]
    gate_expected = all(select_gate_three(s) == exp for s, exp in gate_cases)
    fc_only_cases = [(-1.0, 'rule'), (0.999, 'rule'), (1.0, 'fc4000'), (5.0, 'fc4000')]
    meta_only_cases = [(-1.0, 'rule'), (2.999, 'rule'), (3.0, 'meta5'), (5.0, 'meta5')]
    single_gates_expected = (
        all(select_gate_fc4000_only(s) == exp for s, exp in fc_only_cases)
        and all(select_gate_meta5_only(s) == exp for s, exp in meta_only_cases)
    )
    profile_stats = {}
    for name, p in profiles.items():
        profile_stats[name] = {
            'shape': list(p['r'].shape),
            'beta': p['beta'],
            'min_r': round(float(p['r'].min()), 6),
            'max_r': round(float(p['r'].max()), 6),
            'max_abs_r': round(float(np.max(np.abs(p['r']))), 6),
        }
    out = {
        'protocol': PROTOCOL,
        'seed': SEED,
        'synthetic_only': True,
        'validation_metrics_computed': False,
        'profile_deterministic': bool(profile_deterministic),
        'score_deterministic': bool(score_deterministic),
        'gate_logic_expected': bool(gate_expected and single_gates_expected),
        'C7_zero': c7,
        'C8_safety_bounds': {'profiles': c8, 'all_passed': bool(c8_all)},
        'profiles': profile_stats,
        'example_confidence_score_db': round(float(score1['score_db']), 6),
        'runtime_seconds': round(time.time() - t0, 3),
    }
    out['passed'] = bool(profile_deterministic and score_deterministic
                         and gate_expected and single_gates_expected
                         and c7['passed'] and c8_all)
    return out


def load_validation_entries(seconds=20.0):
    em = TR.load_extra_metadata()
    sp = TR.split_spec(extra_meta=em)
    assert len(sp['val_ctrl']) == 5, len(sp['val_ctrl'])
    assert len(sp['val_open']) == 4, len(sp['val_open'])
    assert len(sp['extra_val_eval']) == 16, len(sp['extra_val_eval'])
    entries = []
    for tid in sorted(sp['val_ctrl']):
        ref, aac, opus = TR.controlled_track(tid, seconds)
        entries.append({'id': f'{tid}|128/128', 'track_id': tid, 'group': tid,
                        'source': 'controlled_val', 'ref': ref, 'aac': aac, 'opus': opus})
    initial = {t['id']: t for t in sp['initial']}
    for tid in sorted(sp['val_open']):
        t = initial[tid]
        ref, aac, opus = TR.open_track(t, seconds)
        entries.append({'id': f"{tid}|128/128", 'track_id': tid,
                        'group': t.get('recording_group', tid),
                        'source': 'open_val', 'ref': ref, 'aac': aac, 'opus': opus})
    for fname in sp['extra_val_eval']:
        src = os.path.join(TR.EXTRA_RAW, fname)
        meta = em[fname]
        key = TR.extra_cache_key(src)
        ref, aac, opus = TR.extra_direct_track(src, key, seconds=seconds)
        entries.append({'id': f'extra_{meta["id"]}|val|128/128',
                        'track_id': f'extra_{meta["id"]}', 'group': meta['group'],
                        'source': 'extra_val', 'ref': ref, 'aac': aac, 'opus': opus})
    assert len(entries) == 25, len(entries)
    groups = {e['group'] for e in entries}
    assert len(groups) == 19, len(groups)
    return entries


def _group_index(groups):
    uniq = sorted(set(groups))
    return uniq, [np.array([i for i, g in enumerate(groups) if g == grp], dtype=np.int64) for grp in uniq]


def _bootstrap_means(x, idx_by_group, B=BOOT_RESAMPLES, seed=SEED):
    x = np.asarray(x, dtype=np.float64)
    rng = np.random.default_rng(seed)
    vals = np.empty(B, dtype=np.float64)
    n_groups = len(idx_by_group)
    for j in range(B):
        pick = rng.integers(0, n_groups, n_groups)
        sub = np.concatenate([idx_by_group[i] for i in pick])
        vals[j] = float(np.mean(x[sub]))
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def _run_bootstrap_all(arrays_by_name, idx_by_group, B=BOOT_RESAMPLES, seed=SEED):
    """One shared set of group resamples for all paired arms."""
    names = list(arrays_by_name)
    n_groups = len(idx_by_group)
    rng = np.random.default_rng(seed)
    pieces = {name: np.empty(B, dtype=np.float64) for name in names}
    for j in range(B):
        pick = rng.integers(0, n_groups, n_groups)
        sub = np.concatenate([idx_by_group[i] for i in pick])
        for name in names:
            pieces[name][j] = float(np.mean(arrays_by_name[name][sub]))
    return {name: [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]
            for name, vals in pieces.items()}


def _summary_for_arm(rows, arm, groups, boot_ci):
    d_snr = np.array([r['methods'][arm]['snr'] - r['methods']['B0_frozen_rule']['snr'] for r in rows], dtype=np.float64)
    d_lsd = np.array([r['methods'][arm]['lsd'] - r['methods']['B0_frozen_rule']['lsd'] for r in rows], dtype=np.float64)
    return {
        'n': len(rows), 'n_groups': len(set(groups)),
        'mean_d_snr': float(d_snr.mean()), 'median_d_snr': float(np.median(d_snr)),
        'mean_d_lsd': float(d_lsd.mean()), 'median_d_lsd': float(np.median(d_lsd)),
        'worst_d_snr': float(d_snr.min()), 'worst_d_lsd': float(d_lsd.max()),
        'snr_wins': int(np.sum(d_snr > 0)), 'lsd_wins': int(np.sum(d_lsd < 0)),
        'both_wins': int(np.sum((d_snr > 0) & (d_lsd < 0))),
        'snr_ci95_group': boot_ci[arm + '|snr'], 'lsd_ci95_group': boot_ci[arm + '|lsd'],
    }


def _failure_margin(rows, arm, groups):
    d_snr = np.array([r['methods'][arm]['snr'] - r['methods']['B0_frozen_rule']['snr'] for r in rows], dtype=np.float64)
    d_lsd = np.array([r['methods'][arm]['lsd'] - r['methods']['B0_frozen_rule']['lsd'] for r in rows], dtype=np.float64)
    breaches = []
    for i, r in enumerate(rows):
        if d_snr[i] < FAIL_TRACK_SNR:
            breaches.append({'type': 'track_d_snr', 'track': r['track_id'], 'value': float(d_snr[i])})
        if d_lsd[i] > FAIL_TRACK_LSD:
            breaches.append({'type': 'track_d_lsd', 'track': r['track_id'], 'value': float(d_lsd[i])})
    for g in sorted(set(groups)):
        ix = [i for i, x in enumerate(groups) if x == g]
        ms = float(d_snr[ix].mean()); ml = float(d_lsd[ix].mean())
        if ms < FAIL_GROUP_SNR:
            breaches.append({'type': 'group_d_snr', 'group': g, 'value': ms})
        if ml > FAIL_GROUP_LSD:
            breaches.append({'type': 'group_d_lsd', 'group': g, 'value': ml})
    return breaches


def run_evaluate(args):
    t0 = time.time()
    TR.configure_paths(args.open_raw, args.open_cache)
    TR.configure_extra(args.extra_raw, args.extra_cache)
    entries = load_validation_entries(args.seconds)
    profiles = build_profiles()
    rows = []
    c7_max = 0.0; c7_ok = True; c8_max = 0.0; c8_ok = True
    LOG('loaded validation entries', len(entries), 'groups', len({e['group'] for e in entries}))
    for ei, e in enumerate(entries):
        td = AE.TrackData(e['id'], e['ref'], e['aac'], e['opus'], {'group': e['group']})
        nf = td.sp1.shape[2]
        ones = np.ones(nf, np.float32)
        methods = {}
        methods['B0_frozen_rule'] = _eval_spec(td, AE.fuse_spectral_weighted(td.sp1, td.sp2, ones, ones))
        c7 = check_c7(td)
        c7_ok = c7_ok and c7['passed']
        c7_max = max(c7_max, c7['snr_abs_diff_db'], c7['lsd_abs_diff_db'])
        for arm_name, prof_name in (('B1_fc4000', 'fc4000'), ('B2_meta5', 'meta5'),
                                    ('B3_spectral_average', 'spectral_average')):
            spec = _profile_spec(td, profiles[prof_name])
            methods[arm_name] = _eval_spec(td, spec)
            if prof_name in ('fc4000', 'meta5'):
                c8 = check_c8(td, profiles[prof_name])
                c8_ok = c8_ok and c8['passed']
                c8_max = max(c8_max, c8['max_magnitude_excess'])
        conf = confidence_score(td)
        score = conf['score_db']
        sel_three = select_gate_three(score)
        sel_fc = select_gate_fc4000_only(score)
        sel_meta = select_gate_meta5_only(score)
        rung_to_arm = {'rule': 'B0_frozen_rule', 'fc4000': 'B1_fc4000', 'meta5': 'B2_meta5'}
        for arm_name, sel in (('L0_gate_three', sel_three), ('L1_gate_fc4000_only', sel_fc),
                              ('L2_gate_meta5_only', sel_meta)):
            methods[arm_name] = dict(methods[rung_to_arm[sel]])
            methods[arm_name]['selected_rung'] = sel
            methods[arm_name]['confidence_score_db'] = score
        best_snr = max(methods[x]['snr'] for x in ('B0_frozen_rule', 'B1_fc4000', 'B2_meta5'))
        best_lsd = min(methods[x]['lsd'] for x in ('B0_frozen_rule', 'B1_fc4000', 'B2_meta5'))
        methods['O1_best_rung_oracle'] = {'snr': float(best_snr), 'lsd': float(best_lsd),
                                          'diagnostic_only': True}
        row = {
            'track_id': e['track_id'], 'entry_id': e['id'], 'group': e['group'],
            'source': e['source'],
            'confidence': {'score_db': round(score, 6),
                           'delta_low_db': round(conf['delta_low_db'], 4),
                           'delta_high_db': round(conf['delta_high_db'], 4)},
            'selection': {'gate_three': sel_three, 'gate_fc4000_only': sel_fc,
                          'gate_meta5_only': sel_meta},
            'methods': methods,
        }
        rows.append(row)
        LOG('val', ei + 1, '/', len(entries), e['track_id'],
            'S', round(score, 2), 'gate', sel_three,
            'dSNR', round(methods['L0_gate_three']['snr'] - methods['B0_frozen_rule']['snr'], 3),
            'dLSD', round(methods['L0_gate_three']['lsd'] - methods['B0_frozen_rule']['lsd'], 4))
    groups = [r['group'] for r in rows]
    _, idx_by_group = _group_index(groups)
    arm_names = ['B0_frozen_rule', 'B1_fc4000', 'B2_meta5', 'B3_spectral_average',
                 'L0_gate_three', 'L1_gate_fc4000_only', 'L2_gate_meta5_only',
                 'O1_best_rung_oracle']
    boot_arrays = {}
    for arm in arm_names:
        boot_arrays[arm + '|snr'] = np.array(
            [r['methods'][arm]['snr'] - r['methods']['B0_frozen_rule']['snr'] for r in rows], dtype=np.float64)
        boot_arrays[arm + '|lsd'] = np.array(
            [r['methods'][arm]['lsd'] - r['methods']['B0_frozen_rule']['lsd'] for r in rows], dtype=np.float64)
    boot_ci = _run_bootstrap_all(boot_arrays, idx_by_group)
    summaries = {}
    for arm in arm_names:
        summaries[arm] = _summary_for_arm(rows, arm, groups, boot_ci)
    # paired gate vs fixed rung differences, shared group resamples
    paired_arrays = {}
    for rung_arm, label in (('B1_fc4000', 'gate_three_minus_fc4000'),
                            ('B2_meta5', 'gate_three_minus_meta5')):
        paired_arrays[label + '|snr'] = np.array(
            [r['methods']['L0_gate_three']['snr'] - r['methods'][rung_arm]['snr'] for r in rows], dtype=np.float64)
        paired_arrays[label + '|lsd'] = np.array(
            [r['methods']['L0_gate_three']['lsd'] - r['methods'][rung_arm]['lsd'] for r in rows], dtype=np.float64)
    pair_ci = _run_bootstrap_all(paired_arrays, idx_by_group)
    paired = {}
    for rung_arm, label in (('B1_fc4000', 'gate_three_minus_fc4000'),
                            ('B2_meta5', 'gate_three_minus_meta5')):
        ds = paired_arrays[label + '|snr']; dl = paired_arrays[label + '|lsd']
        paired[label] = {
            'mean_snr_diff_db': float(ds.mean()), 'snr_ci95_group': pair_ci[label + '|snr'],
            'mean_lsd_diff_db': float(dl.mean()), 'lsd_ci95_group': pair_ci[label + '|lsd'],
            'snr_wins': int(np.sum(ds > 0)), 'lsd_wins': int(np.sum(dl < 0)),
        }
    # descriptive per-source summaries for primary arms
    by_source = {}
    for src in sorted(set(r['source'] for r in rows)):
        sub_idx = [i for i, r in enumerate(rows) if r['source'] == src]
        by_source[src] = {'n': len(sub_idx)}
        for arm in ('B0_frozen_rule', 'B1_fc4000', 'B2_meta5', 'B3_spectral_average', 'L0_gate_three'):
            if arm == 'B0_frozen_rule':
                by_source[src][arm] = {'mean_d_snr': 0.0, 'mean_d_lsd': 0.0}
            else:
                ds = [rows[i]['methods'][arm]['snr'] - rows[i]['methods']['B0_frozen_rule']['snr'] for i in sub_idx]
                dl = [rows[i]['methods'][arm]['lsd'] - rows[i]['methods']['B0_frozen_rule']['lsd'] for i in sub_idx]
                by_source[src][arm] = {'mean_d_snr': float(np.mean(ds)),
                                       'mean_d_lsd': float(np.mean(dl))}
    primary = summaries['L0_gate_three']
    breaches = _failure_margin(rows, 'L0_gate_three', groups)
    conditions = {
        'mean_d_snr_gt_0': bool(primary['mean_d_snr'] > 0),
        'snr_ci_lower_gt_0': bool(primary['snr_ci95_group'][0] > 0),
        'mean_d_lsd_lt_0': bool(primary['mean_d_lsd'] < 0),
        'lsd_ci_upper_lt_0': bool(primary['lsd_ci95_group'][1] < 0),
        'both_wins_ge_15': bool(primary['both_wins'] >= BOTH_WINS_MIN),
        'no_failure_margin_breach': bool(len(breaches) == 0),
    }
    supported = all(conditions.values())
    adds_value_parts = {}
    for rung, label in (('B1_fc4000', 'gate_three_minus_fc4000'),
                        ('B2_meta5', 'gate_three_minus_meta5')):
        p = paired[label]
        adds_value_parts[rung] = {
            'snr_higher_and_ci_lower_gt_0': bool(p['mean_snr_diff_db'] > 0 and p['snr_ci95_group'][0] > 0),
            'lsd_lower_and_ci_upper_lt_0': bool(p['mean_lsd_diff_db'] < 0 and p['lsd_ci95_group'][1] < 0),
        }
    adds_value = all(v['snr_higher_and_ci_lower_gt_0'] and v['lsd_lower_and_ci_upper_lt_0']
                     for v in adds_value_parts.values())
    selection_counts = {
        'gate_three': {rung: sum(1 for r in rows if r['selection']['gate_three'] == rung)
                       for rung in ('rule', 'fc4000', 'meta5')},
        'gate_fc4000_only': {rung: sum(1 for r in rows if r['selection']['gate_fc4000_only'] == rung)
                             for rung in ('rule', 'fc4000')},
        'gate_meta5_only': {rung: sum(1 for r in rows if r['selection']['gate_meta5_only'] == rung)
                            for rung in ('rule', 'meta5')},
    }
    try:
        git_commit = subprocess.check_output(['git', '-C', TR.REPO, 'rev-parse', 'HEAD']).decode().strip()
        git_status = subprocess.check_output(['git', '-C', TR.REPO, 'status', '--short']).decode().strip()
    except Exception:
        git_commit = None; git_status = None
    scores = [r['confidence']['score_db'] for r in rows]
    results = {
        'schema_version': 1,
        'protocol': PROTOCOL,
        'date': '2026-12-28',
        'git_commit': git_commit,
        'git_status_at_run': git_status,
        'status': 'exploratory validation-only; not promotion; production stays presets/rule-v1.json',
        'dataset': {'description': 'TVLocal-38 validation set: first 20 s, fixed direct 128/128 pairs, 25 entries / 19 recording groups',
                    'n': len(rows), 'n_groups': len(set(groups)),
                    'sources': {s: sum(1 for r in rows if r['source'] == s) for s in sorted(set(r['source'] for r in rows))}},
        'settings': {
            'rungs': ['rule', 'fc4000', 'meta5'],
            'tier_thresholds_db': [TIER_LOW_DB, TIER_HIGH_DB],
            'low_center_below_hz': LOW_CENTER_HZ, 'high_center_at_or_above_hz': HIGH_CENTER_HZ,
            'low_bands': int(_LOW_MASK.sum()), 'high_bands': int(_HIGH_MASK.sum()),
            'delta_clip_db': [-12.0, 12.0],
            'bootstrap_resamples': BOOT_RESAMPLES, 'bootstrap_seed': SEED,
            'failure_limits': {'track_d_snr': FAIL_TRACK_SNR, 'track_d_lsd': FAIL_TRACK_LSD,
                               'group_d_snr': FAIL_GROUP_SNR, 'group_d_lsd': FAIL_GROUP_LSD},
            'both_wins_min': BOTH_WINS_MIN,
        },
        'self_checks': {
            'C7_zero_max_abs_diff_db': float(c7_max), 'C7_passed': bool(c7_ok),
            'C8_max_magnitude_excess': float(c8_max), 'C8_passed': bool(c8_ok),
        },
        'confidence_summary': {
            'min_score_db': float(min(scores)), 'median_score_db': float(np.median(scores)),
            'max_score_db': float(max(scores)),
        },
        'selection_counts': selection_counts,
        'summaries': summaries,
        'paired_comparisons': paired,
        'summaries_by_source': by_source,
        'failure_margin_breaches': breaches,
        'wording': {
            'primary_arm': 'L0_gate_three',
            'conditions': conditions,
            'label': 'supported on validation' if supported else 'not supported',
            'passed': bool(supported),
            'adds_value_conditions': adds_value_parts,
            'adds_value_over_fixed_rungs': bool(adds_value),
            'adds_value_label': 'adds value' if adds_value else 'not established',
        },
        'limitations': [
            'Validation set was exposed during TVLocal-38 design; exploratory, not blind confirmation.',
            'No locked U_direct test rerun; no fresh test or U_platform stratum; no listening test.',
            'Fixed thresholds and profiles are predeclared; no post-hoc tuning is allowed.',
            'Results cannot promote any model; production stays on presets/rule-v1.json.',
        ],
        'rows': rows,
        'runtime_seconds': round(time.time() - t0, 1),
    }
    s = json.dumps(results, ensure_ascii=False, separators=(',', ':'))
    for pat in ('/tmp/', '/var/mnt/', '/home/', '/Users/'):
        assert pat not in s, pat
    with open(args.out, 'w') as f:
        f.write(s + '\n')
    LOG('wrote', args.out, 'label', results['wording']['label'], 'adds_value', results['wording']['adds_value_label'])
    return results


def _fmt_ci(ci, digits=4):
    return f"[{ci[0]:.+{digits}f}, {ci[1]:.+{digits}f}]"


def run_report(args):
    res = json.load(open(args.results))
    rows = res['rows']
    order = ['B0_frozen_rule', 'B1_fc4000', 'B2_meta5', 'B3_spectral_average',
             'L0_gate_three', 'L1_gate_fc4000_only', 'L2_gate_meta5_only', 'O1_best_rung_oracle']
    labels = {
        'B0_frozen_rule': 'B0 frozen rule', 'B1_fc4000': 'B1 fc4000 fixed',
        'B2_meta5': 'B2 meta5 fixed', 'B3_spectral_average': 'B3 spectral average (descriptive)',
        'L0_gate_three': '**L0 gate_three (primary)**',
        'L1_gate_fc4000_only': 'L1 gate_fc4000_only (descriptive)',
        'L2_gate_meta5_only': 'L2 gate_meta5_only (descriptive)',
        'O1_best_rung_oracle': 'O1 best rung oracle (report-only)',
    }
    lines = []
    lines.append('# Conservative fallback and small safe candidate ladder: validation-only exploratory result')
    lines.append('')
    lines.append(f"Date: {res['date']}. Protocol: [`safe-ladder-predeclared-20261228.md`](safe-ladder-predeclared-20261228.md). Results JSON: [`safe-ladder-results.json`](safe-ladder-results.json). Code: [`research/models/rulenet/safe_ladder.py`](../models/rulenet/safe_ladder.py).")
    lines.append('')
    lines.append('## Outcome')
    lines.append('')
    lines.append(f"- **Primary gate label: {res['wording']['label']}.** `L0_gate_three` uses the frozen rule as the default, fixed `fc4000` for 1.0 <= S < 3.0 dB, and fixed `meta5` for S >= 3.0 dB. S is a reference-free copy-only low-vs-high band energy score.")
    lines.append(f"- **Selection adds value over fixed rungs: {res['wording']['adds_value_label']}.**")
    s = res['summaries']['L0_gate_three']
    lines.append(f"- Primary `L0_gate_three` on 25 validation entries / 19 groups: mean ΔSNR **{s['mean_d_snr']:+.4f} dB** (95% group CI {_fmt_ci(s['snr_ci95_group'])}), mean ΔEW-LSD **{s['mean_d_lsd']:+.5f} dB** (CI {_fmt_ci(s['lsd_ci95_group'])}), both-metric wins **{s['both_wins']}/25**, worst ΔSNR {s['worst_d_snr']:+.4f} dB / worst ΔEW-LSD {s['worst_d_lsd']:+.5f} dB.")
    lines.append(f"- Selection counts (gate_three): {res['selection_counts']['gate_three']}.")
    lines.append('- This is exploratory validation-only evidence. It is not a promotion and does not validate the corrected TVLocal loop on fresh data. Production stays on `presets/rule-v1.json`. No listener responses exist; no `U_platform` stratum exists; the locked TVLocal-38 `U_direct` test was not re-run.')
    lines.append('')
    lines.append('## Validation summaries')
    lines.append('')
    lines.append('Delta is versus B0 frozen rule on the same audio. Positive ΔSNR and negative ΔEW-LSD are better. CIs are 95% recording-group percentile bootstraps (2000 resamples, seed 20261228).')
    lines.append('')
    lines.append('| Arm | Mean ΔSNR dB [group CI] | Mean ΔEW-LSD dB [group CI] | Both wins | SNR wins | EW-LSD wins | Worst ΔSNR / ΔEW-LSD |')
    lines.append('|---|---|---|---:|---:|---:|---|')
    for arm in order:
        st = res['summaries'][arm]
        lines.append(f"| {labels[arm]} | {st['mean_d_snr']:+.4f} {_fmt_ci(st['snr_ci95_group'])} | {st['mean_d_lsd']:+.5f} {_fmt_ci(st['lsd_ci95_group'], 5)} | {st['both_wins']}/25 | {st['snr_wins']} | {st['lsd_wins']} | {st['worst_d_snr']:+.4f} / {st['worst_d_lsd']:+.5f} |")
    lines.append('')
    lines.append('## Predeclared wording checks')
    lines.append('')
    for k, v in res['wording']['conditions'].items():
        lines.append(f"- `{k}`: {'pass' if v else 'fail'}")
    lines.append(f"- failure-margin breaches: {len(res['failure_margin_breaches'])}")
    lines.append('')
    lines.append('## Paired comparisons')
    lines.append('')
    for name, p in res['paired_comparisons'].items():
        lines.append(f"- `{name}`: mean SNR difference {p['mean_snr_diff_db']:+.4f} dB (CI {_fmt_ci(p['snr_ci95_group'])}), mean EW-LSD difference {p['mean_lsd_diff_db']:+.5f} dB (CI {_fmt_ci(p['lsd_ci95_group'], 5)}), SNR wins {p['snr_wins']}/25, EW-LSD wins {p['lsd_wins']}/25.")
    lines.append('')
    lines.append('## Per-track results')
    lines.append('')
    lines.append('| Track | Group | Source | S dB | gate_three rung | ΔSNR dB | ΔEW-LSD dB |')
    lines.append('|---|---|---|---:|---|---:|---:|')
    for r in rows:
        m = r['methods']
        ds = m['L0_gate_three']['snr'] - m['B0_frozen_rule']['snr']
        dl = m['L0_gate_three']['lsd'] - m['B0_frozen_rule']['lsd']
        lines.append(f"| {r['track_id']} | {r['group']} | {r['source']} | {r['confidence']['score_db']:+.2f} | {r['selection']['gate_three']} | {ds:+.4f} | {dl:+.5f} |")
    lines.append('')
    lines.append('## Safety checks and limits')
    lines.append('')
    sc = res['self_checks']
    lines.append(f"- C7 zero fusion max absolute difference: {sc['C7_zero_max_abs_diff_db']:.2e} dB (passed: {sc['C7_passed']}).")
    lines.append(f"- C8 magnitude-bound max excess: {sc['C8_max_magnitude_excess']:.2e} (passed: {sc['C8_passed']}).")
    lines.append('- Every candidate output is a bounded blend of the two input copies; selection uses copies only and never reads the reference.')
    lines.append('- Validation was already exposed during TVLocal-38 design. Thresholds and profiles are fixed; no tuning, outlier removal, subgroup choice or re-run is allowed.')
    for lim in res['limitations']:
        lines.append(f'- {lim}')
    lines.append('')
    text = '\n'.join(lines)
    for pat in ('/tmp/', '/var/mnt/', '/home/', '/Users/'):
        assert pat not in text, pat
    with open(args.out, 'w') as f:
        f.write(text + '\n')
    LOG('wrote', args.out, 'lines', len(lines))
    return text


def main():
    ap = argparse.ArgumentParser(description='Conservative fallback and small safe candidate ladder (R8-08)')
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('selfcheck')
    s.add_argument('--out', default=None, help='Optional path for selfcheck JSON (no validation results)')
    s = sub.add_parser('evaluate')
    s.add_argument('--out', default=DEFAULT_RESULTS)
    s.add_argument('--seconds', type=float, default=20.0)
    s.add_argument('--open-raw', default=DEFAULT_OPEN_RAW)
    s.add_argument('--open-cache', default=DEFAULT_OPEN_CACHE)
    s.add_argument('--extra-raw', default=DEFAULT_EXTRA_RAW)
    s.add_argument('--extra-cache', default=DEFAULT_EXTRA_CACHE)
    s = sub.add_parser('report')
    s.add_argument('--results', default=DEFAULT_RESULTS)
    s.add_argument('--out', default=DEFAULT_REPORT)
    args = ap.parse_args()
    if args.cmd == 'selfcheck':
        out = run_selfcheck()
        text = json.dumps(out, indent=1)
        print(text)
        if args.out:
            json.dump(out, open(args.out, 'w'), indent=1)
        if not out['passed']:
            raise SystemExit(1)
    elif args.cmd == 'evaluate':
        run_evaluate(args)
    elif args.cmd == 'report':
        run_report(args)


if __name__ == '__main__':
    main()
