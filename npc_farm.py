#!/usr/bin/env python3
"""pokeafk.io NPC 农场 —— 按等级批量挑战 NPC 训练家。

用法:
    python npc_farm.py --max-level 25
    python npc_farm.py --max-level 40 --limit 10
    python npc_farm.py --max-level 25 --work-dir D:/path/to/work

前置: 浏览器已由 boot_browser.py 启动（CDP 9333），角色已在游戏内登录。
"""
import argparse
import asyncio
import json
import os
import re
import sys

import cv2
import numpy as np
from playwright.async_api import async_playwright

# ============ 已验证常量 ============
PORT = 9333
CSSW, CSSH = 1258, 706          # canvas CSS 尺寸（窗口 1258x706 时）
BATTLE_POS = (792, 491)         # 对战窗口「战斗」按钮
LAND_WAIT = 3200                # 传送后等待
SCAN_X = 200                    # 扫描区域：中心左右各 200（CSS）
SCAN_Y_UP, SCAN_Y_DOWN = 200, 60  # 中心上方 200、下方 60


def log(msg):
    print(msg, flush=True)


def flat(s, n=140):
    return " / ".join(s[:n].split("\n"))[:n + 22]


def is_npc_window(t):
    return "想和你对战" in t or "对战挑战" in t


def load_json(p, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(p, data):
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


async def click_exact(page, text):
    r = await page.evaluate(
        """(t) => {
            for (const e of document.querySelectorAll('button')) {
                if ((e.innerText||'').trim() !== t) continue;
                const rr = e.getBoundingClientRect();
                if (rr.width < 10) continue;
                return {x: Math.round(rr.x+rr.width/2), y: Math.round(rr.y+rr.height/2)};
            }
            return null;
        }""",
        text,
    )
    if r:
        await page.mouse.click(r["x"], r["y"])
    return r


async def grab_canvas_pixels(page, out_path):
    """整页截图（canvas 单独截图拿不到内容），并返回当前 CSS 尺寸。"""
    await page.screenshot(path=out_path)
    info = await page.evaluate(
        """() => {
            const cv = document.querySelector('canvas');
            const r = cv.getBoundingClientRect();
            return {cw: r.width, ch: r.height, iw: cv.width, ih: cv.height,
                    ox: r.x, oy: r.y};
        }"""
    )
    return info


def find_swords(img_path, css_w, css_h, scale=2.0):
    """扫「中间偏上」区域的蓝块。css_w/css_h 为当前 canvas CSS 尺寸。
    截图尺寸是 CSS 的 scale 倍（浏览器像素比），按此换算。
    """
    img = cv2.imread(img_path)
    if img is None:
        return []
    H, W = img.shape[:2]
    kx, ky = css_w / W, css_h / H   # 截图 -> CSS
    cx, cy = css_w / 2, css_h / 2
    sx0 = max(0, int((cx - SCAN_X) / kx))
    sx1 = min(W, int((cx + SCAN_X) / kx))
    sy0 = max(0, int((cy - SCAN_Y_UP) / ky))
    sy1 = min(H, int((cy + SCAN_Y_DOWN) / ky))
    roi = img[sy0:sy1, sx0:sx1]
    if roi.size == 0:
        return []

    b_, g_, r_ = cv2.split(roi.astype(np.int16))
    # 放宽到 r<95 / g<125，兼容抗锯齿边缘
    deep = ((b_ > 110) & (r_ < 95) & (g_ < 125) & ((b_ - r_) > 45)).astype(np.uint8)
    white = ((r_ > 180) & (g_ > 180) & (b_ > 180)).astype(np.uint8)

    # 尺寸阈值随缩放自适应：剑标内部约 6~15px，换算到截图尺寸
    lo = max(10, int(6 * scale))
    hi = int(70 * scale)
    n, labels, stats, cents = cv2.connectedComponentsWithStats(deep, connectivity=8)
    found = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if w < lo or w > hi or h < lo or h > hi:
            continue
        if not (0.5 <= w / h <= 1.9):
            continue
        if area < w * h * 0.25:
            continue
        sub = white[y:y + h, x:x + w]
        if sub.sum() / (w * h) < 0.03:
            continue
        px = int((sx0 + cents[i][0]) * kx)
        py = int((sy0 + cents[i][1]) * ky)
        found.append({"px": px, "py": py, "w": int(w * kx), "h": int(h * ky)})
    found.sort(key=lambda z: -z["h"])
    return found


async def open_npc_tab(page):
    """打开地图 -> 底部 NPC tab。"""
    for _ in range(2):
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(420)
    mb = await page.locator('[data-act="map"]').first.bounding_box()
    if not mb:
        return False
    await page.mouse.click(mb["x"] + mb["width"] / 2, mb["y"] + mb["height"] / 2)
    await page.wait_for_timeout(3800)
    r = await page.evaluate(
        """() => {
            for (const e of document.querySelectorAll('button')) {
                if ((e.innerText||'').trim() !== 'NPC') continue;
                const rr = e.getBoundingClientRect();
                if (rr.width < 20) continue;
                return {x: Math.round(rr.x+rr.width/2), y: Math.round(rr.y+rr.height/2)};
            }
            return null;
        }"""
    )
    if r:
        await page.mouse.click(r["x"], r["y"])
        await page.wait_for_timeout(2000)
    return True


async def type_search(page, keyword):
    await page.evaluate(
        """(v) => {
            const ins = Array.from(document.querySelectorAll('input'))
                .filter(e => e.getBoundingClientRect().width > 100);
            const el = ins.find(e => e.type === 'search') || ins[0];
            if (!el) return;
            const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set;
            setter.call(el, v);
            el.dispatchEvent(new Event('input', {bubbles: true}));
            el.dispatchEvent(new Event('change', {bubbles: true}));
        }""",
        keyword,
    )
    await page.wait_for_timeout(2000)


async def read_all_npc_rows(page, level_filter):
    """滚一遍列表，收集 Lv<=level_filter 且状态为「挑战」的 NPC。"""
    rows = {}
    for pos in range(0, 40000, 400):
        await page.evaluate(
            """(v) => { const el = document.querySelector('.mx-list'); if (el) el.scrollTop = v; }""",
            pos,
        )
        await page.wait_for_timeout(90)
        batch = await page.evaluate(
            """() => {
                const out = [];
                document.querySelectorAll('button.mx-row').forEach(e => {
                    const t = (e.innerText || '').split('\\n').map(s => s.trim()).filter(Boolean);
                    if (t.length) out.push(t);
                });
                return out;
            }"""
        )
        for t in batch:
            key = t[1] if len(t) > 1 else t[0]
            rows[key] = t

    picked = []
    for name, t in rows.items():
        joined = " | ".join(t)
        m = re.search(r"Lv\s*(\d+)", joined)
        if not m:
            continue
        lv = int(m.group(1))
        if lv > level_filter:
            continue
        if not t or t[-1] != "挑战":
            continue
        picked.append((name, lv))
    picked.sort(key=lambda x: x[1])
    return picked


async def fight_one(page, name, work_dir):
    """搜索 -> 传送 -> 找剑标 -> 点 NPC -> 战斗。返回 True=赢。"""
    if not await open_npc_tab(page):
        log("  地图打不开")
        return False

    await type_search(page, name)
    rows = await page.evaluate(
        """() => {
            const out = [];
            document.querySelectorAll('button.mx-row').forEach(e => {
                const t = (e.innerText || '').split('\\n').map(s => s.trim()).filter(Boolean);
                if (t.length) out.push(t.join(' | '));
            });
            return out;
        }"""
    )
    if not rows:
        log("  搜不到")
        return False

    # 精确匹配名字 + 状态必须「挑战」
    pick = None
    for i, row in enumerate(rows):
        parts = [x.strip() for x in row.split("|")]
        if len(parts) < 5 or name not in parts:
            continue
        if parts[-1] != "挑战":
            log(f"  状态「{parts[-1]}」跳过")
            continue
        pick = i
        log(f"  {row}")
        break
    if pick is None:
        log("  无可挑战匹配")
        return False

    await page.locator("button.mx-row").nth(pick).click(timeout=8000)
    await page.wait_for_timeout(1800)
    if not await click_exact(page, "传送过去"):
        log("  无传送按钮")
        return False

    await page.wait_for_timeout(LAND_WAIT)

    shot = os.path.join(work_dir, "shots", "_farm_live.png")
    os.makedirs(os.path.dirname(shot), exist_ok=True)
    cinfo = await grab_canvas_pixels(page, shot)
    cw, ch = cinfo["cw"], cinfo["ch"]
    scale = cw / cinfo["iw"] if cinfo["iw"] else 2.0
    log(f"  canvas CSS {cw:.0f}x{ch:.0f} / inner {cinfo['iw']}x{cinfo['ih']} / scale {scale:.2f}")
    swords = find_swords(shot, cw, ch, scale)
    if not swords:
        log("  区域内无剑标")
        return False
    log("  剑标: " + ", ".join(f"({s['px']},{s['py']})" for s in swords[:3]))

    opened = False
    for s in swords[:4]:
        tx = s["px"]
        # 只点一次：剑标正下方 33px（实测最准），不反复试探避免乱点
        ty = s["py"] + 33
        await page.mouse.click(tx, ty)
        for wait_ms in (1400, 1400, 1600):
            await page.wait_for_timeout(wait_ms)
            t = await page.evaluate("document.body.innerText")
            if is_npc_window(t):
                break
        if not is_npc_window(t):
            continue

        # 核对对手名字，不是目标就取消
        if name.upper() not in t.upper():
            log(f"  x 对手不是 {name}，取消")
            await click_exact(page, "暂不")
            await page.wait_for_timeout(1200)
            continue

        log(f"  >> 对战窗口 {name} 剑标({tx},{s['py']}) 点({tx},{ty})")
        opened = True
        break

    if not opened:
        log("  点了没弹窗口")
        return False

    # 战斗按钮按比例算（窗口变化时也适用）
    bx, by = int(cw * 0.63), int(ch * 0.70)
    await page.mouse.click(bx, by)
    await page.wait_for_timeout(5000)

    for _ in range(14):
        await page.wait_for_timeout(6000)
        t = await page.evaluate("document.body.innerText")
        if "击败了" in t or "胜利" in t[:900]:
            return True
        if is_npc_window(t):
            await page.mouse.click(bx, by)
            await page.wait_for_timeout(3000)
    return False


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-level", type=int, default=25, help="只打这个等级以下的 NPC")
    ap.add_argument("--limit", type=int, default=999, help="最多打几个")
    ap.add_argument("--work-dir", default=os.path.dirname(os.path.abspath(__file__)))
    aproto = ap.parse_args()
    work = aproto.work_dir
    os.makedirs(work, exist_ok=True)

    todo_path = os.path.join(work, f"npc{aproto.max_level}.json")
    done_path = os.path.join(work, "m1_done.json")

    async with async_playwright() as p:
        browser = await p.chromium.connect_over_cdp(f"http://127.0.0.1:{PORT}")
        page = browser.contexts[0].pages[0]
        await page.evaluate(
            "() => document.querySelectorAll('.band, .band-t').forEach(e => { e.style.pointerEvents = 'none'; })"
        )

        # 没有名单就先扫一遍
        if not os.path.exists(todo_path):
            log(f"生成名单 {todo_path} ...")
            if not await open_npc_tab(page):
                log("地图打不开，退出")
                await browser.close()
                return
            picked = await read_all_npc_rows(page, aproto.max_level)
            save_json(todo_path, [[n, lv] for n, lv in picked])
            log(f"Lv<={aproto.max_level} 可挑战 {len(picked)} 个")

        todo = load_json(todo_path, [])
        done = set(load_json(done_path, []))
        todo = [(n, lv) for n, lv in todo if n not in done][:aproto.limit]
        log(f"待打 {len(todo)}（已完成 {len(done)}）")

        ok = 0
        skipped = []
        for idx, (name, lv) in enumerate(todo):
            log(f"\n[{idx+1}/{len(todo)}] {name} Lv{lv}")
            try:
                if await fight_one(page, name, work):
                    ok += 1
                    done.add(name)
                    save_json(done_path, sorted(done))
                    log(f"  == WIN 累计{ok}")
                else:
                    skipped.append(name)
            except Exception as e:
                log(f"  ERR: {str(e)[:70]}")
                skipped.append(name)

        log(f"\n=== 胜 {ok} / 跳过 {len(skipped)} ===")
        if skipped:
            log("跳过: " + str(skipped))
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
