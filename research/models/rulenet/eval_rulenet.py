#!/usr/bin/env python3
import os, sys, json, time, argparse, random, glob, math
import numpy as np
import torch
import audio_eval as AE
import train_rulenet as TR

torch.set_num_threads(4)
TR.WIN_T = torch.hann_window(TR.WIN)
TR.BAND_OF_BIN_T = torch.from_numpy(TR.BAND_OF_BIN)

def load_model(path):
    ck = torch.load(path, map_location='cpu', weights_only=False)
    arch = ck.get('arch', 'mlp')
    kw = {'residual_amp': ck.get('residual_amp', 0.75)} if arch == 'multi' else {}
    m = TR.make_arch(arch, ck['in_dim'], n_bands=ck['n_bands'], hidden=ck.get('hidden', 128), dropout=0.0, **kw)
    m.load_state_dict(ck['state_dict']); m.eval()
    if isinstance(m, TR.RuleNetMulti):
        m.block_frames = ck.get('block_frames', TR.BLOCK_FRAMES)
    return m, ck['mean'], ck['std'], ck

def summarize(rows, groups=None):
    d_snr = np.array([r['snr'] - r['base_snr'] for r in rows])
    d_lsd = np.array([r['lsd'] - r['base_lsd'] for r in rows])
    def boot(x, idx_list=None, B=2000):
        rng = np.random.default_rng(20261226)
        if idx_list is not None:
            vals = []
            for _ in range(B):
                pick = rng.integers(0, len(idx_list), len(idx_list))
                sub = np.concatenate([idx_list[i] for i in pick])
                vals.append(float(np.mean(x[sub])))
            return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]
        vals = []
        for _ in range(B):
            pick = rng.integers(0, len(x), len(x))
            vals.append(float(np.mean(x[pick])))
        return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]
    out = {
        'n': len(rows),
        'snr_db_mean': float(np.mean([r['snr'] for r in rows])),
        'lsd_db_mean': float(np.mean([r['lsd'] for r in rows])),
        'base_snr_db_mean': float(np.mean([r['base_snr'] for r in rows])),
        'base_lsd_db_mean': float(np.mean([r['base_lsd'] for r in rows])),
        'delta_snr_db_mean': float(np.mean(d_snr)),
        'delta_lsd_db_mean': float(np.mean(d_lsd)),
        'median_delta_snr_db': float(np.median(d_snr)),
        'median_delta_lsd_db': float(np.median(d_lsd)),
        'delta_snr_ci95_track': boot(d_snr),
        'delta_lsd_ci95_track': boot(d_lsd),
        'snr_wins': int(np.sum(d_snr > 0)),
        'lsd_wins': int(np.sum(d_lsd < 0)),
        'both_wins': int(np.sum((d_snr > 0) & (d_lsd < 0))),
        'snr_losses': int(np.sum(d_snr < 0)),
        'lsd_losses': int(np.sum(d_lsd > 0)),
        'worst_snr_delta': float(np.min(d_snr)),
        'worst_lsd_delta': float(np.max(d_lsd)),
    }
    if rows and 'beta_mean' in rows[0]:
        out['beta_mean'] = float(np.mean([r['beta_mean'] for r in rows]))
        out['gate_mean'] = float(np.mean([r['gate'] for r in rows]))
    if groups is not None:
        uniq = sorted(set(groups))
        idx_by_group = []
        for g in uniq:
            idx_by_group.append(np.array([i for i, x in enumerate(groups) if x == g]))
        out['n_groups'] = len(uniq)
        out['delta_snr_ci95_group'] = boot(d_snr, idx_by_group)
        out['delta_lsd_ci95_group'] = boot(d_lsd, idx_by_group)
    return out

