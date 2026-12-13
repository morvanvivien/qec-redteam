# BP+OSD against PyMatching, Windows against Linux (QEC-2026-023, closed)

Question: at d = 5, p = 0.002, Z memory, nominal SI1000 noise, BP+OSD (ldpc 2.4.1, `osd_cs` order 10) made 0.81 to 0.96 times PyMatching's errors on Windows (seeds 31 to 33, October) and 1.03 to 1.07 on Linux (seeds 31 and 32, September). Is the decoder behaving differently across machines?

Answer: no. stim does not draw the same shots from the same seed on the two machines, so the two series were measured on different shots. Decoded on identical shots, the two machines agree.

1. Linux, GitHub Actions run 49129455279 (`results-linux.txt`, `environnement-linux.txt`): the September duels come back shot for shot, 1.07 [0.93, 1.23] and 1.03 [0.88, 1.20]; seed 33, never run on Linux before, gives 0.76 [0.65, 0.90]. On a single machine the ratio already spans 0.76 to 1.07 across seeds.
2. The same run saved its three lots (40,000 shots each, `same_lot.py --save`) and the per-shot failures. Windows decoded those exact lots (`results-windows-meme-lot.txt`, `environnement-windows.txt`): PyMatching fails on exactly the same shots on both machines; BP+OSD differs on 1, 4 and 0 shots out of 40,000 (5 out of 120,000), which moves the ratio by at most 0.01.

The five differing BP+OSD shots are the only trace of a platform effect (floating-point ties in min-sum BP or the OSD ordering, not investigated further). They are far too few to explain a gap of 0.1 to 0.2 in the ratio. Under ZZ crosstalk the Linux run confirms October: 2.21 to 2.38 (Windows 2.33 to 2.71).

The lots themselves (about 200 KB each) are not versioned: the Linux run redraws them identically (`lot sha256` in both result files). The failure vectors of the Linux run are (`wrong-s*-linux.npz`).

    # Linux (linux measurement workflow)
    python research/bposd-plateforme/same_lot.py --seed 31 --save out/lot-s31.npz --wrong out/wrong-s31-linux.npz
    # any other machine, with the lot downloaded from the run
    python research/bposd-plateforme/same_lot.py --load lot-s31.npz --against research/bposd-plateforme/wrong-s31-linux.npz
