# 抽牌器 `kira_card_draw`（KiraAI）

从内置 mi_poker（Minis Shen 专属）、扑克牌、百年经典塔罗和自定义图片牌池中随机或指定抽牌；支持查询牌池/卡名、临时排除，并直接把合成卡图或翻牌 GIF 发到当前会话。

- 作者：沈闵时/minis shen+znq19
- 仓库：https://github.com/znq19/Kira-card-draw
- 版本：1.2.1
- 许可证：AGPL-3.0（内置牌面资产许可见下方「内置牌池与许可」）

## 功能

- 一个工具 `draw_cards`：`action="draw"` 抽牌，`action="list"` 查询牌池/卡名。
- 内置牌池：
  - `mi_poker`：Minis Shen 专属 54 张（52 张 + 大王/小王），每张有独立卡面、点数花色和 ≤20 字文案。
  - `poker`：English pattern 英式扑克牌 54 张（52 + 大王/小王）。
  - `tarot`：百年经典塔罗（Rider-Waite-Smith 1909）全 78 张。
- 自定义牌池：把图片文件夹放进 `data/plugin_data/kira_card_draw/pools/<文件夹名>/`，每个图片文件是一张卡。
- 抽牌：随机抽、指定抽（序号/范围/卡名）、多牌池合并抽或分开抽、临时排除。
- 卡图：默认抽完直接发到当前会话；可开启翻牌 GIF（卡背→卡面→停留→翻回），不需要 LLM 再用 `<file>`/`<img>` 标签。
- 配置/牌池/卡背热更新：WebUI 保存配置或手动改配置/增删牌池或卡背图片，下一次抽牌/查询自动生效。

## 安装

1. 把压缩包解压到 KiraAI 的 `data/plugins/`，得到 `data/plugins/kira_card_draw/`（里面直接有 `main.py`、`manifest.json`、`schema.json`、`presets/`）。
2. 重启 KiraAI，或在插件页面重新加载插件。插件列表里会出现「抽牌器」。
3. 只依赖 Python 标准库；生成卡图需要 Pillow（KiraAI 自带）。没有 Pillow 时仍可抽牌/查询，只是不生成卡图。

## 卡池与卡名规则

### 内置 `mi_poker`

`presets/mi_poker/` 是 Minis Shen 专属 54 张牌组，文件名同样为 `序号_中文名.webp`（`01_黑桃A.webp` … `54_小王.webp`）。

- 卡面使用用户提供的 Minis Shen 参考图，通过 Agnes Image 2.5 Flash 图生图生成；每张独立场景/动作/构图。
- 点数、花色、≤20 字文案由脚本叠加在卡面上；卡面生成提示词和原始图保存在共享区。
- 默认 `excluded_cards` 排除 `mi_poker/方片4`（她的牌堆永远缺方片4），默认可抽 53 / 54 张。
- 旧 `poker` 池保留，可选；默认牌池改为 `mi_poker`。

### 内置 `poker`

`presets/poker/` 只保留 English pattern 一套牌面，文件名为 `序号_中文名.webp`：

```text
01_黑桃A.webp ... 13_黑桃K.webp
14_红桃A.webp ... 26_红桃K.webp
27_梅花A.webp ... 39_梅花K.webp
40_方片A.webp ... 52_方片K.webp
53_大王.webp   54_小王.webp
```

- 卡名 = 文件名去扩展名并去掉开头 `数字_` 排序前缀：`43_方片4.webp` → `方片4`。
- 牌池顺序 = 文件名自然排序（`01…54`）。
- 该牌池 54 张（含大小王）；默认 `excluded_cards` 只排除 `mi_poker/方片4`，`poker` 池默认 54 张都可抽。
- 想排除大小王：把 `poker/大王`、`poker/小王` 加进 `excluded_cards`，或让 bot 用 `exclude` 临时排除。
- 只保留这一套牌面；不再有 `include_jokers` / `deck_preset` 配置。

