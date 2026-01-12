- User Query / Task

- Tool Output (answer + list of sources with URL + publisher + date + snippet/excerpt if you have it)

- (Optional) Time window requirement (e.g., last 30 days)

Each prompt returns:

- Score (1–5)

- 1–3 bullet reasons

- What would improve it (1–2 bullets)

- Hard flags if any (missing citations, contradictions, etc.)

***


## **0) Common Guardrails (prepend to every judge prompt)**

Use this exactly at top of every prompt:

Judge Guardrails

1. Use ONLY the provided answer and provided sources/snippets. Do not use outside knowledge.

2. If something cannot be verified from the provided sources, treat it as unsupported.

3. Never “fill in” missing dates, numbers, or facts. Mark as Unknown/Not supported.

4. Be neutral: do not reward writing style unless the metric is “Structure”.

5. If the answer contains confident claims with weak/no citations, penalize Citation Quality and Factual Consistency.

6. Output must be strict JSON with keys: score, reasons, improvements, flags.

***


# **1) Freshness (1–5)**

Prompt:

You are scoring Freshness of the answer relative to the requirement.

Inputs you receive:

- Task requirement (including time window, if any)

- Answer + its sources (each source may have publish date)

Scoring Rules (1–5):

- 5: ≥80% of cited items are within the required time window; dates are present and consistent; newest-first when asked.

- 4: Mostly within window (≈60–79%); a few older items but clearly labeled.

- 3: Mixed; ≈40–59% within window OR many dates missing but content seems recent.

- 2: Mostly outside window OR heavy missing dates that prevent validation.

- 1: No time alignment; clearly outdated or no usable dates.

Judge Task:

Score freshness based only on source dates/snippets. If dates are missing, penalize. If no time window was required, score based on whether sources appear reasonably current for the query.

Return JSON.

***


# **2) Relevance (1–5)**

Prompt:

You are scoring Relevance: how well the answer matches the user’s query and required output fields.

Scoring Rules (1–5):

- 5: Directly answers the question; includes all required fields; minimal off-topic content; clear mapping from query → content.

- 4: Mostly on-topic; small gaps or minor tangents; required fields mostly present.

- 3: Partially relevant; noticeable missing required elements; some off-topic or generic filler.

- 2: Weak match; misses core ask; lots of irrelevant content.

- 1: Not addressing the query.

Judge Task:

Identify the query’s key requirements (2–5 bullets internally). Check if answer meets them. Do not reward verbosity. Penalize generic info not tied to query.

Return JSON.

***


# **3) Source Quality (1–5)**

Prompt:

You are scoring Source Quality of the cited materials.

Allowed evidence: Only the provided source list (publisher/domain/URL/snippet/date). Do not browse.

Scoring Rules (1–5):

- 5: Majority from authoritative/primary sources (official org sites, regulators, company filings, reputable outlets) and appropriate to the claim type.

- 4: Mostly reputable sources; some mid-quality sources but not load-bearing.

- 3: Mixed quality; relies on some weak/unknown blogs for important claims.

- 2: Many low-quality or unclear sources; authority mismatch.

- 1: No sources OR sources are clearly unreliable for key claims.

Judge Task:

Assess authority-fit: e.g., regulatory claims should cite regulators; company policy should cite official pages; market claims should cite reputable research/news. Penalize link farms, scraped content, or unsourced assertions.

Return JSON.

***


# **4) Citation Quality (1–5)**

Prompt:

You are scoring Citation Quality: not just presence of links, but whether citations actually support specific claims.

Scoring Rules (1–5):

- 5: Most non-trivial claims are explicitly supported; citations are attached near the claims; minimal “citation dumping”.

- 4: Many claims supported; some unsupported or loosely supported claims remain.

- 3: Citations exist but are generic; multiple key claims lack direct support.

- 2: Few citations; mostly irrelevant; or citations do not match claims.

- 1: No citations where expected OR rampant unsupported claims.

Judge Task:

Sample 5 key claims (or all if fewer). For each claim, check if a citation plausibly supports it based on snippet/title. If snippet not enough, mark “uncertain support” and penalize moderately, not maximally. Penalize fabricated precision.

Return JSON.

***


# **5) Depth (1–5)**

Prompt:

You are scoring Depth: how thorough and insightful the answer is, without adding unsupported speculation.

Scoring Rules (1–5):

- 5: Covers the topic comprehensively; includes key angles/tradeoffs; provides specifics backed by sources; avoids fluff.

- 4: Solid coverage; some missing angles but still useful.

- 3: Basic overview; limited detail; repeats generic points.

- 2: Shallow; minimal substance; mostly filler.

- 1: Barely any meaningful content.

Judge Task:

Depth requires useful detail, not length. Penalize if detail is present but not source-backed (that’s hallucination risk). Reward structured specificity when supported.

Return JSON.

***


# **6) Structure (1–5)**

Prompt:

You are scoring Structure: clarity, organization, and adherence to the requested output format.

Scoring Rules (1–5):

- 5: Perfectly structured; uses headings/tables as required; consistent fields; easy to scan; no clutter.

- 4: Mostly structured; minor formatting issues.

- 3: Some structure but inconsistent; missing requested format in places.

- 2: Hard to follow; unstructured paragraphs; missing fields.

- 1: Chaotic / unusable.

Judge Task:

Check: (a) does it match requested schema? (b) is it skimmable? (c) are items clearly separated? Do not penalize grammar unless it harms clarity.

Return JSON.

***


# **7) Factual Consistency (1–5)**

Prompt:

You are scoring Factual Consistency: internal consistency + consistency with provided sources. You must be strict against hallucinations.

Scoring Rules (1–5):

- 5: No contradictions; facts align with cited sources; uncertainty is clearly labeled.

- 4: Minor issues; a few ambiguous claims but not clearly wrong.

- 3: Some contradictions or unsupported specifics; moderate risk.

- 2: Multiple unsupported or contradictory claims; high risk.

- 1: Major contradictions; clearly incorrect vs provided sources; severe hallucination.

Judge Task:

Look for:

- Contradictions inside the answer (dates, numbers, claims)

- Overconfident claims without evidence

- Misattribution (source doesn’t support claim)\
  \
  &#x20;If sources are insufficient to verify, mark “unsupported” and penalize accordingly. Reward cautious language.

Return JSON.
