# Evaluating the AI

Scripts for measuring how well a model reads job postings (`run_facts.py`) and how its scores compare with
hand-judged ones (`run_eval.py`). The datasets aren't included: they were real job postings and scores judged
against one person's profile. Build your own: `postings.json` (jobs exported from your database), `gold.json`
(the facts you expect per job) and `reference.json` (your own scores), then run the scripts.
