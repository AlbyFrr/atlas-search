# Search algorithms

This document describes the analysis pipeline, the inverted index format, query parsing, the four
ranking modes and the measured benchmark results.

## 1. Text analysis (`backend/app/indexing/tokenizer.py`)

The same analyzer runs at index time and at query time, so a query term always matches the way it
was stored.

1. **Unicode normalization**: NFKC, then `casefold()` (not just `lower()`).
2. **Tokenization**: a token is a run of Unicode letters or digits; underscores, hyphens, dots and
   other punctuation split tokens (`state-of-the-art` → `state`, `of`, `the`, `art`).
3. **Stopword removal**: a fixed English stopword list (about 130 words). Removed tokens are not
   indexed, but they **keep their position slot**: `"index of terms"` is stored as `index` at
   position 0 and `terms` at position 2.
4. **Truncation**: terms are capped at 60 characters.

No stemming or lemmatization is applied. `running` and `run` are different terms. This keeps the
analyzer transparent and the explanations easy to check, at the cost of some recall.

Fields are analyzed separately. Each posting stores `tf_title`, `tf_description`, `tf_body` (raw
counts in the field) and token positions per field (`{"title": [...], "description": [...], "body": [...]}`).

## 2. Inverted index

**Storage** (source of truth, SQL): `postings(term, document_id, tf_title, tf_description, tf_body, weighted_tf, positions)` with a unique index on `(term, document_id)`, and `indexed_terms(term, df, collection_tf)`.

**Query-time snapshot** (`InMemoryIndex`): loaded from the database into memory:

- `postings: term → [PostingEntry(doc_id, tf_title, tf_description, tf_body, positions)]`
- `doc_lengths: doc_id → weighted length`
- `total_length`, so `avgdl = total_length / doc_count`

A query reads only the posting lists of its own terms (`term_doc_maps`). It never scans all
documents. Candidate selection is set intersection (AND mode) or set union (OR mode) over those
posting lists.

**Field weighting**: `title_boost = 2.5`, `description_boost = 1.5` by default.

```
weighted_tf(term, doc) = 2.5 * tf_title + 1.5 * tf_description + tf_body
doc_length(doc)        = 2.5 * len_title + 1.5 * len_description + len_body
```

The same weights apply to lengths, so a long title makes a document "longer", not just
"richer in matches". Values come from `ATLAS_TITLE_BOOST`, `ATLAS_DESCRIPTION_BOOST`.

**Versioning**: every write to the index bumps `app_settings.index_version` in the same
transaction. The in-memory snapshot records the version it was loaded at; the service reloads it
when the database version differs.

## 3. Query parsing (`backend/app/search/query.py`)

| Syntax | Meaning |
| --- | --- |
| `word` | A search term; in AND mode all terms are required, in OR mode any one term is enough. |
| `"two words"` | Phrase: terms must appear at consecutive positions in the same field (title, description or body). Stopwords inside the phrase keep their slots. |
| `-word` / `-"two words"` | Exclude documents containing the term / the phrase. |
| `OR` (upper case) | Switch the query to OR mode. `AND` is accepted and means the default. |
| `+word` | Explicitly required (same as a plain word). |

- Limits: 256 characters, 16 unique terms. Longer queries get HTTP 400.
- An odd number of `"` gives HTTP 400 ("Unbalanced quotes in query.").
- Words that are only stopwords are dropped; if nothing searchable remains the API returns an
  empty result list with `warning: "no_searchable_terms"`. A blank query returns
  `warning: "empty_query"`.
- `mode=or` and `mode=and` are request parameters; an `OR` keyword inside the query switches that
  query to OR even if the parameter said `and`.
- A phrase adds its terms to the term list (so documents that contain all phrase terms are
  candidates), then the phrase check removes documents where the terms are not in order. A
  trailing `OR` with nothing after it is ignored.

## 4. Ranking functions

