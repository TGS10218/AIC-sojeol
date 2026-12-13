"""mhtml(웹페이지 저장) -> 구조 유지 md. 사용: python -I mhtml_to_md.py <in.mhtml> <out.md>"""
import sys, email, re, html
from html.parser import HTMLParser
src, dst = sys.argv[1], sys.argv[2]
msg = email.message_from_bytes(open(src, 'rb').read())
h = next(p.get_payload(decode=True).decode(p.get_content_charset() or 'utf-8', 'replace')
         for p in msg.walk() if p.get_content_type() == 'text/html')
SKIP = {'script', 'style', 'svg', 'noscript', 'button', 'form', 'iframe'}
class P(HTMLParser):
    def __init__(s):
        super().__init__(); s.out=[]; s.skip=0; s.cell=False
    def handle_starttag(s, t, a):
        if t in SKIP: s.skip += 1; return
        if s.skip: return
        if re.fullmatch(r'h[1-6]', t): s.out.append('\n\n' + '#'*int(t[1]) + ' ')
        elif t == 'li': s.out.append('\n- ')
        elif t == 'tr': s.out.append('\n|')
        elif t in ('td','th'): s.out.append(' ')
        elif t == 'br': s.out.append('\n')
        elif t in ('p','div','dd','dt','table','ul','ol','blockquote'): s.out.append('\n')
    def handle_endtag(s, t):
        if t in SKIP: s.skip = max(0, s.skip-1); return
        if s.skip: return
        if t in ('td','th'): s.out.append(' |')
        elif re.fullmatch(r'h[1-6]|p|div|li|tr|table', t): s.out.append('\n')
    def handle_data(s, d):
        if not s.skip: s.out.append(d)
p = P(); p.feed(h)
t = html.unescape(''.join(p.out))
t = re.sub(r'[ \t ​]+', ' ', t)
t = re.sub(r' *\n *', '\n', t)
t = re.sub(r'\[편집\]', '', t)
t = re.sub(r'\n{3,}', '\n\n', t)
open(dst, 'w', encoding='utf-8').write(t.strip() + '\n')
print(dst, len(t))