### 内置 `tarot`

`presets/tarot/` 是百年经典塔罗全 78 张（22 张大阿尔卡纳 + 权杖/圣杯/宝剑/星币各 14 张），文件名同样为 `序号_中文名.webp`：

```text
01_愚者.webp ... 22_世界.webp
23_权杖A.webp ... 36_权杖国王.webp
37_圣杯A.webp ... 50_圣杯国王.webp
51_宝剑A.webp ... 64_宝剑国王.webp
65_星币A.webp ... 78_星币国王.webp
```

### 自定义牌池

```
data/plugin_data/kira_card_draw/pools/<文件夹名>/
  01_愚者.png
  02_魔术师.webp
  ...
```

- 只扫描文件夹**第一层**的图片；不递归子文件夹。
- 支持 `.webp`、`.png`、`.jpg`、`.jpeg`；隐藏文件（`.` 开头）和非图片文件忽略。
- 卡名 = 文件名去扩展名，再**只去掉开头匹配 `^\d+_` 的前缀**（一位或多位数字 + 一个下划线）：
  - `01_愚者.png` → `愚者`
  - `007_愚者.png` → `愚者`
  - `01-愚者.png` → `01-愚者`（不是 `数字_`，不剥）
  - `01 愚者.png` → `01 愚者`（不剥）
  - `愚者.png` → `愚者`
  - `007.png` → `007`（没有下划线，不剥）
- 所有牌池统一按完整文件名自然排序（`1, 2, …, 10`）。
- 同一文件夹内同名不同扩展名（`a.png`、`a.jpg`）只保留一张并记 warning。
- 文件夹名允许中文；`mi_poker`、`poker`、`tarot` 是内置保留名（`pools/mi_poker/`、`pools/poker/`、`pools/tarot/` 会被忽略并 warning）。
- 跳过指向 `pools/` 之外的符号链接。

## 配置（WebUI → 插件 → 抽牌器 → 配置）

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `enabled_pools` | 列表 | `["mi_poker"]` | 启用的牌池/默认牌池，语义见下 |
| `blacklist_pools` | 列表 | `[]` | 永远禁用的牌池文件夹名（可写 `mi_poker`/`poker`/`tarot`） |
| `excluded_cards` | 列表 | `["mi_poker/方片4"]` | 永不抽到的卡，精确匹配 |
| `card_backs` | 列表 | `["mi_poker"]` | 翻牌动图用的卡背，语义见下 |
| `flip_animation` | 开关 | `true` | 是否发送翻牌 GIF |
| `flip_time` | 浮点 | `0.8` | 翻一次卡的时间（秒），范围 0.2-3.0 |
| `face_display_time` | 浮点 | `5.5` | 卡面展示时间（秒），最低 5.0 |

### `enabled_pools` 语义

| 配置值 | 不传 `pool`/`pools` 时默认抽 | 启用的牌池 |
| --- | --- | --- |
| `["mi_poker"]` | `mi_poker` | **全部牌池**（`mi_poker` + `poker` + `tarot` + `pools/` 下所有文件夹，再减黑名单） |
| `["tarot"]` | `tarot` | **全部牌池**（再减黑名单） |
| `["mi_poker", "tarot"]` | `mi_poker`（第一个） | **只有列表里的牌池**（再减黑名单） |
| `["mi_poker", "poker", "tarot"]` | `mi_poker`（第一个） | 只有 mi_poker、poker、tarot（再减黑名单） |
| `[]` | 无默认（不传 pool 报错） | **全部牌池**（再减黑名单） |

- 只填 1 个：它是默认牌池，并且全部牌池启用（方便用户后面自己加文件夹，不用改配置）。
- 填 2 个及以上：第 1 个是默认牌池，并且只启用列表里的牌池（白名单）。
- `blacklist_pools` 永远优先：黑名单里的牌池不能抽、不出现在列表、不能作为默认。
- 默认牌池不可用（被拉黑/不存在）：初始化 warning；不传 `pool` 时工具报错。

