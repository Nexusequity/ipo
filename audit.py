import re, json, sys
from collections import Counter
t = open(sys.argv[1], encoding='utf-8').read()
D = json.loads(re.search(r'const DATA = (\[.*?\]);\n', t, re.S).group(1))
print('rows', len(D), Counter(d['category'] for d in D), Counter(d.get('status') for d in D))
L = [d for d in D if d.get('status') == 'Listed']
print('\nCHANGE% vs list price mismatch >0.3:')
for d in L:
    lp, c, p = d['listOpenPrice'], d['cmp'], d['pctChange']
    if lp and c is not None and p is not None:
        exp = (c / lp - 1) * 100
        if abs(exp - p) > 0.3:
            print(' ', d['company'], lp, c, p, 'expected', round(exp, 2), 'vsIssue', round((c / d['issuePrice'] - 1) * 100, 2))
print('\nlist==issue:', sum(1 for d in L if d['listOpenPrice'] == d['issuePrice']))
for d in L:
    if d['listOpenPrice'] == d['issuePrice']: print('  ', d['listingDate'], d['company'], d['issuePrice'])
print('\nno symbol:', sum(1 for d in L if not d['symbol']), ' no symbol & no bse:', [d['company'] for d in L if not d['symbol'] and not d['bseCode']])
for k in ('symbol', 'bseCode'):
    c = Counter(d[k] for d in D if d[k])
    print('dup', k, [x for x in c if c[x] > 1])
print('\nexchanges', Counter(d['listingAt'] for d in D))
print('SME on BSE,NSE / MB on SME:', [d['company'] for d in D if (d['category'] == 'SME') == (d['listingAt'] in ('BSE, NSE', 'BSE', 'NSE'))])
print('blank subsector', [d['company'] for d in D if not d.get('subSector')])
print('\nOUTLIERS:')
for d in L:
    ip, lp, c = d['issuePrice'], d['listOpenPrice'], d['cmp']
    if c / ip > 4 or c / ip < 0.25 or lp / ip > 1.9 or lp / ip < 0.5:
        print('  ', d['listingDate'], d['company'], ip, lp, c)
print('\nREIT/InvIT:', [d['company'] for d in D if re.search(r'REIT|InvIT|Trust', d['company'], re.I)])
names = sorted(d['company'] for d in D)
print('\nshort/odd names:', [n for n in names if len(n.split()) <= 2])
dates = Counter(d['listingDate'][-8:] for d in L)
print('by month', sorted(dates.items(), key=lambda x: x[0]))
for n in ['Hexagon', 'Sonaselection', 'Milky', 'Onemi', 'Annu', 'Hero Motors', 'Vishwas', 'Deepa', 'Jio', 'Grover', 'GRE', 'E to E', 'Waterways', 'Aastha', 'C K K', 'Powerica', 'Encube']:
    for d in D:
        if d['company'].startswith(n): print(' ', d['company'], d['listingDate'], d['issuePrice'], d['listOpenPrice'], d['cmp'], d['pctChange'], d['symbol'], d['bseCode'], d['listingAt'])
print('\nmissing 10 MB check:', [n for n in ['Fusion CX', 'HD Fire', 'Vishal Nirmiti', 'Skyways', 'Horizon Industrial', 'Dhoot', 'Molbio', 'Leap India', 'Manipal Health', 'Amir Chand'] if not any(d['company'].startswith(n) for d in D)])
