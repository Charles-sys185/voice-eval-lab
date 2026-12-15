# Paired evaluation protocol

Voice Eval Lab compares two TTS systems on matched utterances. It accepts transcripts and speaker vectors from external inference jobs, generates offline listening packets from local WAV files, and reports paired changes by slice. The included fixtures use authored transcripts and synthetic vectors.

### Reproducible evaluation

Run from the repository root with Python 3.11 or 3.12.

~~~bash
python -m voice_eval score examples/pairs.json --out build/replay
python -m voice_eval check examples/metrics.json build/replay/metrics.json
~~~

For separate inference exports, follow the [four-file example](../examples/import). Place protocol.json, items.jsonl, base.jsonl and trial.jsonl in a fresh directory and run `python -m voice_eval.assemble DIRECTORY`. The join preserves item order and rejects duplicate, missing or extra IDs. Record a failed generation explicitly instead of removing the row.

The scorer writes an interactive index.html, per-item and per-slice metrics.json and a review.json template. Save analyst annotations separately before rescoring. Within the HTML report, expand a text to inspect raw transcripts and normalized edit counts.

### Input contract

* UTF-8 JSON. schema 1, mode import for your own data. base_id and trial_id identify distinct frozen systems. Freeze asr_version, speaker_version and normalization (conservative-v1). Keep inference parameters, run seed, decoding runtime and text policy in extra top-level metadata. Check they match upstream. The software validates declared identities, not the truth of metadata.
* One pair per independent text. Use an opaque id, scene and slice. Separate original, spoken (actual model input) and reference (expected written form for scoring). Keep condition_id and eval_ref_id distinct in meaning. Each system must repeat both IDs and spoken exactly. Use content-addressed reference IDs where available.
* Supply speaker_ref and each embedding from the same speaker encoder. The entire batch must use a common vector dimension. Reuse exactly the same reference vector for each occurrence of an eval_ref_id. Cosine is the normalized inner product. Zero and non-finite vectors are rejected. Set embedding to null when unavailable. Populate asr with the verbatim transcript. Empty string counts as all deletions. Null means unmeasured. Use the version marker not-measured only when that model has no observations. For generation failures use status failed with a nonempty text reason. Include the attempted input even on failure.
* Optional wav is a relative mono PCM16 file under the manifest folder, with lowercase sha256. Required for listening. Reject missing, truncated or hash-mismatched files. Remove identifying metadata upstream. Never distribute the private mapping or a packet that contains unlicensed speech.
* Use a separate output directory per run. The score command overwrites report files in the named output. check compares bytes of metrics files with the **same input bytes**. Preserve LF and Python environment for stable reproduction.

### Statistics

1. NFKC, case fold, trim whitespace and a small set of punctuation. Preserve decimal points, negatives, numerals and homophones. For Chinese character error rate use total S+D+I divided by total reference characters; ordinary edit distance with diagonal tie priority. Other languages may require word-level scoring outside this demo.
2. Per metric, keep the intersection of valid base and trial observations. Store success and coverage separately. Mean trial minus base cosine over paired texts. Seed 17, 2,000 paired resamples with replacement, percentile endpoints. Fewer than two pairs gives no interval. Tiny fixtures test signs only. Repeated voices and repeated prompts require clustered inference before population claims.
3. A/B rates include wins, losses and ties per pair and dimension. Each covered pair receives equal weight. NA votes are excluded. The report includes valid vote counts and sample coverage. Numeric mode averages reviewers within item and then items within system. Keep the protocols separate. The offline packets randomize display order and omit system labels, but do not authenticate reviewers or remove identifying audio metadata.

### Listening packets

Each numeric dimension reports per-system means and a separate `paired` block. The latter computes both means and the average trial-minus-base difference on the intersection of items with valid votes. An empty intersection produces null means and a null delta. Pairing is by item, without requiring identical sets of reviewers on both sides.

With both WAV files available for every pair, run `python -m voice_eval listen pairs.json --mode ab --judge r01 --out build/r01`. Use a fresh anonymous reviewer code and directory per assignment. Distribute only listen.html, which contains the audio. Store the returned votes.json alongside key.private.json and run `python -m voice_eval tally build/r01 --out build/preference.json`. Supply additional reviewer directories before the output flag to aggregate multiple submissions from the same manifest and mode.

### Review and regression

Copy `review.json` before editing. Preserve every flagged ID, its original hints and the manifest digest. Additional unflagged controls may be included with empty hints. Each decision requires an anonymous owner and evidence. Use `tts` for confirmed synthesis issues, `asr` for transcription errors, `reference` for scoring targets, `pipeline` for processing faults, `clear` for dismissed alerts and `uncertain` for inconclusive evidence. Leave unreviewed decisions null.

```bash
python -m voice_eval review examples/pairs.json examples/reviewed.json --out build/triage
```

The synthetic example exports one regression item (t04). `summary.json` includes all decisions and their provenance. Only confirmed TTS issues enter `items.jsonl`, each requiring a human-readable acceptance criterion. This file can be passed to the next inference job. It is absent if there are no confirmed TTS issues. Every run needs a fresh output directory.

With `--rerun new/pairs.json`, retain the original manifest as the first argument. Keep the same mode, baseline, scoring protocol and regression inputs. Change the candidate ID. Supply a `retest` object on each rechecked TTS item with the new `manifest_sha256`, a `result` (`passed`, `failed`, `inconclusive`) and `evidence`. Even when all metric flags disappear, cases without a human verdict remain pending. See [review guidance](review.md) and [round-trip tests](../tests/test_review.py).

### Sources and scope

[ITU-T P.808](https://www.itu.int/rec/T-REC-P.808-202106-I/en) motivates listening conditions and rater quality controls. These offline packets do not establish compliance. [Seed-TTS Eval](https://github.com/BytedanceSpeech/seed-tts-eval) and [Qwen3-TTS](https://arxiv.org/abs/2601.15621) illustrate the need to record ASR and speaker protocols. Scores across different encoders are not directly comparable. Dialogue turn-taking requires separate evaluation such as [Full-Duplex-Bench](https://arxiv.org/abs/2503.04721).
