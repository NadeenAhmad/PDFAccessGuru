#!/bin/bash
# The iTagPDF comparison on the 10 papers of papers.json: run 1 = both tools, run 2 = PDFAccessGuru again (to see
# whether it gives the same result twice). Each output is scored against the paper's LaTeX source.
# About 1 hour and USD 0.60 online (OpenRouter, Gemma 4 26B). Done papers are skipped.
#
#   OPENROUTER_API_KEY=... bash evaluation/itagpdf/run_all.sh
#
# Needs: get_papers.py and setup_itagpdf.sh first, and evaluation/work/venv (run_all.sh of the main evaluation) for
# the scoring. Raw outputs go to work/itagpdf/runs/, the scores to results/itagpdf/runs/.
set -u
cd "$(dirname "$0")"
WORK=${PDFACCESSGURU_EVAL_WORK:-$PWD/../work}
NICE=${NICE:-15}
SCORE_PY=$WORK/venv/bin/python
for id in $(python3 -c "import json; print(' '.join(p['id'] for p in json.load(open('papers.json'))))"); do
  for r in 1 2; do
    out=$WORK/itagpdf/runs/$id-r$r
    res=../results/itagpdf/runs/$id-r$r
    [ -f "$res/scores.json" ] && continue
    mkdir -p "$out" "$res"
    echo "$(date +%H:%M) $id run $r"
    flag=""; [ $r = 2 ] && flag="--ours-only"
    nice -n "$NICE" python3 run_compare.py "$WORK/itagpdf/papers/$id" "$out" $flag > "$out.runner.log" 2>&1
    args=(ours="$out/ours/fixed.pdf")
    [ -f "$out/itagpdf/tagged_output.pdf" ] && args+=(itag="$out/itagpdf/tagged_output.pdf")
    nice -n "$NICE" "$SCORE_PY" score_compare.py "$WORK/itagpdf/papers/$id" "${args[@]}" > "$res/scores.json" 2> "$out/scores.err"
    cp "$out/runs.json" "$res/runs.json"
    cp "$out"/*-check.json "$res/" 2>/dev/null
  done
done
python3 make_table.py
echo "$(date +%H:%M) done"