### `excluded_cards` 格式

- WebUI 是标签输入框，一回车一个。
- 格式：
  - `牌池/卡名`：只排除该牌池的这张卡，例：`mi_poker/方片4`、`poker/方片4`、`tarot/愚者`
  - `卡名`：不写牌池 = **所有牌池**里同名的卡都排除，例：`方片4`、`愚者`
- 匹配规则：精确卡名（文件名去扩展名、再去 `^\d+_` 前缀）；扩展名不算；**不做别名兼容**：
  - `mi_poker/方片4` ✅ 匹配 `43_方片4.webp`
  - `poker/方片4.webp` ✅ 匹配（扩展名忽略）
  - `poker/方块4`、`poker/♦4`、`poker/D4` ❌ 不再匹配，warning 忽略
- 无法识别的项 warning 并忽略；重复项去重。

### `card_backs` 语义

- 卡背图片统一放 `backs/`，**不放在任何牌池文件夹里**：
  - 内置：`presets/backs/`（默认 `mi_poker.webp`）
  - 自定义：`data/plugin_data/kira_card_draw/backs/`（同名覆盖内置）
  - 卡背名 = 文件名去扩展名；支持 `.webp/.png/.jpg/.jpeg`。
- 格式：
  - `卡背名`（不带 `/`）：全局候选；多个则随机。
  - `牌池/卡背名`：该牌池专属卡背；同一牌池多个则随机。
- 选择规则：
  - **有专属卡背的牌池**：只用自己那几个（多个随机）；全局项不会混进它的随机池。
  - **没有专属卡背的牌池**：从本列表里出现过的**所有卡背名**中随机（包括绑定给其他牌池的名字）。
  - 列表为空或没有可用卡背：回退内置 `mi_poker` 卡背；仍没有则不做翻牌、发静态图。
- 例：
  - `["mi_poker"]`：所有牌池用 `mi_poker`。
  - `["backA", "backB", "mi_poker/backC"]`：`mi_poker` 只用 `backC`；其他牌池随机 `backA/backB/backC`。
  - `["mi_poker/backC", "mi_poker/backD", "backA"]`：`mi_poker` 随机 `backC/backD`；其他牌池随机 `backC/backD/backA`。
  - `["mi_poker/backC"]`：所有牌池都只能用 `backC`。

### `flip_animation` / `flip_time` / `face_display_time`

- `flip_animation`：默认开；开启且有可用卡背时发翻牌 GIF（卡背→卡面→停留→翻回，无限循环）。
- `flip_time`：翻一次卡的时间（秒），默认 0.8；正向和翻回都用这个时间；限制 0.2-3.0。
- `face_display_time`：翻出卡面后的静止展示时间（秒），默认 5.5；**最低 5.0 秒**，低于 5.0 按 5.0 处理。
- 多张卡：逐张翻动，有先后间隔；全部翻开后统一停留，再反向逐张翻回。
- 超过 20 张时自动回退静态网格，避免 GIF 过大；20 张以内按卡数自适应缩小尺寸/帧数；如果生成失败会自动回退静态图。
- 一次抽多个牌池时，翻牌使用第一个牌池解析出的卡背。

### 配置示例

```json
{
  "enabled_pools": ["mi_poker"],
  "blacklist_pools": [],
  "excluded_cards": ["mi_poker/方片4"],
  "card_backs": ["mi_poker"],
  "flip_animation": true,
  "flip_time": 0.8,
  "face_display_time": 5.5
}
```

## 工具 `draw_cards`

