// 문서(.md)를 이미지·다이어그램이 들어간 단독 PDF로 내보냄 (Google Drive 등에서 images/ 폴더 없이 보기용)
// 사용: node docs/tools/export_pdf.js [문서 ID ...]   예) node docs/tools/export_pdf.js PRD SB   (생략 시 전체)
// 필요: Chrome 또는 Edge, 인터넷 (marked·mermaid를 CDN에서 불러옴), 설치할 패키지 없음
const fs = require('fs'), path = require('path'), os = require('os'), { execFileSync } = require('child_process');

const ROOT = path.resolve(__dirname, '..', 'doc_dev');
const OUT = path.resolve(__dirname, '..', 'export');
// Edge도 Chromium이라 같은 헤드리스 옵션이 동작함
const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe'].find(p => fs.existsSync(p));
if (!CHROME) { console.error('Chrome이나 Edge를 찾지 못함'); process.exit(1); }
const want = process.argv.slice(2).map(s => s.toUpperCase());

const docs = fs.readdirSync(ROOT).filter(d => /^\d\d\./.test(d))
  .map(d => ({ id: d.slice(3), dir: path.join(ROOT, d), file: path.join(ROOT, d, `${d.slice(3)}_MPj-01.md`) }))
  .filter(d => fs.existsSync(d.file) && (!want.length || want.includes(d.id)));

const css = `body{font-family:"Noto Sans KR",sans-serif;font-size:10.5pt;line-height:1.6;color:#1f2433;max-width:180mm;margin:0 auto}
h1{font-size:20pt;border-bottom:2px solid #4F46E5;padding-bottom:4px}h2{font-size:15pt;margin-top:22px;border-bottom:1px solid #e3e4ec}h3{font-size:12.5pt}
table{border-collapse:collapse;width:100%;margin:8px 0;font-size:9pt;page-break-inside:auto}th,td{border:1px solid #d6d7e0;padding:4px 6px;vertical-align:top}th{background:#F1F1F6}
tr{page-break-inside:avoid}img{max-width:100%;page-break-inside:avoid}code{background:#F1F1F6;padding:0 3px;border-radius:3px;font-size:9pt}
pre{background:#F7F7FB;padding:8px;font-size:8.5pt;white-space:pre-wrap}.mermaid{text-align:center;page-break-inside:avoid}
@page{size:A4;margin:16mm 14mm}`;

fs.mkdirSync(OUT, { recursive: true });
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), 'mpj-export-'));
for (const d of docs) {
  const md = fs.readFileSync(d.file, 'utf8');
  const html = `<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<base href="${'file:///' + d.dir.replace(/\\/g, '/') + '/'}"><title>${d.id}_MPj-01</title><style>${css}</style>
<script src="https://cdn.jsdelivr.net/npm/marked/marked.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.min.js"></script></head><body>
<script id="src" type="text/plain">${md.replace(/<\/script/gi, '<\\/script')}</script><main id="doc"></main>
<script>
const r = new marked.Renderer(); const code = r.code.bind(r);
r.code = (t) => t.lang === 'mermaid' ? '<div class="mermaid">' + t.text + '</div>' : code(t);
document.getElementById('doc').innerHTML = marked.parse(document.getElementById('src').textContent, { renderer: r });
mermaid.initialize({ startOnLoad: false, theme: 'default' }); mermaid.run();
</script></body></html>`;
  const h = path.join(tmp, d.id + '.html'); fs.writeFileSync(h, html);
  const pdf = path.join(OUT, `${d.id}_MPj-01.pdf`);
  execFileSync(CHROME, ['--headless=new', '--disable-gpu', '--allow-file-access-from-files', '--no-pdf-header-footer',
    '--virtual-time-budget=15000', `--print-to-pdf=${pdf}`, 'file:///' + h.replace(/\\/g, '/')], { stdio: 'ignore' });
  console.log('ok', path.relative(process.cwd(), pdf), Math.round(fs.statSync(pdf).size / 1024) + 'KB');
}
fs.rmSync(tmp, { recursive: true, force: true });