def eval_track(tid, ref, aac, opus, model, mean, std, group=None, batch=None, r_scale=1.0):
    td = AE.TrackData(tid, ref, aac, opus, {'group': group or tid, 'batch': batch})
    n_bins = td.sp1.shape[2]
    bs, bl = td.blend_spectral(np.ones(n_bins, np.float32), np.ones(n_bins, np.float32))
    extra = {}
    if isinstance(model, TR.RuleNetMulti):
        block_frames = getattr(model, 'block_frames', TR.BLOCK_FRAMES)
        f = TR.features_for_audio(td.aac, td.opus)
        f = (f - mean) / std
        sa_t = torch.from_numpy(td.sp1).permute(0, 2, 1)[None]
        so_t = torch.from_numpy(td.sp2).permute(0, 2, 1)[None]
        with torch.no_grad():
            x_loc, K = TR.local_features_torch(sa_t, so_t, block_frames=block_frames)
            x_loc = TR.standardize_local(x_loc, mean, std)
            r_t, beta_t, gate = model(f, x_loc)
        r_blocks = r_t[0].numpy().astype(np.float64) * r_scale
        beta_blocks = beta_t[0].numpy().astype(np.float32)
        snr, lsd = td.blend_spectral_multi(r_blocks, beta_blocks, block_frames)
        r_report = r_blocks.mean(axis=1)
        extra = {'beta_mean': float(beta_blocks.mean()), 'gate': float(gate[0]), 'n_blocks': int(K)}
    else:
        r = TR.predict_r(model, mean, std, aac, opus) * r_scale
        w1, w2 = TR.bin_weights(r)
        if len(w1) != n_bins:
            w1 = np.exp(np.clip(r, -2.5, 2.5))[TR.BAND_OF_BIN[:n_bins]].astype(np.float32)
            w2 = np.ones_like(w1)
        snr, lsd = td.blend_spectral(w1, w2)
        r_report = r
    row = {'track_id': tid, 'group': group or tid, 'batch': batch,
           'base_snr': bs, 'base_lsd': bl, 'snr': snr, 'lsd': lsd,
           'r_bands': [round(float(x), 4) for x in r_report],
           'band_ratio_aac_over_opus': [round(float(np.exp(np.clip(x, -2.5, 2.5))), 4) for x in r_report]}
    row.update(extra)
    return row, td

