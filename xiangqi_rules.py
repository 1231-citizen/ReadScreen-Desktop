# -*- coding: utf-8 -*-
"""象棋走子规则 + 合法局面生成。

为什么需要：早期用"随机撒子"造局面，结果 1500 张里查出 5960 处非法
（3 个相、4 个馬、象不在七点、士将出九宫、兵在自己底线）。这种数据不干净。

改成**从初始局面随机走合法着法**：合法性由构造保证，不必事后修补。
子力上限、象的七点、九宫限制、蹩马腿、塞象眼、炮翻山、飞将、不能送将
全部按规则实现。

坐标系：board[r][c]，r=0 是黑方底线，c=0 是 a 列（与 FEN 一致）。
大写 = 红方，小写 = 黑方。
"""
from __future__ import annotations

import random

ROWS, COLS = 10, 9

START_FEN = 'rnbakabnr/9/1c5c1/p1p1p1p1p/9/9/P1P1P1P1P/1C5C1/9/RNBAKABNR'

PALACE = {'b': [(r, c) for r in range(0, 3) for c in range(3, 6)],
          'r': [(r, c) for r in range(7, 10) for c in range(3, 6)]}
ELEPHANT = {'b': [(0, 2), (0, 6), (2, 0), (2, 4), (2, 8), (4, 2), (4, 6)],
            'r': [(9, 2), (9, 6), (7, 0), (7, 4), (7, 8), (5, 2), (5, 6)]}
# 马走日时被蹩腿的那个正交邻格
HORSE_LEG = {(2, 1): (1, 0), (2, -1): (1, 0), (-2, 1): (-1, 0), (-2, -1): (-1, 0),
             (1, 2): (0, 1), (-1, 2): (0, 1), (1, -2): (0, -1), (-1, -2): (0, -1)}
ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))
DIAG = ((1, 1), (1, -1), (-1, 1), (-1, -1))


def board_from_fen(fen):
    bd = []
    for row in fen.split()[0].split('/'):
        line = []
        for ch in row:
            if ch.isdigit():
                line.extend(['.'] * int(ch))
            else:
                line.append(ch)
        bd.append(line)
    return bd


def side_of(ch):
    return 'r' if ch.isupper() else 'b'


def inside(r, c):
    return 0 <= r < ROWS and 0 <= c < COLS


def find_king(bd, side):
    want = 'K' if side == 'r' else 'k'
    for r in range(ROWS):
        for c in range(COLS):
            if bd[r][c] == want:
                return (r, c)
    return None


def kings_face(bd):
    """飞将：两将同列且中间无子 → 局面非法（等价于被将军）。"""
    kr, kk = find_king(bd, 'r'), find_king(bd, 'b')
    if not kr or not kk or kr[1] != kk[1]:
        return False
    c = kr[1]
    lo, hi = sorted((kr[0], kk[0]))
    return all(bd[r][c] == '.' for r in range(lo + 1, hi))


def _sliding_targets(bd, r, c, dr, dc):
    r, c = r + dr, c + dc
    while inside(r, c):
        yield (r, c)
        if bd[r][c] != '.':
            return
        r, c = r + dr, c + dc


def pseudo_moves(bd, r, c):
    """该子的伪合法走法（不管走完自己是否被将军）。"""
    ch = bd[r][c]
    if ch == '.':
        return
    side = side_of(ch)
    kind = ch.lower()
    out = []

    if kind == 'k':
        for dr, dc in ORTHO:
            nr, nc = r + dr, c + dc
            if (nr, nc) in PALACE[side] and (bd[nr][nc] == '.' or side_of(bd[nr][nc]) != side):
                out.append((nr, nc))
    elif kind == 'a':
        for dr, dc in DIAG:
            nr, nc = r + dr, c + dc
            if (nr, nc) in PALACE[side] and (bd[nr][nc] == '.' or side_of(bd[nr][nc]) != side):
                out.append((nr, nc))
    elif kind == 'b':
        for dr, dc in DIAG:
            nr, nc = r + 2 * dr, c + 2 * dc
            if (nr, nc) not in ELEPHANT[side]:
                continue
            if bd[r + dr][c + dc] != '.':          # 塞象眼
                continue
            if bd[nr][nc] == '.' or side_of(bd[nr][nc]) != side:
                out.append((nr, nc))
    elif kind == 'n':
        for (dr, dc), (br, bc) in HORSE_LEG.items():
            nr, nc = r + dr, c + dc
            if not inside(nr, nc):
                continue
            if bd[r + br][c + bc] != '.':          # 蹩马腿
                continue
            if bd[nr][nc] == '.' or side_of(bd[nr][nc]) != side:
                out.append((nr, nc))
    elif kind == 'r':
        for dr, dc in ORTHO:
            for (nr, nc) in _sliding_targets(bd, r, c, dr, dc):
                if bd[nr][nc] == '.':
                    out.append((nr, nc))
                else:
                    if side_of(bd[nr][nc]) != side:
                        out.append((nr, nc))
                    break
    elif kind == 'c':
        # 炮必须自己走这条射线：_sliding_targets 在遇到第一个子后就停止生成，
        # 而炮恰恰要**越过**那个炮架去找后面的目标（漏掉这点的后果是开局少 2 步：
        # b2b9 / h2h9，炮翻过黑炮吃黑马）。
        for dr, dc in ORTHO:
            nr, nc = r + dr, c + dc
            screens = 0
            while inside(nr, nc):
                tgt = bd[nr][nc]
                if tgt == '.':
                    if screens == 0:
                        out.append((nr, nc))
                else:
                    if screens == 0:
                        screens = 1            # 这是炮架，继续往后找
                    else:
                        if side_of(tgt) != side:
                            out.append((nr, nc))
                        break
                nr, nc = nr + dr, nc + dc
    elif kind == 'p':
        fwd = -1 if side == 'r' else 1
        nr, nc = r + fwd, c
        if inside(nr, nc) and (bd[nr][nc] == '.' or side_of(bd[nr][nc]) != side):
            out.append((nr, nc))
        crossed = (r <= 4) if side == 'r' else (r >= 5)
        if crossed:
            for dc in (-1, 1):
                nr, nc = r, c + dc
                if inside(nr, nc) and (bd[nr][nc] == '.' or side_of(bd[nr][nc]) != side):
                    out.append((nr, nc))
    return out


