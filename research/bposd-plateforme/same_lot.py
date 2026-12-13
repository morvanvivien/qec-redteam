"""Decode one fixed lot of shots with PyMatching and BP+OSD, on any machine.

QEC-2026-023: BP+OSD / PyMatching came out at 0.81 to 0.96 on Windows and
1.03 to 1.07 on Linux (d = 5, p = 0.002, nominal noise). stim does not draw the
same shots for a given seed on both machines, so the two ratios were measured on
different shots. This script removes that difference: the lot is drawn once
(`--save`), exactly as `redteam.duel` draws it, then decoded from the file on
the other machine (`--load`). Identical per-shot results on both machines mean
the decoders behave the same and the gap came from the shots.

    python research/bposd-plateforme/same_lot.py --seed 31 --save lot-s31.npz
    python research/bposd-plateforme/same_lot.py --load lot-s31.npz --against wrong-s31-linux.npz
"""

import argparse
import hashlib
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from redteam.decoders import build, dem_for  # noqa: E402
from redteam.mismatch import BATCH, Setup, sample  # noqa: E402
from redteam.stats import mcnemar_p, paired_ratio, wilson  # noqa: E402

DECODERS = ("pymatching", "bposd")


def digest(array: np.ndarray) -> str:
    return hashlib.sha256(np.packbits(np.ascontiguousarray(array, dtype=bool)).tobytes()).hexdigest()[:16]


def draw(setup: Setup, scenario_name: str, shots: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """Same batches and seeds as `redteam.duel.duel`."""
    scenario = next(s for s in setup.scenarios() if s.name == scenario_name)
    circuits = scenario.true_circuits(setup.nominal())
    dets, obs, done, batch = [], [], 0, 0
    while done < shots:
        n = min(BATCH, shots - done)
        d, o, _ = sample(circuits, n, seed * 100_003 + batch)
        dets.append(d)
        obs.append(o)
        done += n
        batch += 1
    return np.concatenate(dets), np.concatenate(obs)


def save(path: Path, dets: np.ndarray, obs: np.ndarray, meta: dict) -> None:
    np.savez_compressed(
        path, dets=np.packbits(dets, axis=1), obs=np.packbits(obs, axis=1),
        num_dets=dets.shape[1], num_obs=obs.shape[1], **{k: str(v) for k, v in meta.items()},
    )


def load(path: Path) -> tuple[np.ndarray, np.ndarray, dict]:
    with np.load(path) as f:
        dets = np.unpackbits(f["dets"], axis=1, count=int(f["num_dets"])).astype(bool)
        obs = np.unpackbits(f["obs"], axis=1, count=int(f["num_obs"])).astype(bool)
        meta = {k: str(f[k]) for k in ("distance", "rounds", "p", "basis", "scenario", "seed")}
    return dets, obs, meta


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--distance", type=int, default=5)
    parser.add_argument("--p", type=float, default=0.002)
    parser.add_argument("--basis", choices=("x", "z"), default="z")
    parser.add_argument("--scenario", default="nominal")
    parser.add_argument("--shots", type=int, default=40_000)
    parser.add_argument("--seed", type=int, default=31)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--save", type=Path, help="draw the lot here, save it, decode it")
    group.add_argument("--load", type=Path, help="decode a lot saved by --save")
    parser.add_argument("--wrong", type=Path, help="also save the per-shot failure vectors (.npz)")
    parser.add_argument("--against", type=Path, help="failure vectors saved by --wrong on another machine")
    args = parser.parse_args(argv)

    if args.save:
        meta = {"distance": args.distance, "rounds": args.distance, "p": args.p, "basis": args.basis,
                "scenario": args.scenario, "seed": args.seed}
        setup = Setup(args.distance, args.distance, args.p, args.basis)
        dets, obs = draw(setup, args.scenario, args.shots, args.seed)
        save(args.save, dets, obs, meta)
    else:
        dets, obs, meta = load(args.load)
        setup = Setup(int(meta["distance"]), int(meta["rounds"]), float(meta["p"]), meta["basis"])
        if setup.nominal().num_detectors != dets.shape[1]:
            raise SystemExit(f"lot has {dets.shape[1]} detectors, circuit has {setup.nominal().num_detectors}")

    shots = dets.shape[0]
    print(f"{meta['scenario']} — d={meta['distance']} p={meta['p']} basis {meta['basis']} — {shots} shots, seed {meta['seed']}")
    print(f"  lot sha256[:16]: dets {digest(dets)}, obs {digest(obs)}")
    nominal_dem = dem_for(setup.nominal())
    wrong = {}
    for name in DECODERS:
        decoder = build(name, nominal_dem)
        wrong[name] = np.concatenate([
            np.any(decoder.decode(dets[i:i + BATCH]) != obs[i:i + BATCH], axis=1) for i in range(0, shots, BATCH)
        ])
    reference = DECODERS[0]
    for name in DECODERS:
        errors = int(wrong[name].sum())
        low, high = wilson(errors, shots)
        line = f"  {name:12s} {errors:5d} errors, {errors / shots:.3e} [{low:.3e}, {high:.3e}], failures sha256[:16] {digest(wrong[name])}"
        if name != reference:
            a, b = wrong[name], wrong[reference]
            both, only_a, only_b = int((a & b).sum()), int((a & ~b).sum()), int((~a & b).sum())
            ratio, rlow, rhigh = paired_ratio(both, only_a, only_b, shots, seed=int(meta["seed"]))
            line += f" | {name}/{reference} = {ratio:.2f} [{rlow:.2f}, {rhigh:.2f}], McNemar p = {mcnemar_p(only_a, only_b):.1e}"
        print(line, flush=True)
    if args.wrong:
        np.savez_compressed(args.wrong, **{name: np.packbits(w) for name, w in wrong.items()})
    if args.against:
        with np.load(args.against) as other:
            for name in DECODERS:
                theirs = np.unpackbits(other[name], count=shots).astype(bool)
                differ = np.flatnonzero(theirs != wrong[name])
                print(f"  {name:12s} vs {args.against.name}: {differ.size} shots differ"
                      + (f" (here {int(wrong[name][differ].sum())} failures, there {int(theirs[differ].sum())})" if differ.size else ""))


if __name__ == "__main__":
    main()
