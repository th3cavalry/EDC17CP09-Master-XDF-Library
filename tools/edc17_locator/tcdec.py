"""Minimal TriCore (TC1.3) decoder for calibration-reference tracing: ld.a aX,[a9]off -> uses of [aX]off."""
import struct, collections
LD_BO={0x20:('ld.b',1),0x21:('ld.bu',1),0x22:('ld.h',2),0x23:('ld.hu',2),0x24:('ld.w',4),0x25:('ld.d',8),0x26:('ld.a',4),0x27:('ld.da',8),0x28:('ld.q',2)}
ST_BO={0x20:('st.b',1),0x22:('st.h',2),0x24:('st.w',4),0x25:('st.d',8),0x26:('st.a',4),0x27:('st.da',8),0x28:('st.q',2)}
def sx(v,bits): return v-(1<<bits) if v&(1<<(bits-1)) else v
def off16_bol(w): return sx(((w>>16)&0x3F)|(((w>>28)&0xF)<<6)|(((w>>22)&0x3F)<<10),16)
def off10_bo(w): return sx(((w>>16)&0x3F)|(((w>>28)&0xF)<<6),10)
def decode(buf,pos):
    """Return (length, info) where info is a tuple describing relevant semantics or None.
    info kinds: ('mem', mnem, base_areg, off, dest_areg_or_None, size, modifies_base)
                ('awrite', areg)  -- instruction writes an address register (kill tracking)
                ('stop',)         -- unconditional control transfer / return
                ('call',)"""
    b0=buf[pos]
    if b0 & 1:   # 32-bit
        if pos+4>len(buf): return 4,('stop',)
        w=struct.unpack_from('<I',buf,pos)[0]; a=(w>>8)&0xF; bb=(w>>12)&0xF
        if b0==0x99: return 4,('mem','ld.a',bb,off16_bol(w),a,4,False)
        if b0==0x19: return 4,('mem','ld.w',bb,off16_bol(w),None,4,False)
        if b0==0xD9: return 4,('mem','lea',bb,off16_bol(w),a,0,False)
        if b0==0x59: return 4,('mem','st.w',bb,off16_bol(w),None,4,False)
        if b0==0xB5: return 4,('mem','st.a',bb,off16_bol(w),None,4,False)
        if b0 in (0x09,0x89,0x49):
            op2=(w>>22)&0x3F; o=off10_bo(w)
            if b0==0x09:
                base=op2 & 0x30; kind=op2 & 0x0F|0x20
                if kind in LD_BO:
                    mn,sz=LD_BO[kind]; dst=a if mn in('ld.a','ld.da') else None
                    return 4,('mem',mn,bb,o,dst,sz,base!=0x20)
            if b0==0x89:
                base=op2&0x30; kind=op2&0x0F|0x20
                if kind in ST_BO:
                    mn,sz=ST_BO[kind]; return 4,('mem',mn,bb,o,None,sz,base!=0x20)
            if b0==0x49 and op2==0x28: return 4,('mem','lea',bb,o,a,0,False)
            return 4,None
        if b0==0x91: return 4,('awrite',(w>>28)&0xF)              # movh.a
        if b0==0x01: return 4,('awrite',(w>>28)&0xF)              # RR addr arith (mov.aa/add.a/...)
        if b0 in (0x1D,0x9D,0xDD): return 4,('stop',)             # j, ja, jla(treated as stop)
        if b0 in (0x6D,0xED,0x5D): return 4,('call',)             # call, calla, jl
        if b0==0x2D: return 4,('stop',)                           # calli/ji/jli
        if b0==0x0D:
            op2=(w>>22)&0x3F
            if op2 in (0x06,0x07): return 4,('stop',)            # ret, rfe
            return 4,None
        if b0==0x85 or b0==0xA5: return 4,None
        return 4,None
    else:        # 16-bit
        if pos+2>len(buf): return 2,('stop',)
        h=struct.unpack_from('<H',buf,pos)[0]; r1=(h>>8)&0xF; r2=(h>>12)&0xF
        # SLR: dest r1, base r2, zero offset
        if b0 in (0x14,0x94,0x54,0xD4,0x04,0x84,0x44,0xC4):
            mn={0x14:'ld.bu',0x94:'ld.h',0x54:'ld.w',0xD4:'ld.a',0x04:'ld.bu',0x84:'ld.h',0x44:'ld.w',0xC4:'ld.a'}[b0]
            sz={'ld.bu':1,'ld.h':2,'ld.w':4,'ld.a':4}[mn]
            return 2,('mem',mn,r2,0,r1 if mn=='ld.a' else None,sz,b0 in (0x04,0x84,0x44,0xC4))
        # SLRO: dest r1, base A15, off4 = r2 scaled
        if b0 in (0x08,0x88,0x48,0xC8):
            mn,sc={0x08:('ld.bu',1),0x88:('ld.h',2),0x48:('ld.w',4),0xC8:('ld.a',4)}[b0]
            return 2,('mem',mn,15,r2*sc,r1 if mn=='ld.a' else None,sc,False)
        # SRO: base r2 (bits 15:12), off4 = r1 (bits 11:8) scaled, dest D15/A15
        if b0 in (0x0C,0x8C,0x4C,0xCC):
            mn,sc={0x0C:('ld.bu',1),0x8C:('ld.h',2),0x4C:('ld.w',4),0xCC:('ld.a',4)}[b0]
            return 2,('mem',mn,r2,r1*sc,15 if mn=='ld.a' else None,sc,False)
        if b0 in (0x2C,0xAC,0x6C,0xEC):
            mn,sc={0x2C:('st.b',1),0xAC:('st.h',2),0x6C:('st.w',4),0xEC:('st.a',4)}[b0]
            return 2,('mem',mn,r2,r1*sc,None,sc,False)
        if b0 in (0x28,0xA8,0x68,0xE8):
            mn,sc={0x28:('st.b',1),0xA8:('st.h',2),0x68:('st.w',4),0xE8:('st.a',4)}[b0]
            return 2,('mem',mn,15,r2*sc,None,sc,False)
        # SSR: base r2 (bits 15:12), data reg r1 (bits 11:8), zero offset
        if b0 in (0x34,0xB4,0x74,0xF4,0x24,0xA4,0x64,0xE4):
            mn,sc={0x34:('st.b',1),0xB4:('st.h',2),0x74:('st.w',4),0xF4:('st.a',4),
                   0x24:('st.b',1),0xA4:('st.h',2),0x64:('st.w',4),0xE4:('st.a',4)}[b0]
            return 2,('mem',mn,r2,0,None,sc,b0 in (0x24,0xA4,0x64,0xE4))
        if b0 in (0x40,0x60,0x30,0xB0,0x20,0xD8,0x98): return 2,('awrite',15 if b0 in(0xD8,0x98) else r1)  # mov.aa, mov.a, add.a, add.a imm, sub.a sp, ld.a a15,[a10]
        if b0==0x3C: return 2,('stop',)                            # j disp8
        if b0==0x5C: return 2,('call',)                            # call disp8
        if b0==0xDC: return 2,('stop',)                            # ji
        if b0==0x00 and r2==0x9: return 2,('stop',)                # ret
        if b0==0x00 and r2==0x8: return 2,('stop',)                # rfe
        return 2,None

