# pokeafk NPC Farm

自动批量挑战 [pokeafk.io](https://pokeafk.io/) 的 NPC 训练家。

按等级筛选地图上的 NPC 列表，逐个搜索 → 传送 → 识别画面里的蓝色剑标 → 点击剑标下方发起对战 → 核对对手名字防止打错人。

> 这是一个 canvas 图像识别 + 浏览器自动化的实践项目，适合研究「没有 DOM 的游戏界面如何用视觉方式定位元素」。

---

## 它能做什么

- 按等级上限批量打 NPC（`--max-level 25` 只打 Lv25 以下）
- 自动跳过「已过期 / 未解锁」的 NPC
- 自动识别画面里的剑标，定位剑标下方的 NPC
- 弹出对战窗口后**核对对手名字**，打错人会自动取消
- 断点续跑：打赢的记录存在 `m1_done.json`，中断后接着跑不重复
- 适配不同窗口尺寸（canvas 缩放比例自动换算）

## 环境要求

- Windows / macOS / Linux
- Python 3.9+
- 一个安装了 Chrome 或 Edge 的桌面环境
- 游戏账号（自行注册，本工具不处理登录）

## 安装

```bash
git clone https://github.com/Mortal335/pokeafk-npc-farm.git
cd pokeafk-npc-farm

python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
playwright install chromium
```

## 使用

**第一步：启动浏览器并登录**

```bash
python boot_browser.py --browser msedge --width 1258 --height 706
```

会弹出一个浏览器窗口并打开游戏。**手动登录一次**，登录状态会保存在 `browser-profile/` 目录，下次不用重复登录。

脚本启动时会打印 canvas 尺寸，请确认比例是 2 倍：

```
READY https://pokeafk.io/
CDP  http://127.0.0.1:9333
canvas CSS 1258x706 / inner 629x353 / ratio 2.00
```

**第二步：另开一个终端，跑批量**

```bash
# 打 Lv25 以下（默认）
python npc_farm.py

# 打 Lv50 以下
python npc_farm.py --max-level 50

# 先跑 5 个验证环境是否正常
python npc_farm.py --max-level 35 --limit 5
```

## 参数说明

| 参数 | 说明 | 默认 |
|---|---|---|
| `--max-level` | 只打这个等级以下的 NPC | 25 |
| `--limit` | 最多打几个 | 999 |
| `--work-dir` | 名单与进度文件存放目录 | 脚本所在目录 |

## 工作原理

游戏用 canvas 渲染，没有可查询的 DOM。所以整个流程靠截图 + 颜色识别：

1. **地图操作**走 DOM：地图按钮、NPC 标签页、搜索框、列表行都有真实的 DOM 元素
2. **落地后的定位**靠视觉：截整页图 → 用 OpenCV 在「屏幕中间偏上」找**深蓝色小方块**（剑标）→ 剑标正下方 33px 是 NPC
3. **防止打错**：点开对战窗口后读 `document.body.innerText`，检查对手名字是否匹配目标，不匹配立即点「暂不」

关键识别条件（`npc_farm.py` 里的 `find_swords`）：

```python
# 剑标是深蓝底 + 白剑，杰尼龟那类青蓝色 r 值偏高会被排除
deep = (b > 110) & (r < 95) & (g < 125) & ((b - r) > 45)
```

## 已知限制

| 限制 | 原因 |
|---|---|
| 室内/水域场景成功率低 | 剑标被建筑、水面遮挡，颜色识别抓不到 |
| 名字含特殊字符的 NPC 搜不到 | 如 `GIA & JES`、`塔克`，搜索框匹配失败 |
| 自己宝可梦濒死后会卡住 | 不会自动换药或换宝可梦 |
| 窗口比例必须是 2 倍 | 否则点击坐标偏移（`boot_browser.py` 会提示） |

实测成功率约 **70%**（野外场景高，室内水域低）。

## 项目结构

```
.
├── SKILL.md           # 给 AI Agent 用的技能说明（流程与踩坑）
├── README.md          # 本文件
├── npc_farm.py        # 主脚本
├── boot_browser.py    # 启动带 CDP 的浏览器
├── requirements.txt
├── LICENSE
└── .gitignore
```

运行后会产生：

```
browser-profile/    # 浏览器登录态（不要提交）
npc25.json          # 生成的待打名单
m1_done.json        # 已打赢记录
shots/              # 调试截图
```

## 免责声明

本项目仅供**学习 canvas 图像识别与浏览器自动化技术**。使用者需自行遵守 pokeafk.io 的服务条款，因使用本工具产生的任何后果由使用者自负。

## License

[MIT](LICENSE)
