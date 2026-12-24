/*!
 * The steps in this file follow the QR Code generator library by Project Nayuki.
 *
 * Copyright (c) Project Nayuki. (MIT License)
 * https://www.nayuki.io/page/qr-code-generator-library
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy of
 * this software and associated documentation files (the "Software"), to deal in
 * the Software without restriction, including without limitation the rights to
 * use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of
 * the Software, and to permit persons to whom the Software is furnished to do so,
 * subject to the following conditions:
 * - The above copyright notice and this permission notice shall be included in
 *   all copies or substantial portions of the Software.
 * - The Software is provided "as is", without warranty of any kind, express or
 *   implied, including but not limited to the warranties of merchantability,
 *   fitness for a particular purpose and noninfringement. In no event shall the
 *   authors or copyright holders be liable for any claim, damages or other
 *   liability, whether in an action of contract, tort or otherwise, arising from,
 *   out of or in connection with the Software or the use or other dealings in the
 *   Software.
 */

// A QR code (ISO/IEC 18004) as one SVG path, so labels and job sheets need no library and no other service
// sees what's in them.
//
//   const { size, d } = qrPath("https://example.org/a/1");
//   <svg viewBox={`0 0 ${size} ${size}`}><path d={d} /></svg>
//
// `size` is its width in squares with the white around it that a reader needs already counted; `d` is the
// dark squares. Draw it plain black on white, whatever the theme.
//
// Text goes in as UTF-8 bytes. The code is the smallest that still reads with 15% of it damaged ("M"), and
// with 25% ("Q") where that takes no more squares.

const QUIET = 4; // squares of white around it
// By version, 1 to 40: how many correction codewords each block has, and how many blocks there are.
const LEVELS = {
  M: {
    bits: 0,
    each: [10, 16, 26, 18, 24, 16, 18, 22, 22, 26, 30, 22, 22, 24, 24, 28, 28, 26, 26, 26, 26, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28, 28],
    blocks: [1, 1, 1, 2, 2, 4, 4, 4, 5, 5, 5, 8, 9, 9, 10, 10, 11, 13, 14, 16, 17, 17, 18, 20, 21, 23, 25, 26, 28, 29, 31, 33, 35, 37, 38, 40, 43, 45, 47, 49],
  },
  Q: {
    bits: 3,
    each: [13, 22, 18, 26, 18, 24, 18, 22, 20, 24, 28, 26, 24, 20, 30, 24, 28, 28, 26, 30, 28, 30, 30, 30, 30, 28, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30, 30],
    blocks: [1, 1, 2, 2, 4, 4, 6, 6, 8, 8, 8, 10, 12, 16, 12, 17, 16, 18, 21, 20, 23, 23, 25, 27, 29, 34, 34, 35, 38, 40, 43, 45, 48, 51, 53, 56, 59, 62, 65, 68],
  },
};

export function qrPath(text) {
  const dark = qrSquares(text);
  return { size: dark.length + 2 * QUIET, d: pathOf(dark) };
}

// The code itself: rows of true (dark) and false, with no white around it.
export function qrSquares(text) {
  const bytes = [...new TextEncoder().encode(String(text ?? ""))];
  let version = 1;
  while (version <= 40 && !fits(bytes, version, "M")) version += 1;
  if (version > 40) throw new RangeError("That's too long for a QR code: at most 2,331 bytes.");
  const level = fits(bytes, version, "Q") ? "Q" : "M";
  return drawn(version, level, withCorrection(codewords(bytes, version, level), version, level));
}

// ---- how much it holds --------------------------------------------------------------------------------

// The squares left for data once the patterns every code has are drawn.
function room(version) {
  let n = (16 * version + 128) * version + 64;
  if (version >= 2) {
    const marks = Math.floor(version / 7) + 2;
    n -= (25 * marks - 10) * marks - 55;
    if (version >= 7) n -= 36;
  }
  return n;
}
const correction = (version, level) => LEVELS[level].each[version - 1] * LEVELS[level].blocks[version - 1];
const dataBytes = (version, level) => Math.floor(room(version) / 8) - correction(version, level);
const lengthBits = (version) => (version < 10 ? 8 : 16);
const fits = (bytes, version, level) => 4 + lengthBits(version) + 8 * bytes.length <= 8 * dataBytes(version, level);