def scan_a9(buf, lo, hi, max_ins=80, a9_bias=0):
    """Find ld.a aX,[a9]off and record uses. Returns refs[(a9off)] -> Counter{(fieldoff, mnem)}, plus raw sites."""
    refs=collections.defaultdict(collections.Counter); sites=0; site_list=[]
    p=lo
    while p<hi-4:
        if buf[p]==0x99 and (buf[p+1]>>4)==9:
            w=struct.unpack_from('<I',buf,p)[0]; dst=(w>>8)&0xF; a9off=off16_bol(w)+a9_bias
            sites+=1
            tracked={dst:0}   # areg -> extra offset (from lea chaining)
            seq=[]
            q=p+4; n=0
            while n<max_ins and q<hi-2 and tracked:
                L,info=decode(buf,q); q+=L; n+=1
                if info is None: continue
                k=info[0]
                if k=='stop': break
                if k=='call':
                    for r in list(tracked):
                        if r<12: del tracked[r]
                    continue
                if k=='awrite':
                    tracked.pop(info[1],None); continue
                _,mn,base,off,dst2,sz,modbase=info
                if base in tracked:
                    fo=tracked[base]+off
                    refs[a9off][(fo,mn)]+=1; seq.append((fo,mn))
                    if modbase: del tracked[base]
                    if mn=='lea' and dst2 is not None and dst2!=base:
                        tracked[dst2]=fo
                        continue
                if dst2 is not None:
                    if mn=='lea' and base in tracked:
                        pass
                    elif dst2 in tracked: del tracked[dst2]
            site_list.append((p,a9off,tuple(seq)))
            p+=4
        else:
            p+=2
    scan_a9.sites=site_list
    return refs, sites
