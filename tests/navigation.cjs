// 可选浏览器回归测试。安装 Playwright 和 Chromium 后运行 node tests/navigation.cjs。
const assert = require('node:assert/strict');
const {pathToFileURL} = require('node:url');
const {resolve} = require('node:path');
const {chromium} = require('playwright');

(async () => {
  const browser = await chromium.launch({executablePath:process.env.CHROME_PATH});
  try {
    const page = await browser.newPage({viewport:{width:1340,height:1020}});
    page.setDefaultTimeout(4000);
    await page.goto(pathToFileURL(resolve(__dirname, '../examples/review.html')).href);
    const arrow = async (id, expected) => {
      await page.click('#'+id);
      const marked = await page.locator('.paper.en .current:visible').allTextContents();
      assert.ok(marked.some(s => s.trim() === expected), id+' → '+expected+'，实际为 '+marked);
    };
    const point = async (selector, phrase, drag=false, dy=0) => {
      const [x,y,w] = await page.locator(selector).evaluate((el,phrase) => {
        el.scrollIntoView({block:'center'});
        const walker = document.createTreeWalker(el,NodeFilter.SHOW_TEXT);
        while (walker.nextNode()) {
          const text=walker.currentNode, at=text.data.indexOf(phrase);
          if (at<0) continue;
          const r=new Range();
          r.setStart(text,at); r.setEnd(text,at+phrase.length);
          const box=r.getClientRects()[0];
          return [box.left+1,box.top+box.height/2,box.width-2];
        }
        throw Error(phrase);
      },phrase);
      if (!drag) return page.mouse.click(x+w/2,y+dy);
      await page.mouse.move(x+w,y);
      await page.mouse.down();
      await page.mouse.move(x,y,{steps:5});
      await page.mouse.up();
      assert.ok(await page.evaluate(()=>getSelection().toString().trim().length>0));
    };

    // 同一句的两处修改，中英文顺序相反。
    const en='.en [data-key="7"] ', zh='.zh [data-key="7"] ';
    await point(en+'.inline','every');
    await arrow('next','15');
    await arrow('next','2.1');
    await point(en+'.inline','every',false,-11);
    await arrow('next','15');
    await point(en+'.inline','every',true);
    await arrow('prev','shaded');
    await point(zh+'.inline','分钟');
    await arrow('prev','15');
    await point(zh+'.inline','分钟',true);
    await arrow('next','shaded');
    // 选中整处替换后，跳过其另一半和另一栏的配对内容。
    await point(en+'.inline ins:last-of-type','15',true);
    await arrow('prev','shaded');
    await point(en+'.inline ins:last-of-type','15',true);
    await arrow('next','2.1');
    await page.click('label[for=block]');
    await point(en+'.after','every');
    await arrow('prev','shaded');
    await point(en+'.after','every',true);
    await arrow('next','15');
    await page.click('label[for=english]');
    await point('.en [data-key="8"]','before');
    await arrow('prev','15');
    await point('.en [data-key="8"]','before',true);
    await arrow('next','2.1');
    // 直接点修订仍能批准。筛选后，从同一位置出发应略过已批准的改动。
    await page.click('label[for=inline]');
    await page.click(en+'.inline ins:last-of-type');
    await page.click('#approve');
    await page.click('#only');
    await point(en+'.inline','every');
    await arrow('next','2.1');
    console.log('双语、单语、行内、分块、反向划选、连续跳转和批准筛选通过');

    // 未提供译文的无编号标题也能在右栏定位，同处修订只计一次。
    const sample = require('node:child_process').execFileSync(process.env.PYTHON || 'python3',
      ['-c', String.raw`
import manuscript, render
old = {'a.tex': r"""\title{Trial}
\section*{Methods}
\paragraph*{Early reading}
Untranslated prose.
\subparagraph{Calibration}
% 中文：校准"""}
new = {'a.tex': old['a.tex'].replace('Early','Late')}
rows, keys, meta = manuscript.rows(old, new, 'a.tex', 'test', ({}, {}), [])
data = dict(version=1, title='Trial', before='Old', after='New', translation='ZH', rows=rows)
print(render.document(data, anchors=keys, info=dict(meta=meta)))
`], {cwd:resolve(__dirname, '../scripts'),encoding:'utf8'});
    const check = await browser.newPage();
    await check.setContent(sample);
    assert.deepEqual(await check.locator('.zh :is(h1,h2,h3)[lang=en]').allInnerTexts(),
                     await check.locator('.en :is(h1,h2,h3):not(:last-child)').allInnerTexts());
    assert.equal(await check.locator('.zh h3').last().innerText(),'校准');
    assert.equal(await check.locator('.zh p').innerText(),'');
    assert.equal(await check.locator('#edits').innerText(),'待审 1');
    await check.click('.zh .inline ins');
    await check.click('#approve');
    assert.equal(await check.locator('#edits').innerText(),'待审 0');
    console.log('无编号标题、已有译文和双语共享批准通过');
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1});
