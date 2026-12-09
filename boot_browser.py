#!/usr/bin/env python3
"""启动一个带 CDP 调试端口的浏览器，供 npc_farm.py 连接。

用法:
    python boot_browser.py                 # 默认 Edge（Windows），窗口 1440x900
    python boot_browser.py --browser chrome
    python boot_browser.py --port 9333 --width 1258 --height 706

说明:
    - 浏览器配置保存在同目录 browser-profile/ 下，登录一次后无需重复登录
    - 脚本会一直运行以保持浏览器存活，Ctrl+C 结束

注意:
    游戏画面尺寸会影响点击坐标的有效范围，建议窗口宽度 1258~1440。
    脚本会在启动后打印 canvas 的 CSS 尺寸与内部尺寸，若比例不是 2 倍
    请调整窗口大小（比例必须是 2，点击坐标才对得上）。
"""
import argparse
import asyncio
import os
import sys

from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
GAME_URL = "https://pokeafk.io/"


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--browser", default="msedge", choices=["msedge", "chrome", "chromium"],
                    help="浏览器通道，Windows 上 msedge 一般已安装")
    ap.add_argument("--port", type=int, default=9333, help="CDP 调试端口")
    ap.add_argument("--width", type=int, default=1440, help="窗口宽度")
    ap.add_argument("--height", type=int, default=900, help="窗口高度")
    ap.add_argument("--profile", default=os.path.join(HERE, "browser-profile"),
                    help="浏览器用户数据目录（保存登录状态）")
    args = ap.parse_args()

    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            args.profile,
            channel=args.browser,
            headless=False,
            viewport={"width": args.width, "height": args.height},
            args=[
                "--disable-blink-features=AutomationControlled",
                f"--remote-debugging-port={args.port}",
                "--window-position=80,40",
                f"--window-size={args.width + 20},{args.height + 80}",
            ],
        )
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        await page.goto(GAME_URL, wait_until="domcontentloaded", timeout=60000)
        await page.wait_for_timeout(4000)

        info = await page.evaluate(
            """() => {
                const cv = document.querySelector('canvas');
                if (!cv) return null;
                const r = cv.getBoundingClientRect();
                return {
                    css: {w: Math.round(r.width), h: Math.round(r.height)},
                    inner: {w: cv.width, h: cv.height},
                };
            }"""
        )
        print(f"READY {page.url}", flush=True)
        print(f"CDP  http://127.0.0.1:{args.port}", flush=True)
        if info:
            ratio = info["css"]["w"] / info["inner"]["w"] if info["inner"]["w"] else 0
            print(f"canvas CSS {info['css']['w']}x{info['css']['h']} / "
                  f"inner {info['inner']['w']}x{info['inner']['h']} / ratio {ratio:.2f}", flush=True)
            if abs(ratio - 2.0) > 0.15:
                print("WARN: 比例不是 2，点击坐标可能失准，请调整窗口大小后重启", flush=True)
        print("\n首次使用请在浏览器里手动登录游戏，然后另开终端运行 npc_farm.py", flush=True)

        while True:
            await asyncio.sleep(3600)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
