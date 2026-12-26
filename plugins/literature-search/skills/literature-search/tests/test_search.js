#!/usr/bin/env node
/**
 * test_search.js - ranking and dedup in scripts/search.js, offline (no network).
 * Exit 0 = all passed, 1 = a failure.
 */
"use strict";
const assert = require("node:assert/strict");
const path = require("node:path");
const S = require(path.join(__dirname, "..", "scripts", "search.js"));

let pass = 0, fail = 0;
function t(name, fn) {
  try { fn(); pass++; } catch (e) { fail++; console.log(`FAIL: ${name}\n    ${e.message.split("\n").join("\n    ")}`); }
}

const rec = (o) => ({ doi: null, arxiv: null, title: null, authors: [], year: null, venue: null,
  citations: 0, abstract: null, oa_url: null, sources: ["S2"], ...o });

const Q = "retrieval augmented generation";

// What S2 bulk returns: unordered, far more rows than asked, highly cited noise first.
const s2bulk = [
  rec({ title: "Deep Residual Learning for Image Recognition", citations: 200000, year: 2016, authors: ["Kaiming He"] }),
  rec({ title: "Adam: A Method for Stochastic Optimization", citations: 150000, year: 2015, authors: ["Diederik Kingma"] }),
  rec({ title: "ImageNet Classification with Deep Convolutional Neural Networks", citations: 120000, year: 2012, authors: ["Alex Krizhevsky"] }),
  rec({ title: "Generation of protein structures", abstract: "retrieval of folds", citations: 90000, year: 2019, authors: ["A. B"] }),
  rec({ title: "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks", citations: 5000, year: 2020,
        authors: ["Patrick Lewis"], abstract: "We explore retrieval augmented generation." }),
  rec({ title: "Active Retrieval Augmented Generation", citations: 600, year: 2023, authors: ["Zhengbao Jiang"] }),
  rec({ title: "Benchmarking Large Language Models in Retrieval-Augmented Generation", citations: 400, year: 2024, authors: ["Jiawei Chen"] }),
];
const openalex = [   // OpenAlex order = its relevance order
  rec({ sources: ["OpenAlex"], title: "Retrieval-Augmented Generation for Large Language Models: A Survey", citations: 1500, year: 2023,
        authors: ["Yunfan Gao"], doi: "10.48550/arxiv.2312.10997" }),
  rec({ sources: ["OpenAlex"], title: "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks", citations: 5200, year: 2020,
        authors: ["Lewis, Patrick"], doi: "10.48550/arxiv.2005.11401" }),
  rec({ sources: ["OpenAlex"], title: "Active Retrieval Augmented Generation", citations: 650, year: 2023, authors: ["Jiang, Zhengbao"] }),
];

function pipeline(limit) {
  const s2 = S.withSourceRank(S.byRelevance(s2bulk, Q).slice(0, limit), "S2");
  const oa = S.withSourceRank(openalex.slice(0, limit), "OpenAlex");
  return S.finalize(S.rank(S.dedup([...s2, ...oa])).slice(0, limit));
}

// ---- relevance --------------------------------------------------------------------------
t("lexical: on-topic title scores above highly cited off-topic", () => {
  assert.ok(S.lexicalScore(s2bulk[4], Q) > S.lexicalScore(s2bulk[0], Q));
  assert.equal(S.lexicalScore(s2bulk[0], Q), 0);
});
t("lexical: hyphenated title still matches every term", () => {
  assert.ok(S.lexicalScore(rec({ title: "Retrieval-Augmented Generation" }), Q) >= 2 / 3);
});
t("byRelevance: bulk rows reordered, noise to the bottom despite citations", () => {
  const top3 = S.byRelevance(s2bulk, Q).slice(0, 3).map((r) => r.title);
  for (const x of top3) assert.match(x, /retrieval/i, `off-topic in top 3: ${x}`);
});

// ---- merged ranking (the reported bug) ---------------------------------------------------
t("both sources, limit 5: the 4 on-topic works fill the top 4; partial match only after them", () => {
  const out = pipeline(5);
  for (const r of out.slice(0, 4)) assert.match(r.title, /retrieval/i, `off-topic in top 4: ${r.title}`);
  assert.ok(!out.some((r) => /Residual|Adam|ImageNet/.test(r.title)), "highly cited off-topic paper in top 5");
});
t("a work both sources rank high comes first", () => {
  const out = pipeline(5);
  assert.equal(out[0].title, "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks");
  assert.deepEqual(out[0].sources.sort(), ["OpenAlex", "S2"]);
});
t("bulk result cut to the limit before merging", () => {
  const out = pipeline(3);
  assert.equal(out.length, 3);
  assert.ok(!out.some((r) => /Residual|Adam|ImageNet/.test(r.title)));
});
t("finalize strips internal fields", () => {
  assert.ok(pipeline(5).every((r) => !("_rank" in r)));
});

// ---- dedup ------------------------------------------------------------------------------
t("dedup: no DOI on either side, same title, 'Last, First' vs 'First Last'", () => {
  const out = S.dedup([s2bulk[5], openalex[2]]);
  assert.equal(out.length, 1);
  assert.equal(out[0].citations, 650);
});
t("dedup: DOI on one side only still merges by title", () => {
  const out = S.dedup([s2bulk[4], openalex[1]]);
  assert.equal(out.length, 1);
  assert.equal(out[0].doi, "10.48550/arxiv.2005.11401");
});
t("dedup: preprint and published one year apart merge", () => {
  const a = rec({ title: "A Long Enough Title About Sparse Retrieval Models", year: 2021, authors: ["X Y"] });
  const b = rec({ title: "A long enough title about sparse retrieval models.", year: 2022, authors: ["Y, X"], sources: ["OpenAlex"] });
  assert.equal(S.dedup([a, b]).length, 1);
});
t("dedup: same short title, different first authors stay apart", () => {
  const a = rec({ title: "Introduction", year: 2020, authors: ["Ann Smith"] });
  const b = rec({ title: "Introduction", year: 2020, authors: ["Bob Jones"], sources: ["OpenAlex"] });
  assert.equal(S.dedup([a, b]).length, 2);
});
t("dedup: same title, years far apart stay apart", () => {
  const a = rec({ title: "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks", year: 2020, authors: ["P Lewis"] });
  const b = rec({ title: "Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks", year: 2025, authors: ["P Lewis"] });
  assert.equal(S.dedup([a, b]).length, 2);
});
t("dedup: two different DOIs never merge, even with the same title", () => {
  const a = rec({ title: "Same Title Used Twice In Two Venues Here", doi: "10.1/a", authors: ["A B"] });
  const b = rec({ title: "Same Title Used Twice In Two Venues Here", doi: "10.1/b", authors: ["A B"] });
  assert.equal(S.dedup([a, b]).length, 2);
});
t("dedup: Japanese titles normalized (full-width, punctuation)", () => {
  const a = rec({ title: "検索拡張生成の評価：ＲＡＧ", year: 2024, authors: ["山田 太郎"] });
  const b = rec({ title: "検索拡張生成の評価 RAG", year: 2024, authors: ["山田 太郎"], sources: ["OpenAlex"] });
  assert.equal(S.dedup([a, b]).length, 1);
});

console.log(`passed ${pass}, failed ${fail}`);
process.exit(fail ? 1 : 0);
