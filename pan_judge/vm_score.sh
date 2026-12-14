#!/bin/bash
# Score clips on the Lambda VM (no keys needed or copied). Usage: pan_judge/vm_score.sh [lab_dir_name] [workers]
#   lab_dir_name: physics_lab (default) or pan_judge_oblique; cases dir follows (cases / cases_oblique).
set -euo pipefail
LAB=${1:-physics_lab}; W=${2:-24}
CASES=cases; [ "$LAB" = "pan_judge_oblique" ] && CASES=cases_oblique
VM="${SEER_VM:-ubuntu@<vm-ip>}"; SSH="ssh -i $HOME/.ssh/lambda_ed25519 -o IdentitiesOnly=yes"
HERE=$(cd "$(dirname "$0")/.." && pwd); LOCAL=/Users/mns/developer/pan2-setup
$SSH $VM "mkdir -p seer_score/runs/$LAB"
rsync -az -e "$SSH" --delete --exclude __pycache__ "$HERE/pan_judge/" "$VM:seer_score/repo/pan_judge/"
rsync -az -e "$SSH" --exclude __pycache__ "$HERE/physics/" "$VM:seer_score/repo/physics/"
rsync -az -e "$SSH" "$LOCAL/data/$CASES/" "$VM:seer_score/repo/data/$CASES/"
# clips: only the inputs the scorer needs (never .env or keys)
rsync -az -e "$SSH" --prune-empty-dirs --include '*/' --include 'output.mp4' --include 'spec.json' \
  --include 'chain.json' --include 'chain_start.png' --include 'ending.json' --include 'track.json' --exclude '*' \
  "$LOCAL/runs/$LAB/" "$VM:seer_score/runs/$LAB/"
$SSH $VM "cd ~/seer_score/repo && OMP_NUM_THREADS=1 PJ_CASES=\$HOME/seer_score/repo/data/$CASES PJ_LAB=\$HOME/seer_score/runs/$LAB \
  python3 -m pan_judge.score_clips --workers $W --root \$HOME/seer_score/runs/$LAB 2>&1 | tail -3"
rsync -az -e "$SSH" --include '*/' --include 'ending.json' --include 'track.json' --exclude '*' \
  "$VM:seer_score/runs/$LAB/" "$LOCAL/runs/$LAB/"