Notation: `N` = indexed documents, `df(t)` = documents containing `t`, `wtf` = weighted term
frequency, `dl` = weighted document length, `avgdl` = mean weighted length. Scores are summed over
the query terms and documents are sorted by score (ties by document id).

### 4.1 Okapi BM25 (`bm25`, default)

```
IDF(t)   = ln(1 + (N - df(t) + 0.5) / (df(t) + 0.5))          (always > 0)
score(t) = IDF(t) * wtf * (k1 + 1) / (wtf + k1 * (1 - b + b * dl / avgdl))
```

- `k1 = 1.5` (`ATLAS_BM25_K1`): term-frequency saturation. The 1st occurrence adds the most, the
  10th adds little.
- `b = 0.75` (`ATLAS_BM25_B`): length normalization. `b = 0` ignores length, `b = 1` fully
  normalizes.
- Terms that occur in more than half the documents still get a small positive IDF because of the
  `+1` inside the logarithm (Lucene-style variant), so they are never silently dropped.
- The `+1` and `(1 - b + ...)` is the standard non-vector-space BM25; `score` is not bounded.

### 4.2 TF-IDF (`tfidf`, baseline)

```
IDF(t)   = ln((N + 1) / (df(t) + 1)) + 1
score(t) = (1 + ln(wtf)) * IDF(t)
score(d) = (Σ_t score(t)) / sqrt(dl)
```

Sublinear term frequency and cosine-style `sqrt(dl)` normalization, using the same field weights.
It is kept as a comparison baseline; it has no saturation parameter and behaves worse on long
documents with repeated terms in typical collections.

### 4.3 Phrase bonus

When the query contains `"phrases"` and a document passes the phrase filter, its score gets:

```
bonus += 0.5 * Σ IDF(t) for unique terms t in the phrase   (× 1.5 if the phrase is in the title)
```

A document that matches the phrase therefore ranks above a document that merely contains all the
words scattered. The bonus is the same for BM25 and TF-IDF and is reported separately in
`explanation.phrase_bonus` with `explanation.matched_phrases`.

### 4.4 Semantic (`semantic`)

- **Backend** (`ATLAS_SEMANTIC_ENABLED`, `ATLAS_SEMANTIC_MODEL`): when `sentence-transformers` is
  installed and the model loads, documents and queries are embedded with the local
  `sentence-transformers/all-MiniLM-L6-v2` model (384-dimensional, L2-normalized). The backend is
  labelled `sentence-transformers:sentence-transformers/all-MiniLM-L6-v2` with `neural: true`.
- **Fallback** when the package/model is missing or disabled: `hashing-lexical-fallback`, a
  512-dimensional signed hashed bag of words and word bigrams (`neural: false`). It is lexical,
  **not** neural, and is always labelled as the fallback in the API response and the UI.
- Each document's embedding text is `"{title}. {description}. {domain}. {content}"` truncated to
  4,000 characters. Document vectors are cached per index version in memory.
- Query and all document vectors are L2-normalized, so cosine similarity is a dot product. A query
  scores **every** indexed document by a linear scan (no approximate nearest-neighbour index),
  and the top results are returned by cosine.
- Semantic mode does not apply the AND/OR term requirement: documents without the query words
  can still match, which is the point.

The response reports `semantic_backend` and each result's `explanation.semantic_score`.

### 4.5 Hybrid (`hybrid`)

```
combined(d) = (1 - α) * score_keyword(d) / max_keyword + α * max(cosine(d), 0)
```

- `score_keyword` is BM25 (phrase bonus included); `max_keyword` is the best keyword score for
  this query, normalizing keyword scores to [0, 1].
- `α = ATLAS_SEMANTIC_HYBRID_ALPHA`, default 0.5. `α = 0` is pure keyword, `α = 1` is pure
  semantic.
- The candidate set is the union of keyword candidates and all documents with positive cosine.
  Negative cosines are clamped to 0, and documents with combined score 0 are dropped.
