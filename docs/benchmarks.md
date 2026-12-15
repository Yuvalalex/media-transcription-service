# Accuracy and speed benchmark (FLEURS)

Raw results: [docs/benchmarks/fleurs.json](benchmarks/fleurs.json) (meta, one run per language and model, every clip with reference, hypothesis, normalized text, WER and timing).

## How to read these numbers

> - **WER (word error rate):** the share of words that are wrong compared with a human-written text. It counts words that were replaced, missed or added. Example: the reference has 100 words and the model gets 5 of them wrong, so WER is 5%. Lower is better. It can pass 100% when the model adds many extra words.
> - **CER (character error rate):** the same idea counted in letters instead of words. It is gentler on small slips, such as one wrong letter inside a long word.
> - **RTF (real-time factor):** processing time divided by audio length. A 10-minute file that takes 5 minutes is RTF 0.5. Below 1 is faster than real time, above 1 is slower. Lower is faster.
> - **95% CI (confidence interval):** a range around WER. With only 40 clips, the measured WER is an estimate. The range shows how far it could plausibly move with a different sample of clips: the real value is likely inside it. A narrow range is a steadier number, and two ranges that barely overlap suggest a real difference. Here it is a bootstrap over clips (see Method).

## What was measured and why

The service routes Hebrew to `ivrit-ai/whisper-large-v3-turbo-ct2` and everything else to the general `large-v3-turbo` ([ADR 0013](adr/0013-language-routing.md)). That choice needs a number. The benchmark asks two questions:

1. On Hebrew, how much does the ivrit-ai model improve on the general model?
2. How good is the general model on English, the other main language?

Both Hebrew models share the large-v3-turbo architecture, so speed should be equal. The run checks it.

## Method

- **Data:** the `test` split of [google/fleurs](https://huggingface.co/datasets/google/fleurs) (`he_il`, `en_us`), licence CC-BY-4.0. Attribution: "FLEURS, Conneau et al., Google, CC-BY-4.0". The audio is downloaded into the Hugging Face cache (about 680 MB of test audio), never into the repo; only the 80 reference sentences appear in `docs/benchmarks/fleurs.json`, under the same licence.
- **Sample:** 40 sentence ids per language, drawn with seed 0, one speaker clip per sentence.
- **Decoding:** language forced (`he` or `en`), no routing, so each model is measured alone. int8, beam 5, faster-whisper 1.2.1.
- **Normalization before scoring:**
  - English: Whisper's `EnglishTextNormalizer`.
  - Hebrew (rule-based): niqqud removed; geresh and gershayim inside a word removed, so `צה"ל` equals `צהל`; maqaf and hyphen become a space; other punctuation becomes a space.
- **Metrics:** corpus-level WER and CER with `jiwer` (errors summed over all clips, divided by all reference words or characters). The 95% confidence interval is a bootstrap over clips, 1000 resamples.
- **RTF:** sum of warm transcribe time divided by sum of audio duration, so lower is faster. It excludes ffmpeg conversion and model load (load time is its own column).

## Reproduce

```bash
make benchmark-wer N=40
```

About 25 minutes on an M1. It needs Hugging Face access to download the audio and the models. It writes `docs/benchmarks/fleurs.json`.

## Results

Apple M1 (8 cores, 16 GB), CPU only, idle machine, run on 2026-12-15.

| Language | Model | Clips | WER [95% CI] | CER | RTF | Load (s) |
|----------|-------|-------|--------------|-----|-----|----------|
| he | ivrit-ai/whisper-large-v3-turbo-ct2 | 40 | 20.3% [14.5%, 26.9%] | 8.4% | 0.62 | 2.5 |
| he | large-v3-turbo | 40 | 32.3% [24.1%, 41.6%] | 12.9% | 0.73 | 3.0 |
| en | large-v3-turbo | 40 | 4.8% [3.1%, 6.6%] | 2.7% | 0.52 | 2.8 |

An earlier run of the same command, taken while other jobs loaded the machine, gave the same WER and CER to the decimal but RTF 1.32 / 1.36 / 1.04. RTF depends on what else the CPU is doing; WER does not.

```mermaid
xychart-beta
    title "WER on FLEURS (40 clips each, lower is better)"
    x-axis ["he ivrit-ai", "he general", "en general"]
    y-axis "WER %" 0 --> 45
    bar [20.3, 32.3, 4.8]
```

## Reading

- On Hebrew the ivrit-ai model cuts WER by about 12 points (20.3% vs 32.3%, about 37% relative) and CER from 12.9% to 8.4%. The two intervals overlap only between 24.1% and 26.9%. Clip by clip on the same 40 sentences, ivrit-ai has the lower WER on 28, the same on 6 and the higher on 6, so the gain is not carried by a few clips. This supports routing Hebrew to ivrit-ai.
- Speed is about the same for both Hebrew models (RTF 0.62 vs 0.73), as expected from one architecture. All three runs are faster than real time on this CPU.
- English WER is in the low single digits (4.8%), as expected for this model on read speech. No published figure is quoted here because none was checked.
- RTF on these clips (5 to 20 s each) overstates the cost of long files: Whisper decodes in 30 s windows, so a short clip pays for a whole window. On a real 12-minute Hebrew voice note uploaded through the service, three runs gave RTF 0.29 to 0.42 (3.5 to 5 minutes).

## Limitations

- **Small sample.** 40 clips per language. The intervals are wide (Hebrew spans about 12 points) and one seed was used.
- **Read speech.** FLEURS is read, Wikipedia-style sentences. The service's real users upload conversational or noisy audio, where WER will be higher. This benchmark ranks the models; it does not predict production WER.
- **Rule-based Hebrew normalizer.** It has no number normalization (digits against words; `M16` against `M 16` split differently), no spelling-variant handling (ktiv male against haser), and English words written in Hebrew letters are errors when the model transliterates them (for example SWAPO written as `סוואפ`).
- **References that do not match the audio order.** In some clips the speaker reads the clauses in a different order than the reference. Two clips score WER above 100% for both models: id 1830 (ivrit-ai 1.07, general 1.00) and id 1736 (ivrit-ai 1.00, general 1.10). In 1830 the model output starts with the last clause. Those clips are counted, not removed; they hit both models alike.
- **Training-data contamination is unknown.** The ivrit-ai model card lists crowd-transcribe-v5, crowd-recital-whisper-training and knesset-plenums-whisper-training, and FLEURS is not among them. OpenAI does not publish Whisper's training set.
- **Speed is one machine.** One M1, CPU int8. RTF moves by about 10% between repeated runs of the same setting on an idle machine, and doubles under load.
- **Quiet speech after loud speech is dropped.** On the real voice note, a few very quiet words (-51 to -66 dBFS) that follow loud speech are missing from the transcript. A sweep of the VAD parameters did not bring them back, and loudness levelling made other words worse ([ADR 0019](adr/0019-live-segments-over-sse.md) amendment).
