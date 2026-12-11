"""Seed-and-extend placement of Bosch A2L parameters into a production EDC17CP09 flash image."""
from __future__ import annotations
import bisect, collections, struct
from a2l import SZ, SIGNED, BASE, rd, layout_at, find_pointer_table
from tcdec import scan_a9
from structmatch import match_items, z_similarity

# Per-DTC diagnostic arrays: DTC numbering differs between builds, names cannot be mapped by position.
DTC_PREFIX = ('DFES', 'DFC', 'DINH', 'DDRC', 'DSCHED')
WIDTH = {'ld.b': (1, True), 'ld.bu': (1, False), 'ld.h': (2, True), 'ld.hu': (2, False), 'ld.w': (4, None),
         'ld.q': (2, None), 'st.b': (1, None), 'st.h': (2, None), 'st.w': (4, None)}
TIERS = ('verified', 'bracketed', 'gap-aligned', 'sibling-matched')


def mono(v):
    return len(v) >= 2 and v[0] != v[-1] and (all(v[i] <= v[i + 1] for i in range(len(v) - 1)) or
                                               all(v[i] >= v[i + 1] for i in range(len(v) - 1)))


def strict_inc(v):
    return len(v) >= 2 and all(v[i] < v[i + 1] for i in range(len(v) - 1))


def nontrivial(bs):
    return len(set(bs)) >= 2 and not all(x in (0, 0xFF) for x in bs)


