"""나무위키 변환본 정리: 내비박스·광고·라이선스 제거, 각주 분리, 머리말 추가. 사용: python -I mhtml_clean_namu.py <변환본.md> <원본.mhtml> <결과.md>"""
import sys, re, email
raw, mh, dst = sys.argv[1:4]
loc = email.message_from_bytes(open(mh,'rb').read()).get('Snapshot-Content-Location','')
L = open(raw, encoding='utf-8').read().split('\n')
title = next(l for l in L if l.startswith('# '))[2:]
mod = next((l for l in L if l.startswith('최근 수정 시각')), '')
s = '\n'.join(L)
# 상단 분류표(내비박스) 제거
s = re.sub(r'대화형 인공지능 서비스.*?SillyTavern', '', s, count=1, flags=re.S)
body = s[s.index(next(l for l in L if l.startswith('# '))):]
body = body[body.index('\n')+1:]
lic = body.find('이 저작물은 CC BY')
body = body[:lic] if lic >= 0 else body
lines = body.split('\n')
# 광고(업체명, 도메인, 홍보 문구 3줄) 제거
dom = re.compile(r'^(www\.|m\.)?[\w.-]+\.(com|co\.kr|kr|net)(/\S*)?$')
drop = set()
for i, l in enumerate(lines):
    if dom.match(l.strip()) and 'namu' not in l:
        drop |= {i-1, i, i+1}
lines = [l for i, l in enumerate(lines) if i not in drop]
out = []
for l in lines:
    if re.fullmatch(r'\s*[#|\-]*\s*#?\s*\|?\s*', l): out.append(''); continue
    if re.match(r'^\d+\. .+\d+\. ', l) or l in ('편집토론역사',) or re.fullmatch(r'\d+', l): continue
    if l.startswith('[1] '):  # 각주를 한 줄씩
        out.append('\n## 각주\n'); out += ['- ' + f for f in re.split(r'(?=\[\d+\] )', l) if f.strip()]
        continue
    out.append(l)
b = re.sub(r'\n{3,}', '\n\n', '\n'.join(out)).strip()
head = f"""# {title} (나무위키 본문 변환본)

- 원본: `docs/ref/{mh.split('/')[-1]}`
- 원본 주소: {loc or '(기록 없음)'}
- 원본 {mod}
- 변환: 메뉴·분류표·광고·라이선스 문구를 빼고 제목·목록·표 구조만 남김. 본문 문장은 고치지 않음
- 주의: 나무위키는 검증되지 않은 서술이 있을 수 있음. 근거로 인용할 때는 원 자료로 다시 확인
- 라이선스: 원문은 CC BY-NC-SA 2.0 KR

---

"""
open(dst,'w',encoding='utf-8').write(head + b + '\n')
print(dst, len(b))
