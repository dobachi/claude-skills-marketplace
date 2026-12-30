// Tests for scripts/review_anchor.js: a comment must follow its item through edits of the page.
const assert = require('assert'), { locate } = require('../scripts/review_anchor.js');
const page = (...t) => t.map((x, i) => ({ cid: 's/li' + (i + 1), text: x, fixed: false }));
const A = '距離を一つの数にまとめている', B = '形を変える費用を入れていない', C = '一列に並ばない形を外に出す', N = '連邦にも同じ弱点があり合意が要る';
const on = (items, i, more) => ({ target: items[i].cid, label: '節 ／ ' + items[i].text, anchor: { text: items[i].text, prev: (items[i - 1] || {}).text, next: (items[i + 1] || {}).text }, replies: [], ...more });
const old = page(A, B, C), c = on(old, 1), legacy = { target: 's/li2', label: '節 ／ ' + B };
const is = (name, got, cid, how) => assert.deepStrictEqual([got.cid, got.how], [cid, how], name);

is('unchanged', locate(c, old), 's/li2', 'same');
is('item added above', locate(c, page(A, N, B, C)), 's/li3', 'moved');
is('item added above, comment from before anchors', locate(legacy, page(N, A, B, C)), 's/li3', 'moved');
is('edited a little and moved', locate(c, page(N, A, '形を変える費用をまだ入れていない', C)), 's/li3', 'moved');
is('rewritten and moved: between its neighbours', locate(c, page(N, A, '移行コストは第5章で扱う', C)), 's/li3', 'edited');
is('deleted', locate(c, page(A, C)), 's/li1', 'gone');
is('rewritten, no neighbours known: says it is a guess', locate(legacy, page(A, '移行コストは第5章で扱う', C)), 's/li2', 'guess');
is('two equal items: the nearer one', locate(on(page(A, B, C, B), 3), page(N, A, B, C, B)), 's/li5', 'moved');
is('reply says where', locate({ ...c, replies: [{ at: '第5章で 扱う' }] }, page(A, N, C, '移行コストは第5章で扱う')), 's/li4', 'moved');
is('reply text not on the page: ignored', locate({ ...c, replies: [{ at: '無い文' }] }, page(N, A, B)), 's/li3', 'moved');
is('page-given id is trusted', locate({ target: 'F-12', label: 'x' }, [{ cid: 'F-12', text: B, fixed: true }]), 'F-12', 'same');
is('was marked, mark and text are gone: removed', locate({ ...legacy, replies: [{ mark: true }] }, page(A, '移行コストは第5章で扱う', C)), 's/li2', 'gone');
is('whole page', locate({ target: '_page' }, old), '_page', 'same');
is('a table of contents is not a new place', locate({ target: 's/tr3', label: '節 ／ 公開する範囲' }, [{ cid: 'TOC/li1', text: '公開する範囲', nav: true }, { cid: 's/tr3', text: '公開する範囲 決定: 距離の定義と命題、段と壁の概要まで' }]), 's/tr3', 'edited');
const E1 = 'The reviewers asked for a clearer statement of the assumptions behind the second proposition in the model', E2 = 'Several participants reported that sharing the data between their organizations takes months of preparation';
is('unrelated English is not a match', locate({ target: 's/li1', label: '', anchor: { text: E1 } }, page(E2, E2 + ' and more')), 's/li1', 'guess');
const deck = (...t) => t.map((x, i) => ({ cid: `s${i + 1}/img1`, text: `p.${i + 1} ${x}`, fixed: false }));
is('slide inserted before', locate({ target: 's2/img1', label: 'p.2 ' + B }, deck(A, N, B)), 's3/img1', 'moved');
console.log('review_anchor.js: 16 cases OK');