class Locator:
    def __init__(self, ref, prod: bytes, cal_lo=0x180000, cal_hi=0x1FE900, code=(0x020000, None),
                 anchors=None, use_code=True, log=print):
        self.R, self.b, self.log = ref, prod, log
        self.CAL_LO, self.CAL_HI = cal_lo, cal_hi
        self.anchors = anchors or {}
        self.A9, self.pp = find_pointer_table(prod, BASE + cal_lo, BASE + min(0x200000, cal_hi + 0x2000))
        if not self.pp:
            raise RuntimeError('A9 calibration module pointer table not found in target image')
        self.pe = self.pp[1:] + [cal_hi]
        code_hi = code[1] or cal_lo
        self.TRA, self.TS = self._refs(prod, [(code[0], code_hi)], self.pp)
        self.PRA, self.PS = self._refs(ref.bin, [(0, ref.cal_lo), (ref.cal_hi, len(ref.bin))], ref.ptrs)
        self.TRA_all = self.TRA
        if not use_code:
            self.TRA = collections.defaultdict(set); self.TS = []
        self.E = [d for d in list(ref.chars.values()) + list(ref.axes.values())
                  if d['kind'] != 'ASCII' and d['len'] > 0 and not d['name'].startswith(tuple(p + '_' for p in DTC_PREFIX))
                  and not (d.get('fn') or '').startswith(DTC_PREFIX)]
        self.by = {d['name']: d for d in self.E}
        self.n_dtc = len(ref.chars) + len(ref.axes) - len(self.E)
        log(f'target A9 table @0x{self.A9:X}: {len(self.pp)} modules; code refs {sum(len(v) for v in self.TRA_all.values())}; '
            f'reference modules {len(ref.ptrs)}; elements {len(self.E)} (DTC arrays/ASCII excluded: {self.n_dtc})')

    # ------------------------------------------------------------------ code references
    def _refs(self, buf, ranges, ptrs):
        out = collections.defaultdict(set); sites = []
        for lo, hi in ranges:
            if hi - lo < 16:
                continue
            refs, _ = scan_a9(buf, lo, hi); sites += scan_a9.sites
            for a9o, c in refs.items():
                if a9o % 4 == 0 and 0 <= a9o // 4 < len(ptrs):
                    for fo, mn in c:
                        out[ptrs[a9o // 4] + fo].add(mn)
        return out, sites

    # ------------------------------------------------------------------ evidence
    def lay(self, buf, a, d):
        return layout_at(buf, a, self.R.rls[d['rl']], d.get('nxf'), d.get('nyf'))

    def limits_ok(self, d, raw):
        cm = self.R.cms.get(d['cm'])
        try:
            lo, hi = float(d['lo']), float(d['hi'])
        except ValueError:
            return None
        if cm is None:
            return None
        ph = raw * cm['scale'] + cm['offset']; tol = 1e-6 * max(1, abs(hi - lo))
        return lo - tol <= ph <= hi + tol

    def inside_other(self, d, a, es):
        for back in range(es, 192, es):
            a0 = a - back
            if a0 < self.CAL_LO:
                break
            L0 = self.lay(self.b, a0, d)
            if L0 is None or L0['end'] <= a or 'x' not in L0 or not strict_inc(rd(self.b, *L0['x'])):
                continue
            if 'y' in L0 and not strict_inc(rd(self.b, *L0['y'])):
                continue
            return True
        return False

    def evidence(self, d, a):
        """(score, verified, prod_len, info)"""
        b, ref = self.b, self.R.bin
        if not self.CAL_LO <= a < self.CAL_HI:
            return (-99, False, 0, None)
        es = min(4, self.R.elsize(d))
        if a % es:
            return (-99, False, 0, None)
        k = d['kind']; sc = 0.0; info = {}; refs = self.TRA.get(a, set())
        if (k in ('MAP', 'CURVE') and not d['shared']) or k == 'AXIS_PTS':
            L = self.lay(b, a, d)
            if L is None or 'x' not in L or not mono(rd(b, *L['x'])):
                return (-20, False, 0, None)
            if 'y' in L and not mono(rd(b, *L['y'])):
                return (-20, False, 0, None)
            if self.inside_other(d, a, es):
                return (-20, False, 0, None)
            n = L['end'] - a; sc = 3.0
            if k == 'AXIS_PTS':
                if L['x'][2] == d['nx']: sc += 1
                if b[a:a + n] == ref[d['off']:d['off'] + n]: sc += 2
                if 'lea' in refs: sc += 1
                return (sc, True, n, {'n': L['x'][2]})
            info['dims'] = (L['nx'], L['ny'])
            if (L['nx'], L['ny']) == (d['nx'], d['ny'] or 1):
                sc += 2
            if n == d['len'] and b[a:a + n] == ref[d['off']:d['off'] + n]:
                sc += 3
            elif (L['nx'], L['ny']) == (d['nx'], d['ny'] or 1):
                zo, zdt, zn = L['z']
                r_, l1 = z_similarity(rd(ref, d['off'] + d['z_rel'], d['z_dt'], zn), rd(b, zo, zdt, zn))
                sc += max(0.0, 2.5 * max(0, r_) + 1.5 * l1 - 2.0)
            if 'lea' in refs:
                sc += 2
            return (sc, sc >= 4.5, n, info)
        n = d['len']
        if a + n > self.CAL_HI:
            return (-99, False, 0, None)
        zdt = d['z_dt'] or 'UWORD'; s = SZ[zdt]; ver = False
        seg, pseg = b[a:a + n], ref[d['off']:d['off'] + n]
        if k in ('MAP', 'CURVE', 'VAL_BLK') and seg != pseg and zdt != 'FLOAT32_IEEE' and n // s >= 4:
            r_, l1 = z_similarity(rd(ref, d['off'], zdt, n // s), rd(b, a, zdt, n // s))
            sc += max(0.0, 2.5 * max(0, r_) + 1.5 * l1 - 2.0)
        if seg == pseg:
            if nontrivial(seg):
                sc += 1.0 + min(3, 0.5 * n); ver = n >= 2
            else:
                sc += 0.3
        if k == 'VALUE':
            exact_lds = [WIDTH[m][0] for m in refs if m in WIDTH and m.startswith('ld')]
            if exact_lds and all(w != s for w in exact_lds):
                return (-20, False, 0, None)
            if not exact_lds:
                for back in (1, 2, 3):
                    if any(WIDTH[m][0] > back for m in self.TRA.get(a - back, ()) if m in WIDTH and m.startswith('ld')):
                        return (-20, False, 0, None)
        for mn in refs:
            if mn == 'lea':
                sc += 1.5 if k != 'VALUE' else 0.3
            elif mn in WIDTH:
                w, sg = WIDTH[mn]
                if w == s:
                    sc += 2.0; ver = True
                    if sg is not None and sg == (zdt in SIGNED):
                        sc += 0.5
                elif mn.startswith('ld'):
                    sc -= 3
        if k == 'VALUE' and zdt != 'FLOAT32_IEEE':
            ok = self.limits_ok(d, rd(b, a, zdt)[0])
            sc += -2.5 if ok is False else (0.2 if ok else 0)
        if k == 'VAL_BLK' and zdt != 'FLOAT32_IEEE':
            bad = sum(1 for v in rd(b, a, zdt, min(n // s, 64)) if self.limits_ok(d, v) is False)
            sc -= min(3, bad)
        return (sc, ver, n, info)

    # ------------------------------------------------------------------ seeds
    def seeds(self):
        S = collections.defaultdict(dict)
        def seed(n, a, w):
            if n in self.by: S[n][a] = max(S[n].get(a, 0), w)
        for n, a in self.anchors.items():
            seed(n, a, 4)
        R, b = self.R, self.b
        items = []
        for d in self.E:
            if d['kind'] in ('MAP', 'CURVE') and not d['shared'] and d['z_dt'] and d['z_dt'] != 'FLOAT32_IEEE':
                o, zr = d['off'], d['z_rel']
                items.append(dict(name=d['name'], type=d['kind'], ref_off=o, nx=d['nx'], ny=d['ny'] or 1,
                                  hdr=R.bin[o:o + zr], z=R.bin[o + zr:o + d['len']], z_bits=8 * SZ[d['z_dt']], z_signed=d['z_dt'] in SIGNED))
        for n, a, t in match_items(items, b, self.CAL_LO, self.CAL_HI):
            seed(n, a, 6 if t == 'A' else 4)
        cal = b[self.CAL_LO:self.CAL_HI]
        for d in self.E:
            w = R.bin[d['off']:d['off'] + 16]
            if len(set(w)) < 5: continue
            p = cal.find(w)
            if p >= 0 and cal.find(w, p + 1) < 0:
                seed(d['name'], self.CAL_LO + p, 3)
        def delta(sq): return tuple((f - sq[0][0], m) for f, m in sq)
        pd, td = collections.defaultdict(list), collections.defaultdict(list)
        for _, o, sq in self.PS:
            if o % 4 == 0 and 0 <= o // 4 < len(R.ptrs) and len(sq) >= 3: pd[delta(sq)].append((o // 4, sq))
        for _, o, sq in self.TS:
            if o % 4 == 0 and 0 <= o // 4 < len(self.pp) and len(sq) >= 3: td[delta(sq)].append((o // 4, sq))
        pstart = collections.defaultdict(dict)
        for d in self.E:
            if d['mod'] >= 0: pstart[d['mod']][d['rel']] = d
        for k, pl in pd.items():
            tl = td.get(k)
            if not tl or len({x[0] for x in pl}) != 1 or len({x[0] for x in tl}) != 1: continue
            (pm, psq), (tm, tsq) = pl[0], tl[0]
            for (fp, _), (ft, _) in zip(psq, tsq):
                d = pstart[pm].get(fp)
                if d: seed(d['name'], self.pp[tm] + ft, 2.5)
        return S

    # ------------------------------------------------------------------ DP over reference structs
    def _dp(self, chains, S, extra, SW=3.0):
        place = {}
        for mod, ch in chains.items():
            shifts = collections.Counter()
            for d in ch:
                for a, w in S.get(d['name'], {}).items(): shifts[a - d['off']] += w
            for s_, w in extra.get(mod, {}).items(): shifts[s_] += w
            if not shifts: continue
            cand = [s for s, _ in shifts.most_common(16)]; n, K = len(ch), len(cand)
            EV = [[None] * K for _ in range(n)]
            for i, d in enumerate(ch):
                for j, s in enumerate(cand):
                    sc, ver, ln, info = self.evidence(d, d['off'] + s)
                    sw = S.get(d['name'], {}).get(d['off'] + s, 0)
                    if sc > -20 and sw: sc += sw; ver = True
                    EV[i][j] = (sc, ver, ln, info)
            NEG = -1e9; D = [[NEG] * (K + 1) for _ in range(n)]; BK = [[0] * (K + 1) for _ in range(n)]
            for i in range(n):
                for j in range(K + 1):
                    own = 0.0 if j == K else EV[i][j][0]
                    if j < K and own <= -20: continue
                    if i == 0: D[i][j] = own; continue
                    best, bk = NEG, 0
                    for jp in range(K + 1):
                        v = D[i - 1][jp]
                        if v == NEG: continue
                        if jp != j: v -= 1.0 if K in (j, jp) else SW
                        if j < K and jp < K and ch[i]['off'] + cand[j] < ch[i - 1]['off'] + cand[jp] + EV[i - 1][jp][2]: continue
                        if v > best: best, bk = v, jp
                    if best > NEG: D[i][j] = best + own; BK[i][j] = bk
            j = max(range(K + 1), key=lambda jj: D[n - 1][jj]); path = [0] * n
            for i in range(n - 1, -1, -1):
                path[i] = j; j = BK[i][j]
            for i, d in enumerate(ch):
                j = path[i]
                if j == K: continue
                sc, ver, ln, info = EV[i][j]
                place[d['name']] = dict(addr=d['off'] + cand[j], shift=cand[j], score=sc, verified=ver and sc >= 2, len=ln, info=info)
        for mod, ch in chains.items():
            seq = [d for d in ch if d['name'] in place]
            for i, d in enumerate(seq):
                p = place[d['name']]
                if p['verified']: p['tier'] = 'verified'; continue
                L = next((place[x['name']] for x in reversed(seq[:i]) if place[x['name']]['verified']), None)
                Rr = next((place[x['name']] for x in seq[i + 1:] if place[x['name']]['verified']), None)
                if p['score'] < 0: p['tier'] = 'reject'
                elif L and Rr and L['shift'] == p['shift'] == Rr['shift']: p['tier'] = 'bracketed'
                elif (L and L['shift'] == p['shift']) or (Rr and Rr['shift'] == p['shift']): p['tier'] = 'one-sided'
                else: p['tier'] = 'reject'
        rank = {'verified': 0, 'bracketed': 1, 'one-sided': 2, 'reject': 3}
        occ = set(); final = {}
        for name, p in sorted(place.items(), key=lambda kv: (rank[kv[1]['tier']], -kv[1]['score'])):
            if p['tier'] == 'reject': continue
            rng = range(p['addr'], p['addr'] + max(1, p['len']))
            if any(x in occ for x in rng): p['tier'] = 'overlap-dropped'; continue
            occ.update(rng); final[name] = p
        return place, final

    def place(self):
        chains = collections.defaultdict(list)
        for d in self.E: chains[d['mod']].append(d)
        for ch in chains.values(): ch.sort(key=lambda d: d['off'])
        self.chains = chains
        S = self.seeds(); self.S = S
        self.log(f'seeds for {len(S)} parameters')
        place, final = self._dp(chains, S, {})
        ver = sorted((self.by[n]['off'], p['shift']) for n, p in final.items() if p['tier'] in ('verified', 'bracketed'))
        voffs = [o for o, _ in ver]; extra = collections.defaultdict(collections.Counter)
        for mod, ch in chains.items():
            k = bisect.bisect_left(voffs, ch[0]['off']); cands = {ver[j][1] for j in range(max(0, k - 3), min(len(ver), k + 3))}
            for s_ in cands: extra[mod][s_] += 1.0
            for d in ch:
                pm = self.PRA.get(d['off'])
                if not pm: continue
                for s0 in cands:
                    for dl in range(-0x600, 0x601, 2):
                        tm = self.TRA.get(d['off'] + s0 + dl)
                        if tm and (tm & pm): extra[mod][s0 + dl] += 0.5
            extra[mod] = collections.Counter(dict(extra[mod].most_common(10)))
        self.all_place, self.final = self._dp(chains, S, extra)
        self.gap = self.gapfill({n: p for n, p in self.final.items() if p['tier'] in ('verified', 'bracketed')})
        return self.result()

    # ------------------------------------------------------------------ local gap alignment
    def _align_gap(self, run, lo, hi, occ, TH=2.5):
        W = hi - lo
        if W <= 0 or W > 6000 or len(run) > 250: return {}
        evs = []
        for d in run:
            es = min(4, self.R.elsize(d)); row = {}
            for a in range(lo + (-lo) % es, hi, es):
                sc, ver, ln, info = self.evidence(d, a)
                if sc >= TH and ver and a + ln <= hi and not any(occ[a:a + ln]): row[a] = (sc, ln)
            evs.append(row)
        f = [0.0] * (W + 1); hist = []
        for i in range(len(run)):
            g = f[:]; ch = {}
            for a, (sc, ln) in evs[i].items():
                e = a + ln - lo; v = f[a - lo] + sc
                if v > g[e]: g[e] = v; ch[e] = (a, sc, ln)
            for x in range(1, W + 1):
                if g[x - 1] > g[x]: g[x] = g[x - 1]; ch.pop(x, None)
            hist.append((g, ch)); f = g
        res = {}; x = W
        for i in range(len(run) - 1, -1, -1):
            g, ch = hist[i]; pf = hist[i - 1][0] if i else [0.0] * (W + 1)
            while x > 0 and g[x] == g[x - 1]: x -= 1
            if x in ch and abs(g[x] - (pf[ch[x][0] - lo] + ch[x][1])) < 1e-9:
                a, sc, ln = ch[x]; res[run[i]['name']] = dict(addr=a, score=sc, len=ln); x = a - lo
        return res

    def _runs(self, ch, placed):
        out, cur, prev = [], [], None
        for d in ch:
            if d['name'] in placed:
                if cur: out.append((prev, cur, d)); cur = []
                prev = d
            else: cur.append(d)
        if cur: out.append((prev, cur, None))
        return out

    def _window(self, prevd, run, nextd, placed):
        tot = sum(d['len'] for d in run)
        if prevd is None and nextd is None: return None
        lo = placed[prevd['name']]['addr'] + placed[prevd['name']]['len'] if prevd else None
        hi = placed[nextd['name']]['addr'] if nextd else None
        if lo is None: lo = hi - tot - 0x80
        if hi is None: hi = lo + tot + 0x80
        return max(self.CAL_LO, lo), min(self.CAL_HI, hi)

    def gapfill(self, good):
        occ = bytearray(0x200000)
        for p in good.values(): occ[p['addr']:p['addr'] + max(1, p['len'])] = b'\x01' * max(1, p['len'])
        new = {}
        for ch in self.chains.values():
            for prevd, run, nextd in self._runs(ch, good):
                w = self._window(prevd, run, nextd, good)
                if not w: continue
                for n, r in self._align_gap(run, *w, occ).items():
                    d = self.by[n]; a, ln = r['addr'], r['len']
                    strong = d['kind'] in ('AXIS_PTS', 'VAL_BLK') or (self.b[a:a + ln] == self.R.bin[d['off']:d['off'] + ln] and nontrivial(self.b[a:a + ln]))
                    r['tier'] = 'gap-aligned' if strong else 'gap-candidate'
                    if strong: occ[a:a + max(1, ln)] = b'\x01' * max(1, ln)
                    new[n] = r
        return new

    # ------------------------------------------------------------------ results
    def result(self):
        res = {}
        for n, p in self.all_place.items():
            res[n] = dict(p)
        for n, g in self.gap.items():
            if n in res and res[n]['tier'] in ('verified', 'bracketed'): continue
            if g['tier'] == 'gap-aligned' or n not in res or res[n]['tier'] not in ('one-sided',):
                res[n] = dict(g, shift=None, verified=False)
        b = self.b
        for n, r in res.items():
            d = self.by[n]; amb = False
            if r['tier'] in TIERS and d['kind'] != 'VALUE' and r['len'] >= 6:
                a, L = r['addr'], r['len']; blob = b[a:a + L]; lo, hi = max(self.CAL_LO, a - 0x800), min(self.CAL_HI, a + 0x800)
                q = b.find(blob, lo, hi)
                while q != -1:
                    if q != a and (q - a) % 2 == 0: amb = True; break
                    q = b.find(blob, q + 1, hi)
            r['ambiguous_copy'] = amb
        self.res = res
        return res

    def unidentified(self, claimed: bytearray):
        """Well-formed 16-bit Bosch inline maps/curves not claimed by any definition."""
        b = self.b; out = []; a = self.CAL_LO
        while a < self.CAL_HI - 8:
            nx, ny = struct.unpack_from('<HH', b, a); found = None
            if 2 <= nx <= 32 and 2 <= ny <= 32 and a + 4 + 2 * (nx + ny + nx * ny) <= self.CAL_HI:
                e = a + 4 + 2 * (nx + ny + nx * ny)
                xs = struct.unpack_from(f'<{nx}h', b, a + 4); ys = struct.unpack_from(f'<{ny}h', b, a + 4 + 2 * nx)
                if strict_inc(xs) and strict_inc(ys) and not any(claimed[a:e]): found = ('MAP', nx, ny, a, e, xs, ys)
            if not found and 3 <= nx <= 32 and a + 2 + 4 * nx <= self.CAL_HI:
                e = a + 2 + 4 * nx; xs = struct.unpack_from(f'<{nx}h', b, a + 2)
                if strict_inc(xs) and not any(claimed[a:e]):
                    zs = struct.unpack_from(f'<{nx}h', b, a + 2 + 2 * nx)
                    if len(set(zs)) > 1 or nx >= 4: found = ('CURVE', nx, 1, a, e, xs, None)
            if found:
                out.append(found); claimed[found[3]:found[4]] = b'\x01' * (found[4] - found[3]); a = found[4] + found[4] % 2
            else:
                a += 2
        return out