def is_attacked(bd, sq, by_side):
    """sq 是否被 by_side 方攻击。"""
    r0, c0 = sq
    for r in range(ROWS):
        for c in range(COLS):
            ch = bd[r][c]
            if ch == '.' or side_of(ch) != by_side:
                continue
            if (r0, c0) in pseudo_moves(bd, r, c):
                return True
    return False


def in_check(bd, side):
    k = find_king(bd, side)
    if k is None:
        return True
    other = 'b' if side == 'r' else 'r'
    if is_attacked(bd, k, other):
        return True
    return kings_face(bd)          # 飞将等同于被将军


def legal_moves(bd, side):
    out = []
    for r in range(ROWS):
        for c in range(COLS):
            ch = bd[r][c]
            if ch == '.' or side_of(ch) != side:
                continue
            for (nr, nc) in pseudo_moves(bd, r, c):
                saved = bd[nr][nc]
                bd[nr][nc], bd[r][c] = ch, '.'
                ok = not in_check(bd, side)
                bd[r][c], bd[nr][nc] = ch, saved
                if ok:
                    out.append(((r, c), (nr, nc)))
    return out


def apply_move(bd, mv):
    (r, c), (nr, nc) = mv
    captured = bd[nr][nc]
    bd[nr][nc] = bd[r][c]
    bd[r][c] = '.'
    return captured


def random_game(rng, plies, capture_bias=0.45, max_plies=None):
    """从初始局面随机走合法着法，返回最终局面。

    带一点吃子偏好，否则随机对局长期保持满盘，残局样本会太少。
    """
    bd = board_from_fen(START_FEN)
    side = 'r'
    for _ in range(plies):
        moves = legal_moves(bd, side)
        if not moves:
            break                      # 将死/困毙，局面本身仍然合法
        caps = [m for m in moves if bd[m[1][0]][m[1][1]] != '.']
        if caps and rng.random() < capture_bias:
            mv = rng.choice(caps)
        else:
            mv = rng.choice(moves)
        apply_move(bd, mv)
        side = 'b' if side == 'r' else 'r'
    return bd


def random_position(rng, min_plies=0, max_plies=140):
    return random_game(rng, rng.randint(min_plies, max_plies))


def to_fen(bd, side='w'):
    rows = []
    for r in range(ROWS):
        s, run = '', 0
        for c in range(COLS):
            ch = bd[r][c]
            if ch == '.':
                run += 1
            else:
                if run:
                    s += str(run)
                    run = 0
                s += ch
        if run:
            s += str(run)
        rows.append(s)
    return '/'.join(rows) + ' ' + side


def perft(bd, side, depth):
    """Number of legal move sequences of the given depth (rules regression test)."""
    if depth == 0:
        return 1
    total = 0
    for mv in legal_moves(bd, side):
        saved_from = bd[mv[0][0]][mv[0][1]]
        saved_to = bd[mv[1][0]][mv[1][1]]
        bd[mv[1][0]][mv[1][1]] = saved_from
        bd[mv[0][0]][mv[0][1]] = '.'
        total += perft(bd, 'b' if side == 'r' else 'r', depth - 1)
        bd[mv[0][0]][mv[0][1]] = saved_from
        bd[mv[1][0]][mv[1][1]] = saved_to
    return total


def self_test(expected_perft=(44, 1920, 79666)):
    """对拍引擎 perft：开局深度 1/2/3 的合法着法序列数。

    这比"数一数开局几步"强得多——深度 2、3 会大量触发将军/自将/飞将的过滤逻辑，
    规则写错几乎不可能同时对上三个数。
    （期望值由 Pikafish 的 `go perft N` 实测得到。）
    """
    bd = board_from_fen(START_FEN)
    ok = True
    for depth, want in enumerate(expected_perft, start=1):
        got = perft(bd, 'r', depth)
        flag = 'OK' if got == want else 'MISMATCH'
        print('  perft(%d) = %-8d engine %-8d %s' % (depth, got, want, flag))
        if got != want:
            ok = False
    for seed in range(6):
        rng = random.Random(seed)
        b = random_game(rng, 120)
        from pikafish import validate_fen
        probs = validate_fen(to_fen(b))
        if probs:
            print('  FAIL seed %d: %s' % (seed, probs))
            ok = False
    print('rules self-test:', 'OK' if ok else 'FAILED')
    return ok


if __name__ == '__main__':
    import sys
    sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
    sys.exit(0 if self_test() else 1)