def main():
    ap = argparse.ArgumentParser(description='Evaluate RuleNet with WaveLoom-style SNR and EW-LSD metrics.')
    ap.add_argument('--model', required=True, help='Local RuleNet checkpoint (.pt)')
    ap.add_argument('--out', required=True, help='Output JSON path')
    ap.add_argument('--sets', default='ctrl_test,open_expansion,open_val')
    ap.add_argument('--max-tracks', type=int, default=0)
    ap.add_argument('--global-only', action='store_true', help='Disable the local residual branch (multi only) for ablations')
    ap.add_argument('--r-scale', type=float, default=1.0, help='Multiply predicted log-ratio by this factor for shrink diagnostics')
    ap.add_argument('--open-raw', default=None, help='Local open-corpus FLAC directory (needed for open sets)')
    ap.add_argument('--open-cache', default=None, help='Directory for encoded open clips (optional)')
    ap.add_argument('--work-dir', default=None, help='Directory under which open-cache is created if --open-cache is omitted')
    ap.add_argument('--extra-lossless-dir', default=None, help='Local directory of extra lossless training clips (for extra_val/val_all)')
    ap.add_argument('--extra-cache', default=None, help='Local cache for encoded extra clips')
    args = ap.parse_args()
    if args.open_raw or args.open_cache or args.work_dir:
        TR.configure_paths(args.open_raw, args.open_cache, args.work_dir)
    elif any(s.startswith('open') for s in args.sets.split(',')):
        raise SystemExit('Pass --open-raw (and --open-cache or --work-dir) to evaluate open sets')
    if args.extra_lossless_dir or args.extra_cache:
        TR.configure_extra(args.extra_lossless_dir, args.extra_cache)
    sets = args.sets.split(',')
    if any(s in ('extra_val', 'val_all') for s in sets) and not TR.EXTRA_RAW:
        raise SystemExit('Pass --extra-lossless-dir and --extra-cache to evaluate extra_val/val_all')
    model, mean, std, ck = load_model(args.model)
    variant = 'full'
    if args.global_only and isinstance(model, TR.RuleNetMulti):
        model.residual_amp = 0.0
        variant = 'global_only'
    if args.r_scale != 1.0:
        variant += f'_rscale{args.r_scale:g}'
    man = TR.load_manifest()
    sp = TR.split_spec(man=man, extra_meta=TR.load_extra_metadata() if TR.EXTRA_RAW else None)
    val_open = sp['val_open']
    initial = sp['initial']
    res = {'model': args.model, 'variant': variant, 'r_scale': args.r_scale, 'checkpoint_info': {'tag': ck.get('tag'), 'arch': ck.get('arch', 'mlp'), 'hidden': ck.get('hidden'), 'alpha': ck.get('alpha'), 'best_epoch': ck.get('best_epoch'), 'val_loss': ck.get('val_loss'), 'residual_amp': ck.get('residual_amp'), 'teacher_include_lowband': ck.get('teacher_include_lowband'), 'dropout': ck.get('dropout'), 'weight_decay': ck.get('weight_decay'), 'r_l2': ck.get('r_l2'), 'augment': ck.get('augment')}, 'sets': {}}
    t0 = time.time()
    for sname in sets:
        rows = []; groups = []
        if sname == 'ctrl_test':
            ids = sp['splits']['test']
            items = [(tid, lambda tid=tid: TR.controlled_track(tid, 20.0)) for tid in ids]
            batch = None
        elif sname == 'ctrl_dev_all':
            ids = sp['splits']['dev']
            items = [(tid, lambda tid=tid: TR.controlled_track(tid, 20.0)) for tid in ids]
            batch = None
        elif sname == 'open_expansion':
            ts = [t for t in man['tracks'] if t.get('batch') == 'expansion']
            items = [(t['id'], lambda t=t: TR.open_track(t, 20.0)) for t in ts]
            groups = [next(x for x in ts if x['id'] == tid).get('recording_group', tid) for tid, _ in items]
            batch = 'expansion'
        elif sname == 'open_val':
            ts = [t for t in initial if t['id'] in val_open]
            items = [(t['id'], lambda t=t: TR.open_track(t, 20.0)) for t in ts]
            groups = [t.get('recording_group', t['id']) for t in ts]
            batch = 'initial_val'
        elif sname in ('extra_val', 'val_all'):
            extra_meta = TR.load_extra_metadata()
            def extra_items(fs):
                out = []
                for f in fs:
                    src = os.path.join(TR.EXTRA_RAW, f)
                    key = TR.extra_cache_key(src)
                    out.append((f'extra_{extra_meta[f]["id"]}', lambda src=src, key=key: TR.extra_direct_track(src, key, seconds=20.0),
                                extra_meta[f]['group'], 'extra_val'))
                return out
            if sname == 'extra_val':
                rows_spec = extra_items(sp['extra_val_eval'])
            else:
                rows_spec = [(tid, (lambda tid=tid: TR.controlled_track(tid, 20.0)), tid, 'controlled_val') for tid in sorted(sp['val_ctrl'])]
                rows_spec += [(t['id'], (lambda t=t: TR.open_track(t, 20.0)), t.get('recording_group', t['id']), 'initial_val')
                              for t in initial if t['id'] in val_open]
                rows_spec += extra_items(sp['extra_val_eval'])
            items = [(tid, loader) for tid, loader, _, _ in rows_spec]
            groups = [g for _, _, g, _ in rows_spec]
            batches = [b for _, _, _, b in rows_spec]
            batch = 'val_all'
        elif sname == 'open_all':
            ts = man['tracks']
            items = [(t['id'], lambda t=t: TR.open_track(t, 20.0)) for t in ts]
            groups = [t.get('recording_group', t['id']) for t in ts]
            batch = None
        elif sname == 'real':
            ids = sorted(os.path.basename(d) for d in glob.glob(os.path.join(TR.REAL, '*')) if os.path.isdir(d))
            items = [(tid, lambda tid=tid: TR.real_track(tid)) for tid in ids]
            groups = ids; batch = 'real'
        else:
            raise ValueError(sname)
        if args.max_tracks:
            items = items[:args.max_tracks]
            if groups: groups = groups[:args.max_tracks]
        TR.log('eval set', sname, 'n', len(items))
        for i, (tid, loader) in enumerate(items):
            ref, aac, opus = loader()
            grp = groups[i] if groups else tid
            if sname in ('extra_val', 'val_all'):
                batch = batches[i]
            if sname == 'real':
                # full-song track-level prediction via chunked features
                row, td = eval_track(tid, ref, aac, opus, model, mean, std, group=grp, batch=batch, r_scale=args.r_scale)
            else:
                row, td = eval_track(tid, ref, aac, opus, model, mean, std, group=grp, batch=batch, r_scale=args.r_scale)
            rows.append(row)
            TR.log(' ', sname, i+1, '/', len(items), tid, 'dSNR', round(row['snr']-row['base_snr'], 3), 'dLSD', round(row['lsd']-row['base_lsd'], 4))
            del td
        summary = summarize(rows, groups if groups else None)
        res['sets'][sname] = {'summary': summary, 'rows': rows}
        TR.log('SUMMARY', sname, json.dumps({k: (round(v, 4) if isinstance(v, float) else v) for k, v in summary.items() if k not in ('delta_snr_ci95_group','delta_lsd_ci95_group')}))
        if 'delta_snr_ci95_group' in summary:
            TR.log('  group CIs', summary['delta_snr_ci95_group'], summary['delta_lsd_ci95_group'])
    # mean predicted band weights across clip test sets
    res['runtime_seconds'] = round(time.time() - t0, 1)
    json.dump(res, open(args.out, 'w'), indent=1)
    TR.log('wrote', args.out, 'runtime', res['runtime_seconds'])

if __name__ == '__main__':
    main()