- Explanations keep the keyword term breakdown and add `semantic_score`.

## 5. Snippets, highlighting and explanations

- **Snippets** are plain text from the body (not HTML). The engine finds the 240-character window
  (`ATLAS_SNIPPET_LENGTH`) with the highest density of distinct query terms, prefers sentence
  boundaries, and adds ellipses. No HTML is generated on the server; the frontend highlights on
  the client with plain React text nodes inside `<mark>`, so stored or queried text can never
  inject HTML.
- **Highlight terms** are the query terms and the terms of accepted phrases.
- **Explanations** (`explanation` on each result): algorithm, parameters (`k1`, `b`, boosts),
  phrase bonus and matched phrases, semantic score and backend, and per term: `df`, `idf`,
  `tf_title`, `tf_description`, `tf_body`, `weighted_tf`, `contribution`. The sum of
  `contribution` plus `phrase_bonus` is the keyword score (or the pure semantic score is the
  cosine).

## 6. Pagination

`page` is 1-based (1..1000), `page_size` 1..50 (default `ATLAS_DEFAULT_PAGE_SIZE` = 10). The
engine scores all candidates, sorts them, then slices the requested page; `total_results`,
`total_pages`, `has_previous`, `has_next` are returned in `pagination`.

## 7. Benchmark results

Dataset: 28 hand-written documents, 20 natural-language queries, partial hand judgments. Run on
Windows 11, 12 logical CPUs, Python 3.15.3, CPU-only PyTorch, local `all-MiniLM-L6-v2`.
Full commands and commentary are in the README; raw JSON is in `benchmarks/results/` (git-ignored).

**OR mode (default for natural language):**

| Mode | P@5 | P@10 | R@10 | MRR | Hits@10 | Avg ms | p50 ms | p95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| bm25 | 0.250 | 0.125 | 0.950 | 0.975 | 20/20 | 0.032 | 0.028 | 0.067 |
| tfidf | 0.250 | 0.125 | 0.950 | 0.975 | 20/20 | 0.042 | 0.032 | 0.094 |
| hybrid | 0.260 | 0.135 | 1.000 | 1.000 | 20/20 | 7.168 | 7.120 | 7.915 |
| semantic | 0.270 | 0.135 | 1.000 | 1.000 | 20/20 | 7.123 | 6.960 | 8.160 |

**AND mode (bm25/tfidf only):** P@5 0.130, P@10 0.065, R@10 0.575, MRR 0.650, 13/20 hits@10,
avg 0.017 ms.

**Indexing:** 28 documents in 0.150 s = 187.1 docs/s (second run 231.4 docs/s), 1,062 postings,
804 terms.

### Interpretation

- `P@k` divides by `k`, but most queries have only 1–2 judged relevant documents, so precision is
  low by arithmetic. MRR and Recall@10 are the informative metrics here.
- BM25 and TF-IDF tie on this data (the corpus is tiny and each query targets one topic).
- Semantic and hybrid retrieve the two paraphrased queries (q19 "keep plants alive on a balcony",
  q20 "protect user accounts from guessing") that keyword search misses, lifting Recall@10 to
  1.000 and MRR to 1.000, at roughly 200× the keyword latency — almost all of it is encoding the
  query with the neural model.
- This is a sanity benchmark on a small hand-made corpus. It does not prove performance on the
  open web.

### Metric definitions

- **P@k**: (relevant documents in the top k) / k.
- **R@10**: (relevant documents in the top 10) / (all judged relevant documents for the query).
- **MRR**: mean over queries of 1 / rank of the first relevant result (0 if none in top 10).
- **Hits@10**: queries with at least one relevant result in the top 10.
- **Latency**: wall time around query parsing, candidate selection and ranking for one query
  (top 10); one warm-up round, then the median of 3 rounds per query; avg/p50/p95 over queries.
  The semantic model's document vectors are computed before the timed part and cached.