// "These are bytes", how many, the bytes, then the filler the standard gives.
function codewords(bytes, version, level) {
  const bits = [];
  const put = (value, length) => { for (let i = length - 1; i >= 0; i -= 1) bits.push((value >>> i) & 1); };
  put(4, 4);
  put(bytes.length, lengthBits(version));
  bytes.forEach((b) => put(b, 8));
  const capacity = 8 * dataBytes(version, level);
  put(0, Math.min(4, capacity - bits.length));
  put(0, (8 - (bits.length % 8)) % 8);
  for (let pad = 0xec; bits.length < capacity; pad ^= 0xec ^ 0x11) put(pad, 8);
  const out = [];
  for (let i = 0; i < bits.length; i += 8) out.push(bits.slice(i, i + 8).reduce((value, bit) => (value << 1) | bit, 0));
  return out;
}

// ---- error correction (Reed-Solomon over GF(256), 0x11D) ------------------------------------------------

function times(a, b) {
  let out = 0;
  for (let i = 7; i >= 0; i -= 1) {
    out = (out << 1) ^ ((out >>> 7) * 0x11d);
    out ^= ((b >>> i) & 1) * a;
  }
  return out;
}

function divisor(degree) {
  const out = [...Array(degree - 1).fill(0), 1];
  let root = 1;
  for (let i = 0; i < degree; i += 1) {
    for (let j = 0; j < degree; j += 1) {
      out[j] = times(out[j], root);
      if (j + 1 < degree) out[j] ^= out[j + 1];
    }
    root = times(root, 2);
  }
  return out;
}

function remainder(data, by) {
  const out = by.map(() => 0);
  for (const b of data) {
    const factor = b ^ out.shift();
    out.push(0);
    by.forEach((c, i) => { out[i] ^= times(c, factor); });
  }
  return out;
}

// The data in blocks, each with its own correction, then a codeword from each block in turn.
function withCorrection(data, version, level) {
  const blocks = LEVELS[level].blocks[version - 1];
  const each = LEVELS[level].each[version - 1];
  const all = Math.floor(room(version) / 8);
  const short = Math.floor(all / blocks) - each; // the first blocks hold one codeword less than the rest
  const shorts = blocks - (all % blocks);
  const by = divisor(each);
  const parts = [];
  for (let i = 0, at = 0; i < blocks; i += 1) {
    const block = data.slice(at, at + short + (i < shorts ? 0 : 1));
    at += block.length;
    parts.push({ block, extra: remainder(block, by) });
  }
  const out = [];
  for (let i = 0; i <= short; i += 1) parts.forEach(({ block }) => { if (i < block.length) out.push(block[i]); });
  for (let i = 0; i < each; i += 1) parts.forEach(({ extra }) => out.push(extra[i]));
  return out;
}

// ---- drawing -----------------------------------------------------------------------------------------------

const MASKS = [
  (x, y) => (x + y) % 2 === 0,
  (x, y) => y % 2 === 0,
  (x) => x % 3 === 0,
  (x, y) => (x + y) % 3 === 0,
  (x, y) => (Math.floor(x / 3) + Math.floor(y / 2)) % 2 === 0,
  (x, y) => ((x * y) % 2) + ((x * y) % 3) === 0,
  (x, y) => (((x * y) % 2) + ((x * y) % 3)) % 2 === 0,
  (x, y) => (((x + y) % 2) + ((x * y) % 3)) % 2 === 0,
];

// Where the small square marks go, along each side.
function marksOf(version) {
  if (version === 1) return [];
  const count = Math.floor(version / 7) + 2;
  const step = version === 32 ? 26 : Math.ceil((version * 4 + 4) / (count * 2 - 2)) * 2;
  const out = [6];
  for (let at = version * 4 + 10; out.length < count; at -= step) out.splice(1, 0, at);
  return out;
}

