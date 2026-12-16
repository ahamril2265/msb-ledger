"""Minimal reader for Peachtree (Pervasive/Btrieve 9) .DAT files + DDF dictionary.

Reverse-engineered:
  page 0 'FC'  : file control record, page size u16 @0x08
  'PP' pages  : page allocation table (shadow-paged pairs; higher usage count wins)
                entry = [u8 0][u8 type][u16 physical page]
  data page   : type byte 0x56 at [1]; slot count u16 @10; slot table of u16 offsets at end of page
  record      : 4-byte header then RLE stream: [u16 litLen][lit][u16 runLen][u8 byte] ...
"""
import re, struct, collections, datetime

def load_ddf(folder):
    fdd = open(f"{folder}/FILE.DDF", "rb").read()
    files = {}
    for m in re.finditer(rb'(..)([A-Za-z][A-Za-z0-9_ ]{1,19}\x20*)', fdd):
        s = m.start()
        if s + 86 > len(fdd): continue
        fid = struct.unpack('<H', fdd[s:s+2])[0]
        loc = fdd[s+22:s+86].split(b'\0')[0].decode('latin1').strip()
        if loc.upper().endswith('.DAT') and 0 < fid < 2000:
            files[fid] = (fdd[s+2:s+22].decode('latin1').strip(), loc.lstrip('.\\'))
    fld = open(f"{folder}/FIELD.DDF", "rb").read()
    fields = collections.defaultdict(dict)
    for m in re.finditer(rb'[A-Za-z][A-Za-z0-9_ ]{19}', fld):
        s = m.start() - 4
        if s < 0: continue
        xid, fl = struct.unpack('<HH', fld[s:s+4]); t = fld[s+24]
        off, sz = struct.unpack('<HH', fld[s+25:s+29])
        name = fld[s+4:s+24].decode('latin1').strip()
        if xid != 0xFFFF and 0 < fl < 60 and t < 30 and off + sz <= 8000 and 0 < sz < 2000 and off < 8000 and name not in fields[fl]:
            fields[fl][name] = (off, t, sz)
    files.setdefault(10, ('LineItem', 'LINEITEM.DAT'))
    return files, fields

def _pages(d):
    ps = struct.unpack('<H', d[8:10])[0]
    return ps, [d[i:i+ps] for i in range(0, len(d), ps)]

def current_data_pages(d):
    ps, pages = _pages(d)
    pp = [(i, struct.unpack('<I', p[4:8])[0]) for i, p in enumerate(pages) if p[:2] == b'PP']
    live = set()
    for a, b in zip(pp[0::2], pp[1::2]):
        pat = pages[max(a, b, key=lambda x: x[1])[0]]
        for k in range(8, ps - 3, 4):
            phys = struct.unpack('<H', pat[k+2:k+4])[0]
            if pat[k+1] == 0x56 and phys < len(pages): live.add(phys)
    return ps, [pages[i] for i in sorted(live)]

def _decode(buf, pos, end):
    out = bytearray()
    while pos + 2 <= end:
        n = struct.unpack('<H', buf[pos:pos+2])[0]; pos += 2
        if pos + n > end: break
        out += buf[pos:pos+n]; pos += n
        if pos + 3 > end: break
        r = struct.unpack('<H', buf[pos:pos+2])[0]; out += bytes([buf[pos+2]]) * r; pos += 3
    return bytes(out)

def records(path):
    d = open(path, 'rb').read()
    ps, pages = current_data_pages(d)
    frags = {}                                   # (pageId, slot) -> (header, raw bytes)
    for pg in pages:
        pid = struct.unpack('<H', pg[2:4])[0]
        cnt = struct.unpack('<H', pg[10:12])[0]
        if cnt == 0xFFFF or 2 * cnt >= ps: continue
        tab = ps - 2 * cnt
        slots = [struct.unpack('<H', pg[ps-2-2*i:ps-2*i])[0] for i in range(cnt)]
        bounds = sorted(set(slots)) + [tab]
        for i, o in enumerate(slots):
            if o < 12 or o >= tab: continue
            end = min(b for b in bounds if b > o)
            if o + 4 <= end: frags[(pid, i)] = (pg[o:o+4], pg[o+4:end])
    def ptr(h): return None if h == b'\xff' * 4 else (h[1] | h[2] << 8, h[3])
    targets = {ptr(h) for h, _ in frags.values()} - {None}
    for key, (h, raw) in frags.items():
        if key in targets or h == b'\0' * 4: continue
        buf, seen = bytearray(raw), {key}
        nxt = ptr(h)
        while nxt and nxt in frags and nxt not in seen:
            seen.add(nxt); h2, r2 = frags[nxt]; buf += r2; nxt = ptr(h2)
        rec = _decode(bytes(buf), 0, len(buf))
        if len(rec) >= 20: yield rec

def _val(rec, off, t, sz):
    b = rec[off:off+sz]
    if len(b) < sz: return None
    if t in (0, 11): return b.split(b'\0')[0].decode('latin1').strip()
    if t == 2 and sz == 8: return round(struct.unpack('<d', b)[0], 4)
    if t == 3 and sz == 4:
        dd, mm, yy = b[0], b[1], struct.unpack('<H', b[2:4])[0]
        try: return datetime.date(yy, mm, dd).isoformat()
        except ValueError: return None
    if t == 7: return bool(b[0])
    if t in (1, 14): return int.from_bytes(b, 'little', signed=(t == 1))
    return b.hex()

def table(folder, file_name, want=None):
    files, fields = load_ddf(folder)
    fid = next(k for k, v in files.items() if v[0].lower() == file_name.lower())
    flds = fields[fid]
    if want: flds = {k: flds[k] for k in want if k in flds}
    for rec in records(f"{folder}/{files[fid][1]}"):
        yield {k: _val(rec, *v) for k, v in flds.items()}
