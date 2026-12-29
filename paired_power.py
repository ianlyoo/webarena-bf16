"""Unconditional power of the exact two-sided test for paired binary data."""

from math import comb, fsum


def power(n, win, loss):
    """Sum over the trinomial counts of gains, losses, and ties."""
    terms = []
    for d in range(1, n + 1):
        scale = comb(n, d) * (1 - win - loss) ** (n - d)
        cumulative = 0
        for j in range(d // 2 + 1):
            c = comb(d, j)
            cumulative += c
            if 40 * cumulative > 2**d:
                break
            terms.append(
                scale * c * (win**j * loss ** (d - j) + win ** (d - j) * loss**j)
            )
    return fsum(terms)


if __name__ == "__main__":
    for p in (0.0, 0.01, 0.02):
        for common in sorted({0, p * 0.2, p}):
            a, b = 0.2 - common, p - common
            n = next(n for n in range(1, 150) if power(n, a, b) >= 0.8)
            print(p, common, n, power(n, a, b), power(54, a, b))