function drawn(version, level, words) {
  const n = version * 4 + 17;
  const dark = Array.from({ length: n }, () => Array(n).fill(false));
  const kept = Array.from({ length: n }, () => Array(n).fill(false)); // the patterns, which no mask touches
  const put = (x, y, on) => { dark[y][x] = !!on; kept[y][x] = true; };

  for (let i = 0; i < n; i += 1) { put(6, i, i % 2 === 0); put(i, 6, i % 2 === 0); }
  for (const [cx, cy] of [[3, 3], [n - 4, 3], [3, n - 4]]) {
    for (let dy = -4; dy <= 4; dy += 1) {
      for (let dx = -4; dx <= 4; dx += 1) {
        const [x, y, ring] = [cx + dx, cy + dy, Math.max(Math.abs(dx), Math.abs(dy))];
        if (x >= 0 && x < n && y >= 0 && y < n) put(x, y, ring !== 2 && ring !== 4);
      }
    }
  }
  const marks = marksOf(version);
  const last = marks.length - 1;
  marks.forEach((cx, i) => marks.forEach((cy, j) => {
    if ((i === 0 && j === 0) || (i === 0 && j === last) || (i === last && j === 0)) return; // a corner's place
    for (let dy = -2; dy <= 2; dy += 1) {
      for (let dx = -2; dx <= 2; dx += 1) put(cx + dx, cy + dy, Math.max(Math.abs(dx), Math.abs(dy)) !== 1);
    }
  }));
  if (version >= 7) {
    const bits = coded(version, 12, 0x1f25);
    for (let i = 0; i < 18; i += 1) {
      const [a, b, on] = [n - 11 + (i % 3), Math.floor(i / 3), (bits >>> i) & 1];
      put(a, b, on);
      put(b, a, on);
    }
  }
  const format = (mask) => {
    const bits = coded((LEVELS[level].bits << 3) | mask, 10, 0x537) ^ 0x5412;
    const bit = (i) => (bits >>> i) & 1;
    for (let i = 0; i <= 5; i += 1) put(8, i, bit(i));
    put(8, 7, bit(6));
    put(8, 8, bit(7));
    put(7, 8, bit(8));
    for (let i = 9; i < 15; i += 1) put(14 - i, 8, bit(i));
    for (let i = 0; i < 8; i += 1) put(n - 1 - i, 8, bit(i));
    for (let i = 8; i < 15; i += 1) put(8, n - 15 + i, bit(i));
    put(8, n - 8, 1);
  };
  format(0); // its squares are taken before the data goes in

  // The data, in pairs of columns from the right, up and then down.
  let at = 0;
  for (let right = n - 1; right >= 1; right -= 2) {
    if (right === 6) right = 5;
    for (let step = 0; step < n; step += 1) {
      const y = ((right + 1) & 2) === 0 ? n - 1 - step : step;
      for (const x of [right, right - 1]) {
        if (!kept[y][x] && at < words.length * 8) {
          dark[y][x] = !!((words[at >>> 3] >>> (7 - (at & 7))) & 1);
          at += 1;
        }
      }
    }
  }

  const flip = (mask) => {
    for (let y = 0; y < n; y += 1) {
      for (let x = 0; x < n; x += 1) if (!kept[y][x] && MASKS[mask](x, y)) dark[y][x] = !dark[y][x];
    }
  };
  let best = 0;
  let least = Infinity;
  for (let mask = 0; mask < 8; mask += 1) {
    flip(mask);
    format(mask);
    const cost = hardness(dark);
    if (cost < least) [best, least] = [mask, cost];
    flip(mask); // the same again takes it off
  }
  flip(best);
  format(best);
  return dark;
}

// A number followed by its own check bits.
function coded(value, extra, by) {
  let left = value;
  for (let i = 0; i < extra; i += 1) left = (left << 1) ^ ((left >>> (extra - 1)) * by);
  return (value << extra) | left;
}

// How hard a pattern is to read, as the standard scores it: long runs, blocks, shapes like a corner's, and
// too much of one colour. The mask with the least is used.
function hardness(dark) {
  const n = dark.length;
  let cost = 0;
  for (const line of [...dark, ...dark.map((_, x) => dark.map((row) => row[x]))]) {
    const text = line.map((on) => (on ? "1" : "0")).join("");
    for (const run of text.match(/0{5,}|1{5,}/g) || []) cost += run.length - 2;
    for (const shape of ["10111010000", "00001011101"]) {
      for (let i = text.indexOf(shape); i >= 0; i = text.indexOf(shape, i + 1)) cost += 40;
    }
  }
  for (let y = 0; y < n - 1; y += 1) {
    for (let x = 0; x < n - 1; x += 1) {
      const on = dark[y][x];
      if (on === dark[y][x + 1] && on === dark[y + 1][x] && on === dark[y + 1][x + 1]) cost += 3;
    }
  }
  const share = (dark.flat().filter(Boolean).length * 100) / (n * n);
  return cost + Math.floor(Math.abs(share - 50) / 5) * 10;
}

// Each row's runs of dark squares, all in one path, so it prints as one shape with no lines between squares
// side by side.
function pathOf(dark) {
  let d = "";
  dark.forEach((row, y) => {
    for (let x = 0; x < row.length; x += 1) {
      let w = 0;
      while (row[x + w]) w += 1;
      if (w) d += `M${x + QUIET} ${y + QUIET}h${w}v1h-${w}z`;
      x += w;
    }
  });
  return d;
}
