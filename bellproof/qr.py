"""A small QR code maker (ISO/IEC 18004): byte mode, error level M, up to 106 letters.

Written here so the app needs no extra package for one picture.
"""

# version: (blocks, data bytes per block, repair bytes per block), level M
SIZES = {1: (1, 16, 10), 2: (1, 28, 16), 3: (1, 44, 26), 4: (2, 32, 18), 5: (2, 43, 24), 6: (4, 27, 16)}

MASKS = [
    lambda r, c: (r + c) % 2 == 0,
    lambda r, c: r % 2 == 0,
    lambda r, c: c % 3 == 0,
    lambda r, c: (r + c) % 3 == 0,
    lambda r, c: (r // 2 + c // 3) % 2 == 0,
    lambda r, c: r * c % 2 + r * c % 3 == 0,
    lambda r, c: (r * c % 2 + r * c % 3) % 2 == 0,
    lambda r, c: ((r + c) % 2 + r * c % 3) % 2 == 0,
]

EXP, LOG = [0] * 512, [0] * 256
_value = 1
for _i in range(255):
    EXP[_i] = EXP[_i + 255] = _value
    LOG[_value] = _i
    _value = _value << 1 ^ (0x11D if _value & 0x80 else 0)


def times(a, b):
    return EXP[LOG[a] + LOG[b]] if a and b else 0


def repair_bytes(data, count):
    """Reed-Solomon: the bytes that let a scanner fix smudges."""
    rule = [1]
    for i in range(count):
        grown = rule + [0]
        for j, value in enumerate(rule):
            grown[j + 1] ^= times(value, EXP[i])
        rule = grown
    left = list(data) + [0] * count
    for i in range(len(data)):
        lead = left[i]
        for j, value in enumerate(rule):
            left[i + j] ^= times(value, lead)
    return left[len(data):]


def pick_version(length):
    for version, (blocks, size, _) in SIZES.items():
        if length + 2 <= blocks * size:
            return version
    raise ValueError("Too long for this QR code.")


def codewords(raw, version):
    blocks, size, repair = SIZES[version]
    room = blocks * size
    bits = "0100" + f"{len(raw):08b}" + "".join(f"{b:08b}" for b in raw)
    bits += "0" * min(4, room * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    data += [(0xEC, 0x11)[i % 2] for i in range(room - len(data))]
    parts = [data[i * size:(i + 1) * size] for i in range(blocks)]
    repairs = [repair_bytes(part, repair) for part in parts]
    return [p[i] for i in range(size) for p in parts] + [p[i] for i in range(repair) for p in repairs]


def frame(version):
    """The fixed patterns. None means: free for data."""
    side = 17 + 4 * version
    grid = [[None] * side for _ in range(side)]
    for top, left in ((0, 0), (0, side - 7), (side - 7, 0)):
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= top + r < side and 0 <= left + c < side:
                    ring = max(abs(r - 3), abs(c - 3))
                    grid[top + r][left + c] = ring != 2 and ring < 4
    if version > 1:
        middle = side - 7
        for r in range(-2, 3):
            for c in range(-2, 3):
                grid[middle + r][middle + c] = max(abs(r), abs(c)) != 1
    for i in range(8, side - 8):
        grid[6][i] = grid[i][6] = i % 2 == 0
    grid[side - 8][8] = True
    for r, c in format_places(side):
        if grid[r][c] is None:
            grid[r][c] = False
    return grid


def format_places(side):
    first = [(8, c) for c in (0, 1, 2, 3, 4, 5, 7, 8)] + [(r, 8) for r in (7, 5, 4, 3, 2, 1, 0)]
    second = [(r, 8) for r in range(side - 1, side - 8, -1)] + [(8, c) for c in range(side - 8, side)]
    return first + second


def format_bits(mask):
    data = mask  # level M is 00, so only the mask number remains
    left = data << 10
    for shift in range(14, 9, -1):
        if left >> shift & 1:
            left ^= 0x537 << (shift - 10)
    return f"{(data << 10 | left) ^ 0x5412:015b}"


def penalty(grid):
    """How hard this pattern is to scan. The mask with the lowest score wins."""
    side, total = len(grid), 0
    lines = ["".join("1" if cell else "0" for cell in row) for row in grid]
    lines += ["".join("1" if row[c] else "0" for row in grid) for c in range(side)]
    for line in lines:
        run = 1
        for a, b in zip(line, line[1:] + "x"):
            if a == b:
                run += 1
            else:
                total += run - 2 if run >= 5 else 0
                run = 1
        total += 40 * sum(line[i:i + 11] in ("10111010000", "00001011101") for i in range(side - 10))
    total += 3 * sum(grid[r][c] == grid[r][c + 1] == grid[r + 1][c] == grid[r + 1][c + 1]
                     for r in range(side - 1) for c in range(side - 1))
    dark = sum(cell for row in grid for cell in row) * 100 / side ** 2
    return total + 10 * int(abs(dark - 50) / 5)


def make(text):
    """Rows of "1" (dark) and "0" (light)."""
    raw = text.encode()
    version = pick_version(len(raw))
    base = frame(version)
    side = len(base)
    bits = "".join(f"{b:08b}" for b in codewords(raw, version))
    places, up = [], True
    for right in range(side - 1, 0, -2):
        right -= right <= 6  # skip the dotted line
        for r in range(side - 1, -1, -1) if up else range(side):
            places += [(r, c) for c in (right, right - 1) if base[r][c] is None]
        up = not up
    best = None
    for number, mask in enumerate(MASKS):
        grid = [row[:] for row in base]
        for i, (r, c) in enumerate(places):
            grid[r][c] = (i < len(bits) and bits[i] == "1") != mask(r, c)
        for (r, c), bit in zip(format_places(side), format_bits(number) * 2):
            grid[r][c] = bit == "1"
        grid[side - 8][8] = True
        score = penalty(grid)
        if best is None or score < best[0]:
            best = (score, grid)
    return ["".join("1" if cell else "0" for cell in row) for row in best[1]]