| 参数 | 类型 | 默认 | 说明 |
| --- | --- | --- | --- |
| `action` | string | `"draw"` | `"draw"` 抽牌；`"list"` 查询牌池/卡名 |
| `pool` | string | 不填 | draw：单个牌池；list：要查看的牌池。draw 不填 = 默认牌池 |
| `pools` | string[] | 不填 | draw：多个牌池（与 `pool` 二选一） |
| `count` | integer | 1 | 随机抽几张；`merge` 时总张数；`separate` 且没给 `counts` 时每池各抽几张 |
| `counts` | integer[] | 不填 | 与 `pools` 一一对应的每池张数，仅 `separate` |
| `mode` | string | `"merge"` | `"merge"` 合并牌堆一起抽；`"separate"` 每池各抽各的（只传 `counts` 不传 `mode` 时自动按 `separate`） |
| `cards` | string | 不填 | 指定抽牌（不随机）：`1-10`、`7-8`、`1,2,5`、`1-3,7,方片4`、`愚者.png`；要求只有一个牌池 |
| `exclude` | string[] | 不填 | 本次临时排除，格式同 `excluded_cards`；不写入配置 |
| `send_image` | boolean | `true` | 抽完直接发卡图/翻牌 GIF 到当前会话 |
| `range` | string | `"all"` | list：列卡范围，`all`/`全部`、`1-10`、`7-8`、`1,2,5` |

### 查询（`action="list"`）

```text
draw_cards(action="list")
→ 已启用牌池（默认：mi_poker）：
1. mi_poker：Minis Shen 专属牌组，53 张可抽 / 54 张
2. poker：内置扑克牌（English pattern），54 张
3. tarot：内置百年经典塔罗，78 张
4. anime：30 张

draw_cards(action="list", pool="poker", range="1-10")
→ 牌池 poker（共 54 张，显示 1-10）：
1. 黑桃A
2. 黑桃2
...
10. 黑桃10

draw_cards(action="list", pool="mi_poker", range="40-45")
→ 牌池 mi_poker（共 54 张，显示 40-45）：
40. 方片A
41. 方片2
42. 方片3
43. 方片4（已排除）
44. 方片5
45. 方片6
```

- 被 `excluded_cards` 排除的卡仍占序号，并标 `（已排除）`。
- 超过 200 张只显示前 200 张，并提示用 `range` 分段查看。
- `range` 只在 `action="list"` 且填了 `pool` 时生效；不填 `pool` 时忽略。

### 抽牌（`action="draw"`）

```text
draw_cards(count=2)
→ 抽到 2 张牌（牌池：mi_poker，可抽 53 张）：
1. 红桃A
2. 黑桃K
本次抽到的牌已合成为 1 张翻牌卡图，并发送到当前会话。

draw_cards(pool="tarot", count=1)
→ 抽到 1 张牌（牌池：tarot，可抽 78 张）：
1. 愚者
本次抽到的牌已合成为 1 张翻牌卡图，并发送到当前会话。
```

**合并抽 `mode="merge"`**：把所选牌池合成一个牌堆，抽 `count` 张；不保证每池各出几张；不能传 `counts`。

```text
draw_cards(pools=["poker", "tarot"], count=3, mode="merge")
```

**分开抽 `mode="separate"`**：每个牌池各抽自己的张数，结果按牌池分组。

```text
draw_cards(pools=["poker", "tarot"], counts=[2, 1], mode="separate")
→ 牌池 poker 抽到 2 张（可抽 54 张）：
1. 方片7
2. 梅花3

牌池 tarot 抽到 1 张（可抽 78 张）：
1. 魔术师

本次抽到的牌已合成为 1 张翻牌卡图，并发送到当前会话。
```

`separate` 不传 `counts` 时，每个牌池各抽 `count` 张。

**指定抽 `cards`**：

```text
draw_cards(pool="poker", cards="1-3,方片4")
→ 从牌池 poker 指定抽取 4 张：
1. 黑桃A
2. 黑桃2
3. 黑桃3
4. 方片4
本次抽到的牌已合成为 1 张翻牌卡图，并发送到当前会话。
```

