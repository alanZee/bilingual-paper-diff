// 安装 Playwright 和 Chromium 后运行 node tests/equations.cjs。
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const {resolve} = require('node:path');
const {chromium} = require('playwright');

const html = execFileSync(process.env.PYTHON || 'python3', ['-c',String.raw`
import manuscript, render
source = r"""\begin{gather}
a=0 \label{a}\\[2pt]
b=\frac{1}{2} \label{b}
\end{gather}
\begin{align}\label{c}
a&=1\notag\\
b&=2
\end{align}
\begin{equation}\label{d}
\begin{aligned}x&=1\\y&=2\end{aligned}
\end{equation}
\begin{alignat}{1}
u&=\begin{pmatrix}1\\2\end{pmatrix}\label{e}\\
v&=3\nonumber\\
w&=4\label{f}
\end{alignat}
\begin{gather}
x=5\\y=6 \label{g}
\end{gather}
\begin{gather*}
a=1\\b=2
\end{gather*}
\begin{align}
x&=2\label{h}\\y&=7\label{i}
\end{align}

See \href{https://example.org/data}{Dataset} and Eq. \eqref{a}.
% 中文：见 \href{https://example.org/data}{数据集} 和式 \eqref{a}。"""
a = {'m.tex':source}
b = {'m.tex':source.replace('y&=7','y&=8')}
rows, keys, meta = manuscript.rows(a, b,'m.tex','test',({},{}),[])
data = dict(version=1,title='Test',before='Old',after='New',translation='ZH',rows=rows)
labels = dict(a='2', b='3', c='A.1', d='4', e='5a', f='5b', g='7', h='8', i='9')
indexes = dict(new=dict(labels=labels),old=dict(labels=dict(labels,a='1',b='2',h='9',i='10')))
print(render.document(data,anchors=keys,info=dict(meta=meta,git=True,sources=b,indexes=indexes,facsimile=True)))
`],{cwd:resolve(__dirname,'../scripts'),encoding:'utf8',maxBuffer:3000000});

(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROME_PATH});
  try {
    const page=await browser.newPage();
    await page.setContent(html);
    for (const view of ['inline','block','old','new']) {
      if(view!=='inline')await page.click('label[for='+view+']');
      for(const lang of ['en','zh']) {
        const blocks=page.locator('.paper.'+lang+' .equation');
        const tags=await blocks.evaluateAll(units=>units.map(unit=>
          [...unit.querySelectorAll('.eq-number')].filter(tag=>tag.getClientRects().length).map(tag=>tag.textContent)));
        const original=view==='old';
        const both=view==='inline'||view==='block';
        // A link shows its label, while a cross-reference follows the selected version.
        const paragraph=page.locator('.paper.'+lang+' .unit').filter({hasText:lang==='en'?'See ':'见 '});
        const text=await paragraph.innerText();
        assert.ok(text.includes(lang==='en'?'Dataset':'数据集'),text);
        assert.ok(!text.includes('example.org'),text);
        assert.equal(await paragraph.locator('.crossref:visible').innerText(),original?'(1)':'(2)');
        assert.deepEqual(tags,[
          original?['(1)','(2)']:['(2)','(3)'], ['(A.1)'], ['(4)'], ['(5a)','(5b)'], ['(7)'], [],
          both?['(9)','(10)','(8)','(9)']:original?['(9)','(10)']:['(8)','(9)']
        ]);
        const perRow=async i=>blocks.nth(i).locator('semantics > mtable > mtr').evaluateAll(rows=>
          rows.map(r=>r.querySelector('.eq-number')?.textContent || ''));
        assert.deepEqual(await perRow(1),['','(A.1)']);
        assert.deepEqual(await perRow(3),['(5a)','','(5b)']);
        assert.deepEqual(await perRow(4),['','(7)']);
      }
    }
    assert.equal(await page.locator('.unsupported-math').count(),0);
    // 模拟原排版文字层。正文里的括号数字、数量不符或顺序不符时不得猜号。
    const withProof=async values=>{
      const marks=values.map(v=>'<span style="left:90%;width:2%">('+v+')</span>').join('');
      const layer='<section data-proof="new"><div class="page-text">'+marks+
        '<span style="left:12%;width:2%">(0)</span></div></section>';
      await page.setContent(html.replace('</main>',layer+'</main>'));
      return page.locator('.en .equation').nth(4).locator('.eq-number').allTextContents();
    };
    const values=['2','3','A.1','4','5a','5b','6','7','8','9'];
    assert.deepEqual(await withProof(values),['(6)','(7)']);
    assert.deepEqual(await withProof(values.slice(1)),['(7)']);
    assert.deepEqual(await withProof(values.toReversed()),['(7)']);
    console.log('逐行编号、共享编号、嵌套、免编号及新旧稿切换通过');
  } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
