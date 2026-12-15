"""Level 1 — fast math tests (no audio): circ, circular distance, and the DTW brain
on synthetic pitch curves (random key, tempo 0.8–1.2x, drift, partial singing, octave jumps)."""
import numpy as np
import pytest

from pipeline.compare import circ, circ_dist, compare, downsample, locate, method_b
from simulate import BALLAD, OTHER, PENTA, fake_user, random_melody, render, singer_curve


def test_circ():
    assert circ(0) == 0
    assert circ(5) == 5
    assert circ(6) == -6
    assert circ(-6) == -6
    assert circ(-7) == 5
    assert circ(13) == 1
    assert circ(-15) == -3
    assert circ(12) == 0
    np.testing.assert_allclose(circ(np.array([11.6, -0.4])), [-0.4, -0.4])


def test_circ_dist():
    assert circ_dist(5, -6) == 1        # +5 and -6 are neighbours
    assert circ_dist(-6, 5) == 1
    assert circ_dist(0, 6) == 6
    assert circ_dist(-3, -3) == 0
    assert circ_dist(2, -2) == 4


def test_downsample_drops_silence():
    m = np.array([60, 60, 60, np.nan, np.nan] + [np.nan] * 5 + [62] * 5, float)
    np.testing.assert_allclose(downsample(m), [60, 62])


@pytest.mark.parametrize("part,tempo", [(0.5, 1.1), (1.0, 0.7)])  # user shorter / longer than the singer
def test_aligned_user_sits_on_singer_line(part, tempo):
    """The 'check it yourself' chart: user notes moved by the found shift land on the singer's melody,
    at valid times, whichever of the two recordings is longer (librosa flips the path when N > M)."""
    from pipeline.compare import DOWN, blocks
    rng = np.random.default_rng(3)
    singer = render(rng, BALLAD)
    s20 = blocks(singer)
    notes = BALLAD[: max(4, int(len(BALLAD) * part))]
    for k in (-3, 2):
        user = render(rng, [(n + k - 12, d) for n, d in notes], tempo=tempo)
        r = compare(singer, user)
        assert r["shift"] == k
        pts = r["aligned_user"]
        assert len(pts) > 20
        idx = np.array([round(t * 100 / DOWN) for t, _ in pts])
        assert idx.min() >= 0 and idx.max() < len(s20), "times outside the singer's span"
        ref = s20[idx]
        ok = np.isfinite(ref)
        err = np.abs(np.array([m for _, m in pts])[ok] - ref[ok])
        assert np.mean(err < 0.5) >= 0.85, f"only {np.mean(err < 0.5):.0%} on the line"


def test_method_b_exact_on_clean_ballad():
    rng = np.random.default_rng(0)
    singer = render(rng, BALLAD)
    for k in range(-6, 6):
        user = render(rng, [(n + k - 12, d) for n, d in BALLAD])
        assert method_b(singer, user) == k


@pytest.mark.parametrize("name,melody", [("pentatonic", PENTA), ("ballad", BALLAD)])
def test_dtw_brain_simulated_singers(name, melody):
    """>= 95% exact over fake singers singing alone (spec: Phase 1 tests, level 1)."""
    rng = np.random.default_rng(42)
    singer = singer_curve(rng, melody)
    n, exact, within1, confident_wrong = 150, 0, 0, 0
    for _ in range(n):
        true, user = fake_user(rng, melody)
        r = compare(singer, user)
        err = circ_dist(r["shift"], true)
        exact += err == 0
        within1 += err <= 1
        # halfway between two keys (the fake singer drifts flat): fine, if the app says so
        confident_wrong += r["confident"] and err != 0 and true not in (r["between"] or [])
    assert exact / n >= 0.95, f"{name}: exact {exact / n:.1%}"
    assert within1 / n >= 0.99, f"{name}: within ±1 {within1 / n:.1%}"
    assert confident_wrong / n <= 0.01, f"{name}: confident but wrong {confident_wrong}"


def test_dtw_brain_random_melodies():
    rng = np.random.default_rng(7)
    n, exact = 120, 0
    for _ in range(n):
        mel = random_melody(rng)
        singer = singer_curve(rng, mel)
        true, user = fake_user(rng, mel)
        exact += circ_dist(compare(singer, user)["shift"], true) == 0
    assert exact / n >= 0.95, f"exact {exact / n:.1%}"


def test_result_always_in_range():
    rng = np.random.default_rng(3)
    singer = singer_curve(rng, PENTA)
    for _ in range(30):
        _, user = fake_user(rng, PENTA)
        assert -6 <= compare(singer, user)["shift"] <= 5


def test_low_confidence_cases():
    rng = np.random.default_rng(11)
    singer = singer_curve(rng, PENTA)
    # 1. almost nothing sung
    r = compare(singer, render(rng, [(64, 1.5)]))
    assert not r["confident"] and "too_little_singing" in r["reasons"]
    # 2. one long held note: fits many keys -> no clear winner
    r = compare(singer, render(rng, [(66, 8)], note_err=0.2))
    assert not r["confident"]
    # 3. a different song / random notes: should almost never be confident
    conf = 0
    for _ in range(60):
        other = render(rng, [(n + int(rng.integers(-6, 6)), d) for n, d in OTHER],
                       tempo=rng.uniform(.8, 1.2), jitter=.25, note_err=.3, gaps=True)
        noise = render(rng, [(int(rng.integers(55, 75)), .5) for _ in range(24)], note_err=.3)
        conf += compare(singer, other)["confident"] + compare(singer, noise)["confident"]
    assert conf / 120 <= 0.05, f"confident on wrong input {conf}/120"


def test_singing_between_two_keys_is_still_confident():
    """Real case ("Vệt nắng", 2026-12-15): the user sang at -5.5. -5 and -6 both fit; that is no reason for doubt."""
    rng = np.random.default_rng(5)
    singer = singer_curve(rng, BALLAD)
    n, sure = 60, 0
    for _ in range(n):
        true, user = fake_user(rng, BALLAD)
        r = compare(singer, user + 0.5)
        assert circ_dist(r["exact"], true + 0.5) <= 1.0
        assert circ_dist(r["shift"], true + 0.5) <= 1.0
        sure += r["confident"]
    assert sure / n >= 0.85, f"confident on {sure}/{n}"


def test_locate_finds_another_verse_and_ignores_the_key_lift():
    """The user sings the first chorus. The last chorus is the same melody one key higher."""
    rng = np.random.default_rng(8)
    chorus, verse = render(rng, BALLAD), render(rng, random_melody(rng))
    gap = np.full(300, np.nan)
    song = np.concatenate([verse, gap, chorus, gap, verse, gap, chorus + 1])
    first = len(verse) + len(gap)
    user = render(rng, [(n - 3, d) for n, d in BALLAD], tempo=1.1)
    a, b = locate(song, user)
    r = compare(song[a:b], user)
    assert r["confident"]
    at_first = abs(a + 500 - first) < 300
    assert r["shift"] == (-3 if at_first else -4)      # the same real notes, measured against that chorus