- 序号 1 起始，按牌池完整顺序；`action="list"` 显示的序号就是这套。
- 支持 `1-10`、`7-8`、`1,2,5`，可混写卡名/文件名（带不带扩展名都行）。
- `cards` 指定抽**绕过** `excluded_cards` 和临时 `exclude`。
- `cards` 和 `count`/`counts`/`mode` 同时传：`cards` 优先，其余忽略。
- `cards` 要求只有一个牌池；`pools` 多个时传 `cards` 报错。

**临时排除 `exclude`**：

```text
draw_cards(pool="poker", count=1, exclude=["poker/方片4", "红桃A"])
→ 抽到 1 张牌（牌池：poker，可抽 52 张）：
1. 梅花8
本次临时排除：poker/方片4、红桃A
本次抽到的牌已合成为 1 张翻牌卡图，并发送到当前会话。
```

- 格式同 `excluded_cards`；不写牌池 = 所有牌池同名卡。
- 只对本次随机抽牌生效；不写入配置；找不到的项在结果里提示，不报错。

### 发卡图

- `send_image` 默认 `true`：抽完合成卡图并直接发到当前会话。
- `flip_animation` 开启且找到可用卡背时，发送翻牌 GIF：卡背 → 翻到卡面 → 卡面静止 `face_display_time` 秒（最低 5 秒）→ 翻回卡背 → 循环。
- 多张卡会逐张翻动，有间隔感；全部翻开后统一停留，再反向逐张翻回。
- 关闭 `flip_animation` 或没有可用卡背时，发送静态 WebP 网格。
- 工具结果会写「本次抽到的牌已合成为 N 张翻牌卡图/卡图，并发送到当前会话。」，工具描述也明确：**若结果提示已发送，不要再使用 `<file>`/`<img>` 标签重复发送**。
- `send_image=false`：只返回文字。
- 非 IM 调用（没有会话）：不发送，结果说明「当前没有可发送的会话」。
- 发送失败：结果会写「本次抽到的牌已合成为 N 张翻牌卡图/卡图，但发送失败/部分发送失败」，并给出图片路径，可用 `<file type="image">路径</file>` 兜底。
- 同一会话并发调用会串行发送，避免图片交错。

静态卡图网格：每张卡统一 240×336 格子，每行最多 6 张，自动换行；每张合成图最多 60 张，超过 60 张自动拆成多张图依次发送。翻牌动画按卡数自适应缩小尺寸/帧数，控制 GIF 体积。

## 系统提示词

当存在非 `poker` 的已启用牌池时（默认包含 `mi_poker` 和 `tarot`），插件会在 system prompt 追加一行可用牌池提示，例如：

```text
[抽牌器] 可用牌池：mi_poker（Minis Shen 专属）、poker（内置扑克牌）、tarot（内置百年经典塔罗）、anime。默认牌池：mi_poker。调用 draw_cards 时用 pool/pools 指定牌池；查看牌池里的卡名和数量用 draw_cards(action="list", pool="牌池名")。send_image 默认 true，抽牌图会自动发送到当前会话；若结果提示已发送，不要重复发送。
```

只启用 `poker` 时不注入。

## 热更新

- WebUI 保存配置后，KiraAI 会自动重新初始化插件。
- 手动修改 `data/config/plugins/kira_card_draw.json`：插件在每次工具调用/提示词注入前检查文件变化，变化就重新读取，不用重启。
- 牌池文件夹增删图片：下一次抽牌/查询自动生效（按文件夹 mtime 缓存，自动失效）。
- 卡背文件夹增删图片：下一次抽牌自动生效（内置 `presets/backs/` 与自定义 `data/plugin_data/kira_card_draw/backs/` 均按 mtime 缓存）。
- 修改插件代码后，用插件页面的「重新加载」即可热重载。

## 内置牌池与许可

