# Paired evaluation protocol

Voice Eval Lab is a local, dependency-free speech QA workflow. Run the README demo to reproduce the fixture report. Copy [the manifest](../examples/pairs.json) into a new directory to evaluate your own system. Avoid using the example metrics as measurements.

### Input contract

* UTF-8 JSON. schema 1, mode import for your own data. base_id and trial_id identify distinct frozen systems. Freeze asr_version, speaker_version and normalization (conservative-v1). Keep inference parameters, run seed, decoding runtime and text policy in extra top-level metadata. Check they match upstream. The software validates declared identities, not the truth of metadata.
* One pair per independent text. Use an opaque id, scene and slice. Separate original, spoken (actual model input) and reference (expected written form for scoring). Keep condition_id and eval_ref_id distinct in meaning. Each system must repeat both IDs and spoken exactly. Use content-addressed reference IDs where available.
* Supply speaker_ref and each embedding from the same speaker encoder. Cosine is the normalized inner product. Zero and non-finite vectors are rejected. Set embedding to null when unavailable. Populate asr with the verbatim transcript. Empty string counts as all deletions. Null means unmeasured. For generation failures use status failed with reason. Include the attempted input even on failure.
* Optional wav is a relative mono PCM16 file under the manifest folder, with lowercase sha256. Required for listening. Reject missing, truncated or hash-mismatched files. Remove identifying metadata upstream. Never distribute the private mapping or a packet that contains unlicensed speech.
* Use a separate output directory per run. The score command overwrites report files in the named output. check compares bytes of metrics files with the **same input bytes**. Preserve LF and Python environment for stable reproduction.

### Statistics

1. NFKC, case fold, trim whitespace and a small set of punctuation. Preserve decimal points, negatives, numerals and homophones. For Chinese character error rate use total S+D+I divided by total reference characters; ordinary edit distance with diagonal tie priority. Other languages may require word-level scoring outside this demo.
2. Per metric, keep the intersection of valid base and trial observations. Store success and coverage separately. Mean trial minus base cosine over paired texts. Seed 17, 2,000 paired resamples with replacement, percentile endpoints. Fewer than two pairs gives no interval. Tiny fixtures test signs only. Repeated voices and repeated prompts require clustered inference before population claims.
3. A/B results use wins, losses and ties as denominators per pair per dimension. NA excluded and counts reported. Numeric mode averages reviewers within item and then items. No composite score or conversion between protocols. The simple offline packets prevent accidental unblinding, not adversarial manipulation. For production add authenticated assignment, random checks and review of disagreements.

### Sources and scope

[ITU-T P.808](https://www.itu.int/rec/T-REC-P.808-202106-I/en) motivates listening conditions and rater quality controls. These offline packets do not establish compliance. [Seed-TTS Eval](https://github.com/BytedanceSpeech/seed-tts-eval) and [Qwen3-TTS](https://arxiv.org/abs/2601.15621) illustrate the need to record ASR and speaker protocols. Scores across different encoders are not directly comparable. Dialogue turn-taking requires separate evaluation such as [Full-Duplex-Bench](https://arxiv.org/abs/2503.04721).
