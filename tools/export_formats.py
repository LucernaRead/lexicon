"""Export one public direction (lexicon-SRC-TGT.sqlite) to common dictionary formats:
  jsonl/lexicon-SRC-TGT.jsonl.gz      one headword per line: {headword, entries: [{pos, gender, pronunciation, senses:
                                      [{translations, definition, source}]}], forms}
  stardict/lexicon-SRC-TGT.zip        .ifo .idx .dict .syn (HTML articles; inflected forms in .syn)
  yomitan/lexicon-SRC-TGT.zip         Yomitan format 3 (term banks; inflected forms point to their headword)
  tei/lexicon-SRC-TGT.tei.xml.gz      TEI P5 dictionary (FreeDict style)
An entry is a lexeme with translations; lemma-level translations (upstream could not tell the homograph) form an entry
without a part of speech. Usage: export_formats.py SQLITE OUT_DIR SRC TGT"""
import collections, gzip, html, io, json, os, sqlite3, struct, sys, zipfile
from xml.sax.saxutils import escape

DB, OUT, SRC, TGT = sys.argv[1:5]
NAME = f'lexicon-{SRC}-{TGT}'
TITLE = f'Lucerna Lexicon {SRC}-{TGT}'
LICENSE = 'CC BY-SA 4.0; includes GPL-licensed sources (Apertium, Ding): see LICENSES.txt'
db = sqlite3.connect(f'file:{DB}?mode=ro', uri=True)


def pron(p):
    if not p:
        return {}
    p = json.loads(p)
    out = {k: v for k, v in p.items() if k != 'ipa' and v}
    if p.get('ipa'):
        out['ipa'] = p['ipa'][:2]
    return out


def add_words(senses, words, definition, source):
    seen = {w for s in senses for w in s['translations']}
    words = [w for w in words if w not in seen]
    if words or definition:
        senses.append({'translations': words, 'definition': definition, 'source': source})


lexemes = {r[0]: r[1:] for r in db.execute(
    'SELECT id, lemma, lemma_key, entry, upos, gender, pronunciation FROM lexeme')}
order = {r[0]: r[1] for r in db.execute('SELECT id, ord FROM sense')}
by_lexeme, by_key = collections.defaultdict(list), collections.defaultdict(list)
for gid, sid, lid, key, words, definition, source in db.execute(
        'SELECT id, sense_id, lexeme_id, lemma_key, words, definition, source_id FROM gloss WHERE target = ? '
        'ORDER BY id', (TGT,)):
    item = (order.get(sid, 10 ** 6), gid, json.loads(words), definition, source)
    (by_lexeme[lid] if lid else by_key[key]).append(item)
has_grade = db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'grade'").fetchone()
grade = {k: {'score': s, 'source': src} for k, s, src in db.execute(
    'SELECT lemma_key, score, source FROM grade WHERE lang = ?', (SRC,))} if has_grade else {}
key_lemma = {}
for lid, (lemma, key, *_rest) in lexemes.items():
    key_lemma.setdefault(key, lemma)
heads = collections.OrderedDict()
for lid in sorted(by_lexeme):
    lemma, key, entry, upos, gender, p = lexemes[lid]
    senses = []
    for _, _, words, definition, source in sorted(by_lexeme[lid]):
        add_words(senses, words, definition, source)
    if senses:
        heads.setdefault(entry or lemma, []).append(
            {'pos': upos, 'gender': gender, 'pronunciation': pron(p), 'difficulty': grade.get(key), 'senses': senses,
             'lexeme': lid})
for key in sorted(by_key):
    senses = []
    for _, _, words, definition, source in sorted(by_key[key]):
        add_words(senses, words, definition, source)
    if senses:
        heads.setdefault(key_lemma.get(key, key), []).append(
            {'pos': None, 'gender': None, 'pronunciation': {}, 'difficulty': grade.get(key), 'senses': senses,
             'lexeme': None})
forms_of = collections.defaultdict(set)
lex_head = {e['lexeme']: h for h, es in heads.items() for e in es if e['lexeme']}
for lid, form in db.execute('SELECT lexeme_id, form FROM form'):
    h = lex_head.get(lid)
    if h and form != h:
        forms_of[h].add(form)
os.makedirs(OUT, exist_ok=True)
for d in ('jsonl', 'stardict', 'yomitan', 'tei'):
    os.makedirs(f'{OUT}/{d}', exist_ok=True)
public = lambda e: {k: v for k, v in e.items() if k != 'lexeme'}

with gzip.open(f'{OUT}/jsonl/{NAME}.jsonl.gz', 'wt', encoding='utf-8') as f:
    for h, es in heads.items():
        f.write(json.dumps({'headword': h, 'entries': [public(e) for e in es], 'forms': sorted(forms_of[h])},
                           ensure_ascii=False) + '\n')


def article(es):
    out = []
    for e in es:
        meta = ' '.join(x for x in (e['pos'] and e['pos'].lower(), e['gender'],
                                     ' '.join(f'/{i.strip("/")}/' for i in e['pronunciation'].get('ipa', [])),
                                     e['difficulty'] and f'difficulty {e["difficulty"]["score"]:.1f}/5') if x)
        if meta:
            out.append(f'<i>{html.escape(meta)}</i>')
        items = []
        for s in e['senses']:
            t = html.escape(', '.join(s['translations']))
            if s['definition']:
                t += (' — ' if t else '') + f'<span>{html.escape(s["definition"])}</span>'
            items.append(f'<li>{t}</li>')
        out.append(f'<ol>{"".join(items)}</ol>')
    return ''.join(out)


def stardict_key(w):
    b = w.encode()
    return bytes(c + 32 if 65 <= c <= 90 else c for c in b), b


