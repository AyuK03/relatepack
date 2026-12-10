# Evaluation

What is measured, from which inputs, and how each table is produced. No number in the README or the
docs is typed by hand: every one comes from a script in this folder.

| Path | What it is |
| --- | --- |
| `questions/` | Benchmark questions, one JSON object per line ([format](questions/README.md)) |
| `check_questions.py` | Checks question text against the store before the questions are frozen |
| `verifier_cases.yaml`, `verifier_eval.py` | Correct and wrong answers for the verifier, and the script that scores them |
| `results/` | Measured results; the README tables are generated from them |

## How the questions were written

The D2 questions, including the six `needs_chain` questions d2-041 to d2-046 added later (D-041), were
drafted with AI help from the public Relate documentation, then edited and adopted by Member 1 before
any system ran on them. Every gold id and every step of every gold chain is checked against
the built D2 store (`tests/test_question_gold_ids.py`).

The counts, generated from the question file by the command under "Question checks":

<!-- question-counts:start -->
| Dataset | Questions | One-hop | Two-hop | Three-to-four-hop | Negative | Dev | Test | `needs_chain` true | `needs_chain` false |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| D2 | 46 | 10 | 12 | 16 | 8 | 14 | 32 | 11 | 17 |
<!-- question-counts:end -->

## Question checks

`check_questions.py` applies two rules to every question, so that the wording does not favour any
method of finding the answer:

- **No title echo:** a question shares fewer than 3 consecutive content words with any node's title,
  name or term (stop words dropped, longer words stemmed).
- **No answer in the question:** a question repeats fewer than 6 consecutive words of its gold node's
  own text, and a question whose answer is a glossary term uses none of that term's words.

A flag question may name its command and the flag itself. The worst values over each file, generated
by `uv run python eval/check_questions.py eval/questions/d2.jsonl --store data/d2_docs.rl --write-readme`:

<!-- question-checks:start -->
| File | Questions | Longest title echo (fails at 3) | Longest answer echo (fails at 6) | Term words used | Failing |
| --- | --- | --- | --- | --- | --- |
| `eval/questions/d2.jsonl` | 46 | 2 | 5 | 0 | none |
<!-- question-checks:end -->
