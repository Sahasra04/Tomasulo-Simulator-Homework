# Tomasulo Simulator Homework

Python 3.10+; no third-party dependencies for simulation. The original course starter is preserved in `original/`. `simulator.py` refactors its ISSUE/EX/MEM/WB/COMMIT stage model into explicit per-instruction state, adding configurable in-order multi-issue, branch speculation and recovery, input configuration and final state output. It is a substantial refactor rather than a minimal patch to the original modules.

Run from this directory:

```sh
python simulator.py tests/kernel.in --width 4
python verify.py
```

Issue width can also be specified as `Issue width = 2` in the input. Default is 1. Branch offsets are words as specified by the handout; use `--byte-offsets` for the original starter's byte-offset convention. The kernel test adapts the original loop offset to the handout convention. The model uses one CDB, one memory port and single in-order commit; loads conservatively wait for unresolved older stores rather than speculatively reading and replaying. Tests do not establish cycle-for-cycle equivalence to the original sample. See report for limitations.