| 牌池 | 内容 | 作者 | 许可 | 来源 |
| --- | --- | --- | --- | --- |
| `mi_poker` | Minis Shen 专属 54 张（AI 生成卡面） | 沈闵时/minis shen+znq19 | AGPL-3.0 / AI 原创卡面 | 本仓库 |
| `poker` | English pattern 54 张 | David Bellot 等（SVG-cards） | LGPL-2.1 | https://github.com/htdebeer/SVG-cards |
| `tarot` | 百年经典塔罗 78 张（Rider-Waite-Smith 1909） | Pamela Colman Smith（画）/ Arthur Edward Waite（设计） | Public Domain（PD-old-70） | Wikimedia Commons / https://github.com/mixvlad/TarotCards |

- `poker` 的许可证全文：`presets/poker/LICENSE-LGPL-2.1.txt`；说明见 `presets/poker/NOTICE.txt`。
- `tarot` 的公有领域说明与来源见 `presets/tarot/NOTICE.txt`。
- `mi_poker` 说明见 `presets/mi_poker/NOTICE.txt`。
- 插件代码许可证：AGPL-3.0（见根目录 `LICENSE`）。
- 自定义牌池/卡背图片请自行确认版权与使用许可。

## 更新日志

<details>
<summary>更新日志</summary>

### 1.2.1

- 插件统一更名为「抽牌器」；manifest/README/提示词/工具描述统一使用「抽牌」表述。
- 版本前进至 1.2.1。

### 1.2.0

- 新增内置牌池 `mi_poker`：Minis Shen 专属 54 张（52 张 + 大王/小王），默认牌池改为 `mi_poker`；旧 `poker` 保留。
- 新增 `card_backs` 卡背配置：卡背统一放 `backs/`（内置 `presets/backs/`，自定义 `data/plugin_data/kira_card_draw/backs/`），支持全局候选和 `牌池/卡背名` 专属绑定。
- 新增 `flip_animation`（默认开）、`flip_time`（默认 0.8 秒）、`face_display_time`（默认 5.5 秒，最低 5.0 秒）。
- 翻牌 GIF：卡背 → 卡面 → 卡面停留 ≥5 秒 → 翻回 → 循环；多张逐张翻动、有间隔；GIF 使用共享调色板预量化，生成约 0.3 秒级。
- 默认排除改为 `mi_poker/方片4`（她牌堆永远缺方片4）。
- 卡图发送支持 GIF（翻牌）和静态 WebP（关闭翻牌/无卡背时回退）。

### 1.1.0

- 重做为唯一工具 `draw_cards`：`action="draw"` 抽牌 / `action="list"` 查询牌池和卡名。
- 新增牌池系统：内置 `poker`（English pattern 54 张）、内置 `tarot`（百年经典塔罗 78 张）、自定义 `pools/<文件夹>/`。
- 卡名 = 文件名去扩展名并去掉开头 `^\d+_` 排序前缀；所有牌池按完整文件名自然排序。
- 配置：`enabled_pools`（1 个=默认+全部启用；2+ 个=第一个默认+白名单）、`blacklist_pools`、`excluded_cards`（精确匹配，不再兼容别名）。
- 删除 `include_jokers`、`deck_preset`、`classic_vector`、`kenney_pixel`。
- 抽牌支持：单/多牌池、合并/分开、指定抽（序号/范围/卡名）、临时排除。
- 查询支持：牌池列表、某牌池全部卡、范围/离散序号。
- 卡图：6 列网格、每张图最多 60 张、超过自动拆图；`send_image` 默认 `true`，直接发到当前会话；失败返回路径兜底。
- 发送结果文案明确区分牌与卡图：`本次抽到的牌已合成为 N 张卡图，并发送到当前会话。`
- 系统提示词注入可用牌池提示（仅存在非 `poker` 牌池时）。
- 修复：`event` 默认值（`ctx.run_agent`/非 IM 调用）、并发图片缓存竞争、WebP 超限、工具描述示例、`<img>` 标签问题、README 坏链接、`PLUGIN_ID` 硬编码、ruff 等。

### 1.0.0

- 初始版本：扑克牌抽牌工具，支持排除列表、大小王和三套牌面预设。
</details>