words = sorted(heads, key=stardict_key)
index = {w: i for i, w in enumerate(words)}
dict_bytes, idx = io.BytesIO(), io.BytesIO()
for w in words:
    a = article(heads[w]).encode()
    idx.write(w.encode() + b'\0' + struct.pack('>II', dict_bytes.tell(), len(a)))
    dict_bytes.write(a)
syn_pairs = sorted({(form, index[h]) for h, fs in forms_of.items() for form in fs if form not in index},
                   key=lambda p: stardict_key(p[0]))
syn = b''.join(form.encode() + b'\0' + struct.pack('>I', i) for form, i in syn_pairs)
ifo = (f"StarDict's dict ifo file\nversion=3.0.0\nbookname={TITLE}\nwordcount={len(words)}\n"
       f"synwordcount={len(syn_pairs)}\nidxfilesize={idx.tell()}\nsametypesequence=h\n"
       f"description={LICENSE}\nwebsite=https://github.com/LucernaRead/lexicon\n")
with zipfile.ZipFile(f'{OUT}/stardict/{NAME}.zip', 'w', zipfile.ZIP_DEFLATED) as z:
    z.writestr(f'{NAME}/{NAME}.ifo', ifo)
    z.writestr(f'{NAME}/{NAME}.idx', idx.getvalue())
    z.writestr(f'{NAME}/{NAME}.dict', dict_bytes.getvalue())
    z.writestr(f'{NAME}/{NAME}.syn', syn)

YLANG = lambda l: l.split('-')[0]
terms, seq = [], 0
for h, es in heads.items():
    for e in es:
        seq += 1
        reading = e['pronunciation'].get('kana', '') if isinstance(e['pronunciation'].get('kana'), str) else ''
        gloss = [', '.join(s['translations']) + (f' ({s["definition"]})' if s['definition'] else '')
                 for s in e['senses']]
        level = f'difficulty-{round(e["difficulty"]["score"])}' if e['difficulty'] else ''
        terms.append([h, reading, (e['pos'] or '').lower(), '', 0, [g for g in gloss if g], seq, level])
for h, fs in forms_of.items():
    for form in sorted(fs):
        seq += 1
        terms.append([form, '', 'form', '', -1, [[h, []]], seq, ''])
tags = sorted({t[2] for t in terms if t[2]})
with zipfile.ZipFile(f'{OUT}/yomitan/{NAME}.zip', 'w', zipfile.ZIP_DEFLATED) as z:
    z.writestr('index.json', json.dumps({
        'title': TITLE, 'revision': '2026-12-06', 'format': 3, 'sequenced': True, 'author': 'Lucerna',
        'url': 'https://github.com/LucernaRead/lexicon', 'description': f'{SRC} to {TGT} learner dictionary',
        'attribution': LICENSE, 'sourceLanguage': YLANG(SRC), 'targetLanguage': YLANG(TGT)}, ensure_ascii=False))
    levels = [[f'difficulty-{n}', 'frequent', 0, f'learner difficulty {n} of 0-5 (higher is harder)', 0]
              for n in range(6)]
    z.writestr('tag_bank_1.json', json.dumps([[t, 'partOfSpeech', 0, t, 0] for t in tags] + levels,
                                             ensure_ascii=False))
    for n in range(0, len(terms), 10000):
        z.writestr(f'term_bank_{n // 10000 + 1}.json', json.dumps(terms[n:n + 10000], ensure_ascii=False))

with gzip.open(f'{OUT}/tei/{NAME}.tei.xml.gz', 'wt', encoding='utf-8') as f:
    f.write('<?xml version="1.0" encoding="UTF-8"?>\n<TEI xmlns="http://www.tei-c.org/ns/1.0">\n'
            f'<teiHeader><fileDesc><titleStmt><title>{escape(TITLE)}</title></titleStmt>'
            f'<publicationStmt><publisher>Lucerna</publisher><availability><licence>{escape(LICENSE)}</licence>'
            '</availability></publicationStmt><sourceDesc><p>See LICENSES.txt for every source.</p></sourceDesc>'
            f'</fileDesc></teiHeader>\n<text><body xml:lang="{escape(SRC)}">\n')
    for h, es in heads.items():
        for e in es:
            parts = [f'<form type="lemma"><orth>{escape(h)}</orth>']
            for i in e['pronunciation'].get('ipa', []):
                parts.append(f'<pron>{escape(i)}</pron>')
            parts.append('</form>')
            for form in sorted(forms_of[h]):
                parts.append(f'<form type="inflected"><orth>{escape(form)}</orth></form>')
            if e['difficulty']:
                parts.append(f'<usg type="difficulty" subtype="{e["difficulty"]["source"]}">'
                             f'{e["difficulty"]["score"]:.2f}</usg>')
            if e['pos'] or e['gender']:
                parts.append('<gramGrp>' + (f'<pos>{escape(e["pos"])}</pos>' if e['pos'] else '') +
                             (f'<gen>{escape(e["gender"])}</gen>' if e['gender'] else '') + '</gramGrp>')
            for s in e['senses']:
                cits = ''.join(f'<cit type="trans" xml:lang="{escape(TGT)}"><quote>{escape(w)}</quote></cit>'
                               for w in s['translations'])
                d = f'<def xml:lang="{escape(TGT)}">{escape(s["definition"])}</def>' if s['definition'] else ''
                parts.append(f'<sense source="#{escape(s["source"])}">{cits}{d}</sense>')
            f.write(f'<entry>{"".join(parts)}</entry>\n')
    f.write('</body></text>\n</TEI>\n')
print(NAME, 'headwords', len(heads), 'entries', sum(len(es) for es in heads.values()), 'forms', len(syn_pairs))
